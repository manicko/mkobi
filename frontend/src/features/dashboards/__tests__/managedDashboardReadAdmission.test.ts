import { describe, it, expect, vi } from 'vitest'
import {
  createManagedReadAdmission,
  managedReadScopeKey,
  type ManagedReadScope,
} from '../model/managedDashboardReadAdmission'

// Task 182. The admission primitive exists so market, structure, option-page and
// replacement reads of one dashboard cannot compete for the same server budget.
// These cases pin the lease lifecycle: FIFO among live waiters, prompt queued
// cancellation, refusal before dispatch, no credit released by an abort alone,
// idempotent release, progress after a failure, independent scopes, idle reuse
// and a registry that drains. Every case constructs its own instance, so no
// state survives into another case or file.

/** The default physical scope under test. */
function scope(overrides: Partial<ManagedReadScope> = {}): ManagedReadScope {
  return { actorId: 'actor-1', sessionRevision: 3, dashboardId: 'dash-1', ...overrides }
}

/** Let every already-queued microtask run. */
async function settleMicrotasks(): Promise<void> {
  await Promise.resolve()
  await Promise.resolve()
  await Promise.resolve()
}

describe('managedDashboardReadAdmission — scoped lease lifecycle', () => {
  it('keys a scope by actor, session revision and dashboard only', () => {
    expect(managedReadScopeKey(scope())).toBe(managedReadScopeKey({ ...scope() }))
    expect(managedReadScopeKey(scope())).not.toBe(managedReadScopeKey(scope({ actorId: 'actor-2' })))
    expect(managedReadScopeKey(scope())).not.toBe(managedReadScopeKey(scope({ sessionRevision: 4 })))
    expect(managedReadScopeKey(scope())).not.toBe(managedReadScopeKey(scope({ dashboardId: 'dash-2' })))
  })

  it('admits same-scope waiters in arrival order and drains when the last lease releases', async () => {
    const admission = createManagedReadAdmission()
    const granted: string[] = []
    const first = await admission.acquire(scope(), new AbortController().signal)
    const second = admission.acquire(scope(), new AbortController().signal)
      .then((release) => { granted.push('second'); return release })
    const third = admission.acquire(scope(), new AbortController().signal)
      .then((release) => { granted.push('third'); return release })

    await settleMicrotasks()
    expect(granted).toEqual([])
    expect(admission.retainedScopeCount()).toBe(1)

    first()
    const releaseSecond = await second
    expect(granted).toEqual(['second'])

    releaseSecond()
    const releaseThird = await third
    expect(granted).toEqual(['second', 'third'])

    releaseThird()
    expect(admission.retainedScopeCount()).toBe(0)
  })

  it('removes and rejects a queued waiter as soon as its signal aborts', async () => {
    const admission = createManagedReadAdmission()
    const release = await admission.acquire(scope(), new AbortController().signal)
    const queued = new AbortController()
    const removeListener = vi.spyOn(queued.signal, 'removeEventListener')
    const waiting = admission.acquire(scope(), queued.signal)
    await settleMicrotasks()

    queued.abort()
    await expect(waiting).rejects.toBe(queued.signal.reason)
    // The refusal carries the signal's own AbortError, never a bespoke class.
    expect((queued.signal.reason as { name?: string }).name).toBe('AbortError')
    // Departure removes the abort listener instead of leaving it registered.
    expect(removeListener).toHaveBeenCalledWith('abort', expect.any(Function))
    // The active lease is untouched by a waiter's cancellation.
    expect(admission.retainedScopeCount()).toBe(1)

    release()
    expect(admission.retainedScopeCount()).toBe(0)
  })

  it('refuses an already-aborted caller before creating any entry', async () => {
    const admission = createManagedReadAdmission()
    const aborted = new AbortController()
    aborted.abort()

    await expect(admission.acquire(scope(), aborted.signal)).rejects.toBe(aborted.signal.reason)
    expect((aborted.signal.reason as { name?: string }).name).toBe('AbortError')
    expect(admission.retainedScopeCount()).toBe(0)
  })

  it('does not release the active slot when a queued waiter is cancelled', async () => {
    const admission = createManagedReadAdmission()
    const first = await admission.acquire(scope(), new AbortController().signal)
    const queued = new AbortController()
    const waiting = admission.acquire(scope(), queued.signal)
    await settleMicrotasks()
    queued.abort()
    await expect(waiting).rejects.toBe(queued.signal.reason)

    let successorGranted = false
    const successor = admission.acquire(scope(), new AbortController().signal)
      .then((release) => { successorGranted = true; return release })
    await settleMicrotasks()
    expect(successorGranted).toBe(false)

    first()
    const releaseSuccessor = await successor
    expect(successorGranted).toBe(true)
    releaseSuccessor()
    expect(admission.retainedScopeCount()).toBe(0)
  })

  it('keeps the lease when the active caller aborts, until its own release', async () => {
    const admission = createManagedReadAdmission()
    const controller = new AbortController()
    const release = await admission.acquire(scope(), controller.signal)

    controller.abort()
    await settleMicrotasks()

    let successorGranted = false
    const successor = admission.acquire(scope(), new AbortController().signal)
      .then((next) => { successorGranted = true; return next })
    await settleMicrotasks()
    expect(successorGranted).toBe(false)

    // Release happens in the operation's `finally` after settlement, not on abort.
    release()
    const releaseSuccessor = await successor
    releaseSuccessor()
  })

  it('releases idempotently without freeing a successor lease', async () => {
    const admission = createManagedReadAdmission()
    const release = await admission.acquire(scope(), new AbortController().signal)

    let successorGranted = false
    const successor = admission.acquire(scope(), new AbortController().signal)
      .then((next) => { successorGranted = true; return next })
    release()
    release()
    const releaseSuccessor = await successor
    expect(successorGranted).toBe(true)

    // A second release from the retired lease must not free the new holder.
    let thirdGranted = false
    const third = admission.acquire(scope(), new AbortController().signal)
      .then((next) => { thirdGranted = true; return next })
    release()
    await settleMicrotasks()
    expect(thirdGranted).toBe(false)

    releaseSuccessor()
    const releaseThird = await third
    releaseThird()
    expect(admission.retainedScopeCount()).toBe(0)
  })

  it('makes progress after a failed operation because the failure path still releases', async () => {
    const admission = createManagedReadAdmission()
    async function run(fail: boolean): Promise<string> {
      const signal = new AbortController().signal
      const release = await admission.acquire(scope(), signal)
      try {
        if (fail) throw new Error('transport failed')
        return 'accepted'
      } finally {
        release()
      }
    }

    await expect(run(true)).rejects.toThrow('transport failed')
    await expect(run(false)).resolves.toBe('accepted')
    expect(admission.retainedScopeCount()).toBe(0)
  })

  it('keeps distinct actor, revision and dashboard scopes independent', async () => {
    const admission = createManagedReadAdmission()
    const first = await admission.acquire(scope(), new AbortController().signal)

    // None of these shares the first caller's physical resource.
    const otherDashboard = await admission.acquire(scope({ dashboardId: 'dash-2' }), new AbortController().signal)
    const otherActor = await admission.acquire(scope({ actorId: 'actor-2' }), new AbortController().signal)
    const otherRevision = await admission.acquire(scope({ sessionRevision: 4 }), new AbortController().signal)
    expect(admission.retainedScopeCount()).toBe(4)

    otherDashboard()
    otherActor()
    otherRevision()
    expect(admission.retainedScopeCount()).toBe(1)
    first()
    expect(admission.retainedScopeCount()).toBe(0)
  })

  it('reuses an idle scope immediately instead of poisoning it for later reads', async () => {
    const admission = createManagedReadAdmission()
    for (let index = 0; index < 3; index += 1) {
      const release = await admission.acquire(scope(), new AbortController().signal)
      expect(admission.retainedScopeCount()).toBe(1)
      release()
      expect(admission.retainedScopeCount()).toBe(0)
    }
    // A scope abandoned by a queued cancellation is idle again as well.
    const active = await admission.acquire(scope(), new AbortController().signal)
    const cancelled = new AbortController()
    const waiting = admission.acquire(scope(), cancelled.signal)
    await settleMicrotasks()
    cancelled.abort()
    await expect(waiting).rejects.toBe(cancelled.signal.reason)
    active()
    expect(admission.retainedScopeCount()).toBe(0)
  })

  it('retains no scope entry while idle across concurrent scopes', async () => {
    const admission = createManagedReadAdmission()
    const dashboards = ['dash-a', 'dash-b', 'dash-c']
    const releases = await Promise.all(
      dashboards.map((dashboardId) => admission.acquire(scope({ dashboardId }), new AbortController().signal)),
    )
    expect(admission.retainedScopeCount()).toBe(dashboards.length)
    for (const release of releases) release()
    expect(admission.retainedScopeCount()).toBe(0)
  })
})
