---
id: error-format
domain: security
tags:
  - error-handling
  - rfc-9457
  - api-errors
  - exception-handling
related:
  - security-overview
  - access-control
  - auth-api
  - frontend-security
  - error-handling-guide
---

# Error Format

## Overview

All API error responses follow the RFC 9457 Problem Details for HTTP APIs format,
served with the `application/problem+json` media type, with extensions. This provides
a consistent, machine-readable structure that enables programmatic error handling on
the frontend while delivering human-readable messages for debugging.

RFC 9457 obsoletes RFC 7807; this project's contract is RFC 9457. The page keeps its
stable `error-format` id because it is the canonical reference the rest of the
documentation links to.

## RFC 9457 Compliance

The system implements [RFC 9457 Problem Details for HTTP APIs](https://datatracker.ietf.org/doc/html/rfc9457)
with the following standard fields plus extensions. All error responses are served with
the `application/problem+json` media type. The generated OpenAPI document declares the
same media type for every 4xx/5xx response (including auto-generated 422s) via
`install_problem_json_openapi(app)` in `src/mkobi/utils/exceptions.py`, while the
response body schema remains a `$ref` to the shared `ErrorResponse` model.

### Standard Fields

| Field | Type | Description |
| --- | --- | --- |
| `type` | string | URI reference identifying the problem type; the project emits `https://api.mkobi.com/errors/<code>` |
| `title` | string | Short human-readable summary |
| `status` | integer | HTTP status code |
| `detail` | string | Developer-facing message (English) |

### Extended Fields

| Field | Type | Description |
| --- | --- | --- |
| `code` | ErrorCode | Machine-readable error code enum value |
| `details` | object | Optional structured context (field names, column names, etc.) |
| `errors` | array | Field-level validation errors (validation responses only) |

## Error Response Examples

### 401 Unauthorized (Authentication Failed)

```json
{
  "type": "https://api.mkobi.com/errors/authentication_failed",
  "title": "Authentication failed",
  "status": 401,
  "detail": "Invalid token",
  "code": "INVALID_TOKEN"
}
```

### 403 Forbidden (Permission Denied)

```json
{
  "type": "https://api.mkobi.com/errors/permission_denied",
  "title": "Permission denied",
  "status": 403,
  "detail": "Access denied to dashboard",
  "code": "PERMISSION_DENIED"
}
```

### 404 Not Found (Dashboard Not Found)

```json
{
  "type": "https://api.mkobi.com/errors/dashboard_not_found",
  "title": "Dashboard not found",
  "status": 404,
  "detail": "Dashboard with ID '123e4567-e89b-12d3-a456-426614174000' not found",
  "code": "DASHBOARD_NOT_FOUND"
}
```

### 422 Unprocessable Entity (Validation Error)

```json
{
  "type": "https://api.mkobi.com/errors/validation_error",
  "title": "Validation error",
  "status": 422,
  "detail": "Request validation failed",
  "code": "VALIDATION_ERROR",
  "errors": [
    { "loc": ["body", "email"], "msg": "Invalid email format", "type": "value_error" },
    { "loc": ["body", "password"], "msg": "Password must be at least 8 characters", "type": "value_error" }
  ]
}
```

### 500 Internal Server Error

```json
{
  "type": "https://api.mkobi.com/errors/internal_error",
  "title": "Internal server error",
  "status": 500,
  "detail": "An unexpected error occurred",
  "code": "INTERNAL_ERROR"
}
```

## Stable 403 Codes by Refusal Reason

HTTP `403` is one status but two different refusal classes. The `code` field is
stable per class, so a client can branch without parsing `detail`:

| Code | Refusal reason | Typical producers |
| --- | --- | --- |
| `INSUFFICIENT_PERMISSIONS` | **Role prerequisite.** The caller's global role does not meet the minimum the route requires. Status stays `403`; the caller is authenticated but under-privileged for the operation. | `require_admin_role` (admin-only routes) and `require_editor_role` (editor+ routes), on the `/admin` and `/users` administrative surfaces, template package catalog/apply and other role-gated routes. |
| `PERMISSION_DENIED` | **Authorization policy.** A resource-level decision or business invariant refused the transition: dashboard read/write/delete access, package/guard refusal, the last-active-administrator invariant on role, active-state and deletion, and the retained internal layout referencing-set check. | `check_dashboard_access` and its route dependencies, `ManagedDashboardGuard`, `UserService`'s last-active-admin guard, and the internal layout guard (its generic HTTP routes are retired). |
| `ACCESS_DENIED` | Retained in the `ErrorCode` enum for wire compatibility only. After the refusal-code normalization **no route emits it**; treat a sighting as legacy. | None. |

The two live classes are deliberately not interchangeable. A role prerequisite is
fixed by the caller's account role; a policy denial is fixed by a grant or by a
mutable resource state. The same 403 can therefore mean "you are the wrong kind
of user" or "you cannot act on this resource", and the stable code keeps those
apart for the client.

**Layout writes were the one documented exception while those routes existed.** As
a *role prerequisite*, a layout `POST`/`PUT`/`DELETE` refusal belonged in the
first row; register row `DP-12-C` normalised it to `PERMISSION_DENIED`, and the
maintainer ruled the register authoritative on 2026-12-08. The generic layout
write routes are now retired and answer `404`; the shared `require_admin_role`
is unchanged, and every other consumer (`/admin`, `/users`, package catalog)
keeps `INSUFFICIENT_PERMISSIONS`. The split was the *route scope*, not the
reason: the code said which handler refused, and only that retired surface was
governed by the policy code.

## Auth Gate: 503 Without a Challenge vs 401 With One

The protected-route gate (`get_current_user_dependency`) distinguishes a
**credential verdict** from a **dependency outage**:

| Condition | Status | `WWW-Authenticate` | Code |
| --- | --- | --- | --- |
| Missing/invalid/revoked credential, deleted account, deactivated account, forced password change | `401` (or `403` for the forced-password gate) | `Bearer` **present** on the `401` arms | `INVALID_TOKEN`, `TOKEN_REVOKED`, `AUTHENTICATION_FAILED`, `PERMISSION_DENIED` |
| Identity lookup or revocation store unreachable (connection acquisition, pool exhaustion/timeout, `OperationalError`/`InterfaceError`) | `503` | **absent** — this is not a credential challenge | `SERVICE_UNAVAILABLE` |

A `503` from the gate means "retry shortly"; a `401` means "the credential is
not acceptable". A database fault is never published as a mass `401`, and
statement-construction or mapping defects are not swallowed as `503` — they
escape to the central `500` handler.

The bounded administrative lock (`DATABASE__LOCK_TIMEOUT_MS`, SQLSTATE `55P03`)
also answers the same RFC 9457 `503 SERVICE_UNAVAILABLE` shape after rollback, so
a contended user-management write is a retryable outage rather than a server
error.

## ErrorCode Reference Table

| ErrorCode | HTTP Status | Description | Category |
| --- | --- | --- | --- |
| `INTERNAL_ERROR` | 500 | Internal server error | General |
| `SERVICE_UNAVAILABLE` | 503 | Service unavailable | General |
| `RATE_LIMIT_EXCEEDED` | 429 | Rate limit exceeded | General |
| `METHOD_NOT_ALLOWED` | 405 | Method not allowed | General |
| `AUTHENTICATION_FAILED` | 401 | Authentication failed | Authentication |
| `TOKEN_REVOKED` | 401 | Token revoked | Authentication |
| `INVALID_TOKEN` | 401 | Invalid token | Authentication |
| `PERMISSION_DENIED` | 403 | Authorization policy denied (resource access, layout referencing set, last-active-admin) | Authorization |
| `INSUFFICIENT_PERMISSIONS` | 403 | Role prerequisite not met (`require_admin_role` / `require_editor_role`) | Authorization |
| `ACCESS_DENIED` | 403 | Retained for compatibility only; no route emits it after normalization | Authorization |
| `NOT_FOUND` | 404 | Resource not found | Resource |
| `DASHBOARD_NOT_FOUND` | 404 | Dashboard not found | Resource |
| `USER_NOT_FOUND` | 404 | User not found | Resource |
| `GRAPH_NOT_FOUND` | 404 | Graph not found (retained vocabulary; also emitted internally by managed query for a missing chart graph) | Resource |
| `FILTER_NOT_FOUND` | 404 | Filter not found (retained vocabulary; generic filter routes retired) | Resource |
| `LAYOUT_NOT_FOUND` | 404 | Layout not found (retained vocabulary; generic layout routes retired) | Resource |
| `PROCESSING_CONFIG_NOT_FOUND` | 404 | Processing config not found (retained vocabulary; generic processing-config routes retired) | Resource |
| `VALIDATION_ERROR` | 422 | Validation error | Validation |
| `INVALID_EMAIL` | 422 | Invalid email | Validation |
| `INVALID_PASSWORD` | 422 | Invalid password | Validation |
| `MISSING_REQUIRED_FIELD` | 422 | Missing required field | Validation |
| `INVALID_FIELD_VALUE` | 422 | Invalid field value | Validation |
| `FILE_UPLOAD_ERROR` | 400 | File upload failed | File |
| `FILE_TOO_LARGE` | 413 | File too large | File |
| `INVALID_FILE_TYPE` | 415 | Invalid file type | File |
| `FILE_PROCESSING_ERROR` | 500 | File processing error | File |
| `UPLOAD_STORAGE_UNAVAILABLE` | 503 | Upload storage is temporarily unavailable; retry after the finite `Retry-After` interval | File |
| `UPLOAD_QUEUE_UNAVAILABLE` | 503 | Upload queue is at its admission depth; retry after the finite `Retry-After` interval | File |
| `EMAIL_ALREADY_EXISTS` | 409 | Email already exists | Conflict |
| `FILTER_ALREADY_BOUND` | 409 | Retained vocabulary; generic filter-binding routes retired | Conflict |
| `DUPLICATE_RESOURCE` | 409 | Duplicate resource | Conflict |
| `DASHBOARD_PACKAGE_DATA_INCOMPATIBLE` | 409 | Dashboard data requires reupload | Conflict |
| `DASHBOARD_PACKAGE_GENERATION_CONFLICT` | 409 | Dashboard generation changed | Conflict |
| `DASHBOARD_PACKAGE_QUERY_REQUIRED` | 409 | Managed dashboard requires package query | Conflict |
| `DASHBOARD_FILTER_DIMENSION_UNAVAILABLE` | 409 | Filter dimension unavailable pending rebuild | Conflict |
| `DASHBOARD_CHART_LIMIT_EXCEEDED` | 409 | Dashboard chart limit exceeded | Conflict |
| `DASHBOARD_CHART_LIMIT_DRIFT` | 500 | Dashboard chart count exceeds the supported ceiling | Resource |
| `PROCESSING_FAILED` | 500 | Processing failed | Processing |
| `PROCESSING_EMPTY_SELECTION` | 500 | No aggregates produced | Processing |
| `PROCESSING_IN_PROGRESS` | 500 | Processing in progress | Processing |
| `INVALID_TRANSITION` | 400 | Invalid state transition | Processing |

Two `503` codes are deliberately **retryable** and both carry a finite
`Retry-After`: `UPLOAD_STORAGE_UNAVAILABLE` (the staging volume above its reserve,
or the aggregate artefact-and-log budget, cannot hold the bytes) and
`UPLOAD_QUEUE_UNAVAILABLE` (the shared RQ queue is at its admission
depth). Neither leaves a durable transition. They are distinct from
`SERVICE_UNAVAILABLE`, which is a dependency outage with no retry promise.

### Distinct 409 Conflicts: Package Generation vs Data Incompatibility

`DASHBOARD_PACKAGE_GENERATION_CONFLICT` and `DASHBOARD_PACKAGE_DATA_INCOMPATIBLE`
are both HTTP 409 but signal different conditions and require different client
responses:

| Code | Meaning | Client action |
| --- | --- | --- |
| `DASHBOARD_PACKAGE_GENERATION_CONFLICT` | The caller supplied `expected_generation` and it no longer matches the current published generation (binding, data state, or both changed since the client cached it). | **Recoverable.** Refetch the whole dashboard under the new generation. |
| `DASHBOARD_PACKAGE_DATA_INCOMPATIBLE` | The retained aggregated data is incompatible with the activated dashboard definition (e.g. `REUPLOAD_REQUIRED`, or the published contract fingerprint does not match the binding's data-contract fingerprint). | **Unrecoverable via refetch.** Requires a reupload of data for that dashboard. |
| `DASHBOARD_PACKAGE_QUERY_REQUIRED` | 409 | Retained internal vocabulary for the guarded legacy aggregate service asked for a package-bound dashboard; the legacy `GET /api/v1/data/aggregated` route is retired and answers `404`. | **Not retryable as issued.** Use `POST /api/v1/dashboards/{dashboard_id}/package-query`. |
| `DASHBOARD_FILTER_DIMENSION_UNAVAILABLE` | 409 | Retained internal vocabulary for a filtered legacy aggregate read whose declared filter field the stored rows cannot address yet (route retired). `details.state` is `dimension_absent` (the stored generation does not carry the canonical key) or `generation_mixed` (the rows carry both the pre-cutover bound-name key and the canonical key). | **Not retryable as issued.** Re-run processing for the dashboard, then retry; the managed query is the live read path. `details` names `dashboard_id`, `field`, `declared_type`, `state` and `remedy`, never a row count or a configured limit. |

A stale client simply refetches under the new generation; genuine data-state drift
requires reupload. See the [Managed Dashboard Query endpoint](../02-dashboards/dashboards-managed-query-api.md#33-calculate-managed-dashboard-charts-and-contextual-options)
for where generation comparison is enforced inside a `REPEATABLE READ` snapshot.

### Chart Limit: Creation vs Read Drift

The two chart-limit codes are deliberately distinct, not one code with two
statuses, because the disposition differs:

| Code | Status | Meaning | Client action |
| --- | --- | --- | --- |
| `DASHBOARD_CHART_LIMIT_EXCEEDED` | 409 | A package apply would leave the dashboard above the `DATA__MAX_GRAPHS_PER_DASHBOARD` ceiling of stored **graph rows**. The ceiling counts rows, not charts, because several charts may share one stored graph. | **Server/client refusal.** A trusted template whose result exceeds the ceiling is refused; raise the deployment ceiling only through a measured decision. |
| `DASHBOARD_CHART_LIMIT_DRIFT` | 500 | Retained vocabulary for the retired all-graphs aggregate read finding a dashboard already above the stored-graph-row ceiling (externally drifted data). | **Retained vocabulary; legacy read retired.** `details.observed_at_least` is `ceiling + 1`, not a true count. |

## Security Considerations

### No Sensitive Data Leakage

Error responses are carefully constructed to avoid exposing sensitive information:

- **No passwords or tokens** in error messages
- **No internal paths or stack traces** in production
- **No database details** (table names, column names beyond validation context)
- **No user enumeration** through error timing or messages

### Detail Field for Development Only

The `detail` field contains English developer-facing messages. In production:

- Messages are generic for user-facing scenarios
- Full details are logged server-side but returned minimally
- Error codes enable programmatic handling without exposing internals

### Error Codes for Programmatic Handling

The `code` field enables frontend applications to respond appropriately:

- Display specific UI elements based on error type
- Route errors to appropriate handlers
- Support localization by mapping codes to translated messages

### Global Handler Coverage

All error paths converge through registered exception handlers in `src/mkobi/utils/exceptions.py`:

1. **AppException handler**: Primary path for application errors
2. **RequestValidationError handler**: FastAPI validation errors with field-level details
3. **StarletteHTTPException handler**: Catches standard HTTP exceptions
4. **Global exception handler**: Catch-all for unexpected errors (returns 500)

This ensures consistent formatting even for unanticipated error conditions.

## Implementation Reference

### Backend Components

| Component | Location | Purpose |
| --- | --- | --- |
| `ErrorCode` enum | `src/mkobi/models/enums.py` | Central error code definitions |
| `AppException` | `src/mkobi/utils/exceptions.py` | Base exception class |
| `ErrorResponse` | `src/mkobi/models/error_response.py` | Pydantic response model |
| `add_exception_handlers` | `src/mkobi/utils/exceptions.py` | FastAPI handler registration |
| `install_problem_json_openapi` | `src/mkobi/utils/exceptions.py` | Declares `application/problem+json` for 4xx/5xx in the OpenAPI document |

### Frontend Components

| Component | Location | Purpose |
| --- | --- | --- |
| `ErrorCode` type | `frontend/src/shared/types/enums.ts` | TypeScript error code constants |
| `extractApiError` | `frontend/src/shared/api/errorHandler.ts` | Error extraction and parsing |

### Migration Notes

All API routes should use `AppException` for error raising:

```python
# Correct approach
raise PermissionDeniedException("Access denied to dashboard")

# Incorrect — never raise HTTPException directly
raise HTTPException(status_code=403, detail="Access denied")
```

The `AppException` class automatically maps `ErrorCode` values to HTTP status codes via `_ERROR_CODE_STATUS_MAP`.

### Refactoring Without Changing the Error Surface

Moving logic out of a route and into a service is not automatically
API-compatible. Two recent refactors are worth recording because both *were*
checked, and the difference matters when reviewing the next one:

- **Admin approval transaction moved into `AuthService` (2026-09-30).** The
  admin approval route stopped owning its transaction and delegated to
  `AuthService.approve_registration_request`. The endpoint still raises
  `NOT_FOUND`, `DUPLICATE_RESOURCE` and `INTERNAL_ERROR` through `AppException`,
  with the same statuses and response keys, so the table above is unchanged. The
  refactor was about the *order* of a commit and a non-transactional Redis write,
  not about the error contract — see
  [Admin API](../04-admin/admin-api.md#approval-sequence-and-transaction-ownership).
- **Destructive test-database recreation guarded (2026-09-30).** The refusal in
  `DatabaseStarter.recreate_test_database` raises
  `UnsafeTestDatabaseRecreationError`, a plain startup exception. It never
  reaches an HTTP response, so no `ErrorCode` was added for it.

The general rule these two establish: a change that moves *where* an error is
raised must still raise it through `AppException` with the same `ErrorCode`, or
it is an API change and needs its own entry in the table above.

## Frontend Integration

### Error Extraction Chain

The frontend error handler processes errors in this order:

1. **Legacy FastAPI validation format**: 422 status with `errors` array but no `code` field → mapped to `VALIDATION_ERROR`
2. **RFC 9457 format**: Response contains `code` field → used directly
3. **Field-level extraction**: For `VALIDATION_ERROR`, extracts field names and messages from `errors` array
4. **AxiosError fallback**: Uses `error.message` for Axios errors without structured response
5. **Generic fallback**: Returns `INTERNAL_ERROR` with generic message

### TypeScript Error Handling

```typescript
import { ErrorCode } from '../types/enums'
import { extractApiError } from './errorHandler'

try {
  await apiCall()
} catch (error) {
  const { code, message } = extractApiError(error)
  
  if (code === ErrorCode.VALIDATION_ERROR) {
    // Handle validation errors with field highlighting
  } else if (code === ErrorCode.PERMISSION_DENIED) {
    // Redirect to access request page
  }
}
```

## Cross-References

- [Security Overview](security-overview.md) — Rate limiting, CORS, credential enforcement
- [Access Control](access-control.md) — Dashboard-level permission enforcement model
- [Authentication API](../01-auth/auth-api.md) — Auth endpoint error handling
- [Frontend Security](../07-frontend/frontend-security.md) — JWT handling, CORS security