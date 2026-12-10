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
  /** A Load is still owed: confirmation is required and not locally dismissed. */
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
  /** The user dismissed this exact report locally; no request was sent. */
  readonly dismissed: boolean
  /** The lane's own Load attempt is unresolved: no second Load may be sent. */
  readonly uncertain: boolean
}

/** The server report one status carries, before the local dismissal is applied. */
export interface BatchOverlapInput {
  /** The status the producer returned, or `null` when none is published. */
  batch: BatchStatus | null
  /** Digests the user dismissed locally in this session; never persisted. */
  dismissedDigests?: ReadonlySet<string>
  /** The lane's own Load attempt is unresolved. */
  uncertain?: boolean
}

/**
 * Build the overlap view of one reported status.
 *
 * The SERVER report is the authority: the level, counts, dates, digest and
 * `confirmation_required` all come from `batch.overlap`. The only client input
 * is the set of digests the user dismissed locally, which can hide a warning
 * for this session but can never make the server owe less. A confirmation is
 * owed only while the batch is stopped in `AWAITING_CONFIRMATION`.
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
  const confirmationRequired = awaiting &&
    report.confirmation_required === true &&
    level === 'key_overlap'
  const digest = report.digest
  const dismissed = input.dismissedDigests?.has(digest) === true
  const loadOwed = confirmationRequired && !dismissed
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
    dismissed,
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
  overlap_notice: ['info', 'The incoming dates overlap data that is already published; the values will be added.'],
  overlap_warning: ['warning', 'Some incoming rows match data that is already published; Append anyway adds the values. Use Reset + Load for replacement.'],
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
  /** How many executions preceded the current attempt, when reported. */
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
  cleanup: 'cleaning up',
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
function measuredServerNow(view: BatchViewSuccess, now: number): number | null {
  const serverMs = instantMs(view.serverTime)
  const anchorMs = instantMs(view.at)
  if (serverMs === null || anchorMs === null || !Number.isFinite(now)) return null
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
 * PURE. It reads only the view and the caller's injected clock, never the
 * network, a timer or a host clock. `now` is the current reading of the same
 * injected clock that produced `view.at`; the elapsed values are the server's
 * own span instants plus the local tick since this observation. When the server
 * published no `stage`, the result is the empty 178 fallback and the caller
 * keeps its existing presentation unchanged.
 */
export function resolveStagePresentation(
  view: BatchViewSuccess,
  now: number,
): BatchStagePresentation {
  if (view.stage === null) return NO_STAGE_PRESENTATION
  const tick = measuredServerNow(view, now)
  const openSpan = view.stages.find((span) => span.ended_at == null && span.stage === view.stage)
  const currentStartedMs = instantMs(view.stageStartedAt ?? openSpan?.started_at ?? null)
  const currentElapsedMs = currentStartedMs !== null && tick !== null && tick >= currentStartedMs
    ? tick - currentStartedMs
    : null
  const completed = view.stages
    .filter((span): span is BatchStageSpan & { ended_at: string } => span.ended_at != null)
    .map((span) => completedStageSpan(span))
  const overallStartMs = instantMs(view.createdAt ?? view.stages[0]?.started_at ?? null)
  const finishedMs = instantMs(view.finishedAt)
  const overallEndMs = finishedMs ?? tick
  const overallElapsedMs = overallStartMs !== null && overallEndMs !== null && overallEndMs >= overallStartMs
    ? overallEndMs - overallStartMs
    : null
  return Object.freeze({
    hasStage: true,
    label: `Server: ${STAGE_LABELS[view.stage]}`,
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
    if (input.overlap.level === 'date_overlap') {
      // Level 2: an informational notice; the batch proceeds without a decision.
      notices.push(notice('overlap_notice'))
    } else if (input.overlap.confirmationRequired && !input.overlap.dismissed) {
      // Level 3: a warning until the user appends anyway or dismisses it locally.
      notices.push(notice('overlap_warning'))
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
