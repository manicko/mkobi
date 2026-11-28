/**
 * Scoped read admission for owned managed-dashboard reads.
 *
 * One physical managed read per authenticated actor, session revision and
 * dashboard: market, structure, option-page and post-write replacement reads of
 * the same dashboard therefore serialize instead of competing for the same
 * server budget. Different actors or dashboards never block one another.
 *
 * **Why a fourth frontend concurrency primitive.** The neighbours solve
 * different problems and are deliberately not reused:
 *
 * - `authApi`'s writer lane is a *write* lane for credentialed cookie work. It
 *   bounds its queue (`MAX_PENDING_WRITERS`) and expires a waiter after
 *   `RESERVATION_TIMEOUT_MS`.
 * - `coalesceFence` *joins* duplicate fence transitions. It deduplicates, it
 *   never serializes.
 * - `useManagedBatchLane` owns one *write* lane per actor and dashboard.
 *
 * This module is a read mutex; it never deduplicates, never caps the queue and
 * never expires a waiter. It aligns with `authApi` where semantics must match:
 * the release callback is idempotent, it is called only in the caller's
 * `finally` after settlement, and a stale or already-aborted caller is refused
 * **before** dispatch.
 *
 * **Deliberate divergences from `authApi`.** There is no per-waiter admission
 * deadline and no pending bound. A waiter's wait is the sum of the admitted
 * reads ahead of it, which the caller's own loading state already covers; this
 * facility adds no second user-facing failure for a read that never dispatched.
 *
 * **Rejection value.** A refused or aborted acquisition rejects with the
 * signal's own abort reason (`signal.throwIfAborted()`), never a new error kind.
 * Callers classify errors by shape, and a bespoke class would surface a mere
 * filter change as a failed read.
 *
 * **Invariant — a lease is never nested.** `requestManagedV2Query` must not be
 * re-entered inside an acquired lease: a retry or a second read issued from
 * within the protected block would deadlock the scope, because the scope's only
 * lease is held by the same operation. The invariant is asserted, not enforced:
 * exactly one `acquire` call site exists at HEAD and no same-scope nesting path
 * exists (an options read is never issued inside a chart read, `fence()` issues
 * only the detail GET, `replaceScopedRead` is a leaf, and the data-write fence's
 * reads are awaited sequentially).
 *
 * Only active and pending admission metadata is kept: no results, validity or
 * snapshots, no timers, no sweeps, no priorities and no global lock. An idle
 * scope entry is dropped as soon as its lease and waiter list are both empty.
 */

/** The physical resource one managed read competes for; generation is excluded. */
export interface ManagedReadScope {
  actorId: string
  sessionRevision: number
  dashboardId: string
}

/**
 * Deterministic key for one admission scope.
 *
 * A data generation is a property of the response each request validates
 * itself against, never of the physical resource, so it is deliberately absent:
 * pre- and post-publication reads of one dashboard share one budget, and each
 * request keeps its own generation checks.
 */
export function managedReadScopeKey(scope: ManagedReadScope): string {
  return JSON.stringify([scope.actorId, scope.sessionRevision, scope.dashboardId])
}

/** The admission surface one managed-read boundary holds. */
export interface ManagedReadAdmission {
  /**
   * Wait for this scope's lease and resolve to an idempotent release callback.
   *
   * Refuses an already-aborted caller before any entry is created. A queued
   * abort removes that waiter and rejects it with the signal's own reason
   * without disturbing the active lease.
   */
  acquire(scope: ManagedReadScope, signal: AbortSignal): Promise<() => void>
  /**
   * Scopes that still hold an active lease or a live waiter.
   *
   * Zero whenever the boundary is idle; exposed so registry hygiene is
   * assertable without reading internals.
   */
  retainedScopeCount(): number
}

interface ScopeWaiter {
  readonly grant: (release: () => void) => void
}

interface ScopeEntry {
  /** Whether a lease is currently held for this scope. */
  active: boolean
  /** Live waiters in arrival order. Non-empty only while ``active`` is true. */
  waiters: ScopeWaiter[]
}

/** Create an isolated admission registry. The API boundary holds one instance. */
export function createManagedReadAdmission(): ManagedReadAdmission {
  const scopes = new Map<string, ScopeEntry>()

  /**
   * Drop an idle entry, but only if it is still the entry registered for the
   * key: a newer entry for the same scope must never be removed by a late
   * completion of an older one.
   */
  const retireIfIdle = (key: string, entry: ScopeEntry): void => {
    if (!entry.active && entry.waiters.length === 0 && scopes.get(key) === entry) scopes.delete(key)
  }

  /** Hand this scope's lease to its next waiter, or retire the entry. */
  const dispatch = (key: string, entry: ScopeEntry): void => {
    const waiter = entry.waiters.shift()
    if (!waiter) {
      retireIfIdle(key, entry)
      return
    }
    entry.active = true
    waiter.grant(createLease(key, entry))
  }

  /**
   * One granted lease.
   *
   * ``release`` is idempotent, and it only retires the scope entry while this
   * lease still owns it, so a duplicate or late release can never free another
   * request's slot.
   */
  const createLease = (key: string, entry: ScopeEntry): (() => void) => {
    let held = true
    return () => {
      if (!held) return
      held = false
      if (scopes.get(key) !== entry || !entry.active) return
      entry.active = false
      dispatch(key, entry)
    }
  }

  /** Queue one waiter behind the active lease; refuse an aborted one in place. */
  const queue = (key: string, entry: ScopeEntry, signal: AbortSignal): Promise<() => void> =>
    new Promise<() => void>((resolve, reject) => {
      const waiter: ScopeWaiter = {
        grant: (release) => {
          signal.removeEventListener('abort', onAbort)
          resolve(release)
        },
      }
      const onAbort = (): void => {
        const index = entry.waiters.indexOf(waiter)
        if (index < 0) return
        entry.waiters.splice(index, 1)
        signal.removeEventListener('abort', onAbort)
        // The caller's own reason, never a wrapped or bespoke error: the error
        // classifiers have no abort branch and must keep today's behaviour.
        reject(signal.reason as Error)
        retireIfIdle(key, entry)
      }
      signal.addEventListener('abort', onAbort)
      entry.waiters.push(waiter)
    })

  return {
    acquire: async (scope, signal) => {
      signal.throwIfAborted()
      const key = managedReadScopeKey(scope)
      const existing = scopes.get(key)
      if (!existing) {
        const created: ScopeEntry = { active: true, waiters: [] }
        scopes.set(key, created)
        return createLease(key, created)
      }
      if (!existing.active) {
        existing.active = true
        return createLease(key, existing)
      }
      return queue(key, existing, signal)
    },
    retainedScopeCount: () => scopes.size,
  }
}
