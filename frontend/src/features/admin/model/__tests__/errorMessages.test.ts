import { describe, it, expect } from 'vitest'
import { ErrorCode } from '../../../../shared/types/enums'
import { getFeatureErrorMessage } from '../../../../shared/api/errorSurfaces'
import { adminErrorMessages } from '../errorMessages'
// Side-effect import: the admin API boundary registers the pure map under the
// `admin` scope, which is the path production uses.
import '../../api/adminApi'

describe('adminErrorMessages', () => {
  it('contains all required admin error codes', () => {
    expect(adminErrorMessages[ErrorCode.USER_NOT_FOUND]).toBe('User not found in system')
    expect(adminErrorMessages[ErrorCode.PERMISSION_DENIED]).toBe('Insufficient permissions for administrative operation')
    expect(adminErrorMessages[ErrorCode.EMAIL_ALREADY_EXISTS]).toBe('A user with this email already exists')
    expect(adminErrorMessages[ErrorCode.VALIDATION_ERROR]).toBe('Administrative data validation error')
  })

  it('is registered under the admin scope at the admin API boundary', () => {
    expect(getFeatureErrorMessage(ErrorCode.VALIDATION_ERROR, 'admin'))
      .toBe('Administrative data validation error')
  })
})
