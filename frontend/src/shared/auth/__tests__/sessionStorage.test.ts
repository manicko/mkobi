import { beforeEach, expect, it } from 'vitest'
import { AUTHENTICATED_SESSION_STORAGE_PREFIX as prefix, clearAuthenticatedSessionStorage } from '../sessionStorage'

beforeEach(() => { sessionStorage.clear() })

it('clears the authenticated namespace and preserves unrelated session records', () => {
  sessionStorage.setItem(`${prefix}filters:dashboard`, '{"selection":[] }')
  sessionStorage.setItem(`${prefix}upload:dashboard`, 'upload-status')
  sessionStorage.setItem(`other-${prefix}filters`, 'keep')
  sessionStorage.setItem('chart-palette', 'D')
  clearAuthenticatedSessionStorage()
  expect(sessionStorage.length).toBe(2)
  expect(sessionStorage.getItem(`other-${prefix}filters`)).toBe('keep')
  expect(sessionStorage.getItem('chart-palette')).toBe('D')
})
