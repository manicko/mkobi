import { AxiosError, type AxiosResponse, type InternalAxiosRequestConfig } from 'axios'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import {
  BatchCapabilityContractError,
  batchCapabilitiesPath,
  capabilityCacheKey,
  capabilityPolicy,
  clearCapabilityCache,
  parseBatchCapabilities,
  readBatchCapabilities,
} from '../batchCapabilitiesApi'

/**
 * The capability read is the only authority for the effective upload policy.
 *
 * These cases pin the 224 contract the lane consumes: the exact route, the
 * runtime validation of the small response (types alone do not validate JSON),
 * a cache keyed by origin/actor/session/dashboard, invalidation on an authority
 * change, and a classified failure — never a default policy — when the producer
 * cannot answer.
 */

const DASHBOARD_ID = 'dash-1'
const ACTOR_ID = 'actor-1'

/** A structurally valid capability body. */
function body(overrides: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    max_members: 250,
    max_member_compressed_bytes: 10 * 1024 * 1024,
    max_total_compressed_bytes: 500 * 1024 * 1024,
    accepted_extensions: ['csv', 'csv.gz'],
    admission_timeout_seconds: 90,
    ...overrides,
  }
}

function accessToken(): string {
  const payload = btoa(JSON.stringify({ user_id: 'actor', exp: Math.floor(Date.now() / 1000) + 3600 }))
  return `header.${payload}.signature`
}

function response(config: InternalAxiosRequestConfig, status = 200, data: unknown = {}): AxiosResponse {
  return { config, status, statusText: '', headers: {}, data }
}

/** The rejection axios produces for a non-2xx status through its own adapter. */
function httpError(config: InternalAxiosRequestConfig, status: number, data: unknown): AxiosError {
  return new AxiosError('request failed', undefined, config, undefined, response(config, status, data))
}

async function sharedAxiosInstance(): Promise<typeof import('../../../../shared/api/axiosInstance')['default']> {
  return (await import('../../../../shared/api/axiosInstance')).default
}

async function beginSession(): Promise<number> {
  const tokens = await import('../../../../shared/auth/tokenStore')
  return tokens.beginAuthenticatedSession(accessToken())
}

/** Double the wire adapter and return it, so the calls are inspectable. */
async function adaptWith(
  handler: (config: InternalAxiosRequestConfig) => Promise<AxiosResponse> | AxiosResponse,
): Promise<ReturnType<typeof vi.fn>> {
  const instance = await sharedAxiosInstance()
  const adapter = vi.fn((config: InternalAxiosRequestConfig) => Promise.resolve(handler(config)))
  instance.defaults.adapter = adapter
  return adapter
}

/** Double the wire adapter with a rejecting response of the given status. */
async function adaptFailure(status: number, data: unknown): Promise<ReturnType<typeof vi.fn>> {
  const instance = await sharedAxiosInstance()
  const adapter = vi.fn((config: InternalAxiosRequestConfig) => Promise.reject(httpError(config, status, data)))
  instance.defaults.adapter = adapter
  return adapter
}

beforeEach(() => {
  sessionStorage.clear()
  clearCapabilityCache()
})

describe('batchCapabilitiesApi request contract', () => {
  it('reads the dashboard-scoped capability route and maps every field', async () => {
    const revision = await beginSession()
    const adapter = await adaptWith((config) => response(config, 200, body()))

    const result = await readBatchCapabilities(DASHBOARD_ID, { actorId: ACTOR_ID, sessionRevision: revision })

    expect(result).toEqual({
      ok: true,
      policy: {
        maxMembers: 250,
        maxMemberCompressedBytes: 10 * 1024 * 1024,
        maxTotalCompressedBytes: 500 * 1024 * 1024,
        acceptedExtensions: ['csv', 'csv.gz'],
        admissionTimeoutMs: 90_000,
      },
    })
    expect(adapter).toHaveBeenCalledOnce()
    const [config] = adapter.mock.calls[0] as [InternalAxiosRequestConfig]
    expect(config.method).toBe('get')
    expect(config.url).toBe(batchCapabilitiesPath(DASHBOARD_ID))
    expect(config.url).toBe(`/dashboards/${DASHBOARD_ID}/ingestion-batches/capabilities`)
  })

  it('never returns a default policy when the producer answers 500', async () => {
    const revision = await beginSession()
    await adaptFailure(500, { detail: 'boom' })

    const result = await readBatchCapabilities(DASHBOARD_ID, { actorId: ACTOR_ID, sessionRevision: revision })

    expect(result.ok).toBe(false)
    if (result.ok) return
    expect(result.failure.status).toBe(500)
    expect(result.failure.message).not.toMatch(/^\d+$/)
  })

  it('classifies a 403 as a forbidden read', async () => {
    const revision = await beginSession()
    await adaptFailure(403, { code: 'PERMISSION_DENIED', detail: 'No access' })

    const result = await readBatchCapabilities(DASHBOARD_ID, { actorId: ACTOR_ID, sessionRevision: revision })

    expect(result).toMatchObject({ ok: false, failure: { kind: 'forbidden', status: 403 } })
  })
})

describe('capability runtime validation', () => {
  it('accepts the published payload in the generated shape', () => {
    // The validator returns the contract's own field names and types, so the
    // client holds one copy of the capability shape (mirrored only where the
    // lane needs camelCase units, in `capabilityPolicy`).
    expect(parseBatchCapabilities(body())).toEqual({
      max_members: 250,
      max_member_compressed_bytes: 10 * 1024 * 1024,
      max_total_compressed_bytes: 500 * 1024 * 1024,
      accepted_extensions: ['csv', 'csv.gz'],
      admission_timeout_seconds: 90,
    })
  })

  it('maps a validated payload to the lane policy, converting the window to milliseconds', () => {
    expect(capabilityPolicy(parseBatchCapabilities(body()))).toEqual({
      maxMembers: 250,
      maxMemberCompressedBytes: 10 * 1024 * 1024,
      maxTotalCompressedBytes: 500 * 1024 * 1024,
      acceptedExtensions: ['csv', 'csv.gz'],
      admissionTimeoutMs: 90_000,
    })
  })

  it.each([
    ['a missing field', { max_members: undefined }],
    ['a fractional member ceiling', { max_members: 2.5 }],
    ['a zero member ceiling', { max_members: 0 }],
    ['a zero compressed bound', { max_member_compressed_bytes: 0 }],
    ['a total smaller than one member', { max_total_compressed_bytes: 1 }],
    ['an empty accepted-extension list', { accepted_extensions: [] }],
    ['an unknown extension', { accepted_extensions: ['csv', 'parquet'] }],
    ['a zero admission window', { admission_timeout_seconds: 0 }],
    ['a non-numeric admission window', { admission_timeout_seconds: '90' }],
  ])('refuses %s', (_case, override) => {
    expect(() => parseBatchCapabilities(body(override))).toThrow(BatchCapabilityContractError)
  })

  it('refuses a body that is not an object at all', () => {
    expect(() => parseBatchCapabilities(null)).toThrow(BatchCapabilityContractError)
    expect(() => parseBatchCapabilities([body()])).toThrow(BatchCapabilityContractError)
  })

  it('reports an invalid body as a typed contract failure, never a policy', async () => {
    const revision = await beginSession()
    await adaptWith((config) => response(config, 200, body({ max_members: -1 })))

    const result = await readBatchCapabilities(DASHBOARD_ID, { actorId: ACTOR_ID, sessionRevision: revision })

    expect(result.ok).toBe(false)
    if (result.ok) return
    expect(result.failure.kind).toBe('invalid_response')
    expect(result.failure.message).toMatch(/not valid/i)
  })
})

describe('capability cache', () => {
  it('keys by origin, actor, session revision and dashboard', () => {
    const base = { origin: '/api/v1', actorId: 'a', sessionRevision: 1, dashboardId: 'd' }
    const key = capabilityCacheKey(base)

    expect(new Set([
      key,
      capabilityCacheKey({ ...base, origin: '/other' }),
      capabilityCacheKey({ ...base, actorId: 'b' }),
      capabilityCacheKey({ ...base, sessionRevision: 2 }),
      capabilityCacheKey({ ...base, dashboardId: 'e' }),
    ]).size).toBe(5)
  })

  it('answers a second read from the cache without a request', async () => {
    const revision = await beginSession()
    const adapter = await adaptWith((config) => response(config, 200, body()))

    await readBatchCapabilities(DASHBOARD_ID, { actorId: ACTOR_ID, sessionRevision: revision })
    const second = await readBatchCapabilities(DASHBOARD_ID, { actorId: ACTOR_ID, sessionRevision: revision })

    expect(second.ok).toBe(true)
    expect(adapter).toHaveBeenCalledOnce()
  })

  it('does not serve one actor, dashboard or revision another scope value', async () => {
    const revision = await beginSession()
    const adapter = await adaptWith((config) => response(config, 200, body()))

    await readBatchCapabilities(DASHBOARD_ID, { actorId: ACTOR_ID, sessionRevision: revision })
    await readBatchCapabilities(DASHBOARD_ID, { actorId: 'other-actor', sessionRevision: revision })
    await readBatchCapabilities('other-dashboard', { actorId: ACTOR_ID, sessionRevision: revision })
    const nextRevision = await beginSession()
    await readBatchCapabilities(DASHBOARD_ID, { actorId: ACTOR_ID, sessionRevision: nextRevision })

    expect(adapter).toHaveBeenCalledTimes(4)
  })

  it('drops every cached policy when the session authority changes', async () => {
    const revision = await beginSession()
    const adapter = await adaptWith((config) => response(config, 200, body()))

    await readBatchCapabilities(DASHBOARD_ID, { actorId: ACTOR_ID, sessionRevision: revision })
    expect(adapter).toHaveBeenCalledOnce()

    // A new authority revision is a different cache key AND clears the cache:
    // the freshly staged session must not read the old one's answer.
    const nextRevision = await beginSession()
    await readBatchCapabilities(DASHBOARD_ID, { actorId: ACTOR_ID, sessionRevision: nextRevision })
    expect(adapter).toHaveBeenCalledTimes(2)

    clearCapabilityCache()
    await readBatchCapabilities(DASHBOARD_ID, { actorId: ACTOR_ID, sessionRevision: nextRevision })
    expect(adapter).toHaveBeenCalledTimes(3)
  })

  it('does not cache a failed read', async () => {
    const revision = await beginSession()
    const adapter = await adaptFailure(500, { detail: 'boom' })

    const first = await readBatchCapabilities(DASHBOARD_ID, { actorId: ACTOR_ID, sessionRevision: revision })
    const second = await readBatchCapabilities(DASHBOARD_ID, { actorId: ACTOR_ID, sessionRevision: revision })

    expect(first.ok).toBe(false)
    expect(second.ok).toBe(false)
    expect(adapter).toHaveBeenCalledTimes(2)
  })
})
