import { describe, it, expect } from 'vitest'
import { ErrorCode } from '../../../../shared/types/enums'
import { getFeatureErrorMessage } from '../../../../shared/api/errorSurfaces'
import { dashboardErrorMessages } from '../errorMessages'
// Side-effect import: the dashboards API boundary registers the pure map under
// the `dashboards` scope, which is the path production uses.
import '../../api/dashboardApi'

describe('dashboardErrorMessages', () => {
  it('contains all required dashboard error codes', () => {
    expect(dashboardErrorMessages[ErrorCode.DASHBOARD_NOT_FOUND]).toBe('Dashboard not found or has been deleted')
    expect(dashboardErrorMessages[ErrorCode.PERMISSION_DENIED]).toBe('You do not have permission to perform this action')
    expect(dashboardErrorMessages[ErrorCode.ACCESS_DENIED]).toBe('Access to dashboard denied')
    expect(dashboardErrorMessages[ErrorCode.VALIDATION_ERROR]).toBe('Dashboard data validation error')
  })

  it('is registered under the dashboards scope at the dashboards API boundary', () => {
    expect(getFeatureErrorMessage(ErrorCode.VALIDATION_ERROR, 'dashboards'))
      .toBe('Dashboard data validation error')
  })
})
