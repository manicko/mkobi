import { describe, it, expect, vi, beforeEach } from 'vitest'
import { renderHook, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import type { AggregatedDataResponse } from '../../../shared/types/api.types'

// A real QueryClient against a mocked transport: this probe verifies the
// library's retention behaviour, which is P13's precondition. Mocking
// `dashboardApi` would only verify the mock.
const get = vi.hoisted(() => vi.fn())
vi.mock('../../../shared/api/axiosInstance', () => ({
  default: { get },
}))

// The hook gates on a token; supply one without touching real auth. Everything
// else in the module (the session authority and the superseded-error class) is
// real, because the aggregate key is now scoped by the session revision.
const TOKEN = 'probe-token'
vi.mock('../../../shared/auth/tokenStore', async (importOriginal) => ({
  ...await importOriginal<typeof import('../../../shared/auth/tokenStore')>(),
  useAuthToken: () => TOKEN,
}))

import { useAggregatedData } from '../api/dashboardApi'
import { useRetainedQueryState } from '../../../shared/hooks/useRetainedQueryState'

// The wire shape for `data` is a flat record, while `GraphDataWithConfig.data`
// is declared `Data[]`. The `unknown[]` override intersected with `Partial<>`
// bridges that once at the fixture boundary without a cast; the hook under test
// returns the object verbatim. This mirrors the fixture helper in
// ChartRenderer.test.tsx.
function makeGraphFixture(
  overrides: Partial<AggregatedDataResponse['graphs'][number]> & { data?: unknown[] },
): AggregatedDataResponse['graphs'][number] {
  const { data = [], ...rest } = overrides
  return {
    graph_id: 'graph-1',
    type: 'bar',
    name: 'Sales by Category',
    returned_rows: data.length,
    total_rows: data.length,
    rows_truncated: false,
    ...rest,
    data,
  }
}

const GOOD_RESPONSE: AggregatedDataResponse = {
  graphs: [makeGraphFixture({ data: [{ category: 'A', revenue: 1 }] })],
  total_rows: 1,
  truncated: false,
}

function createWrapper() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  return ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  )
}

describe('aggregated data retention across a failed refetch', () => {
  beforeEach(() => {
    get.mockReset()
  })

  it('keeps the last good data after a background refetch fails', async () => {
    get.mockResolvedValueOnce({ data: GOOD_RESPONSE }).mockRejectedValueOnce(
      new Error('refetch failed'),
    )

    const { result } = renderHook(() => useAggregatedData('test-dashboard-id', {}), {
      wrapper: createWrapper(),
    })

    await waitFor(() => expect(result.current.data).toEqual(GOOD_RESPONSE))
    expect(result.current.dataUpdatedAt).toBeGreaterThan(0)

    void result.current.refetch()

    await waitFor(() => expect(result.current.error).not.toBeNull())
    // The precondition P13 rests on: the library retains the last successful
    // `data` on a failed background refetch.
    expect(result.current.data).toEqual(GOOD_RESPONSE)
  })

  it('drops the retained result when a 401 carries no recognised problem code', async () => {
    // The served body's code is not part of the vocabulary, so the extractor
    // falls back to INTERNAL_ERROR. The status is still 401: the credential was
    // refused, so the protected result must be dropped rather than kept behind a
    // stale marker — the rule the identity classifier already applies.
    const unrecognised401 = Object.assign(
      new Error('Request failed with status code 401'),
      {
        isAxiosError: true,
        response: {
          status: 401,
          statusText: 'Unauthorized',
          headers: {},
          config: {},
          data: { code: 'UNRECOGNISED_401_CODE', detail: 'refused' },
        },
      },
    )
    get.mockResolvedValueOnce({ data: GOOD_RESPONSE }).mockRejectedValueOnce(unrecognised401)

    const { result } = renderHook(
      () => {
        const query = useAggregatedData('test-dashboard-id', {})
        return {
          retained: useRetainedQueryState(
            {
              data: query.data,
              error: query.error,
              dataUpdatedAt: query.dataUpdatedAt,
            },
            { boundary: 0 },
          ),
          refetch: query.refetch,
        }
      },
      { wrapper: createWrapper() },
    )

    await waitFor(() => expect(result.current.retained.hasData).toBe(true))
    void result.current.refetch()

    await waitFor(() => expect(result.current.retained.isInitialError).toBe(true))
    expect(result.current.retained.data).toBeUndefined()
    expect(result.current.retained.isStale).toBe(false)
    expect(result.current.retained.staleMessage).toBe('')
  })
})
