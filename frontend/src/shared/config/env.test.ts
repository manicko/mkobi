/// <reference types="node" />
import { describe, it, expect, afterEach, vi } from 'vitest'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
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

// Cross-language parity (CFG-113): the backend declares the mounted prefix
// once in app.py; the SPA default is checked against it. Python is parsed as
// text, never imported -- fe-test is host-native vitest with no Python
// guarantee, mirroring enums.test.ts. This is the drift guard: if the backend
// API_PREFIX value changes, or a hardcoded prefix= literal returns, these fail.
const BACKEND_APP_PATH = resolve(process.cwd(), '../src/mkobi/app.py')

describe('API prefix parity with the backend', () => {
  it('reads the single declared API_PREFIX from app.py', () => {
    const source = readFileSync(BACKEND_APP_PATH, 'utf-8')
    const match = /^API_PREFIX:\s*Final\[str\]\s*=\s*"([^"]*)"\s*$/m.exec(source)
    expect(match, 'app.py must declare API_PREFIX once at module scope').not.toBeNull()
    // The SPA default must trace to the backend's declared prefix.
    expect(match![1]).toBe('/api/v1')
  })

  it('does not leave a hardcoded prefix= literal in app.py', () => {
    const source = readFileSync(BACKEND_APP_PATH, 'utf-8')
    expect(source).not.toMatch(/prefix\s*=\s*"\/api\/v1"/)
  })
})
