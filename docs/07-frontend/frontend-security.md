---
id: frontend-security
domain: frontend
tags:
  - jwt-security
  - cors
  - file-upload-security
  - role-based-access
  - email-validation
  - xss-prevention
related:
  - frontend-auth-flow
  - upload-ui
  - auth-api
  - processing-api
  - security-overview
---

# Frontend Security

## Overview

This document describes the security measures implemented in the React frontend. The frontend works in conjunction with the FastAPI backend to provide defense in depth. All security-critical validation is enforced on the backend; the frontend provides a first layer of UX-level validation.

> **[HIGH-RISK]** CORS configuration is a critical security boundary. Misconfiguration can expose the API to cross-origin attacks.

---

## JWT Handling

### Token Storage Strategy

The access token is held in a module-level JavaScript variable (`memoryToken`) in
every build. Writing it to browser storage is an **explicit development-only
opt-in**, off by default:

| Build | `VITE_DEV_SESSION_TOKEN_STORAGE` | Storage | Persistence | XSS Risk |
| --- | --- | --- | --- | --- |
| **Production** | ignored (hard negative) | memory only | Lost on page reload | **Low** — not accessible via browser storage APIs |
| **Development** | unset, empty, or any value other than `true` | memory only | Lost on page reload | **Low** |
| **Development** | exactly `true` | `sessionStorage` (key: `access_token`) | Survives hot-reload and page refresh; cleared on tab close | **Medium** — accessible to any JS on the page |

**The flag.** `VITE_DEV_SESSION_TOKEN_STORAGE` is read once, in
`frontend/src/shared/config/env.ts::isDevelopmentTokenStorageEnabled()`, and only
the exact string `true` enables persistence. Any other value (`1`, `TRUE`,
`yes`, empty) keeps the token in memory. The default is off. The documented local
template is `frontend/.env.example`, which ships the flag as `false`; copy it to
`frontend/.env` only for a local development build.

**Production is a hard negative.** The same predicate also requires
`!import.meta.env.PROD`. Vite compiles `import.meta.env.PROD` to a literal `true`
in a production build, so the persistence branch folds away and **supplying the
flag in a production build cannot persist an access token**.

**One predicate, four behaviours.** Reads, writes, cleanup (logout, new session,
failed refresh) and the cross-tab `storage` listener registration in
`subscribeToken` are all gated by the same predicate, so a build with the opt-in
off never reads a token from or persists a token to `sessionStorage`, and never
subscribes to storage events. The only storage access that survives with the
opt-in off is the one-time stale-entry deletion described next.

**Stale entry on initialization.** With the opt-in off, an `access_token` entry
left behind by an earlier development build is **removed** on module
initialization when storage is available. That delete is the sole exception to
"never touches `sessionStorage`": no entry is ever read back or restored into
memory.

**Storage denial.** If `sessionStorage` access throws, the store keeps using the
in-memory token for the rest of the page lifetime and stops touching storage.

**Reload behaviour.** With the opt-in off, a reload loses the in-memory token and
the app relies on the silent refresh path: on mount it calls
`POST /api/v1/auth/refresh` with the httpOnly refresh cookie. If a valid refresh
cookie exists the session is restored silently; without one the user stays signed
out and is sent to `/login`. With the opt-in on, the token is restored from
`sessionStorage` before any refresh attempt.

**Production behavior:**
- Tokens are held only in a module-level variable (`memoryToken`) in
  `shared/auth/tokenStore.ts`.
- They are never serialized to disk or browser storage.
- This is the most secure option for a SPA as it mitigates XSS-based token theft.

**Development behavior:**
- Tokens fall back to `sessionStorage` only when the opt-in above is explicitly
  enabled for that local build.
- This mode **MUST NEVER** be enabled in production builds, and structurally
  cannot be.

### Token Expiration

The Axios request interceptor checks token expiration before every API request:

1. Decode the JWT payload (base64).
2. Read the `exp` claim.
3. If expired: omit the credential for this request only, return `null` (request proceeds without auth header). The remembered token is **not** cleared and subscribers are **not** notified, so the mounted route and its observers stay alive.
4. The backend returns `401`, which enters the response interceptor's silent refresh; a successful refresh replaces the credential, and a refresh the server refuses as terminal clears the session.

The session is cleared only by explicit logout, a new authenticated session (actor change), a credential the server refuses as **terminal** in the refresh path or the identity read, or a failed sign-in attempt. A transient refresh failure keeps the credential.

### Credential Failure Classification

One classification, `classifyIdentityFailure` (`shared/auth/identityFailure.ts`), is shared by the identity query, the manual profile read and the refresh interceptor. It reads the typed problem contract — the `ErrorCode` plus the HTTP status — never a message string:

| Verdict | Signal | Client effect |
| --- | --- | --- |
| Superseded | the work belongs to a session revision that is no longer current | the outcome is dropped |
| Terminal | `AUTHENTICATION_FAILED`, `TOKEN_REVOKED`, `INVALID_TOKEN`, or any `401` without a recognised code | only the current session ends: its credential is removed and its identity publishes the signed-out state |
| Transient | no response (transport fault, timeout, cancellation), `RATE_LIMIT_EXCEEDED`, `SERVICE_UNAVAILABLE`, any other status | the credential and the cached identity are kept so the caller retries in place |

This is what keeps an outage from looking like a sign-out: an unreadable revocation store answers `503`, which is transient, so no open SPA is mass-redirected to the login screen.

A `403 PERMISSION_DENIED` reaches the transient arm as well, and it cannot loop on the identity read because `/auth/me`, `/auth/refresh`, `/auth/logout` and `/auth/change-password` are exactly the server's `_PASSWORD_CHANGE_EXEMPT_PATHS`.

### Axios Interceptors

**Request interceptor** (`shared/api/axiosInstance.ts`):
- Calls `getTokenWithExpirationCheck()` before each request.
- If a valid token exists: adds `Authorization: Bearer <token>` header.
- If the token is expired or malformed: omits the credential for that request, sends it without auth, and leaves the stored session untouched.

**Response interceptor**:
- On `401` responses (except `skipAuthRefresh`, already-replayed, or login/refresh/logout/register-request/client-errors calls): attempts one silent refresh, then replays the request once.
- On a **terminal** refresh failure: removes the token, displays the single session-expired toast ("Session expired. Please login again."), and performs a full-page navigation to `/login`.
- On a **transient** refresh failure: keeps the token, raises no refresh-path notification, and rethrows so the caller retries the same session.
- Other failures raise one toast for the requesting call site — or none at all when that call site owns its own message and opted out with `skipErrorToast`; a `429` is never toasted (see [Notification ownership](#notification-ownership)).

### Token Refresh

The frontend implements an automatic cookie-based token refresh mechanism:

**Silent refresh on mount:** When the app initializes and no access token exists in memory, the frontend automatically attempts a silent refresh by calling `POST /api/v1/auth/refresh` with `withCredentials: true`. This sends the httpOnly refresh cookie to the backend without any user interaction. If successful, the user stays logged in across page refreshes.

**Single refresh per session revision:** The axios response interceptor shares one in-flight refresh among concurrent `401`s:

1. The first `401` for a session revision starts the refresh and stores its result against that revision.
2. Later `401`s that captured the same revision await that same refresh instead of starting another; a request on any other revision cannot share it.
3. On success: the new access token is stored and each awaiting request is replayed once.
4. On a terminal failure: the token is removed, the session-expired toast is shown, and the browser navigates to `/login`.
5. On a transient failure: the waiters reject but the credential is kept, so each retry stays inside the same session.

This prevents race conditions where multiple concurrent requests could trigger duplicate refresh calls.

**Logout:** The logout flow revokes the local session first (the revision advances, the stored access token is cleared, identity is published as signed out), then calls `POST /api/v1/auth/logout` with the credential captured before that revocation — which clears the refresh cookie on the backend — and navigates to `/login` without waiting for the remote call.

---

## CORS Configuration [HIGH-RISK]

CORS is configured on the **backend** (FastAPI) with explicit allowed methods and headers. Wildcards are **not** used.

### Backend Configuration

```python
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.cors_origins,  # From CORS_ORIGINS (default: empty; required in production/staging)
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "PATCH"],
    allow_headers=["Authorization", "Content-Type", "Accept"],
)
```

### Security Constraints

- **`allow_origins`** must be explicitly configured in production or staging. The application validates CORS configuration at startup and raises an error if origins are not set in production or staging mode.
- **No wildcard origins** (`*`) in production or staging.
- **`allow_credentials: True`** — cookies/credentials are included in cross-origin requests.
- **Explicit method list:** Only `GET`, `POST`, `PUT`, `DELETE`, `PATCH` are allowed.
- **Explicit header list:** Only `Authorization`, `Content-Type`, `Accept` are allowed.

### Frontend Implications

- The Axios instance is configured with `withCredentials: true` to include cookies in cross-origin requests.
- The base URL is set to `/api/v1` (relative path), so in production — where the edge serves both the SPA and the proxied API, or FastAPI serves the bundle in a single-entry Option A deployment — requests are same-origin and CORS is not a concern.
- In development, the Vite dev server runs on port 5173 and is published separately from the backend container, so cross-origin configuration still has to be supplied for the development stack.

---

## File Upload Security

### Client-Side Validation

The managed dialog uses `BatchFileDropzone`, which performs convenience checks for
`.csv` and `.csv.gz` and the accepted MIME types (`text/csv`, `application/gzip`,
`application/x-gzip`). The legacy unmanaged `UploadModal` and `uploadApi` client
were deleted.

### Server-Side Enforcement

> **Important:** Client-side validation is a UX convenience only. The backend is the security boundary.

The backend enforces:

| Constraint | Description |
| --- | --- |
| MIME type validation | Content sniffing admits only `text/csv`, `application/gzip`, `application/x-gzip` |
| File size limit | Maximum file size enforced on the backend, including the decompressed `.csv.gz` stream |
| Rate limiting and storage reserves | Managed ingestion intake enforces the per-user limit, staging reserve and aggregate budget |
| Temporary file cleanup | Input files removed from temporary storage on every terminal state |
| Scope check | Every managed ingestion-batch operation is dashboard-scoped and write-authorized |

### Managed Ingestion Endpoint Security

- **Authentication and authorization:** Every `/api/v1/dashboards/{dashboard_id}/ingestion-batches…`
  operation and `DELETE /api/v1/dashboards/{dashboard_id}/data` requires a valid
  credential and write access to the target managed dashboard.
- **Removed legacy routes:** `POST /api/v1/upload/:dashboard_id`,
  `GET /api/v1/upload/status/:task_id` and `/api/v1/admin/logs/*` are retired and
  answer `404`; the former `/api/v1/upload/:dashboard_id/process` operation does
  not exist.

---

## Role-Based Access Control

### Route-Level Guards

Two components enforce access control at the route level:

**`ProtectedRoute`** (`shared/components/ProtectedRoute.tsx`):
- Shows a loading spinner while the identity is being resolved.
- On a recoverable first identity failure, shows a warning alert with a **Try again** action instead of redirecting; the visitor is neither signed in nor signed out.
- Redirects to `/login` when no access token is present, preserving the intended destination.

**`RoleBasedAccess`** (`shared/components/RoleBasedAccess.tsx`):
- Renders children only if the user's role is in the allowed list.
- Renders `fallback` (default: `null`) otherwise.

### Access Matrix

| Route | Required Role |
| --- | --- |
| `/login`, `/register` | Public |
| `/dashboards`, `/dashboard/:id` | Any authenticated |
| `/admin` | `admin` only |
| `/profile`, `/profile/change-password` | Any authenticated |

### UI-Level Enforcement

Individual UI elements are conditionally rendered based on role:
- Managed dashboard upload action: visible only for callers with write access (`admin` or `editor` roles/permissions as resolved by the dashboard host).
- Delete Account button: visible only for non-admin users.
- Admin link in Header: visible only for `admin`.
- Header shows navigation buttons (Dashboards, Admin, Profile) with user email and an AccountCircle menu for logout. Logout is handled via the Header user menu, not on a separate page.
- Login and Register pages render outside `AppLayout` — no Header on authentication pages.

> **Note:** UI-level role checks are for UX only. The backend enforces authorization on every API request.

---

## Forced Password Change Redirect

The forced redirect is a client-side router transition (`navigate`), never a page load. `useAuth` watches the single cached identity and moves to `/profile/change-password?force=true` when `user.force_password_change` is `true`; `LoginForm` does the same from the sign-in response. Because the redirect is driven by the cached identity rather than by one fetch callback, it also covers a reload whose session was restored from the refresh cookie, and it fires once per identity state rather than once per mounted component.

The redirect is a convenience. The flag is enforced server-side: every protected route answers `403 PERMISSION_DENIED` for a flagged user except the change-password, refresh, logout and `GET /auth/me` allow-list, so the requirement cannot be bypassed by reaching a page directly. `window.location.href` is reserved for the one terminal session-expired navigation; a forced password change never reloads the SPA.

---

## Notification Ownership

Each operation has exactly one notification owner. The response interceptor toasts any failed request that did not ask it not to, so a surface that renders its own message opts out per request with `skipErrorToast` - sign-in, registration, identity reads, password change, account deletion, admin commands, and the dashboard list and detail reads. Background reads that render no local error keep the interceptor notification.

For credentials this has two security-relevant consequences:

- A transient identity failure is a local recovery state, not a toast. `ProtectedRoute` offers a retry instead of redirecting a visitor whose session cannot be verified, and it never treats that state as signed out.
- A retained result is never displayed over authoritative data loss. The stale marker used by the dashboard list and profile page appears only for a retryable failure; an authentication rejection, a withdrawn permission or a missing resource hides the protected data instead of leaving it on screen. A `401` without a recognised problem code is authoritative for retention as well, because one predicate (`shared/api/authoritativeFailure.ts`) answers both this question and the credential classification above.

---

## Email Validation (Registration)

Email validation is applied on both frontend and backend:

### Frontend (Zod)

```typescript
// Login and registration: format check only
email: z.email({ error: 'Invalid email format' })
```

The client has no copy of the blocked-domain list. Eligibility is server policy that depends on deployment configuration and on case normalisation, so a local copy would refuse a valid address before the server considered it. The login password field imposes a non-empty minimum only; length and complexity policy belong to the server.

### Backend (Pydantic)

The backend independently validates email format and checks the domain against `EmailSettings.blocked_domains` (override with `EMAIL__BLOCKED_DOMAINS`), lower-casing the domain before the comparison. Frontend validation is a UX convenience; backend validation is the security boundary. Every eligibility refusal — blocked domain, existing request, existing account — answers with the same coarse problem sentence, so the client cannot be used to discover account existence or deployment policy.

---

## Content Security

### No `eval()` or `dangerouslySetInnerHTML`

The codebase does not use `eval()`, `new Function()`, or React's `dangerouslySetInnerHTML`, preventing code injection via user input.

### Edge CSP (nginx)

The production CSP for the SPA document is owned by **nginx**, not the application middleware: the policy is rendered from `docker/nginx/nginx.conf.template` at the production edge, while `SecurityHeadersMiddleware` contributes only a baseline `default-src 'self'` on application responses. The edge policy grants `blob:` in exactly two scoped places, both export-only: `img-src` so the PNG export can load the object URL it mints from the rendered chart bytes, and `worker-src` so the bundled pdfmake deflate worker can spawn from a `blob:` URL. `script-src 'self'`, `connect-src 'self'`, and `frame-ancestors 'none'` remain locked down, and `unsafe-eval` is absent.

### Dependency Management

Frontend dependencies are managed via `package.json` and should be audited regularly (`npm audit`).

---

## Cross-References

- [Auth Flow](auth-flow.md) — JWT storage, login/registration flows, role-based access
- [Upload UI](upload-ui.md) - Managed upload dialog and validation
- [Authentication API](../01-auth/auth-api.md) - Backend auth endpoint security
- [Processing API](../03-processing/processing-api.md) - Managed ingestion contract and processing modes
- [Frontend Architecture](architecture.md) — HTTP client and interceptor configuration
- [Security Overview](../08-security/security-overview.md) — Backend security constraints: rate limiting, CORS, credential enforcement
- [Access Control](../08-security/access-control.md) — Dashboard-level permission model
