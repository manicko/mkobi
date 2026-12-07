/**
 * Build-time configuration read by the SPA.
 *
 * `baseURL` is read from `VITE_API_URL` when set, otherwise it defaults to the
 * same-origin `/api/v1` path that the dev proxy and the production reverse
 * proxy both serve. This default MUST equal the backend's single declared
 * prefix, `src/mkobi/app.py::API_PREFIX`; the cross-language parity test in
 * `env.test.ts` fails if the two drift (CFG-113).
 *
 * `VITE_DEV_SESSION_TOKEN_STORAGE` is the only other build-time variable and is
 * read through the single predicate below.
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

/** The environment variable that opts a development build into token storage. */
export const DEV_SESSION_TOKEN_STORAGE_ENV_VAR = 'VITE_DEV_SESSION_TOKEN_STORAGE'

/**
 * Whether this build may persist the access token in `sessionStorage`.
 *
 * Persistent storage is a development-only convenience, so the opt-in is
 * enabled only when BOTH of these hold:
 *
 * - the build is not a production build (`import.meta.env.PROD` is `false`), and
 * - `VITE_DEV_SESSION_TOKEN_STORAGE` is exactly the string `'true'`.
 *
 * Any other value (`'1'`, `'TRUE'`, `'yes'`, empty) keeps the in-memory
 * default. The production conjunction is deliberate: Vite compiles
 * `import.meta.env.PROD` to a literal `true` in a production build, so the
 * persistence branch folds away and cannot be re-enabled by supplying the flag.
 */
export function isDevelopmentTokenStorageEnabled(): boolean {
  // Vite types `import.meta.env` values as `any`; compare as `unknown` against
  // the exact string so no other truthy value can enable persistence.
  const configured: unknown = import.meta.env.VITE_DEV_SESSION_TOKEN_STORAGE
  return !import.meta.env.PROD && configured === 'true'
}
