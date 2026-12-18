/**
 * Shared managed Import Monitor contract (task 474).
 *
 * One accessible monitor surface over the 473 typed projection: a single
 * semantic files table from selection through outcome, the responsive stage
 * timeline, summary, measured performance comparison, confirmed data quality,
 * separate user wait, and allowlist-only copyable diagnostics. These cases
 * exercise the public `BatchProgress` seam with real `resolveBatchView`
 * projections and a controller double so the rendered values come from the
 * production projection, never a test-side copy.
 */

import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import {
  ErrorCode,
  FileExtensionEnum,
  IngestionBatchStatus,
  IngestionCleanupStatus,
  IngestionMemberStatus,
} from '../../../shared/types/enums'
import type {
  BatchMemberStatus,
  BatchStatus,
  BlankNumericCellDiagnostics,
} from '../../../shared/types/ingestionBatch.types'
import {
  resolveBatchView,
  type BatchDraftMember,
  type BatchViewSuccess,
  type ManagedBatchUploadPolicy,
} from '../model/managedBatchState'
import type {
  ManagedBatchCommandResult,
  ManagedBatchController,
  ManagedBatchSnapshot,
} from '../model/useManagedBatchController'
import { BatchProgress } from '../ui/BatchProgress'

const DASHBOARD_ID = 'dash-1'
const BATCH_ID = 'batch-1'
const AT = '2026-01-01T00:00:20.000Z'
const SERVER_TIME = '2026-01-01T00:00:20.000Z'

const POLICY: ManagedBatchUploadPolicy = Object.freeze({
  maxMembers: 5,
  maxMemberCompressedBytes: 10 * 1024 * 1024,
  maxTotalCompressedBytes: 40 * 1024 * 1024,
  acceptedExtensions: [FileExtensionEnum.CSV, FileExtensionEnum.CSV_GZ],
  admissionTimeoutMs: 120_000,
})

function draftMember(ordinal: number, filename: string, size = 100): BatchDraftMember {
  return {
    id: `draft:${DASHBOARD_ID}:${ordinal}:${filename}`,
    ordinal,
    file: new File([new Uint8Array(size)], filename, { type: 'text/csv' }),
    filename,
    extension: filename.endsWith('.gz') ? FileExtensionEnum.CSV_GZ : FileExtensionEnum.CSV,
  }
}

function memberStatus(overrides: Partial<BatchMemberStatus> = {}): BatchMemberStatus {
  return {
    id: 'm-0',
    ordinal: 0,
    filename: 'a.csv',
    extension: FileExtensionEnum.CSV,
    status: IngestionMemberStatus.UPLOADED,
    counts: null,
    error: null,
    compressed_bytes: null,
    ...overrides,
  }
}

function status(overrides: Partial<BatchStatus> = {}): BatchStatus {
  return {
    id: BATCH_ID,
    dashboard_id: DASHBOARD_ID,
    generation: 1,
    status: IngestionBatchStatus.PREPARING,
    members: [memberStatus()],
    uploaded_members: 1,
    prepared_members: 0,
    progress: 50,
    warning_revision: null,
    incoming_dates: [],
    cleanup_status: IngestionCleanupStatus.PENDING,
    cleanup_error: null,
    error: null,
    result: null,
    server_time: SERVER_TIME,
    delivery_uncertain: null,
    ...overrides,
  }
}

function project(
  batch: BatchStatus,
  options: { transferPercent?: number; nowMs?: number } = {},
): BatchViewSuccess {
  const result = resolveBatchView({
    dashboardId: DASHBOARD_ID,
    now: () => options.nowMs ?? Date.parse(AT),
    batch,
    ...(options.transferPercent === undefined ? {} : { transfer: { percent: options.transferPercent } }),
  })
  if (result.ok !== true) throw new Error(`expected a projected view, got ${result.reason}`)
  return result
}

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
    readReconciliationAvailable: true,
    overlap: null,
    capability: { status: 'ready', policy: POLICY, failure: null },
    disposed: false,
    revoked: false,
    ...overrides,
  }
}

function controllerFor(initial: ManagedBatchSnapshot) {
  const current = initial
  const record = () => vi.fn((..._args: unknown[]) => {
    void _args
    return { ok: true as const, draft: [] }
  })
  const asyncCommand = (name: string) => vi.fn((): Promise<ManagedBatchCommandResult> => {
    void name
    return Promise.resolve({ ok: true, draft: [] })
  })
  const spies = {
    removeDraftMember: record(),
    reorderDraftMembers: record(),
    cancel: asyncCommand('cancel'),
    loadObservedWarning: asyncCommand('loadObservedWarning'),
    refreshStatus: asyncCommand('refreshStatus'),
  }
  const controller: ManagedBatchController = {
    observeKnownBatch: asyncCommand('observeKnownBatch'),
    setVisible: () => undefined,
    focus: () => undefined,
    abortObservation: () => undefined,
    beginUncertainWrite: () => false,
    afterUncertainWrite: () => false,
    uncertainReadsRemaining: () => 0,
    loadObservedWarning: spies.loadObservedWarning,
    cancel: spies.cancel,
    clearData: asyncCommand('clearData'),
    statusKey: () => null,
    applyCapability: () => undefined,
    getSnapshot: () => current,
    subscribe: () => () => undefined,
    setFiles: record(),
    removeDraftMember: spies.removeDraftMember,
    reorderDraftMembers: spies.reorderDraftMembers,
    start: asyncCommand('start'),
    refreshStatus: spies.refreshStatus,
    dispose: () => undefined,
  }
  return { controller, spies }
}

function renderMonitor(
  initial: ManagedBatchSnapshot,
  now: () => number = () => Date.parse(AT),
) {
  const { controller, spies } = controllerFor(initial)
  const rendered = render(<BatchProgress controller={controller} now={now} />)
  return { ...rendered, controller, spies }
}

function metricValue(metrics: HTMLElement, label: string): string {
  const term = within(metrics).getByText(label)
  const definition = term.nextElementSibling
  if (definition === null) return ''
  return definition.firstElementChild?.textContent ?? definition.textContent ?? ''
}

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('shared Import Monitor surface', { timeout: 10_000 }, () => {
  it('renders one semantic files table for duplicate basenames by ordinal with local actions', async () => {
    const user = userEvent.setup()
    const first = draftMember(0, 'part.csv', 120)
    const second = draftMember(1, 'part.csv', 240)
    const { spies } = renderMonitor(snapshot({
      phase: 'draft',
      batchId: null,
      draft: [first, second],
      view: null,
    }))

    const region = screen.getByRole('region', { name: /import monitor/i })
    expect(region).toBeInTheDocument()
    expect(screen.queryByRole('list', { name: /selected files/i })).toBeNull()
    expect(screen.getAllByRole('table')).toHaveLength(1)

    const table = screen.getByRole('table', { name: /import files/i })
    const rows = within(table).getAllByRole('row')
    expect(rows).toHaveLength(3)
    expect(within(rows[1]).getByText('part.csv')).toBeInTheDocument()
    expect(within(rows[2]).getByText('part.csv')).toBeInTheDocument()
    expect(rows[1]).toHaveTextContent('1')
    expect(rows[2]).toHaveTextContent('2')
    expect(rows[1]).toHaveTextContent('120 bytes')
    expect(rows[2]).toHaveTextContent('240 bytes')
    // Stored bytes are unobserved for a local-only draft: unavailable, never 0.
    expect(rows[1]).toHaveTextContent('\u2014')
    expect(rows[1]).not.toHaveTextContent(/\b0 bytes\b/)

    await user.click(within(rows[2]).getByRole('button', { name: /remove file 2: part\.csv/i }))
    expect(spies.removeDraftMember).toHaveBeenCalledWith(second.id)
    await user.click(within(rows[1]).getByRole('button', { name: /move file 1 down/i }))
    expect(spies.reorderDraftMembers).toHaveBeenCalledWith(0, 1)
  })

  it('shows selected and observed stored bytes distinctly with a complete-only stored total', () => {
    const firstDraft = draftMember(0, 'a.csv', 120)
    const secondDraft = draftMember(1, 'b.csv', 240)
    const partial = project(status({
      status: IngestionBatchStatus.PREPARING,
      members: [
        memberStatus({ id: 'm-0', ordinal: 0, filename: 'a.csv', compressed_bytes: 100 }),
        memberStatus({ id: 'm-1', ordinal: 1, filename: 'b.csv', compressed_bytes: null }),
      ],
      uploaded_members: 2,
    }))
    const first = renderMonitor(snapshot({ draft: [firstDraft, secondDraft], view: partial }))
    const metrics = screen.getByLabelText('Import summary metrics')
    expect(metricValue(metrics, 'Selected size')).toBe('360 bytes')
    expect(metricValue(metrics, 'Stored size')).toBe('\u2014')
    const table = screen.getByRole('table', { name: /import files/i })
    const rows = within(table).getAllByRole('row')
    expect(rows[1]).toHaveTextContent('100 bytes')
    expect(rows[2]).toHaveTextContent('\u2014')
    expect(table).not.toHaveTextContent(/\b0 bytes\b/)
    first.unmount()

    const complete = project(status({
      status: IngestionBatchStatus.PREPARING,
      members: [
        memberStatus({ id: 'm-0', ordinal: 0, filename: 'a.csv', compressed_bytes: 100 }),
        memberStatus({ id: 'm-1', ordinal: 1, filename: 'b.csv', compressed_bytes: 200 }),
      ],
      uploaded_members: 2,
    }))
    renderMonitor(snapshot({ draft: [firstDraft, secondDraft], view: complete }))
    const completeMetrics = screen.getByLabelText('Import summary metrics')
    expect(metricValue(completeMetrics, 'Selected size')).toBe('360 bytes')
    expect(metricValue(completeMetrics, 'Stored size')).toBe('300 bytes')
  })

  it('keeps the Import summary metrics definition list structurally valid with labels, values and notes', () => {
    renderMonitor(snapshot({
      phase: 'draft',
      batchId: null,
      draft: [draftMember(0, 'a.csv', 120)],
      view: null,
    }))

    const metrics = screen.getByLabelText('Import summary metrics')
    expect(metrics.tagName).toBe('DL')
    const groups = Array.from(metrics.children)
    expect(groups).toHaveLength(5)
    for (const group of groups) {
      expect(group.tagName).toBe('DIV')
      expect(Array.from(group.children).map((child) => child.tagName)).toEqual(['DT', 'DD'])
    }

    const labels = ['Files selected', 'Selected size', 'Stored size', 'Elapsed', 'Attempts recorded']
    for (const label of labels) {
      const term = within(metrics).getByText(label)
      expect(term.tagName).toBe('DT')
      const definition = term.nextElementSibling
      expect(definition?.tagName).toBe('DD')
      expect(metricValue(metrics, label)).not.toBe('')
    }
    expect(metricValue(metrics, 'Selected size')).toBe('120 bytes')
    const selectedDefinition = within(metrics).getByText('Selected size').nextElementSibling
    expect(selectedDefinition).toHaveTextContent('All selected files observed')
    expect(metrics).toHaveTextContent('Local selection')
  })

  it('makes the files table scroll container a labelled keyboard-focusable region with a visible focus ring', () => {
    renderMonitor(snapshot({ phase: 'draft', batchId: null, draft: [], view: null }))

    const scroll = screen.getByRole('region', { name: 'Import files table scroll area' })
    expect(scroll).toBe(screen.getByTestId('import-files-scroll'))
    expect(scroll).toHaveAttribute('tabindex', '0')
    scroll.focus()
    expect(scroll).toHaveFocus()

    const table = within(scroll).getByRole('table', { name: 'Import files' })
    expect(table).toHaveClass('MuiTable-stickyHeader')
    expect(screen.getAllByRole('table')).toHaveLength(1)
    expect(scroll).toHaveTextContent('No files selected.')

    const styles = Array.from(document.querySelectorAll('style'))
      .map((node) => node.textContent ?? '')
      .join('\n')
    const focusRing = Array.from(scroll.classList).some((className) => {
      const selector = `.${className}:focus-visible`
      const rule = styles.match(new RegExp(`${selector.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\s*\\{[^}]*\\}`))
      return rule !== null && /outline/.test(rule[0])
    })
    expect(focusRing).toBe(true)
  })

  it('renders absent restored evidence as unavailable instead of zero', () => {
    const restored = project(status({
      status: IngestionBatchStatus.QUEUED,
      members: [memberStatus({
        id: 'm-0',
        ordinal: 0,
        filename: 'restored.csv',
        status: IngestionMemberStatus.DECLARED,
        compressed_bytes: null,
      })],
      uploaded_members: 0,
    }))
    renderMonitor(snapshot({
      phase: 'idle',
      draft: [],
      view: restored,
      observation: {
        active: false,
        signal: null,
        retries: 0,
        reads: 0,
        stop: 'hidden',
        uncertainReadsRemaining: 3,
      },
    }))
    const metrics = screen.getByLabelText('Import summary metrics')
    expect(metricValue(metrics, 'Selected size')).toBe('\u2014')
    expect(metricValue(metrics, 'Stored size')).toBe('\u2014')
    expect(metricValue(metrics, 'Elapsed')).toBe('\u2014')
    expect(metricValue(metrics, 'Attempts recorded')).toBe('\u2014')
    const table = screen.getByRole('table', { name: /import files/i })
    const rows = within(table).getAllByRole('row')
    expect(rows[1]).toHaveTextContent('restored.csv')
    expect(rows[1]).not.toHaveTextContent(/\b0 bytes\b/)
    expect(within(rows[1]).queryByRole('button', { name: /remove file/i })).toBeNull()
    expect(screen.getByRole('region', { name: /data quality/i }))
      .toHaveTextContent(/final row counts appear/i)
  })

  it('filters file errors with a callable control and keeps one batch-level failure', async () => {
    const user = userEvent.setup()
    const detail = 'The date could not be parsed.'
    const view = project(status({
      status: IngestionBatchStatus.FAILED,
      members: [
        memberStatus({
          id: 'm-0',
          ordinal: 0,
          filename: 'bad.csv',
          status: IngestionMemberStatus.FAILED,
          error: { code: ErrorCode.PROCESSING_FAILED, detail },
        }),
        memberStatus({
          id: 'm-1',
          ordinal: 1,
          filename: 'good.csv',
          status: IngestionMemberStatus.PREPARED,
          compressed_bytes: 50,
        }),
      ],
      uploaded_members: 2,
      prepared_members: 1,
    }))
    renderMonitor(snapshot({
      phase: 'idle',
      draft: [draftMember(0, 'bad.csv'), draftMember(1, 'good.csv')],
      view,
    }))

    const region = screen.getByRole('region', { name: /import monitor/i })
    const failedAlert = within(region).getByText(/the server reported this batch as failed/i)
    expect(failedAlert).toBeInTheDocument()
    expect(screen.getAllByText(detail)).toHaveLength(1)
    const table = screen.getByRole('table', { name: /import files/i })
    expect(within(table).getByText('bad.csv').closest('tr')).toHaveTextContent(detail)

    const errorsButton = screen.getByRole('button', { name: /^errors/i })
    expect(errorsButton).toHaveAttribute('aria-pressed', 'false')
    await user.click(errorsButton)
    expect(errorsButton).toHaveAttribute('aria-pressed', 'true')
    const filteredRows = within(table).getAllByRole('row')
    expect(filteredRows).toHaveLength(2)
    expect(table).toHaveTextContent('bad.csv')
    expect(table).not.toHaveTextContent('good.csv')

    await user.click(screen.getByRole('button', { name: /^all files/i }))
    expect(screen.getByRole('table', { name: /import files/i })).toHaveTextContent('good.csv')
  })

  it('renders terminal closed spans and frozen durations independently of the cleared stage', () => {
    const completed = project(status({
      status: IngestionBatchStatus.COMPLETED,
      members: [
        memberStatus({
          id: 'm-0',
          ordinal: 0,
          filename: 'a.csv',
          status: IngestionMemberStatus.COMPLETED,
          compressed_bytes: 100,
        }),
      ],
      uploaded_members: 1,
      prepared_members: 1,
      progress: 100,
      created_at: '2026-01-01T00:00:00.000Z',
      finished_at: '2026-01-01T00:01:40.000Z',
      stages: [
        { stage: 'admitting', started_at: '2026-01-01T00:00:00.000Z', ended_at: '2026-01-01T00:00:04.000Z' },
        { stage: 'queued', started_at: '2026-01-01T00:00:04.000Z', ended_at: '2026-01-01T00:00:05.000Z' },
        { stage: 'preparing', started_at: '2026-01-01T00:00:05.000Z', ended_at: '2026-01-01T00:00:16.000Z' },
        { stage: 'finalizing', started_at: '2026-01-01T00:00:16.000Z', ended_at: '2026-01-01T00:01:40.000Z' },
      ],
      attempts: 2,
      cleanup_status: IngestionCleanupStatus.COMPLETED,
      result: {
        counts: { source_rows: 120, eligible_rows: 100, excluded_rows: 20, aggregate_rows: 40 },
        published_revision: 7,
        incoming_dates: [],
      },
    }))
    expect(completed.stage).toBeNull()
    renderMonitor(snapshot({ phase: 'idle', view: completed }))

    const metrics = screen.getByLabelText('Import summary metrics')
    expect(metricValue(metrics, 'Elapsed')).toBe('1m 40s')
    expect(metricValue(metrics, 'Attempts recorded')).toBe('2')

    const stages = screen.getByRole('list', { name: /processing stages/i })
    expect(stages).toHaveTextContent('Preparation')
    expect(stages).toHaveTextContent('11s')
    expect(stages).toHaveTextContent('1m 24s')
    expect(stages).toHaveTextContent(/completed/i)

    const performance = screen.getByRole('region', { name: /performance breakdown/i })
    expect(performance).toHaveTextContent(/slowest measured stage/i)
    expect(performance).toHaveTextContent(/finalizing publication/i)
    expect(performance).toHaveTextContent(/past-attempt timings are unavailable/i)
    expect(performance).toHaveTextContent(/measured service time/i)

    const quality = screen.getByRole('region', { name: /data quality/i })
    expect(quality).toHaveTextContent('Publication revision 7')
    expect(within(quality).getByRole('list', { name: /publication counts/i })).toHaveTextContent('120')
    expect(quality).toHaveTextContent(/83\.3%/)
  })

  it('freezes elapsed duration on a stale observation at view.at', () => {
    let nowMs = Date.parse('2026-01-01T00:00:30.000Z')
    const view = project(status({
      status: IngestionBatchStatus.PREPARING,
      created_at: '2026-01-01T00:00:00.000Z',
      stage: 'preparing',
      stage_started_at: '2026-01-01T00:00:10.000Z',
    }))
    const { rerender, controller } = renderMonitor(snapshot({
      observation: {
        active: false,
        signal: 'transient',
        retries: 1,
        reads: 2,
        stop: null,
        uncertainReadsRemaining: 3,
      },
      view,
    }), () => nowMs)

    const metrics = screen.getByLabelText('Import summary metrics')
    expect(metricValue(metrics, 'Elapsed')).toBe('20s')
    const stages = screen.getByRole('list', { name: /processing stages/i })
    expect(stages).toHaveTextContent('10s')
    expect(screen.getByText(/status may be stale/i)).toBeInTheDocument()

    nowMs += 60_000
    rerender(<BatchProgress controller={controller} now={() => nowMs} />)
    expect(metricValue(screen.getByLabelText('Import summary metrics'), 'Elapsed')).toBe('20s')
    expect(screen.getByRole('list', { name: /processing stages/i })).toHaveTextContent('10s')
  })

  it('keeps action-required user wait separate from measured service time', () => {
    const waiting = project(status({
      status: IngestionBatchStatus.AWAITING_CONFIRMATION,
      warning_revision: 4,
      members: [memberStatus({ status: IngestionMemberStatus.PREPARED, compressed_bytes: 100 })],
      uploaded_members: 1,
      prepared_members: 1,
      created_at: '2026-01-01T00:00:00.000Z',
      stage: 'awaiting_confirmation',
      stage_started_at: '2026-01-01T00:00:10.000Z',
      stages: [
        { stage: 'admitting', started_at: '2026-01-01T00:00:00.000Z', ended_at: '2026-01-01T00:00:04.000Z' },
        { stage: 'awaiting_confirmation', started_at: '2026-01-01T00:00:10.000Z', ended_at: null },
      ],
      attempts: 1,
    }))
    renderMonitor(snapshot({ view: waiting }), () => Date.parse('2026-01-01T00:00:30.000Z'))

    const stages = screen.getByRole('list', { name: /processing stages/i })
    expect(stages).toHaveTextContent(/action required/i)
    expect(stages).toHaveTextContent(/user wait/i)
    const performance = screen.getByRole('region', { name: /performance breakdown/i })
    expect(performance).toHaveTextContent(/user wait/i)
    expect(performance).toHaveTextContent('20s')
    expect(performance).toHaveTextContent(/measured service time/i)
    expect(performance).toHaveTextContent('4s')
    // The confirmation wait is never in the measured service-stage comparison.
    expect(within(performance).getByText(/slowest measured stage/i)).toHaveTextContent('admitting')
  })

  it('renders no action-required or user-wait text on terminal views without a confirmation pause', () => {
    const terminalCases = [
      { status: IngestionBatchStatus.COMPLETED, title: 'Batch completed' },
      { status: IngestionBatchStatus.FAILED, title: 'Import failed' },
      { status: IngestionBatchStatus.CANCELLED, title: 'Import cancelled' },
      { status: IngestionBatchStatus.EXPIRED, title: 'Import expired' },
    ] as const
    for (const terminalCase of terminalCases) {
      const view = project(status({
        status: terminalCase.status,
        members: [memberStatus({
          status: IngestionMemberStatus.PREPARED,
          compressed_bytes: 100,
        })],
        uploaded_members: 1,
        prepared_members: 1,
        created_at: '2026-01-01T00:00:00.000Z',
        finished_at: '2026-01-01T00:00:20.000Z',
        attempts: 1,
        stages: [
          { stage: 'admitting', started_at: '2026-01-01T00:00:00.000Z', ended_at: '2026-01-01T00:00:04.000Z' },
          { stage: 'queued', started_at: '2026-01-01T00:00:04.000Z', ended_at: '2026-01-01T00:00:05.000Z' },
          { stage: 'preparing', started_at: '2026-01-01T00:00:05.000Z', ended_at: '2026-01-01T00:00:12.000Z' },
          { stage: 'finalizing', started_at: '2026-01-01T00:00:12.000Z', ended_at: '2026-01-01T00:00:20.000Z' },
        ],
      }))
      const rendered = renderMonitor(snapshot({ phase: 'idle', view }))
      expect(screen.getByRole('heading', { name: terminalCase.title })).toBeInTheDocument()
      const stages = screen.getByRole('list', { name: /processing stages/i })
      expect(stages).toHaveTextContent('Confirmation wait')
      expect(stages).toHaveTextContent('Skipped')
      expect(stages).not.toHaveTextContent(/action required/i)
      expect(stages).not.toHaveTextContent(/user wait/i)
      const performance = screen.getByRole('region', { name: /performance breakdown/i })
      expect(performance).not.toHaveTextContent(/action required/i)
      expect(performance).not.toHaveTextContent(/waiting for your confirmation/i)
      expect(performance).not.toHaveTextContent(/user wait \(separate from service time\)/i)
      expect(screen.queryByText(/action required/i)).toBeNull()
      rendered.unmount()
    }
  })

  it('shows publication indeterminate with activity and elapsed, without a server ratio or ETA', () => {
    const preparing = project(status({
      status: IngestionBatchStatus.PREPARING,
      members: [memberStatus({
        status: IngestionMemberStatus.PREPARED,
        compressed_bytes: 100,
        preparing_started_at: '2026-01-01T00:00:05.000Z',
        prepared_at: '2026-01-01T00:00:14.000Z',
      })],
      uploaded_members: 1,
      prepared_members: 1,
      progress: 99,
      created_at: '2026-01-01T00:00:00.000Z',
      stage: 'finalizing',
      stage_started_at: '2026-01-01T00:00:16.000Z',
    }), { transferPercent: 60 })
    renderMonitor(snapshot({ view: preparing }), () => Date.parse('2026-01-01T00:00:30.000Z'))

    const publication = screen.getByRole('region', { name: /publication activity/i })
    expect(publication).toHaveTextContent(/not measured/i)
    expect(publication).toHaveTextContent('30s')
    expect(publication).not.toHaveTextContent('99%')
    expect(publication).not.toHaveTextContent(/%/)
    expect(publication).not.toHaveTextContent(/eta|estimated|remaining/i)
    const activity = within(publication).getByRole('progressbar', { name: /publication activity/i })
    expect(activity).not.toHaveAttribute('aria-valuenow')
    expect(screen.getByText(/all files are prepared/i)).toBeInTheDocument()
    const transfer = screen.getByRole('progressbar', { name: /transfer progress/i })
    expect(transfer).toHaveAttribute('aria-valuenow', '60')
  })

  it('copies only the 473 allowlisted diagnostics and announces clipboard feedback', async () => {
    const user = userEvent.setup()
    const diagnostics: BlankNumericCellDiagnostics = {
      affected_rows: 2,
      blank_cells: 3,
      columns: [{ header: 'Income_Very_Secret', count: 2 }],
      samples: [{ record_ordinal: 4, columns: ['Income_Very_Secret'] }],
      details_truncated: false,
    }
    const failedDetail = 'secret failure detail 123'
    const view = project(status({
      status: IngestionBatchStatus.FAILED,
      members: [
        memberStatus({
          id: 'm-0',
          ordinal: 0,
          filename: 'private-client.csv',
          status: IngestionMemberStatus.FAILED,
          error: { code: ErrorCode.PROCESSING_FAILED, detail: failedDetail },
          blank_numeric_cells: diagnostics,
          compressed_bytes: 321,
        }),
      ],
      uploaded_members: 1,
      error: null,
    }))
    const draft = draftMember(0, 'private-client.csv', 999)
    const writeText = vi.fn().mockResolvedValue(undefined)
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText },
      configurable: true,
    })
    renderMonitor(snapshot({
      phase: 'idle',
      actorId: 'actor-secret',
      dashboardId: 'dash-secret',
      sessionRevision: 99,
      draft: [draft],
      view,
      overlap: {
        level: 'key_overlap',
        detected: true,
        confirmationRequired: true,
        loadOwed: true,
        warning: { generation: 1, warningRevision: 4 },
        digest: 'digest-secret-token',
        incomingDates: ['2026-01-05'],
        overlappingDates: ['2026-01-05'],
        aggregateRows: { incoming: 1, matching: 1, new: 0, identical: 0, perGraph: [] },
        tuple: { generation: 1, warningRevision: 4, reportDigest: 'digest-secret-token' },
        uncertain: false,
      },
    }))

    await user.click(screen.getByText('Diagnostics'))
    const copy = screen.getByRole('button', { name: /copy diagnostics/i })
    await user.click(copy)
    expect(writeText).toHaveBeenCalledTimes(1)
    const payloadText = writeText.mock.calls[0][0] as string
    expect(payloadText).not.toContain('private-client.csv')
    expect(payloadText).not.toContain('secret failure detail')
    expect(payloadText).not.toContain('Income_Very_Secret')
    expect(payloadText).not.toContain('digest-secret-token')
    expect(payloadText).not.toContain('actor-secret')
    expect(payloadText).not.toContain('dash-secret')
    expect(payloadText).not.toContain(draft.id)
    expect(payloadText).not.toContain('999')
    const payload = JSON.parse(payloadText) as Record<string, unknown>
    expect(payload).toMatchObject({
      batch_id: BATCH_ID,
      status: IngestionBatchStatus.FAILED,
      timing: {
        created_at: null,
        finished_at: null,
        server_time: SERVER_TIME,
        observed_at: AT,
        stage: null,
        stage_started_at: null,
        closed_spans: [],
      },
      errors: {
        batch_code: null,
        cleanup_code: null,
        cleanup_status: IngestionCleanupStatus.PENDING,
        members: [{ ordinal: 0, status: IngestionMemberStatus.FAILED, error_code: ErrorCode.PROCESSING_FAILED }],
      },
    })
    expect(screen.getByTestId('import-monitor-copy-feedback')).toHaveTextContent('Diagnostics copied.')
    expect(screen.getByRole('status')).toHaveTextContent(/diagnostics copied/i)

    writeText.mockRejectedValueOnce(new Error('denied'))
    await user.click(copy)
    expect(screen.getByTestId('import-monitor-copy-feedback')).toHaveTextContent(/could not be copied/i)
    expect(screen.getByRole('status')).toHaveTextContent(/could not be copied/i)
  })
})

describe('shared Import Monitor controls and motion', { timeout: 10_000 }, () => {
  it('keeps the overlap Load/Cancel commands and applies reduced-motion styling to activity bars', async () => {
    const user = userEvent.setup()
    const view = project(status({
      status: IngestionBatchStatus.AWAITING_CONFIRMATION,
      warning_revision: 9,
      members: [memberStatus({ status: IngestionMemberStatus.PREPARED, compressed_bytes: 100 })],
      prepared_members: 1,
    }))
    const overlap = {
      level: 'key_overlap' as const,
      detected: true,
      confirmationRequired: true,
      loadOwed: true,
      warning: { generation: 1, warningRevision: 9 },
      digest: 'digest-level3',
      incomingDates: ['2026-01-05'],
      overlappingDates: ['2026-01-05'],
      aggregateRows: { incoming: 1, matching: 1, new: 0, identical: 0, perGraph: [] },
      tuple: { generation: 1, warningRevision: 9, reportDigest: 'digest-level3' },
      uncertain: false,
    }
    const { spies } = renderMonitor(snapshot({ view, overlap }))

    const append = screen.getByRole('button', { name: /append anyway/i })
    const cancel = screen.getByRole('button', { name: /cancel upload/i })
    await user.click(append)
    expect(spies.loadObservedWarning).toHaveBeenCalledTimes(1)
    await user.click(cancel)
    expect(spies.cancel).toHaveBeenCalledTimes(1)
    expect(screen.getByText(/saved warning revision 9 \(generation 1\)/i)).toBeInTheDocument()
    // Activity styling is produced inside a reduced-motion media query.
    const styles = Array.from(document.querySelectorAll('style')).map((node) => node.textContent ?? '').join('\n')
    expect(styles).toMatch(/prefers-reduced-motion/)
  })

  it('does not announce elapsed ticks through the live status region', () => {
    const view = project(status({
      status: IngestionBatchStatus.PREPARING,
      created_at: '2026-01-01T00:00:00.000Z',
      stage: 'preparing',
      stage_started_at: '2026-01-01T00:00:10.000Z',
    }))
    renderMonitor(snapshot({ view }), () => Date.parse('2026-01-01T00:00:30.000Z'))
    const liveStatus = screen.getByRole('status')
    expect(liveStatus.textContent ?? '').not.toMatch(/\d+s|\d+%|\d+m/i)
  })
})
