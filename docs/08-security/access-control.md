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
| `admin` | System administrator | Full CRUD on all entities, user management, access management, log viewing |
| `editor` | Data editor | Upload CSV, trigger processing, modify processing configs |
| `viewer` | Read-only user | View dashboards they have been granted access to |

---

## Permission Model

### Dashboard-Level Permissions

The `dashboard_access` table defines granular permissions per user per dashboard:

| Permission | Description |
| --- | --- |
| `view` | Can view the dashboard and its data |
| `edit` | Can view and modify dashboard data (upload, process) |
| `admin` | Full control over the dashboard (CRUD, access management) |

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
- **All other dashboard-related endpoints** — Admin bypass is applied consistently across graphs, filters, and data retrieval.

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
  layout writes, and **dashboard creation**.
- **Dashboard grant** (`dashboard_access.permission`: `view`, `edit`, `admin`)
  gates one dashboard's resources: reads, uploads/processing, and — at the
  `admin` level — graph/filter writes, access management and dashboard deletion.

A dashboard-scoped `admin` grant is **not** the global `admin` role. It
authorizes that dashboard's management operations through
`require_dashboard_admin_access`, but it does not open admin-only routes and it
does not permit dashboard creation. Conversely, the global `admin` role bypasses
the per-dashboard grant check everywhere. Dashboard creation is global-admin-only
(`AdminUser`); a dashboard-scoped admin may create graphs, bind filters and manage
access on the dashboard it administers.

### Layout Read and Bind Policy

A layout is reusable and may be referenced by several dashboards. Both the read
route and the bind check authorize against the layout's **whole referencing set**
in one query, never one grant lookup per dashboard.

Read (`GET /layouts/{id}`):

| Caller / state | Result |
| --- | --- |
| Global admin, any layout (including an unbound draft) | `200` |
| Non-admin, at least one referencing dashboard is accessible | `200` |
| Non-admin, layout bound to no dashboard (draft) | `404 LAYOUT_NOT_FOUND` — drafts are not enumerated |
| Non-admin, referenced only by dashboards it cannot see | `403 PERMISSION_DENIED` |
| Layout does not exist | `404 LAYOUT_NOT_FOUND` |

The collection listing (`GET /layouts`) filters a non-admin to layouts reachable
through its accessible dashboards and leaves a global admin unrestricted.

Bind (setting `layout_id` on dashboard create/update):

- The destination still needs its own authorization: dashboard **update** needs
  edit access to that dashboard; dashboard **create** is global-admin-only.
- The layout must already exist and be readable through its whole referencing
  set. A global admin may bind a draft; a non-admin may not bind a draft or a
  layout it cannot read (`403 PERMISSION_DENIED`).
- `layout_id: null` detaches the layout and needs no layout-read check.
- A layout that vanished before the write commits is `404 LAYOUT_NOT_FOUND`.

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
| `GET /api/v1/data/aggregated` | Any authenticated | Validates dashboard access before returning data, and scopes a supplied `graph_id` to that dashboard: a graph belonging to another dashboard is reported `404 GRAPH_NOT_FOUND` rather than read. |

### Dashboard CRUD Endpoints

| Endpoint | Auth Level | Access Check |
| --- | --- | --- |
| `POST /api/v1/dashboards/` | Admin only | Admin role required for creation; no resource-level check needed (new resource) |
| `PUT /api/v1/dashboards/:id` | Admin or editor | Resource-level access check: admin role bypasses; otherwise requires `edit` or `admin` permission on the dashboard |
| `DELETE /api/v1/dashboards/:id` | Admin only | Admin role required; resource-level access check with admin bypass |

### Graph Endpoints

| Endpoint | Auth Level | Access Check |
| --- | --- | --- |
| `GET /api/v1/graphs/` | Any authenticated | Graph definitions are filtered by dashboard access |
| `GET /api/v1/graphs/:id` | Any authenticated | Validates access to the parent dashboard |
| `GET /api/v1/layouts` | Any authenticated | Layout definitions are filtered by dashboard access; an `admin`-role caller is unrestricted |

### Layout Endpoints

| Endpoint | Auth Level | Access Check |
| --- | --- | --- |
| `GET /api/v1/layouts` | Any authenticated | Non-admin sees layouts reachable through its accessible dashboards; admin unrestricted |
| `GET /api/v1/layouts/:id` | Any authenticated | Whole referencing set: unbound draft is `404` for a non-admin, referenced-but-unreadable is `403 PERMISSION_DENIED`; admin reads any |
| `POST /api/v1/layouts` | Admin only | `require_layout_admin_role` → `403 PERMISSION_DENIED` |
| `PUT /api/v1/layouts/:id` | Admin only | `require_layout_admin_role` → `403 PERMISSION_DENIED` |
| `DELETE /api/v1/layouts/:id` | Admin only | `require_layout_admin_role` → `403 PERMISSION_DENIED` |

**The two-class split, and the layout exception.** A `403` carries one of two
stable codes. `INSUFFICIENT_PERMISSIONS` is the *role prerequisite*: the
caller's global role does not meet the route minimum, and the check is
`require_admin_role` or `require_editor_role`. `PERMISSION_DENIED` is the
*policy* denial: a resource-level decision (`check_dashboard_access`, the layout
referencing-set read) or a business invariant (the last-active-administrator
guard) refused the transition. The three layout writes are a role prerequisite
that the register's row `DP-12-C` normalises to `PERMISSION_DENIED`, and the
maintainer ruled the register authoritative on 2026-12-08; they therefore
resolve `require_layout_admin_role`, a layout-scoped guard beside `AdminUser`
that answers `403 PERMISSION_DENIED` with the existing `"Admin access required"`
detail. The normalisation is scoped to this surface. `require_admin_role`'s code
is unchanged, so every other consumer — `/admin`, `/users`, dashboard create and
the package catalog — keeps `INSUFFICIENT_PERMISSIONS`. A caller holding only a
dashboard-scoped admin grant is still refused on all three layout writes: the
layout guard reads the global role, not a dashboard grant.

Binding a layout to a dashboard is a dashboard write: the caller needs edit
access to the destination (global admin for creation), and the layout itself must
already be readable through its whole referencing set (a draft needs global
admin). See [Layout Read and Bind Policy](#layout-read-and-bind-policy).

### Access Management Endpoints

| Endpoint | Auth Level | Access Check |
| --- | --- | --- |
| `GET /api/v1/dashboards/:id/access` | Owner or administrator | Resolves `require_dashboard_admin_access`, which requires an `admin` permission on that dashboard and is short-circuited for callers holding the `admin` role |
| `POST /api/v1/dashboards/:id/access` | Owner or administrator | Resolves `require_dashboard_admin_access`, which requires an `admin` permission on that dashboard and is short-circuited for callers holding the `admin` role |
| `DELETE /api/v1/dashboards/:id/access/:user_id` | Owner or administrator | Resolves `require_dashboard_admin_access`, which requires an `admin` permission on that dashboard and is short-circuited for callers holding the `admin` role |

### Upload and Processing Endpoints

| Endpoint | Auth Level | Access Check |
| --- | --- | --- |
| `POST /api/v1/upload/:dashboard_id` | Editor+ | Verifies dashboard exists (404 if not), then validates user has edit permission on the dashboard |
| `POST /api/v1/upload/:dashboard_id/process` | Editor+ | Validates task ownership and dashboard access |
| `GET /api/v1/upload/status/:task_id` | Editor+ | Validates user has access to the task's dashboard |
| `GET /api/v1/upload/result/:task_id` | Editor+ | Validates user has access to the task's dashboard |

### Admin Endpoints

| Endpoint | Auth Level | Access Check |
| --- | --- | --- |
| `GET /api/v1/admin/users` | Admin only | Full user listing |
| `PATCH /api/v1/admin/users/:id/role` | Admin only | Role modification |
| `DELETE /api/v1/admin/users/:id` | Admin only | User deletion |
| `GET /api/v1/admin/registration-requests` | Admin only | Registration request listing |
| `POST /api/v1/admin/registration-requests/:id/approve` | Admin only | Approve registration |
| `POST /api/v1/admin/registration-requests/:id/reject` | Admin only | Reject registration |
| `GET /api/v1/admin/logs/` | Admin only | Processing log access |

---

## Access Check Function

`require_dashboard_admin_access` in `src/mkobi/api/deps.py` is the single shared dependency the three dashboard access-management routes resolve; it delegates to `check_dashboard_access` with `required_permission=DashboardPermission.ADMIN`, and passes the authenticated subject's typed role so the check does not re-read the user row.

The `check_dashboard_access` function is the central enforcement mechanism:

1. **Input:** `user_id`, `dashboard_id`, the required `DashboardPermission` member, and optionally the caller's `UserRole`
2. **Logic:**
   - The HTTP dependencies pass the authenticated subject's typed `UserRole`, so the admin bypass is decided from the request's own subject. When no role is supplied (the `services/data_service.py` path, whose guard carries only the actor id) the user row is read for it, matching `ManagedDashboardGuard`'s deliberate per-operation freshness ruling.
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

- Upload button: visible only for `admin` and `editor`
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
- [Dashboard API](../02-dashboards/dashboards-api.md) — Dashboard CRUD and access endpoints
- [Frontend Security](../07-frontend/frontend-security.md) — Route guards, role-based UI
- [Database Schema](../09-database/schema-access.md) — `dashboard_access` table definition
- [Database Enums](../09-database/enums.md) — `UserRole`, `DashboardPermission` StrEnum definitions
- [Admin API](../04-admin/admin-api.md) — User management and role modification
