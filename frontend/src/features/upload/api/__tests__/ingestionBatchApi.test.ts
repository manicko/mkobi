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

describe('ingestionBatchApi 401 handling', () => {
  it.each([
    ['create', (revision: number) =>
      ingestionBatchApi.create(DASHBOARD_ID, [{ filename: 'a.csv', extension: 'csv' }], { sessionRevision: revision })],
    ['uploadMember', (revision: number) =>
      ingestionBatchApi.uploadMember(DASHBOARD_ID, BATCH_ID, MEMBER_ID, new File(['x'], 'a.csv'), { sessionRevision: revision })],
    ['finalize', (revision: number) =>
      ingestionBatchApi.finalize(DASHBOARD_ID, BATCH_ID, { sessionRevision: revision })],
    ['getStatus', (revision: number) =>
      ingestionBatchApi.getStatus(DASHBOARD_ID, BATCH_ID, { sessionRevision: revision })],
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
})
