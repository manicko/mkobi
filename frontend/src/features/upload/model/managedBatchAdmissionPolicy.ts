/**
 * The pure admission-window policy of the managed batch lane.
 *
 * Two decisions depend on nothing but the advertised policy and one observed
 * status pair, so they live here instead of inside the controller:
 *
 * - how long the local admission/transfer/finalize window may run for a
 *   duration the producer advertised, and
 * - where one `(server_time, admission_deadline)` pair puts that deadline on a
 *   monotonic clock.
 *
 * The module is behaviour, not orchestration: it holds no state, sends no
 * request and schedules no timer. The controller keeps the lane, the dispatch
 * and the accounting, and calls these functions at exactly the points it
 * always did.
 *
 * Dependency direction matches {@link ./managedBatchObservationPolicy}: this
 * module reads the controller's frozen observation ceiling, and nothing here is
 * evaluated at module scope, so no initialisation cycle exists.
 */

import { OBSERVATION_LIMITS } from './useManagedBatchController'

/**
 * How much earlier than the advertised deadline the local window closes.
 *
 * The producer's admission window is the authority. The local window is that
 * duration minus this allowance, so a create/PUT/finalize dispatched at the
 * last local millisecond still reaches the producer inside the server's own
 * window. It never makes the local window longer than the advertised one.
 */
export const ADMISSION_TRAVEL_ALLOWANCE_MS = 10_000

/**
 * The local admission window for one advertised duration, in milliseconds.
 *
 * A non-finite or non-positive advertisement has no usable window, so it yields
 * `0` — a spent budget, never an unlimited one. A value beyond the client's
 * ceiling is clamped exactly as the observation window is; neither arm can
 * extend the producer's own budget.
 */
export function admissionBudgetMs(admissionTimeoutMs: number): number {
  if (!Number.isFinite(admissionTimeoutMs) || admissionTimeoutMs <= 0) return 0
  const advertised = Math.min(admissionTimeoutMs, OBSERVATION_LIMITS.maxAdvertisedWindowMs)
  return Math.max(0, advertised - ADMISSION_TRAVEL_ALLOWANCE_MS)
}

/** The observed status pair, as received, plus this client's monotonic read. */
export interface AnchoredAdmissionDeadlineInput {
  /** The database instant the producer observed the batch at, ISO-8601. */
  readonly serverTime: string | null | undefined
  /** The persisted absolute instant the admission window closes, ISO-8601. */
  readonly admissionDeadline: string | null | undefined
  /** The monotonic clock reading taken when the answer arrived, in milliseconds. */
  readonly observedAt: number
}

/**
 * Put one observed server deadline on the local monotonic clock.
 *
 * The remaining server window is `admission_deadline - server_time`, so the two
 * clocks are compared on the producer's own basis and no host/container skew
 * enters. The arrival reading is conservative twice over: it starts at the
 * moment the answer was received (never earlier) and it subtracts one travel
 * allowance for the request that carried it. A pair that is already past, or
 * unparseable, anchors at the arrival instant or not at all.
 *
 * Returns the monotonic instant the window closes, or `null` when the pair
 * cannot be trusted.
 */
export function anchoredAdmissionDeadline(input: AnchoredAdmissionDeadlineInput): number | null {
  if (!Number.isFinite(input.observedAt)) return null
  const serverTime = typeof input.serverTime === 'string' ? Date.parse(input.serverTime) : Number.NaN
  const deadline = typeof input.admissionDeadline === 'string'
    ? Date.parse(input.admissionDeadline)
    : Number.NaN
  if (!Number.isFinite(serverTime) || !Number.isFinite(deadline)) return null
  const remaining = deadline - serverTime
  if (!Number.isFinite(remaining) || remaining <= 0) return input.observedAt
  return input.observedAt + Math.max(0, remaining - ADMISSION_TRAVEL_ALLOWANCE_MS)
}
