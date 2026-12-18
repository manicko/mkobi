import { describe, expect, expectTypeOf, it } from 'vitest'
import {
  ErrorCode,
  FileExtensionEnum,
  IngestionBatchStatus,
  IngestionCleanupStatus,
  IngestionMemberStatus,
} from '../../../../shared/types/enums'
import type {
  BatchMemberStatus,
  BatchStatus,
  BlankNumericCellDiagnostics,
} from '../../../../shared/types/ingestionBatch.types'
import {
  decodeBatchStatusCode,
  decodeMemberStatusCode,
  draftFileMember,
  draftMembersFromFiles,
  isBatchTerminal,
  isDraftReadyToStart,
  isLoadEnabled,
  isStopEnabled,
  isTransferred,
  formatDuration,
  resolveBatchInventory,
  resolveBatchView,
  resolveFinalizationPresentation,
  resolveImportMonitor,
  resolveImportMonitorDiagnostics,
  resolveOverlapReport,
  resolveStagePresentation,
  UNESTABLISHED_TRANSFER_LABEL,
  type BatchStatusCode,
  type BatchDraftMember,
  type BatchViewInput,
  type BatchViewResult,
  type BatchViewSuccess,
  type ImportMonitorSnapshotInput,
  type ManagedBatchUploadPolicy,
} from '../managedBatchState'
import type { ManagedBatchSnapshot } from '../useManagedBatchController'

// ---------------------------------------------------------------------------
// The managed batch state model is the pure, deterministic core shared by the
// controller (015-019) and every status surface (020/021). These cases pin the
// draft admission rules, the inventory mapping, the authoritative-progress
// projection and the action enablement that all of them consume. Nothing here
// reads a clock, the network, React or browser storage.
// ---------------------------------------------------------------------------

const DASHBOARD_ID = 'dash-1'
const BATCH_ID = 'batch-1'

/**
 * The member preparation diagnostics exactly as task 125 serves them: bounded
 * header labels and one-based record ordinals, no cell values and no paths.
 */
const BLANK_DIAGNOSTICS: BlankNumericCellDiagnostics = {
  affected_rows: 3,
  blank_cells: 4,
  columns: [
    { header: 'RtgPerSum', count: 3 },
    { header: 'Duration Sec', count: 1 },
  ],
  samples: [
    { record_ordinal: 2, columns: ['RtgPerSum'] },
    { record_ordinal: 7, columns: ['RtgPerSum', 'Duration Sec'] },
  ],
  details_truncated: false,
}

function csv(name: string): File {
  return new File(['a,b\n1,2\n'], name, { type: 'text/csv' })
}

function member(overrides: Partial<BatchMemberStatus> & Pick<BatchMemberStatus, 'id' | 'ordinal'>): BatchMemberStatus {
  return {
    filename: `part-${overrides.ordinal}.csv`,
    extension: FileExtensionEnum.CSV,
    status: IngestionMemberStatus.DECLARED,
    counts: null,
    error: null,
    ...overrides,
  }
}

function status(overrides: Partial<BatchStatus> = {}): BatchStatus {
  return {
    id: BATCH_ID,
    dashboard_id: DASHBOARD_ID,
    generation: 1,
    status: IngestionBatchStatus.ADMITTING,
    members: [member({ id: 'm-0', ordinal: 0 })],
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
    ...overrides,
  }
}

function committedMember(overrides: Partial<BatchMemberStatus> & Pick<BatchMemberStatus, 'id' | 'ordinal'>): BatchMemberStatus {
  return member({
    status: IngestionMemberStatus.COMPLETED,
    counts: { source_rows: 10, eligible_rows: 8, excluded_rows: 2, aggregate_rows: 4 },
    ...overrides,
  })
}

/**
 * The projection helper every case uses: a fixed injected clock, so nothing in
 * the suite depends on wall time.
 */
function view(input: Partial<BatchViewInput> & { batch: BatchStatus }): BatchViewResult {
  const { batch, ...rest } = input
  return resolveBatchView({ dashboardId: DASHBOARD_ID, now: () => Date.UTC(2026, 0, 1), ...rest, batch })
}

/** Narrow a projection to its success arm, failing loudly if it refused. */
function shown(result: BatchViewResult): BatchViewSuccess {
  if (!result.ok) throw new Error(`expected a projected view, got ${result.reason}`)
  return result
}

/** One typed overlap report for a level, as the producer persists it. */
function overlap(
  level: 'none' | 'date_overlap' | 'key_overlap',
  confirmationRequired: boolean,
): NonNullable<BatchStatus['overlap']> {
  return {
    level,
    confirmation_required: confirmationRequired,
    digest: `digest-${level}-${confirmationRequired ? 'confirm' : 'notice'}`,
    incoming_dates: ['2026-01-05'],
    overlapping_dates: ['2026-01-05'],
    aggregate_rows: {
      incoming: 1,
      matching: confirmationRequired ? 1 : 0,
      new: confirmationRequired ? 0 : 1,
      identical: 0,
      per_graph: [],
    },
    excluded_chart_ids: [],
  }
}

function awaitingStatus(
  report: NonNullable<BatchStatus['overlap']>,
  overrides: Partial<BatchStatus> = {},
): BatchStatus {
  return status({
    status: IngestionBatchStatus.AWAITING_CONFIRMATION,
    warning_revision: 7,
    incoming_dates: ['2026-01-05'],
    overlap: report,
    ...overrides,
  })
}

describe('overlap report projection', () => {
  it('Level 1 (none) owes no confirmation and shows no notice', () => {
    const batch = status({
      status: IngestionBatchStatus.COMPLETED,
      overlap: overlap('none', false),
    })
    const report = resolveOverlapReport({ batch })
    expect(report).toMatchObject({
      level: 'none',
      detected: false,
      confirmationRequired: false,
      loadOwed: false,
    })
    expect(shown(view({ batch, overlap: report })).notices.some((entry) => entry.kind.startsWith('overlap'))).toBe(false)
  })

  it('Level 2 (date_overlap) is an informational notice and never requires a Load', () => {
    const batch = status({
      status: IngestionBatchStatus.COMPLETED,
      overlap: overlap('date_overlap', false),
    })
    const report = resolveOverlapReport({ batch })
    expect(report).toMatchObject({
      level: 'date_overlap',
      detected: true,
      confirmationRequired: false,
      loadOwed: false,
    })
    const projected = shown(view({ batch, overlap: report }))
    const notice = projected.notices.find((entry) => entry.kind === 'overlap_notice')
    expect(notice?.severity).toBe('info')
    expect(notice?.message).toMatch(/added to the existing dates rather than replacing them/i)
    expect(projected.loadEnabled).toBe(false)
  })

  it('Level 3 (key_overlap) requires a Load and warns with the counts', () => {
    const report = overlap('key_overlap', true)
    const batch = awaitingStatus(report)
    const projected = resolveOverlapReport({ batch })
    expect(projected).toMatchObject({
      level: 'key_overlap',
      detected: true,
      confirmationRequired: true,
      loadOwed: true,
      warning: { generation: 1, warningRevision: 7 },
      digest: report.digest,
    })
    const viewResult = shown(view({ batch, overlap: projected }))
    expect(viewResult.notices).toContainEqual(expect.objectContaining({ kind: 'overlap_warning', severity: 'warning' }))
    expect(viewResult.loadEnabled).toBe(true)
  })

  it('the Level 3 warning names the two actions and is never hidden locally', () => {
    const batch = awaitingStatus(overlap('key_overlap', true))
    const current = resolveOverlapReport({ batch })
    if (current === null) throw new Error('expected a report')
    // The confirmation is owed from the server report alone; there is no local
    // dismissal input that could hide it.
    expect(current).toMatchObject({
      loadOwed: true,
      confirmationRequired: true,
    })
    const projected = shown(view({ batch, overlap: current }))
    const warning = projected.notices.find((entry) => entry.kind === 'overlap_warning')
    expect(warning?.severity).toBe('warning')
    expect(warning?.message).toMatch(/may double-count/i)
    expect(warning?.message).toMatch(/Append anyway/)
    expect(warning?.message).toMatch(/Cancel/)
    expect(warning?.message).not.toMatch(/Reset \+ Load/i)
  })

  it('a completed Level 3 batch no longer owes a confirmation', () => {
    const batch = status({
      status: IngestionBatchStatus.COMPLETED,
      warning_revision: 7,
      overlap: overlap('key_overlap', true),
    })
    expect(resolveOverlapReport({ batch })).toMatchObject({
      level: 'key_overlap',
      confirmationRequired: false,
      loadOwed: false,
      warning: null,
    })
  })

  it('a date_overlap warning requires a Load and names the date risk and both actions', () => {
    const report = overlap('date_overlap', true)
    const batch = awaitingStatus(report)
    const projected = resolveOverlapReport({ batch })
    expect(projected).toMatchObject({
      level: 'date_overlap',
      detected: true,
      confirmationRequired: true,
      loadOwed: true,
      warning: { generation: 1, warningRevision: 7 },
      digest: report.digest,
      tuple: { generation: 1, warningRevision: 7, reportDigest: report.digest },
    })
    const viewResult = shown(view({ batch, overlap: projected }))
    expect(viewResult.loadEnabled).toBe(true)
    const warning = viewResult.notices.find((entry) => entry.kind === 'overlap_date_warning')
    expect(warning?.severity).toBe('warning')
    expect(warning?.message).toMatch(/Some dates in this upload already exist in the dashboard/i)
    expect(warning?.message).toMatch(/Appending may double-count data for those dates/i)
    expect(warning?.message).toMatch(/Append anyway/)
    expect(warning?.message).toMatch(/Cancel upload/)
    expect(warning?.message).not.toMatch(/Reset \+ Load/i)
    expect(viewResult.notices.some((entry) => entry.kind === 'overlap_notice')).toBe(false)
    expect(viewResult.notices.some((entry) => entry.kind === 'overlap_warning')).toBe(false)
  })

  it('a completed date_overlap warning owes no confirmation and keeps no stale warning', () => {
    const batch = status({
      status: IngestionBatchStatus.COMPLETED,
      warning_revision: 7,
      overlap: overlap('date_overlap', true),
    })
    const projected = resolveOverlapReport({ batch })
    expect(projected).toMatchObject({
      level: 'date_overlap',
      confirmationRequired: false,
      loadOwed: false,
      warning: null,
      tuple: null,
    })
    const viewResult = shown(view({ batch, overlap: projected }))
    expect(viewResult.loadEnabled).toBe(false)
    expect(viewResult.notices.some((entry) => entry.kind === 'overlap_date_warning')).toBe(false)
  })
})

/** The advertised policy every draft case validates against. */
function policy(overrides: Partial<ManagedBatchUploadPolicy> = {}): ManagedBatchUploadPolicy {
  return {
    maxMembers: 10,
    maxMemberCompressedBytes: 10 * 1024 * 1024,
    maxTotalCompressedBytes: 100 * 1024 * 1024,
    acceptedExtensions: [FileExtensionEnum.CSV, FileExtensionEnum.CSV_GZ],
    admissionTimeoutMs: 120_000,
    ...overrides,
  }
}

describe('draft inventory', () => {
  it('keeps same-name files as separate ordinal entries and maps every server slot by ordinal', () => {
    const files = [csv('part.csv'), csv('other.csv'), csv('part.csv')]

    const draft = draftMembersFromFiles(DASHBOARD_ID, files, { now: () => 1 }, policy())
    expect(draft.ok).toBe(true)
    if (!draft.ok) return
    expect(draft.members.map((entry) => [entry.ordinal, entry.file.name])).toEqual([
      [0, 'part.csv'],
      [1, 'other.csv'],
      [2, 'part.csv'],
    ])
    expect(new Set(draft.members.map((entry) => entry.id)).size).toBe(3)

    const mapped = resolveBatchInventory(draft.members, status({
      members: [
        member({ id: 's-0', ordinal: 0, filename: 'part.csv' }),
        member({ id: 's-1', ordinal: 1, filename: 'other.csv' }),
        member({ id: 's-2', ordinal: 2, filename: 'part.csv' }),
      ],
    }))
    expect(mapped.ok).toBe(true)
    if (!mapped.ok) return
    expect(mapped.members.map((entry) => [entry.draftId, entry.memberId, entry.filename])).toEqual([
      [draft.members[0].id, 's-0', 'part.csv'],
      [draft.members[1].id, 's-1', 'other.csv'],
      [draft.members[2].id, 's-2', 'part.csv'],
    ])
  })

  it('derives the extension from the exact lowercase suffix and accepts csv and csv.gz', () => {
    const plain = draftFileMember(DASHBOARD_ID, csv('a.csv'), 0, { now: () => 1 }, policy())
    const gz = draftFileMember(DASHBOARD_ID, csv('b.CSV.gz'), 1, { now: () => 1 }, policy())

    expect(plain.ok).toBe(true)
    expect(gz.ok).toBe(true)
    if (!plain.ok || !gz.ok) return
    expect(plain.member.extension).toBe(FileExtensionEnum.CSV)
    expect(gz.member.extension).toBe(FileExtensionEnum.CSV_GZ)
  })

  it.each([
    ['no files', [] as File[], 'count'],
    ['an empty basename', [new File(['x'], '')], 'name'],
    ['a basename of 256 characters', [new File(['x'], `${'a'.repeat(252)}.csv`)], 'name'],
    ['a nested path', [new File(['x'], 'folder/part.csv')], 'name'],
    ['a Windows path', [new File(['x'], 'C:\\part.csv')], 'name'],
    ['a trailing dot', [new File(['x'], 'part.')], 'extension'],
    ['an unsupported kind', [csv('part.txt')], 'extension'],
  ])('refuses %s', (_case, files, reason) => {
    const result = draftMembersFromFiles(DASHBOARD_ID, files, { now: () => 1 }, policy())

    expect(result.ok).toBe(false)
    if (result.ok) return
    expect(result.reason).toBe(reason)
    // A name or kind refusal names the offending entries by one-based order.
    if (reason !== 'count') {
      expect(result.entries).toEqual([1])
    }
  })

  it('accepts a csv.gz file and derives the gzip extension from the longest suffix', () => {
    const result = draftFileMember(
      DASHBOARD_ID, new File(['x'], 'part.csv.gz'), 0, { now: () => 1 }, policy(),
    )

    expect(result.ok).toBe(true)
    if (!result.ok) return
    expect(result.member.extension).toBe(FileExtensionEnum.CSV_GZ)
  })

  it('accepts the advertised 500-member ceiling and refuses one more', () => {
    const ceiling = policy({ maxMembers: 500, maxTotalCompressedBytes: 5_000 * 1024 * 1024 })
    const accepted = Array.from({ length: 500 }, (_, index) => csv(`part-${index}.csv`))

    const full = draftMembersFromFiles(DASHBOARD_ID, accepted, { now: () => 1 }, ceiling)
    expect(full.ok).toBe(true)

    const refused = draftMembersFromFiles(DASHBOARD_ID, [...accepted, csv('part-500.csv')], { now: () => 1 }, ceiling)
    expect(refused.ok).toBe(false)
    if (refused.ok) return
    expect(refused.reason).toBe('count')
    expect(refused.message).toBe('Choose between 1 and 500 files.')
  })

  it('admits a draft larger than any former client default when the policy allows it', () => {
    const result = draftMembersFromFiles(
      DASHBOARD_ID,
      Array.from({ length: 65 }, (_, index) => csv(`part-${index}.csv`)),
      { now: () => 1 },
      policy({ maxMembers: 500, maxTotalCompressedBytes: 5_000 * 1024 * 1024 }),
    )

    expect(result.ok).toBe(true)
    if (!result.ok) return
    expect(result.members).toHaveLength(65)
  })

  it('names the advertised ceiling in the count refusal, never a fixed number', () => {
    const result = draftMembersFromFiles(
      DASHBOARD_ID,
      [csv('a.csv'), csv('b.csv'), csv('c.csv'), csv('d.csv')],
      { now: () => 1 },
      policy({ maxMembers: 3 }),
    )

    expect(result.ok).toBe(false)
    if (result.ok) return
    expect(result.message).toBe('Choose between 1 and 3 files.')
  })

  it('refuses an input kind the capability does not advertise', () => {
    const result = draftMembersFromFiles(
      DASHBOARD_ID,
      [csv('a.csv'), new File(['x'], 'b.csv.gz')],
      { now: () => 1 },
      policy({ acceptedExtensions: [FileExtensionEnum.CSV] }),
    )

    expect(result.ok).toBe(false)
    if (result.ok) return
    expect(result.reason).toBe('extension')
    expect(result.entries).toEqual([2])
  })

  it('prepares a draft without a policy but never reports it as ready to start', () => {
    const result = draftMembersFromFiles(
      DASHBOARD_ID,
      Array.from({ length: 65 }, (_, index) => csv(`part-${index}.csv`)),
      { now: () => 1 },
      null,
    )

    expect(result.ok).toBe(true)
    if (!result.ok) return
    // No policy is not "no limit": nothing may start without the advertised one.
    expect(isDraftReadyToStart(result.members, null)).toBe(false)
  })

  it('accepts a 255-character basename inside the advertised ceiling', () => {
    const longest = `${'a'.repeat(251)}.csv`
    expect(longest.length).toBe(255)
    const files = [csv(longest), ...Array.from({ length: 9 }, (_, index) => csv(`part-${index}.csv`))]

    const result = draftMembersFromFiles(DASHBOARD_ID, files, { now: () => 1 }, policy())

    expect(result.ok).toBe(true)
  })

  it('keeps local member ids stable across removals, reorders and re-admission', () => {
    const files = [csv('a.csv'), csv('b.csv'), csv('c.csv')]

    const draft = draftMembersFromFiles(DASHBOARD_ID, files, { now: () => 1 }, policy())
    const again = draftMembersFromFiles(DASHBOARD_ID, files, { now: () => 1 }, policy())

    expect(draft.ok && again.ok).toBe(true)
    if (!draft.ok || !again.ok) return
    expect(draft.members.map((entry) => entry.id)).toEqual(again.members.map((entry) => entry.id))
  })

  it('enables Start only for a non-empty draft inside the advertised ceiling', () => {
    expect(isDraftReadyToStart([], policy())).toBe(false)
    const draft = draftMembersFromFiles(DASHBOARD_ID, [csv('a.csv')], { now: () => 1 }, policy())
    expect(draft.ok).toBe(true)
    if (!draft.ok) return
    expect(isDraftReadyToStart(draft.members, policy())).toBe(true)
    expect(isDraftReadyToStart(draft.members, policy({ maxMembers: 0 }))).toBe(false)
  })
})

describe('inventory reconciliation', () => {
  function admitted(): readonly BatchDraftMember[] {
    const draft = draftMembersFromFiles(
      DASHBOARD_ID, [csv('a.csv'), csv('b.csv')], { now: () => 1 }, policy(),
    )
    if (!draft.ok) throw new Error('draft fixture must be admitted')
    return draft.members
  }

  it('refuses an absent batch', () => {
    const result = resolveBatchInventory(admitted(), null)

    expect(result).toMatchObject({ ok: false, reason: 'absent' })
  })

  it('refuses a member-count mismatch', () => {
    const result = resolveBatchInventory(admitted(), status({
      members: [member({ id: 's-0', ordinal: 0 })],
    }))

    expect(result).toMatchObject({ ok: false, reason: 'count_mismatch' })
  })

  it.each([
    ['a duplicated ordinal', [
      member({ id: 's-0', ordinal: 0 }),
      member({ id: 's-1', ordinal: 0 }),
    ]],
    ['a non-contiguous ordinal', [
      member({ id: 's-0', ordinal: 0 }),
      member({ id: 's-2', ordinal: 2 }),
    ]],
    ['an out-of-order member list', [
      member({ id: 's-1', ordinal: 1 }),
      member({ id: 's-0', ordinal: 0 }),
    ]],
  ])('refuses %s', (_case, members) => {
    const result = resolveBatchInventory(admitted(), status({ members }))

    expect(result).toMatchObject({ ok: false, reason: 'ordinal_mismatch' })
  })

  it('refuses duplicated server member ids', () => {
    const result = resolveBatchInventory(admitted(), status({
      members: [
        member({ id: 's-0', ordinal: 0 }),
        member({ id: 's-0', ordinal: 1 }),
      ],
    }))

    expect(result).toMatchObject({ ok: false, reason: 'id_mismatch' })
  })

  it('refuses a server filename or extension that differs from the declaration', () => {
    const renamed = resolveBatchInventory(admitted(), status({
      members: [
        member({ id: 's-0', ordinal: 0, filename: 'renamed.csv' }),
        member({ id: 's-1', ordinal: 1, filename: 'b.csv' }),
      ],
    }))
    const rekinded = resolveBatchInventory(admitted(), status({
      members: [
        member({ id: 's-0', ordinal: 0, filename: 'a.csv', extension: FileExtensionEnum.CSV_GZ }),
        member({ id: 's-1', ordinal: 1, filename: 'b.csv' }),
      ],
    }))

    expect(renamed).toMatchObject({ ok: false, reason: 'declaration_mismatch' })
    expect(rekinded).toMatchObject({ ok: false, reason: 'declaration_mismatch' })
  })
})
describe('status projection', () => {
  it('treats byte 100 at PREPARING as transferred but not complete', () => {
    const value = shown(view({
      batch: status({
        status: IngestionBatchStatus.PREPARING,
        members: [member({ id: 's-0', ordinal: 0, status: IngestionMemberStatus.PREPARING })],
        uploaded_members: 1,
        prepared_members: 0,
        progress: 99,
      }),
      transfer: { percent: 100 },
    }))

    // The phase is the server's own state: a full local byte count never
    // promotes it to "composition done".
    expect(value.phase).toBe('preparing')
    expect(value.transfer).toMatchObject({ percent: 100, complete: false })
    expect(value.transfer.complete).toBe(false)
    expect(value.server.percent).toBe(99)
    expect(value.completed).toBe(false)
    expect(value.members[0].transferred).toBe(true)
    expect(value.progressLabel).toBe('Transfer 100% \u00b7 server 99%')
    expect(value.loadEnabled).toBe(false)
  })

  it('falls back to the authoritative server percentage when no local transfer exists', () => {
    const oneOfTwo = shown(view({
      batch: status({
        status: IngestionBatchStatus.PREPARING,
        members: [
          member({ id: 's-0', ordinal: 0, status: IngestionMemberStatus.PREPARED }),
          member({ id: 's-1', ordinal: 1, status: IngestionMemberStatus.PREPARING }),
        ],
        uploaded_members: 2,
        prepared_members: 1,
        progress: 50,
      }),
    }))

    expect(oneOfTwo.transfer).toMatchObject({ mode: 'authoritative', percent: 50, complete: false })

    const prepared = shown(view({
      batch: status({
        status: IngestionBatchStatus.PREPARING,
        members: [
          member({ id: 's-0', ordinal: 0, status: IngestionMemberStatus.PREPARED }),
          member({ id: 's-1', ordinal: 1, status: IngestionMemberStatus.PREPARED }),
        ],
        uploaded_members: 2,
        prepared_members: 2,
        progress: 99,
      }),
    }))
    // The producer caps an incomplete batch below 100.
    expect(prepared.transfer).toMatchObject({ mode: 'authoritative', percent: 99, complete: false })
  })

  it('never derives server progress from a local percentage at PREPARING', () => {
    const uploaded = shown(view({
      batch: status({
        status: IngestionBatchStatus.PREPARING,
        members: [
          member({ id: 's-0', ordinal: 0, status: IngestionMemberStatus.PREPARING }),
          member({ id: 's-1', ordinal: 1, status: IngestionMemberStatus.PREPARING }),
        ],
        uploaded_members: 2,
        progress: 50,
      }),
      transfer: { percent: 40 },
    }))

    expect(uploaded.transfer).toMatchObject({ mode: 'local', percent: 40, complete: false })
    expect(uploaded.server.percent).toBe(50)
    expect(uploaded.server.uploaded).toBe(2)
    expect(uploaded.server.total).toBe(2)
  })

  it('counts FAILED members separately and surfaces the reviewed failure detail', () => {
    const value = shown(view({
      batch: status({
        status: IngestionBatchStatus.FAILED,
        error: { code: 'PROCESSING_FAILED', detail: 'Batch preparation failed' },
        members: [
          member({
            id: 's-0', ordinal: 0, status: IngestionMemberStatus.FAILED,
            error: { code: 'FILE_PROCESSING_ERROR', detail: 'Row 12 has an invalid date' },
          }),
          member({ id: 's-1', ordinal: 1, status: IngestionMemberStatus.UPLOADED }),
          member({
            id: 's-2', ordinal: 2, status: IngestionMemberStatus.FAILED,
            error: { code: 'FILE_PROCESSING_ERROR', detail: 'Missing delimiter' },
          }),
        ],
        uploaded_members: 3,
      }),
    }))

    expect(value.phase).toBe('failed')
    expect(value.code).toBe('failed')
    expect(value.counts).toMatchObject({ total: 3, uploaded: 3, prepared: 0, failed: 2, completed: 0 })
    expect(value.failure).toEqual({ code: 'PROCESSING_FAILED', detail: 'Batch preparation failed' })
    expect(value.failureSource).toBe('batch')
    expect(value.members.map((entry) => entry.failure?.detail ?? null)).toEqual([
      'Row 12 has an invalid date',
      null,
      'Missing delimiter',
    ])
    expect(value.retryable).toBe(true)
    expect(value.loadEnabled).toBe(false)
  })

  it('falls back to the member failure when the batch carries no reviewed detail', () => {
    const value = shown(view({
      batch: status({
        status: IngestionBatchStatus.FAILED,
        members: [
          member({
            id: 's-0', ordinal: 0, status: IngestionMemberStatus.FAILED,
            error: { code: 'FILE_PROCESSING_ERROR', detail: 'Row 2 is malformed' },
          }),
        ],
      }),
    }))

    expect(value.failure).toEqual({ code: 'FILE_PROCESSING_ERROR', detail: 'Row 2 is malformed' })
    expect(value.failureSource).toBe('member')
  })

  it('reports a FAILED batch with no reviewed detail without inventing one', () => {
    const value = shown(view({ batch: status({ status: IngestionBatchStatus.FAILED }) }))

    expect(value.code).toBe('failed')
    expect(value.failure).toEqual({ code: null, detail: null })
    expect(value.failureSource).toBeNull()
  })

  it('takes a completed publication from the committed result and separates zero eligible rows', () => {
    const counted = shown(view({
      batch: status({
        status: IngestionBatchStatus.COMPLETED,
        members: [committedMember({ id: 's-0', ordinal: 0 })],
        progress: 100,
        uploaded_members: 1,
        prepared_members: 1,
        result: {
          counts: { source_rows: 12, eligible_rows: 9, excluded_rows: 3, aggregate_rows: 7 },
          published_revision: 2,
          incoming_dates: ['2026-01-01', '2026-01-08'],
        },
        cleanup_status: IngestionCleanupStatus.COMPLETED,
      }),
    }))

    expect(counted.completed).toBe(true)
    expect(counted.phase).toBe('completed')
    expect(counted.result).toEqual({
      counts: { source_rows: 12, eligible_rows: 9, excluded_rows: 3, aggregate_rows: 7 },
      published_revision: 2,
      incoming_dates: ['2026-01-01', '2026-01-08'],
    })
    expect(counted.counts.completed).toBe(1)

    const empty = shown(view({
      batch: status({
        status: IngestionBatchStatus.COMPLETED,
        members: [committedMember({ id: 's-0', ordinal: 0, counts: null })],
        progress: 100,
        uploaded_members: 1,
        prepared_members: 1,
        result: {
          counts: { source_rows: 0, eligible_rows: 0, excluded_rows: 0, aggregate_rows: 0 },
          published_revision: null,
          incoming_dates: [],
        },
        cleanup_status: IngestionCleanupStatus.COMPLETED,
      }),
    }))

    expect(empty.completed).toBe(true)
    expect(empty.result?.counts.eligible_rows).toBe(0)
    expect(empty.result?.published_revision).toBeNull()
  })

  it('warns about a zero-eligible outcome even when the result is a success', () => {
    const value = shown(view({
      batch: status({
        status: IngestionBatchStatus.COMPLETED,
        members: [committedMember({ id: 's-0', ordinal: 0, counts: null })],
        progress: 100,
        result: {
          counts: { source_rows: 5, eligible_rows: 0, excluded_rows: 5, aggregate_rows: 0 },
          published_revision: null,
          incoming_dates: [],
        },
        cleanup_status: IngestionCleanupStatus.COMPLETED,
      }),
    }))

    expect(value.completed).toBe(true)
    expect(value.notices.map((notice) => notice.kind)).toEqual(['zero_eligible'])
    expect(value.notices[0].severity).toBe('warning')
  })

  it('derives one non-blocking blank-cell notice from the prepared member diagnostics', () => {
    const value = shown(view({
      batch: status({
        status: IngestionBatchStatus.PREPARING,
        members: [
          member({
            id: 's-0', ordinal: 0, filename: 'theiss-part-8.csv', status: IngestionMemberStatus.PREPARED,
            counts: { source_rows: 10, eligible_rows: 9, excluded_rows: 1, aggregate_rows: 4 },
            blank_numeric_cells: BLANK_DIAGNOSTICS,
          }),
        ],
        uploaded_members: 1,
        prepared_members: 1,
        progress: 60,
      }),
    }))

    // The notice is advisory evidence about the member's preparation only.
    expect(value.notices).toHaveLength(1)
    const [blank] = value.notices
    expect(blank.kind).toBe('blank_cells')
    expect(blank.severity).toBe('warning')
    expect(blank.memberId).toBe('s-0')
    // A data-quality warning, not a refusal: the lifecycle is untouched.
    expect(blank.message).toMatch(/data-quality warning/i)
    expect(blank.message).toMatch(/the import continued/i)
    expect(blank.message).toMatch(/missing observations, not zero/i)
    expect(blank.message).toContain('theiss-part-8.csv')
    expect(blank.message).toContain('3 records')
    expect(blank.message).toContain('4 blank numeric cells')
    // Every bounded detail is published as structured evidence...
    expect(blank.blankCells).toEqual({
      memberId: 's-0',
      filename: 'theiss-part-8.csv',
      affectedRows: 3,
      blankCells: 4,
      columns: [
        { header: 'RtgPerSum', count: 3 },
        { header: 'Duration Sec', count: 1 },
      ],
      samples: [
        { recordOrdinal: 2, columns: ['RtgPerSum'] },
        { recordOrdinal: 7, columns: ['RtgPerSum', 'Duration Sec'] },
      ],
      detailsTruncated: false,
    })
    // ...and the notice authorizes nothing.
    expect(value.stopEnabled).toBe(true)
    expect(value.loadEnabled).toBe(false)
    expect(value.terminal).toBe(false)
  })

  it('marks a truncated blank-cell notice without inventing details beyond the totals', () => {
    const value = shown(view({
      batch: status({
        members: [member({
          id: 's-0', ordinal: 0, filename: 'big.csv', status: IngestionMemberStatus.PREPARED,
          blank_numeric_cells: {
            affected_rows: 120,
            blank_cells: 260,
            columns: [
              { header: 'Tg', count: 110 },
              { header: 'TgDev', count: 100 },
            ],
            samples: [{ record_ordinal: 5, columns: ['Tg', 'TgDev'] }],
            details_truncated: true,
          },
        })],
        uploaded_members: 1,
        prepared_members: 1,
        progress: 50,
        status: IngestionBatchStatus.PREPARING,
      }),
    }))

    const [blank] = value.notices
    expect(blank.kind).toBe('blank_cells')
    expect(blank.blankCells?.detailsTruncated).toBe(true)
    // The exact totals survive the truncated details.
    expect(blank.message).toContain('120 records')
    expect(blank.message).toContain('260 blank numeric cells')
    expect(blank.message).toMatch(/more columns or records/i)
    // Only the bounded details that were sent are published.
    expect(blank.blankCells?.columns.map((column) => column.header)).toEqual(['Tg', 'TgDev'])
    expect(blank.blankCells?.samples.map((sample) => sample.recordOrdinal)).toEqual([5])
  })

  it('shows no blank-cell notice when the diagnostics are absent, null or empty', () => {
    const absent = shown(view({
      batch: status({
        members: [member({ id: 's-0', ordinal: 0, status: IngestionMemberStatus.PREPARED })],
        status: IngestionBatchStatus.PREPARING,
      }),
    }))
    const explicitNull = shown(view({
      batch: status({
        members: [member({
          id: 's-0', ordinal: 0, status: IngestionMemberStatus.PREPARED, blank_numeric_cells: null,
        })],
        status: IngestionBatchStatus.PREPARING,
      }),
    }))
    const empty = shown(view({
      batch: status({
        members: [member({
          id: 's-0', ordinal: 0, status: IngestionMemberStatus.PREPARED,
          blank_numeric_cells: {
            affected_rows: 0, blank_cells: 0, columns: [], samples: [], details_truncated: false,
          },
        })],
        status: IngestionBatchStatus.PREPARING,
      }),
    }))

    expect(absent.notices).toEqual([])
    expect(explicitNull.notices).toEqual([])
    // A zero total is no data-quality warning at all: nothing was affected.
    expect(empty.notices).toEqual([])
  })

  it('keeps the member diagnostics verbatim and renders no notice for a member that did not prepare', () => {
    const declared = shown(view({
      batch: status({
        members: [member({
          id: 's-0', ordinal: 0, status: IngestionMemberStatus.UPLOADED,
          blank_numeric_cells: BLANK_DIAGNOSTICS,
        })],
      }),
    }))

    // Nothing is claimed about a member the producer has not prepared.
    expect(declared.notices).toEqual([])
  })

  it('publishes no value or path slot in the notice evidence, only labels and ordinals', () => {
    const value = shown(view({
      batch: status({
        members: [member({
          id: 's-0', ordinal: 0, filename: 'theiss-part-8.csv',
          status: IngestionMemberStatus.PREPARED,
          blank_numeric_cells: BLANK_DIAGNOSTICS,
        })],
        status: IngestionBatchStatus.PREPARING,
      }),
    }))

    const [blank] = value.notices
    // The bounded evidence is exactly these fields: a new key would be a new
    // channel that could carry a cell value, so the shape is pinned.
    expect(Object.keys(blank.blankCells ?? {}).sort()).toEqual([
      'affectedRows', 'blankCells', 'columns', 'detailsTruncated', 'filename', 'memberId', 'samples',
    ])
    expect(Object.keys(blank.blankCells?.columns[0] ?? {}).sort()).toEqual(['count', 'header'])
    expect(Object.keys(blank.blankCells?.samples[0] ?? {}).sort()).toEqual(['columns', 'recordOrdinal'])
    // A member's display basename is the only file-shaped text; no directory.
    expect(blank.blankCells?.filename).toBe('theiss-part-8.csv')
    expect(blank.blankCells?.filename).not.toMatch(/[/\\]/)
  })

  it('reports the blank-cell notice beside a committed publication without changing it', () => {
    const value = shown(view({
      batch: status({
        status: IngestionBatchStatus.COMPLETED,
        members: [committedMember({
          id: 's-0', ordinal: 0, blank_numeric_cells: BLANK_DIAGNOSTICS,
        })],
        uploaded_members: 1,
        prepared_members: 1,
        progress: 100,
        result: {
          counts: { source_rows: 10, eligible_rows: 9, excluded_rows: 1, aggregate_rows: 4 },
          published_revision: 3,
          incoming_dates: [],
        },
        cleanup_status: IngestionCleanupStatus.COMPLETED,
      }),
    }))

    expect(value.completed).toBe(true)
    expect(value.result?.published_revision).toBe(3)
    expect(value.notices.map((entry) => entry.kind)).toEqual(['blank_cells'])
  })

  it('refuses a completed member or result the batch did not reach', () => {
    const earlyMember = view({
      batch: status({
        members: [committedMember({ id: 's-0', ordinal: 0 })],
      }),
    })
    const earlyResult = view({
      batch: status({
        status: IngestionBatchStatus.PREPARING,
        result: {
          counts: { source_rows: 1, eligible_rows: 1, excluded_rows: 0, aggregate_rows: 1 },
          published_revision: 1,
          incoming_dates: [],
        },
      }),
    })

    expect(earlyMember).toMatchObject({
      ok: false,
      reason: 'contradiction',
      contradictions: [{ kind: 'completed_member', memberId: 's-0' }],
    })
    expect(earlyResult).toMatchObject({
      ok: false,
      reason: 'contradiction',
      contradictions: [{ kind: 'result', memberId: null }],
    })
  })

  it('keeps cleanup failure separate from batch success and marks it terminal once settled', () => {
    const completedCleanup = shown(view({
      batch: status({
        status: IngestionBatchStatus.COMPLETED,
        members: [committedMember({ id: 's-0', ordinal: 0 })],
        progress: 100,
        cleanup_status: IngestionCleanupStatus.COMPLETED,
      }),
    }))
    const failedCleanup = shown(view({
      batch: status({
        status: IngestionBatchStatus.COMPLETED,
        members: [committedMember({ id: 's-0', ordinal: 0 })],
        progress: 100,
        cleanup_status: IngestionCleanupStatus.FAILED,
        cleanup_error: { code: 'INTERNAL_ERROR', detail: 'Staging cleanup will retry' },
      }),
    }))

    expect(completedCleanup.cleanup).toMatchObject({ status: 'completed', terminal: true, failure: null })
    expect(completedCleanup.cleanup.notice).toBeNull()
    expect(failedCleanup.completed).toBe(true)
    expect(failedCleanup.cleanup).toMatchObject({
      status: 'failed',
      terminal: true,
      failure: { code: 'INTERNAL_ERROR', detail: 'Staging cleanup will retry' },
    })
    expect(failedCleanup.cleanup.notice).toMatchObject({ kind: 'cleanup_failed', severity: 'warning' })
    expect(failedCleanup.notices.map((notice) => notice.kind)).toEqual(['cleanup_failed'])
    // A cleanup failure is retried by the producer, so it is not an action.
    expect(failedCleanup.loadEnabled).toBe(false)
    expect(failedCleanup.stopEnabled).toBe(false)
    expect(failedCleanup.retryable).toBe(true)
  })

  it('disables every action while cleanup is still running', () => {
    const value = shown(view({
      batch: status({
        status: IngestionBatchStatus.COMPLETED,
        members: [committedMember({ id: 's-0', ordinal: 0 })],
        progress: 100,
        cleanup_status: IngestionCleanupStatus.RUNNING,
      }),
    }))

    expect(value.cleanup).toMatchObject({ status: 'running', terminal: false })
    expect(value.loadEnabled).toBe(false)
    expect(value.stopEnabled).toBe(false)
    // Cleanup is reported separately and is not a batch failure.
    expect(value.cleanup.failure).toBeNull()
    expect(value.notices).toEqual([])
  })

  it('separates nullable delivery uncertainty from cleanup', () => {
    const unknown = shown(view({ batch: status({ delivery_uncertain: null }) }))
    const observed = shown(view({ batch: status({ delivery_uncertain: false }) }))
    const unverified = shown(view({ batch: status({ delivery_uncertain: true }) }))

    expect(unknown.delivery).toEqual({ state: 'unobserved' })
    expect(observed.delivery).toEqual({ state: 'observed' })
    expect(unverified.delivery).toEqual({ state: 'unverified' })
    // Unverified delivery is its own warning, never a cleanup problem.
    expect(unverified.notices.map((notice) => notice.kind)).toEqual(['delivery_unverified'])
    expect(unverified.cleanup.status).toBe('pending')
  })

  it('enables Load only for a current AWAITING_CONFIRMATION warning', () => {
    const stripping = status({
      status: IngestionBatchStatus.AWAITING_CONFIRMATION,
      warning_revision: 4,
      members: [member({ id: 's-0', ordinal: 0, status: IngestionMemberStatus.PREPARED })],
      uploaded_members: 1,
      prepared_members: 1,
    })
    const current = shown(view({ batch: stripping }))
    const stale = shown(view({ batch: stripping, currentGeneration: 2 }))
    const noWarning = shown(view({
      batch: status({ status: IngestionBatchStatus.AWAITING_CONFIRMATION, warning_revision: null }),
    }))

    expect(current.phase).toBe('awaiting_confirmation')
    expect(current.load).toEqual({ generation: 1, warning_revision: 4 })
    expect(current.loadEnabled).toBe(true)
    expect(isLoadEnabled(stripping)).toBe(true)
    expect(stale.load).toBeNull()
    expect(stale.loadEnabled).toBe(false)
    expect(isLoadEnabled(stripping, 2)).toBe(false)
    expect(noWarning.load).toBeNull()
    expect(noWarning.loadEnabled).toBe(false)
  })

  it('enables Stop when the producer can still cancel', () => {
    const admitting = status({ status: IngestionBatchStatus.ADMITTING })
    const publishing = status({ status: IngestionBatchStatus.PUBLISHING })
    const cancelled = status({ status: IngestionBatchStatus.CANCELLED })

    expect(isStopEnabled(admitting)).toBe(true)
    expect(isStopEnabled(publishing)).toBe(false)
    expect(isStopEnabled(cancelled)).toBe(false)
    expect(shown(view({ batch: admitting })).stopEnabled).toBe(true)

    const awaiting = shown(view({
      batch: status({
        status: IngestionBatchStatus.AWAITING_CONFIRMATION,
        warning_revision: 1,
      }),
    }))
    expect(awaiting.stopEnabled).toBe(true)
  })

  it('treats a higher generation as authoritative even when its progress is lower', () => {
    const lower = shown(view({
      batch: status({
        status: IngestionBatchStatus.PREPARING,
        generation: 3,
        members: [member({ id: 's-0', ordinal: 0, status: IngestionMemberStatus.UPLOADED })],
        uploaded_members: 1,
        progress: 40,
      }),
    }))
    const higher = shown(view({
      batch: status({
        status: IngestionBatchStatus.PREPARING,
        generation: 2,
        members: [member({ id: 's-0', ordinal: 0, status: IngestionMemberStatus.PREPARED })],
        uploaded_members: 1,
        prepared_members: 1,
        progress: 80,
      }),
    }))

    expect(lower.generation).toBe(3)
    expect(lower.server.percent).toBe(40)
    expect(higher.generation).toBe(2)
    expect(higher.server.percent).toBe(80)
    // Both are accepted as reported: generation ordering is the caller's fence,
    // and the projection never rewrites a lower progress upward.
    expect(lower.server.percent).toBeLessThan(higher.server.percent)
  })

  it('freezes the batch view immutably', () => {
    const batch = status({
      members: [
        member({
          id: 's-0', ordinal: 0, status: IngestionMemberStatus.FAILED,
          error: { code: 'FILE_PROCESSING_ERROR', detail: 'bad' },
        }),
      ],
    })
    const value = shown(view({ batch }))

    expect(Object.isFrozen(value)).toBe(true)
    expect(Object.isFrozen(value.members[0])).toBe(true)
    expect(Object.isFrozen(value.members[0].failure)).toBe(true)
    expect(Object.isFrozen(value.notices)).toBe(true)
    expect(Object.isFrozen(value.history[0])).toBe(true)
    // A later mutation of the caller's response cannot change the view.
    const detail = batch.members[0].error
    if (detail) detail.detail = 'mutated'
    expect(value.members[0].failure?.detail).toBe('bad')
  })
})

describe('load enablement follows the reducer across the warning window', () => {
  it('enables Load while the warning is owed and disables it once the acknowledgement is recorded', () => {
    const ready = shown(view({
      batch: status({
        status: IngestionBatchStatus.AWAITING_CONFIRMATION,
        generation: 3,
        warning_revision: 5,
        members: [member({ id: 's-0', ordinal: 0, status: IngestionMemberStatus.PREPARED })],
      }),
    }))

    expect(ready.loadEnabled).toBe(true)

    const acknowledged = shown(view({
      batch: status({
        status: IngestionBatchStatus.QUEUED,
        generation: 4,
        warning_revision: null,
        members: [member({ id: 's-0', ordinal: 0, status: IngestionMemberStatus.PREPARED })],
      }),
    }))

    expect(acknowledged.loadEnabled).toBe(false)
    expect(isLoadEnabled(status({ status: IngestionBatchStatus.QUEUED, generation: 4 }))).toBe(false)
  })

  it('never reports a transfer of 100 as complete for a member the server has not accepted', () => {
    expect(isTransferred(IngestionMemberStatus.DECLARED)).toBe(false)
    expect(isTransferred(IngestionMemberStatus.UPLOADED)).toBe(true)
    expect(isTransferred(IngestionMemberStatus.PREPARING)).toBe(true)
    expect(isTransferred(IngestionMemberStatus.PREPARED)).toBe(true)
    expect(isTransferred(IngestionMemberStatus.COMPLETED)).toBe(true)
    expect(isTransferred(IngestionMemberStatus.FAILED)).toBe(false)
  })
})

describe('status coverage guards', () => {
  it('maps every batch status member to a code and a phase', () => {
    const expected: Record<string, [BatchStatusCode, BatchViewSuccess['phase']]> = {
      admitting: ['ok', 'admitting'],
      queued: ['ok', 'queued'],
      preparing: ['ok', 'preparing'],
      awaiting_confirmation: ['ok', 'awaiting_confirmation'],
      publishing: ['ok', 'publishing'],
      completed: ['ok', 'completed'],
      failed: ['failed', 'failed'],
      cancelled: ['cancelled', 'cancelled'],
      expired: ['expired', 'expired'],
    }

    expect(Object.keys(expected).sort()).toEqual(Object.values(IngestionBatchStatus).sort())
    for (const [literal, [code, phase]] of Object.entries(expected)) {
      const decoded = decodeBatchStatusCode(literal as IngestionBatchStatus)
      expect(decoded, `batch status ${literal}`).toMatchObject({ code, phase })
      if (phase === 'completed' || phase === 'failed' || phase === 'cancelled' || phase === 'expired') {
        expect(decoded.terminal, `terminal ${literal}`).toBe(true)
      } else {
        expect(decoded.terminal, `non-terminal ${literal}`).toBe(false)
      }
    }
  })

  it('maps every member status member to a code and a transferred flag', () => {
    const expected: Record<string, [IngestionMemberStatus, BatchStatusCode, boolean]> = {
      declared: [IngestionMemberStatus.DECLARED, 'ok', false],
      uploaded: [IngestionMemberStatus.UPLOADED, 'ok', true],
      preparing: [IngestionMemberStatus.PREPARING, 'ok', true],
      prepared: [IngestionMemberStatus.PREPARED, 'ok', true],
      completed: [IngestionMemberStatus.COMPLETED, 'ok', true],
      failed: [IngestionMemberStatus.FAILED, 'failed', false],
    }

    expect(Object.keys(expected).sort()).toEqual(Object.values(IngestionMemberStatus).sort())
    for (const [literal, [batch, code, transferred]] of Object.entries(expected)) {
      const decoded = decodeMemberStatusCode(literal as IngestionMemberStatus)
      expect(decoded, `member status ${literal}`).toMatchObject({ code, transferred })
      expect(decoded.member).toBe(batch)
    }
  })

  it('agrees with the production projection that each batch status is terminal or not', () => {
    const terminal = [
      IngestionBatchStatus.COMPLETED,
      IngestionBatchStatus.FAILED,
      IngestionBatchStatus.CANCELLED,
      IngestionBatchStatus.EXPIRED,
    ]
    for (const literal of Object.values(IngestionBatchStatus)) {
      expect(isBatchTerminal(literal), `batch status ${literal}`).toBe(terminal.some((value) => value === literal))
    }
    expect(Object.values(IngestionBatchStatus).filter((value) => isBatchTerminal(value)).sort())
      .toEqual([...terminal].sort())
  })

  it('never claims a transfer percentage for a cancelled batch or an unpublished expired batch', () => {
    const cancelled = shown(view({
      batch: status({
        status: IngestionBatchStatus.CANCELLED,
        members: [member({ id: 's-0', ordinal: 0, status: IngestionMemberStatus.UPLOADED })],
        uploaded_members: 1,
      }),
    }))
    const expired = shown(view({
      batch: status({
        status: IngestionBatchStatus.EXPIRED,
        members: [member({ id: 's-0', ordinal: 0, status: IngestionMemberStatus.UPLOADED })],
        uploaded_members: 1,
      }),
    }))

    for (const value of [cancelled, expired]) {
      // A terminal non-completed batch has no transfer percentage to report...
      expect(value.transfer).toMatchObject({ mode: 'unestablished' })
      expect(value.transfer).not.toHaveProperty('percent')
      // ...so the single progress line says exactly that, and never claims a
      // server fact it does not know.
      expect(value.progressLabel).toBe(UNESTABLISHED_TRANSFER_LABEL)
      expect(value.progressLabel).toMatch(/no transfer percentage/i)
      expect(value.progressLabel).not.toMatch(/server progress unavailable/i)
      expect(value.progressLabel).not.toMatch(/\d+%/)
      // The recorded member transfer evidence is untouched.
      expect(value.members[0].transferred).toBe(true)
      expect(value.result).toBeNull()
    }
  })

  it('keeps the authoritative record of an expired batch that already published', () => {
    const committed = {
      counts: { source_rows: 4, eligible_rows: 4, excluded_rows: 0, aggregate_rows: 44 },
      published_revision: 7,
      incoming_dates: ['2024-01-10'],
    }
    const value = shown(view({
      batch: status({
        status: IngestionBatchStatus.EXPIRED,
        members: [committedMember({ id: 's-0', ordinal: 0 })],
        uploaded_members: 1,
        prepared_members: 1,
        progress: 100,
        result: committed,
      }),
    }))

    // The publication that was committed before expiry is not hidden.
    expect(value.result?.published_revision).toBe(7)
    expect(value.transfer).toMatchObject({ mode: 'authoritative', percent: 100, complete: true })
    expect(value.server.percent).toBe(100)
    // Expired is not completed: the outcome stays distinguishable.
    expect(value.completed).toBe(false)
    expect(value.phase).toBe('expired')
  })

  it('uses the recorded progress of an expired batch that already published below 100', () => {
    const committed = {
      counts: { source_rows: 4, eligible_rows: 4, excluded_rows: 0, aggregate_rows: 44 },
      published_revision: 7,
      incoming_dates: ['2024-01-10'],
    }
    // No local byte sample: the only transfer evidence is the recorded progress.
    const value = shown(view({
      batch: status({
        status: IngestionBatchStatus.EXPIRED,
        members: [committedMember({ id: 's-0', ordinal: 0 })],
        uploaded_members: 1,
        prepared_members: 1,
        progress: 75,
        result: committed,
      }),
    }))

    // The recorded producer percentage is kept, not flattened to the generic
    // terminal 0% the batch never reported.
    expect(value.transfer).toMatchObject({ mode: 'authoritative', percent: 75 })
    expect(value.transfer).not.toHaveProperty('mode', 'unestablished')
    expect(value.server.percent).toBe(75)
    // No local ledger exists, so the recorded ratio is the server channel alone;
    // it is never relabelled as a transfer percentage.
    expect(value.progressLabel).toBe('server 75%')
    // The committed evidence and the terminal expired outcome survive.
    expect(value.result?.counts.eligible_rows).toBe(4)
    expect(value.result?.published_revision).toBe(7)
    expect(value.completed).toBe(false)
    expect(value.phase).toBe('expired')
    expect(value.terminal).toBe(true)
  })

  it('keeps the transfer percentage for completed and failed batches', () => {
    const completed = shown(view({
      batch: status({
        status: IngestionBatchStatus.COMPLETED,
        members: [committedMember({ id: 's-0', ordinal: 0 })],
        uploaded_members: 1,
        prepared_members: 1,
        progress: 100,
        result: {
          counts: { source_rows: 10, eligible_rows: 8, excluded_rows: 2, aggregate_rows: 4 },
          published_revision: 1,
          incoming_dates: [],
        },
      }),
    }))
    const failed = shown(view({
      batch: status({
        status: IngestionBatchStatus.FAILED,
        error: { code: 'PROCESSING_FAILED', detail: 'Batch preparation failed' },
      }),
    }))

    expect(completed.transfer).toMatchObject({ mode: 'authoritative', percent: 100, complete: true })
    expect(completed.progressLabel).toBe('server 100%')
    expect(failed.transfer).toMatchObject({ mode: 'authoritative', percent: 0, complete: false })
    expect(failed.progressLabel).toBe('server 0%')
  })

  it('keeps the recorded progress of a failed batch that stopped below 100', () => {
    // No local byte sample: the recorded producer progress is the only evidence.
    const value = shown(view({
      batch: status({
        status: IngestionBatchStatus.FAILED,
        progress: 50,
        uploaded_members: 1,
        error: { code: 'PROCESSING_FAILED', detail: 'Batch preparation failed' },
      }),
    }))

    // A failed batch is authoritative from its own progress, not flattened to 0%.
    expect(value.transfer).toMatchObject({ mode: 'authoritative', percent: 50, complete: false })
    expect(value.server.percent).toBe(50)
    expect(value.progressLabel).toBe('server 50%')
    // The failure itself is unchanged: a server failure is not a completion.
    expect(value.phase).toBe('failed')
    expect(value.code).toBe('failed')
    expect(value.completed).toBe(false)
    expect(value.failure.detail).toBe('Batch preparation failed')
  })

  it('keeps the committed publication revision untouched when a batch is cancelled', () => {
    const committed = {
      counts: { source_rows: 4, eligible_rows: 4, excluded_rows: 0, aggregate_rows: 44 },
      published_revision: 1,
      incoming_dates: ['2024-01-10'],
    }
    // Establish a KNOWN non-null revision first: the synthetic fixture the
    // rehearsal (083) published is revision 1.
    const published = shown(view({
      batch: status({
        status: IngestionBatchStatus.COMPLETED,
        members: [committedMember({ id: 's-0', ordinal: 0 })],
        uploaded_members: 1,
        prepared_members: 1,
        progress: 100,
        result: committed,
      }),
    }))
    const revisionBefore: number | null = published.result?.published_revision ?? null
    expect(revisionBefore).toBe(1)

    // A cancel is only accepted before PUBLISHING, so the cancelled report
    // carries no result at all: `null` is the authoritative "nothing published".
    const cancelled = shown(view({
      batch: status({
        status: IngestionBatchStatus.CANCELLED,
        members: [member({ id: 's-0', ordinal: 0, status: IngestionMemberStatus.PREPARED })],
        uploaded_members: 1,
        prepared_members: 1,
        progress: 75,
        result: null,
      }),
    }))

    // Nothing new is published: the known revision survives the cancel and the
    // cancelled view never invents a result over it.
    expect(cancelled.result).toBeNull()
    expect(cancelled.transfer).toMatchObject({ mode: 'unestablished' })
    expect(cancelled.completed).toBe(false)
    expect(published.result?.published_revision).toBe(revisionBefore)
  })

  it('does not report a terminal batch as a fresh transfer', () => {
    for (const literal of ['completed', 'cancelled', 'expired', 'failed'] as const) {
      const batch = status({ status: literal })
      const value = view({ batch })
      if (!value.ok) throw new Error(`terminal ${literal} must project`)
      // No terminal state is an in-flight local transfer.
      expect(value.transfer.mode, `mode ${literal}`).not.toBe('local')
    }
  })
})

/**
 * Every member prepared is not every member published: the producer's progress
 * stops rising once preparation is done, while publication can still take most
 * of the run. These cases pin the presentation rule for that window and the
 * states that must NOT adopt it.
 */
describe('finalization presentation', () => {
  /** `count` members whose preparation evidence the producer reported. */
  function preparedMembers(count: number): BatchMemberStatus[] {
    return Array.from({ length: count }, (_, ordinal) => member({
      id: `s-${String(ordinal)}`,
      ordinal,
      status: IngestionMemberStatus.PREPARED,
    }))
  }

  it('presents an all-prepared PREPARING report as an indeterminate finalization', () => {
    const value = shown(view({
      batch: status({
        status: IngestionBatchStatus.PREPARING,
        members: preparedMembers(35),
        uploaded_members: 35,
        prepared_members: 35,
        progress: 99,
      }),
    }))

    const presentation = resolveFinalizationPresentation(value)
    if (!presentation.finalizing) throw new Error('expected a finalizing presentation')

    expect(presentation.serverPercent).toBeNull()
    expect(presentation.notice).toContain('prepared')
    expect(presentation.notice).not.toContain('99')
    expect(presentation.notice).not.toMatch(/\d+\s*%/)
    expect(presentation.notice).toMatch(/not measured/i)
    // The server percentage is not claimed, and it is not relabelled as a
    // transfer percentage either: this report carries no local byte ledger, so
    // no transfer percentage is established. The old `Transfer 99%` line came
    // from `batch.progress` and must not survive.
    expect(presentation.progressLine).toBe(UNESTABLISHED_TRANSFER_LABEL)
    expect(presentation.progressLine).not.toMatch(/Transfer \d+%/)
    expect(presentation.progressLine).not.toContain('server 99%')
    expect(presentation.progressLine).not.toContain('99')
    expect(Object.isFrozen(presentation)).toBe(true)
  })

  it('presents an all-prepared PUBLISHING report the same way', () => {
    const value = shown(view({
      batch: status({
        status: IngestionBatchStatus.PUBLISHING,
        members: preparedMembers(35),
        uploaded_members: 35,
        prepared_members: 35,
        progress: 99,
      }),
    }))

    const presentation = resolveFinalizationPresentation(value)
    if (!presentation.finalizing) throw new Error('expected a finalizing presentation')

    expect(presentation.serverPercent).toBeNull()
    expect(presentation.notice).toContain('prepared')
    expect(presentation.notice).not.toContain('99')
    expect(presentation.progressLine).toBe(UNESTABLISHED_TRANSFER_LABEL)
    expect(presentation.progressLine).not.toMatch(/Transfer \d+%/)
  })

  it('keeps a genuine local transfer percentage while finalizing, without the server number', () => {
    const value = shown(view({
      batch: status({
        status: IngestionBatchStatus.PREPARING,
        members: preparedMembers(35),
        uploaded_members: 35,
        prepared_members: 35,
        progress: 99,
      }),
      // The lane's own byte ledger: every member's bytes left the client.
      transfer: { percent: 100 },
    }))

    const presentation = resolveFinalizationPresentation(value)
    if (!presentation.finalizing) throw new Error('expected a finalizing presentation')

    expect(presentation.serverPercent).toBeNull()
    // A measured transfer is allowed to survive; the server ratio is not.
    expect(presentation.progressLine).toBe('Transfer 100%')
    expect(presentation.progressLine).not.toContain('99')
  })

  it('keeps the authoritative server percentage while one member is still preparing', () => {
    const members = preparedMembers(35)
    members[34] = member({ id: 's-34', ordinal: 34, status: IngestionMemberStatus.PREPARING })
    const value = shown(view({
      batch: status({
        status: IngestionBatchStatus.PREPARING,
        members,
        uploaded_members: 35,
        prepared_members: 34,
        progress: 99,
      }),
    }))

    const presentation = resolveFinalizationPresentation(value)
    if (presentation.finalizing) throw new Error('expected an authoritative presentation')

    expect(presentation.serverPercent).toBe(99)
    expect(presentation.notice).toBeNull()
    expect(presentation.progressLine).toBe(value.progressLabel)
    expect(presentation.progressLine).toContain('server 99%')
    expect(Object.isFrozen(presentation)).toBe(true)
  })

  it('leaves an all-prepared AWAITING_CONFIRMATION report to its own confirmation flow', () => {
    const value = shown(view({
      batch: status({
        status: IngestionBatchStatus.AWAITING_CONFIRMATION,
        members: preparedMembers(35),
        uploaded_members: 35,
        prepared_members: 35,
        progress: 99,
      }),
    }))

    const presentation = resolveFinalizationPresentation(value)
    if (presentation.finalizing) throw new Error('expected an authoritative presentation')

    expect(presentation.notice).toBeNull()
    expect(presentation.serverPercent).toBe(99)
  })

  it('leaves a completed report at its committed 100 percent', () => {
    const value = shown(view({
      batch: status({
        status: IngestionBatchStatus.COMPLETED,
        members: [
          committedMember({ id: 's-0', ordinal: 0 }),
          committedMember({ id: 's-1', ordinal: 1 }),
        ],
        uploaded_members: 2,
        prepared_members: 2,
        progress: 100,
        result: {
          counts: { source_rows: 10, eligible_rows: 8, excluded_rows: 2, aggregate_rows: 4 },
          published_revision: 1,
          incoming_dates: [],
        },
      }),
    }))

    const presentation = resolveFinalizationPresentation(value)
    if (presentation.finalizing) throw new Error('expected a committed presentation')

    expect(presentation.serverPercent).toBe(100)
    expect(presentation.notice).toBeNull()
    expect(presentation.progressLine).toBe(value.progressLabel)
  })

  it.each([
    IngestionBatchStatus.FAILED,
    IngestionBatchStatus.EXPIRED,
    IngestionBatchStatus.CANCELLED,
  ])('never presents a terminal %s report as an active finalization', (terminal) => {
    const value = shown(view({
      batch: status({
        status: terminal,
        members: preparedMembers(2),
        uploaded_members: 2,
        prepared_members: 2,
        progress: 99,
      }),
    }))

    const presentation = resolveFinalizationPresentation(value)
    expect(presentation.finalizing).toBe(false)
    if (presentation.finalizing) return
    expect(presentation.notice).toBeNull()
    expect(presentation.serverPercent).toBe(value.server.percent)
    expect(presentation.progressLine).toBe(value.progressLabel)
  })

  it('does not fabricate a stage from empty or inconsistent count evidence', () => {
    const empty = shown(view({
      batch: status({
        status: IngestionBatchStatus.PREPARING,
        members: [],
        uploaded_members: 0,
        prepared_members: 0,
        progress: 99,
      }),
    }))
    const overPrepared = shown(view({
      batch: status({
        status: IngestionBatchStatus.PREPARING,
        members: [member({ id: 's-0', ordinal: 0, status: IngestionMemberStatus.PREPARED })],
        uploaded_members: 1,
        prepared_members: 2,
        progress: 99,
      }),
    }))

    expect(resolveFinalizationPresentation(empty).finalizing).toBe(false)
    expect(resolveFinalizationPresentation(overPrepared).finalizing).toBe(false)
  })
})

/**
 * The server's authoritative stage vocabulary drives the presentation once it
 * exists. Every duration is measured: the server's own span instants plus the
 * local tick since this observation, never an estimate. Without a `stage` the
 * pre-existing 178 presentation is the fallback.
 */
describe('stage presentation', () => {
  const OBSERVED_AT = Date.UTC(2026, 0, 1)
  // The producing clock at the observation: 25 s after admission, 5 s into
  // finalization. `view.at` is the injected clock read for the same observation.
  const SERVER_TIME = '2026-01-01T00:00:25.000Z'

  function staged(overrides: Partial<BatchStatus> = {}): BatchViewSuccess {
    return shown(view({
      batch: status({
        status: IngestionBatchStatus.PREPARING,
        server_time: SERVER_TIME,
        stage: 'finalizing',
        stage_started_at: '2026-01-01T00:00:20.000Z',
        stages: [
          { stage: 'admitting', started_at: '2026-01-01T00:00:00.000Z', ended_at: '2026-01-01T00:00:05.000Z' },
          { stage: 'queued', started_at: '2026-01-01T00:00:05.000Z', ended_at: '2026-01-01T00:00:10.000Z' },
          { stage: 'preparing', started_at: '2026-01-01T00:00:10.000Z', ended_at: '2026-01-01T00:00:20.000Z' },
          { stage: 'finalizing', started_at: '2026-01-01T00:00:20.000Z', ended_at: null },
        ],
        created_at: '2026-01-01T00:00:00.000Z',
        attempts: 1,
        ...overrides,
      }),
    }))
  }

  it('names the current stage and ticks its elapsed locally from the observation anchor', () => {
    const value = staged()
    const atObservation = resolveStagePresentation(value, OBSERVED_AT)
    const thirtySecondsLater = resolveStagePresentation(value, OBSERVED_AT + 30_000)

    expect(atObservation.hasStage).toBe(true)
    expect(atObservation.label).toBe('Server: finalizing publication')
    // 25 s observed - 20 s stage start.
    expect(atObservation.currentElapsedMs).toBe(5_000)
    // The local tick adds exactly the time since this observation, with no read.
    expect(thirtySecondsLater.currentElapsedMs).toBe(35_000)
    expect(thirtySecondsLater.overallElapsedMs).toBe(55_000)
  })

  it('freezes completed stage durations from the server instants and leaves the current one open', () => {
    const presentation = resolveStagePresentation(staged(), OBSERVED_AT + 5_000)

    const byStage = new Map(presentation.completed.map((span) => [span.stage, span]))
    expect(byStage.get('admitting')?.durationMs).toBe(5_000)
    expect(byStage.get('admitting')?.complete).toBe(true)
    expect(byStage.get('queued')?.durationMs).toBe(5_000)
    expect(byStage.get('preparing')?.durationMs).toBe(10_000)
    // The open finalizing span is not a completed duration: it is the current
    // stage, whose elapsed time ticks with the local clock.
    expect(byStage.has('finalizing')).toBe(false)
    expect(presentation.currentElapsedMs).toBe(10_000)
  })

  it('falls back to the exactly pre-existing presentation when the server published no stage', () => {
    const value = shown(view({ batch: status({ status: IngestionBatchStatus.PREPARING }) }))
    const presentation = resolveStagePresentation(value, OBSERVED_AT + 60_000)

    expect(presentation).toMatchObject({
      hasStage: false,
      label: null,
      currentElapsedMs: null,
      overallElapsedMs: null,
      completed: [],
    })
  })

  it('keeps a terminal stage frozen at the finished instant', () => {
    const value = staged({
      status: IngestionBatchStatus.AWAITING_CONFIRMATION,
      stage: 'awaiting_confirmation',
      stage_started_at: '2026-01-01T00:00:20.000Z',
      finished_at: null,
      stages: [
        { stage: 'preparing', started_at: '2026-01-01T00:00:00.000Z', ended_at: '2026-01-01T00:00:20.000Z' },
        { stage: 'awaiting_confirmation', started_at: '2026-01-01T00:00:20.000Z', ended_at: null },
      ],
    })
    // The current pause is measured, not invented: confirming is user think-time.
    // 25 s observed + 90 s local tick - 20 s pause start.
    expect(resolveStagePresentation(value, OBSERVED_AT + 90_000).currentElapsedMs).toBe(95_000)
  })

  it('formats a measured duration without inventing precision', () => {
    expect(formatDuration(0)).toBe('0s')
    expect(formatDuration(999)).toBe('0s')
    expect(formatDuration(5_000)).toBe('5s')
    expect(formatDuration(65_000)).toBe('1m 05s')
    expect(formatDuration(3_725_000)).toBe('1h 02m')
  })

  it('keeps terminal closed spans when the server published no current stage', () => {
    const batch = status({
      status: IngestionBatchStatus.COMPLETED,
      server_time: '2026-01-01T00:00:50.000Z',
      created_at: '2026-01-01T00:00:00.000Z',
      finished_at: '2026-01-01T00:00:50.000Z',
      stage: null,
      stage_started_at: null,
      stages: [
        { stage: 'admitting', started_at: '2026-01-01T00:00:00.000Z', ended_at: '2026-01-01T00:00:10.000Z' },
        { stage: 'queued', started_at: '2026-01-01T00:00:10.000Z', ended_at: '2026-01-01T00:00:15.000Z' },
        { stage: 'preparing', started_at: '2026-01-01T00:00:15.000Z', ended_at: '2026-01-01T00:00:40.000Z' },
        { stage: 'finalizing', started_at: '2026-01-01T00:00:40.000Z', ended_at: '2026-01-01T00:00:50.000Z' },
      ],
      attempts: 1,
    })
    const value = shown(view({ batch }))
    const presentation = resolveStagePresentation(value, OBSERVED_AT + 30_000)

    expect(presentation.hasStage).toBe(true)
    expect(presentation.label).toBeNull()
    expect(presentation.currentElapsedMs).toBeNull()
    expect(presentation.completed.map((stage) => [stage.stage, stage.durationMs])).toEqual([
      ['admitting', 10_000],
      ['queued', 5_000],
      ['preparing', 25_000],
      ['finalizing', 10_000],
    ])
    expect(presentation.overallElapsedMs).toBe(50_000)
  })

  it('freezes active stage elapsed at the observation anchor when the signal is not healthy', () => {
    const value = staged()

    expect(resolveStagePresentation(value, OBSERVED_AT + 30_000, 'healthy').currentElapsedMs)
      .toBe(35_000)
    const stale = resolveStagePresentation(value, OBSERVED_AT + 30_000, 'transient')
    expect(stale.hasStage).toBe(true)
    expect(stale.currentElapsedMs).toBe(5_000)
    expect(stale.overallElapsedMs).toBe(25_000)
    expect(resolveStagePresentation(value, OBSERVED_AT + 30_000, null).currentElapsedMs)
      .toBe(5_000)
  })
})

/**
 * The typed Import Monitor projection consumes only the accepted view, the
 * retained draft/transfer ledger and the observation snapshot. Every case is a
 * pure function of those inputs and the injected clock.
 */
describe('import monitor projection', () => {
  const OBSERVED_AT = Date.UTC(2026, 0, 1)
  const SERVER_TIME = '2026-01-01T00:00:25.000Z'

  function sizedFile(name: string, size: number): File {
    return new File([new Uint8Array(size)], name, { type: 'text/csv' })
  }

  function admittedDraft(file: File, index: number): BatchDraftMember {
    const admitted = draftFileMember(DASHBOARD_ID, file, index, { now: () => 0 }, policy())
    if (!admitted.ok) throw new Error('expected the test file to be admitted')
    return admitted.member
  }

  function monitorSnapshot(
    overrides: Partial<ImportMonitorSnapshotInput> = {},
  ): ImportMonitorSnapshotInput {
    return {
      view: null,
      draft: [],
      transfer: [],
      observation: { signal: 'healthy', stop: null, reads: 1, retries: 0 },
      ...overrides,
    }
  }

  function projected(
    batch: BatchStatus,
    snapshotOverrides: Partial<ImportMonitorSnapshotInput> = {},
    now = OBSERVED_AT,
  ) {
    const snapshot = monitorSnapshot({ view: shown(view({ batch })), ...snapshotOverrides })
    return resolveImportMonitor(snapshot, now)
  }

  function stagedBatch(overrides: Partial<BatchStatus> = {}): BatchStatus {
    return status({
      status: IngestionBatchStatus.PREPARING,
      server_time: SERVER_TIME,
      stage: 'finalizing',
      stage_started_at: '2026-01-01T00:00:20.000Z',
      stages: [
        { stage: 'admitting', started_at: '2026-01-01T00:00:00.000Z', ended_at: '2026-01-01T00:00:05.000Z' },
        { stage: 'queued', started_at: '2026-01-01T00:00:05.000Z', ended_at: '2026-01-01T00:00:10.000Z' },
        { stage: 'preparing', started_at: '2026-01-01T00:00:10.000Z', ended_at: '2026-01-01T00:00:20.000Z' },
        { stage: 'finalizing', started_at: '2026-01-01T00:00:20.000Z', ended_at: null },
      ],
      created_at: '2026-01-01T00:00:00.000Z',
      attempts: 1,
      ...overrides,
    })
  }

  it('projects one stable row per selected or authoritative member without basename identity', () => {
    const first = admittedDraft(sizedFile('part.csv', 5), 0)
    const second = admittedDraft(sizedFile('part.csv', 7), 1)
    const batch = status({
      status: IngestionBatchStatus.COMPLETED,
      members: [
        member({
          id: 'm-0', ordinal: 0, filename: 'part.csv',
          status: IngestionMemberStatus.COMPLETED, compressed_bytes: 4,
        }),
        member({
          id: 'm-1', ordinal: 1, filename: 'part.csv',
          status: IngestionMemberStatus.COMPLETED, compressed_bytes: 6,
        }),
      ],
      uploaded_members: 2,
      prepared_members: 2,
    })
    const projection = projected(batch, {
      draft: [first, second],
      transfer: [
        { ordinal: 0, draftId: first.id, memberId: 'm-0', state: 'transferred', percent: 100 },
        { ordinal: 1, draftId: second.id, memberId: 'm-1', state: 'transferred', percent: 100 },
      ],
    })

    expect(projection.rows.map((row) => [
      row.ordinal, row.memberId, row.filename, row.selectedBytes, row.storedBytes, row.draftId,
    ])).toEqual([
      [0, 'm-0', 'part.csv', 5, 4, first.id],
      [1, 'm-1', 'part.csv', 7, 6, second.id],
    ])
    expect(new Set(projection.rows.map((row) => row.key)).size).toBe(2)
    expect(projection.rows.map((row) => row.transfer.state)).toEqual(['completed', 'completed'])
    expect(projection.rows.map((row) => row.preparation.state)).toEqual(['completed', 'completed'])
    expect(projection.bytes.selected).toEqual({ bytes: 12, complete: true, observed: 2, total: 2 })
    expect(projection.bytes.stored).toEqual({ bytes: 10, complete: true, observed: 2, total: 2 })
  })

  it('keeps selected and stored totals distinct and shows no partial stored total as complete', () => {
    const draft = admittedDraft(sizedFile('partial.csv', 5), 0)
    const batch = status({
      status: IngestionBatchStatus.PREPARING,
      members: [
        member({ id: 'm-0', ordinal: 0, status: IngestionMemberStatus.UPLOADED, compressed_bytes: 4 }),
        member({ id: 'm-1', ordinal: 1, status: IngestionMemberStatus.DECLARED }),
      ],
      uploaded_members: 1,
      prepared_members: 0,
    })
    const projection = projected(batch, {
      draft: [draft],
      transfer: [
        { ordinal: 0, draftId: draft.id, memberId: 'm-0', state: 'transferred', percent: 100 },
      ],
    })

    expect(projection.rows).toHaveLength(2)
    expect(projection.rows.map((row) => row.selectedBytes)).toEqual([5, null])
    expect(projection.rows.map((row) => row.storedBytes)).toEqual([4, null])
    expect(projection.bytes.selected).toEqual({ bytes: null, complete: false, observed: 1, total: 2 })
    expect(projection.bytes.stored).toEqual({ bytes: null, complete: false, observed: 1, total: 2 })
    expect(projection.rows[1].transfer).toMatchObject({ state: 'unavailable', local: false })
  })

  it('treats absent or null observed bytes as unavailable, never zero', () => {
    const batch = status({
      status: IngestionBatchStatus.COMPLETED,
      members: [
        member({ id: 'm-0', ordinal: 0, status: IngestionMemberStatus.COMPLETED, compressed_bytes: 333 }),
        member({ id: 'm-1', ordinal: 1, status: IngestionMemberStatus.COMPLETED, compressed_bytes: null }),
        member({ id: 'm-2', ordinal: 2, status: IngestionMemberStatus.COMPLETED }),
      ],
      uploaded_members: 3,
      prepared_members: 3,
    })
    const projection = projected(batch)

    expect(projection.rows.map((row) => row.storedBytes)).toEqual([333, null, null])
    expect(projection.bytes.stored).toEqual({ bytes: null, complete: false, observed: 1, total: 3 })
    expect(projection.bytes.selected).toEqual({ bytes: null, complete: false, observed: 0, total: 3 })
  })

  it('projects a selected draft without an authoritative member without inventing server state', () => {
    const draft = admittedDraft(sizedFile('selected.csv', 9), 0)
    const snapshot = monitorSnapshot({ draft: [draft] })
    const projection = resolveImportMonitor(snapshot, OBSERVED_AT)

    expect(projection.batchId).toBeNull()
    expect(projection.status).toBeNull()
    expect(projection.counts).toBeNull()
    expect(projection.publication.state).toBe('unavailable')
    expect(projection.rows).toHaveLength(1)
    expect(projection.rows[0]).toMatchObject({
      memberId: null,
      draftId: draft.id,
      ordinal: 0,
      filename: 'selected.csv',
      selectedBytes: 9,
      storedBytes: null,
      counts: null,
      failure: null,
    })
    expect(projection.rows[0].transfer).toMatchObject({
      state: 'pending', percent: null, local: true, serverConfirmed: false,
    })
    expect(projection.rows[0].preparation).toMatchObject({
      state: 'pending', status: null, transferred: false, elapsedMs: null,
    })
    expect(projection.bytes.selected).toEqual({ bytes: 9, complete: true, observed: 1, total: 1 })
    expect(projection.bytes.stored).toEqual({ bytes: null, complete: false, observed: 0, total: 1 })
  })

  it('keeps transfer and preparation distinct across active, failure and restored states', () => {
    const draft = admittedDraft(sizedFile('one.csv', 5), 0)
    const activeBatch = status({
      status: IngestionBatchStatus.PREPARING,
      members: [member({ id: 'm-0', ordinal: 0, status: IngestionMemberStatus.UPLOADED })],
      uploaded_members: 1,
      prepared_members: 0,
    })
    const active = projected(activeBatch, {
      draft: [draft],
      transfer: [
        { ordinal: 0, draftId: draft.id, memberId: 'm-0', state: 'uploading', percent: 40 },
      ],
    })
    expect(active.rows[0].transfer).toMatchObject({
      state: 'active', percent: 40, local: true, serverConfirmed: true,
    })
    expect(active.rows[0].preparation).toMatchObject({
      state: 'pending', status: IngestionMemberStatus.UPLOADED, transferred: true,
    })

    const failedBatch = status({
      status: IngestionBatchStatus.FAILED,
      members: [
        member({
          id: 'm-0', ordinal: 0, status: IngestionMemberStatus.FAILED,
          error: { code: ErrorCode.PROCESSING_FAILED, detail: 'member refused' },
          compressed_bytes: 4,
        }),
      ],
      uploaded_members: 1,
      prepared_members: 0,
    })
    const failed = projected(failedBatch, {
      draft: [draft],
      transfer: [
        { ordinal: 0, draftId: draft.id, memberId: 'm-0', state: 'failed', percent: 30 },
      ],
    })
    expect(failed.rows[0].transfer).toMatchObject({
      state: 'failed', percent: 30, local: true, serverConfirmed: false,
    })
    expect(failed.rows[0].preparation.state).toBe('failed')
    expect(failed.rows[0].storedBytes).toBe(4)
    expect(failed.rows[0].failure).toEqual({
      code: ErrorCode.PROCESSING_FAILED,
      detail: 'member refused',
    })

    const restored = projected(activeBatch)
    expect(restored.rows[0].transfer).toMatchObject({
      state: 'unavailable', percent: null, local: false, serverConfirmed: true,
    })
    expect(restored.rows[0].selectedBytes).toBeNull()
  })

  it('reports attempts as the recorded claim count including the current claim with no per-attempt history', () => {
    const batch = status({
      status: IngestionBatchStatus.PREPARING,
      attempts: 2,
      stage: 'preparing',
      stage_started_at: '2026-01-01T00:00:10.000Z',
      stages: [
        { stage: 'admitting', started_at: '2026-01-01T00:00:00.000Z', ended_at: '2026-01-01T00:00:05.000Z' },
        { stage: 'preparing', started_at: '2026-01-01T00:00:10.000Z', ended_at: null },
      ],
      created_at: '2026-01-01T00:00:00.000Z',
    })
    const projection = projected(batch)

    expect(projection.attempts).toEqual({
      recorded: 2,
      multipleClaims: true,
      pastAttemptTimingsAvailable: false,
      spansFormCompleteAttemptHistory: false,
      confirmationPauseCaveat: 'preserved_confirmation_pause_possible',
    })
    const single = projected(status({ attempts: null }))
    expect(single.attempts.recorded).toBeNull()
    expect(single.attempts.multipleClaims).toBe(false)
  })

  it('reads terminal closed spans independently of the current stage and freezes their durations', () => {
    const batch = status({
      status: IngestionBatchStatus.COMPLETED,
      server_time: '2026-01-01T00:00:50.000Z',
      created_at: '2026-01-01T00:00:00.000Z',
      finished_at: '2026-01-01T00:00:50.000Z',
      stage: null,
      stage_started_at: null,
      stages: [
        { stage: 'admitting', started_at: '2026-01-01T00:00:00.000Z', ended_at: '2026-01-01T00:00:10.000Z' },
        { stage: 'queued', started_at: '2026-01-01T00:00:10.000Z', ended_at: '2026-01-01T00:00:15.000Z' },
        { stage: 'preparing', started_at: '2026-01-01T00:00:15.000Z', ended_at: '2026-01-01T00:00:40.000Z' },
        { stage: 'finalizing', started_at: '2026-01-01T00:00:40.000Z', ended_at: '2026-01-01T00:00:50.000Z' },
      ],
    })
    const projection = projected(batch, {}, OBSERVED_AT + 300_000)

    expect(projection.stages.supported).toBe(true)
    expect(projection.stages.steps.map((step) => [step.stage, step.state, step.durationMs])).toEqual([
      ['admitting', 'completed', 10_000],
      ['queued', 'completed', 5_000],
      ['preparing', 'completed', 25_000],
      ['awaiting_confirmation', 'skipped', null],
      ['finalizing', 'completed', 10_000],
    ])
    expect(projection.timing).toMatchObject({
      createdAt: '2026-01-01T00:00:00.000Z',
      finishedAt: '2026-01-01T00:00:50.000Z',
      overallElapsedMs: 50_000,
      frozen: false,
    })
  })

  it('anchors active durations to the accepted snapshot and freezes them when the signal is not healthy', () => {
    const batch = stagedBatch()
    const healthy = projected(batch, {}, OBSERVED_AT + 30_000)
    expect(healthy.timing.frozen).toBe(false)
    expect(healthy.timing.currentStageElapsedMs).toBe(35_000)
    expect(healthy.timing.overallElapsedMs).toBe(55_000)
    const finalizing = healthy.stages.steps.find((step) => step.stage === 'finalizing')
    expect(finalizing).toMatchObject({ state: 'active', startedAt: '2026-01-01T00:00:20.000Z' })
    expect(finalizing?.elapsedMs).toBe(35_000)

    for (const signal of ['transient', 'transport_unknown', null] as const) {
      const stale = projected(
        batch,
        { observation: { signal, stop: 'hidden', reads: 2, retries: 1 } },
        OBSERVED_AT + 30_000,
      )
      expect(stale.timing.frozen).toBe(true)
      expect(stale.timing.currentStageElapsedMs).toBe(5_000)
      expect(stale.timing.overallElapsedMs).toBe(25_000)
      expect(stale.stages.steps.find((step) => step.stage === 'finalizing')?.elapsedMs)
        .toBe(5_000)
    }
  })

  it('marks the confirmation wait as action-required user wait distinct from service time', () => {
    const batch = status({
      status: IngestionBatchStatus.AWAITING_CONFIRMATION,
      server_time: '2026-01-01T00:01:00.000Z',
      stage: 'awaiting_confirmation',
      stage_started_at: '2026-01-01T00:00:30.000Z',
      stages: [
        { stage: 'admitting', started_at: '2026-01-01T00:00:00.000Z', ended_at: '2026-01-01T00:00:10.000Z' },
        { stage: 'queued', started_at: '2026-01-01T00:00:10.000Z', ended_at: '2026-01-01T00:00:15.000Z' },
        { stage: 'preparing', started_at: '2026-01-01T00:00:15.000Z', ended_at: '2026-01-01T00:00:30.000Z' },
        { stage: 'awaiting_confirmation', started_at: '2026-01-01T00:00:30.000Z', ended_at: null },
      ],
      created_at: '2026-01-01T00:00:00.000Z',
    })
    const projection = projected(batch, {}, OBSERVED_AT + 30_000)

    const waiting = projection.stages.steps.find((step) => step.stage === 'awaiting_confirmation')
    expect(waiting).toMatchObject({
      state: 'action_required',
      userWait: true,
      elapsedMs: 60_000,
    })
    expect(projection.actionRequired).toMatchObject({
      active: true,
      confirmation: true,
      startedAt: '2026-01-01T00:00:30.000Z',
      elapsedMs: 60_000,
    })
    expect(projection.performance.measured.map((entry) => entry.stage))
      .toEqual(['admitting', 'queued', 'preparing'])
    expect(projection.performance.userWaitMs).toBe(60_000)
  })

  it('keeps skipped confirmation steps free of user wait on terminal views without a confirmation pause', () => {
    const terminalStatuses = [
      IngestionBatchStatus.COMPLETED,
      IngestionBatchStatus.FAILED,
      IngestionBatchStatus.CANCELLED,
      IngestionBatchStatus.EXPIRED,
    ] as const
    for (const terminalStatus of terminalStatuses) {
      const batch = status({
        status: terminalStatus,
        server_time: '2026-01-01T00:00:50.000Z',
        created_at: '2026-01-01T00:00:00.000Z',
        finished_at: '2026-01-01T00:00:50.000Z',
        stage: null,
        stage_started_at: null,
        stages: [
          { stage: 'admitting', started_at: '2026-01-01T00:00:00.000Z', ended_at: '2026-01-01T00:00:10.000Z' },
          { stage: 'queued', started_at: '2026-01-01T00:00:10.000Z', ended_at: '2026-01-01T00:00:15.000Z' },
          { stage: 'preparing', started_at: '2026-01-01T00:00:15.000Z', ended_at: '2026-01-01T00:00:40.000Z' },
          { stage: 'finalizing', started_at: '2026-01-01T00:00:40.000Z', ended_at: '2026-01-01T00:00:50.000Z' },
        ],
      })
      const projection = projected(batch, {}, OBSERVED_AT + 300_000)

      const confirmation = projection.stages.steps.find((step) => step.stage === 'awaiting_confirmation')
      expect(confirmation).toMatchObject({ state: 'skipped', userWait: false })
      expect(projection.stages.steps.some((step) => step.userWait)).toBe(false)
      expect(projection.actionRequired).toEqual({
        active: false,
        confirmation: false,
        startedAt: null,
        elapsedMs: null,
      })
      expect(projection.performance.userWaitMs).toBeNull()
    }
  })

  it('labels a failed stage and future pending or skipped stages only from supported evidence', () => {
    const failed = projected(status({
      status: IngestionBatchStatus.FAILED,
      server_time: '2026-01-01T00:00:20.000Z',
      created_at: '2026-01-01T00:00:00.000Z',
      finished_at: '2026-01-01T00:00:20.000Z',
      stages: [
        { stage: 'admitting', started_at: '2026-01-01T00:00:00.000Z', ended_at: '2026-01-01T00:00:10.000Z' },
        { stage: 'preparing', started_at: '2026-01-01T00:00:10.000Z', ended_at: '2026-01-01T00:00:20.000Z' },
      ],
    }))
    expect(failed.stages.steps.map((step) => [step.stage, step.state])).toEqual([
      ['admitting', 'completed'],
      ['preparing', 'failed'],
      ['awaiting_confirmation', 'skipped'],
      ['finalizing', 'skipped'],
    ])

    const live = projected(status({
      status: IngestionBatchStatus.PREPARING,
      server_time: SERVER_TIME,
      stage: 'preparing',
      stage_started_at: '2026-01-01T00:00:10.000Z',
      stages: [
        { stage: 'admitting', started_at: '2026-01-01T00:00:00.000Z', ended_at: '2026-01-01T00:00:05.000Z' },
        { stage: 'queued', started_at: '2026-01-01T00:00:05.000Z', ended_at: '2026-01-01T00:00:10.000Z' },
        { stage: 'preparing', started_at: '2026-01-01T00:00:10.000Z', ended_at: null },
      ],
      created_at: '2026-01-01T00:00:00.000Z',
    }))
    expect(live.stages.steps.map((step) => [step.stage, step.state])).toEqual([
      ['admitting', 'completed'],
      ['queued', 'completed'],
      ['preparing', 'active'],
      ['finalizing', 'pending'],
    ])

    const unsupported = projected(status({ status: IngestionBatchStatus.PREPARING }))
    expect(unsupported.stages).toMatchObject({
      supported: false,
      steps: [],
      admissionTransferOverlap: false,
    })
  })

  it('reads only the accepted snapshot fields and leaves the local transfer duration unavailable', () => {
    expectTypeOf<ManagedBatchSnapshot>().toMatchTypeOf<ImportMonitorSnapshotInput>()
    const draft = admittedDraft(sizedFile('overlap.csv', 6), 0)
    const batch = status({
      status: IngestionBatchStatus.ADMITTING,
      stage: 'admitting',
      stage_started_at: '2026-01-01T00:00:00.000Z',
      stages: [
        { stage: 'admitting', started_at: '2026-01-01T00:00:00.000Z', ended_at: null },
      ],
      created_at: '2026-01-01T00:00:00.000Z',
    })
    const projection = resolveImportMonitor(monitorSnapshot({
      view: shown(view({ batch, transfer: { percent: 40 } })),
      draft: [draft],
      transfer: [
        { ordinal: 0, draftId: draft.id, memberId: 'm-0', state: 'uploading', percent: 40 },
      ],
    }), OBSERVED_AT + 10_000)

    expect(projection.localTransfer).toEqual({
      percent: 40,
      durationMs: null,
      durationUnavailable: true,
      durationUnavailableReason: 'no_local_timestamps',
      admissionOverlaps: true,
    })
  })

  it('shows overlapping admission and local transfer only while both are active', () => {
    const draft = admittedDraft(sizedFile('overlap.csv', 6), 0)
    const batch = status({
      status: IngestionBatchStatus.ADMITTING,
      stage: 'admitting',
      stage_started_at: '2026-01-01T00:00:00.000Z',
      stages: [
        { stage: 'admitting', started_at: '2026-01-01T00:00:00.000Z', ended_at: null },
      ],
      created_at: '2026-01-01T00:00:00.000Z',
    })
    const overlapping = projected(batch, {
      draft: [draft],
      transfer: [
        { ordinal: 0, draftId: draft.id, memberId: 'm-0', state: 'uploading', percent: 55 },
      ],
    })
    expect(overlapping.stages.admissionTransferOverlap).toBe(true)
    expect(overlapping.stages.steps.find((step) => step.stage === 'admitting')?.overlapsTransfer)
      .toBe(true)

    const notYet = projected(batch, {
      draft: [draft],
      transfer: [
        { ordinal: 0, draftId: draft.id, memberId: 'm-0', state: 'not_sent', percent: null },
      ],
    })
    expect(notYet.stages.admissionTransferOverlap).toBe(false)
  })

  it('keeps publication indeterminate until a settled result and compares measured service stages only', () => {
    const committed = status({
      status: IngestionBatchStatus.COMPLETED,
      server_time: '2026-01-01T00:01:40.000Z',
      created_at: '2026-01-01T00:00:00.000Z',
      finished_at: '2026-01-01T00:01:40.000Z',
      stages: [
        { stage: 'admitting', started_at: '2026-01-01T00:00:00.000Z', ended_at: '2026-01-01T00:00:05.000Z' },
        { stage: 'queued', started_at: '2026-01-01T00:00:05.000Z', ended_at: '2026-01-01T00:00:10.000Z' },
        { stage: 'preparing', started_at: '2026-01-01T00:00:10.000Z', ended_at: '2026-01-01T00:00:30.000Z' },
        { stage: 'awaiting_confirmation', started_at: '2026-01-01T00:00:30.000Z', ended_at: '2026-01-01T00:01:30.000Z' },
        { stage: 'finalizing', started_at: '2026-01-01T00:01:30.000Z', ended_at: '2026-01-01T00:01:40.000Z' },
      ],
      members: [
        member({
          id: 'm-0', ordinal: 0, status: IngestionMemberStatus.COMPLETED,
          counts: { source_rows: 10, eligible_rows: 8, excluded_rows: 2, aggregate_rows: 4 },
        }),
      ],
      uploaded_members: 1,
      prepared_members: 1,
      result: {
        counts: { source_rows: 10, eligible_rows: 8, excluded_rows: 2, aggregate_rows: 4 },
        published_revision: 3,
        incoming_dates: ['2001-02-03'],
      },
    })
    const projection = projected(committed)

    expect(projection.publication).toEqual({
      state: 'committed',
      settled: true,
      publishedRevision: 3,
      counts: { source_rows: 10, eligible_rows: 8, excluded_rows: 2, aggregate_rows: 4 },
    })
    expect(projection.quality).toEqual({
      counts: { source_rows: 10, eligible_rows: 8, excluded_rows: 2, aggregate_rows: 4 },
      eligibleProportion: 0.8,
      sourceRows: 10,
      eligibleRows: 8,
      excludedRows: 2,
      aggregateRows: 4,
    })
    expect(projection.performance.measured.map((entry) => [entry.stage, entry.durationMs])).toEqual([
      ['admitting', 5_000],
      ['queued', 5_000],
      ['preparing', 20_000],
      ['finalizing', 10_000],
    ])
    expect(projection.performance.slowest).toMatchObject({ stage: 'preparing', durationMs: 20_000 })
    expect(projection.performance.serviceMeasuredMs).toBe(40_000)
    expect(projection.performance.userWaitMs).toBe(60_000)

    const preparing = projected(status({
      status: IngestionBatchStatus.PREPARING,
      members: [member({ id: 'm-0', ordinal: 0, status: IngestionMemberStatus.PREPARED })],
      uploaded_members: 1,
      prepared_members: 1,
    }))
    expect(preparing.publication).toEqual({
      state: 'indeterminate', settled: false, publishedRevision: null, counts: null,
    })
    expect(preparing.quality).toMatchObject({
      counts: null, eligibleProportion: null, sourceRows: null, eligibleRows: null,
    })

    const zeroSource = projected(status({
      status: IngestionBatchStatus.COMPLETED,
      result: {
        counts: { source_rows: 0, eligible_rows: 0, excluded_rows: 0, aggregate_rows: 0 },
        published_revision: 1,
        incoming_dates: [],
      },
    }))
    expect(zeroSource.quality).toMatchObject({
      sourceRows: 0, eligibleRows: 0, excludedRows: 0, aggregateRows: 0,
      eligibleProportion: null,
    })

    const cancelled = projected(status({ status: IngestionBatchStatus.CANCELLED }))
    expect(cancelled.publication).toEqual({
      state: 'not_published', settled: true, publishedRevision: null, counts: null,
    })
    expect(cancelled.quality.counts).toBeNull()
  })

  it('leaves unparseable timestamps and absent values unavailable', () => {
    const batch = status({
      status: IngestionBatchStatus.COMPLETED,
      server_time: 'not-a-time',
      created_at: 'not-a-time',
      finished_at: 'not-a-time',
      stages: [
        { stage: 'preparing', started_at: 'not-a-time', ended_at: 'also-not-a-time' },
      ],
    })
    const projection = projected(batch, {}, OBSERVED_AT + 10_000)

    expect(projection.timing.overallElapsedMs).toBeNull()
    expect(projection.timing.currentStageElapsedMs).toBeNull()
    expect(projection.stages.steps.find((step) => step.stage === 'preparing')).toMatchObject({
      state: 'completed',
      durationMs: null,
      elapsedMs: null,
    })
    expect(projection.performance.measured).toEqual([])
    expect(projection.performance.slowest).toBeNull()
    expect(projection.performance.serviceMeasuredMs).toBeNull()
  })
})

/**
 * The copied diagnostics payload is built only from the fixed allowlist. Every
 * sensitive carrier present on the view or snapshot must stay out of it.
 */
describe('import monitor diagnostics allowlist', () => {
  const SECRETS = {
    filename: 'SECRET_FILENAME_473.csv',
    fileContent: 'SECRET_FILE_CONTENT_473',
    storageDetail: 'SECRET_STORAGE_DETAIL_473',
    batchDetail: 'SECRET_BATCH_DETAIL_473',
    cleanupDetail: 'SECRET_CLEANUP_DETAIL_473',
    columnHeader: 'SECRET_COLUMN_473',
    sampleHeader: 'SECRET_SAMPLE_473',
    digest: 'SECRET_DIGEST_473',
    faultMessage: 'SECRET_FAULT_473',
    capabilityMessage: 'SECRET_CAPABILITY_473',
    actorId: 'SECRET_ACTOR_473',
    dashboardId: 'SECRET_DASHBOARD_473',
    businessDate: '2001-02-03',
  }

  function diagnosticView() {
    const file = new File(
      [SECRETS.fileContent.padEnd(5419, 'x')],
      SECRETS.filename,
      { type: 'text/csv' },
    )
    const draft = draftFileMember(
      DASHBOARD_ID,
      file,
      0,
      { now: () => 0 },
      policy(),
    )
    if (!draft.ok) throw new Error('expected the diagnostics file to be admitted')
    const batch = status({
      status: IngestionBatchStatus.COMPLETED,
      dashboard_id: DASHBOARD_ID,
      server_time: '2026-01-01T00:00:50.000Z',
      created_at: '2026-01-01T00:00:00.000Z',
      finished_at: '2026-01-01T00:00:50.000Z',
      incoming_dates: [SECRETS.businessDate],
      overlap: {
        level: 'key_overlap',
        confirmation_required: true,
        digest: SECRETS.digest,
        incoming_dates: [SECRETS.businessDate],
        overlapping_dates: [SECRETS.businessDate],
        aggregate_rows: {
          incoming: 1, matching: 1, new: 0, identical: 0, per_graph: [],
        },
        excluded_chart_ids: [],
      },
      members: [
        member({
          id: 'm-0', ordinal: 0, filename: SECRETS.filename,
          status: IngestionMemberStatus.COMPLETED,
          compressed_bytes: 424242,
          error: { code: ErrorCode.PROCESSING_FAILED, detail: SECRETS.batchDetail },
          blank_numeric_cells: {
            affected_rows: 3,
            blank_cells: 4,
            columns: [{ header: SECRETS.columnHeader, count: 3 }],
            samples: [{ record_ordinal: 2, columns: [SECRETS.sampleHeader] }],
            details_truncated: false,
          },
        }),
      ],
      uploaded_members: 1,
      prepared_members: 1,
      cleanup_status: IngestionCleanupStatus.FAILED,
      cleanup_error: { code: ErrorCode.INTERNAL_ERROR, detail: SECRETS.cleanupDetail },
      error: { code: ErrorCode.PROCESSING_FAILED, detail: SECRETS.batchDetail },
      result: {
        counts: { source_rows: 10, eligible_rows: 8, excluded_rows: 2, aggregate_rows: 4 },
        published_revision: 3,
        incoming_dates: [SECRETS.businessDate],
      },
      attempts: 2,
      stages: [
        { stage: 'admitting', started_at: '2026-01-01T00:00:00.000Z', ended_at: '2026-01-01T00:00:10.000Z' },
        { stage: 'preparing', started_at: '2026-01-01T00:00:10.000Z', ended_at: '2026-01-01T00:00:50.000Z' },
      ],
    })
    const viewResult = view({ batch })
    return {
      draft,
      viewResult,
      snapshot: {
        view: viewResult,
        draft: [draft.member],
        transfer: [{
          ordinal: 0,
          draftId: draft.member.id,
          memberId: 'm-0',
          filename: SECRETS.filename,
          state: 'transferred' as const,
          percent: 100,
        }],
        observation: { signal: 'healthy' as const, stop: null, reads: 1, retries: 0 },
        actorId: SECRETS.actorId,
        dashboardId: SECRETS.dashboardId,
        sessionRevision: 98765,
        fault: { message: SECRETS.faultMessage },
        capability: {
          status: 'unavailable',
          failure: { message: SECRETS.capabilityMessage },
        },
        overlap: { digest: SECRETS.digest },
      },
    }
  }

  it('serializes only the fixed allowlist fields', () => {
    const { viewResult } = diagnosticView()
    const payload = resolveImportMonitorDiagnostics({ view: viewResult })

    expect(payload).toMatchObject({
      batch_id: BATCH_ID,
      generation: 1,
      status: IngestionBatchStatus.COMPLETED,
      phase: 'completed',
      code: 'ok',
      terminal: true,
      attempts: 2,
      timing: {
        created_at: '2026-01-01T00:00:00.000Z',
        finished_at: '2026-01-01T00:00:50.000Z',
        server_time: '2026-01-01T00:00:50.000Z',
        observed_at: '2026-01-01T00:00:00.000Z',
        stage: null,
        stage_started_at: null,
        closed_spans: [
          {
            stage: 'admitting',
            started_at: '2026-01-01T00:00:00.000Z',
            ended_at: '2026-01-01T00:00:10.000Z',
            duration_ms: 10_000,
          },
          {
            stage: 'preparing',
            started_at: '2026-01-01T00:00:10.000Z',
            ended_at: '2026-01-01T00:00:50.000Z',
            duration_ms: 40_000,
          },
        ],
      },
      counts: { total: 1, uploaded: 1, prepared: 1, completed: 1, failed: 0 },
      result: {
        published_revision: 3,
        counts: { source_rows: 10, eligible_rows: 8, excluded_rows: 2, aggregate_rows: 4 },
      },
      errors: {
        batch_code: ErrorCode.PROCESSING_FAILED,
        cleanup_code: ErrorCode.INTERNAL_ERROR,
        cleanup_status: IngestionCleanupStatus.FAILED,
        members: [
          {
            ordinal: 0,
            status: IngestionMemberStatus.COMPLETED,
            error_code: ErrorCode.PROCESSING_FAILED,
          },
        ],
      },
    })
    expect(Object.keys(payload).sort()).toEqual([
      'attempts', 'batch_id', 'code', 'counts', 'errors', 'generation',
      'phase', 'result', 'status', 'terminal', 'timing',
    ])
    expect(Object.keys(payload.errors).sort()).toEqual([
      'batch_code', 'cleanup_code', 'cleanup_status', 'members',
    ])
    expect(Object.keys(payload.timing ?? {}).sort()).toEqual([
      'closed_spans', 'created_at', 'finished_at', 'observed_at',
      'server_time', 'stage', 'stage_started_at',
    ])
    expect(Object.keys(payload.result ?? {}).sort()).toEqual(['counts', 'published_revision'])
  })

  it('excludes filenames, draftId, files and sizes, raw details, notices, digests, dates and scope identifiers', () => {
    const { snapshot, draft, viewResult } = diagnosticView()
    const serialized = JSON.stringify(resolveImportMonitorDiagnostics(snapshot))

    for (const secret of [
      SECRETS.filename,
      SECRETS.fileContent,
      SECRETS.batchDetail,
      SECRETS.cleanupDetail,
      SECRETS.columnHeader,
      SECRETS.sampleHeader,
      SECRETS.digest,
      SECRETS.businessDate,
      SECRETS.actorId,
      SECRETS.dashboardId,
      draft.member.id,
      '5419',
    ]) {
      expect(serialized).not.toContain(secret)
    }
    // The view's notice message embeds the filename/column header; neither the
    // notice text nor its key may be copied.
    const notice = viewResult.ok ? viewResult.notices[0]?.message ?? '' : ''
    if (notice.length > 0) {
      expect(serialized).not.toContain(notice.slice(0, 24))
    }
    for (const excludedKey of [
      'filename', 'draftId', 'draft_id', 'blank_numeric_cells', 'columns',
      'samples', 'detail', 'message', 'digest', 'incoming_dates', 'overlap',
      'load', 'warning_revision', 'actorId', 'actor_id', 'dashboardId',
      'dashboard_id', 'sessionRevision', 'session_revision', 'file', 'size',
    ]) {
      expect(serialized).not.toContain(`"${excludedKey}"`)
    }
  })

  it('excludes the load confirmation tuple from an awaiting-confirmation view', () => {
    const report = overlap('key_overlap', true)
    const pending = awaitingStatus(report)
    const awaiting = shown(view({ batch: pending, overlap: resolveOverlapReport({ batch: pending }) }))
    expect(awaiting.loadEnabled).toBe(true)
    const serialized = JSON.stringify(resolveImportMonitorDiagnostics({ view: awaiting }))

    expect(serialized).not.toContain(report.digest)
    expect(serialized).not.toContain('2026-01-05')
    expect(serialized).not.toContain('warning_revision')
    expect(serialized).not.toContain('"load"')
  })

  it('also excludes fault and capability failure text carried only by the snapshot', () => {
    const { snapshot } = diagnosticView()
    const snapshotCarriers = {
      view: snapshot.view,
      fault: snapshot.fault,
      capability: snapshot.capability,
      notice: snapshot.view.ok === true ? snapshot.view.notices : [],
    }
    const serialized = JSON.stringify(resolveImportMonitorDiagnostics(snapshotCarriers))

    expect(serialized).not.toContain(SECRETS.faultMessage)
    expect(serialized).not.toContain(SECRETS.capabilityMessage)
  })

  it('returns a null-shaped allowlist payload when no accepted view exists', () => {
    const payload = resolveImportMonitorDiagnostics({ view: null })
    expect(payload).toEqual({
      batch_id: null,
      generation: null,
      status: null,
      phase: null,
      code: null,
      terminal: null,
      attempts: null,
      timing: null,
      counts: null,
      result: null,
      errors: {
        batch_code: null,
        cleanup_code: null,
        cleanup_status: null,
        members: [],
      },
    })
  })
})
