import { describe, expect, it } from 'vitest'
import type { BatchStatus } from '../../../../shared/types/ingestionBatch.types'
import {
  OBSERVATION_LIMITS,
  type ManagedBatchFailure,
  type ManagedBatchObservationStop,
} from '../useManagedBatchController'
import {
  advertisedWindowMs,
  boundedReadBudgetSpent,
  finiteRetryAfterMs,
  healthyCadenceMs,
  pauseStop,
  transientDelay,
  withinWindowDelay,
} from '../managedBatchObservationPolicy'

// ---------------------------------------------------------------------------
// 036 · the observation policy is headless.
//
// These cases call the extracted policy directly: no controller, no lane, no
// scheduler and no React. They pin the accepted timing contract — the backoff
// ladder, the Retry-After ceiling, the stop classes and the poll budget — so the
// extraction cannot quietly change a deadline, a retry bound or a stop reason.
// ---------------------------------------------------------------------------

const BACKOFF = OBSERVATION_LIMITS.transientBackoffMs
const MAX_RETRY_AFTER = OBSERVATION_LIMITS.maxRetryAfterMs

/** The minimal read outcome the window hint is read from; no other field matters. */
function statusWith(hint: unknown): BatchStatus {
  return { observation_window_seconds: hint } as unknown as BatchStatus
}

function retryAfterError(seconds: string | number): Error {
  const error = new Error('too many requests') as Error & {
    response: { status: number; headers: Record<string, string | number> }
  }
  error.response = { status: 429, headers: { 'retry-after': seconds } }
  return error
}

function failure(overrides: Partial<ManagedBatchFailure> = {}): ManagedBatchFailure {
  return { kind: 'unknown', status: 500, message: 'server fault', cause: new Error('boom'), ...overrides }
}

describe('managed batch observation policy', () => {
  it('carries the accepted backoff ladder and ceiling unchanged', () => {
    expect([...BACKOFF]).toEqual([2_000, 5_000, 10_000])
    expect(MAX_RETRY_AFTER).toBe(30_000)
  })

  describe('finiteRetryAfterMs', () => {
    it('reads a finite header value in whole milliseconds', () => {
      expect(finiteRetryAfterMs(retryAfterError('3'))).toBe(3_000)
      expect(finiteRetryAfterMs(retryAfterError(1.5))).toBe(1_500)
      expect(finiteRetryAfterMs(retryAfterError('0'))).toBe(0)
    })

    it('ignores an absent, non-numeric or negative value', () => {
      expect(finiteRetryAfterMs(new Error('plain'))).toBeNull()
      expect(finiteRetryAfterMs(null)).toBeNull()
      expect(finiteRetryAfterMs(retryAfterError('soon'))).toBeNull()
      expect(finiteRetryAfterMs(retryAfterError('-1'))).toBeNull()
      expect(finiteRetryAfterMs({ response: { headers: null } })).toBeNull()
      expect(finiteRetryAfterMs({ response: { headers: { 'retry-after': {} } } })).toBeNull()
    })
  })

  describe('transientDelay', () => {
    it('walks the ladder from the first transient read', () => {
      const cause = new Error('network')
      expect(transientDelay(1, cause)).toBe(2_000)
      expect(transientDelay(2, cause)).toBe(5_000)
      expect(transientDelay(3, cause)).toBe(10_000)
    })

    it('pauses once the ladder is spent', () => {
      expect(transientDelay(4, new Error('network'))).toBeNull()
      expect(transientDelay(0, new Error('network'))).toBeNull()
    })

    it('raises the rung to a finite Retry-After that stays under the ceiling', () => {
      // 12 s raises the third rung; 1 s does not shorten the 10 s rung.
      expect(transientDelay(3, retryAfterError('12'))).toBe(12_000)
      expect(transientDelay(3, retryAfterError('1'))).toBe(10_000)
      // Exactly the ceiling is still honoured.
      expect(transientDelay(1, retryAfterError(String(MAX_RETRY_AFTER / 1000)))).toBe(MAX_RETRY_AFTER)
    })

    it('keeps the ladder rung when Retry-After exceeds the ceiling', () => {
      expect(transientDelay(1, retryAfterError('31'))).toBe(2_000)
      expect(transientDelay(2, retryAfterError('60'))).toBe(5_000)
    })
  })

  describe('pauseStop', () => {
    const cases: ReadonlyArray<
      readonly [label: string, value: ManagedBatchFailure, expected: ManagedBatchObservationStop | null]
    > = [
      ['404 status', failure({ status: 404 }), 'not_found'],
      ['not_found kind', failure({ status: null, kind: 'not_found' }), 'not_found'],
      ['403 status', failure({ status: 403 }), 'forbidden'],
      ['forbidden kind', failure({ status: null, kind: 'forbidden' }), 'forbidden'],
      ['401 status', failure({ status: 401 }), 'forbidden'],
      ['500 status', failure({ status: 500 }), null],
      ['timeout kind', failure({ status: null, kind: 'timeout' }), null],
      ['429 status', failure({ status: 429 }), null],
    ]

    it.each(cases)('maps %s to its stop class', (_label, value, expected) => {
      expect(pauseStop(value)).toBe(expected)
    })
  })

  describe('boundedReadBudgetSpent', () => {
    it('is spent at the read cap or the elapsed budget, never before', () => {
      expect(boundedReadBudgetSpent({ reads: 0, elapsedMs: 0 })).toBe(false)
      expect(boundedReadBudgetSpent({ reads: OBSERVATION_LIMITS.maxPollReads - 1, elapsedMs: 0 })).toBe(false)
      expect(boundedReadBudgetSpent({ reads: OBSERVATION_LIMITS.maxPollReads, elapsedMs: 0 })).toBe(true)
      expect(boundedReadBudgetSpent({ reads: 1, elapsedMs: OBSERVATION_LIMITS.pollBudgetMs - 1 })).toBe(false)
      expect(boundedReadBudgetSpent({ reads: 1, elapsedMs: OBSERVATION_LIMITS.pollBudgetMs })).toBe(true)
    })

    it('measures the elapsed arm against the run’s own frozen window, not a constant', () => {
      // An advertised run carries its own window; the hard read cap is shared.
      expect(boundedReadBudgetSpent({ reads: 1, elapsedMs: 59_999, windowMs: 60_000 })).toBe(false)
      expect(boundedReadBudgetSpent({ reads: 1, elapsedMs: 60_000, windowMs: 60_000 })).toBe(true)
      expect(boundedReadBudgetSpent({ reads: OBSERVATION_LIMITS.maxPollReads, elapsedMs: 0, windowMs: 60_000_000 }))
        .toBe(true)
    })
  })

  // -------------------------------------------------------------------------
  // 145 · an advertised window narrows or widens the policy, but is only ever
  // a recommendation: it is clamped, it is frozen once per run, and a client
  // that never sees it keeps the accepted legacy numbers exactly.
  // -------------------------------------------------------------------------

  describe('advertisedWindowMs', () => {
    it('returns the advertised value in milliseconds', () => {
      expect(advertisedWindowMs(statusWith(2_700))).toBe(2_700_000)
      expect(advertisedWindowMs(statusWith(900))).toBe(900_000)
    })

    it('keeps the legacy window when the hint is absent or null', () => {
      expect(advertisedWindowMs(statusWith(undefined))).toBe(OBSERVATION_LIMITS.pollBudgetMs)
      expect(advertisedWindowMs(statusWith(null))).toBe(OBSERVATION_LIMITS.pollBudgetMs)
      expect(advertisedWindowMs(undefined)).toBe(OBSERVATION_LIMITS.pollBudgetMs)
    })

    it.each([['zero', 0], ['negative', -5], ['not a number', Number.NaN],
      ['infinite', Number.POSITIVE_INFINITY], ['a string', '2700' as unknown as number],
      ['an object', {} as unknown as number]])('keeps the legacy window for a malformed hint (%s)', (_label, hint) => {
      expect(advertisedWindowMs(statusWith(hint))).toBe(OBSERVATION_LIMITS.pollBudgetMs)
    })

    it('clamps an advertisement to the 60-minute ceiling', () => {
      expect(advertisedWindowMs(statusWith(99_999))).toBe(OBSERVATION_LIMITS.maxAdvertisedWindowMs)
      expect(OBSERVATION_LIMITS.maxAdvertisedWindowMs).toBe(3_600_000)
      expect(advertisedWindowMs(statusWith(3_600))).toBe(3_600_000)
    })

    it('keeps the finite read cap sufficient at the largest advertised window', () => {
      // The supported boundary: a producer advertising the ceiling. Walking the
      // real cadence over that window must stay inside the hard read cap, so
      // the ceiling is affordable without ever raising it.
      const window = advertisedWindowMs(statusWith(OBSERVATION_LIMITS.maxAdvertisedWindowMs / 1000))
      let elapsed = 0
      let reads = 1
      while (elapsed < window) {
        elapsed += healthyCadenceMs(elapsed)
        reads += 1
      }

      expect(window).toBe(OBSERVATION_LIMITS.maxAdvertisedWindowMs)
      expect(reads).toBeLessThanOrEqual(OBSERVATION_LIMITS.maxPollReads)
      // The wait is finite at every point of the window, including its end.
      expect(healthyCadenceMs(0)).toBe(OBSERVATION_LIMITS.pollIntervalMs)
      expect(healthyCadenceMs(window)).toBe(OBSERVATION_LIMITS.steadyPollIntervalMs)
    })
  })

  describe('withinWindowDelay', () => {
    it('keeps the wanted delay while the window has room for it', () => {
      expect(withinWindowDelay(2_000, 10_000)).toBe(2_000)
      expect(withinWindowDelay(15_000, 15_000)).toBe(15_000)
    })

    it('clamps to the remaining window when the cadence would overrun it', () => {
      expect(withinWindowDelay(2_000, 1_000)).toBe(1_000)
      expect(withinWindowDelay(15_000, 400)).toBe(400)
    })

    it('yields nothing for an already-expired window', () => {
      expect(withinWindowDelay(2_000, 0)).toBe(0)
      expect(withinWindowDelay(2_000, -50)).toBe(0)
    })
  })

  describe('healthyCadenceMs', () => {
    it('polls every 2 seconds for the first minute and every 15 seconds afterwards', () => {
      expect(healthyCadenceMs(0)).toBe(OBSERVATION_LIMITS.pollIntervalMs)
      expect(healthyCadenceMs(59_999)).toBe(OBSERVATION_LIMITS.pollIntervalMs)
      expect(healthyCadenceMs(60_000)).toBe(OBSERVATION_LIMITS.steadyPollIntervalMs)
      expect(healthyCadenceMs(35 * 60_000)).toBe(OBSERVATION_LIMITS.steadyPollIntervalMs)
      expect(OBSERVATION_LIMITS.steadyPollIntervalMs).toBe(15_000)
    })
  })
})
