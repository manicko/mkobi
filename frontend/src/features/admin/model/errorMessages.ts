import { ErrorCode } from '../../../shared/types/enums'

/**
 * Admin feature error message map with English strings.
 * Contains error codes specific to admin operations.
 *
 * The pure map is registered under the `admin` scope by the admin API boundary
 * (`api/adminApi.ts`), so it is present exactly when the feature loads.
 */
export const adminErrorMessages: Partial<Record<ErrorCode, string>> = {
  [ErrorCode.USER_NOT_FOUND]: 'User not found in system',
  [ErrorCode.PERMISSION_DENIED]: 'Insufficient permissions for administrative operation',
  [ErrorCode.EMAIL_ALREADY_EXISTS]: 'A user with this email already exists',
  [ErrorCode.VALIDATION_ERROR]: 'Administrative data validation error',
  [ErrorCode.INVALID_TRANSITION]: 'Invalid status transition for processing log',
}
