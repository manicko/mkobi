/**
 * Managed-ingestion contracts, mirrored from the accepted backend models in
 * ``src/mkobi/models/ingestion_batch.py`` and served by the dashboard-scoped
 * routes in ``src/mkobi/api/routes/ingestion_batches.py``.
 *
 * Closed mirror: only what crosses the wire is declared here. Internal
 * producer contracts (admission, claims, prepared graphs, delivery
 * observations) never reach the client and are deliberately absent.
 *
 * Vocabulary types are imported from ``./enums`` rather than redeclared, so a
 * lifecycle literal can never drift from the mirrored backend ``StrEnum``.
 */

import type {
  ErrorCode,
  FileExtensionEnum,
  IngestionBatchStatus,
  IngestionCleanupStatus,
  IngestionMemberStatus,
  PackageDataStatus,
} from './enums'
import type { components } from '../api/generated/api'

/**
 * The generated status projection.
 *
 * The hand-maintained mirror below is the vocabulary-typed view the whole app
 * consumes (its lifecycle fields use the shared enums). The producer's timing
 * fields are NOT restated: they are derived from this generated component, so
 * the wire contract stays the single authority for their types.
 */
type GeneratedBatchStatus = components['schemas']['BatchStatus']
type GeneratedBatchMemberStatus = components['schemas']['BatchMemberStatus']

/**
 * What the managed server is doing now (task 350).
 *
 * Observational only: ``status`` stays the authoritative state machine. A stage
 * expresses the one state the committed status cannot publish — member
 * preparation is finished and the atomic finalization is running.
 */
export type BatchStage = components['schemas']['BatchStage']
/** One observed stage boundary of the current attempt, on the database clock. */
export type BatchStageSpan = components['schemas']['BatchStageSpan']

/** The typed APPEND overlap report the producer persists (task 329). */
export type OverlapReport = components['schemas']['OverlapReport']
/** One segment graph's contribution to the overlap report. */
export type GraphOverlap = components['schemas']['GraphOverlap']
/** Aggregate-row totals and their per-segment-graph rows. */
export type AggregateOverlapRows = components['schemas']['AggregateOverlapRows']
/** The three APPEND overlap levels. */
export type OverlapLevel = components['schemas']['OverlapLevel']

/**
 * Row accounting for one member, one batch or one publication.
 *
 * The backend guarantees ``eligible_rows + excluded_rows === source_rows``;
 * clients must not accept a total they computed themselves as authoritative.
 */
export interface BatchCounts {
  source_rows: number
  eligible_rows: number
  excluded_rows: number
  aggregate_rows: number
}

/** A reviewed, client-safe failure; only reviewed detail is published. */
export interface BatchFailure {
  code: ErrorCode
  detail: string
}

/** One declared input of a batch. A display basename, never a path. */
export interface BatchInput {
  /** Basename, 1-255 characters, ending with ``.<extension>``. */
  filename: string
  extension: FileExtensionEnum
}

/** Body of ``POST /dashboards/{dashboard_id}/ingestion-batches`` (1-N members). */
export interface BatchCreateRequest {
  members: BatchInput[]
}

/**
 * Body of ``POST /dashboards/{dashboard_id}/ingestion-batches/{batch_id}/load``.
 *
 * ``generation`` must equal the status generation that was shown to the user,
 * and ``warning_revision`` is the warning that was acknowledged (``0`` when
 * none was shown). Either mismatch makes the confirmation stale.
 */
export interface BatchLoadRequest {
  generation: number
  warning_revision: number
  /**
   * The digest of the overlap report the user confirmed (task 329). Required to
   * load a confirmation-requiring report (date or key overlap); a missing or
   * stale digest is answered with the current report so the user re-confirms
   * against it.
   */
  report_digest?: string | null
}

/** Publication result of a completed batch. */
export interface BatchPublicationResult {
  counts: BatchCounts
  /** ``null`` when no data has been published yet; never ``0``. */
  published_revision: number | null
  incoming_dates: string[]
}

/** One declared numeric header that carried at least one blank cell. */
export interface BlankNumericCellColumn {
  /** Bounded header label, never a cell value or a path. */
  header: string
  /** How many blank cells this header carried. */
  count: number
}

/** One affected data record, named by its position only. */
export interface BlankNumericCellSample {
  /** One-based CSV data-record ordinal, excluding the header. */
  record_ordinal: number
  /** The bounded header labels blank on this record; never cell values. */
  columns: string[]
}

/**
 * Per-member preparation diagnostics for declared numeric blanks, exactly as
 * task 125 serves them: a separate counter beside ``BatchCounts``, bounded to
 * 50 columns and 3 records while the totals stay exact.
 *
 * Optional on {@link BatchMemberStatus}: an older response, or a member that is
 * still unprocessed, omits the key (``null`` means the same). The absence is
 * NOT "no blanks observed" — it is simply no published evidence.
 */
export interface BlankNumericCellDiagnostics {
  /** How many data records carried at least one blank numeric cell. */
  affected_rows: number
  /** The total number of blank numeric cells, exact even when truncated. */
  blank_cells: number
  columns: BlankNumericCellColumn[]
  samples: BlankNumericCellSample[]
  /** True when the details omit columns or records; the totals stay exact. */
  details_truncated: boolean
}

/** One batch member as reported by the producer. */
export interface BatchMemberStatus {
  id: string
  ordinal: number
  filename: string
  extension: FileExtensionEnum
  status: IngestionMemberStatus
  counts: BatchCounts | null
  error: BatchFailure | null
  /**
   * Declared numeric blanks seen while preparing this member; ``null`` or
   * absent when none were published. Never a failure reason.
   */
  blank_numeric_cells?: BlankNumericCellDiagnostics | null
  /**
   * The instant this member entered preparation, on the producer's database
   * clock. Absent for a legacy row or a member that never reached preparation.
   */
  preparing_started_at?: string | null
  /**
   * The instant this member finished preparation, on the producer's database
   * clock. Present only for ``PREPARED``/``COMPLETED`` members.
   */
  prepared_at?: string | null
  /**
   * The measured stored/uploaded compressed bytes the producer recorded for
   * this member; ``null`` or absent when not observed (declared, failed before
   * storage, legacy row). Never ``0`` for an unobserved member.
   *
   * Derived from the generated contract, which declares the field optional and
   * nullable so a legacy payload without it stays valid.
   */
  compressed_bytes?: GeneratedBatchMemberStatus['compressed_bytes']
}

/** The complete batch status returned by every batch operation. */
export interface BatchStatus {
  id: string
  dashboard_id: string
  generation: number
  status: IngestionBatchStatus
  members: BatchMemberStatus[]
  uploaded_members: number
  prepared_members: number
  /** Whole percent, 0-100. Byte progress never implies completion. */
  progress: number
  /** A warning awaiting confirmation at ``load``; ``null`` when none is owed. */
  warning_revision: number | null
  incoming_dates: string[]
  /**
   * The typed APPEND overlap report the producer persisted (task 329). ``null``
   * or absent for a batch that never ran detection. ``confirmation_required``
   * tells the client whether a Load is still owed (date or key warning);
   * ``digest`` is what a Load must echo back. A date-mode report carries zero
   * aggregate rows and every chart in ``excluded_chart_ids``.
   */
  overlap?: OverlapReport | null
  cleanup_status: IngestionCleanupStatus
  cleanup_error: BatchFailure | null
  error: BatchFailure | null
  result: BatchPublicationResult | null
  /**
   * ``null`` while delivery is unobserved, ``false`` once the producer
   * observed the job, and ``true`` when the broker could not be verified.
   */
  delivery_uncertain: boolean | null
  /**
   * Recommended seconds to keep observing this batch: the managed execution
   * deadline plus a fixed settlement allowance (2400 s advertises 2700 s).
   *
   * A hint only -- it starts no server timer and is not a completion promise.
   * Optional, so a client that ignores it keeps working and older deployments
   * that omit it read ``undefined``.
   */
  observation_window_seconds?: number | null
  /**
   * The absolute instant this batch's admission window closes, on the
   * producer's database clock.
   *
   * Derived from the generated contract, which declares it optional and
   * nullable (omitted when a row was admitted before the persisted deadline
   * existed); the client then keeps its local window alone.
   */
  admission_deadline?: GeneratedBatchStatus['admission_deadline']
  /**
   * The database instant (``clock_timestamp()``) at which this status, and that
   * deadline, were observed. Required exactly as the generated contract
   * declares it: it shares the deadline's clock basis, so
   * ``admission_deadline - server_time`` is the remaining window without any
   * host skew.
   */
  server_time: GeneratedBatchStatus['server_time']
  /**
   * The instant the batch row was created, on the producer's database clock.
   * Absent on a legacy row.
   */
  created_at?: GeneratedBatchStatus['created_at']
  /** The instant the batch reached a terminal state, on the database clock. */
  finished_at?: GeneratedBatchStatus['finished_at']
  /**
   * What the server is doing now. Absent or ``null`` on a legacy row, a
   * terminal batch or a stalled lease; the presentation then falls back to the
   * 178 indeterminate rendering.
   */
  stage?: GeneratedBatchStatus['stage']
  /** The instant the current stage began; present exactly when ``stage`` is. */
  stage_started_at?: GeneratedBatchStatus['stage_started_at']
  /** The current attempt's observed stage boundaries, ordered by start. */
  stages?: BatchStageSpan[]
  /**
   * How many execution claims the batch has recorded, including the current
   * claim; ``null`` when unknown or legacy.
   */
  attempts?: GeneratedBatchStatus['attempts']
}

/** Data state after ``DELETE /dashboards/{dashboard_id}/data``. */
export interface DashboardPackageDataState {
  published_revision: number | null
  reset_epoch: number
  published_contract_fingerprint: string | null
  status: PackageDataStatus
}

/** Response of ``DELETE /dashboards/{dashboard_id}/data``. */
export interface BatchClearResult {
  dashboard_id: string
  data_state: DashboardPackageDataState
}
