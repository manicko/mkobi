import { describe, it, expect } from 'vitest'
import { ErrorCode } from '../../../../shared/types/enums'
import { getFeatureErrorMessage } from '../../../../shared/api/errorSurfaces'
import { userErrorMessages } from '../errorMessages'
// Side-effect import: the users API boundary registers the pure map under the
// `users` scope, which is the path production uses.
import '../../api/userApi'

describe('userErrorMessages', () => {
  it('contains all required user error codes', () => {
    expect(userErrorMessages[ErrorCode.USER_NOT_FOUND]).toBe('User not found')
    expect(userErrorMessages[ErrorCode.INVALID_PASSWORD]).toBe('Current password is incorrect')
    expect(userErrorMessages[ErrorCode.VALIDATION_ERROR]).toBe('Profile data validation error')
  })

  it('is registered under the users scope at the users API boundary', () => {
    expect(getFeatureErrorMessage(ErrorCode.VALIDATION_ERROR, 'users'))
      .toBe('Profile data validation error')
  })
})
