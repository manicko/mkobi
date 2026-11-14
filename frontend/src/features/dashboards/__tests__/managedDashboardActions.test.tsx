import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { ComponentProps } from 'react'
import { IngestionBatchStatus, IngestionCleanupStatus, PackageDataStatus } from '../../../shared/types/enums'
import type { DashboardPackageDataState } from '../../../shared/types/ingestionBatch.types'
import type { BatchViewSuccess } from '../../upload/model/managedBatchState'
import type {
  ManagedBatchCommandResult,
  ManagedBatchController,
  ManagedBatchSnapshot,
} from '../../upload/model/useManagedBatchController'
import { beginAuthenticatedSession } from '../../../shared/auth/tokenStore'
import {
  CLEAR_DASHBOARD_CONFIGURATION_RETAINED_MESSAGE,
  ClearDashboardDataDialog,
} from '../ui/managed/ClearDashboardDataDialog'
import { ManagedDashboardActions } from '../ui/managed/ManagedDashboardActions'
import type { ManagedDataWriteFence } from '../ui/managed/managedDashboardViewState'

/**
 * Every case here renders the real dashboard action surfaces,
 * so its cost is IO/CPU contention rather than assertion work. The measured
 * maximum in the full 73-file gate was 1458 ms.
 * The observed in-gate contention factor is 3.6x, so 8 s keeps ~2x headroom
 * over the slowest case and keeps the file off the 5 s default.
 */
const SUITE_TIMEOUT_MS = 8_000

// Task 024. The host's upload and reset controls are composed over the accepted
// controller (015-019), the fence (022) and the dialog. Every case asserts an
// observable outcome: which controls an ACL admits, whether a request was sent,
// how many, which transcript entries survive the dialog closing, and whether a
// result that arrives after the user left is suppressed.
//
// The unit under test is the ACTION COMPOSITION, not the batch lane: it receives
// the lane it must drive. Dialog and header nodes are found through the DOM
// rather than by accessible role, because MUI marks the app root `aria-hidden`
// for an open modal and a role query would then skip the header.

const CONFIRM_BUTTON = /reset data|delete imported data|confirm/i
const DISMISS_BUTTON = /cancel|keep imported data/i
const TRANSCRIPT = '[data-testid="managed-data-action-transcript"]'

// ---------------------------------------------------------------------------
// Accent-insensitive copy matching.
// ---------------------------------------------------------------------------

const diacritics = /[\u0300-\u036f]/g

function flat(text: string | null | undefined): string {
  return (text ?? '').normalize('NFD').replace(diacritics, '').toLowerCase()
}

function textIn(element: HTMLElement, pattern: RegExp): boolean {
  return pattern.test(flat(element.textContent))
}

function buttonIn(root: ParentNode, name: RegExp, optional = false): HTMLElement | null {
  const button = Array.from(root.querySelectorAll<HTMLElement>('button'))
    .find((candidate) => name.test(candidate.textContent ?? '')) ?? null
  if (button === null && !optional) throw new Error(`Missing button ${String(name)}`)
  return button
}

function headerAction(name: RegExp): HTMLElement {
  const header = document.querySelector<HTMLElement>('[data-testid="host-header"]')
  if (header === null) throw new Error('Missing host header')
  return buttonIn(header, name) as HTMLElement
}

function maybeHeaderAction(name: RegExp): HTMLElement | null {
  const header = document.querySelector<HTMLElement>('[data-testid="host-header"]')
  return header === null ? null : buttonIn(header, name, true)
}

/** The most recently mounted action component root. */
function surface(): HTMLElement {
  const root = document.querySelector<HTMLElement>('[data-testid="managed-dashboard-actions"]')
  if (root === null) throw new Error('Missing action surface')
  return root
}

async function waitForTranscript(): Promise<HTMLElement> {
  await waitFor(() => { expect(queryTranscript()).not.toBeNull() })
  const found = queryTranscript()
  if (found === null) throw new Error('Missing last data action transcript')
  return found
}

function queryTranscript(): HTMLElement | null {
  return document.querySelector<HTMLElement>(TRANSCRIPT)
}

/** Whether no dialog portal is currently showing anything. */
function dialogClosed(): boolean {
  return document.querySelectorAll('[role="dialog"]').length === 0
}

async function openClearAndConfirm(user: ReturnType<typeof userEvent.setup>): Promise<void> {
  await user.click(headerAction(/reset data/i))
  const dialog = await screen.findByRole('dialog')
  await user.click(buttonIn(dialog, CONFIRM_BUTTON) as HTMLElement)
}

// ---------------------------------------------------------------------------
// The controller double: it records each command with its arguments.
// ---------------------------------------------------------------------------

function idleSnapshot(): ManagedBatchSnapshot {
  return {
    actorId: 'actor-1', dashboardId: 'dashboard-1', sessionRevision: 1, phase: 'idle',
    draft: [], batchId: null, view: null, fault: null, progress: {}, visible: true, epoch: 0,
    // An idle lane owns no batch id, so no read-only reconciliation is available.
    transfer: [], uncertain: false, readReconciliationAvailable: false, overlap: null,
    disposed: false, revoked: false,
    observation: { active: false, signal: null, retries: 0, reads: 0, stop: null, uncertainReadsRemaining: 0 },
  }
}

const NOT_FOUND = { ok: false as const, reason: 'not_found' as const }

function createControllerDouble() {
  let snapshot: ManagedBatchSnapshot = idleSnapshot()
  const listeners = new Set<() => void>()
  const clearData = vi.fn<(request: { sessionRevision: number; confirmation: { token: string } }) =>
    Promise<ManagedBatchCommandResult>>()
  const setVisible = vi.fn<(visible: boolean) => void>()
  const start = vi.fn<(sessionRevision: number) => Promise<ManagedBatchCommandResult>>(
    () => Promise.resolve({ ok: false as const, reason: 'disposed' as const }))
  const controller: ManagedBatchController = {
    observeKnownBatch: vi.fn(() => Promise.resolve(NOT_FOUND)),
    setVisible,
    focus: vi.fn(),
    abortObservation: vi.fn(),
    beginUncertainWrite: vi.fn(() => false),
    afterUncertainWrite: vi.fn(() => false),
    uncertainReadsRemaining: vi.fn(() => 0),
    loadObservedWarning: vi.fn(() => Promise.resolve(NOT_FOUND)),
    cancel: vi.fn(() => Promise.resolve(NOT_FOUND)),
    clearData,
    statusKey: vi.fn(() => null),
    getSnapshot: () => snapshot,
    subscribe: (listener: () => void) => {
      listeners.add(listener)
      return () => { listeners.delete(listener) }
    },
    setFiles: vi.fn(() => ({ ok: false as const, reason: 'disposed' as const })),
    removeDraftMember: vi.fn(() => ({ ok: false as const, reason: 'disposed' as const })),
    reorderDraftMembers: vi.fn(() => ({ ok: false as const, reason: 'disposed' as const })),
    start,
    refreshStatus: vi.fn(() => Promise.resolve(NOT_FOUND)),
    dispose: vi.fn(),
  }
  return {
    controller,
    clearData,
    setVisible,
    start,
    /** Test-only: publish a new snapshot the way the real lane does. */
    publish(next: Partial<ManagedBatchSnapshot>): void {
      snapshot = { ...snapshot, ...next, epoch: snapshot.epoch + 1 }
      for (const listener of listeners) listener()
    },
  }
}

interface FenceResult {
  refreshed: boolean
  accepted?: boolean
  generationId: string
  fencedGenerationId: string | null
  cancelledQueries: number
  removedEntries: number
  replacedQueries: number
  retry?: { kind: 'read_only'; dashboardId: string }
}

const FENCE_OK: FenceResult = {
  refreshed: true, generationId: 'g-next', fencedGenerationId: 'g-old',
  cancelledQueries: 0, removedEntries: 0, replacedQueries: 0,
}

type FenceFn = (call: unknown) => Promise<FenceResult>

function createFenceDouble() {
  const calls: Array<'accept' | 'reconcile' | 'refresh'> = []
  const accept = vi.fn<FenceFn>(() => Promise.resolve({ ...FENCE_OK, accepted: true }))
  const reconcile = vi.fn<FenceFn>(() => Promise.resolve(FENCE_OK))
  const refresh = vi.fn<FenceFn>(() => Promise.resolve(FENCE_OK))
  const fence: ManagedDataWriteFence = {
    refreshAfterBatch: (call) => { calls.push('refresh'); return refresh(call) },
    acceptClearResult: (call) => { calls.push('accept'); return accept(call) },
    reconcileCurrentData: (call) => { calls.push('reconcile'); return reconcile(call) },
  }
  return { fence, calls, accept, reconcile, refresh }
}



const CLEARED_STATE: DashboardPackageDataState = {
  published_revision: null, reset_epoch: 3, published_contract_fingerprint: null,
  status: PackageDataStatus.EMPTY,
}

function clearedResult(): ManagedBatchCommandResult {
  return { ok: true, clear: { dashboardId: 'dashboard-1', dataState: CLEARED_STATE } }
}

function forbiddenResult(): ManagedBatchCommandResult {
  return { ok: false, reason: 'forbidden', failure: { kind: 'forbidden', status: 403, message: 'The reset was not permitted.', cause: null } }
}

function networkResult(): ManagedBatchCommandResult {
  return { ok: false, reason: 'timeout', failure: { kind: 'timeout', status: null, message: 'No answer.', cause: null } }
}

function holdClear(mock: ReturnType<typeof createControllerDouble>['clearData']) {
  const pending: Array<(result: ManagedBatchCommandResult) => void> = []
  mock.mockImplementation(() => new Promise<ManagedBatchCommandResult>((resolve) => { pending.push(resolve) }))
  return pending
}

function completedView(): BatchViewSuccess {
  return {
    ok: true, batchId: 'batch-1', generation: 1, status: IngestionBatchStatus.COMPLETED, phase: 'completed',
    code: 'ok', terminal: true, load: null, loadEnabled: false, stopEnabled: false, retryable: false,
    completed: true, transfer: { mode: 'authoritative', percent: 100, complete: true },
    server: { percent: 100, uploaded: 1, prepared: 1, total: 1 }, progressLabel: 'Transfer complete',
    counts: { total: 1, uploaded: 1, prepared: 1, completed: 1, failed: 0 }, members: [],
    result: {
      counts: { source_rows: 10, eligible_rows: 10, excluded_rows: 0, aggregate_rows: 10 },
      published_revision: 4, incoming_dates: [],
    },
    cleanup: { status: IngestionCleanupStatus.COMPLETED, terminal: true, failure: null, notice: null },
    delivery: { state: 'observed' }, failure: { code: null, detail: null }, failureSource: null,
    notices: [{ kind: 'overlap', severity: 'info', message: 'The incoming dates overlap published data.' }],
    history: [], at: '2026-01-01T00:00:00Z',
  }
}

// ---------------------------------------------------------------------------
// Render helper: the host header region around the composed actions.
// ---------------------------------------------------------------------------

type ActionProps = ComponentProps<typeof ManagedDashboardActions>

let sessionRevision = 1

function renderActions(overrides: Partial<ActionProps> = {}) {
  const lane = createControllerDouble()
  const fence = createFenceDouble()
  const props: ActionProps = {
    permission: 'edit',
    dashboardId: 'dashboard-1',
    dashboardName: 'Managed Dashboard',
    actorId: 'actor-1',
    sessionRevision,
    controller: lane.controller,
    fence: fence.fence,
    dataStatus: PackageDataStatus.COMPATIBLE,
    storage: sessionStorage,
    ...overrides,
  }
  const view = render(
    <header data-testid="host-header">
      <button type="button">Export PNG</button>
      <div data-testid="managed-dashboard-actions">
        <ManagedDashboardActions {...props} />
      </div>
    </header>
  )
  return { ...view, lane, fence }
}

beforeEach(() => {
  sessionStorage.clear()
  sessionRevision = beginAuthenticatedSession('test-token')
  let counter = 0
  vi.spyOn(globalThis.crypto, 'randomUUID').mockImplementation(
    () => `00000000-0000-4000-8000-${String(++counter).padStart(12, '0')}`,
  )
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  sessionStorage.clear()
})

describe('ClearDashboardDataDialog copy', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('names the dashboard and states what is deleted and what is retained', () => {
    render(<ClearDashboardDataDialog open dashboardName="Theiss" busy={false} onDismiss={vi.fn()} onConfirm={vi.fn()} />)
    const dialog = screen.getByRole('dialog')
    expect(textIn(dialog, /theiss/)).toBe(true)
    expect(textIn(dialog, /imported (rows|data)/)).toBe(true)
    expect(dialog.textContent).toContain(CLEAR_DASHBOARD_CONFIGURATION_RETAINED_MESSAGE)
  })

  it('dismisses without confirming, and confirms once per explicit click', async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 })
    const confirm = vi.fn()
    const dismiss = vi.fn()
    render(<ClearDashboardDataDialog open dashboardName="Theiss" busy={false} onDismiss={dismiss} onConfirm={confirm} />)
    const dialog = screen.getByRole('dialog')
    await user.click(buttonIn(dialog, DISMISS_BUTTON) as HTMLElement)
    expect(dismiss).toHaveBeenCalledTimes(1)
    expect(confirm).not.toHaveBeenCalled()

    await user.click(buttonIn(dialog, CONFIRM_BUTTON) as HTMLElement)
    expect(confirm).toHaveBeenCalledTimes(1)
  })

  it('disables both buttons while one request is in flight', () => {
    render(<ClearDashboardDataDialog open dashboardName="Theiss" busy onDismiss={vi.fn()} onConfirm={vi.fn()} />)
    for (const button of Array.from(screen.getByRole('dialog').querySelectorAll('button'))) {
      expect(button).toBeDisabled()
    }
  })
})

describe('ManagedDashboardActions permission matrix', { timeout: SUITE_TIMEOUT_MS }, () => {
  it.each(['edit', 'admin'] as const)('shows upload and reset for %s', (permission) => {
    renderActions({ permission })
    expect(headerAction(/upload data/i)).toBeEnabled()
    expect(headerAction(/reset data/i)).toBeEnabled()
  })

  it('shows neither mutation control for view', () => {
    renderActions({ permission: 'view' })
    expect(maybeHeaderAction(/upload data/i)).toBeNull()
    expect(maybeHeaderAction(/reset data/i)).toBeNull()
  })

  it('keeps upload reachable for an editor in the reupload-required state and withholds it from a viewer', () => {
    const editor = renderActions({ dataStatus: 'reupload_required' })
    expect(headerAction(/upload data/i)).toBeEnabled()
    editor.unmount()
    renderActions({ permission: 'view', dataStatus: 'reupload_required' })
    expect(maybeHeaderAction(/upload data/i)).toBeNull()
    expect(maybeHeaderAction(/reset data/i)).toBeNull()
  })
})

describe('ManagedDashboardActions upload', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('mounts the managed dialog over the one injected lane and sends nothing on dismiss', async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 })
    const { lane } = renderActions()
    await user.click(headerAction(/upload data/i))

    const dialog = await screen.findByRole('dialog')
    expect(textIn(dialog, /upload data/)).toBe(true)
    expect(lane.setVisible.mock.calls).toContainEqual([true])
    expect(lane.start.mock.calls).toHaveLength(0)
    expect(lane.clearData).not.toHaveBeenCalled()

    await user.click(buttonIn(dialog, /hide/i) as HTMLElement)
    await waitFor(() => { expect(dialogClosed()).toBe(true) })
    expect(lane.setVisible.mock.calls.at(-1)).toEqual([false])
    expect(lane.start.mock.calls).toHaveLength(0)
    expect(lane.clearData).not.toHaveBeenCalled()
  })

  it('fences through the seam exactly once after a committed publication', async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 })
    const { lane, fence } = renderActions()
    await user.click(headerAction(/upload data/i))
    await screen.findByRole('dialog')
    expect(fence.calls).toHaveLength(0)

    act(() => {
      lane.publish({ batchId: 'batch-1', phase: 'observing', view: completedView() })
    })
    await waitFor(() => { expect(fence.refresh).toHaveBeenCalledTimes(1) })
    expect(textIn(await waitForTranscript(), /publication revision 4/i)).toBe(true)

    // The same revision observed again refreshes nothing a second time.
    act(() => {
      lane.publish({ batchId: 'batch-1', phase: 'observing', view: completedView() })
    })
    await act(async () => { await Promise.resolve() })
    expect(fence.refresh).toHaveBeenCalledTimes(1)
  })

  it('records the committed publication even when the fence refresh fails', async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 })
    const { lane, fence } = renderActions()
    fence.refresh.mockRejectedValue(new Error('read failed'))
    await user.click(headerAction(/upload data/i))
    act(() => {
      lane.publish({ batchId: 'batch-1', phase: 'observing', view: completedView() })
    })
    await waitFor(() => { expect(fence.refresh).toHaveBeenCalledTimes(1) })
    expect(textIn(await waitForTranscript(), /published new data/i)).toBe(true)
    expect(lane.clearData).not.toHaveBeenCalled()
  })
})

describe('ManagedDashboardActions reset', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('sends exactly one DELETE per confirmed dialog, and dismiss sends none', async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 })
    const { lane, fence } = renderActions()
    lane.clearData.mockResolvedValue(clearedResult())

    // Dismiss: opens and closes without a request.
    await user.click(headerAction(/reset data/i))
    const dialog = await screen.findByRole('dialog')
    await user.click(buttonIn(dialog, DISMISS_BUTTON) as HTMLElement)
    await waitFor(() => { expect(dialogClosed()).toBe(true) })
    expect(lane.clearData).not.toHaveBeenCalled()
    expect(fence.calls).toHaveLength(0)

    // Confirm: one command, then the 022 fence adopts the result.
    await openClearAndConfirm(user)
    await waitFor(() => { expect(lane.clearData).toHaveBeenCalledTimes(1) })
    await waitFor(() => { expect(fence.accept).toHaveBeenCalledTimes(1) })

    const request = lane.clearData.mock.calls[0][0]
    expect(request.sessionRevision).toBe(sessionRevision)
    expect(request.confirmation).toMatchObject({
      dashboardId: 'dashboard-1', actorId: 'actor-1', sessionRevision,
    })
    expect(request.confirmation.token.length).toBeGreaterThan(0)
    expect(fence.calls).toEqual(['accept'])
    expect(fence.accept.mock.calls[0][0]).toEqual({ dataState: CLEARED_STATE })
  })

  it('mints a fresh confirmation token for every dialog opening', async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 })
    const { lane } = renderActions()
    lane.clearData.mockResolvedValue(clearedResult())

    await openClearAndConfirm(user)
    await waitFor(() => { expect(lane.clearData).toHaveBeenCalledTimes(1) })
    await waitFor(() => { expect(dialogClosed()).toBe(true) })
    await openClearAndConfirm(user)
    await waitFor(() => { expect(lane.clearData).toHaveBeenCalledTimes(2) })

    const [first, second] = lane.clearData.mock.calls
    expect(first[0].confirmation.token).not.toBe(second[0].confirmation.token)
  })

  it('takes the reset out of the interface once confirmed, so one click cannot send twice', async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 })
    const { lane } = renderActions()
    const pending = holdClear(lane.clearData)

    await user.click(headerAction(/reset data/i))
    const dialog = await screen.findByRole('dialog')
    const confirm = buttonIn(dialog, CONFIRM_BUTTON) as HTMLElement
    await user.click(confirm)
    await waitFor(() => { expect(lane.clearData).toHaveBeenCalledTimes(1) })
    await user.click(confirm)
    expect(lane.clearData).toHaveBeenCalledTimes(1)
    expect(pending).toHaveLength(1)
  })

  it('excludes busy states in both directions', async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 })
    // A previous case's ambiguous transcript would legitimately keep the reset
    // read-only, so this case starts from a clean transcript.
    sessionStorage.clear()
    const { lane } = renderActions()

    act(() => { lane.publish({ phase: 'uploading' }) })
    await waitFor(() => { expect(headerAction(/reset data/i)).toBeDisabled() })
    expect(headerAction(/upload data/i)).toBeDisabled()

    act(() => { lane.publish({ phase: 'idle', uncertain: true }) })
    await waitFor(() => { expect(headerAction(/reset data/i)).toBeDisabled() })

    act(() => { lane.publish({ phase: 'idle', uncertain: false }) })
    await waitFor(() => { expect(headerAction(/reset data/i)).toBeEnabled() })

    // A second reset cannot open while the first is in flight, so a double
    // decision never becomes a second DELETE.
    holdClear(lane.clearData)
    await openClearAndConfirm(user)
    await waitFor(() => { expect(lane.clearData).toHaveBeenCalledTimes(1) })
    await waitFor(() => { expect(headerAction(/reset data/i)).toBeDisabled() })
    await user.click(headerAction(/reset data/i))
    expect(lane.clearData).toHaveBeenCalledTimes(1)
  })
})

describe('ManagedDashboardActions clear outcomes', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('keeps a refused outcome visible after the dialog closes without re-sending', async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 })
    const { lane, fence } = renderActions()
    lane.clearData.mockResolvedValue(forbiddenResult())

    await openClearAndConfirm(user)
    await waitFor(() => { expect(dialogClosed()).toBe(true) })

    const transcript = await waitForTranscript()
    expect(textIn(transcript, /not permitted/i)).toBe(true)
    expect(lane.clearData).toHaveBeenCalledTimes(1)
    expect(fence.calls).toHaveLength(0)

    // "Try again" only reopens the dialog; the request is sent on confirmation.
    await user.click(buttonIn(transcript, /try again/i) as HTMLElement)
    expect(await screen.findByRole('dialog')).toBeTruthy()
    expect(lane.clearData).toHaveBeenCalledTimes(1)
  })

  it('offers a read-only reconcile, never a second DELETE, after an ambiguous clear', async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 })
    const { lane, fence } = renderActions()
    lane.clearData.mockResolvedValue(networkResult())

    await openClearAndConfirm(user)
    const transcript = await waitForTranscript()
    expect(textIn(transcript, /could not confirm/i)).toBe(true)
    // An unknown outcome is read-only: no second reset is offered.
    expect(headerAction(/reset data/i)).toBeDisabled()

    await user.click(buttonIn(transcript, /check again/i) as HTMLElement)
    await waitFor(() => { expect(fence.reconcile).toHaveBeenCalledTimes(1) })
    expect(lane.clearData).toHaveBeenCalledTimes(1)
    expect(fence.accept).not.toHaveBeenCalled()
  })

  it('reports the accepted reset, including the fence read-only retry, as success', async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 })
    const { lane, fence } = renderActions()
    fence.accept.mockResolvedValue({ ...FENCE_OK, refreshed: false, accepted: true,
      retry: { kind: 'read_only', dashboardId: 'dashboard-1' } })
    lane.clearData.mockResolvedValue(clearedResult())

    await openClearAndConfirm(user)
    const transcript = await waitForTranscript()
    expect(textIn(transcript, /the dashboard could not be re-read yet/i)).toBe(true)
    expect(buttonIn(transcript, /try again/i, true)).toBeNull()
  })
})

describe('ManagedDashboardActions history and late results', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('keeps the outcome per actor and dashboard across a reload', async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 })
    const first = renderActions()
    first.lane.clearData.mockResolvedValue(forbiddenResult())
    await openClearAndConfirm(user)
    await waitForTranscript()
    first.unmount()

    const second = renderActions()
    expect(textIn(await waitForTranscript(), /not permitted/i)).toBe(true)
    second.unmount()

    // Another actor on the same browser never sees a foreign transcript.
    renderActions({ actorId: 'actor-9' })
    expect(queryTranscript()).toBeNull()
  })

  it('suppresses a clear result that arrives after the session changed', async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 })
    const { lane, fence, rerender } = renderActions()
    const pending = holdClear(lane.clearData)

    await openClearAndConfirm(user)
    await waitFor(() => { expect(lane.clearData).toHaveBeenCalledTimes(1) })

    // The host re-renders for another actor and revision.
    sessionRevision = beginAuthenticatedSession('other-token')
    rerender(
      <header data-testid="host-header">
        <button type="button">Export PNG</button>
        <div data-testid="managed-dashboard-actions">
          <ManagedDashboardActions permission="edit" dashboardId="dashboard-1" dashboardName="Managed Dashboard"
            actorId="actor-2" sessionRevision={sessionRevision} controller={lane.controller} fence={fence.fence}
            dataStatus={PackageDataStatus.COMPATIBLE} storage={sessionStorage} />
        </div>
      </header>
    )

    await act(async () => {
      pending[0](clearedResult())
      await Promise.resolve()
    })
    expect(fence.calls).toHaveLength(0)
    expect(queryTranscript()).toBeNull()
  })

  it('suppresses a late ambiguous result after the host left', async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 })
    const { lane, fence, unmount } = renderActions()
    const pending = holdClear(lane.clearData)

    await openClearAndConfirm(user)
    await waitFor(() => { expect(lane.clearData).toHaveBeenCalledTimes(1) })
    unmount()
    await act(async () => {
      pending[0](networkResult())
      await Promise.resolve()
    })
    expect(fence.calls).toHaveLength(0)
  })
})

describe('ManagedDashboardActions surface', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('renders its controls inside the host header region, beside the export action', () => {
    renderActions()
    const header = document.querySelector<HTMLElement>('[data-testid="host-header"]')
    expect(header).not.toBeNull()
    expect(buttonIn(header!, /export png/i)).not.toBeNull()
    expect(surface().contains(headerAction(/upload data/i))).toBe(true)
  })
})
