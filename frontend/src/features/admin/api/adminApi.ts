import { axiosInstance } from '../../../shared/api/axiosInstance'
import { registerFeatureErrorMessages } from '../../../shared/api/errorSurfaces'
import type {
  AdminUser,
  CreateUserRequest,
  RegistrationRequestItem,
  DashboardAdmin,
  CreateDashboardRequest,
  UpdateDashboardRequest,
  GrantAccessRequest,
  ProcessingLog,
  LogFilters,
  LayoutRead,
  DashboardDetail,
} from '../../../shared/types/api.types'
import { adminErrorMessages } from '../model/errorMessages'

// The admin feature owns its error wording: register the pure map at this API
// boundary so it is present exactly when the feature loads, never as a global
// side effect. Every request below carries the same scope for the interceptor.
registerFeatureErrorMessages('admin', adminErrorMessages)

// One notification per occurrence. Every admin command is dispatched from a
// surface that already renders its own message — the management grids show one
// local error toast, the retrieval dialogs one inline reason, the log view one
// inline alert. Those call sites therefore opt out of the interceptor toast
// (`skipErrorToast`) per request; the opt-out is never the default, so a
// background read keeps the interceptor notification. The list reads below
// (`getUsers`, `getRegistrationRequests`, `getDashboardsAdmin`) render no local
// error surface, so they keep it.

// User Management API

/**
 * The admin user list.
 *
 * One owner for the key: the list query below registers under it, and every
 * admin write that changes a user — including an approved registration request
 * — refreshes this exact family rather than an ad-hoc literal.
 */
export const adminUsersQueryKey = ['admin', 'users'] as const

export async function getUsers(): Promise<AdminUser[]> {
  const response = await axiosInstance.get<AdminUser[]>('/admin/users', { errorScope: 'admin' })
  return response.data
}

export async function createUser(data: CreateUserRequest): Promise<AdminUser> {
  const response = await axiosInstance.post<AdminUser>('/users/', data, {
    errorScope: 'admin', skipErrorToast: true,
  })
  return response.data
}

export async function changeUserRole(userId: string, role: string): Promise<AdminUser> {
  const response = await axiosInstance.patch<AdminUser>(
    `/admin/users/${userId}/role`, { role }, { errorScope: 'admin', skipErrorToast: true },
  )
  return response.data
}

export async function deleteUser(userId: string): Promise<void> {
  await axiosInstance.delete(`/admin/users/${userId}`, { errorScope: 'admin', skipErrorToast: true })
}

export async function resetUserPassword(userId: string): Promise<{
  message: string
  user_id: string
  retrieval_token: string
}> {
  const response = await axiosInstance.post<{
    message: string
    user_id: string
    retrieval_token: string
  }>(`/admin/users/${userId}/reset-password`, undefined, {
    errorScope: 'admin', skipErrorToast: true,
  })
  return response.data
}

// Registration Requests API
export async function getRegistrationRequests(): Promise<RegistrationRequestItem[]> {
  const response = await axiosInstance.get<RegistrationRequestItem[]>(
    '/admin/registration-requests', { errorScope: 'admin' },
  )
  return response.data
}

export async function approveRequest(requestId: string): Promise<{
  message: string
  user_id: string
  retrieval_token: string
}> {
  const response = await axiosInstance.post<{
    message: string
    user_id: string
    retrieval_token: string
  }>(`/admin/registration-requests/${requestId}/approve`, undefined, {
    errorScope: 'admin', skipErrorToast: true,
  })
  return response.data
}

export async function retrieveTempPassword(retrievalToken: string): Promise<{
  temp_password: string
}> {
  const response = await axiosInstance.post<{ temp_password: string }>(
    '/admin/temp-passwords',
    { retrieval_token: retrievalToken },
    { errorScope: 'admin', skipErrorToast: true }
  )
  return response.data
}

export async function rejectRequest(requestId: string): Promise<void> {
  await axiosInstance.post(
    `/admin/registration-requests/${requestId}/reject`, undefined,
    { errorScope: 'admin', skipErrorToast: true },
  )
}

// Layout API
// Part of the caller-owned create command: a layout read that fails inside a
// creation must not toast on its own, because the dialog reports the creation.
export async function getLayouts(): Promise<LayoutRead[]> {
  const response = await axiosInstance.get<LayoutRead[]>('/layouts', {
    errorScope: 'admin', skipErrorToast: true,
  })
  return response.data
}

export async function getLayoutByName(name: string): Promise<LayoutRead | null> {
  const layouts = await getLayouts()
  return layouts.find((layout) => layout.name === name) || null
}

// Dashboard Management API
export async function getDashboardsAdmin(): Promise<DashboardAdmin[]> {
  const response = await axiosInstance.get<DashboardAdmin[]>('/dashboards/', { errorScope: 'admin' })
  return response.data
}

export async function createDashboard(data: CreateDashboardRequest): Promise<DashboardDetail> {
  const payload: Record<string, unknown> = { name: data.name }
  if (data.description) {
    payload.description = data.description
  }
  // Fetch layout by name dynamically instead of using hardcoded UUID mapping
  if (data.layout) {
    const layout = await getLayoutByName(data.layout)
    if (layout) {
      payload.layout_id = layout.id
    }
    // Graceful fallback: layout_id is optional, backend will use default if not provided
  }
  // config is optional - will use backend default if not provided
  const response = await axiosInstance.post<DashboardDetail>('/dashboards/', payload, {
    errorScope: 'admin', skipErrorToast: true,
  })
  return response.data
}

export async function updateDashboard(
  dashboardId: string,
  data: UpdateDashboardRequest,
): Promise<DashboardDetail> {
  const response = await axiosInstance.put<DashboardDetail>(
    `/dashboards/${dashboardId}`, data, { errorScope: 'admin', skipErrorToast: true },
  )
  return response.data
}

export async function deleteDashboard(dashboardId: string): Promise<void> {
  await axiosInstance.delete(`/dashboards/${dashboardId}`, { errorScope: 'admin', skipErrorToast: true })
}

export async function grantDashboardAccess(dashboardId: string, data: GrantAccessRequest): Promise<void> {
  await axiosInstance.post(`/dashboards/${dashboardId}/access`, {
    ...data,
    dashboard_id: dashboardId,
  }, { errorScope: 'admin', skipErrorToast: true })
}

// Logs API
// The log view renders the failure inline above its retained rows, so the log
// read is caller-owned; the interceptor must not raise a second surface.
export async function getLogs(filters?: LogFilters): Promise<ProcessingLog[]> {
  const response = await axiosInstance.get<ProcessingLog[]>(
    '/admin/logs/', { params: filters, errorScope: 'admin', skipErrorToast: true },
  )
  return response.data
}