/**
 * The pure observation policy of the managed batch lane.
 *
 * Status observation inside {@link createManagedBatchController} has exactly
 * three decisions that depend on nothing but the read outcome: how long to wait
 * before the next read, whether a read failure ends the run instead of being
 * retried, and when the finite poll budget is spent. They were local helpers of
 * the controller; they live here so a caller — and a test — can exercise them
 * without a lane, a scheduler, storage or React.
 *
 * This module is behaviour, not orchestration: it holds no state, schedules no
 * timer, sends no request and owns no lane. The controller keeps the request,
 * the timers, the cancellation, the write intent, the identity and the lane
 * ownership, and it calls these functions at exactly the points it always did.
 *
 * Dependency direction is one-way: this module imports only the controller's
 * types and its frozen observation budget, and the controller imports the
 * policy. Nothing imports a controller function from here, so no cycle exists.
 */

import { OBSERVATION_LIMITS } from './useManagedBatchController'
import type {
  ManagedBatchFailure,
  ManagedBatchObservationStop,
} from './useManagedBatchController'
import type { BatchStatus } from '../../../shared/types/ingestionBatch.types'

/** What the poll budget measures: reads dispatched and time since the first poll. */
export interface BoundedReadBudget {
  readonly reads: number
  readonly elapsedMs: number
}

/** A finite `Retry-After` header value in milliseconds, read only when present. */
export function finiteRetryAfterMs(error: unknown): number | null {
  if (typeof error !== 'object' || error === null || !('response' in error)) return null
  const response = (error as { response?: { headers?: unknown } }).response
  if (typeof response !== 'object' || response === null) return null
  const headers = response.headers
  if (typeof headers !== 'object' || headers === null) return null
  const raw = (headers as Record<string, unknown>)['retry-after']
  if (typeof raw !== 'string' && typeof raw !== 'number') return null
  const seconds = Number(raw)
  if (!Number.isFinite(seconds) || seconds < 0) return null
  return Math.round(seconds * 1000)
}

/**
 * Scheduled delay after one transient read, or `null` when the rung is spent.
 *
 * The backoff ladder is 2, 5 and 10 seconds; a fourth consecutive transient
 * read has no rung and pauses the loop. A finite `Retry-After` up to 30
 * seconds raises the rung, never shortens it, so a server cannot speed the
 * loop past the contract.
 */
export function transientDelay(retries: number, cause: unknown): number | null {
  const base = retries > 0 ? OBSERVATION_LIMITS.transientBackoffMs[retries - 1] : undefined
  if (base === undefined) return null
  const requested = finiteRetryAfterMs(cause)
  if (requested !== null && requested <= OBSERVATION_LIMITS.maxRetryAfterMs) {
    return Math.max(base, requested)
  }
  return base
}

/**
 * Pause conditions that end observation for this run, never retried.
 *
 * A refusal to answer is not a server failure: 401/403/404 end the run and
 * the lane keeps the last published view.
 */
export function pauseStop(failure: ManagedBatchFailure): ManagedBatchObservationStop | null {
  if (failure.status === 404 || failure.kind === 'not_found') return 'not_found'
  if (failure.status === 403 || failure.kind === 'forbidden') return 'forbidden'
  if (failure.status === 401) return 'forbidden'
  return null
}

/**
 * Whether the finite poll budget is spent: the read cap or the elapsed window.
 *
 * `windowMs` is the run's own frozen elapsed window — an advertised value when
 * the producer offered a valid one, the legacy budget otherwise. The hard read
 * cap is shared by every run and is never raised by an advertisement. Neither
 * arm is rebased on a response: `reads` and `elapsedMs` are the run's own
 * counters. Exhausting the budget pauses the loop, never fails the lane.
 */
export function boundedReadBudgetSpent(
  budget: BoundedReadBudget & { readonly windowMs?: number },
): boolean {
  return (
    budget.reads >= OBSERVATION_LIMITS.maxPollReads ||
    budget.elapsedMs >= (budget.windowMs ?? OBSERVATION_LIMITS.pollBudgetMs)
  )
}

/**
 * The elapsed window a run should use, from the read that opened its budget.
 *
 * The producer's `observation_window_seconds` is a recommendation, not a
 * deadline and not a completion promise, so it is consumed defensively:
 * absent, `null`, non-finite, non-positive or non-numeric all keep the accepted
 * legacy window, and a valid value is clamped to the 60-minute ceiling. The
 * returned number is in milliseconds.
 */
export function advertisedWindowMs(read: BatchStatus | undefined): number {
  const advertised = read?.observation_window_seconds
  if (typeof advertised !== 'number' || !Number.isFinite(advertised) || advertised <= 0) {
    return OBSERVATION_LIMITS.pollBudgetMs
  }
  return Math.min(advertised * 1000, OBSERVATION_LIMITS.maxAdvertisedWindowMs)
}

/**
 * The healthy poll cadence at `elapsedMs` into a run: the accepted 2 seconds for
 * the first minute, then the steady 15 seconds.
 *
 * The fast opening minute keeps a short import feeling immediate; the steady
 * cadence afterwards is what makes a long advertised window affordable inside
 * the hard read cap.
 */
export function healthyCadenceMs(elapsedMs: number): number {
  return elapsedMs < OBSERVATION_LIMITS.fastCadenceMs
    ? OBSERVATION_LIMITS.pollIntervalMs
    : OBSERVATION_LIMITS.steadyPollIntervalMs
}

/**
 * Bound a wanted delay by the frozen window left: `min(wanted, remaining)`.
 *
 * A cadence or backoff rung is a *desire*, never a permission to read after the
 * run's frozen window. A window shorter than the cadence therefore yields the
 * remainder, and an already-expired window yields `0` — which the caller must
 * treat as "spent", not as "fire now".
 */
export function withinWindowDelay(wantedMs: number, remainingMs: number): number {
  return Math.max(0, Math.min(wantedMs, remainingMs))
}
