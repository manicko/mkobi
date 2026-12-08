/**
 * Managed-ingestion batch client.
 *
 * The typed boundary between the accepted dashboard-scoped managed-ingestion
 * routes (``src/mkobi/api/routes/ingestion_batches.py``) and the batch
 * controller (task 015). Every operation is a plain callable so the same
 * business operations drive the UI and any programmatic caller (Agent-First /
 * API parity rule).
 *
 * Contract carried from ``THEISS-B06`` and plan 26 ("shared batch timing"):
 *
 * - Each call captures the session authority revision before dispatch and
 *   passes it as ``authSessionRevision``; the shared request interceptor
 *   rejects a call whose authority already moved.
 * - ``skipAuthRefresh`` makes a 401 terminal for the six writes. A mutation that
 *   may already have been accepted by the producer must never be replayed
 *   behind the caller's back, and there is no retry or queue here at all. The
 *   status GET is the one exception: it is idempotent, so it opts into the
 *   shared session refresh and at most one replay of the same read.
 * - ``skipErrorToast`` leaves error surfacing to the caller, which classifies
 *   failures through the shared RFC 9457 ``extractApiError`` path.
 * - ``timeout`` follows the shared timing contract: 10 s for status reads,
 *   15 s for create/finalize/load/cancel/clear writes and 30 s for member
 *   uploads (clipped by the caller's own admission deadline).
 * - Member uploads send ``FormData`` with a single ``file`` field and leave the
 *   ``Content-Type`` header to the browser so the multipart boundary is
 *   generated, not guessed.
 */

import type { AxiosProgressEvent, AxiosRequestConfig } from 'axios'
import axiosInstance from '../../../shared/api/axiosInstance'
import { extractApiError } from '../../../shared/api/errorHandler'
import { AuthSessionSupersededError, isAuthenticatedSessionCurrent } from '../../../shared/auth/tokenStore'
import { ErrorCode } from '../../../shared/types/enums'
import type {
  BatchClearResult,
  BatchCreateRequest,
  BatchInput,
  BatchLoadRequest,
  BatchStatus,
} from '../../../shared/types/ingestionBatch.types'

/** Timeout for status and metadata reads. */
export const INGESTION_READ_TIMEOUT_MS = 10_000

/** Timeout for create/finalize/load/cancel/clear writes. */
export const INGESTION_WRITE_TIMEOUT_MS = 15_000

/** Timeout for one member upload. */
export const INGESTION_MEMBER_UPLOAD_TIMEOUT_MS = 30_000

/** Progress reporting for one member upload, as a whole percent. */
export type UploadProgressCallback = (percent: number) => void

/** Options every batch call accepts. */
export interface IngestionBatchRequestOptions {
  /** The authority revision captured before dispatch. */
  sessionRevision: number
  signal?: AbortSignal
  /** Per-member upload progress. Ignored by every non-upload operation. */
  onUploadProgress?: UploadProgressCallback
}

/** Options for one member upload. */
export type IngestionUploadMemberOptions = IngestionBatchRequestOptions

/** Failure kinds the controller and UI surface differently. */
export type IngestionBatchFailureKind =
  | 'not_found'
  | 'forbidden'
  | 'conflict'
  | 'validation'
  | 'session_superseded'
  | 'timeout'
  | 'aborted'
  /**
   * The shared queue is at its admission depth. The producer answered with a
   * documented, retryable ``UPLOAD_QUEUE_UNAVAILABLE`` 503 and committed
   * nothing, so the same request may be retried once the queue drains.
   */
  | 'queue_unavailable'
  | 'unknown'

/** A classified batch failure; ``status`` is ``null`` when no response arrived. */
export interface IngestionBatchFailure {
  kind: IngestionBatchFailureKind
  status: number | null
  code: ErrorCode
  message: string
  details?: Record<string, unknown>
}

/** The collection route of one dashboard's batches. */
export function ingestionBatchesPath(dashboardId: string): string {
  return `/dashboards/${dashboardId}/ingestion-batches`
}

/** The route of one batch, or of one of its sub-actions. */
export function ingestionBatchPath(dashboardId: string, batchId: string, action?: string): string {
  const base = `${ingestionBatchesPath(dashboardId)}/${batchId}`
  return action === undefined ? base : `${base}/${action}`
}

/** The route of one declared member inside a batch. */
export function ingestionBatchMemberPath(
  dashboardId: string,
  batchId: string,
  memberId: string,
): string {
  return `${ingestionBatchPath(dashboardId, batchId, 'members')}/${memberId}`
}

/** The dashboard data-clear route. */
export function ingestionClearDataPath(dashboardId: string): string {
  return `/dashboards/${dashboardId}/data`
}

/**
 * Run one dispatch under the captured authority.
 *
 * The authority is checked before the request so a superseded caller never
 * dispatches, and again on settle so a response that arrived after a session
 * change is discarded instead of published.
 */
async function dispatch<T>(
  authority: number,
  request: () => Promise<T>,
): Promise<T> {
  if (!isAuthenticatedSessionCurrent(authority)) throw new AuthSessionSupersededError()
  const result = await request()
  if (!isAuthenticatedSessionCurrent(authority)) throw new AuthSessionSupersededError()
  return result
}

/** The shared per-request options every batch call sends. */
function requestConfig(
  options: IngestionBatchRequestOptions,
  timeout: number,
): AxiosRequestConfig {
  return {
    signal: options.signal,
    timeout,
    authSessionRevision: options.sessionRevision,
    // A write may already have been accepted, so any 401 answers it terminally:
    // replaying it could accept the same member or publication twice.
    skipAuthRefresh: true,
    skipErrorToast: true,
  }
}

/** Map one upload-progress event to a whole percentage, if the total is known. */
function progressReporter(
  callback: UploadProgressCallback | undefined,
): ((event: AxiosProgressEvent) => void) | undefined {
  if (callback === undefined) return undefined
  return (event) => {
    if (!event.total) return
    callback(Math.min(100, Math.max(0, Math.round((event.loaded * 100) / event.total))))
  }
}

/** Declare a batch inventory and receive the admitted status. */
export async function createBatch(
  dashboardId: string,
  members: readonly BatchInput[],
  options: IngestionBatchRequestOptions,
): Promise<BatchStatus> {
  const body: BatchCreateRequest = { members: members.map(({ filename, extension }) => ({ filename, extension })) }
  return dispatch(options.sessionRevision, async () => {
    const { data } = await axiosInstance.post<BatchStatus>(
      ingestionBatchesPath(dashboardId),
      body,
      requestConfig(options, INGESTION_WRITE_TIMEOUT_MS),
    )
    return data
  })
}

/** Upload one declared member's file. */
export async function uploadBatchMember(
  dashboardId: string,
  batchId: string,
  memberId: string,
  file: File,
  options: IngestionUploadMemberOptions,
): Promise<BatchStatus> {
  const formData = new FormData()
  formData.append('file', file)
  return dispatch(options.sessionRevision, async () => {
    const { data } = await axiosInstance.put<BatchStatus>(
      ingestionBatchMemberPath(dashboardId, batchId, memberId),
      formData,
      {
        ...requestConfig(options, INGESTION_MEMBER_UPLOAD_TIMEOUT_MS),
        // Leave the content type to the browser so it appends the multipart
        // boundary; the instance default (application/json) would be wrong.
        headers: { 'Content-Type': undefined },
        onUploadProgress: progressReporter(options.onUploadProgress),
      },
    )
    return data
  })
}

/** Accept the current inventory and start preparation (202). */
export async function finalizeBatch(
  dashboardId: string,
  batchId: string,
  options: IngestionBatchRequestOptions,
): Promise<BatchStatus> {
  return dispatch(options.sessionRevision, async () => {
    const { data } = await axiosInstance.post<BatchStatus>(
      ingestionBatchPath(dashboardId, batchId, 'finalize'),
      undefined,
      requestConfig(options, INGESTION_WRITE_TIMEOUT_MS),
    )
    return data
  })
}

/** Read the current batch status. */
export async function getBatchStatus(
  dashboardId: string,
  batchId: string,
  options: IngestionBatchRequestOptions,
): Promise<BatchStatus> {
  return dispatch(options.sessionRevision, async () => {
    const { data } = await axiosInstance.get<BatchStatus>(
      ingestionBatchPath(dashboardId, batchId),
      {
        ...requestConfig(options, INGESTION_READ_TIMEOUT_MS),
        // The read is idempotent, so an expired credential may be refreshed by
        // the shared session path and the SAME request replayed once. Only this
        // read opts in: a refreshed read moves no batch state, and the captured
        // authority and abort signal ride along on the replay.
        skipAuthRefresh: false,
      },
    )
    return data
  })
}

/** Confirm publication of the generation the user was shown (202). */
export async function loadBatch(
  dashboardId: string,
  batchId: string,
  request: BatchLoadRequest,
  options: IngestionBatchRequestOptions,
): Promise<BatchStatus> {
  const body: BatchLoadRequest = {
    generation: request.generation,
    warning_revision: request.warning_revision,
  }
  return dispatch(options.sessionRevision, async () => {
    const { data } = await axiosInstance.post<BatchStatus>(
      ingestionBatchPath(dashboardId, batchId, 'load'),
      body,
      requestConfig(options, INGESTION_WRITE_TIMEOUT_MS),
    )
    return data
  })
}

/** Cancel a batch that has not published. */
export async function cancelBatch(
  dashboardId: string,
  batchId: string,
  options: IngestionBatchRequestOptions,
): Promise<BatchStatus> {
  return dispatch(options.sessionRevision, async () => {
    const { data } = await axiosInstance.post<BatchStatus>(
      ingestionBatchPath(dashboardId, batchId, 'cancel'),
      undefined,
      requestConfig(options, INGESTION_WRITE_TIMEOUT_MS),
    )
    return data
  })
}

/** Clear a dashboard's published data and advance its reset epoch. */
export async function clearDashboardData(
  dashboardId: string,
  options: IngestionBatchRequestOptions,
): Promise<BatchClearResult> {
  return dispatch(options.sessionRevision, async () => {
    const { data } = await axiosInstance.delete<BatchClearResult>(
      ingestionClearDataPath(dashboardId),
      requestConfig(options, INGESTION_WRITE_TIMEOUT_MS),
    )
    return data
  })
}

/** The HTTP status carried by a failure, when a response arrived. */
function responseStatus(error: unknown): number | null {
  if (typeof error === 'object' && error !== null && 'response' in error) {
    const response = (error as { response?: { status?: number } }).response
    return typeof response?.status === 'number' ? response.status : null
  }
  return null
}

/** Whether a failure carries the given axios error code. */
function hasErrorCode(error: unknown, code: string): boolean {
  return typeof error === 'object' && error !== null && 'code' in error && error.code === code
}

/**
 * Classify a batch failure for the caller's surface.
 *
 * Extraction always goes through the shared RFC 9457 handler, never through
 * ad-hoc body parsing; only the kind differs from a plain error toast.
 */
export function classifyIngestionBatchError(error: unknown): IngestionBatchFailure {
  if (error instanceof AuthSessionSupersededError) {
    const extracted = extractApiError(error)
    return { kind: 'session_superseded', status: null, code: extracted.code, message: extracted.message }
  }
  const extracted = extractApiError(error)
  const status = responseStatus(error)
  if (hasErrorCode(error, 'ERR_CANCELED')) {
    return { kind: 'aborted', status: null, ...extracted }
  }
  if (status === 404) return { kind: 'not_found', status, ...extracted }
  if (status === 403) return { kind: 'forbidden', status, ...extracted }
  if (status === 409) return { kind: 'conflict', status, ...extracted }
  if (status === 422) return { kind: 'validation', status, ...extracted }
  // The queue-pressure refusal is a documented 503 a client may retry: the
  // producer promises no durable transition, so it is not a generic failure.
  if (status === 503 && extracted.code === ErrorCode.UPLOAD_QUEUE_UNAVAILABLE) {
    return { kind: 'queue_unavailable', status, ...extracted }
  }
  if (hasErrorCode(error, 'ECONNABORTED') || status === 504) {
    return { kind: 'timeout', status, ...extracted }
  }
  return { kind: 'unknown', status, ...extracted }
}

/**
 * Grouped public surface, so the controller imports one symbol.
 *
 * The task names are ``create``, ``uploadMember``, ``finalize``, ``getStatus``,
 * ``load``, ``cancel`` and ``clearData``; the standalone exports above keep the
 * longer names to stay unambiguous next to the legacy upload client.
 */
export const ingestionBatchApi = {
  create: createBatch,
  uploadMember: uploadBatchMember,
  finalize: finalizeBatch,
  getStatus: getBatchStatus,
  load: loadBatch,
  cancel: cancelBatch,
  clearData: clearDashboardData,
  classifyError: classifyIngestionBatchError,
  batchesPath: ingestionBatchesPath,
  batchPath: ingestionBatchPath,
  memberPath: ingestionBatchMemberPath,
  clearDataPath: ingestionClearDataPath,
} as const
