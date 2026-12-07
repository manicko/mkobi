import { describe, expect, it } from 'vitest'
import { classifyIdentityFailure, IdentityFailureKind } from '../identityFailure'
import { AuthSessionSupersededError } from '../tokenStore'

/** An axios-shaped failure carrying a served problem document. */
function servedFailure(status: number, code?: string): Error {
  return Object.assign(new Error(`Request failed with status code ${status}`), {
    isAxiosError: true,
    response: {
      status, statusText: 'Error', headers: {}, config: {},
      data: code ? { code, detail: 'refused' } : {},
    },
  })
}

describe('classifyIdentityFailure', () => {
  it('drops work that belongs to another session', () => {
    expect(classifyIdentityFailure(new AuthSessionSupersededError()))
      .toBe(IdentityFailureKind.SUPERSEDED)
  })

  it.each([
    ['INVALID_TOKEN', 'INVALID_TOKEN'],
    ['TOKEN_REVOKED', 'TOKEN_REVOKED'],
    ['AUTHENTICATION_FAILED', 'AUTHENTICATION_FAILED'],
  ])('treats %s as a terminal credential rejection', (_label, code) => {
    expect(classifyIdentityFailure(servedFailure(401, code))).toBe(IdentityFailureKind.TERMINAL)
  })

  it('treats a bare 401 as a terminal credential rejection', () => {
    expect(classifyIdentityFailure(servedFailure(401))).toBe(IdentityFailureKind.TERMINAL)
  })

  it.each([
    ['an unavailable backing service', servedFailure(503, 'SERVICE_UNAVAILABLE')],
    ['throttling', servedFailure(429, 'RATE_LIMIT_EXCEEDED')],
    ['a server fault', servedFailure(500, 'INTERNAL_ERROR')],
    ['an unexpected client-side problem status', servedFailure(409, 'DUPLICATE_RESOURCE')],
    ['a transport failure with no response', Object.assign(new Error('Network Error'), { isAxiosError: true })],
    ['a wiring fault without an HTTP shape', new Error('Refresh handler not registered')],
  ])('treats %s as transient', (_label, error) => {
    expect(classifyIdentityFailure(error)).toBe(IdentityFailureKind.TRANSIENT)
  })
})
