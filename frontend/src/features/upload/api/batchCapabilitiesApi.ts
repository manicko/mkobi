/**
 * The typed capability read of the managed upload policy.
 *
 * The dashboard-scoped capabilities route
 * (``GET /dashboards/{dashboard_id}/ingestion-batches/capabilities``) is the
 * only authority for the effective upload policy: the member ceiling, the
 * compressed bounds, the accepted input kinds and the admission window. This
 * module turns that small response into {@link ManagedBatchUploadPolicy} and
 * nothing else — there is no deployment default and no "unlimited" fallback
 * anywhere on this path.
 *
 * Types alone do not validate received JSON, so the body passes a runtime
 * schema before a single field is used. A body that does not satisfy it is a
 * typed contract failure, never a partially-applied policy.
 *
 * The read is cached per ``(API origin, actor, session revision, dashboard)``,
 * because the payload is dashboard/actor scoped and the server marks it
 * ``private, no-store``. The cache is dropped the moment the session authority
 * changes, so a policy read under one session can never be served to another.
 */

import { z } from 'zod'
import axiosInstance from '../../../shared/api/axiosInstance'
import { subscribeToken } from '../../../shared/auth/tokenStore'
import { getApiBaseUrl } from '../../../shared/config/env'
import { FileExtensionEnum } from '../../../shared/types/enums'
import type { components } from '../../../shared/api/generated/api'
import type { ManagedBatchFailure } from '../model/useManagedBatchController'
import type { ManagedBatchUploadPolicy } from '../model/managedBatchState'
import { classifyIngestionBatchError, INGESTION_READ_TIMEOUT_MS } from './ingestionBatchApi'

/** The capabilities route of one managed dashboard. */
export function batchCapabilitiesPath(dashboardId: string): string {
  return `/dashboards/${dashboardId}/ingestion-batches/capabilities`
}

/** Everything one capability read is scoped by. */
export interface BatchCapabilityRequestOptions {
  /** The actor the read is made for; part of the cache key only. */
  actorId: string
  /** The session authority revision the read is made under. */
  sessionRevision: number
  signal?: AbortSignal
}

/**
 * The validated capability payload, exactly as the generated contract publishes
 * it (wire field names included).
 *
 * The shape is derived from `frontend/src/shared/api/generated/api.ts`, never
 * restated here: the generated module is the single authority for the contract,
 * and {@link parseBatchCapabilities} is only the runtime boundary that proves an
 * untrusted body actually satisfies it.
 */
export type BatchCapabilities = components['schemas']['BatchCapabilities']

/** One read: the effective policy, or a classified failure. Never a default. */
export type BatchCapabilityReadResult =
  | { readonly ok: true; readonly policy: ManagedBatchUploadPolicy }
  | { readonly ok: false; readonly failure: ManagedBatchFailure }

/** A capability body that does not satisfy the published contract. */
export class BatchCapabilityContractError extends Error {
  constructor(message: string) {
    super(message)
    this.name = 'BatchCapabilityContractError'
  }
}

const positiveInteger = z.number().refine(Number.isInteger, { error: 'expected an integer' })
  .refine((value) => value > 0, { error: 'expected a positive value' })
const positiveFinite = z.number().refine(Number.isFinite, { error: 'expected a finite number' })
  .refine((value) => value > 0, { error: 'expected a positive value' })

/**
 * The exact five fields the route publishes.
 *
 * Unknown keys are dropped rather than treated as a failure, so a future
 * additive field cannot break an older client; every field this client reads is
 * required and validated. The compressed total may not be smaller than one
 * member, because such a policy could never admit a single file.
 */
const capabilitySchema = z.object({
  max_members: positiveInteger,
  max_member_compressed_bytes: positiveInteger,
  max_total_compressed_bytes: positiveInteger,
  accepted_extensions: z.array(z.enum(FileExtensionEnum)).min(1),
  admission_timeout_seconds: positiveFinite,
}).refine(
  (value) => value.max_total_compressed_bytes >= value.max_member_compressed_bytes,
  { error: 'the total compressed bound is smaller than one member' },
)

/**
 * Validate one capability body against the generated contract.
 *
 * Throws {@link BatchCapabilityContractError} for anything the route does not
 * publish, so a caller can never read an unvalidated field, and returns the
 * validated body in the generated shape — the same field names and types the
 * server publishes, so no second copy of the contract exists in the client.
 */
export function parseBatchCapabilities(payload: unknown): BatchCapabilities {
  const parsed = capabilitySchema.safeParse(payload)
  if (!parsed.success) {
    throw new BatchCapabilityContractError(
      `The upload capabilities response is not valid: ${parsed.error.issues.map((issue) => issue.message).join('; ')}`,
    )
  }
  return Object.freeze({ ...parsed.data })
}

/** The policy a validated payload describes, in the lane's vocabulary. */
export function capabilityPolicy(capabilities: BatchCapabilities): ManagedBatchUploadPolicy {
  return Object.freeze({
    maxMembers: capabilities.max_members,
    maxMemberCompressedBytes: capabilities.max_member_compressed_bytes,
    maxTotalCompressedBytes: capabilities.max_total_compressed_bytes,
    acceptedExtensions: Object.freeze([...capabilities.accepted_extensions]),
    admissionTimeoutMs: Math.round(capabilities.admission_timeout_seconds * 1000),
  })
}

/**
 * The one cache key of a policy read.
 *
 * The API origin keeps two deployments apart, and the actor, session revision
 * and dashboard keep two scopes of the same deployment apart.
 */
export function capabilityCacheKey(input: {
  origin: string
  actorId: string
  sessionRevision: number
  dashboardId: string
}): string {
  return [input.origin, input.actorId, String(input.sessionRevision), input.dashboardId].join('\u0000')
}

const CAPABILITY_CACHE = new Map<string, ManagedBatchUploadPolicy>()
let cacheInvalidationArmed = false

function armCacheInvalidation(): void {
  if (cacheInvalidationArmed) return
  cacheInvalidationArmed = true
  // Any authority event (a new session, a revocation, a refresh) invalidates
  // every cached policy: the key carries the revision, and a refresh replaces
  // the credential the cached read was made with.
  subscribeToken(() => { CAPABILITY_CACHE.clear() })
}

/** Drop every cached policy. Exposed for tests and explicit re-reads. */
export function clearCapabilityCache(): void {
  CAPABILITY_CACHE.clear()
}

function cachedPolicy(key: string): ManagedBatchUploadPolicy | undefined {
  return CAPABILITY_CACHE.get(key)
}

function rememberPolicy(key: string, policy: ManagedBatchUploadPolicy): void {
  armCacheInvalidation()
  CAPABILITY_CACHE.set(key, policy)
}

/**
 * Read the effective upload policy of one dashboard, through the typed client.
 *
 * A cached policy for the same origin/actor/session/dashboard is returned
 * without a request; every miss validates the body before caching it. A failed
 * read is classified into the lane's failure vocabulary and never replaced by a
 * default policy.
 */
export async function readBatchCapabilities(
  dashboardId: string,
  options: BatchCapabilityRequestOptions,
): Promise<BatchCapabilityReadResult> {
  const key = capabilityCacheKey({
    origin: getApiBaseUrl(),
    actorId: options.actorId,
    sessionRevision: options.sessionRevision,
    dashboardId,
  })
  const cached = cachedPolicy(key)
  if (cached !== undefined) return Object.freeze({ ok: true as const, policy: cached })
  try {
    const { data } = await axiosInstance.get<unknown>(batchCapabilitiesPath(dashboardId), {
      signal: options.signal,
      timeout: INGESTION_READ_TIMEOUT_MS,
      authSessionRevision: options.sessionRevision,
      // The read is idempotent, so it may use the shared session refresh path
      // exactly like a status read; the caller surfaces the refusal.
      skipAuthRefresh: false,
      skipErrorToast: true,
    })
    const policy = capabilityPolicy(parseBatchCapabilities(data))
    rememberPolicy(key, policy)
    return Object.freeze({ ok: true as const, policy })
  } catch (error) {
    return Object.freeze({ ok: false as const, failure: capabilityFailure(error) })
  }
}

/** Classify one failed capability read without inventing a policy. */
function capabilityFailure(error: unknown): ManagedBatchFailure {
  if (error instanceof BatchCapabilityContractError) {
    return Object.freeze({ kind: 'invalid_response', status: null, message: error.message, cause: error })
  }
  const classified = classifyIngestionBatchError(error)
  return Object.freeze({
    kind: classified.kind,
    status: classified.status,
    message: classified.message,
    cause: error,
  })
}

/** Grouped public surface, so the lane imports one symbol. */
export const batchCapabilitiesApi = {
  read: readBatchCapabilities,
  parse: parseBatchCapabilities,
  clearCache: clearCapabilityCache,
  path: batchCapabilitiesPath,
} as const
