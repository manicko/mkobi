/**
 * 021 · batch progress and recovery rendering contract.
 *
 * The progress region is PURE presentation over one controller snapshot. These
 * cases pin the truthful-state rules of the task:
 *
 *   * byte 100 while the server still reports PREPARING is a COMPLETE transfer
 *     and an INCOMPLETE batch — never a completion;
 *   * completion is claimed only from the committed `COMPLETED` result, with
 *     the server's own source/eligible/excluded/aggregate counts;
 *   * a zero-eligible publication is an explicit, testable rendering;
 *   * a lost read is recovery and a FAILED batch is a server failure: the two
 *     are distinct renderings, never one generic "error";
 *   * an unknown create acknowledgment without any observed write says so and
 *     never claims a batch exists;
 *   * a completed batch whose cleanup failed keeps its completion AND shows
 *     the cleanup warning separately;
 *   * the region offers exactly the controller actions its own state permits,
 *     and a repeated warning stays a fresh, actionable warning.
 *
 * The last block drives a REAL controller (015-019) through a mocked API, so
 * the rendered snapshot is the byte-for-byte snapshot the controller publishes.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import {
  beginAuthenticatedSession,
  getAuthenticatedSessionAuthority,
} from '../../../shared/auth/tokenStore'
import {
  ErrorCode,
  FileExtensionEnum,
  IngestionBatchStatus,
  IngestionMemberStatus,
} from '../../../shared/types/enums'
import type {
  BatchMemberStatus,
  BatchStatus,
  BlankNumericCellDiagnostics,
} from '../../../shared/types/ingestionBatch.types'
import type {
  BatchViewResult,
  BatchViewSuccess,
  ManagedBatchUploadPolicy,
} from '../model/managedBatchState'
import { resolveBatchView, UNESTABLISHED_TRANSFER_LABEL } from '../model/managedBatchState'
import type { BatchWriteIntentResolution } from '../model/managedBatchPersistence'
import type {
  ManagedBatchApiPort,
  ManagedBatchCommandResult,
  ManagedBatchController,
  ManagedBatchSnapshot,
} from '../model/useManagedBatchController'
import { BatchProgress } from '../ui/BatchProgress'

/**
 * Every case here drives userEvent through real progress controls,
 * so its cost is IO/CPU contention rather than assertion work. The measured
 * maximum in the full 73-file gate was 1418 ms.
 * The observed in-gate contention factor is 3.6x, so 8 s keeps ~2x headroom
 * over the slowest case and keeps the file off the 5 s default.
 */
const SUITE_TIMEOUT_MS = 8_000

const DASHBOARD_ID = 'dash-1'
const BATCH_ID = 'batch-1'

/** The advertised policy the fixture snapshots carry. */
const POLICY: ManagedBatchUploadPolicy = Object.freeze({
  maxMembers: 5,
  maxMemberCompressedBytes: 10 * 1024 * 1024,
  maxTotalCompressedBytes: 40 * 1024 * 1024,
  acceptedExtensions: [FileExtensionEnum.CSV, FileExtensionEnum.CSV_GZ],
  admissionTimeoutMs: 120_000,
})

// ---------------------------------------------------------------------------
// Controller double: the region must render the snapshot it is given verbatim.
// ---------------------------------------------------------------------------

function createControllerDouble(snapshot: ManagedBatchSnapshot) {
  const current = snapshot
  const listeners = new Set<() => void>()
  const record = (name: string) => vi.fn((...args: unknown[]): Promise<ManagedBatchCommandResult> => {
    void args
    void name
    return Promise.resolve({ ok: true, draft: [] })
  })

  const spies = {
    refreshStatus: record('refreshStatus'),
    cancel: record('cancel'),
    loadObservedWarning: record('loadObservedWarning'),
  }

  const controller: ManagedBatchController = {
    observeKnownBatch: () => Promise.resolve({ ok: true, draft: [] }),
    setVisible: () => undefined,
    focus: () => undefined,
    abortObservation: () => undefined,
    beginUncertainWrite: () => false,
    afterUncertainWrite: () => false,
    uncertainReadsRemaining: () => 0,
    loadObservedWarning: spies.loadObservedWarning,
    cancel: spies.cancel,
    clearData: () => Promise.resolve({ ok: true, draft: [] }),
    statusKey: () => null,
    applyCapability: () => undefined,
    getSnapshot: () => current,
    subscribe: (listener: () => void) => {
      listeners.add(listener)
      return () => { listeners.delete(listener) }
    },
    setFiles: () => ({ ok: true, draft: [] }),
    removeDraftMember: () => ({ ok: true, draft: [] }),
    reorderDraftMembers: () => ({ ok: true, draft: [] }),
    start: () => Promise.resolve({ ok: true, draft: [] }),
    refreshStatus: spies.refreshStatus,
    dispose: () => undefined,
  }

  return { controller, spies }
}

// ---------------------------------------------------------------------------
// Snapshot fixtures.
// ---------------------------------------------------------------------------

function snapshot(overrides: Partial<ManagedBatchSnapshot> = {}): ManagedBatchSnapshot {
  return {
    actorId: 'actor-1',
    dashboardId: DASHBOARD_ID,
    sessionRevision: 3,
    phase: 'observing',
    draft: [],
    batchId: BATCH_ID,
    view: null,
    fault: null,
    progress: {},
    observation: {
      active: true,
      signal: 'healthy',
      retries: 0,
      reads: 1,
      stop: null,
      uncertainReadsRemaining: 3,
    },
    visible: true,
    epoch: 1,
    transfer: [],
    uncertain: false,
    // The coherent default for this fixture: an owned, visible, non-terminal
    // lane with a full read budget may read. A case that models a lane which
    // cannot read states `readReconciliationAvailable: false` itself.
    readReconciliationAvailable: true,
    overlap: null,
    capability: { status: 'ready', policy: POLICY, failure: null },
    disposed: false,
    revoked: false,
    ...overrides,
  }
}

// The default server counts of a fixture lane whose members were only
// transferred: nothing is prepared and nothing is completed yet, so no case
// accidentally lands in the all-prepared finalization state.
const COUNTS = { total: 2, uploaded: 2, prepared: 0, completed: 0, failed: 0 }

interface ViewOverrides extends Partial<Omit<BatchViewSuccess, 'status'>> {
  status: IngestionBatchStatus
}

function view(overrides: ViewOverrides): BatchViewSuccess {
  const { status, ...rest } = overrides
  const terminal = status === IngestionBatchStatus.COMPLETED ||
    status === IngestionBatchStatus.FAILED ||
    status === IngestionBatchStatus.CANCELLED ||
    status === IngestionBatchStatus.EXPIRED
  const completed = status === IngestionBatchStatus.COMPLETED
  // A committed result is present whenever the case supplies one, whatever the
  // terminal state that settled over it.
  const hasResult = rest.result !== undefined && rest.result !== null
  const unestablished = status === IngestionBatchStatus.CANCELLED ||
    (status === IngestionBatchStatus.EXPIRED && !hasResult)
  const serverPercent = rest.server?.percent ?? 0
  // Mirrors the core: only a completed batch is a fixed 100%, and every other
  // batch keeps its recorded percentage instead of a generic 0%.
  const transferPercent = rest.transfer?.mode === 'local'
    ? rest.transfer.percent
    : (completed ? 100 : serverPercent)
  // The local channel is modelled exactly as the core does: a reported byte
  // percentage is always `complete: false`, so byte 100 is not completion.
  // A cancelled batch, or an expired batch that never published, has no
  // transfer percentage at all.
  const transfer: BatchViewSuccess['transfer'] = rest.transfer?.mode === 'local'
    ? { mode: 'local', percent: rest.transfer.percent, complete: false }
    : unestablished
      ? { mode: 'unestablished', complete: false }
      : { mode: 'authoritative', percent: transferPercent, complete: completed }
  return {
    ok: true,
    batchId: BATCH_ID,
    generation: 1,
    status,
    phase: 'preparing',
    code: 'ok',
    terminal,
    load: null,
    loadEnabled: false,
    stopEnabled: !terminal,
    retryable: terminal,
    completed,
    transfer,
    server: { percent: serverPercent, uploaded: 2, prepared: 0, total: 2 },
    // Mirrors the model: only a genuine local ledger is called `Transfer`; the
    // producer's recorded ratio is the server channel alone.
    progressLabel: unestablished
      ? UNESTABLISHED_TRANSFER_LABEL
      : rest.transfer?.mode === 'local'
        ? `Transfer ${String(transferPercent)}% \u00b7 server ${String(serverPercent)}%`
        : `server ${String(serverPercent)}%`,
    stage: null,
    stageStartedAt: null,
    stages: [],
    createdAt: null,
    finishedAt: null,
    attempts: null,
    serverTime: '2026-11-07T00:00:00.000Z',
    // The counts never contradict the members a case supplies: `total` is the
    // member count and `uploaded` equals it unless the case states the
    // producer's own uploaded count itself (a partial transfer, or a failed
    // member the server still holds).
    counts: rest.counts ?? {
      ...COUNTS,
      total: rest.members?.length ?? COUNTS.total,
      uploaded: rest.members?.length ?? COUNTS.total,
    },
    members: [],
    result: null,
    cleanup: { status: 'pending', terminal: false, failure: null, notice: null },
    delivery: { state: 'unobserved' },
    failure: { code: null, detail: null },
    failureSource: null,
    notices: [],
    history: [],
    at: '2026-11-07T00:00:00.000Z',
    ...rest,
  }
}

function memberView(ordinal: number, filename: string): BatchViewSuccess['members'][number] {
  return {
    memberId: `m-${String(ordinal)}`,
    ordinal,
    filename,
    extension: FileExtensionEnum.CSV,
    status: IngestionMemberStatus.UPLOADED,
    code: 'ok',
    transferred: true,
    counts: null,
    failure: null,
    blankNumericCells: null,
    preparingStartedAt: null,
    preparedAt: null,
    compressedBytes: null,
    file: null,
  }
}

function renderProgress(
  controller: ManagedBatchController,
  readWriteIntent?: () => BatchWriteIntentResolution,
  now?: () => number,
) {
  return render(<BatchProgress controller={controller} readWriteIntent={readWriteIntent} now={now} />)
}

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

// ---------------------------------------------------------------------------
// Truthful progress
// ---------------------------------------------------------------------------

describe('truthful transfer and server progress', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('shows a complete local transfer over an incomplete PREPARING server phase at byte 100', () => {
    const { controller } = createControllerDouble(snapshot({
      phase: 'finalizing',
      transfer: [
        { ordinal: 0, draftId: 'd0', memberId: 'm-0', filename: 'a.csv', state: 'transferred', percent: 100 },
        { ordinal: 1, draftId: 'd1', memberId: 'm-1', filename: 'b.csv', state: 'uploading', percent: 100 },
      ],
      view: view({
        status: IngestionBatchStatus.PREPARING,
        server: { percent: 50, uploaded: 2, prepared: 0, total: 2 },
        transfer: { mode: 'local', percent: 100, complete: false },
        members: [memberView(0, 'a.csv'), memberView(1, 'b.csv')],
      }),
    }))
    renderProgress(controller)

    const region = screen.getByRole('region', { name: /batch progress/i })
    // The controller's own measured local ledger is the only transfer value;
    // no server percentage is presented during publication.
    expect(within(region).getByText('Local transfer progress 100%')).toBeInTheDocument()
    expect(within(region).getByRole('progressbar', { name: /transfer progress/i }))
      .toHaveAttribute('aria-valuenow', '100')
    expect(within(region).queryByRole('progressbar', { name: /server progress/i })).toBeNull()
    expect(within(region).queryByText(/server 50%/)).toBeNull()
    // Byte 100 is reported as a delivery milestone, never as completion.
    expect(within(region).getByText(/2 of 2 files transferred to the server/i)).toBeInTheDocument()
    expect(within(region).getByText('Server: preparing')).toBeInTheDocument()
    expect(within(region).getByRole('region', { name: /publication activity/i })).toBeInTheDocument()
    expect(within(region).queryByText(/batch completed/i)).toBeNull()
    expect(within(region).queryByText(/100% complete/i)).toBeNull()
  })

  it('claims completion only from the committed COMPLETED result, with the server counts', () => {
    const { controller } = createControllerDouble(snapshot({
      phase: 'idle',
      view: view({
        status: IngestionBatchStatus.COMPLETED,
        server: { percent: 100, uploaded: 2, prepared: 2, total: 2 },
        result: {
          counts: { source_rows: 120, eligible_rows: 100, excluded_rows: 20, aggregate_rows: 40 },
          published_revision: 7,
          incoming_dates: ['2025-01-06'],
        },
        cleanup: { status: 'completed', terminal: true, failure: null, notice: null },
      }),
    }))
    renderProgress(controller)

    const region = screen.getByRole('region', { name: /batch progress/i })
    expect(within(region).getByText(/batch completed/i)).toBeInTheDocument()
    expect(within(region).getByText(/publication revision 7/i)).toBeInTheDocument()
    const counts = within(region).getByRole('list', { name: /publication counts/i })
    expect(within(counts).getByText(/source rows/i).parentElement).toHaveTextContent('120')
    expect(within(counts).getByText(/eligible rows/i).parentElement).toHaveTextContent('100')
    expect(within(counts).getByText(/excluded rows/i).parentElement).toHaveTextContent('20')
    expect(within(counts).getByText(/aggregate rows/i).parentElement).toHaveTextContent('40')
    expect(within(region).queryByText(/no data was published/i)).toBeNull()
  })

  it('renders a zero-eligible publication explicitly instead of a silent success', () => {
    const { controller } = createControllerDouble(snapshot({
      phase: 'idle',
      view: view({
        status: IngestionBatchStatus.COMPLETED,
        server: { percent: 100, uploaded: 1, prepared: 1, total: 1 },
        result: {
          counts: { source_rows: 12, eligible_rows: 0, excluded_rows: 12, aggregate_rows: 0 },
          published_revision: null,
          incoming_dates: [],
        },
        notices: [{
          kind: 'zero_eligible',
          severity: 'warning',
          message: 'No source rows were eligible, so the dashboard data was left unchanged.',
        }],
      }),
    }))
    renderProgress(controller)

    const region = screen.getByRole('region', { name: /batch progress/i })
    expect(within(region).getByRole('alert')).toHaveTextContent(/no source rows were eligible/i)
    expect(within(region).getByText(/no data was published/i)).toBeInTheDocument()
    expect(within(region).queryByText(/publication revision/i)).toBeNull()
    expect(within(region).getByRole('list', { name: /publication counts/i })).toHaveTextContent('0')
  })
})

// ---------------------------------------------------------------------------
// Finalization: every member prepared, publication still running
// ---------------------------------------------------------------------------

describe('finalization after every member is prepared', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('replaces the numeric server percentage with an indeterminate finalization', () => {
    // The REAL projection of an all-prepared PREPARING report: its own server
    // percentage is the misleading 99 this case exists to stop rendering.
    const base = realStatus()
    const preparedStatus = realStatus({
      status: IngestionBatchStatus.PREPARING,
      members: [base.members[0], base.members[1]].map((entry) => ({
        ...entry,
        status: IngestionMemberStatus.PREPARED,
        counts: { source_rows: 10, eligible_rows: 9, excluded_rows: 1, aggregate_rows: 4 },
      })),
      uploaded_members: 2,
      prepared_members: 2,
      progress: 99,
    })
    const { controller } = createControllerDouble(
      snapshot({ phase: 'observing', view: projected(preparedStatus) }),
    )
    renderProgress(controller)

    const region = screen.getByRole('region', { name: /batch progress/i })
    // The notice states the observed evidence only: everything is prepared and
    // publication is still finishing, so this step has no measured percentage.
    const notice = within(region).getByText(/all files are prepared/i)
    // Its wording deliberately says "this step's progress is not measured", so
    // the compliant word "step" is not itself forbidden; the claims below are.
    expect(notice.textContent ?? '').not.toMatch(/\d+\s*%/)
    expect(notice.textContent ?? '').not.toMatch(/committed|already published|has been published/i)
    expect(notice.textContent ?? '').not.toMatch(/sql|aggregat|merge|index/i)
    expect(within(region).getByText(/still finishing publication/i)).toBeInTheDocument()
    expect(notice).toHaveTextContent(/not measured/i)
    // The misleading numeric claim is gone from the text and from the bar.
    expect(within(region).queryByText(/server 99%/)).toBeNull()
    const finalization = within(region).getByRole('progressbar', { name: /publication activity/i })
    expect(finalization).not.toHaveAttribute('aria-valuenow')
    // No local byte ledger exists here, so there is no transfer measurement to
    // render: the recorded server ratio is never relabelled as transfer progress.
    expect(within(region).queryByRole('progressbar', { name: /transfer progress/i })).toBeNull()
    expect(within(region).queryByText(/Transfer \d+%/)).toBeNull()
    expect(within(region).queryByText(/batch completed/i)).toBeNull()
  })
})

// ---------------------------------------------------------------------------
// Server stage presentation
// ---------------------------------------------------------------------------

describe('server stage presentation', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('renders the named stage, measured elapsed and frozen completed durations', () => {
    const observedClock = Date.UTC(2026, 0, 1)
    // Thirty seconds after the observation: the elapsed tick is local only.
    const now = observedClock + 30_000
    const { controller } = createControllerDouble(snapshot({
      phase: 'observing',
      view: view({
        status: IngestionBatchStatus.PREPARING,
        at: '2026-01-01T00:00:00.000Z',
        serverTime: '2026-01-01T00:00:25.000Z',
        stage: 'finalizing',
        stageStartedAt: '2026-01-01T00:00:20.000Z',
        stages: [
          { stage: 'admitting', started_at: '2026-01-01T00:00:00.000Z', ended_at: '2026-01-01T00:00:05.000Z' },
          { stage: 'finalizing', started_at: '2026-01-01T00:00:20.000Z', ended_at: null },
        ],
        createdAt: '2026-01-01T00:00:00.000Z',
        attempts: 2,
        counts: { total: 1, uploaded: 1, prepared: 1, completed: 0, failed: 0 },
        members: [memberView(0, 'a.csv')],
      }),
    }))
    renderProgress(controller, undefined, () => now)

    const region = screen.getByRole('region', { name: /batch progress/i })
    // The chip names the true stage: publication work is no longer "preparing".
    expect(within(region).getByText('Server: finalizing publication')).toBeInTheDocument()
    expect(within(region).queryByText('Server: preparing')).toBeNull()
    // 25 s observed + 30 s local tick - 20 s stage start = 35 s.
    const timing = within(region).getByRole('region', { name: /stage timeline/i })
    expect(within(timing).getByText('Elapsed 35s')).toBeInTheDocument()
    expect(within(region).getByLabelText('Import summary metrics')).toHaveTextContent('55s')
    expect(within(timing).getByText('Completed in 5s')).toBeInTheDocument()
    const metrics = within(region).getByLabelText('Import summary metrics')
    expect(within(metrics).getByText('Attempts recorded').nextElementSibling).toHaveTextContent('2')
    // The all-prepared finalization still withholds a server percentage.
    expect(within(region).getByRole('progressbar', { name: /publication activity/i }))
      .not.toHaveAttribute('aria-valuenow')
  })

  it('keeps the pre-existing phase chip when the server published no stage', () => {
    const { controller } = createControllerDouble(snapshot({
      view: view({ status: IngestionBatchStatus.PREPARING }),
    }))
    renderProgress(controller)

    const region = screen.getByRole('region', { name: /batch progress/i })
    expect(within(region).getByText('Server: preparing')).toBeInTheDocument()
    expect(within(region).getByText(/the server published no stage evidence/i)).toBeInTheDocument()
    expect(within(region).queryByRole('list', { name: /processing stages/i })).toBeNull()
  })
})

// ---------------------------------------------------------------------------
// The transferred-file aggregate
// ---------------------------------------------------------------------------

/**
 * The aggregate transfer count is the producer's own `uploaded_members`
 * projection (`view.counts.uploaded` / `view.counts.total`), which counts a
 * FAILED member as uploaded. The per-member held-by-server label and the
 * failure detail stay tied to that member's own reported state.
 */
describe('transferred aggregate count', { timeout: SUITE_TIMEOUT_MS }, () => {
  it.each([
    {
      label: 'a processing failure',
      code: ErrorCode.PROCESSING_FAILED,
      detail: 'The date could not be parsed.',
    },
    {
      label: 'an expanded-size refusal',
      code: ErrorCode.FILE_TOO_LARGE,
      detail:
        'Expanded input exceeds the effective configured limit of 104857600 bytes. ' +
        'Check the managed per-file and batch-total expanded limits.',
    },
  ])(
    'keeps 1 of 1 transferred after the only member failed ($label), with the failure and member state intact',
    ({ code, detail }) => {
      const { controller } = createControllerDouble(snapshot({
        phase: 'idle',
        view: view({
          status: IngestionBatchStatus.FAILED,
          code: 'failed',
          server: { percent: 50, uploaded: 1, prepared: 0, total: 1 },
          counts: { total: 1, uploaded: 1, prepared: 0, completed: 0, failed: 1 },
          failureSource: 'member',
          failure: { code, detail },
          members: [{
            ...memberView(0, 'invalid-date.csv'),
            status: IngestionMemberStatus.FAILED,
            code: 'failed',
            transferred: false,
            failure: { code, detail },
          }],
          result: null,
        }),
      }))
      renderProgress(controller)

      const region = screen.getByRole('region', { name: /batch progress/i })
      // The server confirmed it holds the bytes: the aggregate stays at one.
      expect(within(region).getByText(/1 of 1 files transferred to the server/i)).toBeInTheDocument()
      // The failure stays visible, at the batch and at the member.
      expect(within(region).getByText(/the server reported this batch as failed/i)).toBeInTheDocument()
      expect(within(region).getByText(detail)).toBeInTheDocument()
      expect(within(region).getByText('invalid-date.csv')).toBeInTheDocument()
      // The held-by-server label is per-member state, so the failed member keeps it off.
      expect(within(region).queryByText(/failed \(held by the server\)/i)).toBeNull()
      expect(within(region).queryByText(/^failed$/i)).toBeInTheDocument()
      expect(within(region).queryByText(/batch completed/i)).toBeNull()
      // A terminal failure offers no Load or retry affordance.
      expect(within(region).queryByRole('button', { name: /^load$/i })).toBeNull()
      expect(within(region).queryByRole('button', { name: /retry/i })).toBeNull()
    },
  )

  it('renders 0 of 2 when the producer holds no uploaded members', () => {
    const { controller } = createControllerDouble(snapshot({
      view: view({
        status: IngestionBatchStatus.QUEUED,
        phase: 'queued',
        server: { percent: 0, uploaded: 0, prepared: 0, total: 2 },
        counts: { total: 2, uploaded: 0, prepared: 0, completed: 0, failed: 0 },
        members: [
          { ...memberView(0, 'a.csv'), status: IngestionMemberStatus.DECLARED, transferred: false },
          { ...memberView(1, 'b.csv'), status: IngestionMemberStatus.DECLARED, transferred: false },
        ],
      }),
    }))
    renderProgress(controller)

    const region = screen.getByRole('region', { name: /batch progress/i })
    expect(within(region).getByText(/0 of 2 files transferred to the server/i)).toBeInTheDocument()
    expect(within(region).getByText('Server: queued')).toBeInTheDocument()
    // Nothing is held by the server yet, so no member carries that label.
    expect(within(region).queryByText(/held by the server/i)).toBeNull()
  })
})

// ---------------------------------------------------------------------------
// Recovery
// ---------------------------------------------------------------------------

describe('distinguishable recovery states', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('renders a lost status read as transport-unknown recovery, not as a server failure', () => {
    const { controller } = createControllerDouble(snapshot({
      view: view({ status: IngestionBatchStatus.PREPARING, server: { percent: 50, uploaded: 2, prepared: 0, total: 2 } }),
      observation: {
        active: false,
        signal: 'transport_unknown',
        retries: 0,
        reads: 1,
        stop: 'transient_exhausted',
        uncertainReadsRemaining: 3,
      },
    }))
    renderProgress(controller)

    const region = screen.getByRole('region', { name: /batch progress/i })
    expect(within(region).getByText(/the last status is unknown/i)).toBeInTheDocument()
    expect(within(region).queryByText(/the server reported this batch as failed/i)).toBeNull()
    // The last published server state stays on screen through the gap, with no
    // server percentage bar.
    expect(within(region).queryByRole('progressbar', { name: /server progress/i })).toBeNull()
    expect(within(region).getByText('Server: preparing')).toBeInTheDocument()
    expect(within(region).getByRole('button', { name: /refresh status/i })).toBeEnabled()
  })

  it('names a cancelled terminal outcome and keeps the recorded transfer count without an invented percentage', () => {
    const { controller, spies } = createControllerDouble(snapshot({
      phase: 'idle',
      view: view({
        status: IngestionBatchStatus.CANCELLED,
        phase: 'cancelled',
        code: 'cancelled',
        // A pre-publication cancel leaves the result null: nothing was published.
        result: null,
        members: [memberView(0, 'a.csv')],
      }),
    }))
    renderProgress(controller)

    const region = screen.getByRole('region', { name: /batch progress/i })
    // The terminal outcome is named, so the region never ends on a silent gap.
    expect(within(region).getByRole('alert')).toHaveTextContent(/the batch was cancelled before it was published/i)
    expect(within(region).getByText(/the batch was cancelled/i)).toBeInTheDocument()
    // The recorded member transfer count is truthful evidence and stays visible.
    expect(within(region).getByText(/1 of 1 files transferred to the server/i)).toBeInTheDocument()
    // No transfer percentage is invented: a cancelled batch has no transfer evidence.
    expect(within(region).queryByLabelText(/transfer progress/i)).toBeNull()
    expect(within(region).queryByLabelText(/server progress/i)).toBeNull()
    expect(within(region).getByText(UNESTABLISHED_TRANSFER_LABEL)).toBeInTheDocument()
    // The line states only the absence, never "server progress unavailable"
    // alongside a real value.
    expect(within(region).queryByText(/server progress unavailable/i)).toBeNull()
    expect(within(region).queryByText(/\d+%/)).toBeNull()
    expect(within(region).queryByText(/100% complete/i)).toBeNull()
    // No write is offered and no publication result is presented.
    expect(within(region).queryByRole('button', { name: /refresh status/i })).toBeNull()
    expect(within(region).queryByRole('button', { name: /^cancel$/i })).toBeNull()
    expect(within(region).queryByRole('button', { name: /^load$/i })).toBeNull()
    expect(within(region).queryByText(/batch completed/i)).toBeNull()
    expect(within(region).queryByRole('list', { name: /publication counts/i })).toBeNull()
    expect(within(region).queryByText(/publication revision/i)).toBeNull()
    // A cancelled batch is not a reviewed server failure either.
    expect(within(region).queryByText(/the server reported this batch as failed/i)).toBeNull()
    expect(spies.cancel).not.toHaveBeenCalled()
    expect(spies.refreshStatus).not.toHaveBeenCalled()
  })

  it('names an expired batch that never published and claims no server progress', () => {
    const { controller, spies } = createControllerDouble(snapshot({
      phase: 'idle',
      view: view({
        status: IngestionBatchStatus.EXPIRED,
        phase: 'expired',
        code: 'expired',
        server: { percent: 50, uploaded: 1, prepared: 0, total: 2 },
        result: null,
        members: [memberView(0, 'a.csv')],
      }),
    }))
    renderProgress(controller)

    const region = screen.getByRole('region', { name: /batch progress/i })
    // The expired terminal outcome is named, not left as a silent gap.
    expect(within(region).getByRole('alert'))
      .toHaveTextContent(/the batch expired before it was published, so no data was published/i)
    expect(within(region).getByText(/1 of 1 files transferred to the server/i)).toBeInTheDocument()
    // Unpublished: no transfer percentage and no server bar, and no invented number.
    expect(within(region).queryByLabelText(/transfer progress/i)).toBeNull()
    expect(within(region).queryByLabelText(/server progress/i)).toBeNull()
    expect(within(region).getByText(UNESTABLISHED_TRANSFER_LABEL)).toBeInTheDocument()
    expect(within(region).queryByText(/\d+%/)).toBeNull()
    // No result exists, so no publication block and no write.
    expect(within(region).queryByRole('list', { name: /publication counts/i })).toBeNull()
    expect(within(region).queryByText(/publication revision/i)).toBeNull()
    expect(within(region).queryByRole('button', { name: /refresh status/i })).toBeNull()
    expect(within(region).queryByRole('button', { name: /^cancel$/i })).toBeNull()
    expect(within(region).queryByRole('button', { name: /^load$/i })).toBeNull()
    expect(spies.cancel).not.toHaveBeenCalled()
  })

  it('keeps the committed publication and authoritative server progress of an expired-then-published batch', () => {
    const { controller } = createControllerDouble(snapshot({
      phase: 'idle',
      view: view({
        status: IngestionBatchStatus.EXPIRED,
        phase: 'expired',
        code: 'expired',
        // The backend can expire a row that already committed a publication.
        server: { percent: 100, uploaded: 2, prepared: 2, total: 2 },
        result: {
          counts: { source_rows: 120, eligible_rows: 100, excluded_rows: 20, aggregate_rows: 40 },
          published_revision: 7,
          incoming_dates: ['2025-01-06'],
        },
      }),
    }))
    renderProgress(controller)

    const region = screen.getByRole('region', { name: /batch progress/i })
    // The expired outcome is named without denying the publication it holds.
    expect(within(region).getByRole('alert'))
      .toHaveTextContent(/the batch expired after its publication was committed/i)
    expect(within(region).queryByText(/no data was published/i)).toBeNull()
    // The committed result is still presented, without any server ratio bar.
    const counts = within(region).getByRole('list', { name: /publication counts/i })
    expect(within(counts).getByText(/eligible rows/i).parentElement).toHaveTextContent('100')
    expect(within(region).getByText(/publication revision 7/i)).toBeInTheDocument()
    expect(within(region).queryByRole('progressbar', { name: /server progress/i })).toBeNull()
    // No local ledger is supplied, so the recorded ratio stays on the server
    // channel alone and no transfer bar or label is invented for it.
    expect(within(region).queryByLabelText(/transfer progress/i)).toBeNull()
    expect(within(region).queryByText(/Transfer \d+%/)).toBeNull()
    // The batch never completed on its own terms: it is not claimed as completed.
    expect(within(region).queryByText(/batch completed/i)).toBeNull()
    expect(within(region).queryByText(/server progress unavailable/i)).toBeNull()
  })

  it('keeps the local transfer completion distinct from the recorded server percentage', async () => {
    const { createManagedBatchController } = await import('../model/useManagedBatchController')
    const memory = new Map<string, string>()
    // The backend expires a row that already committed a publication without
    // resetting its recorded progress; this client holds no byte sample.
    const expired = realStatus({
      status: IngestionBatchStatus.EXPIRED,
      progress: 75,
      uploaded_members: 2,
      prepared_members: 2,
      members: [
        { id: 'm-0', ordinal: 0, filename: 'a.csv', extension: FileExtensionEnum.CSV, status: IngestionMemberStatus.COMPLETED, counts: null, error: null },
        { id: 'm-1', ordinal: 1, filename: 'b.csv', extension: FileExtensionEnum.CSV, status: IngestionMemberStatus.COMPLETED, counts: null, error: null },
      ],
      result: {
        counts: { source_rows: 120, eligible_rows: 100, excluded_rows: 20, aggregate_rows: 40 },
        published_revision: 7,
        incoming_dates: ['2025-01-06'],
      },
    })
    const api: ManagedBatchApiPort = {
      create: () => Promise.resolve(expired),
      uploadMember: () => Promise.resolve(expired),
      finalize: () => Promise.resolve(expired),
      getStatus: () => Promise.resolve(expired),
      load: () => Promise.resolve(expired),
      cancel: () => Promise.resolve(expired),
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
    const created = createManagedBatchController({
      api,
      storage: {
        getItem: (key) => memory.get(key) ?? null,
        setItem: (key, value) => { memory.set(key, value) },
        removeItem: (key) => { memory.delete(key) },
      },
      identity: () => ({
        actorId: 'actor-1',
        dashboardId: DASHBOARD_ID,
        sessionRevision: getAuthenticatedSessionAuthority().revision,
      }),
      clock: () => 1_000,
    })
    if (created.ok !== true) throw new Error('expected an owned lane')
    created.applyCapability({ status: 'ready', policy: POLICY })
    try {
      created.setFiles([new File(['a'], 'a.csv'), new File(['b'], 'b.csv')])
      await created.start(getAuthenticatedSessionAuthority().revision)
      const published: BatchViewResult | null = created.getSnapshot().view
      if (published?.ok !== true) throw new Error('expected a published view')

      render(<BatchProgress controller={created} />)

      const region = screen.getByRole('region', { name: /batch progress/i })
      // The lane's own byte ledger proves every member's bytes left the client;
      // the producer's recorded 75% is not rendered as a competing server bar.
      expect(published.transfer).toMatchObject({ mode: 'local', percent: 100, complete: false })
      expect(within(region).getByText('Local transfer progress 100%')).toBeInTheDocument()
      expect(within(region).getByLabelText(/transfer progress/i)).toHaveAttribute('aria-valuenow', '100')
      expect(within(region).queryByRole('progressbar', { name: /server progress/i })).toBeNull()
      expect(within(region).queryByText(/75%/)).toBeNull()
      // The terminal expired outcome and the committed publication are preserved.
      expect(within(region).getByRole('alert'))
        .toHaveTextContent(/the batch expired after its publication was committed/i)
      const counts = within(region).getByRole('list', { name: /publication counts/i })
      expect(within(counts).getByText(/eligible rows/i).parentElement).toHaveTextContent('100')
      expect(within(region).getByText(/publication revision 7/i)).toBeInTheDocument()
      expect(published.result?.published_revision).toBe(7)
      expect(within(region).queryByText(/batch completed/i)).toBeNull()
      // A terminal batch offers no write: no Load, Cancel or Refresh.
      expect(within(region).queryByRole('button', { name: /^load$/i })).toBeNull()
      expect(within(region).queryByRole('button', { name: /^cancel$/i })).toBeNull()
      expect(within(region).queryByRole('button', { name: /refresh status/i })).toBeNull()
    } finally {
      created.dispose()
    }
  })

  it('renders a server FAILED batch with its reviewed failure detail and no write', () => {
    const { controller, spies } = createControllerDouble(snapshot({
      phase: 'idle',
      view: view({
        status: IngestionBatchStatus.FAILED,
        code: 'failed',
        failureSource: 'batch',
        failure: { code: ErrorCode.PROCESSING_FAILED, detail: 'The source could not be parsed.' },
      }),
    }))
    renderProgress(controller)

    const region = screen.getByRole('region', { name: /batch progress/i })
    expect(within(region).getByText(/the server reported this batch as failed/i)).toBeInTheDocument()
    expect(within(region).getByText(/the source could not be parsed/i)).toBeInTheDocument()
    // A server failure is NOT the transport-unknown message and vice versa.
    expect(within(region).queryByText(/the last status is unknown/i)).toBeNull()
    // Nothing rewrites the failed batch: no Cancel is offered and none is sent.
    expect(within(region).queryByRole('button', { name: /^cancel$/i })).toBeNull()
    expect(spies.cancel).not.toHaveBeenCalled()
  })

  it('renders an unknown create acknowledgment without claiming a batch was created', () => {
    const { controller, spies } = createControllerDouble(snapshot({
      phase: 'draft',
      batchId: null,
      view: null,
      uncertain: true,
      observation: {
        active: false,
        signal: 'transport_unknown',
        retries: 0,
        reads: 0,
        stop: null,
        uncertainReadsRemaining: 3,
      },
    }))
    renderProgress(controller, () => ({
      kind: 'current',
      record: {
        version: 1,
        actorId: 'actor-1',
        sessionRevision: 3,
        dashboardId: DASHBOARD_ID,
        known: { batchId: null, memberIds: ['d0', 'd1'], load: null },
        stages: null,
      },
      pending: ['create'],
      uncertain: {
        create: { batchId: null, memberIds: ['d0', 'd1'] },
        load: null,
        clear: null,
        upload: false,
        finalize: false,
        cancel: false,
      },
    }))

    const region = screen.getByRole('region', { name: /batch progress/i })
    expect(within(region).getByText(/could not confirm whether this batch was created/i)).toBeInTheDocument()
    expect(within(region).getByText(/no batch was observed/i)).toBeInTheDocument()
    expect(within(region).queryByText(/the server reported this batch as failed/i)).toBeNull()
    // The write is never replayed by the surface, and nothing may be cancelled.
    expect(within(region).queryByRole('button', { name: /^cancel$/i })).toBeNull()
    expect(within(region).queryByRole('button', { name: /retry/i })).toBeNull()
    expect(spies.cancel).not.toHaveBeenCalled()
  })

  it('keeps the completion and shows a completed cleanup failure separately', () => {
    const { controller } = createControllerDouble(snapshot({
      phase: 'idle',
      view: view({
        status: IngestionBatchStatus.COMPLETED,
        server: { percent: 100, uploaded: 2, prepared: 2, total: 2 },
        result: {
          counts: { source_rows: 10, eligible_rows: 9, excluded_rows: 1, aggregate_rows: 3 },
          published_revision: 2,
          incoming_dates: [],
        },
        cleanup: {
          status: 'failed',
          terminal: true,
          failure: { code: ErrorCode.PROCESSING_FAILED, detail: 'Bucket is locked.' },
          notice: {
            kind: 'cleanup_failed',
            severity: 'warning',
            message: 'Temporary batch files could not be removed yet; cleanup retries automatically.',
          },
        },
      }),
    }))
    renderProgress(controller)

    const region = screen.getByRole('region', { name: /batch progress/i })
    // The publication is still complete...
    expect(within(region).getByText(/batch completed/i)).toBeInTheDocument()
    expect(within(region).getByText(/publication revision 2/i)).toBeInTheDocument()
    // ...and the cleanup failure is its own warning, outside the status line.
    expect(within(region).getByText(/temporary batch files could not be removed/i)).toBeInTheDocument()
    expect(within(region).getByText(/bucket is locked/i)).toBeInTheDocument()
    expect(within(region).queryByText(/the server reported this batch as failed/i)).toBeNull()
  })

  it('renders a repeated warning as a fresh, actionable warning', async () => {
    const user = userEvent.setup()
    const warning = view({
      status: IngestionBatchStatus.AWAITING_CONFIRMATION,
      phase: 'awaiting_confirmation',
      loadEnabled: true,
      load: { generation: 4, warning_revision: 9 },
      notices: [{
        kind: 'overlap_notice',
        severity: 'info',
        message: 'The incoming dates overlap data that is already published.',
      }],
    })
    const { controller, spies } = createControllerDouble(snapshot({ view: warning }))
    renderProgress(controller)

    const region = screen.getByRole('region', { name: /batch progress/i })
    expect(within(region).getByText(/the incoming dates overlap/i)).toBeInTheDocument()
    expect(within(region).getByText(/saved warning revision 9 \(generation 4\)/i)).toBeInTheDocument()

    await user.click(within(region).getByRole('button', { name: /^load$/i }))

    expect(spies.loadObservedWarning).toHaveBeenCalledTimes(1)
    expect(spies.loadObservedWarning).toHaveBeenCalledWith(3)
  })

  it('labels the Level 3 action Append anyway and cancels on Cancel via the server', async () => {
    const user = userEvent.setup()
    const warning = view({
      status: IngestionBatchStatus.AWAITING_CONFIRMATION,
      phase: 'awaiting_confirmation',
      loadEnabled: true,
      load: { generation: 4, warning_revision: 9 },
      notices: [{ kind: 'overlap_warning', severity: 'warning', message: 'Append anyway adds the values.' }],
    })
    const overlap = {
      level: 'key_overlap' as const,
      detected: true,
      confirmationRequired: true,
      loadOwed: true,
      warning: { generation: 4, warningRevision: 9 },
      digest: 'digest-level3',
      incomingDates: ['2026-01-05'],
      overlappingDates: ['2026-01-05'],
      aggregateRows: { incoming: 1, matching: 1, new: 0, identical: 0, perGraph: [] },
      tuple: { generation: 4, warningRevision: 9, reportDigest: 'digest-level3' },
      uncertain: false,
    }
    const { controller, spies } = createControllerDouble(snapshot({ view: warning, overlap }))
    renderProgress(controller)

    const region = screen.getByRole('region', { name: /batch progress/i })
    // Exactly the two warning actions are offered.
    expect(within(region).getByRole('button', { name: /append anyway/i })).toBeInTheDocument()
    expect(within(region).getByRole('button', { name: /cancel upload/i })).toBeInTheDocument()
    await user.click(within(region).getByRole('button', { name: /append anyway/i }))
    expect(spies.loadObservedWarning).toHaveBeenCalledTimes(1)
    // Cancel upload is the server cancel, not a local warning dismissal.
    await user.click(within(region).getByRole('button', { name: /cancel upload/i }))
    expect(spies.cancel).toHaveBeenCalledTimes(1)
    expect(spies.cancel).toHaveBeenCalledWith(3)
  })

  it('offers Append anyway and Cancel upload for a date warning without extra calls', async () => {
    const user = userEvent.setup()
    const warning = view({
      status: IngestionBatchStatus.AWAITING_CONFIRMATION,
      phase: 'awaiting_confirmation',
      loadEnabled: true,
      load: { generation: 4, warning_revision: 9 },
      notices: [{
        kind: 'overlap_date_warning',
        severity: 'warning',
        message:
          'Some dates in this upload already exist in the dashboard. ' +
          'Appending may double-count data for those dates. ' +
          'Append anyway adds the whole batch; Cancel upload stops this upload before publication and writes none of its rows.',
      }],
    })
    const overlap = {
      level: 'date_overlap' as const,
      detected: true,
      confirmationRequired: true,
      loadOwed: true,
      warning: { generation: 4, warningRevision: 9 },
      digest: 'digest-date-warning',
      incomingDates: ['2026-01-05'],
      overlappingDates: ['2026-01-05'],
      aggregateRows: { incoming: 0, matching: 0, new: 0, identical: 0, perGraph: [] },
      tuple: { generation: 4, warningRevision: 9, reportDigest: 'digest-date-warning' },
      uncertain: false,
    }
    const { controller, spies } = createControllerDouble(snapshot({ view: warning, overlap }))
    renderProgress(controller)

    const region = screen.getByRole('region', { name: /batch progress/i })
    expect(within(region).getByText(/Some dates in this upload already exist in the dashboard/i)).toBeInTheDocument()
    expect(within(region).getByText(/Appending may double-count data for those dates/i)).toBeInTheDocument()
    expect(within(region).getByRole('button', { name: /append anyway/i })).toBeInTheDocument()
    expect(within(region).getByRole('button', { name: /cancel upload/i })).toBeInTheDocument()
    expect(within(region).queryByRole('button', { name: /^cancel$/i })).toBeNull()
    expect(within(region).queryByRole('button', { name: /^load$/i })).toBeNull()

    await user.click(within(region).getByRole('button', { name: /append anyway/i }))
    expect(spies.loadObservedWarning).toHaveBeenCalledTimes(1)
    expect(spies.loadObservedWarning).toHaveBeenCalledWith(3)
    await user.click(within(region).getByRole('button', { name: /cancel upload/i }))
    expect(spies.cancel).toHaveBeenCalledTimes(1)
    expect(spies.cancel).toHaveBeenCalledWith(3)
  })
})

// ---------------------------------------------------------------------------
// Action parity: exactly the controller's own enabling state.
// ---------------------------------------------------------------------------

describe('offered actions', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('offers refresh for any observable batch and Cancel only while Stop is enabled', async () => {
    const user = userEvent.setup()
    const { controller, spies } = createControllerDouble(snapshot({
      sessionRevision: 11,
      view: view({ status: IngestionBatchStatus.PREPARING, stopEnabled: true }),
    }))
    renderProgress(controller)

    await user.click(screen.getByRole('button', { name: /refresh status/i }))
    await user.click(screen.getByRole('button', { name: /^cancel$/i }))

    expect(spies.refreshStatus).toHaveBeenCalledWith(11)
    expect(spies.cancel).toHaveBeenCalledWith(11)
  })

  it('offers no write for a terminal batch', () => {
    const { controller } = createControllerDouble(snapshot({
      phase: 'idle',
      view: view({ status: IngestionBatchStatus.CANCELLED, code: 'cancelled' }),
    }))
    renderProgress(controller)

    const region = screen.getByRole('region', { name: /batch progress/i })
    expect(within(region).queryByRole('button', { name: /refresh status/i })).toBeNull()
    expect(within(region).queryByRole('button', { name: /^cancel$/i })).toBeNull()
    expect(within(region).queryByRole('button', { name: /^load$/i })).toBeNull()
  })

  it('renders a revoked lane as a pause, without a retry', () => {
    const { controller } = createControllerDouble(snapshot({
      phase: 'revoked',
      revoked: true,
      readReconciliationAvailable: false,
      observation: {
        active: false,
        signal: null,
        retries: 0,
        reads: 0,
        stop: 'revoked',
        uncertainReadsRemaining: 0,
      },
    }))
    renderProgress(controller)

    const region = screen.getByRole('region', { name: /batch progress/i })
    expect(within(region).getByText(/session changed/i)).toBeInTheDocument()
    expect(within(region).queryByRole('button', {
      name: /refresh status|^cancel$|^load$|append anyway|retry/i,
    })).toBeNull()
  })
})

// ---------------------------------------------------------------------------
// Read-only recovery of an unconfirmed write.
//
// The region offers exactly one read-only action while a dispatched write is
// unresolved, and only when the controller's own derived availability says a
// reconciliation read may dispatch. It never offers Load, Cancel or a replay,
// and it explains why no reconciliation is available when one is not.
// ---------------------------------------------------------------------------

/** An owned batch whose finalize was dispatched without a proven answer. */
function uncertainOwned(overrides: Partial<ManagedBatchSnapshot> = {}): ManagedBatchSnapshot {
  return snapshot({
    phase: 'finalizing',
    uncertain: true,
    readReconciliationAvailable: true,
    observation: {
      active: false,
      signal: 'transport_unknown',
      retries: 0,
      reads: 1,
      stop: null,
      uncertainReadsRemaining: 3,
    },
    view: view({ status: IngestionBatchStatus.QUEUED, phase: 'queued', stopEnabled: true }),
    ...overrides,
  })
}

const UNKNOWN_CREATE_INTENT: BatchWriteIntentResolution = {
  kind: 'current',
  record: {
    version: 1,
    actorId: 'actor-1',
    sessionRevision: 3,
    dashboardId: DASHBOARD_ID,
    known: { batchId: null, memberIds: ['d0', 'd1'], load: null },
    stages: null,
  },
  pending: ['create'],
  uncertain: {
    create: { batchId: null, memberIds: ['d0', 'd1'] },
    load: null,
    clear: null,
    upload: false,
    finalize: false,
    cancel: false,
  },
}

describe('read-only recovery of an unconfirmed write', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('offers an actionable Refresh status for an owned uncertain batch with a known id and read budget', async () => {
    const user = userEvent.setup()
    const { controller, spies } = createControllerDouble(uncertainOwned({ sessionRevision: 12 }))
    renderProgress(controller)

    const region = screen.getByRole('region', { name: /batch progress/i })
    expect(within(region).getByText(/its outcome is unknown/i)).toBeInTheDocument()
    expect(within(region).getByText(/refresh to read the server/i)).toBeInTheDocument()

    const refresh = within(region).getByRole('button', { name: /refresh status/i })
    expect(refresh).toBeEnabled()
    await user.click(refresh)

    // The click is the controller's existing read-only command, never a replay.
    expect(spies.refreshStatus).toHaveBeenCalledTimes(1)
    expect(spies.refreshStatus).toHaveBeenCalledWith(12)
    expect(spies.cancel).not.toHaveBeenCalled()
    expect(spies.loadObservedWarning).not.toHaveBeenCalled()
  })

  it('offers no write beside the recovery action while the write is unresolved', () => {
    // Even a view whose own flags would enable Stop or Load offers neither: the
    // unresolved write is the leading freeze.
    const { controller } = createControllerDouble(uncertainOwned({
      view: view({
        status: IngestionBatchStatus.AWAITING_CONFIRMATION,
        phase: 'awaiting_confirmation',
        stopEnabled: true,
        loadEnabled: true,
        load: { generation: 1, warning_revision: 2 },
      }),
    }))
    renderProgress(controller)

    const region = screen.getByRole('region', { name: /batch progress/i })
    expect(within(region).getByRole('button', { name: /refresh status/i })).toBeInTheDocument()
    expect(within(region).queryByRole('button', { name: /^load$/i })).toBeNull()
    expect(within(region).queryByRole('button', { name: /^cancel$/i })).toBeNull()
    expect(within(region).queryByRole('button', { name: /retry|start/i })).toBeNull()
  })

  it('offers no load or cancel beside an uncertain batch without its own view', () => {
    const { controller } = createControllerDouble(uncertainOwned({ view: null }))
    renderProgress(controller)

    const region = screen.getByRole('region', { name: /batch progress/i })
    expect(within(region).getByRole('button', { name: /refresh status/i })).toBeInTheDocument()
    expect(within(region).queryByRole('button', { name: /^load$/i })).toBeNull()
    expect(within(region).queryByRole('button', { name: /^cancel$/i })).toBeNull()
  })

  it('explains an unknown create without a batch id instead of offering a read', () => {
    const { controller, spies } = createControllerDouble(snapshot({
      phase: 'draft',
      batchId: null,
      view: null,
      uncertain: true,
      readReconciliationAvailable: false,
      observation: {
        active: false,
        signal: 'transport_unknown',
        retries: 0,
        reads: 0,
        stop: null,
        uncertainReadsRemaining: 3,
      },
    }))
    renderProgress(controller, () => UNKNOWN_CREATE_INTENT)

    const region = screen.getByRole('region', { name: /batch progress/i })
    expect(within(region).getByText(/could not confirm whether this batch was created/i)).toBeInTheDocument()
    // No id names a batch to read: the surface says so and offers no read.
    expect(within(region).getByText(/no batch was observed/i)).toBeInTheDocument()
    expect(within(region).queryByRole('button', { name: /refresh status/i })).toBeNull()
    expect(within(region).queryByRole('button', {
      name: /refresh status|^cancel$|^load$|append anyway|retry|start/i,
    })).toBeNull()
    expect(spies.refreshStatus).not.toHaveBeenCalled()
  })

  it('explains an owned uncertain batch with no read budget left instead of offering a read', () => {
    const { controller, spies } = createControllerDouble(uncertainOwned({
      readReconciliationAvailable: false,
      observation: {
        active: false,
        signal: 'transport_unknown',
        retries: 0,
        reads: 4,
        stop: 'budget',
        uncertainReadsRemaining: 0,
      },
    }))
    renderProgress(controller)

    const region = screen.getByRole('region', { name: /batch progress/i })
    expect(within(region).getByText(/its outcome is unknown/i)).toBeInTheDocument()
    expect(within(region).getByText(/no status read can reconcile it right now/i)).toBeInTheDocument()
    expect(within(region).queryByRole('button', { name: /refresh status/i })).toBeNull()
    expect(within(region).queryByRole('button', { name: /^load$/i })).toBeNull()
    expect(within(region).queryByRole('button', { name: /^cancel$/i })).toBeNull()
    expect(spies.refreshStatus).not.toHaveBeenCalled()
  })

  it.each([
    ['revoked', { phase: 'revoked' as const, revoked: true }],
    ['disposed', { phase: 'disposed' as const, disposed: true }],
    ['hidden', { visible: false }],
    ['terminal', { view: view({ status: IngestionBatchStatus.COMPLETED, server: { percent: 100, uploaded: 2, prepared: 2, total: 2 } }) }],
  ])('offers no recovery read for a %s lane', (_label, overrides) => {
    // The double states the controller's coherence: a lane that cannot read
    // publishes `readReconciliationAvailable: false`.
    const { controller, spies } = createControllerDouble(uncertainOwned({
      readReconciliationAvailable: false,
      ...overrides,
    }))
    renderProgress(controller)

    const region = screen.getByRole('region', { name: /batch progress/i })
    expect(within(region).queryByRole('button', { name: /refresh status/i })).toBeNull()
    expect(within(region).queryByRole('button', { name: /^load$/i })).toBeNull()
    expect(within(region).queryByRole('button', { name: /^cancel$/i })).toBeNull()
    expect(spies.refreshStatus).not.toHaveBeenCalled()
  })

  it('renders the unknown-write warning while the write is still unresolved', () => {
    const { controller } = createControllerDouble(uncertainOwned())
    renderProgress(controller)

    const region = screen.getByRole('region', { name: /batch progress/i })
    expect(within(region).getByText(/its outcome is unknown/i)).toBeInTheDocument()
    // The controller's own `uncertain` is what disables Reset upstream; here the
    // region proves the same flag still draws the warning.
    expect(controller.getSnapshot().uncertain).toBe(true)
  })

  it('drops the unknown-write warning once the controller settles the finalize', () => {
    // The settled snapshot the controller publishes after an accepted read that
    // proved worker processing: uncertain false, no read left to offer.
    const { controller } = createControllerDouble(snapshot({
      phase: 'observing',
      uncertain: false,
      readReconciliationAvailable: false,
      view: view({
        status: IngestionBatchStatus.PREPARING,
        phase: 'preparing',
        server: { percent: 49, uploaded: 1, prepared: 0, total: 1 },
      }),
      observation: {
        active: true,
        signal: 'healthy',
        retries: 0,
        reads: 1,
        stop: null,
        uncertainReadsRemaining: 2,
      },
    }))
    renderProgress(controller)

    const region = screen.getByRole('region', { name: /batch progress/i })
    expect(within(region).queryByText(/its outcome is unknown/i)).toBeNull()
    expect(within(region).queryByRole('button', { name: /refresh status/i })).toBeNull()
  })
})

// ---------------------------------------------------------------------------
// Integration: the REAL controller publishes what the region renders.
// ---------------------------------------------------------------------------

function realStatus(overrides: Partial<BatchStatus> = {}): BatchStatus {
  return {
    id: BATCH_ID,
    dashboard_id: DASHBOARD_ID,
    generation: 1,
    status: IngestionBatchStatus.PREPARING,
    members: [
      { id: 'm-0', ordinal: 0, filename: 'a.csv', extension: FileExtensionEnum.CSV, status: IngestionMemberStatus.UPLOADED, counts: null, error: null },
      { id: 'm-1', ordinal: 1, filename: 'b.csv', extension: FileExtensionEnum.CSV, status: IngestionMemberStatus.UPLOADED, counts: null, error: null },
    ],
    uploaded_members: 2,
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

// ---------------------------------------------------------------------------
// Blank numeric cells: the preparation notice task 126 adds.
//
// The typed member diagnostics are the wire contract task 125 serves (optional
// per member). The region renders one non-blocking data-quality warning per
// affected member from the SAME published notices a programmatic caller reads,
// and an older response without the field renders exactly as before.
// ---------------------------------------------------------------------------

/**
 * Member diagnostics as the API serves them: bounded header labels and
 * one-based record ordinals only, never a cell value.
 */
function memberDiagnostics(overrides: Partial<BlankNumericCellDiagnostics> = {}): BlankNumericCellDiagnostics {
  return {
    affected_rows: 2,
    blank_cells: 3,
    columns: [
      { header: 'RtgPerSum', count: 2 },
      { header: 'Duration Sec', count: 1 },
    ],
    samples: [
      { record_ordinal: 4, columns: ['RtgPerSum'] },
      { record_ordinal: 9, columns: ['RtgPerSum', 'Duration Sec'] },
    ],
    details_truncated: false,
    ...overrides,
  }
}

/** A member status fixture carrying the optional diagnostics. */
function memberWithDiagnostics(
  diagnostics: BlankNumericCellDiagnostics | null | undefined,
  overrides: Partial<BatchMemberStatus> = {},
): BatchMemberStatus {
  return {
    id: 'm-0',
    ordinal: 0,
    filename: 'theiss-part-8.csv',
    extension: FileExtensionEnum.CSV,
    status: IngestionMemberStatus.PREPARED,
    counts: { source_rows: 10, eligible_rows: 9, excluded_rows: 1, aggregate_rows: 4 },
    error: null,
    ...(diagnostics === undefined ? {} : { blank_numeric_cells: diagnostics }),
    ...overrides,
  }
}

/** A status whose single member carries the diagnostics under test. */
function diagnosedStatus(
  diagnostics: BlankNumericCellDiagnostics | null | undefined,
  overrides: Partial<BatchStatus> = {},
): BatchStatus {
  return realStatus({
    status: IngestionBatchStatus.PREPARING,
    members: [memberWithDiagnostics(diagnostics)],
    uploaded_members: 1,
    prepared_members: 1,
    progress: 50,
    ...overrides,
  })
}

/** Project one status through the REAL projection the controller publishes. */
function projected(status: BatchStatus): BatchViewSuccess {
  const resolved = resolveBatchView({ dashboardId: DASHBOARD_ID, now: () => 1_000, batch: status })
  if (resolved.ok !== true) throw new Error(`expected a projected view, got ${resolved.reason}`)
  return resolved
}

/** A lane whose observed view is the real projection of `status`. */
function laneFor(status: BatchStatus): ManagedBatchSnapshot {
  return snapshot({ phase: 'observing', view: projected(status) })
}

describe('blank numeric cell notice', { timeout: SUITE_TIMEOUT_MS }, () => {
  it('renders one non-blocking data-quality warning with the exact counts, bounded details and truncation', () => {
    const truncated = memberDiagnostics({
      affected_rows: 120,
      blank_cells: 260,
      columns: [
        { header: 'RtgPerSum', count: 110 },
        { header: 'Duration Sec', count: 90 },
      ],
      samples: [{ record_ordinal: 5, columns: ['RtgPerSum', 'Duration Sec'] }],
      details_truncated: true,
    })
    const { controller } = createControllerDouble(laneFor(diagnosedStatus(truncated)))
    renderProgress(controller)

    const region = screen.getByRole('region', { name: /batch progress/i })
    const notice = within(region).getByRole('alert', { name: /blank numeric cells/i })

    // The text names a data-quality warning (not a failure) and that the
    // import continued, with blanks counted as missing observations.
    expect(notice).toHaveTextContent(/data-quality warning/i)
    expect(notice).toHaveTextContent(/the import continued/i)
    expect(notice).toHaveTextContent(/missing observations, not zero/i)
    expect(notice).toHaveTextContent(/theiss-part-8\.csv/i)
    // The exact totals are shown even though the details were truncated.
    expect(notice).toHaveTextContent('120')
    expect(notice).toHaveTextContent(/records/)
    expect(notice).toHaveTextContent('260')
    // Bounded details: the headers that were sent and the record ordinals.
    expect(notice).toHaveTextContent('RtgPerSum')
    expect(notice).toHaveTextContent('Duration Sec')
    expect(within(notice).getByText(/record 5/i)).toBeInTheDocument()
    // The truncation indicator is explicit.
    expect(within(notice).getByText(/more columns or records are not shown/i)).toBeInTheDocument()

    // It is non-blocking: the batch is still preparing and its controls work.
    expect(within(region).getByText('Server: preparing')).toBeInTheDocument()
    expect(within(region).getByRole('button', { name: /refresh status/i })).toBeEnabled()
    expect(within(region).getByRole('button', { name: /^cancel$/i })).toBeEnabled()
    expect(within(region).queryByText(/the server reported this batch as failed/i)).toBeNull()
  })

  it('shows no notice and no truncation indicator when the field is absent or explicitly null', () => {
    for (const diagnostics of [undefined, null]) {
      const { controller } = createControllerDouble(laneFor(diagnosedStatus(diagnostics)))
      const rendered = renderProgress(controller)

      const region = screen.getByRole('region', { name: /batch progress/i })
      expect(within(region).queryByText(/blank numeric cells/i)).toBeNull()
      expect(within(region).queryByRole('alert')).toBeNull()
      // The rest of the surface is unchanged.
      expect(within(region).getByText('Server: preparing')).toBeInTheDocument()
      rendered.unmount()
    }
  })

  it('renders labels and ordinals only, never a raw cell value or a local path', () => {
    // The producer serves header labels and record numbers, never a cell. This
    // fixture is deliberately hostile: the bounded labels are long and contain
    // separators a path would use, so a leak of either must be visible.
    const hostile = memberDiagnostics({
      columns: [
        { header: 'C:\\uploads\\theiss-part-8.csv\\RtgPerSum', count: 2 },
        { header: `${'Tg'.repeat(200)}`, count: 1 },
      ],
      samples: [{ record_ordinal: 1_234_567, columns: ['C:\\uploads\\theiss-part-8.csv\\RtgPerSum'] }],
    })
    const { controller } = createControllerDouble(laneFor(diagnosedStatus(hostile)))
    renderProgress(controller)

    const region = screen.getByRole('region', { name: /batch progress/i })
    const notice = within(region).getByRole('alert', { name: /blank numeric cells/i })
    // The server's own bounded label is what is echoed; it is not re-cut here.
    expect(notice).toHaveTextContent('C:\\uploads\\theiss-part-8.csv\\RtgPerSum')
    // A label longer than the bound is shortened, not rendered whole...
    expect(notice.textContent ?? '').not.toContain('Tg'.repeat(200))
    expect(notice.textContent ?? '').toContain('\u2026')
    // ...and the record is named by its ordinal alone, never by a location.
    expect(within(notice).getByText(/record 1234567/i)).toBeInTheDocument()
    // Nothing in the notice claims to show a cell value; the only file text it
    // carries is the member's own display basename, already on screen.
    expect(notice.textContent ?? '').not.toMatch(/cell value|raw value/i)
  })

  it('renders an older response without diagnostics or coverage with its progress and controls intact', async () => {
    const user = userEvent.setup()
    // The pre-125 wire shape: no `blank_numeric_cells` on the member at all.
    // One of the two members is still unprepared, so this legacy response keeps
    // its authoritative server progress instead of the all-prepared
    // finalization presentation; the case is about the absent diagnostics.
    const legacy = realStatus({
      members: [
        {
          id: 'm-0',
          ordinal: 0,
          filename: 'a.csv',
          extension: FileExtensionEnum.CSV,
          status: IngestionMemberStatus.PREPARED,
          counts: { source_rows: 10, eligible_rows: 9, excluded_rows: 1, aggregate_rows: 4 },
          error: null,
        },
        {
          id: 'm-1',
          ordinal: 1,
          filename: 'b.csv',
          extension: FileExtensionEnum.CSV,
          status: IngestionMemberStatus.UPLOADED,
          counts: null,
          error: null,
        },
      ],
      uploaded_members: 2,
      prepared_members: 1,
      progress: 50,
    })
    const { controller, spies } = createControllerDouble(
      snapshot({ phase: 'observing', view: projected(legacy) }),
    )
    renderProgress(controller)

    const region = screen.getByRole('region', { name: /batch progress/i })
    // No local ledger and no server ratio bar are fabricated for this lane.
    expect(within(region).getByText('Server: preparing')).toBeInTheDocument()
    expect(within(region).getByText(/2 of 2 files transferred to the server/i)).toBeInTheDocument()
    expect(within(region).queryByRole('progressbar', { name: /server progress/i })).toBeNull()
    expect(within(region).queryByRole('progressbar', { name: /transfer progress/i })).toBeNull()
    expect(within(region).getByText('a.csv')).toBeInTheDocument()
    expect(within(region).queryByText(/blank numeric cells/i)).toBeNull()

    // The lifecycle controls still dispatch their own controller command.
    await user.click(within(region).getByRole('button', { name: /refresh status/i }))
    await user.click(within(region).getByRole('button', { name: /^cancel$/i }))
    expect(spies.refreshStatus).toHaveBeenCalledTimes(1)
    expect(spies.cancel).toHaveBeenCalledTimes(1)
  })

  it('publishes one blank-cell notice through the real controller for a diagnosed status and none for a legacy one', async () => {
    beginAuthenticatedSession(undefined)
    const { createManagedBatchController } = await import('../model/useManagedBatchController')
    // A one-member composition so the emulated upload inventory echoes the same
    // member count and name the client declared, exactly like the backend.
    const lanes: ReadonlyArray<{ label: string, status: BatchStatus, diagnosed: boolean }> = [
      {
        label: 'legacy',
        status: realStatus({
          members: [{ ...realStatus().members[0], filename: 'a.csv' }],
          uploaded_members: 1,
          prepared_members: 0,
          progress: 50,
        }),
        diagnosed: false,
      },
      { label: 'diagnosed', status: diagnosedStatus(memberDiagnostics(), {
        members: [memberWithDiagnostics(memberDiagnostics(), { filename: 'a.csv' })],
      }), diagnosed: true },
    ]
    for (const lane of lanes) {
      const memory = new Map<string, string>()
      const api: ManagedBatchApiPort = {
        create: () => Promise.resolve(lane.status),
        uploadMember: () => Promise.resolve(lane.status),
        finalize: () => Promise.resolve(lane.status),
        getStatus: () => Promise.resolve(lane.status),
        load: () => Promise.resolve(lane.status),
        cancel: () => Promise.resolve(lane.status),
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
      const created = createManagedBatchController({
        api,
        storage: {
          getItem: (key) => memory.get(key) ?? null,
          setItem: (key, value) => { memory.set(key, value) },
          removeItem: (key) => { memory.delete(key) },
        },
        identity: () => ({
          actorId: 'actor-1',
          dashboardId: DASHBOARD_ID,
          sessionRevision: getAuthenticatedSessionAuthority().revision,
        }),
        clock: () => 1_000,
      })
      if (created.ok !== true) throw new Error('expected an owned lane')
      created.applyCapability({ status: 'ready', policy: POLICY })
      try {
        created.setFiles([new File(['a'], 'a.csv')])
        const started = await created.start(getAuthenticatedSessionAuthority().revision)
        if (started.ok !== true) throw new Error(`expected a started batch: ${JSON.stringify(started)}`)
        const published: BatchViewResult | null = created.getSnapshot().view
        if (published?.ok !== true) throw new Error('expected a published view')
        // An admission publishes the create's own status under its owner lane.
        // The published view is the Agent-First parity anchor: it, not the
        // component, decides whether a blank-cell notice exists.
        expect(
          published.notices.filter((entry) => entry.kind === 'blank_cells'),
          `${lane.label} blank-cell notices in the published view`,
        ).toHaveLength(lane.diagnosed ? 1 : 0)

        const rendered = render(<BatchProgress controller={created} />)
        const region = screen.getByRole('region', { name: /batch progress/i })
        // The real lane's byte ledger reports the single member's bytes complete,
        // so one measured local indicator is rendered and no server ratio is.
        expect(within(region).getByRole('progressbar', { name: /transfer progress/i }))
          .toHaveAttribute('aria-valuenow', '100')
        expect(within(region).getByText('Local transfer progress 100%')).toBeInTheDocument()
        expect(within(region).queryByRole('progressbar', { name: /server progress/i })).toBeNull()
        expect(within(region).queryByText(/server 50%/)).toBeNull()
        expect(within(region).getByText(/1 of 1 files transferred to the server/i)).toBeInTheDocument()
        rendered.unmount()
      } finally {
        created.dispose()
      }
    }
  })
})

describe('real controller snapshot', { timeout: SUITE_TIMEOUT_MS }, () => {
  beforeEach(() => {
    beginAuthenticatedSession(undefined)
  })

  it('renders byte 100 during a real PREPARING read as an unfinished batch', async () => {
    const { createManagedBatchController } = await import('../model/useManagedBatchController')
    const memory = new Map<string, string>()
    const api: ManagedBatchApiPort = {
      create: () => Promise.resolve(realStatus({ status: IngestionBatchStatus.ADMITTING })),
      uploadMember: () => Promise.resolve(realStatus({ status: IngestionBatchStatus.ADMITTING })),
      finalize: () => Promise.resolve(realStatus()),
      getStatus: () => Promise.resolve(realStatus()),
      load: () => Promise.resolve(realStatus()),
      cancel: () => Promise.resolve(realStatus({ status: IngestionBatchStatus.CANCELLED })),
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
    const created = createManagedBatchController({
      api,
      storage: {
        getItem: (key) => memory.get(key) ?? null,
        setItem: (key, value) => { memory.set(key, value) },
        removeItem: (key) => { memory.delete(key) },
      },
      identity: () => ({
        actorId: 'actor-1',
        dashboardId: DASHBOARD_ID,
        sessionRevision: getAuthenticatedSessionAuthority().revision,
      }),
      clock: () => 1_000,
    })
    if (created.ok !== true) throw new Error('expected an owned lane')
    created.applyCapability({ status: 'ready', policy: POLICY })

    created.setFiles([new File(['a'], 'a.csv'), new File(['b'], 'b.csv')])
    await created.start(getAuthenticatedSessionAuthority().revision)
    const published: BatchViewResult | null = created.getSnapshot().view
    // The real published view at byte 100: the server is still preparing.
    expect(published?.ok).toBe(true)
    if (published?.ok !== true) throw new Error('expected a published view')

    render(<BatchProgress controller={created} />)

    const region = screen.getByRole('region', { name: /batch progress/i })
    expect(within(region).getByText('Local transfer progress 100%')).toBeInTheDocument()
    expect(within(region).getByRole('progressbar', { name: /transfer progress/i }))
      .toHaveAttribute('aria-valuenow', '100')
    expect(within(region).queryByRole('progressbar', { name: /server progress/i })).toBeNull()
    expect(within(region).getByText('Server: preparing')).toBeInTheDocument()
    expect(within(region).queryByText(/batch completed/i)).toBeNull()
    created.dispose()
  })
})
