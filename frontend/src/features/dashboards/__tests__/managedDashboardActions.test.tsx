import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import React, { type ComponentProps } from 'react'
import { FileExtensionEnum, IngestionBatchStatus, IngestionCleanupStatus, IngestionMemberStatus, PackageDataStatus } from '../../../shared/types/enums'
import type { BatchStatus, DashboardPackageDataState } from '../../../shared/types/ingestionBatch.types'
import {
  resolveBatchView,
  type BatchViewSuccess,
  type ManagedBatchUploadPolicy,
} from '../../upload/model/managedBatchState'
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
import { ManagedBatchUploadModal } from '../../upload/ui/ManagedBatchUploadModal'
import { createManagedBatchController } from '../../upload/model/useManagedBatchController'
import {
  DATA_ACTION_REASONS,
  UPLOAD_PUBLISHED_MESSAGE,
  UPLOAD_PUBLISHED_UNSETTLED_READ_MESSAGE,
  startBlockedReason,
  writeDataActionRecord,
  type DataActionReason,
} from '../ui/managed/managedDataActionsState'

/**
 * Every case here renders the real dashboard action surfaces,
 * so its cost is IO/CPU contention rather than assertion work. The measured
 * maximum in the full 73-file gate was 1458 ms.
 * The observed in-gate contention factor is 3.6x, so 8 s keeps ~2x headroom
 * over the slowest case and keeps the file off the 5 s default.
 */
const SUITE_TIMEOUT_MS = 8_000

/** The advertised policy every fixture lane in this file announces. */
const POLICY: ManagedBatchUploadPolicy = Object.freeze({
  maxMembers: 20,
  maxMemberCompressedBytes: 10 * 1024 * 1024,
  maxTotalCompressedBytes: 100 * 1024 * 1024,
  acceptedExtensions: [FileExtensionEnum.CSV, FileExtensionEnum.CSV_GZ],
  admissionTimeoutMs: 120_000,
})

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
    capability: { status: 'ready', policy: POLICY, failure: null },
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
  const cancel = vi.fn<() => Promise<ManagedBatchCommandResult>>(() => Promise.resolve(NOT_FOUND))
  const loadObservedWarning = vi.fn<() => Promise<ManagedBatchCommandResult>>(() => Promise.resolve(NOT_FOUND))
  const controller: ManagedBatchController = {
    observeKnownBatch: vi.fn(() => Promise.resolve(NOT_FOUND)),
    setVisible,
    focus: vi.fn(),
    abortObservation: vi.fn(),
    beginUncertainWrite: vi.fn(() => false),
    afterUncertainWrite: vi.fn(() => false),
    uncertainReadsRemaining: vi.fn(() => 0),
    loadObservedWarning,
    cancel,
    clearData,
    statusKey: vi.fn(() => null),
    applyCapability: vi.fn(),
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
    cancel,
    loadObservedWarning,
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
    notices: [{ kind: 'overlap_notice', severity: 'info', message: 'The incoming dates overlap published data.' }],
    history: [], at: '2026-01-01T00:00:00Z',
    stage: null, stageStartedAt: null, stages: [], createdAt: '2026-01-01T00:00:00Z',
    finishedAt: '2026-01-01T00:01:00Z', attempts: 1, serverTime: '2026-01-01T00:01:00Z',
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
    // Opening the dialog is navigation, not an admission: an active import stays
    // inspectable while the mutation controls below stay withheld.
    expect(headerAction(/upload data/i)).toBeEnabled()

    act(() => { lane.publish({ phase: 'idle', uncertain: true }) })
    await waitFor(() => { expect(headerAction(/reset data/i)).toBeDisabled() })
    expect(textIn(surface(), /previous import has no confirmed outcome/i)).toBe(true)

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

    // Success arm: a recorded publication is visible after a remount, carries no
    // announcement there, is dismissed, and is gone after a second remount.
    cleanup()
    const publishing = renderActions()
    act(() => {
      publishing.lane.publish({ batchId: 'batch-1', phase: 'observing', view: publishedView(4) })
    })
    await waitFor(() => {
      expect(transcriptMessage()).toBe(`${UPLOAD_PUBLISHED_MESSAGE} Publication revision 4.`)
    })
    publishing.unmount()

    const restored = renderActions()
    const restoredLine = await waitForTranscript()
    expect(transcriptMessage()).toBe(`${UPLOAD_PUBLISHED_MESSAGE} Publication revision 4.`)
    // A record restored from storage is visible and silent.
    expect(liveRegion().textContent).toBe('')
    await user.click(buttonIn(restoredLine, /^dismiss$/i) as HTMLElement)
    expect(sessionStorage.getItem(transcriptKeyFor())).toBeNull()
    restored.unmount()

    renderActions()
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

  it('clips the announcement region to a 1px box so it cannot widen the page', () => {
    renderActions()
    // MUI sx converts numeric sizing values <= 1 into percentages, so a
    // unitless width/height renders as 100% and, absolutely positioned at the
    // row's static offset, expands the document's scroll width. The hidden
    // region must be explicitly sized in pixels.
    expect(liveRegion()).toHaveStyle({
      position: 'absolute',
      width: '1px',
      height: '1px',
      overflow: 'hidden',
    })
  })
})

// ---------------------------------------------------------------------------
// Task 177. Opening an import dialog to inspect progress is a read/navigation
// action, separate from permission to start a batch or reset published data.
// These cases pin which predicate disables each control and the reasons shown.
// ---------------------------------------------------------------------------

function pendingView(): BatchViewSuccess {
  return {
    ...completedView(),
    status: IngestionBatchStatus.QUEUED,
    phase: 'preparing',
    code: 'ok',
    terminal: false,
    completed: false,
    stopEnabled: true,
    retryable: false,
    transfer: { mode: 'unestablished', complete: false },
    server: { percent: 0, uploaded: 1, prepared: 0, total: 1 },
    progressLabel: 'Server: queued',
    result: null,
    notices: [],
  }
}

/** The producer's own terminal report: finished, retryable, nothing left to do. */
function settledView(): BatchViewSuccess {
  return { ...completedView(), retryable: true }
}

/** The producer's confirmation gate: everything prepared, waiting for the user. */
function awaitingConfirmationView(): BatchViewSuccess {
  return {
    ...pendingView(),
    status: IngestionBatchStatus.AWAITING_CONFIRMATION,
    retryable: true,
    server: { percent: 99, uploaded: 1, prepared: 1, total: 1 },
    progressLabel: 'Server: awaiting your confirmation',
  }
}

function openUploadDialog(): void {
  headerAction(/upload data/i).click()
}

describe('ManagedDashboardActions opened separately from writes', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('offers Upload data but not Start, a draft change or Reset while a batch is observing', async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 })
    const { lane } = renderActions()
    act(() => {
      lane.publish({ phase: 'observing', batchId: 'batch-1', view: pendingView() })
    })
    await waitFor(() => { expect(headerAction(/reset data/i)).toBeDisabled() })

    // Open is a read: an active import keeps its one route back to its progress.
    expect(headerAction(/upload data/i)).toBeEnabled()
    // The withheld Start is explained by the authoritative status, not retryability.
    expect(textIn(surface(), /an import is in progress/i)).toBe(true)

    openUploadDialog()
    const dialog = await screen.findByRole('dialog', { name: 'Upload data' })
    // The same batch and progress are shown, and the dialog can mutate nothing.
    const region = within(dialog).getByRole('region', { name: /batch progress/i })
    expect(within(region).getAllByText(/server: queued/i).length).toBeGreaterThan(0)
    expect(within(dialog).getByRole('button', { name: /start the batch/i })).toBeDisabled()
    expect(within(dialog).getByRole('button', { name: /choose files/i })).toHaveAttribute('aria-disabled', 'true')
    expect(dialog.querySelector('input[type="file"]')).toBeDisabled()
    expect(within(dialog).queryAllByRole('button', { name: /^remove file/i })).toHaveLength(0)

    // Opening replays nothing: no admission, no cancel, no load, no clear.
    expect(lane.start).not.toHaveBeenCalled()
    expect(lane.cancel).not.toHaveBeenCalled()
    expect(lane.loadObservedWarning).not.toHaveBeenCalled()
    expect(lane.clearData).not.toHaveBeenCalled()
    expect(lane.setVisible.mock.calls.at(-1)).toEqual([true])
    await user.keyboard('{Escape}')
  })

  it('keeps load and cancel available in the reopened dialog while only Start is withheld', async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 })
    const { lane } = renderActions()
    act(() => {
      lane.publish({ phase: 'observing', batchId: 'batch-1', view: pendingView() })
    })
    openUploadDialog()
    const dialog = await screen.findByRole('dialog', { name: 'Upload data' })
    // Load and Cancel stay under the progress region's own controller guards.
    expect(within(dialog).queryByRole('button', { name: /^load$/i })).toBeNull()
    expect(within(dialog).getByRole('button', { name: /^cancel$/i })).toBeEnabled()
    await user.keyboard('{Escape}')
  })

  it('reopens a known-id uncertain operation read-only', async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 })
    const { lane } = renderActions()
    act(() => {
      lane.publish({
        phase: 'observing', batchId: 'batch-1', uncertain: true, view: { ...pendingView(), stopEnabled: false },
        readReconciliationAvailable: true,
      })
    })
    await waitFor(() => { expect(headerAction(/reset data/i)).toBeDisabled() })
    expect(headerAction(/upload data/i)).toBeEnabled()
    expect(textIn(surface(), /previous import has no confirmed outcome/i)).toBe(true)

    openUploadDialog()
    const dialog = await screen.findByRole('dialog', { name: 'Upload data' })
    expect(within(dialog).getByText(/sent without a confirmed answer/i)).toBeInTheDocument()
    expect(within(dialog).getByRole('button', { name: /start the batch/i })).toBeDisabled()
    expect(within(dialog).queryByRole('button', { name: /^cancel$/i })).toBeNull()
    expect(within(dialog).queryByRole('button', { name: /^load$/i })).toBeNull()
    // A read-only Refresh is the offered recovery; it replays no write.
    expect(within(dialog).getByRole('button', { name: /refresh status/i })).toBeEnabled()

    expect(lane.start).not.toHaveBeenCalled()
    expect(lane.clearData).not.toHaveBeenCalled()
    await user.keyboard('{Escape}')
  })

  it('never opens or writes for a disposed lane', async () => {
    const { lane } = renderActions()
    act(() => { lane.publish({ disposed: true, phase: 'disposed' }) })
    await waitFor(() => { expect(headerAction(/upload data/i)).toBeDisabled() })
    expect(headerAction(/reset data/i)).toBeDisabled()
    expect(textIn(surface(), /import lane is no longer available/i)).toBe(true)
    expect(document.querySelector('[role="dialog"]')).toBeNull()
    expect(lane.start).not.toHaveBeenCalled()
    expect(lane.clearData).not.toHaveBeenCalled()
  })

  it('never opens or writes for a revoked authority', async () => {
    const { lane } = renderActions()
    act(() => { lane.publish({ revoked: true, phase: 'revoked' }) })
    await waitFor(() => { expect(headerAction(/upload data/i)).toBeDisabled() })
    expect(headerAction(/reset data/i)).toBeDisabled()
    expect(textIn(surface(), /session has expired/i)).toBe(true)
    expect(document.querySelector('[role="dialog"]')).toBeNull()
  })

  it('states the missing data state and keeps a known reupload state actionable', async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 })
    // A stored transcript from another case would still show beside the buttons.
    sessionStorage.clear()
    renderActions({ dataStatus: null })
    expect(headerAction(/upload data/i)).toBeEnabled()
    expect(headerAction(/reset data/i)).toBeDisabled()
    expect(textIn(surface(), /data state is unavailable/i)).toBe(true)
    // The dialog itself states why Start is withheld when the data state is unknown.
    await user.click(headerAction(/upload data/i))
    const dialog = await screen.findByRole('dialog', { name: 'Upload data' })
    expect(within(dialog).getByTestId('managed-batch-start-note').textContent)
      .toMatch(/data state is unavailable/i)
    await user.click(within(dialog).getByRole('button', { name: /^hide$/i }))
    cleanup()

    renderActions({ dataStatus: PackageDataStatus.REUPLOAD_REQUIRED })
    expect(headerAction(/upload data/i)).toBeEnabled()
    expect(headerAction(/reset data/i)).toBeEnabled()
  })

  it('re-enables only the allowed actions after an authoritative terminal status', async () => {
    const { lane } = renderActions()
    act(() => {
      lane.publish({ phase: 'observing', batchId: 'batch-1', view: pendingView() })
    })
    await waitFor(() => { expect(headerAction(/reset data/i)).toBeDisabled() })
    expect(headerAction(/upload data/i)).toBeEnabled()

    act(() => {
      lane.publish({ phase: 'idle', batchId: 'batch-1', view: settledView() })
    })
    // Terminal history settles the lane: both normal actions are offered again.
    await waitFor(() => { expect(headerAction(/reset data/i)).toBeEnabled() })
    expect(headerAction(/upload data/i)).toBeEnabled()
    expect(textIn(surface(), /import is in progress/i)).toBe(false)
  })

  it('states the awaiting-confirmation reason and keeps Upload data open without a mutation', async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 })
    const { lane } = renderActions()
    act(() => {
      lane.publish({ phase: 'observing', batchId: 'batch-1', view: awaitingConfirmationView() })
    })
    await waitFor(() => { expect(headerAction(/reset data/i)).toBeDisabled() })

    // The gate is stated as a confirmation request, not as an import in progress.
    expect(headerAction(/upload data/i)).toBeEnabled()
    expect(textIn(surface(), /waiting for your confirmation/i)).toBe(true)
    expect(textIn(surface(), /import is in progress/i)).toBe(false)

    // Start is withheld while the producer waits for the user's confirmation.
    openUploadDialog()
    const dialog = await screen.findByRole('dialog', { name: 'Upload data' })
    expect(within(dialog).getByRole('button', { name: /start the batch/i })).toBeDisabled()

    // Opening replays nothing: no admission, no cancel, no clear.
    expect(lane.start).not.toHaveBeenCalled()
    expect(lane.cancel).not.toHaveBeenCalled()
    expect(lane.clearData).not.toHaveBeenCalled()
    expect(lane.setVisible.mock.calls.at(-1)).toEqual([true])
    await user.keyboard('{Escape}')
  })
})


// ---------------------------------------------------------------------------
// Task 177, real wiring. A REAL controller created with the production API port
// and a scheduler the case owns, plus the REAL action surface and the REAL
// dialog. Only the transport responses are synthesised, so the whole
// start -> observe -> hide -> reopen -> terminal flow is the production one.
// ---------------------------------------------------------------------------

function createScheduler() {
  interface Timer { id: number; due: number; run: () => void }
  const timers = new Map<number, Timer>()
  let nextId = 1
  let current = 10_000
  return {
    now: (): number => current,
    setTimeout: (run: () => void, delayMs: number): number => {
      const id = nextId
      nextId += 1
      timers.set(id, { id, due: current + delayMs, run })
      return id
    },
    clearTimeout: (id: number): void => { timers.delete(id) },
    advance: async (ms: number): Promise<void> => {
      current += ms
      for (let pass = 0; pass < 6; pass += 1) {
        const nextTimer = [...timers.values()]
          .filter((timer) => timer.due <= current)
          .sort((left, right) => left.due - right.due)[0]
        if (nextTimer === undefined) break
        timers.delete(nextTimer.id)
        await act(async () => {
          nextTimer.run()
          await new Promise((resolve) => { setTimeout(resolve, 0) })
        })
      }
    },
  }
}

describe('ManagedDashboardActions open versus write, real controller', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('Hide then reopen shows the same batch and progress with zero additional mutations', async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 })
    sessionStorage.clear()

    const writes: string[] = []
    const reads: string[] = []
    let reachedGate = false
    function batch(overrides: Partial<BatchStatus> = {}): BatchStatus {
      return {
        id: 'batch-r',
        dashboard_id: 'dashboard-1',
        generation: 1,
        status: IngestionBatchStatus.QUEUED,
        members: [{
          id: 'm-0', ordinal: 0, filename: 'part.csv', extension: FileExtensionEnum.CSV,
          status: IngestionMemberStatus.UPLOADED, counts: null, error: null,
        }],
        uploaded_members: 1,
        prepared_members: 0,
        progress: 50,
        warning_revision: null,
        incoming_dates: [],
        cleanup_status: 'pending',
        cleanup_error: null,
        error: null,
        result: null,
        server_time: '2026-01-01T00:00:00.000Z',
        delivery_uncertain: null,
        ...overrides,
      }
    }
    const workerCompleted: BatchStatus = {
      ...batch(),
      status: IngestionBatchStatus.COMPLETED,
      progress: 100,
      prepared_members: 1,
      members: [{
        id: 'm-0', ordinal: 0, filename: 'part.csv', extension: FileExtensionEnum.CSV,
        status: IngestionMemberStatus.COMPLETED, counts: null, error: null,
      }],
      result: {
        counts: { source_rows: 2, eligible_rows: 2, excluded_rows: 0, aggregate_rows: 1 },
        published_revision: 9,
        incoming_dates: [],
      },
      cleanup_status: 'completed',
    }
    // The first terminal-looking report still carries the uploader's ack only;
    // it is kept as the fixture's first word, which no later read returns.

    const scheduler = createScheduler()
    const created = createManagedBatchController({
      api: {
        create: (_dashboardId, members) => {
          writes.push('create')
          return Promise.resolve({
            ...batch(),
            members: members.map((entry, ordinal) => ({
              id: `m-${String(ordinal)}`, ordinal, filename: entry.filename, extension: entry.extension,
              status: IngestionMemberStatus.DECLARED, counts: null, error: null,
            })),
            uploaded_members: 0,
          })
        },
        uploadMember: () => { writes.push('uploadMember'); return Promise.resolve(batch()) },
        finalize: () => { writes.push('finalize'); return Promise.resolve(batch()) },
        // A queued/preparing report first, then the server's confirmation gate
        // until that gate is genuinely reported, then the worker publication.
        getStatus: () => {
          reads.push('getStatus')
          if (reads.length === 1) return Promise.resolve(batch({ status: IngestionBatchStatus.PREPARING, progress: 60 }))
          if (reads.length === 2 || reachedGate) {
            reachedGate = true
            return Promise.resolve(batch({
              status: IngestionBatchStatus.AWAITING_CONFIRMATION,
              progress: 80,
              warning_revision: 1,
              incoming_dates: ['2026-01-01'],
            }))
          }
          return Promise.resolve(workerCompleted)
        },
        load: () => { writes.push('load'); return Promise.resolve(batch()) },
        cancel: () => { writes.push('cancel'); return Promise.resolve(batch()) },
        clearData: () => { writes.push('clearData'); return Promise.reject(new Error('unexpected reset')) },
      },
      storage: sessionStorage,
      identity: () => ({ actorId: 'actor-1', dashboardId: 'dashboard-1', sessionRevision }),
      clock: scheduler.now,
      setTimeout: scheduler.setTimeout,
      clearTimeout: scheduler.clearTimeout,
    })
    if (created.ok !== true) throw new Error('expected an owned lane')
    created.applyCapability({ status: 'ready', policy: POLICY })
    // Narrowed once, so the nested component sees the owned lane type.
    const laneController: ManagedBatchController = created


    const fence: ManagedDataWriteFence = {
      refreshAfterBatch: () => Promise.resolve(FENCE_OK),
      acceptClearResult: () => Promise.resolve({ ...FENCE_OK, accepted: true }),
      reconcileCurrentData: () => Promise.resolve(FENCE_OK),
    }
    function Host() {
      const [uploadOpen, setUploadOpen] = React.useState(false)
      return (
        <header data-testid="host-header">
          <div data-testid="managed-dashboard-actions">
            <ManagedDashboardActions
              permission="edit"
              dashboardId="dashboard-1"
              dashboardName="Managed Dashboard"
              actorId="actor-1"
              sessionRevision={sessionRevision}
              controller={laneController}
              fence={fence}
              dataStatus={PackageDataStatus.EMPTY}
              storage={sessionStorage}
            />
          </div>
          {/* The shell owns dialog visibility, exactly as the dialog contract says. */}
          <ManagedBatchUploadModal
            open={uploadOpen}
            controller={laneController}
            onClose={() => { setUploadOpen(false) }}
          />
          <button type="button" data-testid="shell-open" onClick={() => { setUploadOpen(true) }}>shell open</button>
        </header>
      )
    }

    try {
      expect(laneController.setFiles([new File(['a,b\n1,2\n'], 'part.csv', { type: 'text/csv' })]).ok).toBe(true)
      render(<Host />)

      // A real controlled admission from the real dialog.
      document.querySelector<HTMLButtonElement>('[data-testid="shell-open"]')?.click()
      const dialog = await screen.findByRole('dialog', { name: 'Upload data' })
      await user.click(within(dialog).getByRole('button', { name: /start the batch/i }))
      await waitFor(() => { expect(writes).toEqual(['create', 'uploadMember', 'finalize']) })
      await waitFor(() => { expect(reads).toEqual(['getStatus']) })
      expect(laneController.getSnapshot()).toMatchObject({ phase: 'observing', batchId: 'batch-r', uncertain: false })

      // While the import runs, Upload data is the route back and Reset is not.
      expect(headerAction(/upload data/i)).toBeEnabled()
      expect(headerAction(/reset data/i)).toBeDisabled()

      // Hide through the dialog's own control.
      await user.click(within(dialog).getByRole('button', { name: /^hide$/i }))
      await waitFor(() => { expect(dialogClosed()).toBe(true) })
      expect(laneController.getSnapshot().visible).toBe(false)

      // Reopen through the DASHBOARD ACTION, not the shell.
      expect(headerAction(/upload data/i)).toBeEnabled()
      await user.click(headerAction(/upload data/i))
      const reopened = await screen.findByRole('dialog', { name: 'Upload data' })
      const region = within(reopened).getByRole('region', { name: /batch progress/i })
      // The truthful progress the controller published for the same batch.
      expect(region.textContent).toMatch(/of 1 files transferred/i)
      expect(within(region).getByRole('button', { name: /^cancel$/i })).toBeEnabled()
      expect(laneController.getSnapshot().batchId).toBe('batch-r')
      expect(within(reopened).getByRole('button', { name: /start the batch/i })).toBeDisabled()
      expect(within(reopened).getByRole('button', { name: /choose files/i })).toHaveAttribute('aria-disabled', 'true')

      // Zero additional mutations: reopening sent no create/PUT/finalize/Load/
      // Cancel/clear. Only the eligible status read may resume.
      expect(writes).toEqual(['create', 'uploadMember', 'finalize'])

      // A later status read brings the producer's confirmation gate. The dialog
      // is read-only there: no Start, no draft change, no Cancel -- on state,
      // not only on draft readiness.
      await scheduler.advance(2_000)
      await waitFor(() => {
        const view = laneController.getSnapshot().view
        expect(view !== null && view.ok && view.status === IngestionBatchStatus.AWAITING_CONFIRMATION).toBe(true)
      })
      expect(writes).toEqual(['create', 'uploadMember', 'finalize'])
      const gated = await screen.findByRole('dialog', { name: 'Upload data' })
      expect(within(gated).getByRole('button', { name: /start the batch/i })).toBeDisabled()
      expect(within(gated).getByRole('button', { name: /choose files/i })).toHaveAttribute('aria-disabled', 'true')

      // The next armed read observes the authoritative terminal status by itself.
      reachedGate = false
      await scheduler.advance(2_000)
      await waitFor(() => {
        const view = laneController.getSnapshot().view
        expect(view !== null && view.ok && view.terminal).toBe(true)
      })
      // Terminal recovery unlocks the normal actions and adds no write.
      expect(headerAction(/upload data/i)).toBeEnabled()
      await waitFor(() => { expect(headerAction(/reset data/i)).toBeEnabled() })
      expect(writes).toEqual(['create', 'uploadMember', 'finalize'])
    } finally {
      laneController.dispose()
    }
  })

  // Task 181, criterion 4. The rendered normal user path: Start, wait for the
  // terminal report, choose another file in the SAME mounted dialog, Start again.
  // Before the attempt-lifetime transition the second Start created a batch and
  // then rendered the first batch's completed result over the new draft.
  it('Start -> terminal -> new files -> Start publishes a second batch on its own ids', { timeout: SUITE_TIMEOUT_MS }, async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 })
    sessionStorage.clear()

    const writes: string[] = []
    const creates: Array<{ id: string; filenames: string[] }> = []
    const uploads: Array<{ batchId: string; filename: string }> = []
    let createdCount = 0

    function batch(
      batchId: string,
      filenames: readonly string[],
      overrides: Partial<BatchStatus> & { memberStatus?: IngestionMemberStatus } = {},
    ): BatchStatus {
      const { memberStatus = IngestionMemberStatus.DECLARED, ...rest } = overrides
      return {
        id: batchId,
        dashboard_id: 'dashboard-1',
        generation: 1,
        status: IngestionBatchStatus.ADMITTING,
        members: filenames.map((filename, ordinal) => ({
          id: `${batchId}:m-${String(ordinal)}`,
          ordinal,
          filename,
          extension: FileExtensionEnum.CSV,
          status: memberStatus,
          counts: null,
          error: null,
        })),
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
        ...rest,
      }
    }

    function terminal(batchId: string, filenames: readonly string[], revision: number): BatchStatus {
      return batch(batchId, filenames, {
        memberStatus: IngestionMemberStatus.COMPLETED,
        status: IngestionBatchStatus.COMPLETED,
        uploaded_members: filenames.length,
        prepared_members: filenames.length,
        progress: 100,
        cleanup_status: IngestionCleanupStatus.COMPLETED,
        result: {
          counts: { source_rows: 2, eligible_rows: 2, excluded_rows: 0, aggregate_rows: 1 },
          published_revision: revision,
          incoming_dates: [],
        },
      })
    }

    const scheduler = createScheduler()
    const created = createManagedBatchController({
      api: {
        create: (_dashboardId, inputs) => {
          writes.push('create')
          createdCount += 1
          const id = `batch-${String(createdCount)}`
          creates.push({ id, filenames: inputs.map((entry) => entry.filename) })
          return Promise.resolve(batch(id, inputs.map((entry) => entry.filename)))
        },
        uploadMember: (_dashboardId, batchId, _memberId, file) => {
          writes.push('uploadMember')
          uploads.push({ batchId, filename: file.name })
          const filenames = creates.at(-1)?.filenames ?? [file.name]
          return Promise.resolve(batch(batchId, filenames, {
            memberStatus: IngestionMemberStatus.UPLOADED,
            uploaded_members: filenames.length,
          }))
        },
        finalize: (_dashboardId, batchId) => {
          writes.push('finalize')
          const filenames = creates.at(-1)?.filenames ?? []
          return Promise.resolve(terminal(batchId, filenames, createdCount === 1 ? 9 : 10))
        },
        getStatus: (_dashboardId, batchId) => Promise.resolve(terminal(batchId, [], 9)),
        load: () => Promise.reject(new Error('unexpected Load')),
        cancel: () => Promise.reject(new Error('unexpected Cancel')),
        clearData: () => Promise.reject(new Error('unexpected reset')),
      },
      storage: sessionStorage,
      identity: () => ({ actorId: 'actor-1', dashboardId: 'dashboard-1', sessionRevision }),
      clock: scheduler.now,
      setTimeout: scheduler.setTimeout,
      clearTimeout: scheduler.clearTimeout,
    })
    if (created.ok !== true) throw new Error('expected an owned lane')
    created.applyCapability({ status: 'ready', policy: POLICY })
    const laneController: ManagedBatchController = created

    const fence: ManagedDataWriteFence = {
      refreshAfterBatch: () => Promise.resolve(FENCE_OK),
      acceptClearResult: () => Promise.resolve({ ...FENCE_OK, accepted: true }),
      reconcileCurrentData: () => Promise.resolve(FENCE_OK),
    }
    function Host() {
      const [uploadOpen, setUploadOpen] = React.useState(false)
      return (
        <header data-testid="host-header">
          <div data-testid="managed-dashboard-actions">
            <ManagedDashboardActions
              permission="edit"
              dashboardId="dashboard-1"
              dashboardName="Managed Dashboard"
              actorId="actor-1"
              sessionRevision={sessionRevision}
              controller={laneController}
              fence={fence}
              dataStatus={PackageDataStatus.EMPTY}
              storage={sessionStorage}
            />
          </div>
          <ManagedBatchUploadModal
            open={uploadOpen}
            controller={laneController}
            onClose={() => { setUploadOpen(false) }}
          />
          <button type="button" data-testid="shell-open" onClick={() => { setUploadOpen(true) }}>shell open</button>
        </header>
      )
    }

    const file = (name: string, contents: string): File =>
      new File([contents], name, { type: 'text/csv' })

    try {
      render(<Host />)
      document.querySelector<HTMLButtonElement>('[data-testid="shell-open"]')?.click()
      const dialog = await screen.findByRole('dialog', { name: 'Upload data' })

      // Start A from the real file input.
      await user.upload(within(dialog).getByLabelText(/file selection/i), file('a.csv', 'a,b\n1,2\n'))
      await waitFor(() => {
        expect(within(dialog).getByRole('button', { name: /start the batch/i })).toBeEnabled()
      })
      await user.click(within(dialog).getByRole('button', { name: /start the batch/i }))
      await waitFor(() => { expect(writes).toEqual(['create', 'uploadMember', 'finalize']) })
      await waitFor(() => { expect(dialog.textContent).toContain('Publication revision 9') })

      // Choose B in the same, still-mounted dialog. A's outcome stops being the
      // presented result the moment the new draft replaces the old one.
      await user.upload(within(dialog).getByLabelText(/file selection/i), file('b.csv', 'c,d\n3,4\n'))
      await waitFor(() => { expect(dialog.textContent).not.toContain('Publication revision 9') })
      const startB = await waitFor(() => {
        const button = within(dialog).getByRole('button', { name: /start the batch/i })
        expect(button).toBeEnabled()
        return button
      })

      // Start B: a second admission on B's own ids.
      await user.click(startB)
      await waitFor(() => {
        expect(writes).toEqual([
          'create', 'uploadMember', 'finalize',
          'create', 'uploadMember', 'finalize',
        ])
      })
      await waitFor(() => { expect(dialog.textContent).toContain('Publication revision 10') })

      expect(creates).toEqual([
        { id: 'batch-1', filenames: ['a.csv'] },
        { id: 'batch-2', filenames: ['b.csv'] },
      ])
      // No A batch id, member id or file evidence reached B's admission.
      expect(uploads).toEqual([
        { batchId: 'batch-1', filename: 'a.csv' },
        { batchId: 'batch-2', filename: 'b.csv' },
      ])
      expect(laneController.getSnapshot().batchId).toBe('batch-2')
    } finally {
      laneController.dispose()
    }
  })
})

// ---------------------------------------------------------------------------
// Task 177, reason derivation. The reopening proved the reason was inferred from
// `view.retryable`, which the real projection reports as false while PREPARING
// and true while AWAITING_CONFIRMATION. These cases build the REAL projection
// from a REAL controller and assert both the produced reason and the sentence
// the surface shows from DATA_ACTION_REASONS; only the transport is absent.
// ---------------------------------------------------------------------------

describe('ManagedDashboardActions reason derivation, real projection', { timeout: SUITE_TIMEOUT_MS }, () => {
  function reasonBatch(status: IngestionBatchStatus): BatchStatus {
    const finished = status === IngestionBatchStatus.COMPLETED
    return {
      id: 'reason-batch',
      dashboard_id: 'reason-dashboard',
      generation: 1,
      status,
      members: [{
        id: 'reason-member',
        ordinal: 0,
        filename: 'part.csv',
        extension: FileExtensionEnum.CSV,
        status: finished ? IngestionMemberStatus.COMPLETED : IngestionMemberStatus.PREPARED,
        counts: null,
        error: null,
      }],
      uploaded_members: 1,
      prepared_members: 1,
      progress: finished ? 100 : 99,
      warning_revision: 1,
      incoming_dates: [],
      cleanup_status: finished ? IngestionCleanupStatus.COMPLETED : IngestionCleanupStatus.PENDING,
      cleanup_error: null,
      error: null,
      result: finished
        ? {
          counts: { source_rows: 1, eligible_rows: 1, excluded_rows: 0, aggregate_rows: 1 },
          published_revision: 2,
          incoming_dates: [],
        }
        : null,
      server_time: '2026-01-01T00:00:00.000Z',
      delivery_uncertain: null,
    }
  }

  /** The reason a real observing lane holding that projected batch produces. */
  function projectedReason(
    status: IngestionBatchStatus, dataStatus: PackageDataStatus,
  ): DataActionReason | null {
    const identity = { actorId: 'reason-actor', dashboardId: 'reason-dashboard', sessionRevision }
    const owner = createManagedBatchController({
      identity: () => identity,
      storage: sessionStorage,
      clock: Date.now,
    })
    if (!owner.ok) throw new Error('expected an owned lane')
    try {
      const view = resolveBatchView({
        dashboardId: identity.dashboardId,
        now: Date.now,
        batch: reasonBatch(status),
      })
      if (view.ok !== true) throw new Error('expected a projected batch')
      const snapshot = { ...owner.getSnapshot(), phase: 'observing' as const, batchId: 'reason-batch', view }
      return startBlockedReason(snapshot, dataStatus)
    } finally {
      owner.dispose()
    }
  }

  function reasonSentence(reason: DataActionReason | null): string | null {
    return reason === null ? null : DATA_ACTION_REASONS[reason]
  }

  it('reports a PREPARING batch as an import in progress, not a confirmation request', () => {
    const reason = projectedReason(IngestionBatchStatus.PREPARING, PackageDataStatus.EMPTY)
    expect(reason).toBe('import_in_progress')
    expect(reasonSentence(reason)).toContain('An import is in progress.')
  })

  it('reports a PUBLISHING batch as an import in progress', () => {
    const reason = projectedReason(IngestionBatchStatus.PUBLISHING, PackageDataStatus.EMPTY)
    expect(reason).toBe('import_in_progress')
    expect(reasonSentence(reason)).toContain('An import is in progress.')
  })

  it('reports an AWAITING_CONFIRMATION batch as waiting for confirmation', () => {
    const reason = projectedReason(IngestionBatchStatus.AWAITING_CONFIRMATION, PackageDataStatus.EMPTY)
    expect(reason).toBe('preparing_for_confirmation')
    expect(reasonSentence(reason)).toContain('waiting for your confirmation')
  })

  it('admits Start again for a terminal batch with a known data state', () => {
    expect(projectedReason(IngestionBatchStatus.COMPLETED, PackageDataStatus.COMPATIBLE)).toBeNull()
  })
})

// ---------------------------------------------------------------------------
// Task 368. The managed publication outcome lifecycle: appearance and in-place
// replacement, honest unsettled re-read, one deferred announcement, explicit
// success-only dismissal, and the absence of any timer or progress vocabulary.
// Live-region queries are scoped to the action surface the render host provides
// (`surface()`), because the upload dialog owns its own `role="status"` while
// open and a document-wide role query would match it.
// ---------------------------------------------------------------------------

/** The vocabulary that would invent progress; none of it may reach either surface. */
const PROGRESS_VOCABULARY = ['%', 'countdown', 'remaining', 'ETA', 'almost', 'elapsed', 'stage', 'in progress'] as const

/** The transcript key shape; no version bump and no second key may appear. */
function transcriptKeyFor(actorId = 'actor-1', dashboardId = 'dashboard-1'): string {
  return `mkobi:managed-data-action:v1:${encodeURIComponent(actorId)}:${encodeURIComponent(dashboardId)}`
}

/** The stored outcome for this actor and dashboard, parsed from session storage. */
function storedOutcome(actorId = 'actor-1', dashboardId = 'dashboard-1'): unknown {
  const raw = sessionStorage.getItem(transcriptKeyFor(actorId, dashboardId))
  return raw === null ? null : (JSON.parse(raw) as { outcome: unknown }).outcome
}

/** The one announcement region the action surface owns. */
function liveRegion(scope: HTMLElement = surface()): HTMLElement {
  const region = scope.querySelector<HTMLElement>('[role="status"]')
  if (region === null) throw new Error('Missing announcement region')
  return region
}

/** The transcript's own message text, without its action slot. */
function transcriptMessage(): string {
  return queryTranscript()?.querySelector<HTMLElement>('.MuiAlert-message')?.textContent ?? ''
}

/** The nearest ancestor carrying `aria-hidden="true"`, or `null` when none does. */
function hiddenAncestor(element: HTMLElement): HTMLElement | null {
  let node = element.parentElement
  while (node !== null && node !== document.body) {
    if (node.getAttribute('aria-hidden') === 'true') return node
    node = node.parentElement
  }
  return null
}

/** A completed view carrying a chosen publication revision. */
function publishedView(revision: number): BatchViewSuccess {
  const base = completedView()
  return {
    ...base,
    result: { ...(base.result as NonNullable<BatchViewSuccess['result']>), published_revision: revision },
  }
}

/** Count the announcements a region emits: each distinct non-empty text once. */
function watchAnnouncements(region: HTMLElement): () => string[] {
  const snapshots = [region.textContent ?? '']
  const observer = new MutationObserver(() => { snapshots.push(region.textContent ?? '') })
  observer.observe(region, { subtree: true, childList: true, characterData: true })
  return () => {
    snapshots.push(...observer.takeRecords().map(() => region.textContent ?? ''))
    const emissions: string[] = []
    for (const snapshot of snapshots) {
      if (snapshot !== '' && emissions.at(-1) !== snapshot) emissions.push(snapshot)
    }
    return emissions
  }
}

/** Let the surface's queued promises settle, so the fake-timer cases never await a timer. */
async function settlePromises(): Promise<void> {
  await act(async () => {
    for (let pass = 0; pass < 8; pass += 1) await Promise.resolve()
  })
}

describe('ManagedDashboardActions publication lifecycle', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('publishes the line with its revision behind the open dialog and replaces it in place for a newer revision', async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 })
    const { lane } = renderActions()
    const keysBefore = Object.keys(sessionStorage)

    await user.click(headerAction(/upload data/i))
    const dialog = await screen.findByRole('dialog')

    act(() => {
      lane.publish({ batchId: 'batch-1', phase: 'observing', view: publishedView(4) })
    })
    // Visible in the action row while the dialog is still open (behind the modal).
    await waitFor(() => {
      expect(transcriptMessage()).toBe(`${UPLOAD_PUBLISHED_MESSAGE} Publication revision 4.`)
    })
    expect(document.querySelector('[role="dialog"]')).not.toBeNull()
    const line = queryTranscript()
    expect(line).not.toBeNull()
    // The settled re-read is what the stored record carries.
    expect(storedOutcome()).toMatchObject({ kind: 'published', revision: 4, refreshed: true })

    // One key, the same shape and prefix as before the publication: no version
    // bump, no second key.
    const keysAfter = Object.keys(sessionStorage)
    expect(keysAfter.filter((key) => key !== transcriptKeyFor())).toEqual(keysBefore)
    expect(keysAfter.filter((key) => key === transcriptKeyFor())).toEqual([transcriptKeyFor()])

    // A newer revision replaces the text in place rather than adding a line.
    act(() => {
      lane.publish({ batchId: 'batch-1', phase: 'observing', view: publishedView(5) })
    })
    await waitFor(() => {
      expect(transcriptMessage()).toBe(`${UPLOAD_PUBLISHED_MESSAGE} Publication revision 5.`)
    })
    // Node identity is preserved: one line, not two.
    expect(queryTranscript()).toBe(line)
    expect(Object.keys(sessionStorage).sort()).toEqual(keysAfter.sort())

    await user.click(within(dialog).getByRole('button', { name: /^hide$/i }))
    await waitFor(() => { expect(dialogClosed()).toBe(true) })
  })

  it('appends the refresh guidance when the fence re-read does not settle', async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 })
    const { lane, fence } = renderActions()
    const held: Array<(value: FenceResult) => void> = []
    fence.refresh.mockImplementation(() => new Promise<FenceResult>((resolve) => { held.push(resolve) }))
    const settled = `${UPLOAD_PUBLISHED_MESSAGE} Publication revision 4.`
    const unsettled = `${settled} ${UPLOAD_PUBLISHED_UNSETTLED_READ_MESSAGE}`

    await user.click(headerAction(/upload data/i))
    const dialog = await screen.findByRole('dialog')
    act(() => {
      lane.publish({ batchId: 'batch-1', phase: 'observing', view: publishedView(4) })
    })
    // The record is written before the refresh settles, so it starts unsettled.
    await waitFor(() => { expect(transcriptMessage()).toBe(unsettled) })

    await act(async () => {
      held[0]({ ...FENCE_OK, refreshed: false })
      await Promise.resolve()
    })
    // A failed re-read is not silently presented as a settled one.
    expect(transcriptMessage()).toBe(unsettled)
    expect(storedOutcome()).toMatchObject({ kind: 'published', revision: 4, refreshed: false })
    expect(buttonIn(queryTranscript() as HTMLElement, /^dismiss$/i)).not.toBeNull()

    await user.click(within(dialog).getByRole('button', { name: /^hide$/i }))
    await waitFor(() => { expect(dialogClosed()).toBe(true) })
    cleanup()

    // A record persisted before `refreshed` existed normalises to unsettled and
    // is still dismissible, rather than claiming a read it cannot vouch for.
    sessionStorage.setItem(transcriptKeyFor(), JSON.stringify({
      outcome: { kind: 'published', revision: 4 }, at: Date.now(),
    }))
    renderActions()
    const legacy = await waitForTranscript()
    expect(transcriptMessage()).toBe(unsettled)
    expect(settled).not.toBe(unsettled)
    expect(buttonIn(legacy, /^dismiss$/i)).not.toBeNull()
  })

  it('announces a publication once, after the dialog has closed, from a region mounted empty', async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 })
    const { lane } = renderActions()
    const region = liveRegion()
    // Mounted empty with the surface, before any message exists.
    expect(region.textContent).toBe('')
    expect(region.getAttribute('aria-atomic')).toBe('true')
    // The visible transcript is not a live region: one announcement source only.
    expect(surface().querySelectorAll('[role="status"]')).toHaveLength(1)
    const announcements = watchAnnouncements(region)

    await user.click(headerAction(/upload data/i))
    const dialog = await screen.findByRole('dialog')
    // The dialog carries its own status region, outside the action surface.
    const dialogStatus = within(dialog).getByRole('status')
    expect(surface().contains(dialogStatus)).toBe(false)

    act(() => {
      lane.publish({ batchId: 'batch-1', phase: 'observing', view: publishedView(4) })
    })
    const message = `${UPLOAD_PUBLISHED_MESSAGE} Publication revision 4.`
    await waitFor(() => { expect(transcriptMessage()).toBe(message) })

    // While the dialog is open the record is written but nothing is announced,
    // and the app-root ancestor that holds the action surface is hidden.
    expect(region.textContent).toBe('')
    expect(hiddenAncestor(surface())).not.toBeNull()

    await user.click(within(dialog).getByRole('button', { name: /^hide$/i }))
    await waitFor(() => { expect(region.textContent).toBe(message) })

    // The same node received the text, after the exit completed and outside any
    // hidden subtree, exactly once.
    expect(liveRegion()).toBe(region)
    expect(hiddenAncestor(surface())).toBeNull()
    expect(announcements()).toEqual([message])
    // The transcript keeps its testid and label but is not a live region; the
    // surface holds exactly one, the announcement region.
    const transcript = queryTranscript() as HTMLElement
    expect(transcript.getAttribute('role')).toBe('region')
    expect(transcript.getAttribute('aria-label')).toBe('Last data action')
    expect(transcript.hasAttribute('aria-live')).toBe(false)
    expect(surface().querySelectorAll('[role="status"]')).toHaveLength(1)
    expect(surface().querySelectorAll('[role="alert"]')).toHaveLength(0)
  })

  it('renders a restored record visibly and never announces it', async () => {
    writeDataActionRecord(sessionStorage, 'actor-1', 'dashboard-1',
      { outcome: { kind: 'published', revision: 7, refreshed: true }, at: Date.now() })
    const { lane } = renderActions()
    await waitForTranscript()
    expect(transcriptMessage()).toBe(`${UPLOAD_PUBLISHED_MESSAGE} Publication revision 7.`)
    const region = liveRegion()
    expect(region.textContent).toBe('')

    // A re-render is silent too: the record was not recorded by this mount.
    act(() => { lane.publish({ phase: 'idle' }) })
    expect(liveRegion()).toBe(region)
    expect(region.textContent).toBe('')
  })

  it('dismisses a success line, clears the stored record and returns focus to Upload data', async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 })
    const { lane, fence, unmount } = renderActions()
    const held: Array<(value: FenceResult) => void> = []
    fence.refresh.mockImplementation(() => new Promise<FenceResult>((resolve) => { held.push(resolve) }))

    await user.click(headerAction(/upload data/i))
    const dialog = await screen.findByRole('dialog')
    act(() => {
      lane.publish({ batchId: 'batch-1', phase: 'observing', view: publishedView(4) })
    })
    await waitForTranscript()
    // Close the dialog first so the modal's focus trap releases the header.
    await user.click(within(dialog).getByRole('button', { name: /^hide$/i }))
    await waitFor(() => { expect(dialogClosed()).toBe(true) })

    const transcript = await waitForTranscript()
    // Exactly one control in the action slot, exposed with its accessible name.
    expect(transcript.querySelectorAll('button')).toHaveLength(1)
    const dismiss = buttonIn(transcript, /^dismiss$/i) as HTMLElement

    // Keyboard reachable from the header controls, activated with Enter.
    headerAction(/upload data/i).focus()
    await user.tab()
    await user.tab()
    expect(document.activeElement).toBe(dismiss)
    await user.keyboard('{Enter}')

    expect(queryTranscript()).toBeNull()
    expect(sessionStorage.getItem(transcriptKeyFor())).toBeNull()
    // Focus lands on the upload control, never on the message.
    expect(document.activeElement).toBe(headerAction(/upload data/i))

    // A fence result that settles after the dismissal recreates nothing.
    await act(async () => {
      for (const resolve of held) resolve({ ...FENCE_OK, refreshed: true })
      await Promise.resolve()
    })
    expect(sessionStorage.getItem(transcriptKeyFor())).toBeNull()
    expect(queryTranscript()).toBeNull()

    // Route away and back (a fresh mount) keeps it gone.
    unmount()
    const routeReturn = renderActions()
    expect(queryTranscript()).toBeNull()
    routeReturn.unmount()

    // A later revision shows again, carries the stored N+1, and is dismissible
    // again; dismissal always applies to the revision currently shown.
    const later = renderActions()
    act(() => {
      later.lane.publish({ batchId: 'batch-1', phase: 'observing', view: publishedView(5) })
    })
    await waitFor(() => {
      expect(transcriptMessage()).toBe(`${UPLOAD_PUBLISHED_MESSAGE} Publication revision 5.`)
    })
    expect(storedOutcome()).toMatchObject({ kind: 'published', revision: 5 })
    const laterLine = await waitForTranscript()
    const laterDismiss = buttonIn(laterLine, /^dismiss$/i) as HTMLElement
    laterDismiss.focus()
    await user.keyboard(' ')
    expect(sessionStorage.getItem(transcriptKeyFor())).toBeNull()
    expect(queryTranscript()).toBeNull()
  })

  it('keeps reset_unknown non-dismissible and every failure record visible', () => {
    // An ambiguous record is what keeps the destructive Reset withheld, so it
    // must not be dismissible; a fake-timer advance and a remount change nothing.
    vi.useFakeTimers()
    try {
      writeDataActionRecord(sessionStorage, 'actor-1', 'dashboard-1', {
        outcome: { kind: 'reset_unknown', message: 'The outcome is unknown.' }, at: Date.now(),
      })
      renderActions()
      const unknown = queryTranscript() as HTMLElement
      expect(unknown.querySelectorAll('button')).toHaveLength(1)
      expect(buttonIn(unknown, /^check again$/i)).not.toBeNull()
      expect(buttonIn(unknown, /^dismiss$/i, true)).toBeNull()
      expect(headerAction(/reset data/i)).toBeDisabled()
      expect(liveRegion().textContent).toBe('')
      act(() => { vi.advanceTimersByTime(600_000) })
      expect(queryTranscript()).toBe(unknown)
      expect(buttonIn(unknown, /^dismiss$/i, true)).toBeNull()
      expect(liveRegion().textContent).toBe('')
      cleanup()
    } finally {
      vi.useRealTimers()
    }

    writeDataActionRecord(sessionStorage, 'actor-1', 'dashboard-1', {
      outcome: { kind: 'reset_refused', message: 'The reset was not permitted.' }, at: Date.now(),
    })
    renderActions()
    const refused = queryTranscript() as HTMLElement
    expect(refused.querySelectorAll('button')).toHaveLength(1)
    expect(buttonIn(refused, /^try again$/i)).not.toBeNull()
    expect(buttonIn(refused, /^dismiss$/i, true)).toBeNull()
    expect(liveRegion().textContent).toBe('')
    cleanup()

    // A success record (reset_accepted) does offer exactly one Dismiss.
    writeDataActionRecord(sessionStorage, 'actor-1', 'dashboard-1', {
      outcome: { kind: 'reset_accepted', readOnlyRetry: false }, at: Date.now(),
    })
    renderActions()
    const accepted = queryTranscript() as HTMLElement
    expect(accepted.querySelectorAll('button')).toHaveLength(1)
    expect(buttonIn(accepted, /^dismiss$/i)).not.toBeNull()
    expect(liveRegion().textContent).toBe('')
    cleanup()

    // A viewer gets no line, no region and no announcement.
    renderActions({ permission: 'view' })
    expect(queryTranscript()).toBeNull()
    expect(surface().querySelector('[role="status"]')).toBeNull()
  })

  it('adds no progress vocabulary and no new timer to the line or its announcement', async () => {
    vi.useFakeTimers()
    try {
      const { lane } = renderActions()
      const region = liveRegion()
      expect(region.textContent).toBe('')
      expect(vi.getTimerCount()).toBe(0)

      act(() => {
        lane.publish({ batchId: 'batch-1', phase: 'observing', view: publishedView(4) })
      })
      await settlePromises()

      const message = `${UPLOAD_PUBLISHED_MESSAGE} Publication revision 4.`
      // Equality against the exported constants, not a substring match.
      expect(transcriptMessage()).toBe(message)
      expect(region.textContent).toBe(message)
      // The only digits in the published sentence are the revision value.
      expect(transcriptMessage().match(/\d+/g)).toEqual(['4'])
      for (const text of [transcriptMessage(), region.textContent ?? '']) {
        for (const word of PROGRESS_VOCABULARY) {
          expect(flat(text)).not.toContain(flat(word))
        }
      }
      // Draining the zero-delay framework tasks leaves nothing pending: any
      // timer that could remove or change the line would still be here.
      act(() => { vi.advanceTimersByTime(0) })
      expect(vi.getTimerCount()).toBe(0)

      // Ten minutes change neither the line nor the stored record.
      const stored = sessionStorage.getItem(transcriptKeyFor())
      act(() => { vi.advanceTimersByTime(600_000) })
      expect(transcriptMessage()).toBe(message)
      expect(region.textContent).toBe(message)
      expect(sessionStorage.getItem(transcriptKeyFor())).toBe(stored)

      // Dismissal adds no timer either, and leaves the record gone.
      const transcript = queryTranscript() as HTMLElement
      act(() => { (buttonIn(transcript, /^dismiss$/i) as HTMLElement).click() })
      expect(queryTranscript()).toBeNull()
      expect(sessionStorage.getItem(transcriptKeyFor())).toBeNull()
      act(() => { vi.advanceTimersByTime(0) })
      expect(vi.getTimerCount()).toBe(0)
    } finally {
      vi.useRealTimers()
    }
  })
})
