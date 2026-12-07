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
  - auth-flow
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
- Tokens are held only in a closure variable in `tokenStore.ts`.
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
4. The backend returns `401`, which enters the response interceptor's silent refresh; a successful refresh replaces the credential, and a failed refresh clears the session.

The session is cleared only by explicit logout, a new authenticated session (actor change), a failed refresh, or the identity/login catches.

### Axios Interceptors

**Request interceptor** (`shared/api/axiosInstance.ts`):
- Calls `getTokenWithExpirationCheck()` before each request.
- If a valid token exists: adds `Authorization: Bearer <token>` header.
- If the token is expired or malformed: omits the credential for that request, sends it without auth, and leaves the stored session untouched.

**Response interceptor**:
- On `401` responses (except `skipAuthRefresh`, already-replayed, or login/refresh/logout/register-request/client-errors calls): attempts one silent refresh, then replays the request once.
- On a failed refresh: removes the token, displays toast error ("Session expired. Please login again."), and redirects to `/login`.

### Token Refresh

The frontend implements an automatic cookie-based token refresh mechanism:

**Silent refresh on mount:** When the app initializes and no access token exists in memory, the frontend automatically attempts a silent refresh by calling `POST /api/v1/auth/refresh` with `withCredentials: true`. This sends the httpOnly refresh cookie to the backend without any user interaction. If successful, the user stays logged in across page refreshes.

**Single refresh per session revision:** The axios response interceptor shares one in-flight refresh among concurrent `401`s:

1. The first `401` for a session revision starts the refresh and stores its result against that revision.
2. Later `401`s that captured the same revision await that same refresh instead of starting another; a request on any other revision cannot share it.
3. On success: the new access token is stored and each awaiting request is replayed once.
4. On failure: the token is removed, an error toast is shown, and the user is redirected to `/login`.

This prevents race conditions where multiple concurrent requests could trigger duplicate refresh calls.

**Logout:** The logout flow calls `POST /api/v1/auth/logout` (which clears the refresh cookie on the backend), then clears the in-memory access token on the frontend, and redirects to `/login`.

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

The `FileDropzone` component performs client-side validation:

1. **MIME type filtering:** `react-dropzone` is configured with `accept: { 'text/csv': ['.csv'], 'application/gzip': ['.gz'], 'application/x-gzip': ['.gz'] }`.
2. **Extension validation:** Additional check ensures filenames end with `.csv` or `.csv.gz`.
3. **User feedback:** Rejected files trigger toast error messages.

### Server-Side Enforcement

> **Important:** Client-side validation is a UX convenience only. The backend is the security boundary.

The backend enforces:

| Constraint | Description |
| --- | --- |
| MIME type validation | Only `text/csv`, `application/gzip`, `application/x-gzip` accepted |
| File size limit | Maximum file size enforced on the backend |
| Rate limiting | Upload endpoints are rate-limited (Redis-based) |
| Temporary file cleanup | Files deleted from temporary storage after processing |
| File extension check | Server validates `.csv` and `.csv.gz` extensions |

### Upload Endpoint Security

- **Authentication:** Requires valid JWT token (editor+ role).
- **Rate limiting:** Applied to all `/api/v1/upload/*` endpoints.
- **Task ownership validation:** The `POST /api/v1/upload/:dashboard_id/process` endpoint validates that the task belongs to the specified dashboard, preventing cross-dashboard task triggering.

---

## Role-Based Access Control

### Route-Level Guards

Two components enforce access control at the route level:

**`ProtectedRoute`** (`shared/components/ProtectedRoute.tsx`):
- Redirects unauthenticated users to `/login`.
- Shows a loading spinner while auth state is being determined.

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
- Upload button: visible only for `admin` and `editor`.
- Delete Account button: visible only for non-admin users.
- Admin link in Header: visible only for `admin`.
- Header shows navigation buttons (Dashboards, Admin, Profile) with user email and an AccountCircle menu for logout. Logout is handled via the Header user menu, not on a separate page.
- Login and Register pages render outside `AppLayout` — no Header on authentication pages.

> **Note:** UI-level role checks are for UX only. The backend enforces authorization on every API request.

---

### Silent Refresh Force Redirect

On app mount, when the silent refresh `useEffect` fetches the user profile, it checks `profile.force_password_change`. If `true`, the frontend immediately redirects via `window.location.href` to `/profile/change-password?force=true`. This ensures that users with forced password changes cannot access any page until they update their password, even across page refreshes.

> **Note:** The `window.location.href` approach (instead of React Router's `navigate()`) is used because the silent refresh runs inside a `useEffect` and the redirect must happen outside the React rendering cycle to avoid stale state issues.

---

## Email Validation (Registration)

Email validation is applied on both frontend and backend:

### Frontend (Zod)

```typescript
// Login: format check only
email: z.string().email('Invalid email format')

// Registration: format + domain blocklist
email: z.string()
  .email('Invalid email format')
  .refine((email) => {
    const domain = email.split('@')[1]
    return domain && !BLOCKED_DOMAINS.includes(domain)
  }, 'This email domain is not allowed')
```

Blocked domains are defined in `shared/types/formSchemas.ts`: `tempmail.com`, `throwaway.email`.

### Backend (Pydantic)

The backend independently validates email format and checks the domain against `EmailSettings.blocked_domains` (override with `EMAIL__BLOCKED_DOMAINS`). Frontend validation is a UX convenience; backend validation is the security boundary.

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
- [Upload UI](upload-ui.md) — File upload validation and security
- [Authentication API](../01-auth/auth-api.md) — Backend auth endpoint security
- [Processing API](../03-processing/processing-api.md) — Upload endpoint security constraints
- [Frontend Architecture](architecture.md) — HTTP client and interceptor configuration
- [Security Overview](../08-security/security-overview.md) — Backend security constraints: rate limiting, CORS, credential enforcement
- [Access Control](../08-security/access-control.md) — Dashboard-level permission model
