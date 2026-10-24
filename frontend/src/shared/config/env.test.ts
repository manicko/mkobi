import { describe, it, expect, afterEach, vi } from 'vitest'
import { getApiBaseUrl } from './env'

describe('env', () => {
  afterEach(() => {
    vi.unstubAllEnvs()
  })

  it('returns the configured VITE_API_URL when set', () => {
    vi.stubEnv('VITE_API_URL', 'https://api.example.com/api/v1')
    expect(getApiBaseUrl()).toBe('https://api.example.com/api/v1')
  })

  it('falls back to the same-origin default when VITE_API_URL is unset', () => {
    vi.stubEnv('VITE_API_URL', '')
    expect(getApiBaseUrl()).toBe('/api/v1')
  })

  it('resolves the same-origin default in a production build without VITE_API_URL', () => {
    vi.stubEnv('DEV', false)
    vi.stubEnv('VITE_API_URL', '')
    expect(getApiBaseUrl()).toBe('/api/v1')
  })

  it('prefers VITE_API_URL in a production build when it is set', () => {
    vi.stubEnv('DEV', false)
    vi.stubEnv('VITE_API_URL', 'https://api.example.com/api/v1')
    expect(getApiBaseUrl()).toBe('https://api.example.com/api/v1')
  })
})
