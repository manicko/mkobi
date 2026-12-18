---
id: security-overview
domain: security
tags:
  - rate-limiting
  - file-upload-security
  - sql-injection
  - cors
  - credentials
  - secrets-management
  - jwt-security
  - token-revocation
  - password-validation
  - mime-detection
related:
  - access-control
  - auth-api
  - error-format
  - configuration
  - frontend-security
  - processing-api
  - adr-005-session-lifetime-and-withdrawal
---

# Security Overview

## Overview

This document describes the security constraints and measures implemented across the system. Security is enforced at multiple layers: network (CORS), application (rate limiting, input validation), and data (parameterized queries, credential management).

> **[HIGH-RISK]** Security constraints are enforced on the **backend**. Frontend validation is a UX convenience only and must never be relied upon as a security boundary.

---

## Rate Limiting

### Overview

Rate limiting is applied to sensitive endpoints to prevent brute-force attacks and abuse. The rate limiter is Redis-based and uses a sliding window algorithm.

### Protected Endpoints

| Endpoint | Rate Limit | Scope |
| --- | --- | --- |
| `POST /api/v1/auth/login` | 5 attempts per 5 minutes per email, 50 per 5 minutes per peer | Per identifier and per peer |
| `POST /api/v1/auth/login/form` | 5 attempts per 5 minutes per email, 50 per 5 minutes per peer | Per identifier and per peer |
| `POST /api/v1/auth/refresh` | 10 attempts per 5 minutes per presented session (cookie digest), 100 per 5 minutes per peer | Per session and per peer |
| `POST /api/v1/auth/register-request` | 3 attempts per hour per email, 30 per hour per peer | Per identifier and per peer |
| `POST /api/v1/auth/change-password` | 5 attempts per 5 minutes per authenticated user, 50 per 5 minutes per peer | Per user and per peer |

The change-password site bounds current-password verification: the per-user key is the
authenticated user id (digested, never written raw into a key) and the per-peer key is the
resolved client address. Both limits reuse the login policy's thresholds and are checked before
any password verification runs. The request model additionally refuses a `current_password`
longer than the 72-byte bcrypt ceiling before verification; that inner bound is intentionally
stricter than plan 07's auth-envelope input bound, which remains the outer limit for login and
form verification.

The refresh identifier is a digest of the presented cookie value, not the value itself, so no
credential is ever written into a rate-limit key.

### Dual Bound [HIGH-RISK]

Every auth site enforces two bounds at **different** thresholds: a per-identifier key **and** a
per-peer key (the client IP). The per-identifier bound stops credential guessing at one account;
the per-peer ceiling is a coarse abuse bound that a botnet cannot escape by rotating accounts. The
peer ceiling is **10x** the identifier bound at every site, so a shared-egress population (a NAT or
gateway) tolerates ten times one user's failures before the peer bound engages, instead of being
locked out when one user exhausts their own budget. Both bounds are enforced in one shared helper,
`_enforce_dual_rate_limit` in `src/mkobi/api/routes/auth.py`, with the key format defined once in
`_rate_limit_keys`; the 10x relationship is a stated ratio rather than three unrelated literals.

Because the identifier is the submitted email rather than the peer alone, a caller cannot infer
whether an address is registered by watching which key is rate-limited.

One surface is **excluded** from the dual bound and keeps its own single,
peer-keyed limit: `POST /api/v1/client-errors`. It belongs to a later phase and
is deliberately not migrated; `_rate_limit_keys` does not cover it. The legacy
upload endpoint and its rate limit were retired; managed ingestion intake is
bounded by dashboard write authorization, request-body admission and the storage
reserve.

A request whose client peer is absent or unparseable falls back to a shared `unknown` sentinel
bucket rather than raising — a malformed peer is still rate-limited and can never become a bypass.

### Rate Limiter Failure Behavior [HIGH-RISK]

The rate limiter depends on Redis. When Redis is unavailable, the system operates in one of two modes, configurable via the `RATE_LIMITER_FAIL_CLOSED` environment variable:

| Mode | Config Value | Behavior | Log Level | Use Case |
| --- | --- | --- | --- | --- |
| **Fail-open** | `RATE_LIMITER_FAIL_CLOSED=false` | Requests are allowed through when Redis is down | WARNING | Development, availability-first deployments |
| **Fail-closed** (default) | `RATE_LIMITER_FAIL_CLOSED=true` | Requests are rejected with HTTP 429 when the rate limiter cannot be initialized | CRITICAL | Production — prevents rate limit bypass during Redis outages |

**Health tracking:** Rate limiter health is tracked internally. When the rate limiter is disabled due to Redis unavailability, an error-level log is emitted with exception details.

> **Recommendation:** Use **fail-closed** mode in production to prevent attackers from exploiting Redis outages to bypass rate limits.

---

## File Upload Security

### Allowed Formats

| Format | MIME Type | Extension |
| --- | --- | --- |
| CSV | `text/csv` | `.csv` |
| Gzip-compressed CSV | `application/gzip`, `application/x-gzip` | `.csv.gz` |

### Validation Chain

1. **Frontend (UX):** `BatchFileDropzone` in the managed batch dialog filters by extension (`.csv`, `.csv.gz`).
2. **Backend (security boundary):**
   - MIME type detection from file content using `python-magic` (server-side content sniffing from first 2KB of file bytes — does not trust the client `Content-Type` header). `libmagic` is a **hard startup dependency**: `main.check_dependencies` refuses to start the backend when it is unavailable, so there is **no fallback** and a host without libmagic cannot start the backend. The accepted set is `MimeTypeEnum`'s members alone; the `UPLOAD__ALLOWED_MIME_TYPES` key and its unread property were removed.
   - File extension validation (`.csv`, `.csv.gz`)
   - Maximum file size enforcement (cumulative byte tracking during streaming — applies even when the client does not provide `Content-Length`, preventing disk exhaustion attacks)
   - Dashboard-scoped write authorization and bounded admission for every managed ingestion-batch operation
   - Storage free-space reserve and aggregate artefact/log budget preflight

### File Lifecycle

1. A managed ingestion-batch member is uploaded to the per-user staging residence `<UploadSettings.temp_dir>/users/<uuid>` under the configured staging root
2. File is parsed and processed (Polars)
3. Aggregated data is saved to PostgreSQL
4. **Temporary file is deleted** on every terminal state (completed, failed or cancelled)

> **Critical:** Temporary files MUST always be deleted after processing. Failure to clean up may expose sensitive data on disk.

---

## SQL Injection Prevention

### Rules

- **All SQL queries** must be executed through parameterized queries (SQLAlchemy ORM/Core)
- **String interpolation** for SQL is strictly forbidden (no f-strings, no `.format()`, no concatenation)
- SQLAlchemy models and query builders are the only permitted interface to the database

### Enforcement

This is enforced at the code review level and by the project's linting/type-checking pipeline. The use of raw SQL via f-strings is flagged in `AGENTS.md` as a forbidden practice.

---

## CORS Configuration [HIGH-RISK]

CORS is configured on the backend with explicit allowed methods and headers. Wildcards are **not** used.

```python
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.cors_origins,  # From CORS_ORIGINS env var (default: empty list)
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "PATCH"],
    allow_headers=["Authorization", "Content-Type", "Accept"],
)
```

### Constraints

- **`allow_origins`** must be explicitly configured in production or staging — the application validates CORS configuration at startup and raises an error if origins are not set in production or staging mode
- **No wildcard origins** (`*`) in production or staging
- **Explicit method list:** Only `GET`, `POST`, `PUT`, `DELETE`, `PATCH`
- **Explicit header list:** Only `Authorization`, `Content-Type`, `Accept`

---

## Production and Staging Credential Enforcement [HIGH-RISK]

The application **refuses to start** in production or staging mode if default credentials are detected:

| Variable | Default (dev) | Production Requirement |
| --- | --- | --- |
| `ADMIN_USERNAME` | `admin@example.com` | Must be explicitly set via environment variable to the administrator's valid email address |
| `ADMIN_PASSWORD` | `CHANGE_ME_ADMIN_PASSWORD` | Must be explicitly set; the shipped placeholder is rejected in production and staging |
| `JWT__SECRET_KEY` | — | Must be explicitly set; Docker Compose uses `${JWT__SECRET_KEY:?...}` fail-if-unset syntax |
| `DATABASE__PASSWORD` | — | Must be explicitly set; same fail-if-unset pattern; placeholder validation only applies in production and staging |

In development and test mode, default credentials are permitted but a **warning** is logged. The `DATABASE__PASSWORD` placeholder check (`postgres`, `password`, etc.) runs **only in production and staging** to allow easier development database setup.

---

## Secrets Management

### Configuration Priority

Configuration is loaded from multiple sources (highest priority first):

1. Environment variables
2. Docker secrets (`_FILE` suffix)
3. `.env` file (development only)
4. `app.yaml` (non-sensitive settings only)
5. Defaults

### Secret Variables

The `_FILE` suffix pattern is honoured **only** for the five names below. Any other
`*_FILE` variable is skipped **without the file being read**: a name that resolves to a
real but non-secret field is ignored **with a warning** naming the variable and the
field (never the value), and a name that resolves to no field at all — `LOGGING__LOG_FILE`
strips to `LOGGING__LOG`, which addresses nothing — is skipped at debug level. A
path-valued or list-valued setting is therefore never read as a secret pointer.

| Variable | Description | `_FILE` name |
| --- | --- | --- |
| `DATABASE__PASSWORD` | Database password | `DATABASE__PASSWORD_FILE=/run/secrets/db_password` |
| `DATABASE__ADMIN_USER` | Database admin username | `DATABASE__ADMIN_USER_FILE=/run/secrets/db_admin_user` |
| `DATABASE__ADMIN_PASSWORD` | Database admin password | `DATABASE__ADMIN_PASSWORD_FILE=/run/secrets/db_admin_password` |
| `JWT__SECRET_KEY` | JWT signing key | `JWT__SECRET_KEY_FILE=/run/secrets/jwt_secret` |
| `REDIS__PASSWORD` | Redis password | `REDIS__PASSWORD_FILE=/run/secrets/redis_password` |

The honoured set is derived from `SECRET_FIELD_REGISTRY` in `src/mkobi/config.py` rather
than hand-written, so it cannot drift from the settings model. Note the double
underscore: `redis` is a nested model, so the single-underscore `REDIS_PASSWORD_FILE`
addresses no field.

**Redis authentication.** The local stack runs Redis with a `requirepass` read
from a generated, git-ignored server config, and the API, the RQ worker and the
test migration job read the same per-stack secret through
`REDIS__PASSWORD_FILE`, as do the backup/restore helpers. The healthcheck authenticates with
`REDISCLI_AUTH` sourced from that file inside the container, so the credential
never appears in argv, `docker compose config` output or health output. The files
must be provisioned before a raw `docker compose ... up`; `.\Makefile.ps1`
generates them on start. The coordinated **production** credential cutover
remains pending release work, and enabling authentication for only some
consumers is an outage, not a partial win.

**The shipped API topology is one issuer process per container.** The production
image's `CMD` (`docker/Dockerfile`) starts `uvicorn` with `--host` and `--port`
only and carries no `--workers` fan-out, so a deployed container is
single-issuer by construction. That is a **deployment gate**, not a runtime
setting: running more issuer processes is what
[Deployment Gate: Single Issuer](#deployment-gate-single-issuer) forbids, and
the multi-issuer design that would lift it remains pending release work.

- Nested variables use double underscore format: `DATABASE__HOST`, `DATABASE__PORT`, `JWT__SECRET_KEY`
- The YAML source is for non-sensitive overrides only; the packaged `app.yaml` is comment-only and currently declares none.

See [Configuration](../06-backend/configuration.md#docker-secrets-support) for the full
behaviour and the change that introduced the allow-list.

---

## Email Domain Blocklist

Registration requests are checked against a configurable email domain blocklist:

- Owned by `EmailSettings.blocked_domains` in `src/mkobi/config.py`; override with `EMAIL__BLOCKED_DOMAINS`
- Validated on the backend via Pydantic (security boundary)
- **Not** validated on the frontend: `registerSchema` checks email syntax only, because the blocklist is deployment configuration and case-normalised server-side, so eligibility is the route's alone
- Example blocked domains: `tempmail.com`, `throwaway.email`

---

## Password Security

- Passwords are stored as **bcrypt hashes** (never plaintext)
- **Backend strength validation:** Passwords must meet the following requirements, enforced by Pydantic `field_validator` on `ChangePasswordRequest.new_password` and `UserCreateRequest.password`:
  - Minimum length: 8 characters
  - At least one letter (`a-zA-Z`)
  - At least one digit (`0-9`)
- Frontend Zod schema also enforces these rules for UX (real-time feedback)
- Password change requires current password verification. The submitted
  `current_password` is bounded at **72 UTF-8 bytes** — the bcrypt hash ceiling —
  by a validator that runs **before** any hashing or comparison and refuses an
  over-long value with `422 VALIDATION_ERROR` without truncating or re-encoding
  valid bytes. `POST /auth/change-password` is also enrolled in the shared dual
  rate limit: 5 attempts per 300 s per authenticated user and 50 per 300 s per
  peer, answering `429 RATE_LIMIT_EXCEEDED` with `Retry-After`.
- **A successful password change revokes the user's existing sessions.** The committed change
  invalidates the old credential, so every credential whose **session origin** (the signed
  `session_started_at` claim, or a legacy token's `iat`) is **at or before** it is refused on its
  next use. A session minted **after** the change (by logging in again with the new password) gets a
  later origin and works immediately; a refresh of a withdrawn family only inherits the old origin
  and cannot escape the marker. This is a rotation, not a lock-out. The revocation is a
  non-transactional Redis write placed **after** the service's commit — the same ordering
  `PATCH /admin/users/{user_id}/active` uses — so a rollback can never leave a live marker behind.
  See [Token Revocation](#token-revocation) and
  [ADR-005](../90-adr/adr-005-session-lifetime-and-withdrawal.md).
- Registration approval generates a cryptographically random 16-character temporary password
  (letters + digits, at least one of each) with `secrets.choice`

---

## JWT Security

- Tokens are signed and contain expiration (`exp` claim)
- Payload contains: `user_id`, `email`, `role`, `iat`, `jti`, and `session_started_at`
- **Session origin:** `session_started_at` is minted inside both token factories, defaults to the
  issuance time, and is carried **unchanged** through refresh. `iat` stays the issuance time on
  every token and is never rewritten. This single claim is the input to both the user-wide
  withdrawal comparison and the absolute deadline.
- **Access tokens:** 15-minute expiration, capped at the session family deadline when minted by
  refresh, and stored in memory on the frontend (not in `localStorage` or cookies — XSS-safe)
- **Refresh tokens:** at most 7-day expiration, capped at the family deadline, stored in httpOnly
  cookies (`mkobi_refresh_token`), set with `Secure`, `HttpOnly`, and `SameSite=Strict` attributes
- **Absolute lifetime:** the configured refresh lifetime is the session family's absolute lifetime,
  counted from the first sign-in. Rotation never extends it: the refresh `exp`, cookie `Max-Age` and
  refreshed access `exp` all shrink to the remaining lifetime. At or after
  `session_started_at + configured refresh lifetime`, refresh answers `401 AUTHENTICATION_FAILED`.
  The boundary is exclusive. See
  [ADR-005](../90-adr/adr-005-session-lifetime-and-withdrawal.md).
- Axios interceptors attach the access token to every request and handle `401` responses by attempting a silent refresh

---

## Token Revocation

### Overview

Tokens can be immediately revoked before their natural expiration. This is implemented using a Redis-backed blacklist with auto-expiring entries, preventing indefinite growth.

### Revocation Triggers

| Trigger | Tokens Revoked | Mechanism |
| --- | --- | --- |
| `POST /api/v1/auth/logout` | Access token + refresh token | Both JTIs added to the per-`jti` Redis blacklist with TTL = remaining token lifetime |
| Password change (`POST /api/v1/auth/change-password`) | Every credential whose session origin is at or before the change | Timestamped user-level marker written **after** the service's commit |
| Admin password reset (`POST /api/v1/admin/users/{user_id}/reset-password`) | Every credential of the **target** whose session origin is at or before the reset | Same marker, same ordering |
| User deactivation (`is_active=false`) | Every credential whose session origin is at or before the deactivation, **plus every future request** | Same marker, plus the `is_active` checks on both token-issuing paths and on the protected gate |

### Two Blacklist Shapes

| Shape | Key | Value | Used by |
| --- | --- | --- | --- |
| Per-`jti` | `token_blacklist:{jti}`, `refresh_token_blacklist:{jti}` | literal `"revoked"` | Logout and explicit single-token revocation |
| Per-user marker | `user_tokens_revoked:{user_id}` | the epoch **millisecond** of the revocation | Password rotation and deactivation |

The marker is **not** a blanket lock-out. A credential is rejected only when its **session
origin** — its signed `session_started_at` claim when present, otherwise a legacy token's signed
`iat` — is **at or before** the marker, so a session authenticated after the withdrawal works
immediately and **no marker clearing is needed** — including on the reactivate path, which never
clears the marker. A refreshed token inherits the family origin and therefore cannot outrun a marker
that lands during or after the rotation. Two arms **fail closed**: a marker value that is not an
integer, and a credential with no usable origin. Both are refused rather than admitted, so a rolling
deploy that has not yet restarted cannot re-admit a withdrawn session. Millisecond precision is
load-bearing for the same reason: at one-second granularity a re-login in the same second as the
rotation would share the marker's instant and be rejected by that comparison.

The marker TTL is `max(access_ttl, refresh_ttl)` — it only has to outlive the oldest credential
that can still be presented, and nothing issued after it is affected.

`POST /api/v1/auth/refresh` **rotates the refresh cookie** on every successful refresh, carrying the
same origin and capping the replacement at the family deadline. The presented token's `jti` is
deliberately **not** revoked, so a previous cookie stays usable until its own (capped) expiry. Reuse
detection (revoking the presented `jti` when a new one is minted) is **not implemented**: it would
add a server-side rejection path whose false positive — two tabs refreshing concurrently — is a
client concern. The per-`jti` blacklists are unchanged by any of this.

### Blacklist Details

- **Access token blacklist:** Redis key `token_blacklist:{jti}` with `SETEX` TTL = access token remaining seconds
- **Refresh token blacklist:** Redis key `refresh_token_blacklist:{jti}` with `SETEX` TTL = refresh token remaining seconds
- **Auto-expiry:** Blacklist entries expire automatically after the token would have expired naturally, preventing indefinite Redis growth
- **Auth check:** `is_token_revoked()` is called in `get_current_user_dependency()` on every authenticated request; `is_refresh_token_revoked()` and `is_user_tokens_revoked()` are called during token refresh

### Security Properties

- Revoked tokens are rejected immediately with HTTP 401, even if they have not yet expired
- Both access and refresh tokens can be individually revoked
- The blacklist is checked before any business logic executes (in the auth dependency)
- Rotating a credential withdraws **every** session the user holds, including the one that made the change. The caller must log in again with the new credential; that is the intended effect, not an oversight.

### Revocation-Read Failure Behavior [HIGH-RISK]

A fault reading the revocation store is a **dependency outage**, not a credential verdict. The readers `is_token_revoked`, `is_refresh_token_revoked`, and `is_user_tokens_revoked` (`src/mkobi/core/security.py`) raise a dedicated `RevocationStoreUnavailableError` when the store cannot be read; callers map that to `503 SERVICE_UNAVAILABLE`. The direction is **fail-closed** — a Redis outage never silently re-admits a revoked session — but the outcome is distinguishable from a refusal:

| Path | Store healthy | Store fault |
| --- | --- | --- |
| Protected request (`get_current_user_dependency`) | 401 `TOKEN_REVOKED` if revoked, otherwise proceeds | 503 `SERVICE_UNAVAILABLE` |
| `POST /api/v1/auth/refresh` | 401 `TOKEN_REVOKED` if revoked, otherwise proceeds | 503 `SERVICE_UNAVAILABLE` |

> A Redis outage therefore produces **`503`, not a mass `401`**. Converting a store fault into `401` would turn a Redis degradation into an API-wide sign-out, because the SPA answers any `401` with a silent refresh and, on failure, a sign-out back to `/login`. The "cannot answer" case must never be blurred into "the answer is no". The value semantics of the readers are unchanged: the per-`jti` readers keep their literal `"revoked"` + `exists` semantics, and the user-level marker keeps its timestamped comparison with both fail-closed arms.

### Account Deactivation

`is_active` is authoritative on **both token-issuing paths**, not only on the protected gate:

- `POST /api/v1/auth/login` and `POST /api/v1/auth/login/form` — `AuthService.login_user` refuses a
  deactivated row by returning `None`, exactly as it does for a wrong password. The route turns that
  `None` into `401 AUTHENTICATION_FAILED` with the existing detail `"Invalid credentials"`, so a
  deactivated account is **not** an account-existence oracle and no freshly signed token is ever
  issued for it. The Redis marker is deliberately not consulted at login.
- `POST /api/v1/auth/refresh` — the row is re-read and compared **after** the Redis marker branch,
  which keeps its `401 TOKEN_REVOKED` contract byte-identically. A deactivated-and-marked user
  therefore always sees the revocation verdict; a deactivated user whose marker has expired or been
  flushed is refused with `AUTHENTICATION_FAILED` / `"User account is deactivated"` — the same
  detail the protected gate uses.
- Every protected endpoint — `get_current_user_dependency` re-reads the row on every request and
  raises `401 AUTHENTICATION_FAILED` / `"User account is deactivated"`.

Which surface consults which authority is tabulated in
[Backend Architecture → Account Deactivation: The Database Row Is Authoritative](../06-backend/architecture.md#account-deactivation-the-database-row-is-authoritative).

---

## Temporary Password Delivery

### Overview

The system uses a **retrieval-token pattern** for secure temporary password delivery. Instead of returning plaintext passwords in API responses, the backend keeps the plaintext in the **issuing process's memory** and returns a `retrieval_token` (UUID). Redis holds only an **expiring opaque locator** under that handle. The admin retrieves the password in a separate step via a one-time retrieval endpoint.

### Issuer-local holder and opaque locator registry

`src/mkobi/core/temp_password_store.py` splits the responsibility in two:

| Component | Holds | Expiry | Description |
| --- | --- | --- | --- |
| `TempPasswordHolder` | The plaintext credential, in this process's memory only | Monotonic deadline equal to the configured TTL | Bounded to 1 024 outstanding entries; never serialized, never logged. Claims, discarded publications and process shutdown remove entries. |
| Redis locator registry | `temp_pwd_locator:{token}`, whose value is the fixed marker `temporary-password-locator-v1` | Same configured TTL | The key is the handle and the value carries no credential material, so a Redis snapshot, backup or `MONITOR` stream never exposes a password. |
| `TempPasswordStore` | Public contract used by `AuthService` and the admin routes | — | `store(token, password) -> bool` writes the holder entry first, then publishes the locator. `retrieve(token) -> str | None` claims the locator atomically and then returns the local plaintext. |

### Operations

The two operations deliberately differ, because by the time a **write** runs the caller has already
committed a real credential, and a **read** costs nothing to surface.

**`store(token, password) -> bool`** — Places the plaintext in the issuer's holder, then publishes the
opaque locator with the configured TTL. **Fails open**: it never raises. It returns `true` when the
locator was published, and `false` when the holder is at its bound or the publication faulted.

* A refused or faulted publication **discards the holder entry**, so no phantom credential remains
  that a later claim would report as absent. The caller reports `credential_stored: false`.
* The plaintext enters memory first. Publishing the locator first would advertise a handle with
  nothing behind it after a crash between the two steps.

**`retrieve(token) -> str | None`** — Claims the locator with one atomic Redis `GETDEL`, and only then
removes the matching holder entry and returns the plaintext. Returns `None` when the locator is
absent, expired or already spent, and also when a locator exists without a local entry (a handle
minted by a previous process); in that last case the locator is consumed so it cannot be replayed.
**Fails loud**: a Redis fault raises `TempPasswordStoreUnavailableError` (a plain `Exception`
declared in `core/temp_password_store.py`, so the store never imports the API or the error-enum
layer) rather than degrading to `None`. The retrieval route maps that exception to
**`503 SERVICE_UNAVAILABLE`**, while a missing, spent or expired key answers **`404`**. Reporting
"not found" during an outage would be a lie the caller cannot detect.

Exactly one claimant can win a handle: `GETDEL` is decided by Redis, and the in-process holder is
only read by the winner of that claim. Two concurrent authorized claimants in one process produce one
`200` with the plaintext and one `404`.


### `credential_stored`

Both credential-issuing operations — `AuthService.reset_password_admin` and
`AuthService.approve_registration_request` — propagate the store's verdict to the caller as a
`credential_stored` key in the `200` response body, and log an `ERROR` naming the affected user and
the administrator when it is `false`. `false` covers **both** a refused or faulted publication
**and** the case where no store was wired at all.

| `credential_stored` | Meaning |
| --- | --- |
| `true` | The locator was published. The returned `retrieval_token` should work. |
| `false` | The holder was at its bound, the publication faulted, or no store was wired. **The returned token is not a working handle** — the account exists with a credential nobody can read, so an administrator must issue a new reset. |


**The status stays `200`.** The status describes the password change, which is committed and
durable either way; the credential handoff is a separate, non-transactional side effect performed
after that commit. `credential_stored` **reports** the failed handoff; it does not **prevent** it.
An administrator can still hold a retrieval token for a credential that was never stored.

### Retrieval Flow

```
Admin Panel                 Backend (issuer)              Redis
    │                            │                           │
    │  POST /admin/users/:id/    │                           │
    │  reset-password            │                           │
    │───────────────────────────►│                           │
    │                            │  Generate UUID token     │
    │                            │  Generate temp password  │
    │                            │  Store bcrypt hash in DB │
    │                            │  COMMIT                  │
    │                            │  holder.put(plaintext)   │
    │                            │  publish opaque locator  │
    │                            │──────────────────────────►│
    │                            │                           │
    │  200 OK                    │                           │
    │  { retrieval_token,        │                           │
    │    credential_stored }     │                           │
    │◄───────────────────────────│                           │
    │                            │                           │
    │  Admin clicks "Show       │                           │
    │  Password"                 │                           │
    │  POST /admin/temp-         │                           │
    │  passwords                │                           │
    │  { retrieval_token }       │                           │
    │───────────────────────────►│                           │
    │                            │  GETDEL locator (atomic) │
    │                            │──────────────────────────►│
    │                            │  marker | nil            │
    │                            │◄──────────────────────────│
    │                            │  holder.pop(plaintext)   │
    │  200 OK { temp_password }  │                           │
    │  (404 absent/spent/expired,│                           │
    │   503 store fault)         │                           │
    │◄───────────────────────────│                           │
```

The handle is carried in the **request body** of `POST /api/v1/admin/temp-passwords`, so it never
appears in the request line and therefore never reaches the **application's** access log. The
credential-bearing `GET /api/v1/admin/temp-passwords/{retrieval_token}` operation has been **retired**
(task 287): no method is served at that path, the published OpenAPI document declares only the POST,
and the sole frontend caller already used the POST with a body. The application access-log filter
(`src/mkobi/core/logging_config.py`) and the edge proxy's `map $uri $loggable_uri`
(`docker/nginx/nginx.conf.template`) are retained as defence in depth: they have no producing route
and keep a handle out of either log if the retired path is ever requested again, for a `404` as much
as for a served handle.

### Security Properties

- **Plaintext stays in the issuer's memory**: a delegated temporary password is never written to Redis, never serialized and never logged. Redis receives only `temp_pwd_locator:{token}` with the fixed marker value, so a snapshot, backup or command stream cannot disclose a credential.
- **No plaintext passwords in API logs**: Reset/approve endpoints return `retrieval_token`, not `temp_password`. Only the retrieval endpoint returns the plaintext password, in a separate API call that can be audited.
- **One-time claim**: the locator is claimed with one atomic `GETDEL`, and the local entry is removed only for the winner. A second claim — sequential or concurrent — answers `404`.
- **Bounded memory**: the holder refuses new entries past its bound and never evicts a live credential to make room; a refused issuance reports `credential_stored: false`.
- **Auto-expiry**: the configured TTL bounds both the Redis locator and the holder entry. The application lifespan also sweeps expired holder entries periodically, and lazy checks on every access mean an expired entry is never served.
- **No Redis log entries**: the plaintext password is never logged by the application, and no log record carries the handle — not the whole value and not a prefix of it. The retrieval route logs only the administrator id and the outcome.
- **Commit-then-store ordering**: the credential handoff happens **after** the database commit that makes the credential real. A credential written first would survive a database rollback and unlock a password for a user that does not exist; the chosen order inverts that into a recoverable state.
- **Endpoints affected**: `POST /api/v1/admin/users/{id}/reset-password` and `POST /api/v1/admin/registration-requests/{id}/approve` — both return `retrieval_token` instead of `temp_password`.
- **Retained at both logs, with no producing route**: the handle travels in the POST body, so it never reaches a request line. Two defences stay in place as defence in depth: the application filter `CredentialPathRedactionFilter` / `redact_credential_paths()` (`src/mkobi/core/logging_config.py`), and the edge template's `map $uri $loggable_uri`, which feeds `log_format mkobi_redacted` and `access_log /dev/stdout mkobi_redacted` in `docker/nginx/nginx.conf.template`. Neither has a producing route: they redact the handle segment of a replayed retired-path request exactly as for a served handle, so the edge log no longer carries a legacy `GET` handle either. There is no `docker/nginx/nginx.conf` — the template is the only edge configuration and is rendered to `/tmp/nginx.conf` at container start.

### Deployment Gate: Single Issuer

The holder is **process-local**, so a handle minted by one process is unreadable by another. This is
a hard release gate, not a runtime setting:

- An environment may enable delegated credential issuance only when the API runs a **single issuer**
  process (plan 01's single API process and replica). A deployment that still runs several API
  workers without single-issuer routing must not enable it.
- The store is constructed exactly once per process by the application lifespan
  (`src/mkobi/app.py`), published on application state, and disposed on shutdown. The dependency
  `src/mkobi/api/deps.py::get_temp_password_store` returns that instance; applications started
  without a lifespan (the `ASGITransport(app)` test client) get one store created on first use and
  reused afterwards.
- **Process exit invalidates outstanding handles.** The Redis locator may outlive the process until
  its TTL elapses, but no plaintext remains to claim it, so the handle answers `404`. The documented
  recovery is to issue a new admin password reset.
- **TTL-derived maximum:** with the shipped `TEMP_PASSWORD_TTL_SECONDS` value of **86 400 seconds
  (24 hours)**, that is the longest an outstanding handle can remain claimable, covering
  approved-but-unclaimed registrations and admin-reset credentials alike.

The shipped production image starts a single `uvicorn` process with no
`--workers` fan-out (`docker/Dockerfile` `CMD`), which is exactly the topology
the gate above requires, so a deployed container satisfies it as configured.
Adding issuer processes — extra workers, replicas, or a second contending
container — is what the gate forbids. The multi-issuer design that would lift it
and the coordinated production Redis credential cutover remain
release-engineering work owned outside this document.

The retirement of the legacy plaintext namespace is **not** pending: the
credential-bearing `GET` was retired (task 287) and only the POST with the handle
in its body is served.


### Configuration

| Variable | Default | Min | Description |
| --- | --- | --- | --- |
| `TEMP_PASSWORD_TTL_SECONDS` | `86400` (24h) | `60` | TTL for stored temporary passwords. Validated by Pydantic `field_validator`. |

---

## Cookie Security

The `mkobi_refresh_token` cookie is the cornerstone of the refresh token security model. It is used exclusively for storing the refresh token and has the following attributes:

| Attribute | Value | Purpose |
| --- | --- | --- |
| `HttpOnly` | `true` | Prevents JavaScript access, mitigating XSS-based token theft |
| `Secure` | `true` | Cookie is only sent over HTTPS, preventing interception on plaintext connections |
| `SameSite` | `Strict` | Cookie is not sent on cross-site requests, mitigating CSRF attacks |
| `Max-Age` | ≤ `604800` (7 days) | Remaining absolute family lifetime: login sets the full configured lifetime, rotation sets the smaller remaining window |
| `Path` | `/` | Available to all API routes |

### Cookie Lifecycle

1. **Set on login:** `POST /api/v1/auth/login` sets the cookie via `Set-Cookie` header with `Max-Age` equal to the configured refresh lifetime, starting a new session family
2. **Read on refresh:** `POST /api/v1/auth/refresh` reads the cookie to obtain the refresh token
3. **Rotated on every successful refresh:** the same response sets a **new** refresh cookie carrying the same signed origin, with `Max-Age` reduced to the remaining absolute lifetime. The presented token is not revoked, so a superseded cookie stays usable until its own capped expiry — see [Token Revocation](#token-revocation) for why reuse detection is absent.
4. **Cleared on logout:** `POST /api/v1/auth/logout` sets `Max-Age=0` to clear the cookie. `POST /api/v1/auth/refresh` also clears it when the user-level marker refuses the presented token.
5. **Refused at the deadline:** at or after `origin + configured refresh lifetime`, refresh answers `401 AUTHENTICATION_FAILED`; the client must sign in again. The boundary is exclusive.
6. **Not accessible to JS:** The `HttpOnly` flag ensures client-side JavaScript cannot read or manipulate the cookie

### Backend Cookie Utilities

The `core/security.py` module provides `set_secure_cookie()` and `delete_secure_cookie()` helper functions that enforce consistent cookie attributes across all auth endpoints. All auth routes use these utilities instead of calling `Response.set_cookie()` directly.

---

## Security Headers Middleware

The FastAPI application includes a `SecurityHeadersMiddleware` in `core/security_headers.py` that sets defense-in-depth HTTP security headers on every response. The middleware's production `Content-Security-Policy` is only the baseline `default-src 'self'`; the full directive blocklist below is rendered by the **nginx** production edge from `docker/nginx/nginx.conf.template`, which is the policy that governs the SPA document. In the deployed production topology, nginx also sets security headers (including `X-Frame-Options: SAMEORIGIN`), so the application-layer middleware is defence-in-depth for tiers where nginx is absent or misconfigured.

| Header | Value | Purpose |
| --- | --- | --- |
| `X-Content-Type-Options` | `nosniff` | Prevents MIME-type sniffing attacks |
| `Content-Security-Policy` | `default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; worker-src 'self' blob:; font-src 'self'; connect-src 'self'; frame-ancestors 'none'` | Full policy rendered by the nginx production edge (`docker/nginx/nginx.conf.template`) for the SPA document. `img-src` admits `blob:` for the PNG export image, and `worker-src` admits `blob:` for the bundled pdfmake worker; every other directive stays locked down (`script-src 'self'`, `connect-src 'self'`, `frame-ancestors 'none'`, no `unsafe-eval`). The application middleware itself sets only the baseline `default-src 'self'` |
| `X-XSS-Protection` | `1; mode=block` | Enables browser XSS filter (legacy browsers) |
| `Referrer-Policy` | `strict-origin-when-cross-origin` | Limits referrer information leakage on cross-origin requests |

> `X-Frame-Options` is set by **nginx** to `SAMEORIGIN` (not by the application middleware), so it is absent from the application-layer table above. In a non-nginx deployment, iframe protection must be supplied at the edge or via a reverse proxy.

---

## Error Response Format

All API error responses follow the RFC 9457 Problem Details format with a machine-readable `code`
field. This enables programmatic error handling on the frontend and simplifies
monitoring/alerting on the backend.

[Error Format](error-format.md) is the single source of truth for the format and the complete
`ErrorCode` reference table.

### Standard Error Fields

```json
{
  "type": "https://api.mkobi.com/errors/authentication_failed",
  "title": "Authentication failed",
  "status": 401,
  "detail": "User account is deactivated",
  "code": "AUTHENTICATION_FAILED"
}
```

### Error Code Categories

Every code below is a member of `ErrorCode` in `src/mkobi/models/enums.py`; the HTTP status is
derived from it by `_ERROR_CODE_STATUS_MAP` in `src/mkobi/utils/exceptions.py`. A deactivated
account is **not** a separate code — it is `AUTHENTICATION_FAILED`, and at `POST /auth/login` it is
indistinguishable from a wrong password because both share the detail `"Invalid credentials"`.

| Category | HTTP Status | Example Codes |
| --- | --- | --- |
| Authentication | `401` | `AUTHENTICATION_FAILED`, `INVALID_TOKEN`, `TOKEN_REVOKED` |
| Authorization | `403` | `PERMISSION_DENIED` (policy or invariant), `INSUFFICIENT_PERMISSIONS` (role prerequisite) |
| Not Found | `404` | `NOT_FOUND`, `USER_NOT_FOUND`, `DASHBOARD_NOT_FOUND` |
| Validation | `422` | `VALIDATION_ERROR`, `INVALID_EMAIL`, `INVALID_PASSWORD` |
| Rate Limit | `429` | `RATE_LIMIT_EXCEEDED` |
| Dependency Outage | `503` | `SERVICE_UNAVAILABLE` |
| Server Error | `500` | `INTERNAL_ERROR`, `PROCESSING_FAILED` |
| File Upload | `400`/`413`/`415` | `FILE_UPLOAD_ERROR`, `FILE_TOO_LARGE`, `INVALID_FILE_TYPE` |
| Conflict | `409` | `EMAIL_ALREADY_EXISTS`, `DUPLICATE_RESOURCE` |

`ACCESS_DENIED` remains a member of the `ErrorCode` enum for wire
compatibility only; after the refusal-code normalization **no route emits it**.
See [Error Format → Stable 403 Codes by Refusal Reason](error-format.md#stable-403-codes-by-refusal-reason).

---

## Cross-References

- [Authentication API](../01-auth/auth-api.md) — Auth endpoint security, rate limiting details
- [Access Control](access-control.md) — Dashboard-level permission enforcement model
- [Error Format](error-format.md) — RFC 9457 error response format and ErrorCode reference
- [Frontend Security](../07-frontend/frontend-security.md) — JWT handling, CORS, file upload security
- [Configuration](../06-backend/configuration.md) — Secrets management, environment variables
- [Processing API](../03-processing/processing-api.md) - Managed ingestion security constraints and processing modes
- [Client Error Reporting](client-error-reporting.md) — Frontend error logging endpoint for React Error Boundary and uncaught exceptions
