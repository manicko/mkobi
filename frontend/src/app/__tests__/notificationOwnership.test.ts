/**
 * One notification owner per operation.
 *
 * The response interceptor raises a toast for any failed request that did not
 * ask it not to. A caller that already renders its own message — an inline
 * error, a stale indication or a single local toast — must therefore opt out
 * per request (`skipErrorToast`). The opt-out is per call site, never a global
 * default, so a background read keeps the interceptor notification.
 *
 * These cases pin that split at the transport boundary: the real API modules
 * dispatch through the real `axiosInstance`, and the recording adapter reports
 * the configuration each request actually carried. UI suites mock these API
 * modules, so they cannot see this contract.
 */

import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import type { AxiosAdapter, AxiosResponse, InternalAxiosRequestConfig } from 'axios'
import { axiosInstance } from '../../shared/api/axiosInstance'
import * as adminApi from '../../features/admin/api/adminApi'
import { dashboardApi } from '../../features/dashboards/api/dashboardApi'
import { changePassword, deleteAccount } from '../../features/users/api/userApi'
import { DashboardPermission, UserRole } from '../../shared/types/enums'

interface RecordedRequest {
  readonly config: InternalAxiosRequestConfig
}

interface RequestCase {
  readonly operation: string
  readonly method: string
  readonly url: string
  readonly dispatch: () => Promise<unknown>
}

const recorded: RecordedRequest[] = []

/** Answer every request with a minimal success so only its config is observed. */
function installRecordingAdapter(): void {
  const adapter: AxiosAdapter = (config: InternalAxiosRequestConfig) => {
    recorded.push({ config })
    const response: AxiosResponse = {
      data: config.url === '/layouts' ? [] : {},
      status: 200,
      statusText: 'OK',
      headers: {},
      config,
    }
    return Promise.resolve(response)
  }
  axiosInstance.defaults.adapter = adapter
}

async function dispatchOnce(dispatch: () => Promise<unknown>): Promise<InternalAxiosRequestConfig> {
  installRecordingAdapter()
  await dispatch()
  expect(recorded).toHaveLength(1)
  return recorded[0].config
}

beforeEach(() => {
  recorded.length = 0
})

afterEach(() => {
  axiosInstance.defaults.adapter = undefined
})

/**
 * Admin commands whose dispatching surface renders its own single message:
 * the management grids show one local error toast and the retrieval dialogs
 * one inline reason.
 */
const ADMIN_COMMANDS: readonly RequestCase[] = [
  {
    operation: 'createUser',
    method: 'post',
    url: '/users/',
    dispatch: () => adminApi.createUser({ email: 'new@example.test', password: 'Password123!', role: UserRole.VIEWER }),
  },
  { operation: 'changeUserRole', method: 'patch', url: '/admin/users/user-1/role', dispatch: () => adminApi.changeUserRole('user-1', UserRole.EDITOR) },
  { operation: 'deleteUser', method: 'delete', url: '/admin/users/user-1', dispatch: () => adminApi.deleteUser('user-1') },
  { operation: 'resetUserPassword', method: 'post', url: '/admin/users/user-1/reset-password', dispatch: () => adminApi.resetUserPassword('user-1') },
  { operation: 'approveRequest', method: 'post', url: '/admin/registration-requests/req-1/approve', dispatch: () => adminApi.approveRequest('req-1') },
  { operation: 'rejectRequest', method: 'post', url: '/admin/registration-requests/req-1/reject', dispatch: () => adminApi.rejectRequest('req-1') },
  { operation: 'retrieveTempPassword', method: 'post', url: '/admin/temp-passwords', dispatch: () => adminApi.retrieveTempPassword('retrieval-token') },
  { operation: 'getLayouts', method: 'get', url: '/layouts', dispatch: () => adminApi.getLayouts() },
  { operation: 'createDashboard', method: 'post', url: '/dashboards/', dispatch: () => adminApi.createDashboard({ name: 'Board' }) },
  { operation: 'updateDashboard', method: 'put', url: '/dashboards/dash-1', dispatch: () => adminApi.updateDashboard('dash-1', { name: 'Board' }) },
  { operation: 'deleteDashboard', method: 'delete', url: '/dashboards/dash-1', dispatch: () => adminApi.deleteDashboard('dash-1') },
  {
    operation: 'grantDashboardAccess',
    method: 'post',
    url: '/dashboards/dash-1/access',
    dispatch: () => adminApi.grantDashboardAccess('dash-1', {
      dashboard_id: 'dash-1', user_id: 'user-1', permission: DashboardPermission.VIEW,
    }),
  },
]

describe('admin commands are caller-owned', () => {
  it.each(ADMIN_COMMANDS)('$operation opts out of the interceptor toast', async ({ operation, method, url, dispatch }) => {
    const config = await dispatchOnce(dispatch)
    expect(config, operation).toMatchObject({ method, url, skipErrorToast: true, errorScope: 'admin' })
  })

  it('opts the log read out so its inline alert is the only surface', async () => {
    const config = await dispatchOnce(() => adminApi.getLogs())
    expect(config).toMatchObject({ method: 'get', url: '/admin/logs/', skipErrorToast: true, errorScope: 'admin' })
  })
})

/**
 * The admin list reads render no local error surface today, so the interceptor
 * toast is their single notification and must stay. They are the counter-example
 * that proves the opt-out is per call site rather than a policy change.
 */
describe('background admin reads keep the interceptor notification', () => {
  const backgroundReads: readonly RequestCase[] = [
    { operation: 'getUsers', method: 'get', url: '/admin/users', dispatch: () => adminApi.getUsers() },
    { operation: 'getRegistrationRequests', method: 'get', url: '/admin/registration-requests', dispatch: () => adminApi.getRegistrationRequests() },
    { operation: 'getDashboardsAdmin', method: 'get', url: '/dashboards/', dispatch: () => adminApi.getDashboardsAdmin() },
  ]

  it.each(backgroundReads)('$operation does not opt out', async ({ operation, method, url, dispatch }) => {
    const config = await dispatchOnce(dispatch)
    expect(config, operation).toMatchObject({ method, url, errorScope: 'admin' })
    expect(config.skipErrorToast, operation).toBeUndefined()
  })
})

describe('dashboard list query is caller-owned', () => {
  it('opts the my-dashboards read out so the list alert is the only surface', async () => {
    const config = await dispatchOnce(() => dashboardApi.getMyDashboards())
    expect(config).toMatchObject({ method: 'get', url: '/dashboards/my', skipErrorToast: true, errorScope: 'dashboards' })
  })

  it('leaves the filter-values read on the interceptor', async () => {
    const config = await dispatchOnce(() => dashboardApi.getFilterValues('dash-1', 'region'))
    expect(config).toMatchObject({ method: 'get', url: '/dashboards/dash-1/filter-values', errorScope: 'dashboards' })
    expect(config.skipErrorToast).toBeUndefined()
  })
})

describe('user commands are caller-owned', () => {
  it('opts the password change out so the page renders the one message', async () => {
    const config = await dispatchOnce(() => changePassword({
      current_password: 'Old-Password1!', new_password: 'New-Password1!', confirm_password: 'New-Password1!',
    }))
    expect(config).toMatchObject({ method: 'post', url: '/auth/change-password', skipErrorToast: true, errorScope: 'users' })
  })

  it('opts the account deletion out so the profile renders the one message', async () => {
    const config = await dispatchOnce(() => deleteAccount())
    expect(config).toMatchObject({ method: 'delete', url: '/users/me', skipErrorToast: true, errorScope: 'users' })
  })
})
