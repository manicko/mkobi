import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, render, renderHook, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beginAuthenticatedSession } from '../../../shared/auth/tokenStore'
import { DashboardPermission, PackageDataStatus } from '../../../shared/types/enums'
import { ingestionBatchApi } from '../../upload/api/ingestionBatchApi'
import { batchCapabilitiesApi } from '../../upload/api/batchCapabilitiesApi'
import {
  activeManagedBatchLaneCount,
  type ManagedBatchController,
} from '../../upload/model/useManagedBatchController'
import {
  batchWriteIntentStorageKey,
  recordBatchWriteIntent,
} from '../../upload/model/managedBatchPersistence'
import { ManagedDashboardActions } from '../ui/managed/ManagedDashboardActions'
import type { ManagedDataWriteFence } from '../ui/managed/managedDashboardViewState'
import {
  useManagedBatchLane,
  type ManagedBatchLane,
  type ManagedBatchLaneScope,
  type UseManagedBatchLaneParams,
} from '../ui/managed/useManagedBatchLane'

function watchNetwork() {
  const failure = new Error('Lane lifecycle must not dispatch a request.')
  return [
    vi.spyOn(ingestionBatchApi, 'create').mockRejectedValue(failure),
    vi.spyOn(ingestionBatchApi, 'uploadMember').mockRejectedValue(failure),
    vi.spyOn(ingestionBatchApi, 'finalize').mockRejectedValue(failure),
    vi.spyOn(ingestionBatchApi, 'getStatus').mockRejectedValue(failure),
    vi.spyOn(ingestionBatchApi, 'load').mockRejectedValue(failure),
    vi.spyOn(ingestionBatchApi, 'cancel').mockRejectedValue(failure),
    vi.spyOn(ingestionBatchApi, 'clearData').mockRejectedValue(failure),
  ]
}

function ownedController(lane: ManagedBatchLane, scope: ManagedBatchLaneScope): ManagedBatchController {
  const controller = lane.controller
  expect(controller).not.toBeNull()
  if (controller === null) throw new Error('The current scope did not acquire a lane.')
  expect(controller.getSnapshot()).toMatchObject({ ...scope, disposed: false, revoked: false })
  expect(activeManagedBatchLaneCount()).toBe(1)
  return controller
}

function csv(): File {
  return new File(['a,b\n1,2\n'], 'part.csv', { type: 'text/csv' })
}

let scope: ManagedBatchLaneScope
let network: ReturnType<typeof watchNetwork>

beforeEach(() => {
  sessionStorage.clear()
  scope = {
    actorId: 'lane-actor',
    sessionRevision: beginAuthenticatedSession(),
    dashboardId: 'lane-dashboard',
  }
  network = watchNetwork()
})

afterEach(() => {
  cleanup()
  for (const request of network) expect(request).not.toHaveBeenCalled()
  expect(activeManagedBatchLaneCount()).toBe(0)
  vi.restoreAllMocks()
  sessionStorage.clear()
})

describe('managed batch lane ownership', () => {
  it.each([false, true])('acquires a usable lane with root Strict Mode = %s', (strict) => {
    const { result, unmount } = renderHook(() => useManagedBatchLane({ scope }), {
      reactStrictMode: strict,
    })
    const controller = ownedController(result.current, scope)
    expect(controller.setFiles([csv()]).ok).toBe(true)
    expect(controller.getSnapshot().draft).toHaveLength(1)
    unmount()
    expect(controller.getSnapshot().disposed).toBe(true)
  })

  it('retains the controller and selected files across same-scope rerenders', () => {
    const { result, rerender } = renderHook(
      (params: UseManagedBatchLaneParams) => useManagedBatchLane({
        ...params,
        onCleared: () => undefined,
        onClearFailed: () => undefined,
      }),
      { initialProps: { scope }, reactStrictMode: true },
    )
    const controller = ownedController(result.current, scope)
    expect(controller.setFiles([csv()]).ok).toBe(true)
    const draft = controller.getSnapshot().draft
    const readWriteIntent = result.current.readWriteIntent

    rerender({ scope: { ...scope } })

    expect(ownedController(result.current, scope)).toBe(controller)
    expect(controller.getSnapshot().draft).toBe(draft)
    expect(result.current.readWriteIntent).toBe(readWriteIntent)
  })

  it.each(['dashboard', 'actor', 'session'] as const)(
    'exposes only the current scope when the %s changes',
    async (changed) => {
      const observed: Array<{ scope: ManagedBatchLaneScope; controller: ManagedBatchController | null }> = []
      const { result, rerender } = renderHook((current: ManagedBatchLaneScope) => {
        const lane = useManagedBatchLane({ scope: current })
        observed.push({ scope: current, controller: lane.controller })
        return lane
      }, { initialProps: scope, reactStrictMode: true })
      const previous = ownedController(result.current, scope)
      let current = { ...scope }
      if (changed === 'dashboard') current.dashboardId = 'other-dashboard'
      if (changed === 'actor') current.actorId = 'other-actor'
      if (changed === 'session') {
        act(() => { current = { ...scope, sessionRevision: beginAuthenticatedSession() } })
        expect(previous.getSnapshot().revoked).toBe(true)
      }
      observed.length = 0

      rerender(current)

      const controller = ownedController(result.current, current)
      expect(controller).not.toBe(previous)
      expect(previous.getSnapshot().disposed).toBe(true)
      expect(await previous.start(scope.sessionRevision)).toMatchObject({ ok: false, reason: 'disposed' })
      expect(observed[0]?.controller).toBeNull()
      for (const publication of observed) {
        if (publication.controller === null) continue
        expect(publication.controller.getSnapshot()).toMatchObject(publication.scope)
        expect(publication.controller).toBe(controller)
      }
    },
  )

  it('disposes immediately and releases ownership for a genuine remount without a Cancel', async () => {
    const first = renderHook(() => useManagedBatchLane({ scope }), { reactStrictMode: true })
    const controller = ownedController(first.result.current, scope)
    expect(controller.setFiles([csv()]).ok).toBe(true)
    const competing = renderHook(() => useManagedBatchLane({ scope }), { reactStrictMode: true })
    expect(competing.result.current.controller).toBeNull()
    competing.unmount()
    expect(controller.getSnapshot().disposed).toBe(false)

    first.unmount()

    expect(controller.getSnapshot().disposed).toBe(true)
    expect(activeManagedBatchLaneCount()).toBe(0)
    expect(controller.setFiles([csv()])).toMatchObject({ ok: false, reason: 'disposed' })
    expect(await controller.start(scope.sessionRevision)).toMatchObject({ ok: false, reason: 'disposed' })
    const second = renderHook(() => useManagedBatchLane({ scope }), { reactStrictMode: true })
    const replacement = ownedController(second.result.current, scope)
    expect(replacement).not.toBe(controller)
    expect(replacement.setFiles([csv()]).ok).toBe(true)
  })

  it('preserves stored write intent and binds its reader to the current scope', () => {
    recordBatchWriteIntent(sessionStorage, {
      identity: scope,
      dashboardId: scope.dashboardId,
      memberIds: ['member-1'],
      stages: { create: 'sent' },
    })
    const stored = sessionStorage.getItem(batchWriteIntentStorageKey(scope))
    const writes = vi.spyOn(Storage.prototype, 'setItem')
    const { result, rerender, unmount } = renderHook(
      (current: ManagedBatchLaneScope) => useManagedBatchLane({ scope: current }),
      { initialProps: scope, reactStrictMode: true },
    )
    const priorRead = result.current.readWriteIntent
    expect(priorRead()).toMatchObject({ kind: 'current', pending: ['create'] })

    rerender({ ...scope, dashboardId: 'other-dashboard' })

    expect(result.current.readWriteIntent()).toMatchObject({ kind: 'absent' })
    expect(priorRead()).toMatchObject({ kind: 'current', pending: ['create'] })
    unmount()
    expect(sessionStorage.getItem(batchWriteIntentStorageKey(scope))).toBe(stored)
    expect(writes).not.toHaveBeenCalled()
  })
})

it('opens real Upload data actions for an empty dashboard without an audience under root Strict Mode', async () => {
  const user = userEvent.setup()
  const unexpectedFence = vi.fn<ManagedDataWriteFence['refreshAfterBatch']>(() =>
    Promise.reject(new Error('Opening Upload data must not fence a data write.')))
  const fence: ManagedDataWriteFence = {
    refreshAfterBatch: unexpectedFence,
    acceptClearResult: unexpectedFence,
    reconcileCurrentData: unexpectedFence,
  }
  function EmptyDashboardActions() {
    const { controller, readWriteIntent } = useManagedBatchLane({ scope })
    return controller === null ? null : (
      <ManagedDashboardActions
        permission={DashboardPermission.EDIT}
        {...scope}
        dashboardName="Empty dashboard"
        controller={controller}
        fence={fence}
        dataStatus={PackageDataStatus.EMPTY}
        storage={sessionStorage}
        readWriteIntent={readWriteIntent}
      />
    )
  }
  render(<EmptyDashboardActions />, { reactStrictMode: true })
  expect(screen.getByRole('button', { name: 'Upload data' })).toBeEnabled()
  expect(screen.getByRole('button', { name: 'Reset data' })).toBeEnabled()

  await user.click(screen.getByRole('button', { name: 'Upload data' }))

  const dialog = await screen.findByRole('dialog', { name: 'Upload data' })
  expect(within(dialog).getByText(/No files selected yet/)).toBeVisible()
  expect(within(dialog).getByRole('button', { name: 'Start the batch' })).toBeDisabled()
  await user.click(within(dialog).getByRole('button', { name: 'Hide' }))
  expect(await screen.findByRole('button', { name: 'Upload data' })).toBeEnabled()
  expect(unexpectedFence).not.toHaveBeenCalled()
})

// ---------------------------------------------------------------------------
// 224 · the effective upload policy comes from the capability read.
// ---------------------------------------------------------------------------

describe('managed batch capability read', () => {
  const POLICY = {
    maxMembers: 7,
    maxMemberCompressedBytes: 10 * 1024 * 1024,
    maxTotalCompressedBytes: 70 * 1024 * 1024,
    acceptedExtensions: ['csv', 'csv.gz'] as const,
    admissionTimeoutMs: 120_000,
  }

  it('announces the read policy on the lane and sends the exact scope', async () => {
    const read = vi.spyOn(batchCapabilitiesApi, 'read').mockResolvedValue({
      ok: true,
      policy: { ...POLICY, acceptedExtensions: ['csv', 'csv.gz'] },
    })
    const { result } = renderHook(() => useManagedBatchLane({ scope }))
    const controller = ownedController(result.current, scope)
    expect(controller.getSnapshot().capability.status).toBe('unset')

    await act(async () => { await result.current.reloadCapabilities() })

    expect(read).toHaveBeenCalledWith(scope.dashboardId, {
      actorId: scope.actorId,
      sessionRevision: scope.sessionRevision,
    })
    expect(controller.getSnapshot().capability).toMatchObject({
      status: 'ready',
      policy: { maxMembers: 7 },
    })
    expect(controller.setFiles([csv()]).ok).toBe(true)
  })

  it('keeps the draft and withholds Start when the read fails', async () => {
    vi.spyOn(batchCapabilitiesApi, 'read').mockResolvedValue({
      ok: false,
      failure: { kind: 'unknown', status: 500, message: 'The policy could not be read.', cause: null },
    })
    const { result } = renderHook(() => useManagedBatchLane({ scope }))
    const controller = ownedController(result.current, scope)
    expect(controller.setFiles([csv()]).ok).toBe(true)

    await act(async () => { await result.current.reloadCapabilities() })

    expect(controller.getSnapshot().capability).toMatchObject({ status: 'unavailable' })
    expect(controller.getSnapshot().draft).toHaveLength(1)
    await expect(controller.start(scope.sessionRevision)).resolves.toMatchObject({
      ok: false,
      reason: 'capability_unavailable',
    })
  })

  it('discards an answer that arrives after the scope was replaced', async () => {
    let settle: ((value: Awaited<ReturnType<typeof batchCapabilitiesApi.read>>) => void) | null = null
    vi.spyOn(batchCapabilitiesApi, 'read').mockImplementation(() => new Promise((resolve) => {
      settle = resolve
    }))
    const { result, rerender } = renderHook(
      (current: ManagedBatchLaneScope) => useManagedBatchLane({ scope: current }),
      { initialProps: scope },
    )
    const first = ownedController(result.current, scope)
    act(() => { void result.current.reloadCapabilities() })

    const next = { ...scope, dashboardId: 'other-dashboard' }
    rerender(next)
    const second = ownedController(result.current, next)
    expect(first.getSnapshot().revoked).toBe(false)

    await act(async () => {
      settle?.({ ok: true, policy: { ...POLICY, acceptedExtensions: ['csv', 'csv.gz'] } })
      await Promise.resolve()
    })

    // The old lane was disposed by its own cleanup, and the answer was dropped
    // rather than announced to the replacement lane.
    expect(first.getSnapshot().disposed).toBe(true)
    expect(first.getSnapshot().capability.status).toBe('loading')
    expect(second.getSnapshot().capability.status).toBe('unset')
  })
})
