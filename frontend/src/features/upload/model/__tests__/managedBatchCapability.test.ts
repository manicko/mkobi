import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import {
  FileExtensionEnum,
  IngestionBatchStatus,
  IngestionCleanupStatus,
  IngestionMemberStatus,
} from '../../../../shared/types/enums'
import type { BatchInput, BatchMemberStatus, BatchStatus } from '../../../../shared/types/ingestionBatch.types'
import {
  beginAuthenticatedSession,
  getAuthenticatedSessionAuthority,
  revokeAuthenticatedSession,
} from '../../../../shared/auth/tokenStore'
import type { ManagedBatchUploadPolicy } from '../managedBatchState'
import {
  activeManagedBatchLaneCount,
  createManagedBatchController,
  type ManagedBatchApiPort,
  type ManagedBatchController,
} from '../useManagedBatchController'

/**
 * 224 · the lane validates against the advertised capability, and nothing else.
 *
 * The effective policy is the producer's, announced by the capability read. The
 * cases below pin what the client refuses to invent:
 *
 *   * no announcement means no Start at all — not a default ceiling and not
 *     "unlimited" — while the draft already chosen is kept;
 *   * 500 members are admitted under a 500-member policy, 501 is refused, and the
 *     refusal sentence names the advertised ceiling;
 *   * a LOWERED policy applied over an open draft keeps every file and withholds
 *     Start, while an already-accepted batch is untouched;
 *   * a disposed or revoked lane records no announcement at all.
 */

const DASHBOARD_ID = 'dash-1'
const ACTOR_ID = 'actor-1'
const BATCH_ID = 'batch-1'

const REVISION = (): number => getAuthenticatedSessionAuthority().revision

function csv(name: string): File {
  return new File(['a,b\n1,2\n'], name, { type: 'text/csv' })
}

function policy(overrides: Partial<ManagedBatchUploadPolicy> = {}): ManagedBatchUploadPolicy {
  return {
    maxMembers: 5,
    maxMemberCompressedBytes: 10 * 1024 * 1024,
    maxTotalCompressedBytes: 100 * 1024 * 1024,
    acceptedExtensions: [FileExtensionEnum.CSV, FileExtensionEnum.CSV_GZ],
    admissionTimeoutMs: 120_000,
    ...overrides,
  }
}

function member(
  ordinal: number,
  filename: string,
  overrides: Partial<BatchMemberStatus> = {},
): BatchMemberStatus {
  return {
    id: `m-${ordinal}`,
    ordinal,
    filename,
    extension: FileExtensionEnum.CSV,
    status: IngestionMemberStatus.DECLARED,
    counts: null,
    error: null,
    ...overrides,
  }
}

function status(inputs: readonly BatchInput[], uploaded: number, overrides: Partial<BatchStatus> = {}): BatchStatus {
  return {
    id: BATCH_ID,
    dashboard_id: DASHBOARD_ID,
    generation: 1,
    status: IngestionBatchStatus.ADMITTING,
    members: inputs.map((entry, ordinal) => member(ordinal, entry.filename, ordinal < uploaded
      ? { status: IngestionMemberStatus.UPLOADED }
      : {})),
    uploaded_members: uploaded,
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

function completed(inputs: readonly BatchInput[]): BatchStatus {
  return status(inputs, inputs.length, {
    status: IngestionBatchStatus.COMPLETED,
    prepared_members: inputs.length,
    progress: 100,
    members: inputs.map((entry, ordinal) => member(ordinal, entry.filename, {
      status: IngestionMemberStatus.COMPLETED,
    })),
  })
}

/** A lane over an immediate API, with optional holdable member PUTs. */
function createHarness() {
  const memory = new Map<string, string>()
  const calls: string[] = []
  let declared: BatchInput[] = []
  let holdUploads = false
  const held: Array<() => void> = []
  const api: ManagedBatchApiPort = {
    create: (_dashboardId, inputs) => {
      calls.push('create')
      declared = [...inputs]
      return Promise.resolve(status(declared, 0))
    },
    uploadMember: (_dashboardId, _batchId, memberId) => {
      calls.push('upload')
      const ordinal = declared.findIndex((_, index) => `m-${String(index)}` === memberId)
      const answer = status(declared, ordinal + 1)
      if (!holdUploads) return Promise.resolve(answer)
      return new Promise<BatchStatus>((resolve) => {
        held.push(() => resolve(answer))
      })
    },
    finalize: () => {
      calls.push('finalize')
      return Promise.resolve(completed(declared))
    },
    getStatus: () => {
      calls.push('getStatus')
      return Promise.resolve(completed(declared))
    },
    load: () => Promise.reject(new Error('a Load is not part of an admission')),
    cancel: () => Promise.reject(new Error('a Cancel is not part of an admission')),
    clearData: () => Promise.reject(new Error('a Reset is not part of an admission')),
  }
  const created = createManagedBatchController({
    api,
    storage: {
      getItem: (key: string) => memory.get(key) ?? null,
      setItem: (key: string, value: string) => { memory.set(key, value) },
      removeItem: (key: string) => { memory.delete(key) },
    },
    identity: () => ({ actorId: ACTOR_ID, dashboardId: DASHBOARD_ID, sessionRevision: REVISION() }),
    clock: () => 1_000,
  })
  if (!created.ok) throw new Error('expected an owned lane')
  live.push(created)
  return {
    lane: created,
    calls,
    holdUploads(enabled: boolean): void { holdUploads = enabled },
    releaseUploads(): void {
      for (const release of held.splice(0)) release()
    },
  }
}

async function flush(turns = 10): Promise<void> {
  for (let index = 0; index < turns; index += 1) await Promise.resolve()
}

let live: ManagedBatchController[] = []

beforeEach(() => {
  beginAuthenticatedSession(undefined)
  live = []
})

afterEach(() => {
  for (const lane of live) lane.dispose()
  live = []
  expect(activeManagedBatchLaneCount()).toBe(0)
})

describe('no capability, no admission', () => {
  it('refuses Start while no policy has been announced, and keeps the draft', async () => {
    const { lane, calls } = createHarness()
    expect(lane.getSnapshot().capability).toEqual({ status: 'unset', policy: null, failure: null })
    expect(lane.setFiles([csv('a.csv'), csv('b.csv')]).ok).toBe(true)

    const result = await lane.start(REVISION())

    expect(result).toMatchObject({ ok: false, reason: 'capability_unavailable' })
    expect(calls).toEqual([])
    expect(lane.getSnapshot().draft.map((entry) => entry.filename)).toEqual(['a.csv', 'b.csv'])
    expect(lane.getSnapshot().phase).toBe('draft')
  })

  it('refuses Start after a failed read and publishes why, still without sending', async () => {
    const { lane, calls } = createHarness()
    lane.applyCapability({
      status: 'unavailable',
      failure: { kind: 'unknown', status: 500, message: 'The policy could not be read.', cause: null },
    })
    lane.setFiles([csv('a.csv')])

    const result = await lane.start(REVISION())

    expect(result).toMatchObject({ ok: false, reason: 'capability_unavailable' })
    expect(calls).toEqual([])
    expect(lane.getSnapshot().capability).toMatchObject({ status: 'unavailable' })
  })
})

describe('the advertised ceiling', () => {
  it('admits 500 members under a 500-member policy and refuses 501', () => {
    const { lane } = createHarness()
    lane.applyCapability({ status: 'ready', policy: policy({ maxMembers: 500 }) })
    const files = Array.from({ length: 501 }, (_, index) => csv(`part-${index}.csv`))

    expect(lane.setFiles(files.slice(0, 500)).ok).toBe(true)
    expect(lane.getSnapshot().draft).toHaveLength(500)

    const refused = lane.setFiles(files)

    expect(refused).toMatchObject({ ok: false, reason: 'stale_draft', result: 'count' })
    // The refused draft is not applied; the accepted 500 stay in place.
    expect(lane.getSnapshot().draft).toHaveLength(500)
  })
})

describe('a lowered policy', () => {
  it('keeps an open draft and withholds Start until it fits', async () => {
    const { lane, calls } = createHarness()
    lane.applyCapability({ status: 'ready', policy: policy({ maxMembers: 5 }) })
    expect(lane.setFiles([csv('a.csv'), csv('b.csv'), csv('c.csv')]).ok).toBe(true)

    lane.applyCapability({ status: 'ready', policy: policy({ maxMembers: 2 }) })

    expect(lane.getSnapshot().draft.map((entry) => entry.filename)).toEqual(['a.csv', 'b.csv', 'c.csv'])
    const refused = await lane.start(REVISION())
    expect(refused).toMatchObject({ ok: false, reason: 'stale_draft' })
    expect(calls).toEqual([])

    // Removing one file makes the retained draft startable again.
    const removed = lane.removeDraftMember(lane.getSnapshot().draft[2].id)
    expect(removed.ok).toBe(true)
    await expect(lane.start(REVISION())).resolves.toMatchObject({ ok: true, batchId: BATCH_ID })
  })

  it('does not disturb an accepted batch that is already transferring', async () => {
    const harness = createHarness()
    const { lane, calls } = harness
    lane.applyCapability({ status: 'ready', policy: policy({ maxMembers: 5 }) })
    lane.setFiles([csv('a.csv'), csv('b.csv')])
    harness.holdUploads(true)

    const command = lane.start(REVISION())
    await flush()
    expect(calls).toEqual(['create', 'upload'])

    // The policy drops while the first PUT is in flight. The running admission
    // keeps the window and the inventory it opened with.
    lane.applyCapability({ status: 'ready', policy: policy({ maxMembers: 1 }) })

    harness.releaseUploads()
    await flush()
    harness.releaseUploads()
    const result = await command

    expect(result).toMatchObject({ ok: true, batchId: BATCH_ID })
    expect(calls).toEqual(['create', 'upload', 'upload', 'finalize'])
  })
})

describe('announcements are lane-scoped', () => {
  it('records nothing on a disposed lane', () => {
    const { lane } = createHarness()
    lane.dispose()

    lane.applyCapability({ status: 'ready', policy: policy() })

    expect(lane.getSnapshot().capability.status).toBe('unset')
  })

  it('records nothing on a revoked lane', () => {
    const { lane } = createHarness()

    revokeAuthenticatedSession()
    lane.applyCapability({ status: 'ready', policy: policy() })

    expect(lane.getSnapshot().revoked).toBe(true)
    expect(lane.getSnapshot().capability.status).toBe('unset')
  })
})
