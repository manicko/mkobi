import { describe, it, expect } from 'vitest'
import { getErrorMessage, sharedErrorMessages, DEFAULT_ERROR_MESSAGE } from '../errorMessages'
import { extractApiError } from '../errorHandler'
import { ErrorCode } from '../../types/enums'

const unknownWireCode = 'UNRECOGNIZED_UPLOAD_STATUS' as ErrorCode

describe('getErrorMessage', () => {
  it('falls back to shared message when feature message not provided', () => {
    const result = getErrorMessage(ErrorCode.AUTHENTICATION_FAILED)

    expect(result).toBe(sharedErrorMessages[ErrorCode.AUTHENTICATION_FAILED])
  })

  it('returns shared message when feature map is empty', () => {
    const result = getErrorMessage(ErrorCode.GRAPH_NOT_FOUND, {})

    // Empty feature map falls back to shared map
    expect(result).toBe(sharedErrorMessages[ErrorCode.GRAPH_NOT_FOUND])
  })

  it('feature message takes priority over shared message', () => {
    const featureMessages = {
      [ErrorCode.AUTHENTICATION_FAILED]: 'Custom auth message',
    }

    const result = getErrorMessage(ErrorCode.AUTHENTICATION_FAILED, featureMessages)

    expect(result).toBe('Custom auth message')
    expect(result).not.toBe(sharedErrorMessages[ErrorCode.AUTHENTICATION_FAILED])
  })

  it('uses the shared message before server detail for a known code', () => {
    const result = getErrorMessage(
      ErrorCode.DASHBOARD_NOT_FOUND,
      {},
      'Custom detail message',
    )

    expect(result).toBe(sharedErrorMessages[ErrorCode.DASHBOARD_NOT_FOUND])
  })

  it('uses server detail for an unknown wire code', () => {
    expect(getErrorMessage(unknownWireCode, {}, 'Server detail')).toBe('Server detail')
  })

  it('uses the default message for an unknown wire code without detail', () => {
    expect(getErrorMessage(unknownWireCode)).toBe('An error occurred')
  })

  it('serves a user-visible sentence for every chart limit code', () => {
    const exceeded = getErrorMessage(ErrorCode.DASHBOARD_CHART_LIMIT_EXCEEDED)
    const drift = getErrorMessage(ErrorCode.DASHBOARD_CHART_LIMIT_DRIFT)

    expect(exceeded).toBe(sharedErrorMessages[ErrorCode.DASHBOARD_CHART_LIMIT_EXCEEDED])
    expect(drift).toBe(sharedErrorMessages[ErrorCode.DASHBOARD_CHART_LIMIT_DRIFT])
    expect(exceeded).toMatch(/chart limit/i)
    expect(drift).toMatch(/charts/i)
    expect(exceeded).not.toBe(DEFAULT_ERROR_MESSAGE)
    expect(drift).not.toBe(DEFAULT_ERROR_MESSAGE)
  })

  it('surfaces the 409 chart-limit refusal sentence from its wire body', () => {
    // D14: a chart-creation or package-apply refusal arrives as RFC 9457 with
    // the code plus a server detail. The shared formatter -- extractApiError
    // then getErrorMessage, the same chain the response interceptor runs --
    // must publish the catalogue sentence, not the bare enum or the raw detail.
    const refusal = {
      response: {
        status: 409,
        data: {
          type: 'https://mkobi/errors/DASHBOARD_CHART_LIMIT_EXCEEDED',
          title: 'Dashboard chart limit exceeded',
          status: 409,
          code: 'DASHBOARD_CHART_LIMIT_EXCEEDED',
          detail: 'This dashboard holds 50 charts, the configured ceiling.',
        },
      },
    }

    const { code } = extractApiError(refusal)
    expect(code).toBe(ErrorCode.DASHBOARD_CHART_LIMIT_EXCEEDED)

    const sentence = getErrorMessage(code)
    expect(sentence).toBe(sharedErrorMessages[ErrorCode.DASHBOARD_CHART_LIMIT_EXCEEDED])
    expect(sentence).toMatch(/chart limit/i)
    expect(sentence).not.toBe(refusal.response.data.detail)
  })
})

describe('sharedErrorMessages', () => {
  it('contains all general error codes', () => {
    expect(sharedErrorMessages[ErrorCode.INTERNAL_ERROR]).toBeDefined()
    expect(sharedErrorMessages[ErrorCode.SERVICE_UNAVAILABLE]).toBeDefined()
    expect(sharedErrorMessages[ErrorCode.RATE_LIMIT_EXCEEDED]).toBeDefined()
    expect(sharedErrorMessages[ErrorCode.METHOD_NOT_ALLOWED]).toBeDefined()
  })

  it('contains all authentication error codes', () => {
    expect(sharedErrorMessages[ErrorCode.AUTHENTICATION_FAILED]).toBeDefined()
    expect(sharedErrorMessages[ErrorCode.TOKEN_REVOKED]).toBeDefined()
    expect(sharedErrorMessages[ErrorCode.INVALID_TOKEN]).toBeDefined()
  })

  it('contains all authorization error codes', () => {
    expect(sharedErrorMessages[ErrorCode.PERMISSION_DENIED]).toBeDefined()
    expect(sharedErrorMessages[ErrorCode.INSUFFICIENT_PERMISSIONS]).toBeDefined()
    expect(sharedErrorMessages[ErrorCode.ACCESS_DENIED]).toBeDefined()
  })

  it('contains all resource error codes', () => {
    expect(sharedErrorMessages[ErrorCode.NOT_FOUND]).toBeDefined()
    expect(sharedErrorMessages[ErrorCode.DASHBOARD_NOT_FOUND]).toBeDefined()
    expect(sharedErrorMessages[ErrorCode.USER_NOT_FOUND]).toBeDefined()
    expect(sharedErrorMessages[ErrorCode.GRAPH_NOT_FOUND]).toBeDefined()
    expect(sharedErrorMessages[ErrorCode.FILTER_NOT_FOUND]).toBeDefined()
    expect(sharedErrorMessages[ErrorCode.LAYOUT_NOT_FOUND]).toBeDefined()
    expect(sharedErrorMessages[ErrorCode.PROCESSING_CONFIG_NOT_FOUND]).toBeDefined()
  })

  it('contains all validation error codes', () => {
    expect(sharedErrorMessages[ErrorCode.VALIDATION_ERROR]).toBeDefined()
    expect(sharedErrorMessages[ErrorCode.INVALID_EMAIL]).toBeDefined()
    expect(sharedErrorMessages[ErrorCode.INVALID_PASSWORD]).toBeDefined()
    expect(sharedErrorMessages[ErrorCode.MISSING_REQUIRED_FIELD]).toBeDefined()
    expect(sharedErrorMessages[ErrorCode.INVALID_FIELD_VALUE]).toBeDefined()
  })

  it('contains all file error codes', () => {
    expect(sharedErrorMessages[ErrorCode.FILE_UPLOAD_ERROR]).toBeDefined()
    expect(sharedErrorMessages[ErrorCode.FILE_TOO_LARGE]).toBeDefined()
    expect(sharedErrorMessages[ErrorCode.INVALID_FILE_TYPE]).toBeDefined()
    expect(sharedErrorMessages[ErrorCode.FILE_PROCESSING_ERROR]).toBeDefined()
  })

  it('contains all conflict error codes', () => {
    expect(sharedErrorMessages[ErrorCode.EMAIL_ALREADY_EXISTS]).toBeDefined()
    expect(sharedErrorMessages[ErrorCode.FILTER_ALREADY_BOUND]).toBeDefined()
    expect(sharedErrorMessages[ErrorCode.DUPLICATE_RESOURCE]).toBeDefined()
  })

  it('contains all processing error codes', () => {
    expect(sharedErrorMessages[ErrorCode.PROCESSING_FAILED]).toBeDefined()
    expect(sharedErrorMessages[ErrorCode.PROCESSING_IN_PROGRESS]).toBeDefined()
    expect(sharedErrorMessages[ErrorCode.INVALID_TRANSITION]).toBeDefined()
  })

  it('contains the managed generation conflict message', () => {
    expect(sharedErrorMessages[ErrorCode.DASHBOARD_PACKAGE_GENERATION_CONFLICT]).toBeDefined()
  })

  it('contains the managed data incompatible message', () => {
    expect(
      sharedErrorMessages[ErrorCode.DASHBOARD_PACKAGE_DATA_INCOMPATIBLE],
    ).toBe('Dashboard data requires reupload')
  })

  it('contains the managed package query required message', () => {
    expect(sharedErrorMessages[ErrorCode.DASHBOARD_PACKAGE_QUERY_REQUIRED]).toBe(
      'This dashboard is package-bound; it must be read through the package query endpoint',
    )
  })

  it('all messages are in English', () => {
    const cyrillicPattern = /[а-яё]/i
    Object.values(sharedErrorMessages).forEach((message) => {
      expect(cyrillicPattern.test(message)).toBe(false)
    })
  })

  it('defines a message for every error code (total Record)', () => {
    for (const code of Object.values(ErrorCode)) {
      expect(sharedErrorMessages[code], `missing shared message for ${code}`).toBeTruthy()
    }
  })
})
