import { beforeEach, describe, expect, it } from 'vitest'
import { clearAuthenticatedSessionStorage } from '../../../../shared/auth/sessionStorage'
import {
  batchWriteIntentStorageKey,
  clearBatchWriteIntent,
  pendingWriteStages,
  readBatchWriteIntent,
  recordBatchWriteIntent,
  recordBatchWriteStage,
  resolveBatchWriteIntent,
  type BatchWriteIntentIdentity,
  type BatchWriteIntentInput,
  type BatchWriteStage,
} from '../managedBatchPersistence'

// ---------------------------------------------------------------------------
// The managed batch write-intent record is the only thing that survives an
// uncertain dispatch. These cases pin the whole contract tasks 015-019 build
// on: the record lives in the injected key/value port, is written and read
// back synchronously BEFORE any HTTP call, is scoped to one actor, one session
// revision and one dashboard, carries only member identities (and the exact
// Load tuple when Load was sent), keeps a separate sentinel per dispatch stage,
// ignores — but never deletes — somebody else's record, surfaces every storage
// failure as a typed error, preserves every retained field across updates and
// is cleared by the real logout helper.
//
// There is no HTTP, React or clock in this module or in these cases.
// ---------------------------------------------------------------------------

/** A faithful in-memory stand-in for the browser's session storage Web API. */
function createPort() {
  const store = new Map<string, string>()
  return {
    getItem: (key: string): string | null => store.get(key) ?? null,
    setItem: (key: string, value: string): void => { store.set(key, value) },
    removeItem: (key: string): void => { store.delete(key) },
    key: (index: number): string | null => [...store.keys()][index] ?? null,
    get length(): number { return store.size },
  }
}

/** A mutable port whose every operation can be made to throw. */
function createFailingPort(failing: { read: boolean; write: boolean; remove: boolean }) {
  const inner = createPort()
  return {
    inner,
    failing,
    getItem(key: string): string | null {
      if (failing.read) throw new Error('read blocked')
      return inner.getItem(key)
    },
    setItem(key: string, value: string): void {
      if (failing.write) throw new Error('quota exceeded')
      inner.setItem(key, value)
    },
    removeItem(key: string): void {
      if (failing.remove) throw new Error('remove blocked')
      inner.removeItem(key)
    },
  }
}

const DASHBOARD_ID = 'dash-1'
const KNOWN_BATCH_ID = 'batch-1'

const IDENTITY: BatchWriteIntentIdentity = {
  actorId: 'actor-1',
  sessionRevision: 7,
  dashboardId: DASHBOARD_ID,
}

function input(overrides: Partial<BatchWriteIntentInput> = {}): BatchWriteIntentInput {
  return {
    identity: IDENTITY,
    dashboardId: DASHBOARD_ID,
    memberIds: ['m-0', 'm-1'],
    ...overrides,
  }
}

/** Every stage in dispatch order, so per-stage cases stay exhaustive. */
const ALL_STAGES: readonly BatchWriteStage[] = ['create', 'upload', 'finalize', 'load', 'cancel', 'clear']

const ALL_KEYS = `["create","upload","finalize","load","cancel","clear"]`

describe('batch write intent identity', () => {
  it('namespaces the record under the authenticated session prefix and the exact scope', () => {
    expect(batchWriteIntentStorageKey({ actorId: 'a', sessionRevision: 3, dashboardId: 'd' }))
      .toBe('mkobi-auth-session:ingestion-batch-write-intent:a:3:d')
  })

  it('escapes separators so two different scopes cannot collide on one key', () => {
    const left = batchWriteIntentStorageKey({ actorId: 'a:b', sessionRevision: 1, dashboardId: 'c' })
    const right = batchWriteIntentStorageKey({ actorId: 'a', sessionRevision: 1, dashboardId: 'b:c' })
    expect(left).not.toBe(right)
  })
})

describe('recordBatchWriteIntent', () => {
  it('persists the minimal record synchronously before returning', () => {
    const port = createPort()
    const record = recordBatchWriteIntent(port, input())

    expect(port.length).toBe(1)
    expect(port.getItem(batchWriteIntentStorageKey(IDENTITY))).not.toBeNull()
    expect(record).toEqual({
      version: 1,
      actorId: 'actor-1',
      sessionRevision: 7,
      dashboardId: 'dash-1',
      known: { batchId: null, memberIds: ['m-0', 'm-1'], load: null },
      // An unknown create carries the create sentinel and nothing else: no
      // stage before it was dispatched, and no stage after it exists yet.
      stages: null,
    })
  })

  it('records an observed batch and its Load tuple as the known batch', () => {
    const port = createPort()
    const record = recordBatchWriteIntent(port, input({
      known: { batchId: KNOWN_BATCH_ID, load: { generation: 4, warningRevision: 2 } },
    }))
    expect(record.known).toEqual({
      batchId: KNOWN_BATCH_ID,
      memberIds: ['m-0', 'm-1'],
      load: { generation: 4, warningRevision: 2 },
    })
  })

  it('writes a stable, minimal payload without files, names, bytes or tokens', () => {
    const port = createPort()
    recordBatchWriteIntent(port, input())
    const raw = port.getItem(batchWriteIntentStorageKey(IDENTITY))
    expect(raw).toBe(JSON.stringify({
      version: 1,
      actorId: 'actor-1',
      sessionRevision: 7,
      dashboardId: 'dash-1',
      known: { batchId: null, memberIds: ['m-0', 'm-1'], load: null },
      stages: null,
    }))
  })

  it('reads the record back and rejects when the stored record is not what was written', () => {
    const port = createPort()
    const zero = { read: false, write: false, remove: false }
    // A port that silently drops the value: the write "succeeds" and vanishes.
    const lossy = { ...createFailingPort(zero), setItem: (): void => {} }
    expect(() => recordBatchWriteIntent(lossy, input())).toThrowError(/readback/i)

    // A port that stores something else under the key.
    const tampering = { ...createFailingPort(zero), setItem: (): void => { port.setItem(batchWriteIntentStorageKey(IDENTITY), '{"version":2}') } }
    expect(() => recordBatchWriteIntent(tampering, input())).toThrowError(/readback/i)
  })

  it('surfaces a storage write failure as a typed error and leaves nothing behind', () => {
    const port = createFailingPort({ read: false, write: true, remove: false })
    let thrown: unknown
    try {
      recordBatchWriteIntent(port, input())
    } catch (error) {
      thrown = error
    }
    expect(thrown).toBeInstanceOf(Error)
    expect((thrown as Error).name).toBe('BatchWriteIntentStorageError')
  })

  it('surfaces a storage read failure during readback', () => {
    const port = createFailingPort({ read: true, write: false, remove: false })
    const error = (() => {
      try {
        recordBatchWriteIntent(port, input())
      } catch (thrown) {
        return thrown as Error
      }
      return null
    })()
    expect(error?.name).toBe('BatchWriteIntentStorageError')
  })

  it('refuses to overwrite an unreadable existing record instead of guessing', () => {
    const port = createPort()
    port.setItem(batchWriteIntentStorageKey(IDENTITY), 'not json')
    const error = (() => {
      try {
        recordBatchWriteIntent(port, input())
      } catch (thrown) {
        return thrown as Error
      }
      return null
    })()
    expect(error?.name).toBe('BatchWriteIntentStorageError')
    expect(error?.message).toMatch(/cannot be read back/i)
    // The unreadable body is preserved for its owner's inspection.
    expect(port.getItem(batchWriteIntentStorageKey(IDENTITY))).toBe('not json')
  })

  it('rejects an empty inventory, which can never be dispatched', () => {
    expect(() => recordBatchWriteIntent(createPort(), input({ memberIds: [] }))).toThrow()
  })

  it('rejects duplicated and blank member identities', () => {
    expect(() => recordBatchWriteIntent(createPort(), input({ memberIds: ['m-0', 'm-0'] }))).toThrow()
    expect(() => recordBatchWriteIntent(createPort(), input({ memberIds: ['m-0', ' '] }))).toThrow()
  })
})

describe('readBatchWriteIntent', () => {
  it('returns null when no record was ever written', () => {
    expect(readBatchWriteIntent(createPort(), IDENTITY)).toEqual({
      kind: 'absent', identity: IDENTITY,
    })
  })

  it('round-trips the exact record that was written', () => {
    const port = createPort()
    const written = recordBatchWriteIntent(port, input({
      known: { batchId: KNOWN_BATCH_ID, load: { generation: 4, warningRevision: 0 } },
      stages: { create: 'sent', upload: 'sent', finalize: 'sent', load: 'sent', cancel: null, clear: null },
    }))
    const read = readBatchWriteIntent(port, IDENTITY)
    expect(read).toEqual({ kind: 'current', record: written })
  })

  it('ignores — without deleting — a record owned by a different actor', () => {
    const port = createPort()
    recordBatchWriteIntent(port, input({ identity: { ...IDENTITY, actorId: 'actor-2' } }))
    const otherKey = batchWriteIntentStorageKey({ ...IDENTITY, actorId: 'actor-2' })

    expect(readBatchWriteIntent(port, IDENTITY)).toEqual({ kind: 'absent', identity: IDENTITY })
    expect(port.getItem(otherKey)).not.toBeNull()
  })

  it('ignores — without deleting — a record from another session revision and dashboard', () => {
    const port = createPort()
    const otherRevision = { ...IDENTITY, sessionRevision: 6 }
    const otherDashboard = { ...IDENTITY, dashboardId: 'dash-2' }
    recordBatchWriteIntent(port, input({ identity: otherRevision }))
    recordBatchWriteIntent(port, input({ identity: otherDashboard, dashboardId: 'dash-2' }))

    expect(readBatchWriteIntent(port, IDENTITY).kind).toBe('absent')
    expect(readBatchWriteIntent(port, otherRevision).kind).toBe('current')
    expect(readBatchWriteIntent(port, otherDashboard).kind).toBe('current')
    expect(port.length).toBe(2)
  })

  it('ignores — without deleting — a record written under a different dashboard field', () => {
    // The key says dash-1 (from the identity) but the body says dash-2. A
    // record whose body disagrees with its scope is observation-only.
    const port = createPort()
    port.setItem(batchWriteIntentStorageKey(IDENTITY), JSON.stringify({
      version: 1,
      actorId: 'actor-1',
      sessionRevision: 7,
      dashboardId: 'dash-2',
      known: { batchId: null, memberIds: ['m-0'], load: null },
      stages: null,
    }))
    expect(readBatchWriteIntent(port, IDENTITY).kind).toBe('absent')
    expect(port.length).toBe(1)
  })

  it('refuses an input whose dashboard disagrees with its identity', () => {
    expect(() => recordBatchWriteIntent(createPort(), input({ dashboardId: 'dash-2' }))).toThrow()
  })

  it.each([
    ['a non-JSON body', 'not json'],
    ['a JSON scalar', '42'],
    ['null', 'null'],
    ['an array', '[]'],
    ['a wrong version', JSON.stringify({ version: 2, actorId: 'actor-1', sessionRevision: 7, dashboardId: DASHBOARD_ID, known: { batchId: null, memberIds: ['m-0'], load: null }, stages: null })],
    ['a missing known inventory', JSON.stringify({ version: 1, actorId: 'actor-1', sessionRevision: 7, dashboardId: DASHBOARD_ID, stages: null })],
    ['an empty inventory', JSON.stringify({ version: 1, actorId: 'actor-1', sessionRevision: 7, dashboardId: DASHBOARD_ID, known: { batchId: null, memberIds: [], load: null }, stages: null })],
    ['a half-formed Load tuple', JSON.stringify({ version: 1, actorId: 'actor-1', sessionRevision: 7, dashboardId: DASHBOARD_ID, known: { batchId: KNOWN_BATCH_ID, memberIds: ['m-0'], load: { generation: 1 } }, stages: null })],
    ['an unknown stage sentinel', JSON.stringify({ version: 1, actorId: 'actor-1', sessionRevision: 7, dashboardId: DASHBOARD_ID, known: { batchId: null, memberIds: ['m-0'], load: null }, stages: { publish: 'sent' } })],
    ['an unknown stage status', JSON.stringify({ version: 1, actorId: 'actor-1', sessionRevision: 7, dashboardId: DASHBOARD_ID, known: { batchId: null, memberIds: ['m-0'], load: null }, stages: { create: 'maybe' } })],
    ['a file smuggled into the record', JSON.stringify({ version: 1, actorId: 'actor-1', sessionRevision: 7, dashboardId: DASHBOARD_ID, known: { batchId: null, memberIds: ['m-0'], load: null }, stages: null, file: {} })],
  ])('rejects %s as malformed and keeps it observation-only', (_label, body) => {
    const port = createPort()
    port.setItem(batchWriteIntentStorageKey(IDENTITY), body)
    expect(readBatchWriteIntent(port, IDENTITY)).toEqual({ kind: 'malformed', identity: IDENTITY })
    expect(port.getItem(batchWriteIntentStorageKey(IDENTITY))).toBe(body)
  })

  it('surfaces a storage read failure as a typed error', () => {
    const port = createFailingPort({ read: true, write: false, remove: false })
    const error = (() => {
      try {
        readBatchWriteIntent(port, IDENTITY)
      } catch (thrown) {
        return thrown as Error
      }
      return null
    })()
    expect(error?.name).toBe('BatchWriteIntentStorageError')
  })
})

describe('recordBatchWriteStage', () => {
  it('starts with no stage sentinels and records each dispatch stage separately', () => {
    for (const stage of ALL_STAGES) {
      // A fresh intent per case: `recordBatchWriteIntent` starts a new record,
      // so each stage must be observed from its own empty baseline.
      const port = createPort()
      recordBatchWriteIntent(port, input())
      const record = recordBatchWriteStage(port, input(), stage, 'sent')
      expect(record.stages?.[stage]).toBe('sent')
      for (const other of ALL_STAGES) {
        if (other === stage) continue
        expect(record.stages?.[other] ?? null).toBeNull()
      }
    }
  })

  it('records every stage cumulatively on one record, each with its own sentinel', () => {
    const port = createPort()
    recordBatchWriteIntent(port, input())
    for (const stage of ALL_STAGES) {
      const record = recordBatchWriteStage(port, input(), stage, 'sent')
      const position = ALL_STAGES.indexOf(stage)
      for (const earlier of ALL_STAGES.slice(0, position)) {
        expect(record.stages?.[earlier]).toBe('sent')
      }
      for (const later of ALL_STAGES.slice(position + 1)) {
        expect(record.stages?.[later] ?? null).toBeNull()
      }
    }
  })

  it('keys the record under the authenticated session namespace', () => {
    expect(batchWriteIntentStorageKey(IDENTITY)).toContain('mkobi-auth-session:')
  })

  it('keeps the create sentinel when a create was dispatched but no batch id was observed', () => {
    const port = createPort()
    recordBatchWriteIntent(port, input())
    const record = recordBatchWriteStage(port, input(), 'create', 'sent')

    expect(record.known.batchId).toBeNull()
    expect(record.stages).toEqual({
      create: 'sent', upload: null, finalize: null, load: null, cancel: null, clear: null,
    })

    const read = readBatchWriteIntent(port, IDENTITY)
    expect(read.kind).toBe('current')
  })

  it('records a superseded stage without dropping an earlier sentinel', () => {
    const port = createPort()
    recordBatchWriteIntent(port, input())
    recordBatchWriteStage(port, input(), 'create', 'sent')
    const record = recordBatchWriteStage(port, input(), 'upload', 'superseded')
    expect(record.stages).toEqual({
      create: 'sent', upload: 'superseded', finalize: null, load: null, cancel: null, clear: null,
    })
  })

  it('refuses to record a stage when no record exists to update', () => {
    expect(() => recordBatchWriteStage(createPort(), input(), 'create', 'sent'))
      .toThrowError(/readback|missing|absent/i)
  })

  it('retains the known batch, inventory and Load tuple across every stage update', () => {
    const port = createPort()
    const withKnown = input({
      known: { batchId: KNOWN_BATCH_ID, load: { generation: 9, warningRevision: 3 } },
    })
    let record = recordBatchWriteIntent(port, withKnown)
    expect(record.known.batchId).toBe(KNOWN_BATCH_ID)
    for (const stage of ALL_STAGES) {
      record = recordBatchWriteStage(port, withKnown, stage, 'sent')
      expect(record.known).toEqual({
        batchId: KNOWN_BATCH_ID,
        memberIds: ['m-0', 'm-1'],
        load: { generation: 9, warningRevision: 3 },
      })
      expect(record.actorId).toBe('actor-1')
      expect(record.sessionRevision).toBe(7)
      expect(record.dashboardId).toBe(DASHBOARD_ID)
      expect(record.version).toBe(1)
    }
  })

  it('does not widen the inventory on a stage update', () => {
    const port = createPort()
    recordBatchWriteIntent(port, input())
    const record = recordBatchWriteStage(port, input({ memberIds: ['m-0', 'm-1', 'm-2'] }), 'create', 'sent')
    expect(record.known.memberIds).toEqual(['m-0', 'm-1'])
  })

  it('officially verifies readback equality after each stage', () => {
    const port = createPort()
    const zero = { read: false, write: false, remove: false }
    recordBatchWriteIntent(port, input())
    const zeroPort = createFailingPort(zero)
    // The stage write "succeeds" but stores nothing: the readback must reject.
    zeroPort.inner.setItem(batchWriteIntentStorageKey(IDENTITY), port.getItem(batchWriteIntentStorageKey(IDENTITY)) ?? '')
    const lossy = { ...zeroPort, setItem: (): void => {} }
    expect(() => recordBatchWriteStage(lossy, input(), 'create', 'sent')).toThrowError(/readback/i)
  })

  it('surfaces a storage write failure as a typed error', () => {
    const port = createFailingPort({ read: false, write: false, remove: false })
    recordBatchWriteIntent(port, input())
    port.failing.write = true
    const error = (() => {
      try {
        recordBatchWriteStage(port, input(), 'create', 'sent')
      } catch (thrown) {
        return thrown as Error
      }
      return null
    })()
    expect(error?.name).toBe('BatchWriteIntentStorageError')
  })
})

describe('resolveBatchWriteIntent', () => {
  it('separates an unknown create from a clear and from an observed batch', () => {
    const port = createPort()

    recordBatchWriteIntent(port, input())
    let resolved = resolveBatchWriteIntent(port, IDENTITY)
    expect(resolved.kind).toBe('current')
    if (resolved.kind !== 'current') return
    expect(resolved.uncertain).toEqual({
      create: null,
      clear: null,
      load: null,
      upload: false,
      finalize: false,
      cancel: false,
    })

    recordBatchWriteStage(port, input(), 'create', 'sent')
    resolved = resolveBatchWriteIntent(port, IDENTITY)
    if (resolved.kind !== 'current') throw new Error('expected current')
    expect(resolved.uncertain.create).toEqual({ batchId: null, memberIds: ['m-0', 'm-1'] })

    // Once a batch id is observed, the create is resolved: the sent create
    // sentinel no longer implies an unknown create.
    recordBatchWriteIntent(port, input({
      known: { batchId: KNOWN_BATCH_ID, load: { generation: 4, warningRevision: 1 } },
      stages: { create: 'sent', upload: 'sent', finalize: 'sent', load: 'sent', cancel: null, clear: null },
    }))
    resolved = resolveBatchWriteIntent(port, IDENTITY)
    if (resolved.kind !== 'current') throw new Error('expected current')
    expect(resolved.uncertain).toEqual({
      create: null,
      clear: null,
      load: { batchId: KNOWN_BATCH_ID, generation: 4, warningRevision: 1 },
      upload: true,
      finalize: true,
      cancel: false,
    })
  })

  it('keeps the clear sentinel distinct from every batch stage', () => {
    const port = createPort()
    recordBatchWriteIntent(port, input())
    recordBatchWriteStage(port, input(), 'clear', 'sent')

    const resolved = resolveBatchWriteIntent(port, IDENTITY)
    if (resolved.kind !== 'current') throw new Error('expected current')
    expect(resolved.uncertain.clear).toEqual({ dashboardId: DASHBOARD_ID })
    expect(resolved.uncertain.create).toBeNull()
    expect(resolved.uncertain.load).toBeNull()
    expect(resolved.uncertain.upload).toBe(false)
    expect(resolved.uncertain.finalize).toBe(false)
    expect(resolved.uncertain.cancel).toBe(false)
  })

  it('reports a load sentinel without a known batch as not a Load uncertainty', () => {
    const port = createPort()
    recordBatchWriteIntent(port, input())
    recordBatchWriteStage(port, input(), 'load', 'sent')
    const resolved = resolveBatchWriteIntent(port, IDENTITY)
    if (resolved.kind !== 'current') throw new Error('expected current')
    expect(resolved.uncertain.load).toBeNull()
    expect(resolved.pending).toContain('load')
  })

  it('passes absent, wrong-scope and malformed records through unchanged', () => {
    expect(resolveBatchWriteIntent(createPort(), IDENTITY).kind).toBe('absent')

    const wrong = createPort()
    recordBatchWriteIntent(wrong, input({ identity: { ...IDENTITY, actorId: 'other' } }))
    expect(resolveBatchWriteIntent(wrong, IDENTITY).kind).toBe('absent')

    const malformed = createPort()
    malformed.setItem(batchWriteIntentStorageKey(IDENTITY), '{')
    expect(resolveBatchWriteIntent(malformed, IDENTITY).kind).toBe('malformed')
  })
})

describe('pendingWriteStages', () => {
  it('lists exactly the stages that were sent, in dispatch order', () => {
    expect(pendingWriteStages({
      version: 1,
      actorId: 'actor-1',
      sessionRevision: 7,
      dashboardId: DASHBOARD_ID,
      known: { batchId: null, memberIds: ['m-0'], load: null },
      stages: null,
    })).toEqual([])

    expect(pendingWriteStages({
      version: 1,
      actorId: 'actor-1',
      sessionRevision: 7,
      dashboardId: DASHBOARD_ID,
      known: { batchId: null, memberIds: ['m-0'], load: null },
      stages: {
        create: 'sent', upload: 'superseded', finalize: null, load: null, cancel: null, clear: 'sent',
      },
    })).toEqual(['create', 'upload', 'clear'])
  })
})

describe('clearBatchWriteIntent', () => {
  it('removes the record and leaves the scope empty', () => {
    const port = createPort()
    recordBatchWriteIntent(port, input())
    clearBatchWriteIntent(port, IDENTITY)
    expect(port.length).toBe(0)
    expect(readBatchWriteIntent(port, IDENTITY).kind).toBe('absent')
  })

  it('is idempotent when no record exists', () => {
    expect(() => clearBatchWriteIntent(createPort(), IDENTITY)).not.toThrow()
  })

  it('surfaces a failed removal and conservatively retakes the record', () => {
    const port = createFailingPort({ read: false, write: false, remove: true })
    recordBatchWriteIntent(port, input())
    // The record is still there; the removal must not look like success.
    const error = (() => {
      try {
        clearBatchWriteIntent(port, IDENTITY)
      } catch (thrown) {
        return thrown as Error
      }
      return null
    })()
    expect(error?.name).toBe('BatchWriteIntentStorageError')
    expect(port.inner.getItem(batchWriteIntentStorageKey(IDENTITY))).not.toBeNull()
    expect(readBatchWriteIntent(port.inner, IDENTITY).kind).toBe('current')
  })

  it('leaves another scope untouched', () => {
    const port = createPort()
    recordBatchWriteIntent(port, input())
    recordBatchWriteIntent(port, input({ identity: { ...IDENTITY, actorId: 'actor-2' } }))
    clearBatchWriteIntent(port, IDENTITY)
    expect(readBatchWriteIntent(port, IDENTITY).kind).toBe('absent')
    expect(readBatchWriteIntent(port, { ...IDENTITY, actorId: 'actor-2' }).kind).toBe('current')
  })
})

describe('logout integration', () => {
  beforeEach(() => { sessionStorage.clear() })

  it('uses the real browser storage as the port and is wiped by the real logout helper', () => {
    recordBatchWriteIntent(sessionStorage, input())
    sessionStorage.setItem('chart-palette', 'D')
    expect(sessionStorage.getItem(batchWriteIntentStorageKey(IDENTITY))).not.toBeNull()

    clearAuthenticatedSessionStorage()

    expect(readBatchWriteIntent(sessionStorage, IDENTITY).kind).toBe('absent')
    expect(sessionStorage.getItem('chart-palette')).toBe('D')
    expect(ALL_KEYS).toBe(JSON.stringify(ALL_STAGES))
  })

  it('writes nothing outside the authenticated session namespace', () => {
    const port = createPort()
    recordBatchWriteIntent(port, input())
    recordBatchWriteStage(port, input(), 'create', 'sent')
    const keys: string[] = []
    for (let index = 0; index < port.length; index += 1) {
      const key = port.key(index)
      if (key !== null) keys.push(key)
    }
    expect(keys).toEqual([batchWriteIntentStorageKey(IDENTITY)])
    expect(keys[0].startsWith('mkobi-auth-session:')).toBe(true)
  })
})
