import { AxiosError, type AxiosResponse, type InternalAxiosRequestConfig } from 'axios'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { BatchStatus } from '../../../../shared/types/ingestionBatch.types'
import {
  IngestionBatchStatus,
  IngestionCleanupStatus,
  IngestionMemberStatus,
} from '../../../../shared/types/enums'
import { ingestionBatchApi } from '../ingestionBatchApi'

// ---------------------------------------------------------------------------
// The managed batch client is the only typed boundary to the accepted,
// dashboard-scoped managed-ingestion routes (`src/mkobi/api/routes/
// ingestion_batches.py`). These cases pin the wire contract tasks 013-024
// build on: the exact method and path of all seven operations, the request
// body shape, the response status of every write, the multipart field and
// progress reporting, nullable result fields, the shared per-request options,
// and a real-interceptor 401 that is terminal after exactly one dispatch.
//
// The shared axios singleton and token store are deliberately NOT module
// mocked and NOT reset between cases: the point of these tests is the real
// request/response interceptor pair, and a reset graph would give the client
// and the assertions two different authority instances.
// ---------------------------------------------------------------------------

const DASHBOARD_ID = 'dash-1'
const BATCH_ID = 'batch-1'
const MEMBER_ID = 'member-1'

/** A structurally valid, unexpired credential for the test authority. */
function accessToken(): string {
  const payload = btoa(JSON.stringify({ user_id: 'actor', exp: Math.floor(Date.now() / 1000) + 3600 }))
  return `header.${payload}.signature`
}

function response(config: InternalAxiosRequestConfig, status = 200, data: unknown = {}): AxiosResponse {
  return { config, status, statusText: '', headers: {}, data }
}

function unauthorized(config: InternalAxiosRequestConfig): AxiosError {
  return new AxiosError('unauthorized', undefined, config, undefined, response(config, 401))
}

/** A status payload with every nullable field present and null. */
function makeStatus(overrides: Partial<BatchStatus> = {}): BatchStatus {
  return {
    id: BATCH_ID,
    dashboard_id: DASHBOARD_ID,
    generation: 1,
    status: IngestionBatchStatus.ADMITTING,
    members: [
      {
        id: MEMBER_ID,
        ordinal: 0,
        filename: 'part-1.csv',
        extension: 'csv',
        status: IngestionMemberStatus.DECLARED,
        counts: null,
        error: null,
      },
    ],
    uploaded_members: 0,
    prepared_members: 0,
    progress: 0,
    warning_revision: null,
    incoming_dates: [],
    cleanup_status: IngestionCleanupStatus.PENDING,
    cleanup_error: null,
    error: null,
    result: null,
    server_time: '2026-01-01T00:00:00.000Z',
    delivery_uncertain: null,
    ...overrides,
  }
}

/** The shared instance the client actually dispatches through. */
async function sharedAxiosInstance(): Promise<typeof import('../../../../shared/api/axiosInstance')['default']> {
  return (await import('../../../../shared/api/axiosInstance')).default
}

/**
 * Start one authenticated session and return the exact authority revision the
 * client must capture for a dispatch to be admitted.
 */
async function beginSession(): Promise<number> {
  const tokens = await import('../../../../shared/auth/tokenStore')
  return tokens.beginAuthenticatedSession(accessToken())
}

beforeEach(() => {
  sessionStorage.clear()
})

describe('ingestionBatchApi request contract', () => {
  it('creates a batch with one POST to the dashboard-scoped collection', async () => {
    const revision = await beginSession()
    const instance = await sharedAxiosInstance()
    const adapter = vi.fn((config: InternalAxiosRequestConfig) =>
      Promise.resolve(response(config, 201, makeStatus())))
    instance.defaults.adapter = adapter

    const status = await ingestionBatchApi.create(
      DASHBOARD_ID,
      [{ filename: 'part-1.csv', extension: 'csv' }],
      { sessionRevision: revision },
    )

    expect(status).toMatchObject({ id: BATCH_ID, status: 'admitting' })
    expect(adapter).toHaveBeenCalledOnce()
    const [config] = adapter.mock.calls[0]
    expect(config.method).toBe('post')
    expect(config.url).toBe(`/dashboards/${DASHBOARD_ID}/ingestion-batches`)
    expect(JSON.parse(config.data as string)).toEqual({
      members: [{ filename: 'part-1.csv', extension: 'csv' }],
    })
  })

  it('uploads one member as a PUT with FormData carrying the `file` field', async () => {
    const revision = await beginSession()
    const instance = await sharedAxiosInstance()
    const adapter = vi.fn((config: InternalAxiosRequestConfig) =>
      Promise.resolve(response(config, 200, makeStatus({ uploaded_members: 1 }))))
    instance.defaults.adapter = adapter
    const file = new File(['a,b\n1,2\n'], 'part-1.csv', { type: 'text/csv' })
    const append = vi.spyOn(FormData.prototype, 'append')

    await ingestionBatchApi.uploadMember(
      DASHBOARD_ID, BATCH_ID, MEMBER_ID, file, { sessionRevision: revision },
    )

    expect(append.mock.calls).toEqual([['file', file]])
    append.mockRestore()
    const [config] = adapter.mock.calls[0]
    expect(config.method).toBe('put')
    expect(config.url).toBe(
      `/dashboards/${DASHBOARD_ID}/ingestion-batches/${BATCH_ID}/members/${MEMBER_ID}`,
    )
    // The browser generates the multipart boundary from the FormData body. A
    // caller-supplied content type would omit it, so the instance's JSON
    // default must not leak through.
    expect(config.headers.get('Content-Type')).not.toMatch(/application\/json|\/form-data/)
  })

  it('reports upload progress as a clamped percentage', async () => {
    const revision = await beginSession()
    const instance = await sharedAxiosInstance()
    const adapter = vi.fn((config: InternalAxiosRequestConfig) => {
      config.onUploadProgress?.({ loaded: 25, total: 100, bytes: 25, lengthComputable: true })
      config.onUploadProgress?.({ loaded: 100, total: 100, bytes: 75, lengthComputable: true })
      return Promise.resolve(response(config, 200, makeStatus()))
    })
    instance.defaults.adapter = adapter
    const onUploadProgress = vi.fn()
    const file = new File(['a,b\n1,2\n'], 'part-1.csv', { type: 'text/csv' })

    await ingestionBatchApi.uploadMember(
      DASHBOARD_ID, BATCH_ID, MEMBER_ID, file, { sessionRevision: revision, onUploadProgress },
    )

    expect(onUploadProgress.mock.calls.map(([percent]) => percent as number)).toEqual([25, 100])
  })

  it('does not report progress when the total size is unknown', async () => {
    const revision = await beginSession()
    const instance = await sharedAxiosInstance()
    const adapter = vi.fn((config: InternalAxiosRequestConfig) => {
      config.onUploadProgress?.({ loaded: 10, total: undefined, bytes: 10, lengthComputable: false })
      return Promise.resolve(response(config, 200, makeStatus()))
    })
    instance.defaults.adapter = adapter
    const onUploadProgress = vi.fn()
    const file = new File(['x'], 'part-1.csv', { type: 'text/csv' })

    await ingestionBatchApi.uploadMember(
      DASHBOARD_ID, BATCH_ID, MEMBER_ID, file, { sessionRevision: revision, onUploadProgress },
    )

    expect(onUploadProgress).not.toHaveBeenCalled()
  })

  it('finalizes, loads and cancels through their exact dashboard-scoped routes', async () => {
    const revision = await beginSession()
    const instance = await sharedAxiosInstance()
    const adapter = vi.fn((config: InternalAxiosRequestConfig) => {
      const status = config.url?.endsWith('/load') || config.url?.endsWith('/finalize') ? 202 : 200
      return Promise.resolve(response(config, status, makeStatus()))
    })
    instance.defaults.adapter = adapter
    const options = { sessionRevision: revision }

    await ingestionBatchApi.finalize(DASHBOARD_ID, BATCH_ID, options)
    await ingestionBatchApi.load(DASHBOARD_ID, BATCH_ID, { generation: 3, warning_revision: 2 }, options)
    await ingestionBatchApi.cancel(DASHBOARD_ID, BATCH_ID, options)

    const calls = adapter.mock.calls.map(([config]) => ({
      method: config.method,
      url: config.url,
      body: config.data === undefined ? undefined : (JSON.parse(config.data as string) as unknown),
    }))
    expect(calls).toEqual([
      { method: 'post', url: `/dashboards/${DASHBOARD_ID}/ingestion-batches/${BATCH_ID}/finalize`, body: undefined },
      {
        method: 'post',
        url: `/dashboards/${DASHBOARD_ID}/ingestion-batches/${BATCH_ID}/load`,
        body: { generation: 3, warning_revision: 2 },
      },
      { method: 'post', url: `/dashboards/${DASHBOARD_ID}/ingestion-batches/${BATCH_ID}/cancel`, body: undefined },
    ])
  })

  it('reads status with one GET and clears data with one DELETE', async () => {
    const revision = await beginSession()
    const instance = await sharedAxiosInstance()
    const adapter = vi.fn((config: InternalAxiosRequestConfig) =>
      Promise.resolve(response(config, 200,
        config.method === 'delete'
          ? { dashboard_id: DASHBOARD_ID, data_state: { published_revision: null, reset_epoch: 4, published_contract_fingerprint: null, status: 'empty' } }
          : makeStatus())))
    instance.defaults.adapter = adapter
    const options = { sessionRevision: revision }

    await ingestionBatchApi.getStatus(DASHBOARD_ID, BATCH_ID, options)
    const cleared = await ingestionBatchApi.clearData(DASHBOARD_ID, options)

    const calls = adapter.mock.calls.map(([config]) => ({ method: config.method, url: config.url }))
    expect(calls).toEqual([
      { method: 'get', url: `/dashboards/${DASHBOARD_ID}/ingestion-batches/${BATCH_ID}` },
      { method: 'delete', url: `/dashboards/${DASHBOARD_ID}/data` },
    ])
    expect(cleared).toEqual({
      dashboard_id: DASHBOARD_ID,
      data_state: { published_revision: null, reset_epoch: 4, published_contract_fingerprint: null, status: 'empty' },
    })
  })

  it('accepts a status body whose nullable fields are populated', async () => {
    const revision = await beginSession()
    const instance = await sharedAxiosInstance()
    const populated = makeStatus({
      warning_revision: 7,
      result: {
        counts: { source_rows: 10, eligible_rows: 8, excluded_rows: 2, aggregate_rows: 4 },
        published_revision: 2,
        incoming_dates: ['2026-01-01'],
      },
      delivery_uncertain: false,
      error: { code: 'PROCESSING_FAILED', detail: 'boom' },
      cleanup_error: { code: 'INTERNAL_ERROR', detail: 'tap' },
      members: [{
        id: MEMBER_ID, ordinal: 0, filename: 'part-1.csv', extension: 'csv',
        status: IngestionMemberStatus.FAILED,
        counts: { source_rows: 1, eligible_rows: 1, excluded_rows: 0, aggregate_rows: 1 },
        error: { code: 'FILE_PROCESSING_ERROR', detail: 'bad row' },
      }],
    })
    instance.defaults.adapter = vi.fn((config: InternalAxiosRequestConfig) =>
      Promise.resolve(response(config, 200, populated)))

    const status = await ingestionBatchApi.getStatus(DASHBOARD_ID, BATCH_ID, { sessionRevision: revision })

    expect(status.result?.published_revision).toBe(2)
    expect(status.delivery_uncertain).toBe(false)
    expect(status.members[0].error?.code).toBe('FILE_PROCESSING_ERROR')
    expect(status.cleanup_error?.detail).toBe('tap')
  })

  it('rejects a superseded revision before dispatch', async () => {
    const revision = await beginSession()
    const instance = await sharedAxiosInstance()
    const tokens = await import('../../../../shared/auth/tokenStore')
    const adapter = vi.fn((config: InternalAxiosRequestConfig) => Promise.resolve(response(config)))
    instance.defaults.adapter = adapter
    tokens.revokeAuthenticatedSession()
    tokens.beginAuthenticatedSession(accessToken())

    await expect(ingestionBatchApi.getStatus(DASHBOARD_ID, BATCH_ID, {
      sessionRevision: revision,
    })).rejects.toBeInstanceOf(tokens.AuthSessionSupersededError)
    expect(adapter).not.toHaveBeenCalled()
  })

  it('rejects without dispatch when the caller signal is already aborted', async () => {
    const revision = await beginSession()
    const instance = await sharedAxiosInstance()
    const adapter = vi.fn((config: InternalAxiosRequestConfig) => Promise.resolve(response(config)))
    instance.defaults.adapter = adapter
    const controller = new AbortController()
    controller.abort()

    await expect(ingestionBatchApi.getStatus(DASHBOARD_ID, BATCH_ID, {
      sessionRevision: revision, signal: controller.signal,
    })).rejects.toThrow()
    expect(adapter).not.toHaveBeenCalled()
  })
})

/** The exact status-GET route the read always uses. */
const STATUS_URL = `/dashboards/${DASHBOARD_ID}/ingestion-batches/${BATCH_ID}`

/**
 * An adapter that 401s the first `refusals` status reads and then answers 200.
 *
 * Every dispatch is recorded, so a case can prove how many HTTP attempts one
 * client call made and that a replay carried the refreshed credential.
 */
function readAdapter(refusals: number) {
  const attempts: InternalAxiosRequestConfig[] = []
  const errors: AxiosError[] = []
  const adapter = vi.fn((config: InternalAxiosRequestConfig) => {
    attempts.push(config)
    if (attempts.length <= refusals) {
      const error = unauthorized(config)
      errors.push(error)
      return Promise.reject(error)
    }
    return Promise.resolve(response(config, 200, makeStatus()))
  })
  return { adapter, attempts, errors }
}

describe('ingestionBatchApi 401 handling', () => {
  it.each([
    ['create', (revision: number) =>
      ingestionBatchApi.create(DASHBOARD_ID, [{ filename: 'a.csv', extension: 'csv' }], { sessionRevision: revision })],
    ['uploadMember', (revision: number) =>
      ingestionBatchApi.uploadMember(DASHBOARD_ID, BATCH_ID, MEMBER_ID, new File(['x'], 'a.csv'), { sessionRevision: revision })],
    ['finalize', (revision: number) =>
      ingestionBatchApi.finalize(DASHBOARD_ID, BATCH_ID, { sessionRevision: revision })],
    ['load', (revision: number) =>
      ingestionBatchApi.load(DASHBOARD_ID, BATCH_ID, { generation: 1, warning_revision: 0 }, { sessionRevision: revision })],
    ['cancel', (revision: number) =>
      ingestionBatchApi.cancel(DASHBOARD_ID, BATCH_ID, { sessionRevision: revision })],
    ['clearData', (revision: number) =>
      ingestionBatchApi.clearData(DASHBOARD_ID, { sessionRevision: revision })],
  ])('surfaces a 401 from %s after exactly one dispatch with no refresh', async (_name, call) => {
    const instance = await sharedAxiosInstance()
    const { registerRefreshHandler } = await import('../../../../shared/api/refreshHandler')
    const tokens = await import('../../../../shared/auth/tokenStore')
    const refresh = vi.fn(() =>
      Promise.resolve({ access_token: accessToken(), token_type: 'bearer' }))
    registerRefreshHandler(refresh)
    const errors: AxiosError[] = []
    const adapter = vi.fn((config: InternalAxiosRequestConfig) => {
      const error = unauthorized(config)
      errors.push(error)
      return Promise.reject(error)
    })
    instance.defaults.adapter = adapter
    const revision = tokens.beginAuthenticatedSession(accessToken())

    await expect(call(revision)).rejects.toBe(errors[0])

    expect(adapter).toHaveBeenCalledOnce()
    expect(refresh).not.toHaveBeenCalled()
    const [config] = adapter.mock.calls[0]
    expect(config.skipAuthRefresh).toBe(true)
    expect(config.skipErrorToast).toBe(true)
    expect(config.authSessionRevision).toBe(tokens.getAuthenticatedSessionAuthority().revision)
    expect(typeof config.timeout).toBe('number')
    expect(ingestionBatchApi.classifyError(errors[0]).status).toBe(401)
  })

  it('hands the status read to the shared refresh path instead of ending it', async () => {
    const instance = await sharedAxiosInstance()
    const { registerRefreshHandler } = await import('../../../../shared/api/refreshHandler')
    const tokens = await import('../../../../shared/auth/tokenStore')
    const refresh = vi.fn(() => Promise.resolve({ access_token: accessToken(), token_type: 'bearer' }))
    registerRefreshHandler(refresh)
    const { adapter, attempts } = readAdapter(1)
    instance.defaults.adapter = adapter
    const revision = tokens.beginAuthenticatedSession(accessToken())

    await ingestionBatchApi.getStatus(DASHBOARD_ID, BATCH_ID, { sessionRevision: revision })

    // The read opted in: it is not skipped by the terminal-401 guard.
    expect(attempts[0].skipAuthRefresh).toBe(false)
    expect(attempts[0].skipErrorToast).toBe(true)
  })
})

// ---------------------------------------------------------------------------
// 144 · the status GET opts into the session refresh; the writes never do.
//
// These cases drive the REAL shared interceptor pair and the REAL token store:
// only the adapter (the wire) and the refresh handler (the credential source)
// are doubles, so what is proven is the production request path, not a copy.
// ---------------------------------------------------------------------------

describe('ingestionBatchApi status read refresh', () => {
  it('refreshes once and replays exactly one status GET after a 401', async () => {
    const instance = await sharedAxiosInstance()
    const { registerRefreshHandler } = await import('../../../../shared/api/refreshHandler')
    const tokens = await import('../../../../shared/auth/tokenStore')
    const refreshed = accessToken()
    const refresh = vi.fn(() => Promise.resolve({ access_token: refreshed, token_type: 'bearer' }))
    registerRefreshHandler(refresh)
    const { adapter, attempts } = readAdapter(1)
    instance.defaults.adapter = adapter
    const revision = tokens.beginAuthenticatedSession(accessToken())

    const status = await ingestionBatchApi.getStatus(DASHBOARD_ID, BATCH_ID, { sessionRevision: revision })

    expect(status).toMatchObject({ id: BATCH_ID, dashboard_id: DASHBOARD_ID })
    expect(adapter).toHaveBeenCalledTimes(2)
    expect(refresh).toHaveBeenCalledOnce()
    // The replay is the same read under the captured authority, carrying the
    // credential the refresh just installed.
    const [original, replay] = attempts
    expect(original.method).toBe('get')
    expect(replay.method).toBe('get')
    expect(replay.url).toBe(STATUS_URL)
    expect(replay.authRefreshAttempted).toBe(true)
    expect(replay.authSessionRevision).toBe(revision)
    expect(replay.headers.get('Authorization')).toBe(`Bearer ${refreshed}`)
    expect(tokens.getToken()).toBe(refreshed)
  })

  it('ends the current session when the refresh is authoritatively refused', async () => {
    const instance = await sharedAxiosInstance()
    const { registerRefreshHandler } = await import('../../../../shared/api/refreshHandler')
    const tokens = await import('../../../../shared/auth/tokenStore')
    const refusal = Object.assign(new Error('refresh refused'), {
      isAxiosError: true,
      response: {
        status: 401, statusText: '', headers: {}, config: {},
        data: { code: 'TOKEN_REVOKED', detail: 'Token has been revoked' },
      },
    })
    const refresh = vi.fn(() => Promise.reject(refusal))
    registerRefreshHandler(refresh)
    const { adapter } = readAdapter(99)
    instance.defaults.adapter = adapter
    const revision = tokens.beginAuthenticatedSession(accessToken())
    // Capture the redirect instead of letting jsdom attempt a real navigation.
    const originalLocation = window.location
    const location = { href: '/protected' }
    Object.defineProperty(window, 'location', { configurable: true, value: location })
    try {
      // The shared policy surfaces the terminal verdict, and the read it was
      // serving is refused: nothing is replayed and the credential is gone.
      await expect(ingestionBatchApi.getStatus(DASHBOARD_ID, BATCH_ID, { sessionRevision: revision }))
        .rejects.toBe(refusal)

      expect(refresh).toHaveBeenCalledOnce()
      expect(adapter).toHaveBeenCalledOnce()
      expect(tokens.getToken()).toBeNull()
      expect(location.href).toBe('/login')
    } finally {
      Object.defineProperty(window, 'location', { configurable: true, value: originalLocation })
    }
  })

  it('keeps the credential when the refresh fails transiently', async () => {
    const instance = await sharedAxiosInstance()
    const { registerRefreshHandler } = await import('../../../../shared/api/refreshHandler')
    const tokens = await import('../../../../shared/auth/tokenStore')
    const refusal = new Error('network unreachable')
    const refresh = vi.fn(() => Promise.reject(refusal))
    registerRefreshHandler(refresh)
    const { adapter } = readAdapter(99)
    instance.defaults.adapter = adapter
    const credential = accessToken()
    const revision = tokens.beginAuthenticatedSession(credential)

    // A transport fault is not a credential verdict: the read is still refused
    // for now, but the session keeps its credential for the retry.
    await expect(ingestionBatchApi.getStatus(DASHBOARD_ID, BATCH_ID, { sessionRevision: revision }))
      .rejects.toBe(refusal)

    expect(refresh).toHaveBeenCalledOnce()
    expect(adapter).toHaveBeenCalledOnce()
    expect(tokens.getToken()).toBe(credential)
    expect(tokens.isAuthenticatedSessionCurrent(revision)).toBe(true)
  })

  it('refuses the read when the caller aborts while the refresh is in flight', async () => {
    const instance = await sharedAxiosInstance()
    const { registerRefreshHandler } = await import('../../../../shared/api/refreshHandler')
    const tokens = await import('../../../../shared/auth/tokenStore')
    let settleRefresh!: (token: { access_token: string; token_type: string }) => void
    const refresh = vi.fn(() => new Promise<{ access_token: string; token_type: string }>((resolve) => {
      settleRefresh = resolve
    }))
    registerRefreshHandler(refresh)
    const { adapter, attempts } = readAdapter(1)
    instance.defaults.adapter = adapter
    const revision = tokens.beginAuthenticatedSession(accessToken())
    const controller = new AbortController()

    const read = ingestionBatchApi.getStatus(DASHBOARD_ID, BATCH_ID, {
      sessionRevision: revision, signal: controller.signal,
    })
    await vi.waitFor(() => expect(refresh).toHaveBeenCalledOnce())
    controller.abort()
    settleRefresh({ access_token: accessToken(), token_type: 'bearer' })

    await expect(read).rejects.toThrow()
    // The abort reached the read: only the first (401) attempt crossed the wire.
    expect(attempts).toHaveLength(1)
    expect(attempts[0].signal?.aborted).toBe(true)
  })

  it('refuses the read when the session authority changed during the refresh', async () => {
    const instance = await sharedAxiosInstance()
    const { registerRefreshHandler } = await import('../../../../shared/api/refreshHandler')
    const tokens = await import('../../../../shared/auth/tokenStore')
    let settleRefresh!: (token: { access_token: string; token_type: string }) => void
    const refresh = vi.fn(() => new Promise<{ access_token: string; token_type: string }>((resolve) => {
      settleRefresh = resolve
    }))
    registerRefreshHandler(refresh)
    const { adapter } = readAdapter(1)
    instance.defaults.adapter = adapter
    const revision = tokens.beginAuthenticatedSession(accessToken())

    const read = ingestionBatchApi.getStatus(DASHBOARD_ID, BATCH_ID, { sessionRevision: revision })
    const refusal = expect(read).rejects.toBeInstanceOf(tokens.AuthSessionSupersededError)
    await vi.waitFor(() => expect(refresh).toHaveBeenCalledOnce())
    // A new session takes over before the old refresh could publish.
    tokens.revokeAuthenticatedSession()
    tokens.beginAuthenticatedSession(accessToken())
    settleRefresh({ access_token: accessToken(), token_type: 'bearer' })
    await refusal

    // The stale read never reaches the wire a second time under a new owner.
    expect(adapter).toHaveBeenCalledOnce()
  })

  it('stops after one refresh attempt when the replayed read is refused again', async () => {
    const instance = await sharedAxiosInstance()
    const { registerRefreshHandler } = await import('../../../../shared/api/refreshHandler')
    const tokens = await import('../../../../shared/auth/tokenStore')
    const refresh = vi.fn(() => Promise.resolve({ access_token: accessToken(), token_type: 'bearer' }))
    registerRefreshHandler(refresh)
    const { adapter } = readAdapter(99)
    instance.defaults.adapter = adapter
    const revision = tokens.beginAuthenticatedSession(accessToken())

    await expect(ingestionBatchApi.getStatus(DASHBOARD_ID, BATCH_ID, { sessionRevision: revision }))
      .rejects.toThrow('unauthorized')

    // Two dispatches, one refresh: the single-replay guard fences the loop.
    expect(adapter).toHaveBeenCalledTimes(2)
    expect(refresh).toHaveBeenCalledOnce()
  })
})

describe('ingestionBatchApi timeouts', () => {
  it('uses the batch timing contract per operation class', async () => {
    const revision = await beginSession()
    const instance = await sharedAxiosInstance()
    const adapter = vi.fn((config: InternalAxiosRequestConfig) => Promise.resolve(response(config)))
    instance.defaults.adapter = adapter
    const options = { sessionRevision: revision }

    await ingestionBatchApi.getStatus(DASHBOARD_ID, BATCH_ID, options)
    await ingestionBatchApi.create(DASHBOARD_ID, [{ filename: 'a.csv', extension: 'csv' }], options)
    await ingestionBatchApi.uploadMember(DASHBOARD_ID, BATCH_ID, MEMBER_ID, new File(['x'], 'a.csv'), options)
    await ingestionBatchApi.clearData(DASHBOARD_ID, options)

    expect(adapter.mock.calls.map(([config]) => config.timeout)).toEqual([10_000, 15_000, 30_000, 15_000])
  })
})

describe('classifyIngestionBatchError', () => {
  it('classifies RFC 9457 failures through the shared handler', () => {
    const notFound = new AxiosError('not found', undefined, undefined, undefined, {
      config: {} as InternalAxiosRequestConfig,
      status: 404,
      statusText: '',
      headers: {},
      data: { type: 'about:blank', title: 'Not Found', status: 404, detail: 'gone', code: 'NOT_FOUND' },
    })
    const conflict = new AxiosError('conflict', undefined, undefined, undefined, {
      config: {} as InternalAxiosRequestConfig,
      status: 409,
      statusText: '',
      headers: {},
      data: { detail: 'stale', code: 'INVALID_TRANSITION' },
    })

    expect(ingestionBatchApi.classifyError(notFound)).toMatchObject({
      kind: 'not_found', status: 404, code: 'NOT_FOUND', message: 'gone',
    })
    expect(ingestionBatchApi.classifyError(conflict)).toMatchObject({
      kind: 'conflict', status: 409, code: 'INVALID_TRANSITION', message: 'stale',
    })
    expect(ingestionBatchApi.classifyError(Object.assign(new Error('cancel'), { code: 'ERR_CANCELED' })).kind)
      .toBe('aborted')
    expect(ingestionBatchApi.classifyError(Object.assign(new Error('slow'), { code: 'ECONNABORTED' })).kind)
      .toBe('timeout')
  })

  it('classifies the retryable queue 503 as queue_unavailable, not a generic failure', () => {
    const queueBusy = new AxiosError('busy', undefined, undefined, undefined, {
      config: {} as InternalAxiosRequestConfig,
      status: 503,
      statusText: '',
      headers: { 'retry-after': '30' },
      data: {
        type: 'https://api.mkobi.com/errors/upload_queue_unavailable',
        title: 'Upload queue unavailable',
        status: 503,
        detail: 'Upload queue cannot currently accept new work.',
        code: 'UPLOAD_QUEUE_UNAVAILABLE',
      },
    })

    expect(ingestionBatchApi.classifyError(queueBusy)).toMatchObject({
      kind: 'queue_unavailable',
      status: 503,
      code: 'UPLOAD_QUEUE_UNAVAILABLE',
    })
  })
})
