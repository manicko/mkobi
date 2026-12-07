import { ErrorCode } from '../../../shared/types/enums'

/**
 * Dashboards feature error message map with English strings.
 * Contains error codes specific to dashboard operations.
 *
 * The pure map is registered under the `dashboards` scope by the dashboards API
 * boundary (`api/dashboardApi.ts`), so it is present exactly when the feature
 * loads.
 */
export const dashboardErrorMessages: Partial<Record<ErrorCode, string>> = {
  [ErrorCode.DASHBOARD_NOT_FOUND]: 'Dashboard not found or has been deleted',
  [ErrorCode.PERMISSION_DENIED]: 'You do not have permission to perform this action',
  [ErrorCode.ACCESS_DENIED]: 'Access to dashboard denied',
  [ErrorCode.VALIDATION_ERROR]: 'Dashboard data validation error',
}
