import { ErrorCode } from '../../../shared/types/enums'

/**
 * Users feature error message map with English strings.
 * Contains error codes specific to user profile operations.
 *
 * The pure map is registered under the `users` scope by the users API boundary
 * (`api/userApi.ts`), so it is present exactly when the feature loads.
 */
export const userErrorMessages: Partial<Record<ErrorCode, string>> = {
  [ErrorCode.USER_NOT_FOUND]: 'User not found',
  [ErrorCode.INVALID_PASSWORD]: 'Current password is incorrect',
  [ErrorCode.VALIDATION_ERROR]: 'Profile data validation error',
}
