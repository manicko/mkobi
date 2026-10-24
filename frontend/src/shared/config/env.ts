/**
 * Single accessor for the API base URL.
 *
 * `baseURL` is read from `VITE_API_URL` when set, otherwise it defaults to the
 * same-origin `/api/v1` path that the dev proxy and the production reverse
 * proxy both serve. This default MUST equal the backend's single declared
 * prefix, `src/mkobi/app.py::API_PREFIX`; the cross-language parity test in
 * `env.test.ts` fails if the two drift (CFG-113).
 */
const DEFAULT_API_BASE_URL = '/api/v1'

/** The environment variable that overrides the API base URL. */
export const API_URL_ENV_VAR = 'VITE_API_URL'

/**
 * Resolve the API base URL for this build.
 *
 * Returns the same-origin default when `VITE_API_URL` is unset or empty.
 */
export function getApiBaseUrl(): string {
  // Vite types `import.meta.env` values as `any`; read it as `unknown` first so
  // narrowing happens here rather than leaking an `any` into the return type.
  const configured: unknown = import.meta.env.VITE_API_URL
  if (typeof configured === 'string' && configured.length > 0) {
    return configured
  }
  return DEFAULT_API_BASE_URL
}
