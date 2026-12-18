---
id: access-control
domain: security
tags:
  - access-control
  - roles
  - permissions
  - dashboard-access
  - enforcement-points
  - route-guards
  - resource-level-access
related:
  - security-overview
  - auth-api
  - dashboards-api
  - schema-access
  - frontend-security
---

# Access Control

## Overview

This document describes the access control model and the specific enforcement points throughout the system. Access control is enforced on **every request** to dashboard-related endpoints — the backend is the security boundary.

> **[HIGH-RISK]** Access control must be enforced consistently on all dashboard-related endpoints. Missing a single enforcement point can expose data across dashboards.

---

## Roles

The system defines three roles, implemented as `StrEnum` in `src/mkobi/models/enums.py`:

| Role | Description | Capabilities |
| --- | --- | --- |
| `admin` | System administrator | Full CRUD on users, dashboard template apply, access management, metadata edit/delete |
| `editor` | Data editor | Managed ingestion batch uploads and permitted dashboard reads |
| `viewer` | Read-only user | View dashboards they have been granted access to |

---

## Permission Model

### Dashboard-Level Permissions

The `dashboard_access` table defines granular permissions per user per dashboard:

| Permission | Description |
| --- | --- |
| `view` | Can view the dashboard and its data |
| `edit` | Can view the dashboard and run managed ingestion/data operations |
| `admin` | Full control over the dashboard (metadata edit/delete, access management) |

**Schema:**

```sql
dashboard_access (
    user_id         UUID REFERENCES users(id) ON DELETE CASCADE,
    dashboard_id    UUID REFERENCES dashboards(id) ON DELETE CASCADE,
    permission      TEXT NOT NULL CHECK (permission IN ('view', 'edit', 'admin')),
    PRIMARY KEY (user_id, dashboard_id)
);
```

### Role vs. Permission

- **Roles** (`admin`, `editor`, `viewer`) are global and define what a user can do across the system.
- **Permissions** (`view`, `edit`, `admin`) are per-dashboard and define what a user can do with a specific dashboard.
- An `admin` role user has implicit full access to all dashboards (see [Admin Bypass](#admin-bypass) below).
- An `editor` or `viewer` user only has access to dashboards explicitly granted via `dashboard_access`.

---

## Admin Bypass

Users with the `admin` role bypass all dashboard-level access checks:

- **`GET /api/v1/dashboards/my`** — Returns all dashboards in the system (not just those with explicit `dashboard_access` entries).
- **`GET /api/v1/dashboards/:id`** — Returns any dashboard by ID without checking the `dashboard_access` table.
- **All other dashboard-related endpoints** — Admin bypass is applied consistently across managed package queries, ingestion batches and dashboard access management. The retired Generic graph/filter/upload routes are not reachable and answer `404`.

The bypass is implemented at the repository level: `DashboardRepository.get_by_user()` returns all dashboards when `is_admin=True`, and `DashboardService.get_dashboard()` short-circuits the access check for admin users.

> Non-admin users continue to see only dashboards with explicit `dashboard_access` entries. The bypass applies only to the `admin` role.

### Effective Dashboard Permission and Provenance

The permission a dashboard surface reports is resolved once by
`resolve_effective_permission` in `src/mkobi/core/permissions.py`, shared by the
list, detail and update surfaces so one principal cannot be reported a different
grant on different surfaces:

| Principal | Reported `permission` | Provenance |
| --- | --- | --- |
| Global `admin` role | `admin` | `global_admin` role override |
| Non-admin with a stored grant | the stored `view`/`edit`/`admin` | `dashboard_grant` |
| Non-admin without a stored grant | none in the list; detail/update refuse | — |

A global administrator therefore reports `admin` on a dashboard with **no**
`dashboard_access` row, and an editor or viewer reports exactly the value stored
for it. The update endpoint derives the response from the same resolver and the
authenticated subject rather than a caller-supplied or hard-coded label.

### Global Role vs Dashboard-Scoped Grants

Two axes are deliberately separate:

- **Global role** (`users.role`: `admin`, `editor`, `viewer`) gates the routes
  that require a role, such as the `/admin` and `/users` administrative surfaces,
  the package catalog, and **dashboard creation through template package apply**.
- **Dashboard grant** (`dashboard_access.permission`: `view`, `edit`, `admin`)
  gates one dashboard's resources: reads, managed queries, managed ingestion batches,
  and — at the `admin` level — access management and dashboard deletion.

A dashboard-scoped `admin` grant is **not** the global `admin` role. It
authorizes that dashboard's management operations through
`require_dashboard_admin_access`, but it does not open admin-only routes and it
does not permit dashboard creation. Conversely, the global `admin` role bypasses
the per-dashboard grant check everywhere. Dashboard creation is global-admin-only
through `POST /api/v1/dashboards/packages/{package_key}/apply` (no blank-create
route exists); the retired generic graph/filter/layout writes are not HTTP
surfaces, and their shared services are guarded on managed rows by
`ManagedDashboardGuard`.

### Layout Read and Bind Policy (retired HTTP surface)

The generic layout read/write routes are retired and answer `404`. Layout rows are
provisioned by trusted template package apply and read by shared render/query
internals. The internal authorization rules remain in `ManagedDashboardGuard` and
the shared services for package-owned attachment: read authorization is evaluated
against a layout's whole referencing set (a global admin may read any layout,
including an unbound draft; a non-admin needs read access to at least one
referencing dashboard), while binding is a package-owned operation rather than a
public dashboard write. No caller can bind or detach a layout through a removed
route.
### Last-Active-Administrator Invariant

Administrative transitions — role change, active-state change and deletion — are
serialized on one administrator-population advisory lock and evaluated against
the **post-transition** active-administrator set. The invariant is:

> A transition must not **create** zero active administrators while user records
> remain.

A transition that removes an already-inactive administrator, or otherwise cannot
reduce the active-administrator population, is allowed even if the installation
already reports zero active administrators, because it does not *create* that
state and refusing cleanup cannot restore availability. Deleting the final user
may leave the installation empty. A demotion or deactivation that would leave no
active administrator while other users remain is refused with `403
PERMISSION_DENIED` on both the current and the deprecated administrative routes;
the refusal is typed and shared, not translated per route. Concurrent transitions
that contend for the lock answer the bounded `503 SERVICE_UNAVAILABLE`.

---

## 403/404 Dual-Signal for Dashboard Access [HIGH-RISK]

The `GET /api/v1/dashboards/:id` endpoint distinguishes between two failure cases:

| Condition | HTTP Status | Detail | Reason |
| --- | --- | --- | --- |
| Dashboard does not exist | `404 Not Found` | `Dashboard not found` | Avoids confirming existence |
| Dashboard exists but user lacks access | `403 Forbidden` | `Access denied` | Informs user they need permission |

**Implementation:** The `DashboardService.get_dashboard()` method uses a dual-signal approach:
1. If the dashboard is not found → returns `None` (mapped to 404 by the route handler).
2. If the dashboard exists but the user has no access → raises `PermissionDeniedException` (mapped to 403 by the route handler).
3. Admin users bypass step 2 entirely.

> This pattern prevents an attacker from enumerating dashboard IDs: a 404 response does not reveal whether the dashboard exists or the user simply lacks access. However, a 403 response confirms the dashboard exists. This is an intentional trade-off to provide meaningful error messages to authorized users.

---

## Enforcement Points [HIGH-RISK]

Access control is enforced on **all** dashboard-related endpoints, not just data retrieval. The following endpoints validate that the user has access to the requested dashboard:

### Data Retrieval Endpoints

| Endpoint | Auth Level | Access Check |
| --- | --- | --- |
| `GET /api/v1/dashboards/my` | Any authenticated | Returns only dashboards the user has access to; admins see all dashboards |
| `GET /api/v1/dashboards/:id` | Any authenticated | Validates user has access to the specific dashboard; 403 if access denied, 404 if not found; admins bypass access check |
| `POST /api/v1/dashboards/:dashboard_id/package-query` | Any authenticated | Re-authorizes active `VIEW` inside its `REPEATABLE READ` snapshot; managed dashboards only |

The legacy `GET /api/v1/data/aggregated` read and its cross-dashboard `graph_id`
scoping were retired with the Generic dashboard paths; the path answers `404`.

### Dashboard CRUD Endpoints

| Endpoint | Auth Level | Access Check |
| --- | --- | --- |
| `GET /api/v1/dashboards/packages` | Admin only | Package catalog discovery; non-admin `403 PERMISSION_DENIED` |
| `POST /api/v1/dashboards/packages/{package_key}/preview` | Dashboard package guard | Preview is read-only; creation/sync requires active admin authority |
| `POST /api/v1/dashboards/packages/{package_key}/apply` | Admin only for new instance creation | Creates a template-bound dashboard or synchronizes an existing instance; dashboard-scoped admin grants may only sync where authorized |
| `POST /api/v1/dashboards/` | Retired | Survives only as the collection GET path; answers `405`, no mutation |
| `PUT /api/v1/dashboards/:id` | Admin or editor | Metadata-only edit (`name`, `description`); resource-level access check: admin role bypasses, otherwise requires `edit` or `admin` permission on the dashboard |
| `DELETE /api/v1/dashboards/:id` | Admin or dashboard-level admin | Resource-level access check: admin role bypasses, otherwise requires `admin` permission on the dashboard |

### Retired Generic Graph, Layout and Filter Endpoints

The graph, layout, filter, filter-binding and filter-value routes were retired and
answer `404` with no mutation:

| Removed surface | Retired paths |
| --- | --- |
| Graphs | `GET/POST /api/v1/graphs/`, `GET/PUT/DELETE /api/v1/graphs/:id`, `GET/POST /api/v1/dashboards/:id/graphs` |
| Layouts and bindings | `/api/v1/layouts`, `/api/v1/layouts/:id`, dashboard layout binding |
| Filters and bindings | `/api/v1/filters`, `/api/v1/filters/:id`, `/api/v1/dashboards/:id/filters`, `DELETE /api/v1/dashboards/:id/filters/:filter_id` |
| Filter values | `GET /api/v1/dashboards/:id/filter-values` |

Shared graph/layout/filter/processing-config services remain route-less guarded
internals; `ManagedDashboardGuard` refuses mutations on managed rows. There is no
HTTP surface through which a caller can create or edit generic dashboard graphs,
layouts, filters or processing configs.

**The two-class split.** A `403` carries one of two stable codes.
`INSUFFICIENT_PERMISSIONS` is the *role prerequisite*: the caller's global role
does not meet the route minimum, and the check is `require_admin_role` or
`require_editor_role` (used by `/admin`, `/users`, the package catalog and
other role-gated routes). `PERMISSION_DENIED` is the *policy* denial: a
resource-level decision (`check_dashboard_access`, the internal layout
referencing-set read or package guard) or a business invariant (the
last-active-administrator guard) refused the transition. The historical layout
write exception (`require_layout_admin_role` answering `PERMISSION_DENIED`) is
scoped to the retired layout surface and is no longer reachable over HTTP.
### Access Management Endpoints

| Endpoint | Auth Level | Access Check |
| --- | --- | --- |
| `GET /api/v1/dashboards/:id/access` | Owner or administrator | Resolves `require_dashboard_admin_access`, which requires an `admin` permission on that dashboard and is short-circuited for callers holding the `admin` role |
| `POST /api/v1/dashboards/:id/access` | Owner or administrator | Resolves `require_dashboard_admin_access`, which requires an `admin` permission on that dashboard and is short-circuited for callers holding the `admin` role |
| `DELETE /api/v1/dashboards/:id/access/:user_id` | Owner or administrator | Resolves `require_dashboard_admin_access`, which requires an `admin` permission on that dashboard and is short-circuited for callers holding the `admin` role |

### Managed Ingestion and Data Endpoints

| Endpoint | Auth Level | Access Check |
| --- | --- | --- |
| `GET /api/v1/dashboards/:dashboard_id/ingestion-batches/capabilities` | Dashboard write access | Requires dashboard write access before publishing the effective policy |
| `POST /api/v1/dashboards/:dashboard_id/ingestion-batches` | Dashboard write access | Dashboard-scoped write access; admission bounded before parsing |
| `GET /api/v1/dashboards/:dashboard_id/ingestion-batches/:batch_id` | Dashboard view access | Batch must belong to the requested dashboard |
| `PUT /api/v1/dashboards/:dashboard_id/ingestion-batches/:batch_id/members/:member_id` | Dashboard write access | Dashboard-scoped write access; member must belong to the batch |
| `POST /api/v1/dashboards/:dashboard_id/ingestion-batches/:batch_id/finalize` | Dashboard write access | Dashboard-scoped write access |
| `POST /api/v1/dashboards/:dashboard_id/ingestion-batches/:batch_id/load` | Dashboard write access | Dashboard-scoped write access; stale confirmation tuple is refused |
| `POST /api/v1/dashboards/:dashboard_id/ingestion-batches/:batch_id/cancel` | Dashboard write access | Dashboard-scoped write access; no aggregate row written |
| `DELETE /api/v1/dashboards/:dashboard_id/data` | Dashboard write access | Dashboard-scoped write access; confirmed clear only |

The legacy upload and processing routes (`POST /api/v1/upload/:dashboard_id`,
`/api/v1/upload/:dashboard_id/process`, `GET /api/v1/upload/status/:task_id`,
`GET /api/v1/upload/result/:task_id`, `/api/v1/processing-configs/:dashboard_id`)
were retired and answer `404`.

### Admin Endpoints

| Endpoint | Auth Level | Access Check |
| --- | --- | --- |
| `GET /api/v1/admin/users` | Admin only | Full user listing |
| `PATCH /api/v1/admin/users/:id/role` | Admin only | Role modification |
| `DELETE /api/v1/admin/users/:id` | Admin only | User deletion |
| `GET /api/v1/admin/registration-requests` | Admin only | Registration request listing |
| `POST /api/v1/admin/registration-requests/:id/approve` | Admin only | Approve registration |
| `POST /api/v1/admin/registration-requests/:id/reject` | Admin only | Reject registration |

The admin processing-log routes (`GET /api/v1/admin/logs/` and
`GET /api/v1/admin/logs/:log_id`) were retired and answer `404`; the
`processing_logs` table remains retained history for diagnostics.

---
## Access Check Function

`require_dashboard_admin_access` in `src/mkobi/api/deps.py` is the single shared dependency the three dashboard access-management routes resolve; it delegates to `check_dashboard_access` with `required_permission=DashboardPermission.ADMIN`, and passes the authenticated subject's typed role so the check does not re-read the user row.

The `check_dashboard_access` function is the central enforcement mechanism:

1. **Input:** `user_id`, `dashboard_id`, the required `DashboardPermission` member, and optionally the caller's `UserRole`
2. **Logic:**
   - The HTTP dependencies pass the authenticated subject's typed `UserRole`, so the admin bypass is decided from the request's own subject. When no role is supplied (the retained `services/data_service.py` internal path, whose guard carries only the actor id) the user row is read for it, matching `ManagedDashboardGuard`'s deliberate per-operation freshness ruling.
   - If the role is `admin` → access granted (short-circuit)
   - Otherwise, query the `dashboard_access` table for the `(user_id, dashboard_id)` pair
   - Verify the permission level meets or exceeds the required level
3. **Failure:** A real refusal returns HTTP 403 Forbidden with the stable
   `PERMISSION_DENIED` code. A route that instead requires a global role answers
   `INSUFFICIENT_PERMISSIONS` — see
   [Stable 403 Codes by Refusal Reason](error-format.md#stable-403-codes-by-refusal-reason).

### Dashboard Gate Fault Classification

The gate classifies what failed before answering, so an operational fault is
never reported as a permission verdict:

| Fault | Status | `code` | `detail` |
| --- | --- | --- | --- |
| Real refusal: no grant stored for the `(user_id, dashboard_id)` pair, or the stored grant is below the required level | `403 Forbidden` | `PERMISSION_DENIED` | The route's own refusal sentence, e.g. `You do not have read access to this dashboard` |
| Dependency availability failure while re-reading the user row or the grant (`OperationalError`, `InterfaceError`, or the SQLAlchemy pool `TimeoutError`) | `503 Service Unavailable` | `SERVICE_UNAVAILABLE` | `Access check is temporarily unavailable` — no `Retry-After` header, matching the authentication gate |
| Any other fault: statement construction, row mapping, or an unrelated programming defect | `500 Internal Server Error` | `INTERNAL_ERROR` | `Internal server error` |

On a `503` and on a `500` the protected action does not run: the dependency
raises before the endpoint body executes.

The same classification applies one route further out. An administrative
deletion is not a permission refusal merely because it failed: the
last-active-administrator invariant answers `403 PERMISSION_DENIED`, a contended
lock wait answers `503 SERVICE_UNAVAILABLE`, and any other failure reaches the
`500` policy. `UserService.delete_user` raises only those typed refusals, so no
`ValueError` is translated into a permission denial anywhere on the delete path.

---

## Forced Password Change Gate

`force_password_change` is enforced server-side in `get_current_user_dependency()` (`src/mkobi/api/deps.py`), the single dependency every protected route passes through. The check runs **after** the `is_active` check and refuses a flagged user with `403 PERMISSION_DENIED` on every protected route except a named allow-list: `POST /api/v1/auth/change-password`, `POST /api/v1/auth/refresh`, `POST /api/v1/auth/logout`, and `GET /api/v1/auth/me`. The allow-list is expressed by the predicate `is_password_change_completion_path(method, path)` and unit-tested directly. `403` is used rather than `401` because the SPA signs a user out on any `401`, which would turn the refusal into a redirect loop. See [Authentication API](../01-auth/auth-api.md#1-login) for the reason behind each allow-list entry.

---

## Frontend Enforcement

The frontend provides UX-level access control that mirrors the backend:

### Route Guards

| Component | Behavior |
| --- | --- |
| `ProtectedRoute` | Redirects unauthenticated users to `/login` |
| `RoleBasedAccess` | Renders children only if the user's role is in the allowed list |

### Access Matrix

| Route | Required Role |
| --- | --- |
| `/login`, `/register` | Public |
| `/dashboards`, `/dashboard/:id` | Any authenticated |
| `/admin` | `admin` only |
| `/profile`, `/profile/change-password` | Any authenticated |

### UI-Level Enforcement

- Managed dashboard upload action: visible only for callers with write access (`admin` or `editor` roles/permissions)
- Delete Account button: visible only for non-admin users
- Admin navigation: visible only for `admin`

> **Note:** UI-level role checks are for UX only. The backend enforces authorization on every API request.

---

## User Visibility Rules

- Users can view their own profile (`GET /api/v1/users/:id` where `:id` matches their own)
- Admins can view any user's profile
- Non-admin users cannot see the full user list
- Self-deletion (`DELETE /api/v1/users/me`) is available for non-admin users only

---

## Cross-References

- [Security Overview](security-overview.md) — Rate limiting, CORS, credential enforcement
- [Authentication API](../01-auth/auth-api.md) — Login, registration, JWT handling
- [Dashboard API](../02-dashboards/dashboards-api.md) — Dashboard CRUD, metadata update, access and template package endpoints
- [Frontend Security](../07-frontend/frontend-security.md) — Route guards, role-based UI
- [Database Schema](../09-database/schema-access.md) — `dashboard_access` table definition
- [Database Enums](../09-database/enums.md) — `UserRole`, `DashboardPermission` StrEnum definitions
- [Admin API](../04-admin/admin-api.md) — User management and role modification
