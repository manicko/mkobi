/**
 * Pure draft, inventory and status transitions for managed batch upload.
 *
 * This module is the deterministic core the batch controller (015-019) and
 * every status surface (020/021) consume. It is the Agent-First parity anchor
 * for the upload slice: the same functions drive the UI and any programmatic
 * caller, so no rule lives in a React component.
 *
 * Hard constraints (plan 26 "shared batch timing", B06-A):
 *
 * - No HTTP, no React, no browser storage and no host clock reads. Time only
 *   enters through an injected `now()` store, so every transition is a
 *   deterministic function of its inputs.
 * - State is derived ONLY from the authoritative server `BatchStatus` and the
 *   mirrored lifecycle enums. Local byte transfer is reported separately and
 *   never becomes server progress: byte 100 is not completion.
 * - Every refusal is a typed discriminated result, never an exception.
 * - The permitted transitions are exhaustive over {@link IngestionBatchStatus}
 *   and {@link IngestionMemberStatus}: {@link BATCH_CODES} and
 *   {@link MEMBER_CODES} use `satisfies Record<...>` over the mirrors, so a
 *   backend member added to either enum is a compile error here.
 */

import {
  FileExtensionEnum,
  IngestionBatchStatus,
  IngestionCleanupStatus,
  IngestionMemberStatus,
} from '../../../shared/types/enums'
import type {
  BatchCounts,
  BatchFailure,
  BatchInput,
  BatchMemberStatus,
  BatchPublicationResult,
  BatchStage,
  BatchStageSpan,
  BatchStatus,
  BlankNumericCellDiagnostics,
} from '../../../shared/types/ingestionBatch.types'

/**
 * The effective upload policy one managed dashboard advertises.
 *
 * This is the capability payload the producer publishes, mapped to the units
 * the client uses: the member ceiling, the compressed bounds and the admission
 * window in milliseconds. The client never mirrors a deployment default of its
 * own — every consumer validates against this value or refuses to admit.
 */
export interface ManagedBatchUploadPolicy {
  /** The effective number of members one batch may declare. */
  readonly maxMembers: number
  /** The compressed byte bound of one member. */
  readonly maxMemberCompressedBytes: number
  /** The compressed byte bound of the whole inventory. */
  readonly maxTotalCompressedBytes: number
  /** The one input extension kinds the producer accepts, as it published them. */
  readonly acceptedExtensions: readonly FileExtensionEnum[]
  /** The producer's admission window, in milliseconds. */
  readonly admissionTimeoutMs: number
}

/** Server-enforced filename bound (``BatchInput.filename``). */
export const MAX_BATCH_FILENAME_LENGTH = 255

/**
 * The exact suffixes this client can declare, longest first.
 *
 * This is the lexical recogniser, not the policy: the effective set of input
 * kinds is whatever the advertised capability published.
 */
const RECOGNISED_EXTENSIONS: readonly FileExtensionEnum[] = [
  FileExtensionEnum.CSV_GZ,
  FileExtensionEnum.CSV,
]

export function isFileExtension(value: string): value is FileExtensionEnum {
  return (RECOGNISED_EXTENSIONS as readonly string[]).includes(value)
}

/** One file the user declared, keyed by a stable local identity. */
export interface BatchDraftMember {
  /** Stable for the lifetime of the draft entry, never an ordinal. */
  id: string
  /** Zero-based position; the server binds its slots to this value. */
  ordinal: number
  /** The exact `File` object; never persisted or serialized. */
  file: File
  /** Display basename only. */
  filename: string
  extension: FileExtensionEnum
}

/** Why an inventory was refused before any request. */
export type BatchDraftRefusalReason = 'count' | 'name' | 'extension'

/** A refused draft, naming the offending entries by their one-based order. */
export interface BatchDraftRefusal {
  ok: false
  reason: BatchDraftRefusalReason
  /** One-based draft positions, in ascending order. */
  entries: readonly number[]
  message: string
}

/** One admitted draft entry. */
export interface BatchDraftMemberSuccess {
  ok: true
  member: BatchDraftMember
}

export type BatchDraftMemberResult = BatchDraftMemberSuccess | BatchDraftRefusal

/** A complete admitted inventory. */
export interface BatchDraftSuccess {
  ok: true
  members: readonly BatchDraftMember[]
}

export type BatchDraftResult = BatchDraftSuccess | BatchDraftRefusal

/** Injected time source, so nothing in this module reads a host clock. */
export interface BatchClock {
  now: () => number
}

const DRAFT_MESSAGES: Readonly<Record<Exclude<BatchDraftRefusalReason, 'count'>, string>> = Object.freeze({
  name: `Every file needs a name of 1-${MAX_BATCH_FILENAME_LENGTH} characters without a folder path.`,
  extension: 'Only .csv and .csv.gz files are supported.',
})

/** The refusal sentence that names the effective member ceiling. */
function countMessage(maxMembers: number): string {
  return `Choose between 1 and ${maxMembers} files.`
}

function freezeRefusal(
  reason: BatchDraftRefusalReason,
  entries: readonly number[],
  message: string,
): BatchDraftRefusal {
  return Object.freeze({
    ok: false as const,
    reason,
    entries: Object.freeze([...entries].sort((left, right) => left - right)),
    message,
  })
}

function refuseDraft(
  reason: Exclude<BatchDraftRefusalReason, 'count'>,
  entries: readonly number[] = [],
): BatchDraftRefusal {
  return freezeRefusal(reason, entries, DRAFT_MESSAGES[reason])
}

function refuseCount(maxMembers: number): BatchDraftRefusal {
  return freezeRefusal('count', [], countMessage(maxMembers))
}

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

/** The supported extension whose suffix closes the name, if any. */
function declaredExtension(filename: string): FileExtensionEnum | null {
  for (const extension of RECOGNISED_EXTENSIONS) {
    if (new RegExp(`\\.${escapeRegExp(extension)}$`, 'i').test(filename)) return extension
  }
  return null
}

/** Whether the name is a single display basename the producer will accept. */
function isDisplayBasename(filename: string): boolean {
  if (filename.length < 1 || filename.length > MAX_BATCH_FILENAME_LENGTH) return false
  if (/[/\\\0]/.test(filename)) return false
  return filename !== '.' && filename !== '..'
}

/**
 * Build the stable local id of one draft position.
 *
 * The ordinal is part of the identity, so two files with the exact same
 * basename are two entries — not one entry and a collision — and the id of an
 * untouched entry survives re-admission.
 */
export function draftMemberId(dashboardId: string, index: number, filename: string): string {
  return `draft:${dashboardId}:${index}:${filename}`
}

function admitOne(
  dashboardId: string,
  file: File,
  index: number,
  clock: BatchClock,
  policy: ManagedBatchUploadPolicy | null,
): BatchDraftMemberResult {
  void clock
  const filename = file.name
  if (!isDisplayBasename(filename)) {
    return refuseDraft('name', [index + 1])
  }
  const extension = declaredExtension(filename)
  if (extension === null) return refuseDraft('extension', [index + 1])
  // A published policy is the authority for the input kinds; without one the
  // lexical recognition above is all this client can honestly claim.
  if (policy !== null && !policy.acceptedExtensions.includes(extension)) {
    return refuseDraft('extension', [index + 1])
  }
  return {
    ok: true as const,
    member: Object.freeze({
      id: draftMemberId(dashboardId, index, filename),
      ordinal: index,
      file,
      filename,
      extension,
    }),
  }
}

/** Admit exactly one file as draft position `index`, under the effective policy. */
export function draftFileMember(
  dashboardId: string,
  file: File,
  index: number,
  clock: BatchClock,
  policy: ManagedBatchUploadPolicy | null,
): BatchDraftMemberResult {
  return admitOne(dashboardId, file, index, clock, policy)
}

/**
 * Admit a replacement file list, preserving order and duplicate names.
 *
 * Duplicates are separate ordinal entries by design: the producer keeps one
 * slot per declared position, so two files with the same basename are two
 * uploads, not an error.
 *
 * The member count is validated against the advertised policy, never against a
 * deployment default of this client's own. `null` means no capability is
 * available yet: the files are still admitted by name and input kind, and Start
 * stays unavailable until the policy arrives.
 */
export function draftMembersFromFiles(
  dashboardId: string,
  files: readonly File[],
  clock: BatchClock,
  policy: ManagedBatchUploadPolicy | null,
): BatchDraftResult {
  if (files.length < 1) return refuseCount(policy?.maxMembers ?? 0)
  if (policy !== null && files.length > policy.maxMembers) return refuseCount(policy.maxMembers)
  const members: BatchDraftMember[] = []
  const offending: number[] = []
  let reason: Exclude<BatchDraftRefusalReason, 'count'> | null = null
  files.forEach((file, index) => {
    const admitted = admitOne(dashboardId, file, index, clock, policy)
    if (admitted.ok) {
      members.push(admitted.member)
      return
    }
    offending.push(...admitted.entries)
    if (reason === null && admitted.reason !== 'count') reason = admitted.reason
  })
  if (reason !== null) return refuseDraft(reason, offending)
  return Object.freeze({ ok: true as const, members: Object.freeze(members) })
}

/** The declaration body the create request carries. */
export function batchInputs(members: readonly BatchDraftMember[]): BatchInput[] {
  return members.map(({ filename, extension }) => ({ filename, extension }))
}

/**
 * Start is enabled for a non-empty draft inside the advertised member ceiling.
 *
 * `null` is "no policy is available", never "no limit": a lane that has not
 * received a capability cannot start anything.
 */
export function isDraftReadyToStart(
  members: readonly BatchDraftMember[],
  policy: ManagedBatchUploadPolicy | null,
): boolean {
  if (policy === null) return false
  return members.length >= 1 && members.length <= policy.maxMembers
}

/** One server slot bound to its draft entry. */
export interface BatchInventoryEntry {
  batchId: string
  draftId: string
  memberId: string
  ordinal: number
  filename: string
  extension: FileExtensionEnum
  file: File
}

/** Why the server inventory does not match the draft we sent. */
export type BatchInventoryRefusalReason =
  | 'absent'
  | 'count_mismatch'
  | 'ordinal_mismatch'
  | 'id_mismatch'
  | 'declaration_mismatch'

export interface BatchInventoryRefusal {
  ok: false
  reason: BatchInventoryRefusalReason
  message: string
}

export interface BatchInventorySuccess {
  ok: true
  batchId: string
  /** The server generation this inventory belongs to. */
  generation: number
  members: readonly BatchInventoryEntry[]
}

export type BatchInventoryResult = BatchInventorySuccess | BatchInventoryRefusal

const INVENTORY_MESSAGES: Readonly<Record<BatchInventoryRefusalReason, string>> = Object.freeze({
  absent: 'The batch is no longer available.',
  count_mismatch: 'The batch was admitted with a different number of files.',
  ordinal_mismatch: 'The batch members are not in the order that was sent.',
  id_mismatch: 'The batch member identities are not unique.',
  declaration_mismatch: 'The batch member names differ from the files that were sent.',
})

function refuseInventory(reason: BatchInventoryRefusalReason): BatchInventoryRefusal {
  return Object.freeze({ ok: false as const, reason, message: INVENTORY_MESSAGES[reason] })
}

/**
 * Bind the admitted server inventory to the frozen draft, all-or-none.
 *
 * The batch is frozen at admission, so this validates once: every ordinal is
 * contiguous and ordered, every id is unique, and every filename/extension
 * echoes the declaration. A single mismatch invalidates the whole inventory
 * rather than mapping some members and abandoning others.
 */
export function resolveBatchInventory(
  draft: readonly BatchDraftMember[],
  batch: BatchStatus | null | undefined,
): BatchInventoryResult {
  if (!batch) return refuseInventory('absent')
  if (batch.members.length !== draft.length) return refuseInventory('count_mismatch')
  const ordered = batch.members.every((entry, index) => entry.ordinal === index)
  if (!ordered) return refuseInventory('ordinal_mismatch')
  if (new Set(batch.members.map((entry) => entry.id)).size !== batch.members.length) {
    return refuseInventory('id_mismatch')
  }
  const echoes = batch.members.every((entry, index) => {
    const declared = draft[index]
    return entry.filename === declared.filename && entry.extension === declared.extension
  })
  if (!echoes) return refuseInventory('declaration_mismatch')
  const members = draft.map((entry, index) => Object.freeze({
    batchId: batch.id,
    draftId: entry.id,
    memberId: batch.members[index].id,
    ordinal: entry.ordinal,
    filename: entry.filename,
    extension: entry.extension,
    file: entry.file,
  }))
  return Object.freeze({
    ok: true as const,
    batchId: batch.id,
    generation: batch.generation,
    members: Object.freeze(members),
  })
}

// ---------------------------------------------------------------------------
// Lifecycle decode
// ---------------------------------------------------------------------------

/** The server reported a state that still permits the client's next action. */
export type BatchStatusCode = 'ok' | 'failed' | 'cancelled' | 'expired'

/** The human phase derived from the authoritative batch status. */
export type BatchPhase =
  | 'admitting'
  | 'queued'
  | 'preparing'
  | 'awaiting_confirmation'
  | 'publishing'
  | 'completed'
  | 'failed'
  | 'cancelled'
  | 'expired'

/** A decoded batch lifecycle member: its phase, action code and terminality. */
export interface DecodedBatchStatus {
  batch: IngestionBatchStatus
  phase: BatchPhase
  code: BatchStatusCode
  terminal: boolean
}

/** A decoded member lifecycle member: its code and whether it reached the server. */
export interface DecodedMemberStatus {
  member: IngestionMemberStatus
  code: BatchStatusCode
  /** True once the producer holds the bytes; local byte 100 alone never is. */
  transferred: boolean
}

const BATCH_CODES = {
  [IngestionBatchStatus.ADMITTING]: {
    phase: 'admitting', code: 'ok', terminal: false, stop: true,
  },
  [IngestionBatchStatus.QUEUED]: {
    phase: 'queued', code: 'ok', terminal: false, stop: true,
  },
  [IngestionBatchStatus.PREPARING]: {
    phase: 'preparing', code: 'ok', terminal: false, stop: true,
  },
  [IngestionBatchStatus.AWAITING_CONFIRMATION]: {
    phase: 'awaiting_confirmation', code: 'ok', terminal: false, stop: true,
  },
  [IngestionBatchStatus.PUBLISHING]: {
    phase: 'publishing', code: 'ok', terminal: false, stop: false,
  },
  [IngestionBatchStatus.COMPLETED]: {
    phase: 'completed', code: 'ok', terminal: true, stop: false,
  },
  [IngestionBatchStatus.FAILED]: {
    phase: 'failed', code: 'failed', terminal: true, stop: false,
  },
  [IngestionBatchStatus.CANCELLED]: {
    phase: 'cancelled', code: 'cancelled', terminal: true, stop: false,
  },
  [IngestionBatchStatus.EXPIRED]: {
    phase: 'expired', code: 'expired', terminal: true, stop: false,
  },
} as const satisfies Record<IngestionBatchStatus, {
  phase: BatchPhase
  code: BatchStatusCode
  terminal: boolean
  stop: boolean
}>

const MEMBER_CODES = {
  [IngestionMemberStatus.DECLARED]: { code: 'ok', transferred: false },
  [IngestionMemberStatus.UPLOADED]: { code: 'ok', transferred: true },
  [IngestionMemberStatus.PREPARING]: { code: 'ok', transferred: true },
  [IngestionMemberStatus.PREPARED]: { code: 'ok', transferred: true },
  [IngestionMemberStatus.COMPLETED]: { code: 'ok', transferred: true },
  [IngestionMemberStatus.FAILED]: { code: 'failed', transferred: false },
} as const satisfies Record<IngestionMemberStatus, {
  code: BatchStatusCode
  transferred: boolean
}>

/** Decode one authoritative batch status into its phase, code and terminality. */
export function decodeBatchStatusCode(batch: IngestionBatchStatus): DecodedBatchStatus {
  const decoded = BATCH_CODES[batch]
  return Object.freeze({ batch, ...decoded })
}

/** Decode one authoritative member status into its code and transfer flag. */
export function decodeMemberStatusCode(member: IngestionMemberStatus): DecodedMemberStatus {
  const decoded = MEMBER_CODES[member]
  return Object.freeze({ member, ...decoded })
}

/** Whether the batch can no longer change on its own. */
export function isBatchTerminal(batch: IngestionBatchStatus): boolean {
  return BATCH_CODES[batch].terminal
}

/** Whether the producer holds the member's bytes. */
export function isTransferred(member: IngestionMemberStatus): boolean {
  return MEMBER_CODES[member].transferred
}

/**
 * Whether the producer can still accept a cancel for this batch.
 *
 * The reporter revalidates the expiry deadline on every mutation and publishes
 * no remaining-time field, so freshness is the controller's job (016 reads a
 * fresh status before cancelling). This predicate is the status-only rule.
 */
export function isStopEnabled(batch: BatchStatus): boolean {
  return BATCH_CODES[batch.status].stop
}

/**
 * Load is enabled only for a current-generation warning that is actually owed.
 *
 * The confirmed generation fence is the caller's job: pass the generation the
 * user was shown as `currentGeneration` so a read from an older operation can
 * never enable Load.
 */
export function isLoadEnabled(batch: BatchStatus, generation = batch.generation): boolean {
  return batch.status === IngestionBatchStatus.AWAITING_CONFIRMATION &&
    batch.warning_revision !== null &&
    batch.generation === generation
}

// ---------------------------------------------------------------------------
// Overlap
// ---------------------------------------------------------------------------

/** The three APPEND overlap levels, mirrored from the generated contract. */
export type BatchOverlapLevel = 'none' | 'date_overlap' | 'key_overlap'

/** One segment graph's contribution to the overlap report. */
export interface GraphOverlapView {
  readonly graphId: string
  readonly chartId: string
  readonly dimensions: readonly string[]
  readonly incoming: number
  readonly matching: number
  readonly new: number
  readonly identical: number
}

/** The aggregate-row totals of the overlap report. */
export interface AggregateOverlapRowsView {
  readonly incoming: number
  readonly matching: number
  readonly new: number
  readonly identical: number
  readonly perGraph: readonly GraphOverlapView[]
}

/** The server's APPEND overlap report, resolved for the Load decision. */
export interface BatchOverlapView {
  readonly level: BatchOverlapLevel
  /** The report says the batch shares dates and/or keys with published data. */
  readonly detected: boolean
  /** The producer requires an explicit confirmation before publishing. */
  readonly confirmationRequired: boolean
  /** A Load is still owed: the producer requires confirmation. */
  readonly loadOwed: boolean
  /** The producer's warning tuple, exactly as returned; `null` when none. */
  readonly warning: { readonly generation: number; readonly warningRevision: number } | null
  /** The digest the Load must echo back. */
  readonly digest: string
  readonly incomingDates: readonly string[]
  readonly overlappingDates: readonly string[]
  readonly aggregateRows: AggregateOverlapRowsView
  /** The tuple a Load may send, or `null` when none is owed. */
  readonly tuple: {
    readonly generation: number
    readonly warningRevision: number
    readonly reportDigest: string
  } | null
  /** The lane's own Load attempt is unresolved: no second Load may be sent. */
  readonly uncertain: boolean
}

/** The server report one status carries. */
export interface BatchOverlapInput {
  /** The status the producer returned, or `null` when none is published. */
  batch: BatchStatus | null
  /** The lane's own Load attempt is unresolved. */
  uncertain?: boolean
}

/**
 * Build the overlap view of one reported status.
 *
 * The SERVER report is the authority: the level, counts, dates, digest and
 * `confirmation_required` all come from `batch.overlap`. The only client inputs
 * are the lane's own unresolved-Load flag. A confirmation is owed only while the
 * batch is stopped in `AWAITING_CONFIRMATION`.
 */
export function resolveOverlapReport(input: BatchOverlapInput): BatchOverlapView | null {
  const { batch } = input
  if (batch === null) return null
  // A server refusal says nothing about overlap, whatever dates it echoes.
  if (decodeBatchStatusCode(batch.status).code !== 'ok') return null
  const report = batch.overlap ?? null
  if (report === null) return null
  const level: BatchOverlapLevel = report.level
  const awaiting = batch.status === IngestionBatchStatus.AWAITING_CONFIRMATION
  // The server's typed pair is authoritative: a date warning is
  // (date_overlap, confirmation_required=true), a key warning is
  // (key_overlap, confirmation_required=true). An informational date_overlap
  // notice keeps confirmation_required=false and owes no Load.
  const confirmationRequired = awaiting &&
    report.confirmation_required === true &&
    (level === 'date_overlap' || level === 'key_overlap')
  const digest = report.digest
  const loadOwed = confirmationRequired
  const warning = confirmationRequired && batch.warning_revision !== null
    ? Object.freeze({ generation: batch.generation, warningRevision: batch.warning_revision })
    : null
  const rows = report.aggregate_rows
  return Object.freeze({
    level,
    detected: level !== 'none',
    confirmationRequired,
    loadOwed,
    warning,
    digest,
    incomingDates: Object.freeze([...(report.incoming_dates ?? [])]),
    overlappingDates: Object.freeze([...(report.overlapping_dates ?? [])]),
    aggregateRows: Object.freeze({
      incoming: rows.incoming,
      matching: rows.matching,
      new: rows.new,
      identical: rows.identical,
      perGraph: Object.freeze((rows.per_graph ?? []).map((graph) => Object.freeze({
        graphId: graph.graph_id,
        chartId: graph.chart_id,
        dimensions: Object.freeze([...graph.dimensions]),
        incoming: graph.incoming,
        matching: graph.matching,
        new: graph.new,
        identical: graph.identical,
      }))),
    }),
    tuple: loadOwed && warning !== null
      ? Object.freeze({
        generation: warning.generation,
        warningRevision: warning.warningRevision,
        reportDigest: digest,
      })
      : null,
    uncertain: input.uncertain === true && loadOwed,
  })
}

// ---------------------------------------------------------------------------
// Progress
// ---------------------------------------------------------------------------

/**
 * The single progress line for a transfer channel with no established
 * percentage: the region must never invent one, so the line says so plainly.
 */
export const UNESTABLISHED_TRANSFER_LABEL = 'No transfer percentage is established for this batch.'

/**
 * The transfer channel, kept separate from server progress.
 *
 * `local` is the lane's own per-member byte ledger aggregated for display. It is
 * returned first whenever the caller holds byte evidence and is never a batch
 * percentage nor an implication of completion. `authoritative` is the
 * producer's own recorded `progress`, used only when this client holds no byte
 * ledger (for example after a reload); it is the SERVER channel and is never
 * labelled as a transfer measurement. `unestablished` is the no-evidence
 * terminal case: a cancelled batch, or an expired batch that never committed a
 * publication. Reporting 0% for it would contradict the members the producer
 * actually holds.
 */
export type BatchTransfer =
  | { mode: 'local'; percent: number; complete: boolean }
  | { mode: 'authoritative'; percent: number; complete: boolean }
  | { mode: 'unestablished'; complete: false }

/**
 * The server-progress channel: the whole-percent value the producer reports
 * and the member ledger it reports alongside. Never rewritten by the client.
 */
export interface BatchServerProgress {
  percent: number
  uploaded: number
  prepared: number
  total: number
}

/** The committed publication evidence, present only once the batch completed. */
export interface BatchResultView {
  counts: BatchPublicationResult['counts']
  published_revision: number | null
  incoming_dates: readonly string[]
}

/** One member as reported, paired with its declaration and local file. */
export interface BatchMemberView {
  memberId: string
  ordinal: number
  filename: string
  extension: FileExtensionEnum
  status: IngestionMemberStatus
  code: BatchStatusCode
  transferred: boolean
  counts: BatchMemberStatus['counts']
  failure: BatchFailure | null
  /**
   * The member's declared numeric-blank diagnostics, exactly as served, or
   * `null` when the response carries none. Never a failure.
   */
  blankNumericCells: BlankNumericCellDiagnostics | null
  /** When the producer started preparing this member, on the DB clock. */
  preparingStartedAt: string | null
  /** When the producer finished preparing this member, on the DB clock. */
  preparedAt: string | null
  /**
   * The measured stored/uploaded compressed bytes the producer recorded for
   * this member; `null` when not observed (declared, failed before storage,
   * legacy row). Never `0` for an unobserved member.
   */
  compressedBytes: number | null
  /** The local file for this slot, when the caller still holds it. */
  file: File | null
}

/** What the status reports about batch-owned artifact cleanup. */
export interface BatchCleanupView {
  status: IngestionCleanupStatus
  /** True once cleanup can no longer change on its own. */
  terminal: boolean
  failure: BatchFailure | null
  /** A cleanup-specific warning, or `null` when cleanup needs no attention. */
  notice: BatchNotice | null
}

/**
 * What the status reports about job delivery.
 *
 * `unobserved` (``null``) is an unknown, not a failure: delivery has simply not
 * been observed yet. `unverified` (``true``) means the broker could not confirm
 * the job and is NOT evidence that the batch is missing.
 */
export interface BatchDeliveryView {
  state: 'unobserved' | 'observed' | 'unverified'
}

/** A truthful, non-actionable observation about the batch. */
export type BatchNoticeKind =
  | 'zero_eligible'
  | 'overlap_notice'
  | 'overlap_date_warning'
  | 'overlap_warning'
  | 'cleanup_failed'
  | 'delivery_unverified'
  | 'blank_cells'

export type BatchNoticeSeverity = 'info' | 'warning'

/** The longest header label a blank-cell notice echoes, in characters. */
export const BLANK_CELL_LABEL_MAX_LENGTH = 120

/** The most columns one blank-cell notice names; the exact totals stay exact. */
export const BLANK_CELL_COLUMNS_MAX = 50

/** The most records one blank-cell notice names; the exact totals stay exact. */
export const BLANK_CELL_SAMPLES_MAX = 3

/**
 * One bounded arrangement of a member's blank-cell diagnostics.
 *
 * The totals are the server's own exact counts; the labels and record numbers
 * are the bounded details it published. Nothing here can carry a cell value or
 * a path, because the wire carries only header labels and ordinals.
 */
export interface BlankCellNotice {
  readonly memberId: string
  /** Display basename, received verbatim. */
  readonly filename: string
  readonly affectedRows: number
  readonly blankCells: number
  readonly columns: readonly { readonly header: string; readonly count: number }[]
  readonly samples: readonly { readonly recordOrdinal: number; readonly columns: readonly string[] }[]
  /** True when the server omitted columns or records; the totals stay exact. */
  readonly detailsTruncated: boolean
}

/**
 * Which member a notice is about, or absent/`null` for a batch-level
 * observation.
 *
 * A member-scoped notice is keyed by `(kind, memberId)` — two members can both
 * carry the same kind, so the kind alone is not a stable surface key.
 */
export interface BatchNotice {
  kind: BatchNoticeKind
  severity: BatchNoticeSeverity
  message: string
  memberId?: string | null
  /** The bounded evidence of a `blank_cells` notice; absent for every other kind. */
  blankCells?: BlankCellNotice | null
}

const NOTICE_TEXT: Readonly<Record<BatchNoticeKind, [BatchNoticeSeverity, string]>> = Object.freeze({
  zero_eligible: ['warning', 'No source rows were eligible, so the dashboard data was left unchanged.'],
  overlap_notice: ['info', 'The incoming dates overlap data that is already published; the values are added to the existing dates rather than replacing them.'],
  overlap_date_warning: ['warning', 'Some dates in this upload already exist in the dashboard. Appending may double-count data for those dates. Append anyway adds the whole batch; Cancel upload stops this upload before publication and writes none of its rows.'],
  overlap_warning: ['warning', 'Some incoming rows match data that is already published; Append anyway adds the whole batch to it and may double-count. Cancel upload stops this upload before publication and writes none of its rows.'],
  cleanup_failed: ['warning', 'Temporary batch files could not be removed yet; cleanup retries automatically.'],
  delivery_unverified: ['warning', 'The background job could not be verified yet.'],
  blank_cells: ['warning', 'The file has blank cells in numeric fields; the import continued.'],
})

function notice(kind: BatchNoticeKind): BatchNotice {
  const [severity, message] = NOTICE_TEXT[kind]
  return Object.freeze({ kind, severity, message })
}

/** A bounded, single-line label: never a whole cell, never more than one line. */
function boundedLabel(header: string): string {
  const singleLine = header.replace(/\s+/g, ' ').trim()
  if (singleLine.length <= BLANK_CELL_LABEL_MAX_LENGTH) return singleLine
  return `${singleLine.slice(0, BLANK_CELL_LABEL_MAX_LENGTH - 1)}\u2026`
}

/** One exact count, with the singular form the notice needs. */
function counted(value: number, singular: string, plural: string): string {
  return `${String(value)} ${value === 1 ? singular : plural}`
}

/**
 * Bound one arrangement of the served diagnostics, for display.
 *
 * The totals are never recomputed from the details: a truncated response
 * carries fewer columns and records than its totals, and the totals stay the
 * server's own. Only a blank header is dropped, so a missing label cannot
 * collapse into an empty item.
 */
function blankCellNotice(
  memberId: string,
  filename: string,
  diagnostics: BlankNumericCellDiagnostics,
): BlankCellNotice {
  const columns = diagnostics.columns
    .map((column) => ({ header: boundedLabel(column.header), count: column.count }))
    .filter((column) => column.header.length > 0)
    .slice(0, BLANK_CELL_COLUMNS_MAX)
    .map((column) => Object.freeze(column))
  const samples = diagnostics.samples
    .slice(0, BLANK_CELL_SAMPLES_MAX)
    .map((sample) => Object.freeze({
      recordOrdinal: sample.record_ordinal,
      columns: Object.freeze(
        sample.columns.map(boundedLabel).slice(0, BLANK_CELL_COLUMNS_MAX),
      ),
    }))
  return Object.freeze({
    memberId,
    filename,
    affectedRows: diagnostics.affected_rows,
    blankCells: diagnostics.blank_cells,
    columns: Object.freeze(columns),
    samples: Object.freeze(samples),
    detailsTruncated: diagnostics.details_truncated,
  })
}

/** The one non-blocking data-quality warning of one affected member. */
function blankCellViolation(view: BlankCellNotice): BatchNotice {
  const [severity, headline] = NOTICE_TEXT.blank_cells
  const parts: string[] = [
    `${headline} This is a data-quality warning, not a failure:`,
    `${counted(view.affectedRows, 'record', 'records')} in ${view.filename}`,
    `${counted(view.blankCells, 'blank numeric cell', 'blank numeric cells')}.`,
    'Blank numeric cells are counted as missing observations, not zero.',
  ]
  if (view.columns.length > 0) {
    parts.push(`Columns: ${view.columns.map((column) => column.header).join(', ')}.`)
  }
  if (view.samples.length > 0) {
    parts.push(`Records: ${view.samples.map((sample) => `record ${String(sample.recordOrdinal)}`).join(', ')}.`)
  }
  if (view.detailsTruncated) {
    parts.push('Further details (more columns or records are not shown) were omitted; the totals above are exact.')
  }
  return Object.freeze({
    kind: 'blank_cells' as const,
    severity,
    message: parts.join(' '),
    memberId: view.memberId,
    blankCells: view,
  })
}

/**
 * Whether a member status is downstream of preparation, so a preparation
 * payload belongs to it. `prepared` and `completed` are the two states the
 * producer records it in; `failed` may fail before or after preparation, so it
 * is not assumed.
 */
function isPreparedEvidence(status: IngestionMemberStatus): boolean {
  return status === IngestionMemberStatus.PREPARED ||
    status === IngestionMemberStatus.COMPLETED
}

/**
 * The blank-cell notices a status owes: one per member that published a
 * non-zero diagnostic, in member ordinal order.
 *
 * Only a member that reached preparation is read: the producer records the
 * diagnostics when the member becomes `prepared`, and the row later moves to
 * `completed` on publication, so both states carry the same evidence. A
 * declaration or a bare upload carries no preparation evidence, so nothing is
 * claimed about it even if a stale payload were echoed back.
 */
function blankCellNotices(members: readonly BatchMemberStatus[]): BatchNotice[] {
  const notices: BatchNotice[] = []
  for (const entry of members) {
    if (!isPreparedEvidence(entry.status)) continue
    const diagnostics = entry.blank_numeric_cells
    if (diagnostics === undefined || diagnostics === null) continue
    if (diagnostics.blank_cells <= 0) continue
    notices.push(blankCellViolation(blankCellNotice(entry.id, entry.filename, diagnostics)))
  }
  return notices
}

/** One recorded observation, appended in order. */
export interface BatchHistoryEntry {
  /** The exact server status at observation time. */
  status: IngestionBatchStatus
  generation: number
  /** ISO-8601 in UTC, from the injected clock only. */
  at: string
  kind: 'started' | 'observed' | 'ended'
}

/** The reporter could not be reconciled with the immutable declaration. */
export type BatchContradictionKind = 'completed_member' | 'result'

export interface BatchContradiction {
  kind: BatchContradictionKind
  /** The offending member, or `null` when the contradiction is the result. */
  memberId: string | null
}

/** A reported status that contradicts the batch lifecycle. */
export interface BatchViewRefusal {
  ok: false
  reason: 'contradiction'
  contradictions: readonly BatchContradiction[]
  message: string
}

/** The complete, immutable projection of one reported batch status. */
export interface BatchViewSuccess {
  ok: true
  batchId: string
  generation: number
  status: IngestionBatchStatus
  phase: BatchPhase
  code: BatchStatusCode
  terminal: boolean
  /** The warning tuple a Load would send, only while Load is enabled. */
  load: { generation: number; warning_revision: number } | null
  loadEnabled: boolean
  stopEnabled: boolean
  /** Whether the user may start a new batch from the retained draft. */
  retryable: boolean
  /** Whether the producer committed this batch's publication. */
  completed: boolean
  /** Transfer percentage only; never the server percentage. */
  transfer: BatchTransfer
  server: BatchServerProgress
  /**
   * A single truthful progress line: a genuine local transfer percentage and the
   * authoritative server percentage are never merged into one number.
   */
  progressLabel: string
  /** What the server is doing now, or `null` when it published no stage. */
  stage: BatchStage | null
  /** The instant the current stage began, on the producer's DB clock. */
  stageStartedAt: string | null
  /** The current attempt's observed stage boundaries, ordered by start. */
  stages: readonly BatchStageSpan[]
  /** When the batch row was created, on the producer's DB clock. */
  createdAt: string | null
  /** When the batch reached a terminal state, on the producer's DB clock. */
  finishedAt: string | null
  /**
   * How many execution claims the batch recorded, including the current claim;
   * `null` when unknown. Past-attempt timings are not persisted and the span
   * chain can include a preserved confirmation pause, so this is never a
   * complete per-attempt history.
   */
  attempts: number | null
  /**
   * The producer's observation instant for this view, ISO-8601. `at` is the
   * injected clock read for the same observation; together they anchor a
   * locally ticking elapsed time without a second network read.
   */
  serverTime: string
  counts: { total: number; uploaded: number; prepared: number; completed: number; failed: number }
  members: readonly BatchMemberView[]
  result: BatchResultView | null
  cleanup: BatchCleanupView
  delivery: BatchDeliveryView
  failure: { code: BatchFailure['code'] | null; detail: string | null }
  /** Which report carried the failure detail. */
  failureSource: 'batch' | 'member' | 'cleanup' | null
  notices: readonly BatchNotice[]
  history: readonly BatchHistoryEntry[]
  /** The injected clock's read used for this observation, ISO-8601 in UTC. */
  at: string
}

export type BatchViewResult = BatchViewSuccess | BatchViewRefusal

/** Everything the projection needs; nothing here comes from the network. */
export interface BatchViewInput extends BatchClock {
  dashboardId: string
  batch: BatchStatus
  /** A per-member byte percentage observed by this client, when any. */
  transfer?: { percent: number }
  /** The generation the user was shown; defaults to the batch's own. */
  currentGeneration?: number
  /**
   * The server-reported evidence resolved against the sent inventory (018).
   * When present, Load is enabled only while that evidence says it is owed.
   */
  overlap?: BatchOverlapView | null
  fileForMemberId?: (memberId: string) => File | null
}

const CONTRADICTION_MESSAGE = 'The server reported a state that does not match this batch.'

function contradictionRefusal(contradictions: readonly BatchContradiction[]): BatchViewRefusal {
  return Object.freeze({
    ok: false as const,
    reason: 'contradiction' as const,
    contradictions: Object.freeze(contradictions),
    message: CONTRADICTION_MESSAGE,
  })
}

function clampPercent(value: number): number {
  if (!Number.isFinite(value)) return 0
  return Math.min(100, Math.max(0, Math.round(value)))
}

/**
 * Deep-freeze a copy of the given value.
 *
 * Arrays and plain objects are cloned, so a later mutation of the caller's
 * response (or of an encoder's input) cannot change a view already published.
 */
function deepFreeze<T>(value: T): T {
  const copy = cloneAndFreeze(value)
  return copy as T
}

function cloneAndFreeze(value: unknown): unknown {
  if (Array.isArray(value)) {
    return Object.freeze(value.map(cloneAndFreeze))
  }
  if (typeof value === 'object' && value !== null && Object.getPrototypeOf(value) === Object.prototype) {
    const entries = Object.entries(value as Record<string, unknown>)
      .map(([key, entry]) => [key, cloneAndFreeze(entry)] as const)
    return Object.freeze(Object.fromEntries(entries))
  }
  return value
}

function transferFor(batch: BatchStatus, local: { percent: number } | undefined): BatchTransfer {
  if (local) {
    const percent = clampPercent(local.percent)
    // Byte 100 is a delivery milestone, not completion; only the server decides.
    return Object.freeze({ mode: 'local' as const, percent, complete: false })
  }
  // A cancelled batch published nothing, and an expired batch that never
  // committed a result published nothing either: no transfer percentage can be
  // established for them, and 0% is not invented. An expired batch that DID
  // publish keeps its authoritative record below.
  const withoutPublication = batch.status === IngestionBatchStatus.CANCELLED ||
    (batch.status === IngestionBatchStatus.EXPIRED && batch.result === null)
  if (withoutPublication) {
    return Object.freeze({ mode: 'unestablished' as const, complete: false })
  }
  // A completed batch is the only terminal state that proves 100%. Every other
  // terminal batch keeps the producer's recorded percentage: an expired batch
  // that already committed its result was expired at that recorded progress,
  // and a failed one is authoritative from its own progress too.
  const percent = batch.status === IngestionBatchStatus.COMPLETED
    ? 100
    : clampPercent(batch.progress)
  return Object.freeze({ mode: 'authoritative' as const, percent, complete: percent === 100 })
}

/**
 * A single progress line that keeps the two channels visibly distinct.
 *
 * Only a genuine local byte ledger is called `Transfer`. When this client holds
 * no ledger the producer's recorded ratio is the server channel alone, so the
 * line never relabels server progress as a transfer measurement. An
 * unestablished transfer has no percentage of its own and says exactly that.
 */
function progressLabel(transfer: BatchTransfer, server: BatchServerProgress): string {
  if (transfer.mode === 'unestablished') return UNESTABLISHED_TRANSFER_LABEL
  if (transfer.mode === 'local') return `Transfer ${transfer.percent}% \u00b7 server ${server.percent}%`
  return `server ${server.percent}%`
}

/**
 * The honest progress presentation for a report whose members are all prepared.
 *
 * `finalizing` is a state, not a measurement: the producer's overall percentage
 * stops rising once preparation is complete, while publication can still take
 * most of the run. This is a presentation-only projection over the view the
 * controller already published; it reads nothing and writes nothing.
 */
export type BatchFinalizationPresentation =
  | {
    readonly finalizing: true
    readonly notice: string
    readonly serverPercent: null
    readonly progressLine: string
  }
  | {
    readonly finalizing: false
    readonly notice: null
    readonly serverPercent: number
    readonly progressLine: string
  }

const FINALIZATION_NOTICE =
  'All files are prepared. The server is still finishing publication, and this step\'s progress is not measured.'

/**
 * Present the two progress channels truthfully for one reported status.
 *
 * A non-terminal `preparing`/`publishing` report whose positive member total is
 * entirely prepared is in finalization: the notice states only that observed
 * evidence, the server percentage is withheld (`serverPercent: null`), and the
 * progress line keeps the transfer channel alone. Every other report keeps the
 * projection's own `server.percent` and `progressLabel` unchanged.
 */
export function resolveFinalizationPresentation(view: BatchViewSuccess): BatchFinalizationPresentation {
  const finalizing = (view.status === IngestionBatchStatus.PREPARING ||
    view.status === IngestionBatchStatus.PUBLISHING) &&
    view.counts.total > 0 &&
    view.counts.prepared === view.counts.total
  if (!finalizing) {
    return Object.freeze({
      finalizing: false as const,
      notice: null,
      serverPercent: view.server.percent,
      progressLine: view.progressLabel,
    })
  }
  // Finalization has no measured server percentage. Only a genuine local byte
  // ledger survives as the transfer line; without one the projection states that
  // no transfer percentage is established instead of relabelling the server's
  // recorded ratio as a transfer measurement.
  const transferLine = view.transfer.mode === 'local'
    ? `Transfer ${view.transfer.percent}%`
    : UNESTABLISHED_TRANSFER_LABEL
  return Object.freeze({
    finalizing: true as const,
    notice: FINALIZATION_NOTICE,
    serverPercent: null,
    progressLine: transferLine,
  })
}

// ---------------------------------------------------------------------------
// Stage presentation
// ---------------------------------------------------------------------------

/** The human wording of one server stage, never a state machine. */
const STAGE_LABELS: Readonly<Record<BatchStage, string>> = Object.freeze({
  admitting: 'admitting the batch',
  queued: 'queued',
  preparing: 'preparing files',
  finalizing: 'finalizing publication',
  awaiting_confirmation: 'awaiting your confirmation',
})

/** One measured stage duration: completed spans are frozen, the current ticks. */
export interface BatchStageDuration {
  readonly stage: BatchStage
  /** The stage's own human wording, without the `Server:` prefix. */
  readonly label: string
  readonly startedAt: string
  readonly endedAt: string | null
  /** The frozen measured duration; `null` when the instants cannot be parsed. */
  readonly durationMs: number | null
  /** Always true: this list carries only spans the server already closed. */
  readonly complete: boolean
}

/**
 * The truthful stage presentation of one published view.
 *
 * `hasStage` is the 178 fence: when the server published no stage (a legacy row,
 * a terminal batch or a stalled lease) every new field is empty and the caller
 * keeps its pre-existing phase and indeterminate-finalization presentation. When
 * a stage is present, every duration is a measured quantity: server instants for
 * the span, plus the local tick since this view's observation anchor. Nothing
 * here is estimated or extrapolated.
 */
export interface BatchStagePresentation {
  readonly hasStage: boolean
  /** The chip wording for the current stage, or `null` on the fallback path. */
  readonly label: string | null
  /** The current stage's locally ticking measured elapsed, or `null`. */
  readonly currentElapsedMs: number | null
  /** Completed stages of this attempt with frozen durations, in server order. */
  readonly completed: readonly BatchStageDuration[]
  /** Total measured elapsed since the batch was created, or `null`. */
  readonly overallElapsedMs: number | null
}

/**
 * A measured duration in a short, operator-readable form.
 *
 * This is formatting, not measurement: the value is the millisecond quantity the
 * caller measured, rounded down to the nearest displayed second.
 */
export function formatDuration(ms: number): string {
  if (!Number.isFinite(ms) || ms <= 0) return '0s'
  const totalSeconds = Math.floor(ms / 1000)
  const seconds = totalSeconds % 60
  const minutes = Math.floor(totalSeconds / 60) % 60
  const hours = Math.floor(totalSeconds / 3600)
  if (hours > 0) return `${String(hours)}h ${String(minutes).padStart(2, '0')}m`
  if (minutes > 0) return `${String(minutes)}m ${String(seconds).padStart(2, '0')}s`
  return `${String(seconds)}s`
}

function instantMs(value: string | null | undefined): number | null {
  if (typeof value !== 'string') return null
  const parsed = Date.parse(value)
  return Number.isFinite(parsed) ? parsed : null
}

/**
 * The server-clock instant this view estimates for the injected clock's `now`.
 *
 * The anchor is the pair this view already carries: the producer's
 * `server_time` and the injected clock read `at` taken for the same observation.
 * Subtracting the two clocks on the producer's own basis and adding only the
 * local tick since the observation is exactly the `admission_deadline` pattern:
 * no host skew, no rebasing on a later read, no extra network work.
 */
function measuredServerNow(
  view: BatchViewSuccess,
  now: number,
  frozen = false,
): number | null {
  const serverMs = instantMs(view.serverTime)
  const anchorMs = instantMs(view.at)
  if (serverMs === null || anchorMs === null) return null
  // A non-healthy observation has no current server reading: the best
  // supported value is the server instant already accepted at `view.at`.
  if (frozen) return serverMs
  if (!Number.isFinite(now)) return null
  return serverMs + Math.max(0, now - anchorMs)
}

function completedStageSpan(span: BatchStageSpan & { ended_at: string }): BatchStageDuration {
  const startedMs = instantMs(span.started_at)
  const endedMs = instantMs(span.ended_at)
  const durationMs = startedMs !== null && endedMs !== null && endedMs >= startedMs
    ? endedMs - startedMs
    : null
  return Object.freeze({
    stage: span.stage,
    label: STAGE_LABELS[span.stage],
    startedAt: span.started_at,
    endedAt: span.ended_at,
    durationMs,
    complete: true,
  })
}

const NO_STAGE_PRESENTATION: BatchStagePresentation = Object.freeze({
  hasStage: false,
  label: null,
  currentElapsedMs: null,
  completed: Object.freeze([]),
  overallElapsedMs: null,
})

/**
 * Present one view's server stages with locally ticking measured durations.
 *
 * PURE. It reads only the view, the caller's injected clock and the optional
 * observation signal, never the network or a timer. `now` is the current
 * reading of the same injected clock that produced `view.at`; the elapsed
 * values are the server's own span instants plus the local tick since this
 * observation while the signal is healthy. A non-healthy signal freezes active
 * elapsed at `view.at`, and an omitted signal keeps the existing ticking
 * behaviour for callers that own no observation state. Closed spans are read
 * independently of `view.stage`, so a terminal batch whose current stage is
 * gone still exposes its frozen durations. With neither a current stage nor a
 * closed span the result remains the empty 178 fallback.
 */
export function resolveStagePresentation(
  view: BatchViewSuccess,
  now: number,
  observationSignal?: 'healthy' | 'transient' | 'transport_unknown' | null,
): BatchStagePresentation {
  const closed = view.stages.filter(
    (span): span is BatchStageSpan & { ended_at: string } => span.ended_at != null,
  )
  if (view.stage === null && closed.length === 0) return NO_STAGE_PRESENTATION
  const frozen = observationSignal !== undefined && observationSignal !== 'healthy'
  const tick = measuredServerNow(view, now, frozen)
  const openSpan = view.stage === null
    ? undefined
    : view.stages.find((span) => span.ended_at == null && span.stage === view.stage)
  const currentStartedMs = view.stage === null
    ? null
    : instantMs(view.stageStartedAt ?? openSpan?.started_at ?? null)
  const currentElapsedMs = view.stage !== null &&
    currentStartedMs !== null && tick !== null && tick >= currentStartedMs
    ? tick - currentStartedMs
    : null
  const completed = closed.map((span) => completedStageSpan(span))
  const overallStartMs = instantMs(view.createdAt ?? view.stages[0]?.started_at ?? null)
  const finishedMs = instantMs(view.finishedAt)
  const overallEndMs = finishedMs ?? (view.terminal ? null : tick)
  const overallElapsedMs = overallStartMs !== null && overallEndMs !== null && overallEndMs >= overallStartMs
    ? overallEndMs - overallStartMs
    : null
  return Object.freeze({
    hasStage: true,
    label: view.stage === null ? null : `Server: ${STAGE_LABELS[view.stage]}`,
    currentElapsedMs,
    completed: Object.freeze(completed),
    overallElapsedMs,
  })
}

function memberView(
  entry: BatchMemberStatus,
  file: File | null,
): BatchMemberView {
  const decoded = decodeMemberStatusCode(entry.status)
  return Object.freeze({
    memberId: entry.id,
    ordinal: entry.ordinal,
    filename: entry.filename,
    extension: entry.extension,
    status: entry.status,
    code: decoded.code,
    transferred: decoded.transferred,
    counts: entry.counts,
    failure: entry.error,
    blankNumericCells: entry.blank_numeric_cells ?? null,
    preparingStartedAt: entry.preparing_started_at ?? null,
    preparedAt: entry.prepared_at ?? null,
    compressedBytes: entry.compressed_bytes ?? null,
    file,
  })
}

/**
 * Project one reported status into the immutable view every surface renders.
 *
 * Authority and generation fencing stay with the controller (015/016): this is
 * a pure function of the status it is given. It refuses — rather than papering
 * over — a report that claims a completed member or publication the batch
 * status itself did not reach.
 */
export function resolveBatchView(input: BatchViewInput): BatchViewResult {
  const { batch } = input
  const at = new Date(input.now()).toISOString()
  const decoded = decodeBatchStatusCode(batch.status)

  const contradictions: BatchContradiction[] = []
  for (const entry of batch.members) {
    if (entry.status === IngestionMemberStatus.COMPLETED && !decoded.terminal) {
      contradictions.push({ kind: 'completed_member', memberId: entry.id })
    }
  }
  if (batch.result !== null && !decoded.terminal) {
    contradictions.push({ kind: 'result', memberId: null })
  }
  if (contradictions.length > 0) return contradictionRefusal(contradictions)

  const failedMembers = batch.members.filter((entry) => entry.status === IngestionMemberStatus.FAILED)
  const completedMembers = batch.members.filter((entry) => entry.status === IngestionMemberStatus.COMPLETED)
  const firstFailure = batch.error ?? failedMembers[0]?.error ?? null
  const failureSource: BatchViewSuccess['failureSource'] = batch.error !== null
    ? 'batch'
    : failedMembers[0]?.error
      ? 'member'
      : null

  const loadReady = isLoadEnabled(batch, input.currentGeneration ?? batch.generation) &&
    (input.overlap === undefined || input.overlap === null || input.overlap.loadOwed)
  const result: BatchResultView | null = batch.result === null
    ? null
    : {
      counts: batch.result.counts,
      published_revision: batch.result.published_revision,
      incoming_dates: [...batch.result.incoming_dates],
    }

  const cleanupNotice = batch.cleanup_status === IngestionCleanupStatus.FAILED ? notice('cleanup_failed') : null
  const cleanup: BatchCleanupView = {
    status: batch.cleanup_status,
    terminal: batch.cleanup_status === IngestionCleanupStatus.COMPLETED ||
      batch.cleanup_status === IngestionCleanupStatus.FAILED,
    failure: batch.cleanup_error,
    notice: cleanupNotice,
  }

  const delivery: BatchDeliveryView = {
    state: batch.delivery_uncertain === null ? 'unobserved' : batch.delivery_uncertain ? 'unverified' : 'observed',
  }

  const notices: BatchNotice[] = []
  if (input.overlap !== undefined && input.overlap !== null) {
    if (input.overlap.level === 'date_overlap' && input.overlap.confirmationRequired) {
      // Date-only warning: shared represented dates may duplicate data until the
      // user appends anyway or cancels the upload.
      notices.push(notice('overlap_date_warning'))
    } else if (input.overlap.level === 'key_overlap' && input.overlap.confirmationRequired) {
      // Key warning: a key match stops until the user appends anyway or cancels.
      notices.push(notice('overlap_warning'))
    } else if (input.overlap.level === 'date_overlap') {
      // Informational date notice only when no confirmation is required.
      notices.push(notice('overlap_notice'))
    }
  }
  if (batch.result !== null && batch.result.counts.eligible_rows === 0) {
    notices.push(notice('zero_eligible'))
  }
  // A preparation data-quality observation never blocks: it is published beside
  // the phase and the controls, which keep their own enabling state.
  notices.push(...blankCellNotices(batch.members))
  if (delivery.state === 'unverified') notices.push(notice('delivery_unverified'))
  if (cleanupNotice) notices.push(cleanupNotice)

  const history: BatchHistoryEntry[] = [{
    status: batch.status,
    generation: batch.generation,
    at,
    kind: batch.status === IngestionBatchStatus.ADMITTING && !decoded.terminal
      ? 'started'
      : (decoded.terminal ? 'ended' : 'observed'),
  }]

  const counts = {
    total: batch.members.length,
    uploaded: batch.uploaded_members,
    prepared: batch.prepared_members,
    completed: completedMembers.length,
    failed: failedMembers.length,
  }
  const transfer = transferFor(batch, input.transfer)
  const server: BatchServerProgress = {
    percent: clampPercent(batch.progress),
    uploaded: batch.uploaded_members,
    prepared: batch.prepared_members,
    total: batch.members.length,
  }

  const view: BatchViewSuccess = {
    ok: true as const,
    batchId: batch.id,
    generation: batch.generation,
    status: batch.status,
    phase: decoded.phase,
    code: decoded.code,
    terminal: decoded.terminal,
    completed: batch.status === IngestionBatchStatus.COMPLETED,
    load: loadReady
      ? { generation: batch.generation, warning_revision: batch.warning_revision ?? 0 }
      : null,
    loadEnabled: loadReady,
    stopEnabled: isStopEnabled(batch),
    retryable: decoded.terminal || batch.status === IngestionBatchStatus.AWAITING_CONFIRMATION,
    transfer,
    server,
    progressLabel: progressLabel(transfer, server),
    stage: batch.stage ?? null,
    stageStartedAt: batch.stage_started_at ?? null,
    stages: Object.freeze([...(batch.stages ?? [])]),
    createdAt: batch.created_at ?? null,
    finishedAt: batch.finished_at ?? null,
    attempts: batch.attempts ?? null,
    serverTime: batch.server_time,
    counts,
    members: batch.members.map((entry) =>
      memberView(entry, input.fileForMemberId?.(entry.id) ?? null)),
    result,
    cleanup,
    delivery,
    failure: {
      code: firstFailure?.code ?? null,
      detail: firstFailure?.detail ?? null,
    },
    failureSource,
    notices,
    history,
    at,
  }
  return deepFreeze(view)
}

// ---------------------------------------------------------------------------
// Import Monitor projection
// ---------------------------------------------------------------------------

/** The observation signal that decides whether active elapsed may still tick. */
export type ImportMonitorObservationSignal =
  | 'healthy'
  | 'transient'
  | 'transport_unknown'
  | null

/** Why the demand-driven read loop is not running. */
export type ImportMonitorObservationStop =
  | 'terminal'
  | 'transient_exhausted'
  | 'budget'
  | 'not_found'
  | 'forbidden'
  | 'hidden'
  | 'disposed'
  | 'revoked'

/** One retained local transfer ledger entry, by draft and accepted member. */
export interface ImportMonitorTransferInput {
  readonly ordinal: number
  readonly draftId: string
  readonly memberId: string | null
  readonly state: 'not_sent' | 'uploading' | 'transferred' | 'failed' | 'uncertain'
  readonly percent: number | null
}

/** The observation state the projection may read; it never reads a server. */
export interface ImportMonitorObservationInput {
  readonly signal: ImportMonitorObservationSignal
  readonly stop: ImportMonitorObservationStop | null
  readonly reads: number
  readonly retries: number
}

/**
 * The accepted controller snapshot fields the Import Monitor projection reads.
 *
 * A live `ManagedBatchSnapshot` is structurally assignable: its `view`,
 * `draft`, `transfer` and `observation` carry every required field. The
 * projection reads nothing else from the snapshot and creates no new source.
 */
export interface ImportMonitorSnapshotInput {
  readonly view: BatchViewResult | null
  readonly draft: readonly BatchDraftMember[]
  readonly transfer: readonly ImportMonitorTransferInput[]
  readonly observation: ImportMonitorObservationInput
}

export type ImportMonitorTransferState =
  | 'pending'
  | 'active'
  | 'completed'
  | 'failed'
  | 'uncertain'
  | 'unavailable'

export interface ImportMonitorRowTransfer {
  readonly state: ImportMonitorTransferState
  /** Last local byte percentage, or `null` when none was reported. */
  readonly percent: number | null
  /** True when the state comes from the retained local ledger or File. */
  readonly local: boolean
  /** True when the authoritative member state proves the server holds bytes. */
  readonly serverConfirmed: boolean
}

export type ImportMonitorPreparationState =
  | 'pending'
  | 'active'
  | 'completed'
  | 'failed'

export interface ImportMonitorRowPreparation {
  readonly state: ImportMonitorPreparationState
  /** The server member status, or `null` for a draft not yet admitted. */
  readonly status: IngestionMemberStatus | null
  readonly transferred: boolean
  readonly startedAt: string | null
  readonly finishedAt: string | null
  /** Frozen finished duration or anchored active elapsed; `null` when unmeasured. */
  readonly elapsedMs: number | null
}

export interface ImportMonitorRow {
  /** Stable row identity: `member:<id>` or `draft:<id>`, never a basename. */
  readonly key: string
  readonly draftId: string | null
  readonly memberId: string | null
  readonly ordinal: number
  readonly filename: string
  readonly extension: FileExtensionEnum
  readonly transfer: ImportMonitorRowTransfer
  readonly preparation: ImportMonitorRowPreparation
  /** Selected local `File.size` while its File is retained; `null` otherwise. */
  readonly selectedBytes: number | null
  /** Observed stored/uploaded compressed bytes; `null` when unobserved, never 0. */
  readonly storedBytes: number | null
  readonly counts: BatchCounts | null
  readonly failure: BatchFailure | null
  readonly blankNumericCells: BlankNumericCellDiagnostics | null
}

export interface ImportMonitorCounts {
  readonly total: number
  readonly uploaded: number
  readonly prepared: number
  readonly completed: number
  readonly failed: number
}

/** A complete-only byte total: never a partial sum presented as a total. */
export interface ImportMonitorByteTotal {
  readonly bytes: number | null
  readonly complete: boolean
  readonly observed: number
  readonly total: number
}

export type ImportMonitorPublicationState =
  | 'unavailable'
  | 'indeterminate'
  | 'committed'
  | 'not_published'

export interface ImportMonitorPublication {
  readonly state: ImportMonitorPublicationState
  readonly settled: boolean
  readonly publishedRevision: number | null
  readonly counts: BatchCounts | null
}

export interface ImportMonitorQuality {
  readonly counts: BatchCounts | null
  readonly eligibleProportion: number | null
  readonly sourceRows: number | null
  readonly eligibleRows: number | null
  readonly excludedRows: number | null
  readonly aggregateRows: number | null
}

export interface ImportMonitorStagePerformance {
  readonly stage: BatchStage
  readonly label: string
  readonly durationMs: number
}

export interface ImportMonitorPerformance {
  /** Closed measured service stages; user confirmation wait is excluded. */
  readonly measured: readonly ImportMonitorStagePerformance[]
  readonly slowest: ImportMonitorStagePerformance | null
  readonly serviceMeasuredMs: number | null
  /** Measured user action-required wait, kept apart from service time. */
  readonly userWaitMs: number | null
}

export interface ImportMonitorAttempts {
  /** Recorded claim count including the current claim; `null` when unknown. */
  readonly recorded: number | null
  readonly multipleClaims: boolean
  /** Past-attempt timings are not persisted; always unavailable. */
  readonly pastAttemptTimingsAvailable: false
  /** Spans are observed timing, never a complete per-attempt history. */
  readonly spansFormCompleteAttemptHistory: false
  /** A preserved confirmation pause can precede a later attempt's spans. */
  readonly confirmationPauseCaveat: 'preserved_confirmation_pause_possible'
}

export interface ImportMonitorTiming {
  readonly createdAt: string | null
  readonly finishedAt: string | null
  readonly serverTime: string | null
  readonly observedAt: string | null
  readonly stage: BatchStage | null
  readonly stageStartedAt: string | null
  /** True when active elapsed is frozen at `observedAt` on a stale observation. */
  readonly frozen: boolean
  readonly overallElapsedMs: number | null
  readonly currentStageElapsedMs: number | null
}

export interface ImportMonitorActionRequired {
  readonly active: boolean
  readonly confirmation: boolean
  readonly startedAt: string | null
  readonly elapsedMs: number | null
}

export type ImportMonitorStageState =
  | 'active'
  | 'completed'
  | 'failed'
  | 'pending'
  | 'skipped'
  | 'action_required'

export interface ImportMonitorStageStep {
  readonly stage: BatchStage
  readonly label: string
  readonly state: ImportMonitorStageState
  readonly startedAt: string | null
  readonly endedAt: string | null
  /** Frozen closed-span duration, or `null` when unmeasured/absent. */
  readonly durationMs: number | null
  /** Frozen duration or anchored active elapsed, or `null` when unmeasured. */
  readonly elapsedMs: number | null
  /**
   * True only for an observed or active user-confirmation wait: never part of
   * service-time comparison and never set on a skipped or pending step.
   */
  readonly userWait: boolean
  /** True when local transfer and server admission were active together. */
  readonly overlapsTransfer: boolean
}

export interface ImportMonitorStages {
  /** True when the server published stage evidence (a stage or spans). */
  readonly supported: boolean
  readonly steps: readonly ImportMonitorStageStep[]
  readonly admissionTransferOverlap: boolean
}

/**
 * The local transfer summary kept separate from server intervals.
 *
 * The retained ledger reports byte progress and states but stores no start or
 * end timestamp, so a measured local duration is unavailable and is never
 * synthesized by subtracting database-clock instants.
 */
export interface ImportMonitorLocalTransfer {
  /** Local byte percentage when the accepted view carries a local ledger. */
  readonly percent: number | null
  readonly durationMs: null
  readonly durationUnavailable: true
  readonly durationUnavailableReason: 'no_local_timestamps'
  /** True when server admission and local transfer were active together. */
  readonly admissionOverlaps: boolean
}

export interface ImportMonitorProjection {
  readonly batchId: string | null
  readonly generation: number | null
  readonly status: IngestionBatchStatus | null
  readonly phase: BatchPhase | null
  readonly code: BatchStatusCode | null
  readonly terminal: boolean | null
  readonly attempts: ImportMonitorAttempts
  readonly timing: ImportMonitorTiming
  readonly stages: ImportMonitorStages
  readonly localTransfer: ImportMonitorLocalTransfer
  readonly rows: readonly ImportMonitorRow[]
  readonly counts: ImportMonitorCounts | null
  readonly bytes: {
    readonly selected: ImportMonitorByteTotal
    readonly stored: ImportMonitorByteTotal
  }
  readonly publication: ImportMonitorPublication
  readonly quality: ImportMonitorQuality
  readonly performance: ImportMonitorPerformance
  readonly actionRequired: ImportMonitorActionRequired
}

const MONITOR_STAGE_ORDER: readonly BatchStage[] = Object.freeze([
  'admitting',
  'queued',
  'preparing',
  'awaiting_confirmation',
  'finalizing',
])

const MISSING_ELAPSED: ImportMonitorRowPreparation = Object.freeze({
  state: 'pending',
  status: null,
  transferred: false,
  startedAt: null,
  finishedAt: null,
  elapsedMs: null,
})

function monitorSpanDuration(
  startedAt: string | null | undefined,
  endedAt: string | null | undefined,
): number | null {
  const startedMs = instantMs(startedAt)
  const endedMs = instantMs(endedAt)
  if (startedMs === null || endedMs === null || endedMs < startedMs) return null
  return endedMs - startedMs
}

function monitorActiveElapsed(
  startedAt: string | null | undefined,
  serverNow: number | null,
): number | null {
  const startedMs = instantMs(startedAt)
  if (startedMs === null || serverNow === null || serverNow < startedMs) return null
  return serverNow - startedMs
}

function monitorObservationFrozen(
  observation: ImportMonitorObservationInput,
): boolean {
  return observation.signal !== 'healthy'
}

function monitorServerNow(
  view: BatchViewSuccess | null,
  observation: ImportMonitorObservationInput,
  now: number,
): number | null {
  if (view === null) return null
  return measuredServerNow(view, now, monitorObservationFrozen(observation))
}

function monitorPreparationState(
  status: IngestionMemberStatus,
): ImportMonitorPreparationState {
  switch (status) {
    case IngestionMemberStatus.DECLARED:
    case IngestionMemberStatus.UPLOADED:
      return 'pending'
    case IngestionMemberStatus.PREPARING:
      return 'active'
    case IngestionMemberStatus.PREPARED:
    case IngestionMemberStatus.COMPLETED:
      return 'completed'
    case IngestionMemberStatus.FAILED:
      return 'failed'
  }
}

function monitorTransferState(
  state: ImportMonitorTransferInput['state'],
): ImportMonitorTransferState {
  switch (state) {
    case 'not_sent':
      return 'pending'
    case 'uploading':
      return 'active'
    case 'transferred':
      return 'completed'
    case 'failed':
      return 'failed'
    case 'uncertain':
      return 'uncertain'
  }
}

function monitorPreparation(
  member: BatchMemberView,
  serverNow: number | null,
): ImportMonitorRowPreparation {
  const state = monitorPreparationState(member.status)
  const elapsedMs = state === 'active'
    ? monitorActiveElapsed(member.preparingStartedAt, serverNow)
    : state === 'completed' || state === 'failed'
      ? monitorSpanDuration(member.preparingStartedAt, member.preparedAt)
      : null
  return Object.freeze({
    state,
    status: member.status,
    transferred: decodeMemberStatusCode(member.status).transferred,
    startedAt: member.preparingStartedAt,
    finishedAt: member.preparedAt,
    elapsedMs,
  })
}

function monitorTransferFromLedger(
  transfer: ImportMonitorTransferInput,
  serverConfirmed: boolean,
): ImportMonitorRowTransfer {
  return Object.freeze({
    state: monitorTransferState(transfer.state),
    percent: transfer.percent === null ? null : clampPercent(transfer.percent),
    local: true,
    serverConfirmed,
  })
}

function monitorMemberRow(
  member: BatchMemberView,
  draft: BatchDraftMember | null,
  transfer: ImportMonitorTransferInput | null,
  serverNow: number | null,
): ImportMonitorRow {
  return Object.freeze({
    key: `member:${member.memberId}`,
    draftId: draft?.id ?? transfer?.draftId ?? null,
    memberId: member.memberId,
    ordinal: member.ordinal,
    filename: member.filename,
    extension: member.extension,
    transfer: transfer === null
      ? Object.freeze({
        state: 'unavailable' as const,
        percent: null,
        local: false,
        serverConfirmed: decodeMemberStatusCode(member.status).transferred,
      })
      : monitorTransferFromLedger(
        transfer,
        decodeMemberStatusCode(member.status).transferred,
      ),
    preparation: monitorPreparation(member, serverNow),
    selectedBytes: draft === null ? null : draft.file.size,
    storedBytes: member.compressedBytes,
    counts: member.counts,
    failure: member.failure,
    blankNumericCells: member.blankNumericCells,
  })
}

function monitorDraftRow(
  draft: BatchDraftMember,
  transfer: ImportMonitorTransferInput | null,
): ImportMonitorRow {
  return Object.freeze({
    key: `draft:${draft.id}`,
    draftId: draft.id,
    memberId: transfer?.memberId ?? null,
    ordinal: draft.ordinal,
    filename: draft.filename,
    extension: draft.extension,
    transfer: transfer === null
      ? Object.freeze({
        state: 'pending' as const,
        percent: null,
        local: true,
        serverConfirmed: false,
      })
      : monitorTransferFromLedger(transfer, false),
    preparation: MISSING_ELAPSED,
    selectedBytes: draft.file.size,
    storedBytes: null,
    counts: null,
    failure: null,
    blankNumericCells: null,
  })
}

function monitorRows(
  view: BatchViewSuccess | null,
  draft: readonly BatchDraftMember[],
  transfer: readonly ImportMonitorTransferInput[],
  serverNow: number | null,
): ImportMonitorRow[] {
  const draftById = new Map(draft.map((entry) => [entry.id, entry]))
  const draftByOrdinal = new Map(draft.map((entry) => [entry.ordinal, entry]))
  const transferByMemberId = new Map<string, ImportMonitorTransferInput>()
  const transferByDraftId = new Map<string, ImportMonitorTransferInput>()
  const transferByOrdinal = new Map<number, ImportMonitorTransferInput>()
  for (const entry of transfer) {
    if (entry.memberId !== null) transferByMemberId.set(entry.memberId, entry)
    transferByDraftId.set(entry.draftId, entry)
    transferByOrdinal.set(entry.ordinal, entry)
  }
  const usedDraftIds = new Set<string>()
  const rows: ImportMonitorRow[] = []
  if (view !== null) {
    for (const member of view.members) {
      let matched = transferByMemberId.get(member.memberId) ?? null
      if (matched === null) {
        const byOrdinal = transferByOrdinal.get(member.ordinal) ?? null
        if (byOrdinal !== null &&
          (byOrdinal.memberId === null || byOrdinal.memberId === member.memberId)) {
          matched = byOrdinal
        }
      }
      let draftEntry = matched === null ? null : draftById.get(matched.draftId) ?? null
      if (draftEntry === null && matched === null) {
        const ordinalDraft = draftByOrdinal.get(member.ordinal) ?? null
        if (ordinalDraft !== null && !usedDraftIds.has(ordinalDraft.id)) {
          draftEntry = ordinalDraft
        }
      }
      if (draftEntry !== null) usedDraftIds.add(draftEntry.id)
      rows.push(monitorMemberRow(member, draftEntry, matched, serverNow))
    }
  }
  for (const entry of draft) {
    if (usedDraftIds.has(entry.id)) continue
    const ledger = transferByDraftId.get(entry.id) ?? null
    rows.push(monitorDraftRow(entry, ledger))
  }
  rows.sort((left, right) => {
    if (left.ordinal !== right.ordinal) return left.ordinal - right.ordinal
    return left.key < right.key ? -1 : left.key > right.key ? 1 : 0
  })
  return rows
}

function monitorByteTotal(values: readonly (number | null)[]): ImportMonitorByteTotal {
  let observed = 0
  let sum = 0
  for (const value of values) {
    if (value === null || !Number.isFinite(value)) continue
    observed += 1
    sum += value
  }
  const total = values.length
  const complete = total > 0 && observed === total
  return Object.freeze({
    bytes: complete ? sum : null,
    complete,
    observed,
    total,
  })
}

function monitorPublication(view: BatchViewSuccess | null): ImportMonitorPublication {
  if (view === null) {
    return Object.freeze({
      state: 'unavailable' as const,
      settled: false,
      publishedRevision: null,
      counts: null,
    })
  }
  if (!view.terminal) {
    return Object.freeze({
      state: 'indeterminate' as const,
      settled: false,
      publishedRevision: null,
      counts: null,
    })
  }
  if (view.result !== null) {
    return Object.freeze({
      state: 'committed' as const,
      settled: true,
      publishedRevision: view.result.published_revision,
      counts: Object.freeze({ ...view.result.counts }),
    })
  }
  if (view.status === IngestionBatchStatus.COMPLETED) {
    return Object.freeze({
      state: 'unavailable' as const,
      settled: true,
      publishedRevision: null,
      counts: null,
    })
  }
  return Object.freeze({
    state: 'not_published' as const,
    settled: true,
    publishedRevision: null,
    counts: null,
  })
}

function monitorQuality(
  publication: ImportMonitorPublication,
): ImportMonitorQuality {
  if (publication.state !== 'committed' || publication.counts === null) {
    return Object.freeze({
      counts: null,
      eligibleProportion: null,
      sourceRows: null,
      eligibleRows: null,
      excludedRows: null,
      aggregateRows: null,
    })
  }
  const counts = publication.counts
  return Object.freeze({
    counts,
    eligibleProportion: counts.source_rows > 0
      ? counts.eligible_rows / counts.source_rows
      : null,
    sourceRows: counts.source_rows,
    eligibleRows: counts.eligible_rows,
    excludedRows: counts.excluded_rows,
    aggregateRows: counts.aggregate_rows,
  })
}

function monitorUntimedStep(
  stage: BatchStage,
  state: ImportMonitorStageState,
): ImportMonitorStageStep {
  return Object.freeze({
    stage,
    label: STAGE_LABELS[stage],
    state,
    startedAt: null,
    endedAt: null,
    durationMs: null,
    elapsedMs: null,
    userWait: false,
    overlapsTransfer: false,
  })
}

function monitorStages(
  view: BatchViewSuccess | null,
  rows: readonly ImportMonitorRow[],
  serverNow: number | null,
): ImportMonitorStages {
  if (view === null || (view.stage === null && view.stages.length === 0)) {
    return Object.freeze({
      supported: false,
      steps: Object.freeze([]),
      admissionTransferOverlap: false,
    })
  }
  const transferActive = rows.some((row) => row.transfer.state === 'active')
  const admissionActive = !view.terminal &&
    (view.status === IngestionBatchStatus.ADMITTING || view.stage === 'admitting')
  const admissionTransferOverlap = admissionActive && transferActive
  const steps: ImportMonitorStageStep[] = []
  const observedStages = new Set<BatchStage>()
  for (const span of view.stages) {
    const endedAt = span.ended_at ?? null
    const open = endedAt === null
    const state: ImportMonitorStageState = open
      ? (span.stage === 'awaiting_confirmation' ? 'action_required' : 'active')
      : 'completed'
    const durationMs = open
      ? null
      : monitorSpanDuration(span.started_at, endedAt)
    steps.push(Object.freeze({
      stage: span.stage,
      label: STAGE_LABELS[span.stage],
      state,
      startedAt: span.started_at,
      endedAt,
      durationMs,
      elapsedMs: open ? monitorActiveElapsed(span.started_at, serverNow) : durationMs,
      userWait: span.stage === 'awaiting_confirmation',
      overlapsTransfer: span.stage === 'admitting' && admissionTransferOverlap,
    }))
    observedStages.add(span.stage)
  }
  if (view.stage !== null &&
    !steps.some((step) => step.stage === view.stage && step.endedAt === null)) {
    const stage = view.stage
    steps.push(Object.freeze({
      stage,
      label: STAGE_LABELS[stage],
      state: stage === 'awaiting_confirmation' ? 'action_required' as const : 'active' as const,
      startedAt: view.stageStartedAt,
      endedAt: null,
      durationMs: null,
      elapsedMs: monitorActiveElapsed(view.stageStartedAt, serverNow),
      userWait: stage === 'awaiting_confirmation',
      overlapsTransfer: stage === 'admitting' && admissionTransferOverlap,
    }))
    observedStages.add(stage)
  }
  if (view.status === IngestionBatchStatus.FAILED && steps.length > 0) {
    const last = steps[steps.length - 1]
    if (last !== undefined) {
      steps[steps.length - 1] = Object.freeze({ ...last, state: 'failed' as const })
    }
  }
  const observedIndexes = [...observedStages]
    .map((stage) => MONITOR_STAGE_ORDER.indexOf(stage))
    .filter((index) => index >= 0)
  const latestIndex = observedIndexes.length > 0 ? Math.max(...observedIndexes) : -1
  if (view.terminal) {
    for (const stage of MONITOR_STAGE_ORDER) {
      if (observedStages.has(stage)) continue
      const index = MONITOR_STAGE_ORDER.indexOf(stage)
      const skipped = index > latestIndex || stage === 'awaiting_confirmation'
      if (!skipped) continue
      const step = monitorUntimedStep(stage, 'skipped')
      if (stage === 'awaiting_confirmation') {
        const finalizingIndex = steps.findIndex((entry) => entry.stage === 'finalizing')
        if (finalizingIndex >= 0) steps.splice(finalizingIndex, 0, step)
        else steps.push(step)
      } else {
        steps.push(step)
      }
    }
  } else if (view.stage !== null) {
    const currentIndex = MONITOR_STAGE_ORDER.indexOf(view.stage)
    for (const stage of MONITOR_STAGE_ORDER) {
      if (observedStages.has(stage) || stage === 'awaiting_confirmation') continue
      const index = MONITOR_STAGE_ORDER.indexOf(stage)
      if (index > currentIndex) steps.push(monitorUntimedStep(stage, 'pending'))
    }
  }
  return Object.freeze({
    supported: true,
    steps: Object.freeze(steps),
    admissionTransferOverlap,
  })
}

function monitorPerformance(
  stages: ImportMonitorStages,
): ImportMonitorPerformance {
  const measured: ImportMonitorStagePerformance[] = []
  for (const step of stages.steps) {
    if (step.userWait || step.durationMs === null) continue
    if (step.state === 'pending' || step.state === 'skipped') continue
    measured.push(Object.freeze({
      stage: step.stage,
      label: step.label,
      durationMs: step.durationMs,
    }))
  }
  let slowest: ImportMonitorStagePerformance | null = null
  let serviceMeasuredMs: number | null = measured.length > 0 ? 0 : null
  for (const entry of measured) {
    if (slowest === null || entry.durationMs > slowest.durationMs) slowest = entry
    serviceMeasuredMs = (serviceMeasuredMs ?? 0) + entry.durationMs
  }
  let userWaitMs: number | null = null
  for (const step of stages.steps) {
    if (!step.userWait || step.elapsedMs === null) continue
    if (step.state === 'pending' || step.state === 'skipped') continue
    userWaitMs = (userWaitMs ?? 0) + step.elapsedMs
  }
  return Object.freeze({
    measured: Object.freeze(measured),
    slowest,
    serviceMeasuredMs,
    userWaitMs,
  })
}

function monitorLocalTransfer(
  view: BatchViewSuccess | null,
  stages: ImportMonitorStages,
): ImportMonitorLocalTransfer {
  return Object.freeze({
    percent: view !== null && view.transfer.mode === 'local'
      ? view.transfer.percent
      : null,
    durationMs: null,
    durationUnavailable: true,
    durationUnavailableReason: 'no_local_timestamps',
    admissionOverlaps: stages.admissionTransferOverlap,
  })
}

function monitorTiming(
  view: BatchViewSuccess | null,
  observation: ImportMonitorObservationInput,
  serverNow: number | null,
): ImportMonitorTiming {
  if (view === null) {
    return Object.freeze({
      createdAt: null,
      finishedAt: null,
      serverTime: null,
      observedAt: null,
      stage: null,
      stageStartedAt: null,
      frozen: false,
      overallElapsedMs: null,
      currentStageElapsedMs: null,
    })
  }
  const createdMs = instantMs(view.createdAt ?? view.stages[0]?.started_at ?? null)
  const finishedMs = instantMs(view.finishedAt)
  const endMs = finishedMs ?? (view.terminal ? null : serverNow)
  const overallElapsedMs = createdMs !== null && endMs !== null && endMs >= createdMs
    ? endMs - createdMs
    : null
  const openSpan = view.stage === null
    ? undefined
    : view.stages.find((span) => span.ended_at == null && span.stage === view.stage)
  const stageStartedAt = view.stage === null
    ? null
    : view.stageStartedAt ?? openSpan?.started_at ?? null
  const currentStageElapsedMs = view.stage === null
    ? null
    : monitorActiveElapsed(stageStartedAt, serverNow)
  return Object.freeze({
    createdAt: view.createdAt,
    finishedAt: view.finishedAt,
    serverTime: view.serverTime,
    observedAt: view.at,
    stage: view.stage,
    stageStartedAt,
    frozen: monitorObservationFrozen(observation),
    overallElapsedMs,
    currentStageElapsedMs,
  })
}

function monitorActionRequired(
  view: BatchViewSuccess | null,
  stages: ImportMonitorStages,
): ImportMonitorActionRequired {
  const confirmation = view !== null &&
    view.status === IngestionBatchStatus.AWAITING_CONFIRMATION
  if (!confirmation) {
    return Object.freeze({
      active: false,
      confirmation: false,
      startedAt: null,
      elapsedMs: null,
    })
  }
  const waiting = stages.steps.find((step) =>
    step.stage === 'awaiting_confirmation' && step.endedAt === null)
  return Object.freeze({
    active: true,
    confirmation: true,
    startedAt: waiting?.startedAt ?? (view?.stage === 'awaiting_confirmation'
      ? view.stageStartedAt
      : null),
    elapsedMs: waiting?.elapsedMs ?? null,
  })
}

/**
 * Project the accepted managed batch view and the retained lane state into the
 * single typed Import Monitor presentation.
 *
 * PURE: it reads only its input and the injected `now`, sends nothing, starts
 * no timer and creates no second data source. The accepted view remains the
 * authority for server state, counters, publication and observations; the
 * retained draft/transfer ledger supplies selected local files and transfer
 * state while they exist. Unsupported or unmeasured values stay `null`.
 */
export function resolveImportMonitor(
  snapshot: ImportMonitorSnapshotInput,
  now: number,
): ImportMonitorProjection {
  const view = snapshot.view !== null && snapshot.view.ok === true
    ? snapshot.view
    : null
  const serverNow = monitorServerNow(view, snapshot.observation, now)
  const rows = monitorRows(view, snapshot.draft, snapshot.transfer, serverNow)
  const stages = monitorStages(view, rows, serverNow)
  const publication = monitorPublication(view)
  const recordedAttempts = view?.attempts ?? null
  const attempts: ImportMonitorAttempts = Object.freeze({
    recorded: recordedAttempts,
    multipleClaims: recordedAttempts !== null && recordedAttempts > 1,
    pastAttemptTimingsAvailable: false,
    spansFormCompleteAttemptHistory: false,
    confirmationPauseCaveat: 'preserved_confirmation_pause_possible',
  })
  const counts = view === null
    ? null
    : Object.freeze({ ...view.counts })
  return deepFreeze({
    batchId: view?.batchId ?? null,
    generation: view?.generation ?? null,
    status: view?.status ?? null,
    phase: view?.phase ?? null,
    code: view?.code ?? null,
    terminal: view === null ? null : view.terminal,
    attempts,
    timing: monitorTiming(view, snapshot.observation, serverNow),
    stages,
    localTransfer: monitorLocalTransfer(view, stages),
    rows,
    counts,
    bytes: {
      selected: monitorByteTotal(rows.map((row) => row.selectedBytes)),
      stored: monitorByteTotal(rows.map((row) => row.storedBytes)),
    },
    publication,
    quality: monitorQuality(publication),
    performance: monitorPerformance(stages),
    actionRequired: monitorActionRequired(view, stages),
  })
}

// ---------------------------------------------------------------------------
// Import Monitor diagnostics allowlist
// ---------------------------------------------------------------------------

/** One confirmed closed span in the copy-safe diagnostics payload. */
export interface ImportMonitorDiagnosticsSpan {
  readonly stage: BatchStage
  readonly started_at: string
  readonly ended_at: string
  readonly duration_ms: number | null
}

/**
 * The fixed copy-safe diagnostics payload.
 *
 * Every key is allowlisted: batch id, generation, lifecycle state, attempts,
 * confirmed timing and closed spans, confirmed counters/result, and stable
 * error/cleanup codes. Filenames, `draftId`, File objects and local sizes,
 * blank-cell columns/samples, raw detail/message text, overlap/load digests and
 * tuples, business dates and scope/auth identifiers have no path into it.
 */
export interface ImportMonitorDiagnosticsPayload {
  readonly batch_id: string | null
  readonly generation: number | null
  readonly status: IngestionBatchStatus | null
  readonly phase: BatchPhase | null
  readonly code: BatchStatusCode | null
  readonly terminal: boolean | null
  readonly attempts: number | null
  readonly timing: {
    readonly created_at: string | null
    readonly finished_at: string | null
    readonly server_time: string | null
    readonly observed_at: string | null
    readonly stage: BatchStage | null
    readonly stage_started_at: string | null
    readonly closed_spans: readonly ImportMonitorDiagnosticsSpan[]
  } | null
  readonly counts: ImportMonitorCounts | null
  readonly result: {
    readonly published_revision: number | null
    readonly counts: BatchCounts
  } | null
  readonly errors: {
    readonly batch_code: BatchFailure['code'] | null
    readonly cleanup_code: BatchFailure['code'] | null
    readonly cleanup_status: IngestionCleanupStatus | null
    readonly members: readonly {
      readonly ordinal: number
      readonly status: IngestionMemberStatus
      readonly error_code: BatchFailure['code'] | null
    }[]
  }
}

/** The lane snapshot the serializer is handed; only the view is allowlisted. */
export interface ImportMonitorDiagnosticsInput {
  readonly view: BatchViewResult | null
}

function emptyMonitorDiagnostics(): ImportMonitorDiagnosticsPayload {
  return deepFreeze({
    batch_id: null,
    generation: null,
    status: null,
    phase: null,
    code: null,
    terminal: null,
    attempts: null,
    timing: null,
    counts: null,
    result: null,
    errors: {
      batch_code: null,
      cleanup_code: null,
      cleanup_status: null,
      members: [],
    },
  })
}

/**
 * Serialize only the fixed diagnostics allowlist from the accepted view.
 *
 * PURE and deny-by-construction: it reads no filename, `draftId`, File, local
 * size, blank-cell detail, notice/detail/message text, overlap/load digest,
 * business date or scope/auth identifier, so none can be copied even when the
 * passed snapshot carries them.
 */
export function resolveImportMonitorDiagnostics(
  input: ImportMonitorDiagnosticsInput,
): ImportMonitorDiagnosticsPayload {
  const view = input.view !== null && input.view.ok === true ? input.view : null
  if (view === null) return emptyMonitorDiagnostics()
  const closedSpans = view.stages
    .filter((span): span is BatchStageSpan & { ended_at: string } => span.ended_at != null)
    .map((span) => Object.freeze({
      stage: span.stage,
      started_at: span.started_at,
      ended_at: span.ended_at,
      duration_ms: monitorSpanDuration(span.started_at, span.ended_at),
    }))
  return deepFreeze({
    batch_id: view.batchId,
    generation: view.generation,
    status: view.status,
    phase: view.phase,
    code: view.code,
    terminal: view.terminal,
    attempts: view.attempts,
    timing: {
      created_at: view.createdAt,
      finished_at: view.finishedAt,
      server_time: view.serverTime,
      observed_at: view.at,
      stage: view.stage,
      stage_started_at: view.stageStartedAt,
      closed_spans: Object.freeze(closedSpans),
    },
    counts: Object.freeze({ ...view.counts }),
    result: view.result === null
      ? null
      : Object.freeze({
        published_revision: view.result.published_revision,
        counts: Object.freeze({ ...view.result.counts }),
      }),
    errors: {
      batch_code: view.failureSource === 'batch' ? view.failure.code : null,
      cleanup_code: view.cleanup.failure?.code ?? null,
      cleanup_status: view.cleanup.status,
      members: Object.freeze(view.members.map((member) => Object.freeze({
        ordinal: member.ordinal,
        status: member.status,
        error_code: member.failure?.code ?? null,
      }))),
    },
  })
}
