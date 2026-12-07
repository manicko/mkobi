/**
 * Per-request axios configuration extensions.
 *
 * The response interceptor owns a single error-surface policy (one surface per
 * context). It cannot see which UI surface displayed a request, so the opt-out
 * and the feature scope must be carried on the request itself — the caller
 * knows the context.
 */

import type { ErrorScope } from './errorSurfaces'

declare module 'axios' {
  export interface AxiosRequestConfig {
    /**
     * When true, the response interceptor never raises a toast for this request.
     * The caller is responsible for surfacing the failure on its own surface —
     * a persistent inline message for a main view, for example.
     *
     * It is deliberately per-request and not per-error-class: the interceptor
     * cannot infer the displaying surface from the error shape alone.
     */
    skipErrorToast?: boolean
    /**
     * The feature whose error wording this request resolves.
     *
     * The owning API module attaches it explicitly, so a shared code such as
     * VALIDATION_ERROR resolves to that feature's sentence regardless of which
     * route loaded first. It is optional: an unscoped request keeps the shared
     * vocabulary, and the interceptor never infers a scope from the URL.
     */
    errorScope?: ErrorScope
    /** Return an original 401 without acquiring or replaying a credential. */
    skipAuthRefresh?: boolean
    /** The exact authority revision captured before dispatch. */
    authSessionRevision?: number
    /** Preserve only a captured Bearer on the built-in, opted-out logout. */
    preserveLogoutAuthorization?: boolean
    /** Internal marker for the single legacy same-session replay. */
    authRefreshAttempted?: boolean
  }
}

export {}
