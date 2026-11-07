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

/** Body of ``POST /dashboards/{dashboard_id}/ingestion-batches`` (1-64 members). */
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
}

/** Publication result of a completed batch. */
export interface BatchPublicationResult {
  counts: BatchCounts
  /** ``null`` when no data has been published yet; never ``0``. */
  published_revision: number | null
  incoming_dates: string[]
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
  cleanup_status: IngestionCleanupStatus
  cleanup_error: BatchFailure | null
  error: BatchFailure | null
  result: BatchPublicationResult | null
  /**
   * ``null`` while delivery is unobserved, ``false`` once the producer
   * observed the job, and ``true`` when the broker could not be verified.
   */
  delivery_uncertain: boolean | null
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
