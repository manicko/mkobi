import type { AxiosResponse } from 'axios'
import { axiosInstance } from '../../../shared/api/axiosInstance'
import type { ErrorExtractionResult } from '../../../shared/api/errorHandler'
import { extractApiError } from '../../../shared/api/errorHandler'
import {
  AuthSessionSupersededError,
  getAuthenticatedSessionAuthority,
  isAuthenticatedSessionCurrent,
} from '../../../shared/auth/tokenStore'
import { ErrorCode } from '../../../shared/types/enums'
import type {
  CapturedSessionAuthority,
  DashboardPackageCatalogPage,
  DashboardPackageCatalogQuery,
  DashboardPackageCreateRequest,
  DashboardPackageCreateResult,
} from '../model/dashboardPackage.types'

const CATALOG_PATH = '/dashboards/packages'

function applyPath(packageKey: string): string {
  return `${CATALOG_PATH}/${encodeURIComponent(packageKey)}/apply`
}

/** Read one bounded page of the admin catalog; the caller's signal aborts it. */
export async function listDashboardPackages(
  query: DashboardPackageCatalogQuery = {},
  signal?: AbortSignal,
): Promise<DashboardPackageCatalogPage> {
  const response = await axiosInstance.get<DashboardPackageCatalogPage>(CATALOG_PATH, {
    params: { q: query.q, offset: query.offset, limit: query.limit },
    signal,
    errorScope: 'admin',
  })
  return response.data
}

/**
 * Capture the authenticated-session authority as it is right now.
 *
 * A caller captures once, before dispatch, and passes the same value to
 * {@link createDashboardFromPackage} and to {@link isSessionAuthorityCurrent}.
 */
export function captureSessionAuthority(): CapturedSessionAuthority {
  return { revision: getAuthenticatedSessionAuthority().revision }
}

/** Whether the captured authority is still the live, unrevoked session. */
export function isSessionAuthorityCurrent(authority: CapturedSessionAuthority): boolean {
  return isAuthenticatedSessionCurrent(authority.revision)
}

function pickDashboardId(data: unknown): string | null {
  if (typeof data !== 'object' || data === null) return null
  const dashboardId = (data as Record<string, unknown>).dashboard_id
  return typeof dashboardId === 'string' && dashboardId.length > 0 ? dashboardId : null
}

/** A creation the caller cannot rely on: a definite refusal or an unusable reply. */
export class DashboardPackageCreationError extends Error {
  /** The structured surface of the failure, when the server sent one. */
  readonly apiError: ErrorExtractionResult

  constructor(apiError: ErrorExtractionResult) {
    super(apiError.message)
    this.name = 'DashboardPackageCreationError'
    this.apiError = apiError
  }
}

function settleCreation(
  authority: CapturedSessionAuthority,
  data: unknown,
): DashboardPackageCreateResult {
  // A response that lands after the authority moved must never become success.
  if (!isAuthenticatedSessionCurrent(authority.revision)) {
    throw new AuthSessionSupersededError()
  }
  const dashboardId = pickDashboardId(data)
  if (dashboardId === null) {
    throw new DashboardPackageCreationError({
      code: ErrorCode.INTERNAL_ERROR,
      message: 'The creation response did not include a dashboard id',
    })
  }
  return { dashboardId }
}

function rejectCreation(authority: CapturedSessionAuthority, error: unknown): never {
  if (!isAuthenticatedSessionCurrent(authority.revision)) {
    throw new AuthSessionSupersededError()
  }
  throw new DashboardPackageCreationError(extractApiError(error))
}

/**
 * Create one new dashboard instance from a trusted package with a single POST.
 *
 * The payload is closed to `name` and optional `description`: no dashboard id,
 * layout, config or acknowledgment. The request opts out of the interceptor's
 * single refresh-and-replay — a creation is not safe to repeat — and is fenced
 * to the authority captured before dispatch. Its outcome is resolve-or-throw:
 * a returned `dashboardId` is usable only for a still-current session.
 */
export async function createDashboardFromPackage(
  packageKey: string,
  request: DashboardPackageCreateRequest,
  authority: CapturedSessionAuthority,
): Promise<DashboardPackageCreateResult> {
  let response: AxiosResponse<unknown>
  try {
    response = await axiosInstance.post<unknown>(applyPath(packageKey), request, {
      skipAuthRefresh: true,
      authSessionRevision: authority.revision,
      errorScope: 'admin',
    })
  } catch (error) {
    rejectCreation(authority, error)
  }
  return settleCreation(authority, response.data)
}
