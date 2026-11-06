import { axiosInstance } from '../../../shared/api/axiosInstance'
import { getAuthenticatedSessionAuthority } from '../../../shared/auth/tokenStore'
import type { ChangePasswordRequest } from '../../../shared/types/api.types'
export { getProfile } from '../../auth/api/authApi'

export async function deleteAccount(authSessionRevision = getAuthenticatedSessionAuthority().revision): Promise<void> {
  await axiosInstance.delete('/users/me', { authSessionRevision, skipAuthRefresh: true, skipErrorToast: true })
}

export async function changePassword(
  data: ChangePasswordRequest, authSessionRevision = getAuthenticatedSessionAuthority().revision,
): Promise<void> {
  await axiosInstance.post('/auth/change-password', data, { authSessionRevision, skipAuthRefresh: true, skipErrorToast: true })
}
