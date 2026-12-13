---
id: frontend-auth-flow
domain: frontend
tags:
  - jwt
  - token-storage
  - login-flow
  - registration-flow
  - role-based-access
  - email-validation
  - session-expiration
related:
  - frontend-security
  - ui-pages
  - auth-api
  - frontend-architecture
---

# Frontend Auth Flow

## Overview

Authentication in the frontend is handled by the `auth` feature (`features/auth/`). The flow uses JWT tokens issued by the FastAPI backend, with a `useAuth` hook providing auth state to the entire application.

## JWT Token Storage

Token storage is memory-first in every build, with one explicit development-only
opt-in for browser storage. The predicate is
`isDevelopmentTokenStorageEnabled()` in `shared/config/env.ts`, which is true only
when `VITE_DEV_SESSION_TOKEN_STORAGE` is exactly `'true'` **and** the build is not
a production build; `shared/auth/tokenStore.ts` resolves it once at module
evaluation (`useDevelopmentStorage`) and every read, write, cleanup and listener
consults that one value.

### Production (Memory-Only)

- Tokens are stored in a **module-level JavaScript variable** (`memoryToken`).
- Tokens are never written to `localStorage` or `sessionStorage`. The production
  conjunction is a hard negative: Vite compiles `import.meta.env.PROD` to a
  literal `true`, so supplying the development flag in a production build cannot
  enable persistence.
- **Security benefit:** Not vulnerable to XSS-based token exfiltration via browser storage APIs.
- **Trade-off:** The access token is lost on a full page reload. The session is then restored from the httpOnly refresh cookie when that cookie is still live (see [Silent Refresh on App Initialization](#silent-refresh-on-app-initialization)); without a live cookie the user signs in again.
- **Stale development entries are discarded:** at module evaluation with the
  opt-in off, `discardStaleDevelopmentEntry()` removes any `access_token` left in
  `sessionStorage` by an earlier development build and never restores it into
  memory.

### Development (Opt-In sessionStorage Fallback)

- Setting `VITE_DEV_SESSION_TOKEN_STORAGE=true` in a non-production build is the
  only way to enable it; the default and every production build write nothing to
  browser storage.
- With the opt-in on, tokens also fall back to `sessionStorage` under the key
  `access_token`, so they survive page refreshes and hot-reloads.
- **Security trade-off:** `sessionStorage` is accessible to any JavaScript running on the page (XSS risk), which is why a production build can never enable it.
- Tokens are cleared when the tab is closed.

### Token Expiration Check

Every API request triggers an expiration check via `getTokenWithExpirationCheck()`:

1. Decode the JWT payload (base64).
2. Read the `exp` field.
3. If `Date.now() >= exp * 1000`, the credential is **omitted from that request** and `null` is returned. The remembered token is **not** cleared and subscribers are **not** notified — the absence is a request-time decision, not a sign-out, so the mounted route and its observers stay alive.
4. The Axios request interceptor then sends the request without an `Authorization` header. A `401` from the backend enters the response interceptor's silent refresh; the already-permitted refresh replaces the credential, and a terminal refresh failure clears the session.

The session is cleared only by explicit logout, a new authenticated session (`beginAuthenticatedSession` / actor change), a credential the server refuses as **terminal** in the refresh path or in the identity read, or a failed sign-in attempt. A refresh that fails for a transient reason keeps the credential. The expiration check is never one of them.

## Login Flow

```
Browser                          FastAPI
  │                                │
  │  POST /api/v1/auth/login       │
  │  { email, password }           │
  │ ──────────────────────────────►│
  │                                │ ┌──────────────────────┐
  │                                │ │ Rate limit check      │
  │                                │ │ (5 / 5 min per email, │
  │                                │ │  50 / 5 min per peer) │
  │                                │ └──────────┬───────────┘
  │                                │            │
  │                                │ ┌──────────▼───────────┐
  │                                │ │ Verify bcrypt hash    │
  │                                │ │ Check is_active       │
  │                                │ └──────────┬───────────┘
  │                                │            │
  │                                │ ┌──────────▼───────────┐
  │                                │ │ Create JWT token      │
  │                                │ │ {user_id, email,      │
  │                                │ │  role, exp}           │
  │                                │ └──────────┬───────────┘
  │                                │            │
  │  200 OK                        │            │
  │  { access_token, token_type,    │            │
  │    user: { id, email, role,     │            │
  │      display_name, created_at } │            │
  │  }                              │            │
  │ ◄──────────────────────────────│            │
  │                                │
  │  Store token in memory/storage │
  │  Set user in useAuth state     │
  │  Redirect to /dashboards       │
```

### Steps

1. User submits the login form (`LoginForm.tsx`) with email and password.
2. Form is validated via Zod (`loginSchema`): the email must be an address, and the password must be **non-empty** — a one-character minimum. Sign-in policy is the server's to enforce, so a longer client floor would refuse a valid credential before it is sent.
3. `POST /api/v1/auth/login` is called via Axios. The request opts out of the interceptor toast (`skipErrorToast`) and out of the silent refresh, so the form owns the whole outcome.
4. On success (`200`): token is stored, the identity is seeded, and the client navigates to `/dashboards` — or to the forced password change page when the response carries the flag (see [Force Password Change Flow](#force-password-change-flow)).
5. On failure: exactly one inline sentence is rendered above the form. See [Inline Login Failure Policy](#inline-login-failure-policy).

### Inline Login Failure Policy

A failed sign-in never produces a toast: the login request opts out of the interceptor notification, and the interceptor excludes `/auth/login` from its own toast path. The single inline sentence is resolved in this order (`describeLoginFailure` in `LoginForm.tsx`):

| Order | Source | Condition |
| --- | --- | --- |
| 1 | the auth feature map (`authErrorMessages`) | the served problem code is one the auth feature claims |
| 2 | the usable served detail | the problem's `detail` (or `title`) is readable guidance: non-empty, at most 200 characters, not a code echo, a raw identifier, a stack trace or a raw body dump |
| 3 | the failure state's own copy | neither of the above resolved |

The failure state is classified from the HTTP status **and** the problem code, so the three cases stay distinct:

| Failure state | Signal | Sentence |
| --- | --- | --- |
| Invalid credentials | `401` / `AUTHENTICATION_FAILED`, or any other status that is neither throttled nor unavailable | *"Invalid email or password"* |
| Throttled | `429` / `RATE_LIMIT_EXCEEDED` | *"Too many login attempts. Please try again later."* |
| Unavailable | no response at all, a status of `500` or above, or `SERVICE_UNAVAILABLE` | *"Sign-in is temporarily unavailable. Please try again shortly."* |

Because the auth map is consulted first, a `401` always reads *"Invalid email or password"* — a wrong password and a deactivated account remain indistinguishable here. The inline sentence is cleared as soon as either field is edited.

## Registration Request Flow

```
Browser              FastAPI              Database
  │                    │                    │
  │  POST /auth/       │                    │
  │  register-request  │                    │
  │  { email }         │                    │
  │───────────────────►│                    │
  │                    │  Rate limit check  │
  │                    │  (3/hour per email,│
  │                    │   30/hour per IP)  │
  │                    │                    │
  │                    │  Validate email    │
  │                    │  Check blocklist   │
  │                    │                    │
  │                    │  INSERT            │
  │                    │───────────────────►│
  │                    │  registration_     │
  │                    │  requests          │
  │                    │  (status=pending)  │
  │                    │◄───────────────────│
  │                    │                    │
  │  201 Created       │                    │
  │  { id, email,      │                    │
  │    status }        │                    │
  │◄───────────────────│                    │
  │                    │                    │
  │  Show success      │                    │
  │  message           │                    │
```

### Steps

1. User submits the registration form (`RegisterForm.tsx`) with email.
2. Form is validated via Zod (`registerSchema`): **email syntax only**. The client holds no copy of the deployment blocklist, so a syntactically valid address always reaches the server.
3. `POST /api/v1/auth/register-request` is called. The request opts out of the interceptor toast, so the form owns the one message.
4. On success (`201`): success message is displayed, with a link back to `/login`.
5. On refusal: one inline sentence, taken from the served problem detail. The route answers a blocked domain, an existing request and an existing account with the **same** coarse `VALIDATION_ERROR` sentence, so the form cannot be used to learn which condition applied. Throttling (`429`) has a sentence of its own. When no problem document was served at all (transport failure, a proxy error page), the form shows its own retry sentence instead of echoing transport text.
6. Admin reviews and approves the request via the Admin Panel.
7. On approval, a temporary password is generated and a **retrieval token** is returned to the admin. The plaintext password is **never** in the approval response; the admin fetches it in a second, one-time call (`POST /api/v1/admin/temp-passwords` with the handle in the request body). The approval response also carries `credential_stored`: if it is `false`, the temporary password never reached the store and the returned token will not work. The approval itself cannot be repeated (the request is already `approved`), so the recovery is a **new admin reset** for the returned `user_id` (`POST /api/v1/admin/users/{user_id}/reset-password`), which issues a fresh handle.

## Role-Based Access Control

### Route-Level Protection

Two guard components enforce access control at the route level:

**`ProtectedRoute`** (`shared/components/ProtectedRoute.tsx`):
- Reads the token snapshot via `useAuthToken()` and the shared identity state via `useAuthIdentity()` (`isLoading`, `bootFailure`, `retry`).
- If identity is loading: shows a `CircularProgress` spinner.
- If the first identity read failed for a recoverable reason: renders a warning alert — *"Your session could not be verified. Check your connection and try again."* — with a **Try again** action that retries in place. The visitor is treated as neither signed in nor signed out, so no redirect happens.
- If no access token is present: redirects to `/login` (preserving the intended destination in `location.state`).

**`RoleBasedAccess`** (`shared/components/RoleBasedAccess.tsx`):
- Checks if `useAuth().user.role` is in the allowed `roles` array.
- If authorized: renders children.
- If unauthorized: renders `fallback` (defaults to `null`).

### Route Access Matrix

| Route | Guard | Allowed Roles |
| --- | --- | --- |
| `/login`, `/register` | None | Public |
| `/dashboards` | `ProtectedRoute` | All authenticated |
| `/dashboard/:id` | `ProtectedRoute` | All authenticated |
| `/admin` | `ProtectedRoute` + `RoleBasedAccess` | `admin` only |
| `/profile` | `ProtectedRoute` | All authenticated |
| `/profile/change-password` | `ProtectedRoute` | All authenticated |

### UI-Level Role Checks

Beyond route guards, individual UI elements are conditionally rendered based on role:

- **Upload button** on Dashboard View: visible only for `admin` and `editor`.
- **Delete Account** button on Profile page: visible only for non-admin users.
- **Admin link** in navigation: visible only for `admin`.

## Email Validation

Email validation is applied on both frontend and backend:

### Frontend (Zod)

```typescript
// Login and registration: syntax only
email: z.email({ error: 'Invalid email format' })
```

The client deliberately carries **no** copy of the blocked-domain list. Eligibility is server policy: it depends on deployment configuration and on case normalisation, so a local copy would refuse a valid address before the server ever considered it.

### Backend (Pydantic)

The backend independently validates email format and checks against a configurable domain blocklist (`EmailSettings.blocked_domains`, override with `EMAIL__BLOCKED_DOMAINS`). The domain is lower-cased before the comparison, so the check is case-insensitive. Frontend validation is a UX convenience; backend validation is the security boundary.

## Session Expiration Handling

When a session expires (token expires or is invalidated):

1. The next API call returns `401`.
2. The Axios response interceptor catches the `401`.
3. The interceptor attempts a **silent refresh** by calling `POST /api/v1/auth/refresh` with `withCredentials: true` (sending the httpOnly cookie). The response **rotates the refresh cookie**, so the browser must accept the new one.
4. **On successful refresh:** The new access token is stored in memory, and the original request is retried. The user experiences no interruption.
5. **On a terminal refresh failure** (no cookie, invalid or revoked cookie, a credential predating the user's revocation marker, a deactivated account, a deleted user): the token is removed, the interceptor raises the single *"Session expired. Please login again."* toast and performs a full-page navigation to `/login` (`window.location.href`). This is the one place the client leaves the SPA.
6. **On a transient refresh failure** (transport fault, `429`, `503`, any other non-terminal status): the credential is **kept**, the refresh path raises no notification, and the failure is rethrown so the calling surface can retry the same session.

### Authoritative Rejection vs Recoverable Fault

The identity query, the manual profile read and the refresh interceptor share one classification, `classifyIdentityFailure` (`shared/auth/identityFailure.ts`). The verdict is read from the typed problem contract — the `ErrorCode` plus the HTTP status — never from a message string:

| Verdict | Signal | Effect |
| --- | --- | --- |
| Superseded | the work belongs to a session revision that is no longer current | the outcome is dropped; nothing is cleared and nothing is notified |
| Terminal | `AUTHENTICATION_FAILED`, `TOKEN_REVOKED`, `INVALID_TOKEN`, or any `401` that carried no recognised code | the **current** session ends: its credential is removed, its identity cache publishes the signed-out state, and the route guard sends the visitor to `/login` |
| Transient | no response (transport fault, timeout, cancellation), `RATE_LIMIT_EXCEEDED`, `SERVICE_UNAVAILABLE`, or any other status | the session authority and the cached identity are kept, so the surface can retry in place |

A `403 PERMISSION_DENIED` reaches the transient arm as well, and it cannot loop on the identity read because `/auth/me`, `/auth/refresh`, `/auth/logout` and `/auth/change-password` are exactly the server's `_PASSWORD_CHANGE_EXEMPT_PATHS`.

Only the session that was refused ends. A late answer from any other revision is dropped as superseded rather than published or cleared.

### A Store Outage Is Not an Expiration

A refresh that fails because the **revocation store cannot be read** answers `503
SERVICE_UNAVAILABLE`, not `401`. The interceptor treats a `503` as an ordinary error: it raises the
ordinary error notification (for a request whose caller did not opt out) and rejects the request, but
it does **not** clear the token and does **not** redirect to `/login`.

This matters because the sign-out path is triggered by the status `401`, not by the message. Were a
Redis degradation reported as a credential failure, every open SPA in the deployment would be
redirected to the login screen and told its session had expired — a self-inflicted mass sign-out
caused by an infrastructure blip. "The store cannot answer" must never be presented to the client
as "your session is not valid".

### Concurrent 401 Handling

When multiple requests fail with `401` simultaneously (e.g., right after token expiry), the axios interceptor ensures only one refresh call is made:

- The first `401` on a given session revision starts the refresh; the result is held per revision, so callers cannot share a refresh across sessions.
- Later `401`s that captured the same session revision await that same in-flight refresh instead of starting another.
- After the refresh completes, each awaiting request is replayed once with the new access token (a single replay per request).
- If the refresh fails **terminally**, its waiters reject and the session is cleared (token removed, one session-expired toast, full-page navigation to `/login`).
- If the refresh fails **transiently**, its waiters reject but the credential is kept, so each one can retry the same session in place.
- A request whose session revision is no longer current is rejected as superseded rather than replayed.

### Reads Recover in Place; Writes Do Not Replay

`401` recovery belongs to the interceptor, not to the surface's own query. Every
authenticated **read** leaves the outcome to the single refresh-and-replay above —
including the managed V2 scoped chart read (`requestManagedV2Query`) and the
options-only reads, which take the same path as an ordinary option read. A managed
**write** opts out with `skipAuthRefresh`, because replaying a mutation is never
safe; the upload dialog therefore treats its own `401` as terminal and never
resends (see [Upload UI → Status-read authentication](upload-ui.md#status-read-authentication)).

A `401` that survives the one replay is still a session fault, not an
authorization decision: the managed report answers it with a retry that re-issues
the failed scopes, and only a `403` renders the access-denied screen. See
[Pages → Managed filters](pages.md#managed-filters-draft-apply-and-restore).

### Silent Refresh on App Initialization

On app mount, `useAuth` checks if an access token exists in memory. If not, it attempts a silent refresh using the httpOnly cookie. This keeps users logged in across page refreshes without requiring re-authentication. During the refresh, `ProtectedRoute` shows a loading spinner to prevent a flash of the login page.

If that first identity read fails for a recoverable reason — with no access token yet and a refresh cookie still being checked — the visitor is neither signed in nor signed out. `ProtectedRoute` then renders the retry state described above instead of sending a visitor with a live session to `/login`.

## Notification Ownership

Every operation has exactly **one** notification owner. The interceptor raises a toast for a failed request that did not ask it not to; a `429` response is never toasted, so the surface that knows about the wait describes it. A surface that already renders its own message opts out per request with `skipErrorToast`. The opt-out is per call site, never a global default, which is why a background read keeps the interceptor notification.

| Surface | Owner of the message | Interceptor toast |
| --- | --- | --- |
| Sign-in | the inline alert in `LoginForm` | suppressed |
| Registration request | the inline alert in `RegisterForm` | suppressed |
| Identity read (`GET /auth/me`) | the route guard's retry state or the requesting surface | suppressed |
| Password change | one inline failure, or one success toast carrying the sign-in instruction | suppressed |
| Account deletion | `UserProfile` — an inline message in the confirmation dialog, plus the page's own toast | suppressed |
| Admin commands and the log read | the grid or dialog that dispatched the request | suppressed |
| Dashboard list and dashboard detail reads | the view's own inline error or stale marker | suppressed |
| Background reads (admin lists, filter values) | the interceptor | kept |

Two consequences are worth stating because they are easy to assume wrongly:

- A failed identity read does not become a toast. A transient identity failure is a local recovery state, not a generic notification. The only toast on the credential path is the single session-expired one that a terminal refresh failure raises while it signs the user out.
- A page that owns a query or command is the only notifier for it, so one failure never produces both an inline message and the generic interceptor toast.

### Retained Results and the Stale Marker

A query that already succeeded keeps its last good result when a background refetch fails. `useRetainedQueryState` (`shared/hooks/useRetainedQueryState.ts`) derives that state for the dashboard list, the log viewer and the profile page; the dashboard view applies the same wording to its aggregated chart data. The marker reads *"Data may be out of date — last updated {time}"*, where the time is the retained **successful** read (`dataUpdatedAt`), not the failed attempt. A later success clears it.

Retention is deliberately narrow. A result is never shown beside the marker when the failure is authoritative — an authentication rejection, a withdrawn permission, a missing resource — or when the session boundary moved, so protected data cannot outlive access to it. A first-load failure is not a stale view either: it is a plain error with a retry.

## Force Password Change Flow

When a user's `force_password_change` flag is `true` (set by admin password reset or registration approval), the system enforces a password change before granting access to the dashboard.

The redirect below is a **convenience, not the control**. The flag is enforced **server-side** in
`get_current_user_dependency()`, the single dependency every protected route passes through: a
flagged user is refused on every protected route with `403 PERMISSION_DENIED` except a named
allow-list — `POST /api/v1/auth/change-password`, `POST /api/v1/auth/refresh`,
`POST /api/v1/auth/logout`, and `GET /api/v1/auth/me`. The allow-list keeps the completion path, the
silent refresh, logout, and the flag-carrying `/auth/me` reachable; without it a flagged user would
be trapped or the redirect mechanism itself would break. The flag is read from the already-loaded
user row, so the gate adds **no extra query**.

`403` is used rather than `401` for exactly this UI reason: the axios interceptor answers a `401`
with a silent refresh and, when that refresh is refused as terminal, a sign-out back to `/login`, so a
`401` refusal would become a redirect loop instead of a redirect to the change-password page. A `403`
follows the ordinary error path of the request that produced it — the interceptor toast, or the
surface's own message where the caller owns it — and leaves the current location alone.

### Login Redirect

1. User submits login form with valid credentials.
2. Server returns `TokenWithUser` with `force_password_change: true` in the user object.
3. `LoginForm.tsx` checks `response.user.force_password_change` after a successful login.
4. If `true`: performs a client-side router transition to `/profile/change-password?force=true` (instead of `/dashboards`).
5. If `false`: performs a client-side router transition to `/dashboards` (normal flow).

### Redirect From the Shared Identity

1. On app mount with no access token, the frontend attempts a silent refresh using the httpOnly cookie, then reads the profile through the single cached identity (`useAuthIdentity`).
2. `useAuth` watches that identity state: when `user.force_password_change` is `true`, it performs a client-side router transition to `/profile/change-password?force=true` (`navigate`).
3. Because the redirect is driven by the cached identity rather than by one fetch callback, it fires once per identity state no matter how many components read the identity, and it survives a page reload through the refresh cookie without a full page load.

The redirect uses the router, not `window.location.href`; the page is never reloaded for a forced password change. It is still only a convenience: the server refuses every protected route for a flagged user.

### Change Password Force Mode

The `ChangePasswordPage` reads the `?force=true` query parameter:
- **Info Alert** is shown: "Password change is required. Please set a new password to continue."
- **Cancel button** is disabled — the user must change their password to proceed.
- On successful password change, the backend clears the `force_password_change` flag; the frontend revokes the local session (`revokeLocalAuthenticatedSession()`, which bumps the session revision and clears the stored credential), shows **one** success toast carrying the instruction to sign in again, and navigates to `/login` — for force mode too, not only after a reset.
- **The backend also revokes every token this user holds**, so the access token that performed the
  change is withdrawn with the rest. The client therefore lands on `/login` directly rather than back
  on a protected page with a dead token: the sign-out is a consequence of the user's own action,
  not a session fault. This is the rotation described in [Authentication API → Change Password](../01-auth/auth-api.md#8-change-password).

---

## Logout Flow

1. User clicks logout in the Header menu.
2. The frontend revokes the local session at once: the session revision advances, the stored access token is cleared, and identity is published as signed out. The remote `POST /api/v1/auth/logout` is dispatched with the credential captured **before** that revocation.
3. Backend validates that token and clears the `mkobi_refresh_token` cookie.
4. The client navigates to `/login` (`navigate`), without waiting for the remote call.

> The remote logout is fire-and-forget — if it fails (network error), the local session is already revoked and the client still ends on `/login`.

## Cross-References

- [Frontend Security](frontend-security.md) — JWT security, CORS, file upload security
- [Pages](pages.md) — Page-level access control details
- [Authentication API](../01-auth/auth-api.md) — Backend auth endpoint specifications
- [Frontend Architecture](architecture.md) — HTTP client interceptor details
- [Access Control](../08-security/access-control.md) — Route guards and permission model
- [Admin API](../04-admin/admin-api.md) — Registration approval flow
