/// <reference types="node" />
import { describe, it, expect } from 'vitest'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import {
  UserRole,
  DashboardPermission,
  GraphType,
  FilterType,
  RegistrationStatus,
  UploadMode,
  ProcessingStatus,
  FileUploadStatus,
  ErrorCode,
  BarmodeEnum,
  PackageDataStatus,
  PackageDiffAction,
  PackageEntityKind,
  DashboardPackageCapability,
  DashboardQueryDimensionMode,
  DashboardQueryGroupKind,
  DashboardQueryAnnotationKind,
  DashboardQueryRowStatus,
  DashboardQueryCoverage,
  DashboardQueryValueReason,
  PackageControlKind,
  PackageChartKind,
  IngestionBatchStatus,
  IngestionMemberStatus,
  IngestionCleanupStatus,
  FileExtensionEnum,
  SERVER_ONLY_FAMILIES,
  CLIENT_ONLY_FAMILIES,
} from '../enums'
import { classifyIdentityFailure, IdentityFailureKind } from '../../auth/identityFailure'

// ---------------------------------------------------------------------------
// Cross-tier enum parity
//
// The frontend mirrors backend StrEnum families by hand, so nothing detected
// drift. This suite reads the backend source as data and compares the two
// tiers in both directions. The backend file is parsed as text rather than
// imported at runtime: `fe-test` is host-native vitest with no Python
// guarantee, and importing `mkobi` would drag FastAPI and Polars into the
// frontend test toolchain.
// ---------------------------------------------------------------------------

const BACKEND_ENUMS_PATH = resolve(process.cwd(), '../src/mkobi/models/enums.py')

/**
 * Map of backend family name -> member name -> string value, parsed from the
 * backend `StrEnum` class bodies. Only string literal members are captured;
 * classmethods, properties and docstrings are ignored.
 */
function parseBackendEnums(source: string): Record<string, Record<string, string>> {
  const families: Record<string, Record<string, string>> = {}
  let current: Record<string, string> | null = null
  for (const line of source.split('\n')) {
    const classMatch = /^class\s+(\w+)\(StrEnum\):/.exec(line)
    if (classMatch) {
      current = {}
      families[classMatch[1]] = current
      continue
    }
    // A new top-level declaration ends the current class body.
    if (current !== null && /^\S/.test(line)) {
      current = null
    }
    if (current === null) continue
    const memberMatch = /^\s{4}([A-Z][A-Z0-9_]*)\s*=\s*"([^"]*)"\s*$/.exec(line)
    if (memberMatch) {
      current[memberMatch[1]] = memberMatch[2]
    }
  }
  return families
}

/**
 * The mirrored families: runtime const objects in `enums.ts` that also exist as
 * a `StrEnum` in the backend source. Keyed by the backend class name, which the
 * mirrors are named after verbatim.
 */
function mirroredFamilies(
  backend: Record<string, Record<string, string>>,
  client: Record<string, Record<string, string>>,
): string[] {
  return Object.keys(client).filter((name) => name in backend)
}

describe('cross-tier enum parity', () => {
  const source = readFileSync(BACKEND_ENUMS_PATH, 'utf-8')
  const backend = parseBackendEnums(source)
  const client: Record<string, Record<string, string>> = {
    UserRole,
    DashboardPermission,
    GraphType,
    FilterType,
    RegistrationStatus,
    UploadMode,
    ProcessingStatus,
    FileUploadStatus,
    ErrorCode,
    BarmodeEnum,
  PackageDataStatus,
  PackageDiffAction,
  PackageEntityKind,
  DashboardPackageCapability,
  DashboardQueryDimensionMode,
  DashboardQueryGroupKind,
  DashboardQueryAnnotationKind,
  DashboardQueryRowStatus,
  DashboardQueryCoverage,
  DashboardQueryValueReason,
  PackageControlKind,
  PackageChartKind,
  IngestionBatchStatus,
  IngestionMemberStatus,
  IngestionCleanupStatus,
  FileExtensionEnum,
  }
  const mirrored = mirroredFamilies(backend, client)
  const serverOnly = Object.keys(backend).filter((name) => !(name in client))
  const clientOnly = Object.keys(client).filter((name) => !(name in backend))

  it('parses every backend StrEnum class from the backend source', () => {
    expect(backend.BarmodeEnum).toEqual({ GROUP: 'group', STACK: 'stack' })
    expect(backend.UserRole).toEqual({ ADMIN: 'admin', EDITOR: 'editor', VIEWER: 'viewer' })
    expect(Object.keys(backend).length).toBeGreaterThanOrEqual(20)
  })

  it('mirrors every member of every mirrored family', () => {
    for (const family of mirrored) {
      expect(client[family]).toEqual(backend[family])
    }
  })

  it('declares every unmirrored server family in SERVER_ONLY_FAMILIES', () => {
    expect([...serverOnly].sort()).toEqual([...SERVER_ONLY_FAMILIES].sort())
  })

  it('declares every client-only family in CLIENT_ONLY_FAMILIES', () => {
    expect([...clientOnly].sort()).toEqual([...CLIENT_ONLY_FAMILIES].sort())
  })

  it('keeps the two allow-lists free of mirrored families', () => {
    for (const family of mirrored) {
      expect(SERVER_ONLY_FAMILIES as readonly string[]).not.toContain(family)
      expect(CLIENT_ONLY_FAMILIES as readonly string[]).not.toContain(family)
    }
  })

  it.each([
    'IngestionBatchStatus',
    'IngestionMemberStatus',
    'IngestionCleanupStatus',
    'FileExtensionEnum',
  ])('mirrors %s in both directions', (family) => {
    expect(client[family]).toEqual(backend[family])
    expect(Object.keys(client[family])).toEqual(Object.keys(backend[family]))
  })

  // D-08-3 negative contract: delivery status is internal to the producer and
  // must stay server-only, so no client can branch on broker observations.
  it('keeps IngestionDeliveryStatus server-only (D-08-3)', () => {
    expect(backend.IngestionDeliveryStatus).toBeDefined()
    expect(SERVER_ONLY_FAMILIES as readonly string[]).toContain('IngestionDeliveryStatus')
    expect(client).not.toHaveProperty('IngestionDeliveryStatus')
  })

  it('exposes the exact batch lifecycle members the client consumes', () => {
    expect(IngestionBatchStatus.AWAITING_CONFIRMATION).toBe('awaiting_confirmation')
    expect(IngestionBatchStatus.CANCELLED).toBe('cancelled')
    expect(IngestionBatchStatus.EXPIRED).toBe('expired')
    expect(IngestionMemberStatus.PREPARED).toBe('prepared')
    expect(IngestionCleanupStatus.RUNNING).toBe('running')
    expect(FileExtensionEnum.CSV_GZ).toBe('csv.gz')
  })

  // A mirror that is exported but forgotten in the `client` literal would be
  // invisible to the assertions above. Compare the actual module exports with
  // the hand-maintained literal so that gap cannot open silently, then prove
  // the two explicit lists still classify every backend family exactly once.
  it('classifies every backend family exactly once', async () => {
    const mod = (await import('../enums')) as Record<string, unknown>
    const mirroredBySource = Object.keys(mod).filter(
      (name) =>
        name in backend &&
        !(CLIENT_ONLY_FAMILIES as readonly string[]).includes(name) &&
        !Array.isArray(mod[name]) &&
        typeof mod[name] === 'object',
    )
    // FileUploadStatus is client-only by definition, so the mirrored set is
    // the client literal without it.
    const clientBacked = Object.keys(client).filter(
      (name) => !(CLIENT_ONLY_FAMILIES as readonly string[]).includes(name),
    )
    expect(clientBacked.sort()).toEqual(mirroredBySource.sort())
    const declared = [...mirroredBySource, ...SERVER_ONLY_FAMILIES]
    expect(declared).toHaveLength(new Set(declared).size)
    expect(declared.sort()).toEqual(Object.keys(backend).sort())
  })
})

// ---------------------------------------------------------------------------
// Identity classification against the merged server vocabulary (FE-006)
//
// The classifier (`shared/auth/identityFailure.ts`) reads the typed problem
// contract — the `ErrorCode` plus the HTTP status — so every claim it makes is
// a claim about the server vocabulary. This assertion pins that claim set to
// the merged server: each `ErrorCode` the server answers with 503 must be
// transient for the identity path either because `TRANSIENT_CODES` names it or
// because it is deliberately left to the "any other status -> TRANSIENT" arm
// and recorded here with the reason. A code that is mapped to 503 but appears
// in neither list fails the suite, so the next retryable-dependency code (for
// example the queue-admission refusal) cannot arrive unclassified. The check is
// scoped to the 503 family on purpose: a new conflict code (409) is not an
// identity failure and must not fail this sign-off.
// ---------------------------------------------------------------------------

const BACKEND_ERROR_STATUS_PATH = resolve(process.cwd(), '../src/mkobi/utils/exceptions.py')
const CLIENT_IDENTITY_FAILURE_PATH = resolve(process.cwd(), 'src/shared/auth/identityFailure.ts')

/** Every `ErrorCode` the merged server maps to HTTP 503, parsed from the status map. */
function parseServiceUnavailableCodes(source: string): string[] {
  const block = /_ERROR_CODE_STATUS_MAP[^=]*=\s*\{([\s\S]*?)\n\}/.exec(source)
  if (block === null) {
    throw new Error('Could not locate _ERROR_CODE_STATUS_MAP in utils/exceptions.py')
  }
  const codes: string[] = []
  for (const line of block[1].split('\n')) {
    const match = /^\s*ErrorCode\.([A-Z][A-Z0-9_]*):\s*HTTP_503_SERVICE_UNAVAILABLE,?\s*$/.exec(line)
    if (match !== null) codes.push(match[1])
  }
  return codes.sort()
}

/** The members of one `const <name>: ReadonlySet<ErrorCode> = new Set([...])` literal. */
function parseClassifierCodeSet(source: string, name: string): string[] {
  const block = new RegExp(`const ${name}[^=]*=\\s*new Set\\(\\[([\\s\\S]*?)\\]\\)`).exec(source)
  if (block === null) {
    throw new Error(`Could not locate ${name} in shared/auth/identityFailure.ts`)
  }
  return [...block[1].matchAll(/ErrorCode\.([A-Z][A-Z0-9_]*)/g)].map((match) => match[1]).sort()
}

/** An axios-shaped failure carrying a served problem document. */
function servedFailure(status: number, code: string): Error {
  return Object.assign(new Error(`Request failed with status code ${status}`), {
    isAxiosError: true,
    response: {
      status, statusText: 'Error', headers: {}, config: {},
      data: { code, detail: 'refused' },
    },
  })
}

describe('identity classification vocabulary', () => {
  const classifierSource = readFileSync(CLIENT_IDENTITY_FAILURE_PATH, 'utf-8')
  const serviceUnavailableCodes = parseServiceUnavailableCodes(
    readFileSync(BACKEND_ERROR_STATUS_PATH, 'utf-8'),
  )
  const terminalCodes = parseClassifierCodeSet(classifierSource, 'TERMINAL_CODES')
  const transientCodes = parseClassifierCodeSet(classifierSource, 'TRANSIENT_CODES')
  const vocabulary = new Set<string>(Object.values(ErrorCode))

  /**
   * 503 codes `TRANSIENT_CODES` deliberately does not name. Each is a retryable
   * dependency refusal that never reaches an identity read or a refresh, so the
   * status-only arm already answers correctly and no identity-specific entry is
   * warranted. The mapped reason is the documentation the sign-off requires.
   */
  const TRANSIENT_BY_STATUS_ONLY: Record<string, string> = {
    UPLOAD_STORAGE_UNAVAILABLE:
      'staging capacity refusal raised on upload intake; the identity read and the refresh never receive it',
    UPLOAD_QUEUE_UNAVAILABLE:
      'admission queue-pressure refusal raised on upload/finalize/load; the identity read and the refresh never receive it',
  }

  it('parses the 503 family and both classifier sets from their sources', () => {
    expect(serviceUnavailableCodes.length).toBeGreaterThan(0)
    expect(serviceUnavailableCodes).toContain(ErrorCode.SERVICE_UNAVAILABLE)
    expect(terminalCodes).toEqual(['AUTHENTICATION_FAILED', 'INVALID_TOKEN', 'TOKEN_REVOKED'])
    expect(transientCodes).toEqual(['RATE_LIMIT_EXCEEDED', 'SERVICE_UNAVAILABLE'])
  })

  it('classifies or deliberately documents every 503-mapped code', () => {
    for (const code of serviceUnavailableCodes) {
      const documented = transientCodes.includes(code) || code in TRANSIENT_BY_STATUS_ONLY
      expect(
        documented,
        `${code} is mapped to HTTP 503 but is neither in TRANSIENT_CODES nor documented as a deliberate status bound`,
      ).toBe(true)
      expect(terminalCodes).not.toContain(code)
      expect(classifyIdentityFailure(servedFailure(503, code))).toBe(IdentityFailureKind.TRANSIENT)
    }
  })

  it('assumes no code the merged vocabulary no longer contains', () => {
    for (const code of [...terminalCodes, ...transientCodes, ...Object.keys(TRANSIENT_BY_STATUS_ONLY)]) {
      expect(vocabulary.has(code), `${code} is not an ErrorCode in the merged vocabulary`).toBe(true)
    }
    // INSUFFICIENT_STORAGE/507 was retired upstream; no identity claim may name it.
    expect(vocabulary.has('INSUFFICIENT_STORAGE')).toBe(false)
    expect([...terminalCodes, ...transientCodes]).not.toContain('INSUFFICIENT_STORAGE')
  })
})

describe('UserRole', () => {
  it('has correct values', () => {
    expect(UserRole.ADMIN).toBe('admin')
    expect(UserRole.EDITOR).toBe('editor')
    expect(UserRole.VIEWER).toBe('viewer')
  })

  it('has exactly 3 roles', () => {
    expect(Object.keys(UserRole)).toHaveLength(3)
  })
})

describe('DashboardPermission', () => {
  it('has correct values', () => {
    expect(DashboardPermission.VIEW).toBe('view')
    expect(DashboardPermission.EDIT).toBe('edit')
    expect(DashboardPermission.ADMIN).toBe('admin')
  })

  it('has exactly 3 permissions', () => {
    expect(Object.keys(DashboardPermission)).toHaveLength(3)
  })
})

describe('GraphType', () => {
  it('has correct values', () => {
    expect(GraphType.BAR).toBe('bar')
    expect(GraphType.LINE).toBe('line')
    expect(GraphType.PIE).toBe('pie')
    expect(GraphType.TABLE).toBe('table')
  })

  it('has exactly 5 types', () => {
    expect(Object.keys(GraphType)).toHaveLength(5)
  })
})

describe('FilterType', () => {
  it('has correct values', () => {
    expect(FilterType.SELECT).toBe('select')
    expect(FilterType.MULTISELECT).toBe('multiselect')
    expect(FilterType.RANGE).toBe('range')
    expect(FilterType.DATE).toBe('date')
  })

  it('has exactly 4 types', () => {
    expect(Object.keys(FilterType)).toHaveLength(4)
  })
})

describe('RegistrationStatus', () => {
  it('has correct values', () => {
    expect(RegistrationStatus.PENDING).toBe('pending')
    expect(RegistrationStatus.APPROVED).toBe('approved')
    expect(RegistrationStatus.REJECTED).toBe('rejected')
  })
})

describe('UploadMode', () => {
  it('has correct values', () => {
    expect(UploadMode.OVERWRITE).toBe('overwrite')
    expect(UploadMode.APPEND).toBe('append')
  })
})

describe('ProcessingStatus', () => {
  it('has correct values', () => {
    expect(ProcessingStatus.STARTED).toBe('started')
    expect(ProcessingStatus.UPLOADED).toBe('uploaded')
    expect(ProcessingStatus.QUEUED).toBe('queued')
    expect(ProcessingStatus.PROCESSING).toBe('processing')
    expect(ProcessingStatus.COMPLETED).toBe('completed')
    expect(ProcessingStatus.FAILED).toBe('failed')
  })

  it('has exactly 6 statuses', () => {
    expect(Object.keys(ProcessingStatus)).toHaveLength(6)
  })
})

describe('FileUploadStatus', () => {
  it('has correct values', () => {
    expect(FileUploadStatus.PENDING).toBe('pending')
    expect(FileUploadStatus.UPLOADING).toBe('uploading')
    expect(FileUploadStatus.SUCCESS).toBe('success')
    expect(FileUploadStatus.ERROR).toBe('error')
  })
})

describe('ErrorCode', () => {
  it('has correct values for general errors', () => {
    expect(ErrorCode.INTERNAL_ERROR).toBe('INTERNAL_ERROR')
    expect(ErrorCode.SERVICE_UNAVAILABLE).toBe('SERVICE_UNAVAILABLE')
    expect(ErrorCode.RATE_LIMIT_EXCEEDED).toBe('RATE_LIMIT_EXCEEDED')
    expect(ErrorCode.METHOD_NOT_ALLOWED).toBe('METHOD_NOT_ALLOWED')
  })

  it('has correct values for authentication errors', () => {
    expect(ErrorCode.AUTHENTICATION_FAILED).toBe('AUTHENTICATION_FAILED')
    expect(ErrorCode.TOKEN_REVOKED).toBe('TOKEN_REVOKED')
    expect(ErrorCode.INVALID_TOKEN).toBe('INVALID_TOKEN')
  })

  it('has correct values for authorization errors', () => {
    expect(ErrorCode.PERMISSION_DENIED).toBe('PERMISSION_DENIED')
    expect(ErrorCode.INSUFFICIENT_PERMISSIONS).toBe('INSUFFICIENT_PERMISSIONS')
    expect(ErrorCode.ACCESS_DENIED).toBe('ACCESS_DENIED')
  })

  it('has correct values for resource errors', () => {
    expect(ErrorCode.NOT_FOUND).toBe('NOT_FOUND')
    expect(ErrorCode.DASHBOARD_NOT_FOUND).toBe('DASHBOARD_NOT_FOUND')
    expect(ErrorCode.USER_NOT_FOUND).toBe('USER_NOT_FOUND')
  })

  it('has correct values for validation errors', () => {
    expect(ErrorCode.VALIDATION_ERROR).toBe('VALIDATION_ERROR')
    expect(ErrorCode.INVALID_EMAIL).toBe('INVALID_EMAIL')
    expect(ErrorCode.INVALID_PASSWORD).toBe('INVALID_PASSWORD')
  })

  it('has correct values for file errors', () => {
    expect(ErrorCode.FILE_UPLOAD_ERROR).toBe('FILE_UPLOAD_ERROR')
    expect(ErrorCode.FILE_TOO_LARGE).toBe('FILE_TOO_LARGE')
    expect(ErrorCode.INVALID_FILE_TYPE).toBe('INVALID_FILE_TYPE')
    expect(ErrorCode.FILE_PROCESSING_ERROR).toBe('FILE_PROCESSING_ERROR')
  })

  it('has the retryable upload storage capacity error', () => {
    expect(ErrorCode.UPLOAD_STORAGE_UNAVAILABLE).toBe('UPLOAD_STORAGE_UNAVAILABLE')
  })

  it('has correct values for conflict errors', () => {
    expect(ErrorCode.EMAIL_ALREADY_EXISTS).toBe('EMAIL_ALREADY_EXISTS')
    expect(ErrorCode.FILTER_ALREADY_BOUND).toBe('FILTER_ALREADY_BOUND')
    expect(ErrorCode.DUPLICATE_RESOURCE).toBe('DUPLICATE_RESOURCE')
  })

  it('has correct values for processing errors', () => {
    expect(ErrorCode.PROCESSING_FAILED).toBe('PROCESSING_FAILED')
    expect(ErrorCode.PROCESSING_IN_PROGRESS).toBe('PROCESSING_IN_PROGRESS')
    expect(ErrorCode.INVALID_TRANSITION).toBe('INVALID_TRANSITION')
  })
})
