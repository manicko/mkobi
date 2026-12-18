/**
 * 020 · managed upload dialog interaction contract.
 *
 * The dialog is PURE presentation over the callable controller: every value on
 * screen comes from `controller.getSnapshot()`, every action calls exactly one
 * controller command, and the dialog never creates a controller and never talks
 * to the API. These cases pin the 020 acceptance checks that 021/024 consume:
 *
 *   * keyboard order — focus enters the dialog, the file input is reachable by
 *     Tab, Escape dismisses and Enter activates the primary action;
 *   * two duplicate-name rows stay two independent, distinguishable rows;
 *   * each advertised action calls its OWN mocked public command once;
 *   * hiding sends NOTHING (no Cancel, no server write) and reopening shows the
 *     same snapshot with no implicit command;
 *   * pending actions are disabled, and the warning appears only while the
 *     controller itself observed `AWAITING_CONFIRMATION`.
 */

import { afterEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import {
  FileExtensionEnum,
  IngestionBatchStatus,
  IngestionCleanupStatus,
  IngestionMemberStatus,
} from '../../../shared/types/enums'
import type { BatchStatus } from '../../../shared/types/ingestionBatch.types'
import {
  beginAuthenticatedSession,
  getAuthenticatedSessionAuthority,
} from '../../../shared/auth/tokenStore'
import {
  resolveBatchView,
  resolveOverlapReport,
  type BatchDraftMember,
  type BatchViewResult,
  type BatchViewSuccess,
  type ManagedBatchUploadPolicy,
} from '../model/managedBatchState'
import type {
  ManagedBatchApiPort,
  ManagedBatchCommandResult,
  ManagedBatchController,
  ManagedBatchSnapshot,
} from '../model/useManagedBatchController'
import { ManagedBatchUploadModal } from '../ui/ManagedBatchUploadModal'

/**
 * Every case here drives userEvent through the real upload dialog,
 * so its cost is IO/CPU contention rather than assertion work. The measured
 * maximum in the full 73-file gate was 2899 ms.
 * The observed in-gate contention factor is 3.6x, so 8 s keeps ~2x headroom
 * over the slowest case and keeps the file off the 5 s default.
 */
const SUITE_TIMEOUT_MS = 8_000

// ---------------------------------------------------------------------------
// Snapshot fixtures. The dialog must render these values verbatim, so the
// doubles below are hand-written data, not the controller's own builder.
// ---------------------------------------------------------------------------

const DASHBOARD_ID = 'dash-1'

/** The advertised policy the dialog fixture renders against. */
const POLICY: ManagedBatchUploadPolicy = Object.freeze({
  maxMembers: 5,
  maxMemberCompressedBytes: 10 * 1024 * 1024,
  maxTotalCompressedBytes: 40 * 1024 * 1024,
  acceptedExtensions: [FileExtensionEnum.CSV, FileExtensionEnum.CSV_GZ],
  admissionTimeoutMs: 120_000,
})

function csv(name: string): File {
  return new File(['a,b\n1,2\n'], name, { type: 'text/csv' })
}

function draftMember(ordinal: number, filename: string): BatchDraftMember {
  return {
    id: `draft:${DASHBOARD_ID}:${ordinal}:${filename}`,
    ordinal,
    file: csv(filename),
    filename,
    extension: FileExtensionEnum.CSV,
  }
}

function batchView(status: IngestionBatchStatus): BatchViewSuccess {
  return {
    ok: true,
    batchId: 'batch-1',
    generation: 1,
    status,
    phase: status === IngestionBatchStatus.AWAITING_CONFIRMATION ? 'awaiting_confirmation' : 'preparing',
    code: 'ok',
    terminal: false,
    load: status === IngestionBatchStatus.AWAITING_CONFIRMATION
      ? { generation: 1, warning_revision: 2 }
      : null,
    loadEnabled: status === IngestionBatchStatus.AWAITING_CONFIRMATION,
    stopEnabled: true,
    retryable: false,
    completed: false,
    transfer: { mode: 'authoritative', percent: 0, complete: false },
    server: { percent: 0, uploaded: 0, prepared: 0, total: 2 },
    progressLabel: 'server 0%',
    counts: { total: 2, uploaded: 0, prepared: 0, completed: 0, failed: 0 },
    members: [],
    result: null,
    cleanup: { status: 'pending', terminal: false, failure: null, notice: null },
    delivery: { state: 'unobserved' },
    failure: { code: null, detail: null },
    failureSource: null,
    notices: [],
    history: [],
    at: '2026-11-07T00:00:00.000Z',
    stage: null,
    stageStartedAt: null,
    stages: [],
    createdAt: null,
    finishedAt: null,
    attempts: null,
    serverTime: '2026-11-07T00:00:00.000Z',
  }
}

function snapshot(overrides: Partial<ManagedBatchSnapshot> = {}): ManagedBatchSnapshot {
  return {
    actorId: 'actor-1',
    dashboardId: DASHBOARD_ID,
    sessionRevision: 3,
    phase: 'idle',
    draft: [],
    batchId: null,
    view: null,
    fault: null,
    progress: {},
    observation: {
      active: false,
      signal: null,
      retries: 0,
      reads: 0,
      stop: null,
      uncertainReadsRemaining: 3,
    },
    visible: true,
    epoch: 0,
    transfer: [],
    uncertain: false,
    // Derived from this fixture's own lane shape: only a known, owned, visible,
    // non-terminal batch with a read budget left may be read back. A case that
    // models an unavailable read states it explicitly.
    readReconciliationAvailable: overrides.readReconciliationAvailable ??
      (overrides.batchId != null && overrides.visible !== false),
    overlap: null,
    capability: { status: 'ready', policy: POLICY, failure: null },
    disposed: false,
    revoked: false,
    ...overrides,
  }
}

const OK: ManagedBatchCommandResult = {
  ok: true,
  batchId: 'batch-1',
  status: null as unknown as BatchStatus,
}

/**
 * A controller double that records every public command call.
 *
 * It is typed as the full `ManagedBatchController` the dialog receives, so the
 * test proves the real props contract 024 will satisfy. Commands outside the
 * dialog's surface are inert stubs that record their call too, so an unexpected
 * command would show up instead of throwing.
 */
function createControllerDouble(initial: ManagedBatchSnapshot) {
  let current = initial
  const calls: string[] = []
  const listeners = new Set<() => void>()
  const record = (name: string, result: ManagedBatchCommandResult = OK) => {
    const fn = vi.fn((...args: unknown[]): ManagedBatchCommandResult => {
      calls.push(`${name}(${args.map((arg) => String(arg)).join(',')})`)
      return result
    })
    return fn
  }
  const asyncCommand = (name: string) => vi.fn((...args: unknown[]): Promise<ManagedBatchCommandResult> => {
    void args
    calls.push(name)
    return Promise.resolve(OK)
  })

  // The spies are kept beside the controller: assertions read them through this
  // map instead of detaching a method from the interface below.
  const spies = {
    setFiles: record('setFiles'),
    removeDraftMember: record('removeDraftMember'),
    reorderDraftMembers: record('reorderDraftMembers'),
    start: asyncCommand('start'),
    loadObservedWarning: asyncCommand('loadObservedWarning'),
    cancel: asyncCommand('cancel'),
  }

  const controller: ManagedBatchController = {
    // -- observation / reconciliation / confirmation / clear surface --------
    observeKnownBatch: asyncCommand('observeKnownBatch'),
    setVisible: (visible: boolean) => { calls.push(`setVisible(${String(visible)})`) },
    focus: () => { calls.push('focus') },
    abortObservation: () => { calls.push('abortObservation') },
    beginUncertainWrite: () => { calls.push('beginUncertainWrite'); return false },
    afterUncertainWrite: () => { calls.push('afterUncertainWrite'); return false },
    uncertainReadsRemaining: () => { calls.push('uncertainReadsRemaining'); return 0 },
    loadObservedWarning: spies.loadObservedWarning,
    cancel: spies.cancel,
    clearData: asyncCommand('clearData'),
    // -- controller surface the dialog actually uses -------------------------
    statusKey: () => null,
    applyCapability: (announcement) => { calls.push(`applyCapability(${announcement.status})`) },
    getSnapshot: (): ManagedBatchSnapshot => current,
    subscribe: (listener: () => void): (() => void) => {
      listeners.add(listener)
      return () => { listeners.delete(listener) }
    },
    setFiles: spies.setFiles,
    removeDraftMember: spies.removeDraftMember,
    reorderDraftMembers: spies.reorderDraftMembers,
    start: spies.start,
    refreshStatus: asyncCommand('refreshStatus'),
    dispose: () => { calls.push('dispose') },
  }

  return {
    controller,
    calls,
    spies,
    /** Test-only: publish a new snapshot the way the real controller does. */
    publish(next: ManagedBatchSnapshot): void {
      current = next
      for (const listener of [...listeners]) listener()
    },
  }
}

type ControllerDouble = ManagedBatchController
/** Render the dialog the way 024 mounts it: open, with an injected controller. */
function renderModal(controller: ControllerDouble, onClose = vi.fn()) {
  const result = render(
    <ManagedBatchUploadModal open controller={controller} onClose={onClose} />,
  )
  return { ...result, onClose }
}

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('draft inventory rendering', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('shows two duplicate-name rows as two distinguishable, ordered rows', () => {
    const { controller } = createControllerDouble(snapshot({
      phase: 'draft',
      draft: [draftMember(0, 'part.csv'), draftMember(1, 'part.csv')],
    }))
    renderModal(controller)

    const table = screen.getByRole('table', { name: /import files/i })
    const rows = within(table).getAllByRole('row').slice(1)
    expect(rows).toHaveLength(2)
    expect(rows[0].textContent).toContain('part.csv')
    expect(rows[1].textContent).toContain('part.csv')
    // Ordinals make the duplicate rows tellable apart instead of deduped.
    expect(rows[0].textContent).toContain('1')
    expect(rows[1].textContent).toContain('2')
    // Each row's remove button names its own ordinal and file.
    expect(within(rows[0]).getByRole('button', { name: /remove file 1: part\.csv/i })).toBeEnabled()
    expect(within(rows[1]).getByRole('button', { name: /remove file 2: part\.csv/i })).toBeEnabled()
  })

  it('renders the exact draft order the controller reports', () => {
    const { controller } = createControllerDouble(snapshot({
      phase: 'draft',
      draft: [draftMember(0, 'first.csv'), draftMember(1, 'second.csv.gz')],
    }))
    renderModal(controller)

    const rows = within(screen.getByRole('table', { name: /import files/i })).getAllByRole('row').slice(1)
    expect(rows[0]).toHaveTextContent('first.csv')
    expect(rows[1]).toHaveTextContent('second.csv.gz')
  })
})

describe('controller commands', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('calls only setFiles with the chosen File list when files are selected', async () => {
    const user = userEvent.setup()
    const { controller, calls, spies } = createControllerDouble(snapshot())
    renderModal(controller)

    const file = csv('inventory.csv')
    await user.upload(screen.getByLabelText(/file selection/i), file)

    // The dialog must pass the exact File list it was given, unchanged.
    expect(spies.setFiles).toHaveBeenCalledTimes(1)
    const [files] = spies.setFiles.mock.calls[0] as [readonly File[]]
    expect(files.map((entry) => entry.name)).toEqual(['inventory.csv'])
    // The observer announcement is the only other call; no second command ran.
    expect(calls.filter((call) => call.startsWith('setFiles'))).toEqual(['setFiles([object File])'])
  })

  it('removes exactly the draft row the user asked for', async () => {
    const user = userEvent.setup()
    const draft = [draftMember(0, 'a.csv'), draftMember(1, 'b.csv')]
    const { controller, spies } = createControllerDouble(snapshot({ phase: 'draft', draft }))
    renderModal(controller)

    await user.click(screen.getByRole('button', { name: /remove file 2: b\.csv/i }))

    expect(spies.removeDraftMember).toHaveBeenCalledTimes(1)
    expect(spies.removeDraftMember).toHaveBeenCalledWith(draft[1].id)
  })

  it('reorders exactly the row and target the user asked for', async () => {
    const user = userEvent.setup()
    const draft = [draftMember(0, 'a.csv'), draftMember(1, 'b.csv'), draftMember(2, 'c.csv')]
    const { controller, spies } = createControllerDouble(snapshot({ phase: 'draft', draft }))
    renderModal(controller)

    // Row 1 is already first: moving it down to position 2 is a real reorder.
    await user.click(screen.getByRole('button', { name: /move file 1 down/i }))

    expect(spies.reorderDraftMembers).toHaveBeenCalledTimes(1)
    expect(spies.reorderDraftMembers).toHaveBeenCalledWith(0, 1)
    // The first row cannot be moved up and the last cannot be moved down.
    expect(screen.getByRole('button', { name: /move file 1 up/i })).toBeDisabled()
    expect(screen.getByRole('button', { name: /move file 3 down/i })).toBeDisabled()
  })

  it('starts the batch with the controller snapshot revision', async () => {
    const user = userEvent.setup()
    const { controller, spies } = createControllerDouble(snapshot({
      phase: 'draft',
      sessionRevision: 7,
      draft: [draftMember(0, 'a.csv')],
    }))
    renderModal(controller)

    await user.click(screen.getByRole('button', { name: /start the batch/i }))

    expect(spies.start).toHaveBeenCalledTimes(1)
    expect(spies.start).toHaveBeenCalledWith(7)
  })

  it('loads the observed warning and cancels a stopped batch once each', async () => {
    const user = userEvent.setup()
    const initial = snapshot({
      phase: 'observing',
      sessionRevision: 4,
      batchId: 'batch-1',
      view: batchView(IngestionBatchStatus.AWAITING_CONFIRMATION) as BatchViewResult,
    })
    const { controller, spies } = createControllerDouble(initial)
    renderModal(controller)

    await user.click(screen.getByRole('button', { name: /^load$/i }))
    expect(spies.loadObservedWarning).toHaveBeenCalledTimes(1)
    expect(spies.loadObservedWarning).toHaveBeenCalledWith(4)

    await user.click(screen.getByRole('button', { name: /^cancel$/i }))
    expect(spies.cancel).toHaveBeenCalledTimes(1)
    expect(spies.cancel).toHaveBeenCalledWith(4)
  })

  it('does not start twice when the button is pressed again while starting', async () => {
    const user = userEvent.setup()
    const handle = createControllerDouble(snapshot({
      phase: 'draft',
      draft: [draftMember(0, 'a.csv')],
    }))
    renderModal(handle.controller)

    const startButton = screen.getByRole('button', { name: /start the batch/i })
    await user.click(startButton)
    // The controller publishes its own `starting` phase; model that here. The
    // publish happens outside an event handler, so it is wrapped in `act`.
    act(() => {
      handle.publish(snapshot({
        phase: 'starting',
        draft: [draftMember(0, 'a.csv')],
        transfer: [{ ordinal: 0, draftId: 'x', memberId: null, filename: 'a.csv', state: 'not_sent', percent: null }],
      }))
    })

    expect(screen.getByRole('button', { name: /start the batch/i })).toBeDisabled()
    expect(screen.getByRole('status')).toHaveTextContent(/starting the batch/i)
    // The lane's own usy refusal is the second guard; the dialog must not
    // have dispatched a second start of its own.
    expect(handle.calls.filter((call) => call === 'start')).toHaveLength(1)
  })
})

describe('pending and frozen draft', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('disables every draft action after admission', () => {
    const draft = [draftMember(0, 'a.csv'), draftMember(1, 'b.csv')]
    const { controller } = createControllerDouble(snapshot({
      phase: 'uploading',
      draft,
      transfer: [
        { ordinal: 0, draftId: draft[0].id, memberId: 'm-0', filename: 'a.csv', state: 'uploading', percent: 30 },
        { ordinal: 1, draftId: draft[1].id, memberId: 'm-1', filename: 'b.csv', state: 'not_sent', percent: null },
      ],
    }))
    renderModal(controller)

    expect(screen.getByLabelText(/file selection/i)).toBeDisabled()
    for (const button of screen.getAllByRole('button', { name: /^remove file/i })) {
      expect(button).toBeDisabled()
    }
    for (const button of screen.getAllByRole('button', { name: /^move file/i })) {
      expect(button).toBeDisabled()
    }
    expect(screen.getByRole('button', { name: /start the batch/i })).toBeDisabled()
  })

  it('disables only the actions the controller currently refuses', () => {
    const { controller } = createControllerDouble(snapshot({
      phase: 'observing',
      batchId: 'batch-1',
      draft: [draftMember(0, 'a.csv')],
      view: batchView(IngestionBatchStatus.PREPARING) as BatchViewResult,
    }))
    renderModal(controller)

    // Load only exists for a current warning; Cancel exists while a batch can be stopped.
    expect(screen.queryByRole('button', { name: /^load$/i })).toBeNull()
    expect(screen.getByRole('button', { name: /^cancel$/i })).toBeEnabled()
    expect(screen.getByRole('button', { name: /start the batch/i })).toBeDisabled()
  })

  // Task 177: a reopened observing/uncertain batch must not become editable
  // through the dropzone or the reorder/remove controls.
  it.each([
    ['observing', false],
    ['observing', true],
    ['starting', false],
    ['uploading', false],
    ['finalizing', false],
  ] as const)('freezes the draft while phase=%s uncertain=%s', (phase, uncertain) => {
    const draft = [draftMember(0, 'a.csv'), draftMember(1, 'b.csv')]
    const { controller, spies } = createControllerDouble(snapshot({
      phase,
      batchId: 'batch-1',
      uncertain,
      draft,
      view: batchView(IngestionBatchStatus.PREPARING) as BatchViewResult,
    }))
    renderModal(controller)

    expect(screen.getByRole('button', { name: /choose files/i })).toHaveAttribute('aria-disabled', 'true')
    expect(screen.getByLabelText(/file selection/i)).toBeDisabled()
    for (const button of screen.getAllByRole('button', { name: /^remove file/i })) {
      expect(button).toBeDisabled()
    }
    for (const button of screen.getAllByRole('button', { name: /^move file/i })) {
      expect(button).toBeDisabled()
    }
    expect(screen.getByRole('button', { name: /start the batch/i })).toBeDisabled()

    const dropzone = screen.getByRole('button', { name: /choose files/i })
    const click = vi.spyOn(HTMLInputElement.prototype, 'click').mockImplementation(() => undefined)
    dropzone.click()
    expect(click).not.toHaveBeenCalled()
    expect(spies.setFiles).not.toHaveBeenCalled()
    expect(spies.removeDraftMember).not.toHaveBeenCalled()
    expect(spies.reorderDraftMembers).not.toHaveBeenCalled()
    expect(spies.start).not.toHaveBeenCalled()
  })
})

describe('warning only from observed AWAITING_CONFIRMATION', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('shows the overlap warning exactly when the view is AWAITING_CONFIRMATION', () => {
    const { controller } = createControllerDouble(snapshot({
      phase: 'observing',
      batchId: 'batch-1',
      view: {
        ...batchView(IngestionBatchStatus.AWAITING_CONFIRMATION),
        notices: [{
          kind: 'overlap_notice',
          severity: 'info',
          message: 'The incoming dates overlap data that is already published.',
        }],
      } as BatchViewResult,
    }))
    renderModal(controller)

    // 021's progress region renders the batch's own notices; 020 only hosts it.
    const region = screen.getByRole('region', { name: /batch progress/i })
    expect(within(region).getByText(/the incoming dates overlap/i)).toBeInTheDocument()
    expect(within(region).getByRole('button', { name: /^load$/i })).toBeEnabled()
  })

  it('renders the date warning copy and both actions from the typed report', async () => {
    const user = userEvent.setup()
    const batch: BatchStatus = {
      id: 'batch-1',
      dashboard_id: DASHBOARD_ID,
      generation: 2,
      status: IngestionBatchStatus.AWAITING_CONFIRMATION,
      members: [],
      uploaded_members: 1,
      prepared_members: 1,
      progress: 75,
      warning_revision: 2,
      incoming_dates: ['2026-01-05'],
      overlap: {
        level: 'date_overlap',
        confirmation_required: true,
        digest: 'digest-date-warning',
        incoming_dates: ['2026-01-05'],
        overlapping_dates: ['2026-01-05'],
        aggregate_rows: { incoming: 0, matching: 0, new: 0, identical: 0, per_graph: [] },
        excluded_chart_ids: ['value-by-brand'],
      },
      cleanup_status: IngestionCleanupStatus.PENDING,
      cleanup_error: null,
      error: null,
      result: null,
      server_time: '2026-11-07T00:00:00.000Z',
      delivery_uncertain: null,
    }
    const overlap = resolveOverlapReport({ batch })
    const viewResult = resolveBatchView({
      dashboardId: DASHBOARD_ID,
      batch,
      now: () => Date.parse('2026-11-07T00:00:00.000Z'),
      overlap,
    })
    if (!viewResult.ok) throw new Error('expected a published view')
    const { controller, spies } = createControllerDouble(snapshot({
      phase: 'observing',
      batchId: 'batch-1',
      sessionRevision: 4,
      view: viewResult,
      overlap,
    }))
    renderModal(controller)

    const region = screen.getByRole('region', { name: /batch progress/i })
    expect(within(region).getByText(/Some dates in this upload already exist in the dashboard/i)).toBeInTheDocument()
    expect(within(region).getByText(/Appending may double-count data for those dates/i)).toBeInTheDocument()
    expect(within(region).queryByRole('button', { name: /^load$/i })).toBeNull()
    expect(within(region).queryByRole('button', { name: /^cancel$/i })).toBeNull()

    await user.click(within(region).getByRole('button', { name: /append anyway/i }))
    expect(spies.loadObservedWarning).toHaveBeenCalledTimes(1)
    expect(spies.loadObservedWarning).toHaveBeenCalledWith(4)
    await user.click(within(region).getByRole('button', { name: /cancel upload/i }))
    expect(spies.cancel).toHaveBeenCalledTimes(1)
    expect(spies.cancel).toHaveBeenCalledWith(4)
  })

  it.each([
    IngestionBatchStatus.ADMITTING,
    IngestionBatchStatus.QUEUED,
    IngestionBatchStatus.PREPARING,
    IngestionBatchStatus.PUBLISHING,
  ])('shows no warning for %s', (status) => {
    const { controller } = createControllerDouble(snapshot({
      phase: 'observing',
      batchId: 'batch-1',
      view: batchView(status) as BatchViewResult,
    }))
    renderModal(controller)

    expect(screen.queryByRole('alert')).toBeNull()
    expect(screen.queryByRole('button', { name: /^load$/i })).toBeNull()
  })
})

describe('dismiss and reopen', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('sends no controller command when dismissed', async () => {
    const user = userEvent.setup()
    const { controller, calls, spies } = createControllerDouble(snapshot({
      phase: 'observing',
      batchId: 'batch-1',
      draft: [draftMember(0, 'a.csv')],
      view: batchView(IngestionBatchStatus.PREPARING) as BatchViewResult,
    }))
    const { rerender, onClose } = renderModal(controller)

    await user.click(screen.getByRole('button', { name: /^hide$/i }))
    // The host owns dismissal: it closes by flipping `open`.
    rerender(<ManagedBatchUploadModal open={false} controller={controller} onClose={onClose} />)

    expect(onClose).toHaveBeenCalledTimes(1)
    // Hiding pauses observation but is NOT a Stop: no Cancel, no write.
    expect(calls).toEqual(['setVisible(true)', 'setVisible(false)'])
    expect(spies.cancel).not.toHaveBeenCalled()
    expect(spies.start).not.toHaveBeenCalled()
    expect(spies.removeDraftMember).not.toHaveBeenCalled()
  })

  it('sends no command when dismissed with Escape', async () => {
    const user = userEvent.setup()
    const { controller, calls, spies } = createControllerDouble(snapshot())
    const { rerender, onClose } = renderModal(controller)

    await user.keyboard('{Escape}')
    rerender(<ManagedBatchUploadModal open={false} controller={controller} onClose={onClose} />)

    expect(onClose).toHaveBeenCalledTimes(1)
    expect(calls).toEqual(['setVisible(true)', 'setVisible(false)'])
    expect(spies.cancel).not.toHaveBeenCalled()
  })

  it('reopening shows the same snapshot and dispatches nothing implicitly', () => {
    const initial = snapshot({
      phase: 'uploading',
      draft: [draftMember(0, 'a.csv'), draftMember(1, 'a.csv')],
      batchId: 'batch-1',
      view: batchView(IngestionBatchStatus.PREPARING) as BatchViewResult,
      progress: {},
      transfer: [
        { ordinal: 0, draftId: 'x0', memberId: 'm-0', filename: 'a.csv', state: 'transferred', percent: 100 },
        { ordinal: 1, draftId: 'x1', memberId: 'm-1', filename: 'a.csv', state: 'uploading', percent: 40 },
      ],
    })
    const { controller, calls, spies } = createControllerDouble(initial)
    const { rerender, onClose } = renderModal(controller)

    const rowsBefore = within(screen.getByRole('table', { name: /import files/i }))
      .getAllByRole('row').slice(1).map((row) => row.textContent)
    expect(rowsBefore).toHaveLength(2)

    rerender(<ManagedBatchUploadModal open={false} controller={controller} onClose={onClose} />)
    rerender(<ManagedBatchUploadModal open controller={controller} onClose={onClose} />)

    const rowsAfter = within(screen.getByRole('table', { name: /import files/i }))
      .getAllByRole('row').slice(1).map((row) => row.textContent)
    expect(rowsAfter).toEqual(rowsBefore)
    // Reopening re-announces visibility and sends no Cancel and no write.
    expect(calls).toEqual(['setVisible(true)', 'setVisible(false)', 'setVisible(true)'])
    expect(spies.cancel).not.toHaveBeenCalled()
    expect(spies.start).not.toHaveBeenCalled()
    expect(spies.loadObservedWarning).not.toHaveBeenCalled()
  })
})

describe('keyboard order', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('focuses inside the dialog, reaches the dropzone control by Tab and dismisses on Escape', async () => {
    const user = userEvent.setup()
    const { controller } = createControllerDouble(snapshot({
      phase: 'draft',
      draft: [draftMember(0, 'a.csv')],
    }))
    const { onClose } = renderModal(controller)

    const dialog = screen.getByRole('dialog')
    // MUI's trap parks focus on the modal container when the dialog opens; that
    // node is the dialog's presentation wrapper, so "inside the modal" allows it.
    const insideModal = () => {
      const active = document.activeElement as HTMLElement
      return dialog.contains(active) || (active.closest('[role="presentation"]') !== null &&
        active.contains(dialog))
    }
    expect(insideModal()).toBe(true)

    const dropzone = screen.getByRole('button', { name: /choose files/i })
    // Walk forward with Tab; the dialog must trap focus, so every stop stays
    // inside the modal and the file-picking control is reachable by keyboard.
    let reached = dropzone === document.activeElement
    for (let step = 0; step < 8 && !reached; step += 1) {
      await user.tab()
      expect(insideModal()).toBe(true)
      reached = dropzone === document.activeElement
    }
    expect(reached).toBe(true)

    await user.keyboard('{Escape}')
    expect(onClose).toHaveBeenCalledTimes(1)
  })

  it('operates the file-picking control with Enter', async () => {
    const user = userEvent.setup()
    const { controller } = createControllerDouble(snapshot({ phase: 'draft', draft: [draftMember(0, 'a.csv')] }))
    renderModal(controller)

    const dropzone = screen.getByRole('button', { name: /choose files/i })
    const click = vi.spyOn(HTMLInputElement.prototype, 'click').mockImplementation(() => undefined)
    dropzone.focus()
    await user.keyboard('{Enter}')

    expect(click).toHaveBeenCalledTimes(1)
  })

  it('activates the primary action on Enter from the start button', async () => {
    const user = userEvent.setup()
    const { controller, spies } = createControllerDouble(snapshot({
      phase: 'draft',
      draft: [draftMember(0, 'a.csv')],
    }))
    renderModal(controller)

    screen.getByRole('button', { name: /start the batch/i }).focus()
    await user.keyboard('{Enter}')

    expect(spies.start).toHaveBeenCalledTimes(1)
  })

  it('activates the exact duplicate row the keyboard reached, and no other row', async () => {
    const user = userEvent.setup()
    const draft = [draftMember(0, 'a.csv'), draftMember(1, 'a.csv')]
    const { controller, spies } = createControllerDouble(snapshot({ phase: 'draft', draft }))
    renderModal(controller)

    // Tab to the first row's remove control exactly as a keyboard user would,
    // then activate it. jsdom does not emulate native Enter activation, so the
    // click is issued on the focused control itself.
    const firstRemove = screen.getByRole('button', { name: /remove file 1: a\.csv/i })
    let reached = firstRemove === document.activeElement
    for (let step = 0; step < 12 && !reached; step += 1) {
      await user.tab()
      reached = firstRemove === document.activeElement
    }
    expect(reached).toBe(true)
    await user.click(firstRemove)

    expect(spies.removeDraftMember).toHaveBeenCalledTimes(1)
    expect(spies.removeDraftMember).toHaveBeenCalledWith(draft[0].id)
    expect(spies.removeDraftMember).not.toHaveBeenCalledWith(draft[1].id)
  })
})

describe('host start availability', { timeout: SUITE_TIMEOUT_MS }, () => {
  // Task 177: the host's own rules can withhold Start where the controller
  // would admit it; the dialog says why instead of leaving it silently disabled.
  it('states the host reason beside Start and still sends nothing', async () => {
    const user = userEvent.setup()
    const { controller, spies } = createControllerDouble(snapshot({
      phase: 'draft',
      draft: [draftMember(0, 'a.csv')],
    }))
    render(
      <ManagedBatchUploadModal
        open
        controller={controller}
        onClose={vi.fn()}
        startAvailability={() => 'data_state_unknown'}
        dataKnown={false}
      />,
    )

    expect(screen.getByRole('button', { name: /start the batch/i })).toBeDisabled()
    expect(screen.getByTestId('managed-batch-start-note').textContent).toMatch(/data state is unavailable/i)
    await user.keyboard('{Enter}')
    expect(spies.start).not.toHaveBeenCalled()
  })
})

// ---------------------------------------------------------------------------
// A refused Start is stated, never discarded.
//
// Incident: an admission window that ran out refused the Start, and the dialog
// silently kept the stale "admitting" snapshot with no way to read the accepted
// batch's real (expired) state. These cases pin the dialog-level handoff only:
// the refusal is shown, and exactly the budget refusal — and only with a known
// batch id — hands the batch to the controller's existing read-only observer.
// ---------------------------------------------------------------------------

/** The refusal the controller returns once the admission window is spent. */
function budgetRefusal(): ManagedBatchCommandResult {
  return {
    ok: false,
    reason: 'budget',
    failure: {
      kind: 'timeout',
      status: null,
      message: 'The upload ran out of time; the accepted members can still be observed.',
      cause: null,
    },
  }
}

describe('refused start', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('states the budget refusal and observes the accepted batch it left behind', async () => {
    const user = userEvent.setup()
    const { controller, calls, spies } = createControllerDouble(snapshot({
      phase: 'draft',
      batchId: 'batch-1',
      draft: [draftMember(0, 'a.csv')],
    }))
    spies.start.mockResolvedValueOnce(budgetRefusal())
    renderModal(controller)

    await user.click(screen.getByRole('button', { name: /start the batch/i }))

    expect(screen.getByTestId('managed-batch-start-failure').textContent).toContain(
      'The upload ran out of time; the accepted members can still be observed.',
    )
    // The one known id the refusal left behind goes to the existing bounded,
    // read-only observation loop.
    expect(calls).toContain('observeKnownBatch')
    expect(spies.start).toHaveBeenCalledTimes(1)
  })

  it('states the budget refusal without inventing a batch to observe', async () => {
    const user = userEvent.setup()
    const { controller, calls, spies } = createControllerDouble(snapshot({
      phase: 'draft',
      draft: [draftMember(0, 'a.csv')],
    }))
    spies.start.mockResolvedValueOnce(budgetRefusal())
    renderModal(controller)

    await user.click(screen.getByRole('button', { name: /start the batch/i }))

    expect(screen.getByTestId('managed-batch-start-failure').textContent).toContain(
      'The upload ran out of time',
    )
    // No accepted id is known, so there is nothing to read back.
    expect(calls).not.toContain('observeKnownBatch')
  })

  it('states a neutral fallback and observes nothing for a non-budget refusal', async () => {
    const user = userEvent.setup()
    const { controller, calls, spies } = createControllerDouble(snapshot({
      phase: 'draft',
      batchId: 'batch-1',
      draft: [draftMember(0, 'a.csv')],
    }))
    spies.start.mockResolvedValueOnce({ ok: false, reason: 'busy' })
    renderModal(controller)

    await user.click(screen.getByRole('button', { name: /start the batch/i }))

    expect(screen.getByTestId('managed-batch-start-failure')).toHaveTextContent(
      'The import could not start.',
    )
    expect(calls).not.toContain('observeKnownBatch')
  })
})

describe('observable accessibility surface', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('labels the dropzone, the inventory list and the progress region', () => {
    const { controller } = createControllerDouble(snapshot({
      phase: 'uploading',
      draft: [draftMember(0, 'a.csv')],
      view: batchView(IngestionBatchStatus.PREPARING) as BatchViewResult,
      progress: {},
      transfer: [
        { ordinal: 0, draftId: 'x0', memberId: 'm-0', filename: 'a.csv', state: 'uploading', percent: 10 },
      ],
    }))
    renderModal(controller)

    expect(screen.getByRole('dialog', { name: /upload data/i })).toBeInTheDocument()
    expect(screen.getByLabelText(/file selection/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /choose files/i })).toBeInTheDocument()
    expect(screen.getAllByRole('table')).toHaveLength(1)
    expect(screen.getByRole('table', { name: /import files/i })).toBeInTheDocument()
    expect(screen.queryByRole('list', { name: /selected files/i })).toBeNull()
    // The batch's truthful progress region is mounted inside this dialog as
    // the one shared Import Monitor; this fixture carries no local byte ledger,
    // so no percentage bar is fabricated on either channel.
    const region = screen.getByRole('region', { name: /batch progress/i })
    expect(within(region).queryByRole('progressbar', { name: /server progress/i })).toBeNull()
    expect(within(region).queryByRole('progressbar', { name: /transfer progress/i })).toBeNull()
  })

  it('sizes the pending-status live region in pixels so it cannot widen the page', () => {
    const { controller } = createControllerDouble(snapshot({
      phase: 'draft',
      draft: [draftMember(0, 'a.csv')],
    }))
    renderModal(controller)

    expect(screen.getByRole('status')).toHaveStyle({
      position: 'absolute',
      width: '1px',
      height: '1px',
      overflow: 'hidden',
    })
  })
})

// ---------------------------------------------------------------------------
// 140 · the rendered dialog reaches the producer's outcome on its own.
//
// This case mounts the dialog over the REAL controller (not the recording
// double above), so it proves the production path end to end: a normal Start
// whose finalize answers 202/queued, the observer's own status reads, and the
// terminal rendering — with no Refresh click and no direct observer call.
// ---------------------------------------------------------------------------

/** An injected scheduler: a timer fires only when the case advances the clock. */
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
    /**
     * Move the clock by `ms`, then drain every timer due by then. A timer armed
     * while draining a settled read is honoured on the next drain pass, which
     * is what stops an always-re-readable batch from looping forever here.
     */
    advance: async (ms: number): Promise<void> => {
      current += ms
      for (let pass = 0; pass < 4; pass += 1) {
        const due = [...timers.values()]
          .filter((timer) => timer.due <= current)
          .sort((left, right) => left.due - right.due)[0]
        if (!due) break
        timers.delete(due.id)
        due.run()
        await act(async () => { await new Promise((resolve) => { setTimeout(resolve, 0) }) })
      }
    },
    pending: (): number => timers.size,
  }
}

describe('a normal Start observes the queued batch without a Refresh', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('sends one create, the declared PUT and one finalize, then reads to terminal by itself', async () => {
    const user = userEvent.setup()
    beginAuthenticatedSession(undefined)
    const { createManagedBatchController } = await import('../model/useManagedBatchController')
    const revision = getAuthenticatedSessionAuthority().revision
    const calls: string[] = []
    const queued = (): BatchStatus => ({
      id: 'batch-1',
      dashboard_id: DASHBOARD_ID,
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
    })
    const completed = (): BatchStatus => ({
      ...queued(),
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
    })
    let reads = 0
    const api: ManagedBatchApiPort = {
      create: (_dashboardId, members) => {
        calls.push('create')
        return Promise.resolve({
          ...queued(),
          members: members.map((entry, ordinal) => ({
            id: `m-${String(ordinal)}`, ordinal, filename: entry.filename, extension: entry.extension,
            status: IngestionMemberStatus.DECLARED, counts: null, error: null,
          })),
          uploaded_members: 0,
        })
      },
      uploadMember: () => {
        calls.push('uploadMember')
        return Promise.resolve(queued())
      },
      finalize: () => {
        calls.push('finalize')
        return Promise.resolve(queued())
      },
      getStatus: () => {
        calls.push('getStatus')
        reads += 1
        return Promise.resolve(reads === 1 ? queued() : completed())
      },
      load: () => { calls.push('load'); return Promise.resolve(queued()) },
      cancel: () => { calls.push('cancel'); return Promise.resolve(queued()) },
      clearData: () => Promise.resolve({
        dashboard_id: DASHBOARD_ID,
        data_state: {
          published_revision: null,
          reset_epoch: 1,
          published_contract_fingerprint: null,
          status: 'empty',
        },
      }),
    }
    const memory = new Map<string, string>()
    const scheduler = createScheduler()
    const created = createManagedBatchController({
      api,
      storage: {
        getItem: (key) => memory.get(key) ?? null,
        setItem: (key, value) => { memory.set(key, value) },
        removeItem: (key) => { memory.delete(key) },
      },
      identity: () => ({ actorId: 'actor-1', dashboardId: DASHBOARD_ID, sessionRevision: revision }),
      clock: scheduler.now,
      setTimeout: scheduler.setTimeout,
      clearTimeout: scheduler.clearTimeout,
    })
    if (created.ok !== true) throw new Error('expected an owned lane')
    try {
      created.applyCapability({ status: 'ready', policy: POLICY })
      created.setFiles([new File(['a,b\n1,2\n'], 'part.csv', { type: 'text/csv' })])
      render(<ManagedBatchUploadModal open controller={created} onClose={vi.fn()} />)
      await user.click(screen.getByRole('button', { name: /start the batch/i }))

      // The admission sent exactly the declared transport, then one automatic
      // read. The dialog has no Refresh control click and the case never calls
      // the observer: no `refreshStatus`/`observeKnownBatch` can appear in the
      // trace, which is why the trace is the whole evidence.
      expect(calls).toEqual(['create', 'uploadMember', 'finalize', 'getStatus'])
      expect(calls).not.toContain('refreshStatus')
      expect(calls).not.toContain('observeKnownBatch')

      const region = screen.getByRole('region', { name: /batch progress/i })
      expect(within(region).getByText('Server: queued')).toBeInTheDocument()

      // The armed poll reads once more and reaches the terminal publication.
      await act(async () => { await scheduler.advance(2_000) })

      expect(calls).toEqual(['create', 'uploadMember', 'finalize', 'getStatus', 'getStatus'])
      expect(screen.getByText(/batch completed/i)).toBeInTheDocument()
      // Nothing is left armed once the batch is terminal history.
      expect(scheduler.pending()).toBe(0)
      expect(created.getSnapshot().observation).toMatchObject({ active: false, stop: 'terminal' })
    } finally {
      created.dispose()
    }
  })
})

// ---------------------------------------------------------------------------
// The effective upload policy (224). Every limit the dialog states comes from
// the advertised capability; a missing or invalid one disables Start with a
// visible recovery state and keeps the draft.
// ---------------------------------------------------------------------------

describe('effective upload policy', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('states the advertised member ceiling instead of a fixed default', () => {
    const { controller } = createControllerDouble(snapshot({
      phase: 'draft',
      capability: { status: 'ready', policy: POLICY, failure: null },
    }))
    renderModal(controller)

    expect(screen.getByText('No files selected yet. Choose 1-5 files.')).toBeInTheDocument()
    const summary = screen.getByTestId('managed-batch-capability-policy')
    expect(summary.textContent).toContain('up to 5 files')
    expect(summary.textContent).toContain('10.0 MiB')
    expect(screen.getByText(/one to 5 \.csv or \.csv\.gz files/i)).toBeInTheDocument()
    // The fabricated size claim is gone for good.
    expect(document.body.textContent).not.toMatch(/100\s*MB/i)
  })

  it('disables Start with a recovery action when no capability is available, and keeps the draft', async () => {
    const user = userEvent.setup()
    const onReload = vi.fn()
    const { controller } = createControllerDouble(snapshot({
      phase: 'draft',
      draft: [draftMember(0, 'part.csv'), draftMember(1, 'other.csv')],
      capability: {
        status: 'unavailable',
        policy: null,
        failure: {
          kind: 'unknown',
          status: 500,
          message: 'The upload policy could not be read.',
          cause: null,
        },
      },
    }))
    render(
      <ManagedBatchUploadModal
        open
        controller={controller}
        onClose={vi.fn()}
        onReloadCapabilities={onReload}
      />,
    )

    expect(screen.getByRole('button', { name: /start the batch/i })).toBeDisabled()
    const recovery = screen.getByTestId('managed-batch-capability-recovery')
    expect(recovery.textContent).toContain('The upload policy could not be read.')
    // The draft is preserved, not discarded by the failed read.
    expect(within(screen.getByRole('table', { name: /import files/i })).getAllByRole('row')).toHaveLength(3)

    await user.click(within(recovery).getByRole('button', { name: /retry/i }))
    expect(onReload).toHaveBeenCalledTimes(1)
  })

  it('withholds Start for a draft larger than a lowered policy and keeps every row', () => {
    const { controller } = createControllerDouble(snapshot({
      phase: 'draft',
      draft: [draftMember(0, 'a.csv'), draftMember(1, 'b.csv'), draftMember(2, 'c.csv')],
      capability: { status: 'ready', policy: { ...POLICY, maxMembers: 2 }, failure: null },
    }))
    renderModal(controller)

    expect(screen.getByRole('button', { name: /start the batch/i })).toBeDisabled()
    expect(screen.getByTestId('managed-batch-draft-over-limit').textContent).toContain(
      'This draft has 3 files, but the server accepts at most 2. Remove 1 file before starting.',
    )
    expect(within(screen.getByRole('table', { name: /import files/i })).getAllByRole('row')).toHaveLength(4)
  })

  it('shows a reading state and withholds Start while the capability is loading', () => {
    const { controller } = createControllerDouble(snapshot({
      phase: 'draft',
      draft: [draftMember(0, 'a.csv')],
      capability: { status: 'loading', policy: null, failure: null },
    }))
    renderModal(controller)

    expect(screen.getByTestId('managed-batch-capability-loading').textContent).toMatch(/reading the server.s upload limits/i)
    expect(screen.getByRole('button', { name: /start the batch/i })).toBeDisabled()
  })
})
