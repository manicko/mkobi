---
id: admin-api
domain: admin
tags:
  - user-management
  - registration-requests
  - processing-logs
  - admin-panel
  - roles
  - approval-flow
related:
  - auth-api
  - dashboards-api
  - processing-api
  - schema-access
  - security-overview
---

# Admin API

## Overview

The admin API provides endpoints for user management, registration request processing, and system monitoring. All admin endpoints require the `admin` role unless otherwise specified.

**Base path:** `/api/v1`

---

## User Management Endpoints

These endpoints allow admins to manage user accounts. Some endpoints are also accessible to non-admin users for self-management.

### 1. List All Users

Retrieve a list of all registered users. Admin only.

| Attribute      | Value                          |
| -------------- | ------------------------------ |
| **Method**     | `GET`                          |
| **Path**       | `/api/v1/users/`               |
| **Auth level** | Admin                          |

**Query parameters:**

| Parameter | Type | Default | Bounds | Description |
| --------- | ---- | ------- | ------ | ----------- |
| `skip`    | int  | `0`     | `>= 0` | Records to skip (offset). |
| `limit`   | int  | `100`   | `1..1000` | Maximum records returned. |

**Response** (`200 OK`):

```json
[
  {
    "id": "550e8400-e29b-41d4-a716-446655440000",
    "email": "admin@example.com",
    "role": "admin",
    "is_active": true,
    "force_password_change": false,
    "created_at": "2026-04-24T16:02:46+03:00"
  },
  {
    "id": "660e8400-e29b-41d4-a716-446655440001",
    "email": "editor@example.com",
    "role": "editor",
    "is_active": true,
    "force_password_change": false,
    "created_at": "2026-04-25T10:00:00+03:00"
  }
]
```

---

### 2. Get User Detail

Retrieve a single user by ID. Accessible to the user themselves or to admins.

| Attribute      | Value                          |
| -------------- | ------------------------------ |
| **Method**     | `GET`                          |
| **Path**       | `/api/v1/users/:id`            |
| **Auth level** | Self or Admin                  |

**Path parameters:**

| Parameter | Type   | Description        |
| --------- | ------ | ------------------ |
| `id`      | UUID   | User ID            |

**Response** (`200 OK`):

```json
{
  "id": "550e8400-e29b-41d4-a716-446655440000",
  "email": "admin@example.com",
  "role": "admin",
  "is_active": true,
  "force_password_change": false,
  "created_at": "2026-04-24T16:02:46+03:00"
}
```

**Error responses:**

| Status | Condition                    | Detail                       |
| ------ | ---------------------------- | ---------------------------- |
| `403`  | Caller is not self or admin  | Forbidden                    |
| `404`  | User not found               | `User not found`             |

---

### 3. Create User

Directly create a new user account with a specified role. Admin only. This endpoint accepts a JSON request body (Pydantic `UserCreateRequest`).

| Attribute      | Value                          |
| -------------- | ------------------------------ |
| **Method**     | `POST`                         |
| **Path**       | `/api/v1/users/`               |
| **Auth level** | Admin                          |

**Request body:**

```json
{
  "email": "newuser@example.com",
  "password": "initial_password123",
  "role": "editor"
}
```

**Response** (`201 Created`): User detail object.

**Error responses:**

| Status | Condition                    | Detail                       |
| ------ | ---------------------------- | ---------------------------- |
| `403`  | Caller is not admin          | Forbidden                    |
| `422`  | Duplicate email              | Validation error             |
| `422`  | Invalid role value           | Validation error             |

---

### 4. Update User Role (deprecated route)

Change the role of an existing user. Admin only. This is the deprecated route;
use [Admin: Update User Role](#9-admin-update-user-role) instead. It accepts a
JSON request body (Pydantic `UserUpdateRequest`).

| Attribute      | Value                          |
| -------------- | ------------------------------ |
| **Method**     | `PUT` (deprecated)             |
| **Path**       | `/api/v1/users/{user_id}`      |
| **Auth level** | Admin                          |

**Path parameters:**

| Parameter  | Type   | Description        |
| ---------- | ------ | ------------------ |
| `user_id`  | UUID   | User ID            |

**Request body:**

```json
{
  "role": "editor"
}
```

**Response** (`200 OK`): Updated user detail object.

**Error responses:**

| Status | Condition                    | Detail                       |
| ------ | ---------------------------- | ---------------------------- |
| `403`  | Caller is not admin          | `Admin access required` (`INSUFFICIENT_PERMISSIONS`) |
| `404`  | User not found               | `User not found` (`USER_NOT_FOUND`) |
| `403`  | Demoting the last active admin | `Cannot remove the last active administrator while users remain. Assign another active administrator first.` (`PERMISSION_DENIED`) |
| `422`  | Invalid role value           | `Request validation failed` plus an `errors[]` entry (`VALIDATION_ERROR`) |
| `503`  | Administrator lock contended | `User management is temporarily unavailable. Try again shortly.` (`SERVICE_UNAVAILABLE`) |

**Valid roles:** `admin`, `editor`, `viewer` (defined by `UserRole` StrEnum)

> The last-active-admin refusal is a typed `PERMISSION_DENIED` shared with
> `PATCH /api/v1/admin/users/{user_id}/role`. An invalid role is rejected by
> request validation before the handler runs, so the `422` carries the boundary
> detail `Request validation failed` and an `errors[]` array; the route's own
> `VALIDATION_ERROR` mapping still covers other service validation failures. A
> contended administrator lock answers the bounded `503`.

---

### 5. Delete User

Delete a user account. Admin only.

| Attribute      | Value                          |
| -------------- | ------------------------------ |
| **Method**     | `DELETE`                       |
| **Path**       | `/api/v1/users/:id`            |
| **Auth level** | Admin                          |

**Path parameters:**

| Parameter | Type   | Description        |
| --------- | ------ | ------------------ |
| `id`      | UUID   | User ID            |

**Response** (`204 No Content`)

**Error responses:**

| Status | Condition                    | Detail                       |
| ------ | ---------------------------- | ---------------------------- |
| `403`  | Caller is not admin          | `Admin access required` (`INSUFFICIENT_PERMISSIONS`) |
| `404`  | User not found               | `User not found` (`USER_NOT_FOUND`) |
| `403`  | Deleting the last active admin | `Cannot remove the last active administrator while users remain. Assign another active administrator first.` (`PERMISSION_DENIED`) |
| `503`  | Administrator lock contended | `User management is temporarily unavailable. Try again shortly.` (`SERVICE_UNAVAILABLE`) |

> Deleting a user is refused when the deletion would **create** zero active
> administrators while user records remain. The deletion path takes the
> administrator-population **transaction advisory lock** (not
> `SELECT ... FOR UPDATE`; `UserRepository.get_admins_for_update` no longer
> exists) and evaluates the post-transition active-administrator set, so a
> concurrent demotion, deactivation or deletion cannot interleave between the
> guard and the write. `UserService` raises a typed `PERMISSION_DENIED` refusal;
> the route no longer translates a generic `ValueError`. A self-delete is allowed
> **unless** it would leave no active administrator, and deleting the final user
> may leave the installation empty. A lock wait that exceeds
> `DATABASE__LOCK_TIMEOUT_MS` (SQLSTATE `55P03`) answers the retryable `503`
> after rollback. The same typed refusal is shared by the deprecated
> `DELETE /api/v1/users/:id` and `DELETE /api/v1/users/me` routes.

---

### 6. Reset User Password (Admin)

Admin-triggered password reset. Generates a temporary password for the target user and sets `force_password_change=True`, requiring the user to change their password on next login.

| Attribute      | Value                                              |
| -------------- | -------------------------------------------------- |
| **Method**     | `POST`                                             |
| **Path**       | `/api/v1/admin/users/{user_id}/reset-password`     |
| **Auth level** | Admin                                              |

**Path parameters:**

| Parameter  | Type   | Description        |
| ---------- | ------ | ------------------ |
| `user_id`  | UUID   | Target user ID     |

**Response** (`200 OK`):

```json
{
  "message": "Password reset successfully",
  "user_id": "880e8400-e29b-41d4-a716-446655440003",
  "retrieval_token": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
  "credential_stored": true
}
```

**Error responses:**

| Status | Condition                        | Detail                                    |
| ------ | -------------------------------- | ----------------------------------------- |
| `422`  | Admin attempts self-reset        | `Admin cannot reset own password` (`VALIDATION_ERROR`) |
| `404`  | User not found                   | `User not found` (`USER_NOT_FOUND`)      |
| `503`  | Revocation store unreachable after the reset committed | `Password was reset successfully, but revoking the user's sessions failed because the token revocation store is unavailable; a second reset is required.` (`SERVICE_UNAVAILABLE`) |
| `500`  | Unexpected server error          | `Error resetting user password` (`INTERNAL_ERROR`) |

**Side effects:**
- Generates a 16-character cryptographically secure temporary password (letters + digits, at least one of each)
- Stores the bcrypt hash of the temporary password in the `users` table
- Sets `force_password_change=True` on the target user
- Holds the **plaintext** temporary password in the issuing process's bounded in-memory holder and publishes only an opaque locator in Redis under the `retrieval_token`
- Returns `retrieval_token` (UUID) in the response instead of `temp_password`
- Returns `credential_stored`: `false` when the holder was full, the locator publication failed, or no store was wired, in which case the returned `retrieval_token` is **not** a working handle and a second reset is required; the status stays `200` because the password change itself is committed and durable
- **Revokes the target user's existing tokens.** Once the new password is committed every credential
  the target holds is stale, so a timestamped user-level marker is written **after** the commit —
  the same ordering, and the same non-transactional-write caveat, as
  `PATCH /admin/users/{id}/active`. A token issued before the reset is refused; the target logs in
  again with the new credential and works immediately. A Redis fault at this step is **guarded
  separately**, exactly as it is on the deactivation path: the endpoint answers `503
  SERVICE_UNAVAILABLE` with the distinct detail `Password was reset successfully, but revoking the
  user's sessions failed because the token revocation store is unavailable; a second reset is
  required.` rather than falling into the blanket handler, so the operator is told the reset landed
  and must be repeated. This is **orthogonal** to `credential_stored`:
  the reset landed either way, even when the temporary-password handoff did not. See
  [Authentication API → Change Password](../01-auth/auth-api.md#8-change-password).

> **Security:** The temporary password is **never returned in the response**. Instead, a `retrieval_token` is returned. The admin retrieves the password via `POST /api/v1/admin/temp-passwords` with the handle in the body when needed. This ensures the plaintext password never appears in API response logs, and the handle stays out of the application access log. The plaintext lives only in the issuing process's bounded memory; Redis holds an opaque locator with the configured TTL (default: 24h, configurable via `TEMP_PASSWORD_TTL_SECONDS`), and the handle is single-use. That TTL is the **only** expiry — a token issued here has no revocation path — and process exit invalidates outstanding handles earlier, so the window is accepted as written in [Retrieve Temporary Password](#14-retrieve-temporary-password).

---

### 7. Delete Own Account (Self-Deletion)

Any authenticated user, including an administrator, may delete their own account.

| Attribute      | Value                          |
| -------------- | ------------------------------ |
| **Method**     | `DELETE`                       |
| **Path**       | `/api/v1/users/me`             |
| **Auth level** | Any authenticated user (including administrators) |

**Response** (`204 No Content`)

**Error responses:**

| Status | Condition                    | Detail                       |
| ------ | ---------------------------- | ---------------------------- |
| `404`  | User not found               | `User not found` (`USER_NOT_FOUND`) |
| `403`  | Removing the last active admin | `Cannot remove the last active administrator while users remain. Assign another active administrator first.` (`PERMISSION_DENIED`) |
| `503`  | Administrator lock contended | `User management is temporarily unavailable. Try again shortly.` (`SERVICE_UNAVAILABLE`) |

> Self-deletion is not forbidden by role. It is subject to the same
> last-active-administrator invariant as the administrative delete routes: an
> administrator may self-delete unless the removal would leave zero active
> administrators while other user records remain, and that refusal is typed
> `PERMISSION_DENIED`.

---

## Admin-Only Endpoints

These endpoints are exclusively available under the `/api/v1/admin` path and require the `admin` role.

### 8. Admin: List Users

Admin-specific user listing (alternative to `/api/v1/users/`).

| Attribute      | Value                          |
| -------------- | ------------------------------ |
| **Method**     | `GET`                          |
| **Path**       | `/api/v1/admin/users`          |
| **Auth level** | Admin                          |

**Query parameters:** Same as [List All Users](#1-list-all-users) — `skip` (default `0`, `>= 0`) and `limit` (default `100`, `1..1000`).

**Response** (`200 OK`): Same format as [List All Users](#1-list-all-users).

---

### 9. Admin: Update User Role

Admin-specific role update (alternative to the deprecated `PUT /api/v1/users/:id`).

| Attribute      | Value                          |
| -------------- | ------------------------------ |
| **Method**     | `PATCH`                        |
| **Path**       | `/api/v1/admin/users/:id/role` |
| **Auth level** | Admin                          |

**Request body:**

```json
{
  "role": "viewer"
}
```

**Response** (`200 OK`): Updated user detail object.

**Error responses:**

| Status | Condition                    | Detail                       |
| ------ | ---------------------------- | ---------------------------- |
| `403`  | Caller is not admin          | `Admin access required` (`INSUFFICIENT_PERMISSIONS`) |
| `404`  | User not found               | `User not found` (`USER_NOT_FOUND`) |
| `403`  | Demoting the last active admin | `Cannot remove the last active administrator while users remain. Assign another active administrator first.` (`PERMISSION_DENIED`) |
| `422`  | Invalid role value           | `Request validation failed` plus an `errors[]` entry (`VALIDATION_ERROR`) |
| `503`  | Administrator lock contended | `User management is temporarily unavailable. Try again shortly.` (`SERVICE_UNAVAILABLE`) |

> The last-active-admin refusal is a typed `PERMISSION_DENIED` raised by
> `UserService`; the same refusal and the same bounded `503` apply on the
> deprecated route. An invalid role is rejected by request validation before the
> handler runs, so the `422` carries the boundary detail `Request validation
> failed`; the route's own `VALIDATION_ERROR` mapping still covers other service
> validation failures.

---

### 10. Admin: Delete User

Admin-specific user deletion (alternative to the deprecated `DELETE /api/v1/users/:id`). Shares the same typed last-active-admin refusal as [Delete User](#5-delete-user).

| Attribute      | Value                          |
| -------------- | ------------------------------ |
| **Method**     | `DELETE`                       |
| **Path**       | `/api/v1/admin/users/:id`      |
| **Auth level** | Admin                          |

**Response** (`204 No Content`)

**Error responses:**

| Status | Condition                    | Detail                       |
| ------ | ---------------------------- | ---------------------------- |
| `403`  | Caller is not admin          | `Admin access required` (`INSUFFICIENT_PERMISSIONS`) |
| `404`  | User not found               | `User not found` (`USER_NOT_FOUND`) |
| `403`  | Deleting the last active admin | `Cannot remove the last active administrator while users remain. Assign another active administrator first.` (`PERMISSION_DENIED`) |
| `503`  | Administrator lock contended | `User management is temporarily unavailable. Try again shortly.` (`SERVICE_UNAVAILABLE`) |

---

### 11. List Registration Requests

Retrieve all registration requests, optionally filtered by status.

| Attribute      | Value                          |
| -------------- | ------------------------------ |
| **Method**     | `GET`                          |
| **Path**       | `/api/v1/admin/registration-requests` |
| **Auth level** | Admin                          |

**Query parameters:**

| Parameter | Type   | Required | Description                                |
| --------- | ------ | -------- | ------------------------------------------ |
| `status`  | string | No       | Filter by status: `pending`, `approved`, `rejected` |
| `skip`    | int    | No       | Records to skip (offset), `>= 0`. Default `0`. |
| `limit`   | int    | No       | Maximum records returned, `1..1000`. Default `100`. |

**Response** (`200 OK`):

```json
[
  {
    "id": "770e8400-e29b-41d4-a716-446655440002",
    "email": "applicant@example.com",
    "status": "pending",
    "requested_by_ip": "192.168.1.1",
    "reviewed_by": null,
    "reviewed_at": null,
    "created_at": "2026-05-18T10:00:00Z"
  }
]
```

---

### 12. Approve Registration Request

Approve a pending registration request. Creates a new user account with a randomly generated temporary password.

| Attribute      | Value                          |
| -------------- | ------------------------------ |
| **Method**     | `POST`                         |
| **Path**       | `/api/v1/admin/registration-requests/:id/approve` |
| **Auth level** | Admin                          |

**Path parameters:**

| Parameter | Type   | Description              |
| --------- | ------ | ------------------------ |
| `id`      | UUID   | Registration request ID  |

**Response** (`200 OK`):

```json
{
  "message": "Registration approved",
  "user_id": "880e8400-e29b-41d4-a716-446655440003",
  "retrieval_token": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
  "credential_stored": true
}
```

**Error responses:**

| Status | Condition                    | Detail                       |
| ------ | ---------------------------- | ---------------------------- |
| `403`  | Caller is not admin          | Forbidden                    |
| `404`  | Request not found            | `Registration request not found` |
| `409`  | Request already processed    | `Request already <status>` (`DUPLICATE_RESOURCE`), where `<status>` is the request's current status — for example `Request already approved` |

**Side effects:**
- Creates a new user in the `users` table with the email from the request
- Sets the user's password to a cryptographically random temporary password
- Sets `force_password_change=True` on the new user
- Updates the `registration_requests` record: status → `approved`, `reviewed_by` → admin user ID, `reviewed_at` → current timestamp
- **Commits**, and only then hands the plaintext temporary password to the issuer-local holder and publishes the opaque Redis locator under the `retrieval_token`
- The response also carries `credential_stored`, which is `false` when the holder was full, the locator publication faulted, or no store was wired. The returned `retrieval_token` is then **not** a working handle. Recover with a **new admin reset** for the returned `user_id` — `POST /api/v1/admin/users/{user_id}/reset-password` — which issues a fresh handle. The approval cannot be repeated: the request is already `approved`, so a second call answers `409` (`Request already approved`).

The same `409` covers a request that exists but is not `pending`, and a request that disappeared
between the existence check and the service call; the detail interpolates the status the route
actually read, so the client is told which state it found.

The first four steps happen inside a single transaction owned by
`AuthService.approve_registration_request`; the route does not open, commit or
roll back a transaction itself. The user row is created with the nested commit
suppressed (`create_user(..., commit=False)`), so the whole three-row write
commits **exactly once**, at the service's single commit, immediately before the
temporary password is handed to the holder and its locator published. See
[Registration Approval Flow](#registration-approval-flow)
for why the credential hand-off is deliberately last.

> **Security Note:** The `retrieval_token` (UUID) is returned instead of a plaintext `temp_password`. The admin retrieves the actual password via `POST /api/v1/admin/temp-passwords` with the handle in the body when needed. This ensures the plaintext password never appears in API response logs, and the handle stays out of the application access log. The plaintext is held only in the issuing process's memory; Redis holds an opaque locator with the configured TTL (default: 24h), and the handle is single-use.
>
> **Accepted risk — the TTL is the only expiry.** A retrieval token minted by this
> endpoint has **no revocation path**. `TempPasswordStore` exposes no `revoke`,
> `delete` or `invalidate`, and none of these events ends the credential's life:
> deleting the user it was issued for, rejecting or cancelling the registration request,
> or changing that user's password through any other path. The only two endings are
> collection (which consumes it, single-use) and the configured
> `TEMP_PASSWORD_TTL_SECONDS` — default **86400 s / 24 hours**, bound at store
> construction and applied to every write. A token issued here and never collected
> therefore stays retrievable by an administrator for that window, and **nothing reports
> it absent until the window closes** — including the caller, which is still told a
> credential exists.
>
> This is a **deliberate, documented risk acceptance**, not an oversight: the retrieval
> token is minted with `uuid4()` *after* this transaction commits and
> `RegistrationRequest` persists no token, so a revocation method could only be added by
> persisting the token — which would leave a committed request with no revocable handle
> at all. The full statement is in `src/mkobi/core/temp_password_store.py`; the windows
> are pinned by `tests/core/test_temp_password_store.py`.

---

### 13. Reject Registration Request

Reject a pending registration request.

| Attribute      | Value                          |
| -------------- | ------------------------------ |
| **Method**     | `POST`                         |
| **Path**       | `/api/v1/admin/registration-requests/:id/reject` |
| **Auth level** | Admin                          |

**Path parameters:**

| Parameter | Type   | Description              |
| --------- | ------ | ------------------------ |
| `id`      | UUID   | Registration request ID  |

**Response** (`200 OK`):

```json
{
  "message": "Registration rejected"
}
```

**Error responses:**

| Status | Condition                    | Detail                       |
| ------ | ---------------------------- | ---------------------------- |
| `403`  | Caller is not admin          | Forbidden                    |
| `404`  | Request not found            | `Registration request not found` |
| `409`  | Request already processed    | `Request already <status>` (`DUPLICATE_RESOURCE`) |

**Side effects:**
- Updates the `registration_requests` record: status → `rejected`, `reviewed_by` → admin user ID, `reviewed_at` → current timestamp

---

### 14. Retrieve Temporary Password

Retrieve a one-time temporary password by its retrieval token. Admin only. The Redis locator is claimed atomically with `GETDEL` and the local credential removed, so the handle is single-use. This is the **only** retrieval operation: the handle is accepted in the request body and never in the request line.

| Attribute      | Value                                              |
| -------------- | -------------------------------------------------- |
| **Method**     | `POST`                                             |
| **Path**       | `/api/v1/admin/temp-passwords`                     |
| **Auth level** | Admin                                              |

**Request body:**

```json
{
  "retrieval_token": "a1b2c3d4-e5f6-7890-abcd-ef1234567890"
}
```

**Response** (`200 OK`):

```json
{
  "temp_password": "xK9mP2nQ5rT8vW1y"
}
```

**Error responses:**

| Status | Condition                                | Detail                                        |
| ------ | ---------------------------------------- | --------------------------------------------- |
| `403`  | Caller is not admin                       | Forbidden (`INSUFFICIENT_PERMISSIONS`)        |
| `404`  | Handle absent, expired, already claimed, or minted by a previous process | `Temporary password not found or already retrieved` (`NOT_FOUND`) |
| `503`  | Temporary-password store unreachable     | Temporary password store is temporarily unavailable (`SERVICE_UNAVAILABLE`) |

An expired, already-claimed, never-existed and previous-process handle are
indistinguishable by design and all answer `404`; a **store fault is not one of
them** and answers `503`, so a retry loop against a `404` is never mistaken for
an outage.

**Accepted risk — no revocation path.** Collecting the credential is the only way to end
it early. `TempPasswordStore` exposes no revocation method at all, so **user deletion,
request rejection and a password change do not remove a live handle**; the configured TTL
(default `86400` s / 24 h) is its **sole** time-based expiry. Process exit invalidates
outstanding handles sooner, because the plaintext dies with the issuing process. A
handle that is issued and never collected therefore remains claimable by an admin until
that window elapses or the process restarts, and no
caller is told it is gone in the meantime. This is an accepted risk, recorded in full in
`src/mkobi/core/temp_password_store.py` and pinned by
`tests/core/test_temp_password_store.py::test_store_exposes_no_revocation_method` — which
also fails if a future revocation surface appears without a deliberate review. See
[Approve Registration Request](#12-approve-registration-request) for the same statement at
the point the token is minted.

#### 14a. Legacy Retrieve Temporary Password (Retired)

> **Retired.** The credential-bearing `GET /api/v1/admin/temp-passwords/{retrieval_token}`
> operation was removed together with its published OpenAPI entry: no method is served
> at that path, so a replay answers `404`. Use `POST /api/v1/admin/temp-passwords`
> above, which carries the handle in the request body.

The path parameter, the `200 OK` response and the `403` / `404` / `503` behaviour that
the retired operation published belong to operation 14 alone. The single caller in the
SPA (`frontend/src/features/admin/api/adminApi.ts`) calls the POST with a body and never
issued a GET, so no client migration is outstanding.

The application access-log filter (`core/logging_config.py`:
`redact_credential_paths`, `CredentialPathRedactionFilter`) and the edge proxy's
`map $uri $loggable_uri` in `docker/nginx/nginx.conf.template` are **retained as defence
in depth**. Neither has a producing route any more; both keep a handle out of the
respective log if the retired path is ever requested again. The edge is no longer an open
hand-over: the template declares `log_format mkobi_redacted` and
`access_log /dev/stdout mkobi_redacted`, so the edge access log records
`$loggable_uri` and never `$request_uri`.

**Side effects (operation 14):**
- The Redis locator is **claimed atomically** with `GETDEL`, then the matching local holder entry is removed (single-use)
- Subsequent requests with the same token, an expired token, or a handle minted by a previous process return `404`
- Neither the plaintext password nor any fragment of the handle is logged. The retrieval path logs only the administrator identifier and an outcome token (`retrieved`, `not_found_or_retrieved`, `store_unavailable`); the issuance paths log the affected user and administrator identifiers.

> **Security:** This is the **only** API operation that returns the plaintext `temp_password`. It requires admin authentication. The password is accessible only once - after retrieval, the locator is consumed and the local entry removed. Handles expire after `TEMP_PASSWORD_TTL_SECONDS` (default: 24h) if never retrieved, and process exit invalidates them sooner. If the store is unreachable the operation answers `503`, not `404`; the store claims the locator in one atomic Redis `GETDEL`.

---

### 15. List Processing Logs

Retrieve processing logs with filtering and pagination. Admin only.

| Attribute      | Value                          |
| -------------- | ------------------------------ |
| **Method**     | `GET`                          |
| **Path**       | `/api/v1/admin/logs/`          |
| **Auth level** | Admin                          |

**Query parameters:**

| Parameter      | Type      | Required | Description                                |
| -------------- | --------- | -------- | ------------------------------------------ |
| `status_filter`       | string    | No       | Filter by status: `started`, `queued`, `uploaded`, `processing`, `completed`, `failed` |
| `dashboard_id` | UUID      | No       | Filter by dashboard                        |
| `date_from`    | datetime  | No       | Filter logs with started_at >= this date    |
| `date_to`      | datetime  | No       | Filter logs with started_at <= this date    |
| `skip`         | integer   | No       | Number of records to skip (default: 0)     |
| `limit`        | integer   | No       | Maximum records to return (default: 100)  |

`status_filter` is typed as `ProcessingStatus`, whose members are exactly the six
values listed above. **`success` is not a member** — the retired database value was
removed by a landed migration — so `?status_filter=success` is a `422`, not an empty
result set. The success state is named `completed`. Any other value is likewise a `422`.
`queued` is the acceptance state written by the admission path (an accepted upload
awaiting worker pickup); `uploaded` is a retained legacy state not written by new
admissions.

> **Note:** the `description` string on the query parameter in
> `api/routes/processing_logs.py` lists the same six values as the table above, so
> the published description and the enforced vocabulary agree. The
> `ProcessingStatus` enum and the database both enforce the set.

**Response** (`200 OK`):

```json
[
  {
    "id": "990e8400-e29b-41d4-a716-446655440004",
    "dashboard_id": "550e8400-e29b-41d4-a716-446655440000",
    "status": "completed",
    "message": "Processing completed successfully: 15000 rows processed",
    "started_at": "2026-05-18T12:00:00Z",
    "finished_at": "2026-05-18T12:01:30Z"
  }
]
```

`message` on a completed run is the completion sentence, with any validation warnings
summarised after an explicit separator under the column's length cap.

---

### 15. Get Single Processing Log

Retrieve a single processing log entry by ID. Admin only.

| Attribute      | Value                          |
| -------------- | ------------------------------ |
| **Method**     | `GET`                          |
| **Path**       | `/api/v1/admin/logs/:log_id`   |
| **Auth level** | Admin                          |

**Path parameters:**

| Parameter | Type   | Description        |
| --------- | ------ | ------------------ |
| `log_id`  | UUID   | Processing log ID  |

**Response** (`200 OK`): Single processing log object.

---

## Registration Approval Flow

The registration approval flow is a multi-step process that bridges the authentication system and the admin panel.

```
Browser (User)        FastAPI              Database
  │                     │                     │
  │  POST /auth/        │                     │
  │  register-request   │                     │
  │  { email }          │                     │
  │────────────────────►│                     │
  │                     │  INSERT             │
  │                     │  registration_      │
  │                     │  requests           │
  │                     │────────────────────►│
  │                     │  (status=pending)   │
  │                     │◄────────────────────│
  │  201 Created        │                     │
  │  { message, id }    │                     │
  │◄────────────────────│                     │
  │                     │                     │
  │  ... Admin reviews request in panel ...   │
  │                     │                     │
  │  Browser (Admin)    │                     │
  │  POST /admin/       │                     │
  │  registration-      │                     │
  │  requests/:id/      │                     │
  │  approve            │                     │
  │────────────────────►│                     │
  │                     │                     │
  │                     │  Generate temp      │
  │                     │  password           │
  │                     │  (secrets.choice)   │
  │                     │                     │
  │                     │  INSERT users       │
  │                     │────────────────────►│
  │                     │  (bcrypt hash of    │
  │                     │   temp_password,    │
  │                     │   force_password_   │
  │                     │   change=TRUE)      │
  │                     │◄────────────────────│
  │                     │                     │
  │                     │  UPDATE             │
  │                     │  registration_      │
  │                     │  requests           │
  │                     │────────────────────►│
  │                     │  (status=approved,  │
  │                     │   reviewed_by,      │
  │                     │   reviewed_at)      │
  │                     │◄────────────────────│
  │                     │                     │
  │                     │  COMMIT             │
  │                     │────────────────────►│
  │                     │◄────────────────────│
  │                     │                     │
  │                     │  Hold plaintext in  │
  │                     │  issuer memory;     │
  │                     │  SET temp_pwd_      │
  │                     │  locator:{token}    │
  │                     │  = opaque marker    │
  │                     │  — AFTER the commit,│
  │                     │    non-transactional│
  │                     │                     │
  │  200 OK             │                     │
  │  { message,         │                     │
  │    user_id,         │                     │
  │    retrieval_token, │                     │
  │    credential_      │                     │
  │    stored }         │                     │
  │◄────────────────────│                     │
  │                     │                     │
  │  Admin retrieves    │                     │
  │  temp_password via  │                     │
  │  POST /admin/temp-  │                     │
  │  passwords          │                     │
  │  (handle in body)   │                     │
  │  and communicates   │                     │
  │  it to new user     │                     │
```

### Approval Sequence and Transaction Ownership

The route is transport only. `AuthService.approve_registration_request` owns the
sequence and, with it, the transaction:

```
generate temp password  (service-private helper)
      ↓
create user             ┐
set force_password_change│  one transaction,
update request status   ┘  opened and committed by the service
      ↓
COMMIT  (exactly once — the create is called with commit suppressed)
      ↓
hold credential locally + publish opaque locator   ← deliberately after the commit
      ↓
return { message, user_id, retrieval_token, credential_stored }
```

The ordering is the point. Redis is not transactional, so a locator published
before the commit becomes durable independently of the database. The old
sequence wrote the plaintext in the middle of the transaction: a failure at the
status update or at the commit rolled the database back but not Redis, leaving a
live `retrieval_token` that unlocked a credential for a user that did not exist,
for the full TTL. Writing after the commit inverts the failure mode — a store
failure now leaves a real, committed user whose temporary password is not yet
retrievable. That state is visible to an admin and recoverable; the old one was
neither.

**Exactly one commit.** The sequence above commits once, not twice. The user row
is created with the commit suppressed — `approve_registration_request` calls
`create_user(..., commit=False)`, which forwards the flag to `register_user` —
so `register_user`'s own commit does not fire on this path. The service's single
`await db.commit()` therefore makes the user, the `force_password_change` flag
and the request status durable together, and a fault at or before it leaves
nothing committed: no users row and no status change. Callers that do not pass
the flag — `POST /auth/register` and every direct `register_user` call — keep the
`commit=True` default and commit for themselves.

`TempPasswordStore.store` still fails open and never raises: it catches every
exception and returns. It **reports** whether the hand-off completed: `true` when
the credential entered the issuer-local holder and the opaque locator was
published, `false` when the holder was full or the publication faulted.
`AuthService` propagates that verdict twice — as `credential_stored` in the
response body and as an `ERROR` log naming both the affected user and the
administrator. The user is never rolled back, because a post-commit failure must
not undo a committed account; a read of the same store does the opposite and
raises, because there is nothing to protect there.

The status code and every error code are unchanged by this move (still `200`).
The body gains one key, `credential_stored`, which says whether the plaintext
temporary password was actually held for the returned `retrieval_token`.
It is `false` whenever the holder was full, the locator publication faulted
**or** no store was wired. A `false` value means the token is **not** a working handle — the account
exists with a new password nobody can read. The only recovery is a **new admin
reset** for the returned `user_id`
(`POST /api/v1/admin/users/{user_id}/reset-password`), which issues a fresh
handle; the same approval cannot be re-run, because the request is already
`approved` and a second call answers `409`.

**`credential_stored` reports; it does not prevent.** The endpoint still returns a
`retrieval_token` on a `false`, so an administrator can hold a handle for a
credential that was never stored. Nothing consumes `credential_stored`
automatically: reading it is the admin's responsibility, and the failure mode it
describes — an account whose password nobody can read — is recoverable only
because a second reset is possible. That is the accepted cost of failing open
after a commit, and it is recorded rather than hidden.
Other admin routes still commit in the transport layer; that inconsistency is
recorded, not resolved here.

`AuthService.reset_password_admin` — behind
`POST /api/v1/admin/users/{user_id}/reset-password` — was reordered the same way.

### Temporary Password Generation

When a registration request is approved, `AuthService` generates a cryptographically secure 16-character temporary password (letters + digits, at least one of each) using its own private `_generate_temp_password()` helper. Generation is internal to the service: the route neither calls the helper nor handles the plaintext password. This password:

- Is generated using `secrets.choice(string.ascii_letters + string.digits)` with up to 3 attempts to produce a password passing Pydantic validation
- Is **not** returned in plaintext by the approval response; that response carries a `retrieval_token` plus `credential_stored`, and the password is fetched separately from `POST /api/v1/admin/temp-passwords` with the handle in the request body
- Is stored as a bcrypt hash in the `users` table (never in plaintext)
- The user's `force_password_change` flag is set to `True`, requiring a password change on first login
- Must be communicated to the new user by the admin through an available channel
- Should be changed by the user upon first login (enforced by the frontend redirect to `/profile/change-password?force=true`)

---

## Admin Panel UI Pages

The admin panel is accessible at the `/admin` route and provides the following sections:

### User Management (`/admin`)

Displays a table of all users with the ability to change roles, reset passwords, and delete users.

**Key operations:**
- View all users (email, role, active status, creation date)
- Change user role via dropdown (calls `PATCH /api/v1/admin/users/:id/role`)
- Reset user password (calls `POST /api/v1/admin/users/:id/reset-password`) — generates a temporary password, sets `force_password_change=True`, shows result in `ResetPasswordResultDialog` with copy-to-clipboard
- Delete a user (calls `DELETE /api/v1/admin/users/:id`)

**Related API endpoints:**
- `GET /api/v1/admin/users` — List all users
- `PATCH /api/v1/admin/users/:id/role` — Update role (body: `{"role": "editor"}`)
- `POST /api/v1/admin/users/:id/reset-password` — Reset password (returns `{ message, user_id, retrieval_token, credential_stored }`)
- `DELETE /api/v1/admin/users/:id` — Delete user

### Registration Requests (`/admin`)

Displays pending registration requests with approve/reject actions.

**Key operations:**
- View pending requests (email, IP, date submitted)
- Approve a request (calls `POST /api/v1/admin/registration-requests/:id/approve`)
- Reject a request (calls `POST /api/v1/admin/registration-requests/:id/reject`)
- View approved/rejected requests (filtered by status)

**Related API endpoints:**
- `GET /api/v1/admin/registration-requests` — List requests
- `POST /api/v1/admin/registration-requests/:id/approve` — Approve (returns `{ message, user_id, retrieval_token, credential_stored }`)
- `POST /api/v1/admin/registration-requests/:id/reject` — Reject
- `POST /api/v1/admin/temp-passwords` — Retrieve temporary password (admin only, one-time; handle in body)
- `GET /api/v1/admin/temp-passwords/{retrieval_token}` — Retired (task 287): no method is served at this path; the handle is accepted only in the POST body

### Dashboard Management (`/admin`)

Provides CRUD operations for dashboards, layouts, graphs, and filters.

**Related documentation:** [Dashboards API](../02-dashboards/dashboards-api.md)

### Log Viewer (`/admin`)

Displays processing logs with filtering and pagination.

**Key operations:**
- View processing logs (status, dashboard, timestamps)
- Filter by status (`started`, `uploaded`, `processing`, `completed`, `failed`)
- Filter by dashboard
- Filter by date range (`date_from`, `date_to`)
- Paginated navigation

**Related API endpoints:**
- `GET /api/v1/admin/logs/` — List logs with filters (supports `status_filter`, `dashboard_id`, `date_from`, `date_to`, `skip`, `limit`)
- `GET /api/v1/admin/logs/:log_id` — Get single log entry

### Dashboard Access Management (`/admin`)

Provides endpoints for managing user access to dashboards.

**Related API endpoints:**
- `POST /api/v1/dashboards/{id}/access` — Grant access
- `GET /api/v1/dashboards/{id}/access` — List access records
- `DELETE /api/v1/dashboards/{id}/access/{user_id}` — Revoke access

### Dashboard-Filter Binding (`/admin`)

Provides endpoints for binding filters to dashboards.

**Related API endpoints:**
- `POST /api/v1/dashboards/{id}/filters?filter_id=:id` — Bind filter
- `DELETE /api/v1/dashboards/{id}/filters/{filter_id}` — Unbind filter
- `GET /api/v1/dashboards/{id}/filters` — List bound filters

---

## Role & Permission Summary

| Role       | User CRUD | Registration Mgmt | Processing Logs | Dashboard CRUD |
| ---------- | --------- | ----------------- | --------------- | -------------- |
| `admin`    | Full      | Full              | Full            | Full           |
| `editor`   | None      | None              | None            | None           |
| `viewer`   | None      | None              | None            | None           |

All admin API endpoints enforce role-based access control. Requests without the
`admin` role receive a `403 Forbidden` with `INSUFFICIENT_PERMISSIONS`; a
last-active-administrator refusal is `403 PERMISSION_DENIED`; and a contended
administrator lock is a bounded `503 SERVICE_UNAVAILABLE`. The current `/admin`
routes and their deprecated `/users` counterparts share the same typed service
refusal and the same wire codes.

That is the two-class split the whole API uses. `INSUFFICIENT_PERMISSIONS` is a
**role prerequisite**: the caller's global role does not meet the route minimum,
and it is produced by `require_admin_role` / `require_editor_role`. `PERMISSION_DENIED`
is a **policy or business denial**: a resource-level decision or an invariant
refused the transition. Every route in this document keeps the prerequisite code
on the role branch, because the ruling that moved the three layout writes into
the policy code (register row `DP-12-C`) is scoped to the layout surface; see
[Access Control](../08-security/access-control.md) for its wording. No admin
route's code changed with that correction.

---

## Cross-References

- [Authentication API](../01-auth/auth-api.md) — JWT auth, registration request submission, password change
- [Dashboards API](../02-dashboards/dashboards-api.md) — Dashboard and graph CRUD
- [Processing API](../03-processing/processing-api.md) — Processing logs, upload, and data endpoints
- [Database Schema](../09-database/schema-core.md) — `users`, `registration_requests`, `processing_logs` table definitions
- [Security Overview](../08-security/) — Rate limiting, credential enforcement, CORS
- [Access Control](../08-security/access-control.md) — Role-based access control and enforcement points
- [Database Enums](../09-database/enums.md) — `UserRole`, `RegistrationStatus` StrEnum definitions
