import { axiosInstance } from '../../../shared/api/axiosInstance'
import { registerFeatureErrorMessages } from '../../../shared/api/errorSurfaces'
import { getAuthenticatedSessionAuthority } from '../../../shared/auth/tokenStore'
import type { ChangePasswordRequest } from '../../../shared/types/api.types'
import { userErrorMessages } from '../model/errorMessages'
export { getProfile } from '../../auth/api/authApi'

// The users feature owns its error wording: register the pure map at this API
// boundary so it is present exactly when the feature loads.
registerFeatureErrorMessages('users', userErrorMessages)

export async function deleteAccount(authSessionRevision = getAuthenticatedSessionAuthority().revision): Promise<void> {
  await axiosInstance.delete('/users/me', {
    authSessionRevision, skipAuthRefresh: true, skipErrorToast: true, errorScope: 'users',
  })
}

export async function changePassword(
  data: ChangePasswordRequest, authSessionRevision = getAuthenticatedSessionAuthority().revision,
): Promise<void> {
  await axiosInstance.post('/auth/change-password', data, {
    authSessionRevision, skipAuthRefresh: true, skipErrorToast: true, errorScope: 'users',
  })
}
