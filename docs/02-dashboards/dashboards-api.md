---
id: dashboards-api
domain: dashboards
tags:
  - dashboards
  - crud
  - access-control
  - data-access
  - dashboard-packages
related:
  - dashboard-configuration-api
  - dashboards-managed-query-api
  - schema-core
  - processing-api
  - auth-api
  - admin-api
  - ui-pages
---

# Dashboards API

## Purpose

The dashboards API provides listing, detail, metadata-only update, deletion, and
access management for dashboards. Dashboards are **created only from a trusted
template package**: the generic blank-create, layout, graph, filter, and
processing-configuration endpoints were retired. Dashboard data is read through
the managed package-query API and written through the managed ingestion-batch
API. All endpoints are part of the `/api/v1` route group.

**Access control:** Dashboard access is validated on every request. Users see only dashboards they have been granted access to via the `dashboard_access` table. See [Access Control](../08-security/access-control.md) for the enforcement model.

**Base path:** `/api/v1`

---

## Dashboard Endpoints

### 1. List My Dashboards

Retrieve all dashboards the current user has access to.

| Attribute      | Value                          |
| -------------- | ------------------------------ |
| **Method**     | `GET`                          |
| **Path**       | `/api/v1/dashboards/my`        |
| **Auth level** | Any authenticated user         |

**Query parameters:**

| Parameter | Type | Default | Bounds | Description |
| --------- | ---- | ------- | ------ | ----------- |
| `skip`    | int  | `0`     | `>= 0` | Records to skip (offset). |
| `limit`   | int  | `100`   | `1..1000` | Maximum records returned. |

**Request:** Requires `Authorization: Bearer <token>` header.

**Response** (`200 OK`):

```json
[
  {
    "id": "550e8400-e29b-41d4-a716-446655440000",
    "name": "Sales Dashboard",
    "description": "Quarterly sales metrics",
    "permission": "view",
    "created_at": "2026-04-24T16:02:46+03:00"
  }
]
```

---

### 2. Get Dashboard Detail

Retrieve a single dashboard by ID. Requires access to the dashboard.

| Attribute      | Value                          |
| -------------- | ------------------------------ |
| **Method**     | `GET`                          |
| **Path**       | `/api/v1/dashboards/:id`       |
| **Auth level** | Any authenticated user (with access) |

**Path parameters:**

| Parameter | Type   | Description        |
| --------- | ------ | ------------------ |
| `id`      | UUID   | Dashboard ID       |

**Response** (`200 OK`):

```json
{
  "id": "550e8400-e29b-41d4-a716-446655440000",
  "name": "Sales Dashboard",
  "description": "Quarterly sales metrics",
  "config": {
    "graph_types": ["bar", "line"],
    "filters": [
      {"field": "year", "type": "select"},
      {"field": "category", "type": "multiselect"}
    ]
  },
  "permission": "view",
  "layout_id": "660e8400-e29b-41d4-a716-446655440001",
  "created_at": "2026-04-24T16:02:46+03:00",
  "updated_at": "2026-04-24T16:02:46+03:00"
}
```

**Error responses:**

| Status | Condition                    | Detail                       |
| ------ | ---------------------------- | ---------------------------- |
| `403`  | User lacks dashboard access  | `Access denied`              |
| `404`  | Dashboard not found          | `Dashboard not found`        |

> The system distinguishes between "dashboard exists but no access" (403) and "dashboard does not exist" (404). Admin users bypass the access check entirely. See [Access Control](../08-security/access-control.md) for details.

**Effective-filter projection.** Every detail-shaped response (detail and
update) also carries `effective_filters`: one typed control per canonical filter
field, assembled from any stored `config.filters` declarations plus filters
bound to the dashboard, with normalized `options`/`default`. The field is `null`
for a package-bound dashboard, whose controls come from the managed package
binding, and on the admin dashboard list. `config` is served unchanged: the
projection is derived, never stored. The generic dashboard filter-binding routes
are retired, and a package-bound dashboard's controls are served by
[Managed Dashboard Query API](dashboards-managed-query-api.md).

---

### 3. Update Dashboard

Update an existing dashboard's **metadata only**. Requires edit permission on the
dashboard. The update is allowed on managed package-bound dashboards.

| Attribute      | Value                          |
| -------------- | ------------------------------ |
| **Method**     | `PUT`                          |
| **Path**       | `/api/v1/dashboards/:id`       |
| **Auth level** | Editor (or admin on dashboard) |

**Path parameters:**

| Parameter | Type   | Description        |
| --------- | ------ | ------------------ |
| `id`      | UUID   | Dashboard ID       |

**Request body:**

```json
{
  "name": "Updated Dashboard Name",
  "description": "Updated description"
}
```

Only `name` and `description` are accepted. Template structure — `config`,
`layout_id`, `template_release_id` and any other undeclared key — is owned by
package apply and is refused with a field-level RFC 9457 `422` because
`DashboardUpdate` is `extra="forbid"`.

**Response** (`200 OK`): Updated dashboard detail object.

**`name` is optional but not null.** Omit the field to keep the stored value
(patch semantics); an explicit `"name": null` is refused with a field-level `422`
because the column is `NOT NULL`. A supplied name follows the same 3..100
Unicode code-point rule as package creation and is stored verbatim. Because an
unchanged name may be omitted, a legacy row whose stored name falls outside that
rule can still receive an unrelated edit.

#### Closed write envelopes

The dashboard metadata write is closed at the top level. An undeclared key is
rejected with an RFC 9457 `application/problem+json` `422` that names the field,
never silently dropped:

| Family | Closed write models |
| ------ | ------------------- |
| Dashboard metadata | `DashboardUpdate` |
| Package apply | `DashboardPackageApplyRequest` |
| User | `UserCreateRequest`, `UserUpdateRequest`, `UserUpdateActiveRequest` |

Nested read data remains tolerant so stored presentation data round-trips. The
removed generic layout write (`LayoutCreate`, `LayoutUpdate`) and graph/filter/
processing-configuration writes are not HTTP surfaces; their shared services and
tables remain internal infrastructure only.

**Error responses:**

| Status | Condition                              | Detail                       |
| ------ | -------------------------------------- | ---------------------------- |
| `403`  | User lacks edit permission on dashboard  | `You don't have access to this dashboard` |
| `404`  | Dashboard not found                    | `Dashboard not found`        |
| `422`  | Validation error                       | Error message                |
| `422`  | Name outside 3..100 code points, explicit `null`, or an undeclared key (such as `config`, `layout_id`, `template_release_id`) | RFC 9457 problem naming the field |

---

### 4. Delete Dashboard

Delete a dashboard and its associated data. Requires admin permission on the
dashboard.

| Attribute      | Value                                      |
| -------------- | ------------------------------------------ |
| **Method**     | `DELETE`                       |
| **Path**       | `/api/v1/dashboards/:id`       |
| **Auth level** | Editor (admin permission on dashboard)    |

**Path parameters:**

| Parameter | Type   | Description        |
| --------- | ------ | ------------------ |
| `id`      | UUID   | Dashboard ID       |

**Response** (`204 No Content`)

**Error responses:**

| Status | Condition                              | Detail                       |
| ------ | -------------------------------------- | ---------------------------- |
| `403`  | User lacks admin permission on dashboard | `You don't have access to this dashboard` |
| `404`  | Dashboard not found                    | `Dashboard not found`        |

**Cascading effects:** Deleting a dashboard removes its associated graphs,
aggregated data, dashboard access entries, dashboard-filter links, and
processing configs (via `ON DELETE CASCADE`). These tables remain for shared
infrastructure and retained legacy history; their generic HTTP routes are
retired.

---

## Retired Generic Endpoints

The Generic product paths were retired with the template-only dashboard model.
Removed path templates answer `404`; `POST /api/v1/dashboards/` answers `405` on
the surviving collection path. No new `ErrorCode` was added and no removed route
exposes the shared tables or services.

| Removed surface | Paths |
| --------------- | ----- |
| Generic dashboard create | `POST /api/v1/dashboards/` |
| Dashboard graphs | `GET`/`POST /api/v1/dashboards/{dashboard_id}/graphs` |
| Dashboard filter bindings | `GET`/`POST /api/v1/dashboards/{dashboard_id}/filters`, `DELETE /api/v1/dashboards/{dashboard_id}/filters/{filter_id}` |
| Filter values | `GET /api/v1/dashboards/{dashboard_id}/filter-values` |
| Global graphs | `/api/v1/graphs/*` |
| Global layouts | `/api/v1/layouts/*` |
| Processing configuration | `/api/v1/processing-configs/{dashboard_id}` |
| Legacy upload and aggregate read | `/api/v1/upload/*`, `GET /api/v1/data/aggregated` |
| Processing logs | `/api/v1/admin/logs/*` |

The shared graph, layout, filter, processing-config, processing-log, data and
filter-value services remain route-less guarded internals for worker, query and
shared infrastructure. `/api/v1/filters` remains a placeholder module that
registers no route. See
[Dashboard Configuration API](dashboard-configuration-api.md) for the retired
configuration surface and the kept metadata/catalog contract.

---

## Dashboard Access Management

Managing access to a dashboard requires an `admin` permission on that dashboard or the `admin` role, which bypasses the per-dashboard check; an administrator who is neither owner nor grantee may manage access.

### 5. Grant Dashboard Access

| Attribute      | Value                                              |
| -------------- | -------------------------------------------------- |
| **Method**     | `POST`                                             |
| **Path**       | `/api/v1/dashboards/{dashboard_id}/access`         |
| **Auth level** | Owner or administrator                             |

**Request body:**

```json
{
  "user_id": "550e8400-e29b-41d4-a716-446655440000",
  "dashboard_id": "660e8400-e29b-41d4-a716-446655440001",
  "permission": "view"
}
```

**Response** (`200 OK`):

```json
{
  "message": "Access granted",
  "dashboard_id": "660e8400-e29b-41d4-a716-446655440001",
  "user_id": "550e8400-e29b-41d4-a716-446655440000",
  "permission": "admin"
}
```

**Valid permission levels:** `view`, `edit`, `admin` (defined by `DashboardPermission` StrEnum). The value is bound and stored under its lowercase enum label.

A grant for a `(user_id, dashboard_id)` pair that already exists **applies the requested permission**: the stored permission becomes the requested one and the response body carries it, so a re-grant of `admin` over an existing `view` returns `"permission": "admin"` and updates the stored row. This is a write, not a no-op.

The response echoes the **requested** permission, and that equals the stored value because the boundary rejects any other: the request model admits only `view`/`edit`/`admin`, so the echoed value is necessarily what the upsert wrote. This is a boundary guarantee, not a structural one — the handler cannot read the stored row back and does not claim to.

**Error responses:**

| Status | Condition                    | Detail                       |
| ------ | ---------------------------- | ---------------------------- |
| `403`  | Caller holds neither an `admin` grant on this dashboard nor the `admin` role | `You do not have admin access to this dashboard` |
| `404`  | Admitted caller (owner or administrator) and the dashboard does not exist | `Dashboard not found` |
| `422`  | `permission` outside `view` / `edit` / `admin` | `Request validation failed` |
| `422`  | dashboard_id mismatch        | `dashboard_id in body doesn't match URL` |

The absent-dashboard case is role-dependent: an admitted caller (owner or administrator) reaches the handler and receives `404` when the dashboard does not exist, while a caller outside the audience receives `403` whether or not the dashboard exists, because the admin-access gate runs before the handler body.

---

### 6. List Dashboard Access

| Attribute      | Value                                              |
| -------------- | -------------------------------------------------- |
| **Method**     | `GET`                                              |
| **Path**       | `/api/v1/dashboards/{dashboard_id}/access`         |
| **Auth level** | Owner or administrator                             |

**Query parameters:**

| Parameter | Type | Default | Bounds | Description |
| --------- | ---- | ------- | ------ | ----------- |
| `skip`    | int  | `0`     | `>= 0` | Records to skip (offset). |
| `limit`   | int  | `100`   | `1..1000` | Maximum records returned. |

**Response** (`200 OK`): List of access records with user_id, permission level. An admitted caller (owner or administrator) receives `200` with an empty list when the dashboard has no access records; a caller outside the audience receives `403` whether or not the dashboard exists.

**The empty-list-versus-forbidden distinction:** the audience check is the *only* thing that produces `403` here. Once a caller is inside the audience, the ACL read is always `200`, and an empty list means "this dashboard has no access rows", not "you may not see them". A `200 []` is therefore never an admission failure, and a caller that cannot see the records never receives an empty body in place of a refusal — it receives `403`. The status codes do not move with the row count.

**Error responses:**

| Status | Condition                    | Detail                       |
| ------ | ---------------------------- | ---------------------------- |
| `403`  | Caller holds neither an `admin` grant on this dashboard nor the `admin` role | `You do not have admin access to this dashboard` |

---

### 7. Revoke Dashboard Access

| Attribute      | Value                                              |
| -------------- | -------------------------------------------------- |
| **Method**     | `DELETE`                                           |
| **Path**       | `/api/v1/dashboards/{dashboard_id}/access/{user_id}` |
| **Auth level** | Owner or administrator                             |

**Response** (`200 OK`):

```json
{
  "message": "Access revoked successfully"
}
```

**Error responses:**

| Status | Condition                    | Detail                       |
| ------ | ---------------------------- | ---------------------------- |
| `403`  | Caller holds neither an `admin` grant on this dashboard nor the `admin` role | `You do not have admin access to this dashboard` |
| `404`  | No access record exists for this `(user_id, dashboard_id)` | `Access record not found`    |

---

## Managed Dashboard Query

Every product dashboard is created from a trusted template package and carries
an activated `dashboard.config.package_binding`. Data is read through the
server-calculated `POST /api/v1/dashboards/{dashboard_id}/package-query` API.
The complete managed contract — request and response bodies, per-chart
`metric_coverage`, chart states, applied timeout budgets, error responses, and
the operational consequence of a data-invalidating package upgrade — lives in
[Managed Dashboard Query API](dashboards-managed-query-api.md).

In one paragraph: every chart and option page belongs to one fresh
`REPEATABLE READ` snapshot of the activated definition and published data state;
SQL applies allowlisted filters, display-group folding, and additive reductions,
while the service calculates shares, duration-family ratios, AWW, and population
means from bounded, complete typed inputs. Each chart result may carry an optional
`metric_coverage` object counted in **source facts**, the same unit the worker
stores in `__mkobi_coverage.eligible_facts`. A data-invalidating upgrade — any
definition change that moves `data_contract_fingerprint`, of which moving the
processor version across the 1 ↔ 2 boundary is one instance, and the stored-grain
`source_channel` drop of [ADR-008](../90-adr/adr-008-theiss-row-reduction-grain-and-collapse.md)
another — withdraws the old aggregates: the apply is refused without
`acknowledge_data_invalidation`, and a read before the reset-and-re-import returns
`409 DASHBOARD_PACKAGE_DATA_INCOMPATIBLE`.

---

## Dashboard Package Catalog and Creation

Dashboard creation is template-only. The admin **Create Dashboard** dialog opens
the trusted template picker and submits one package apply request; there is no
blank-create or generic graph/layout/filter authoring path. The catalog and
apply endpoints live under `/api/v1/dashboards/packages` and are registered
**before** the dynamic `/dashboards/{dashboard_id}` route, so `packages` is never
parsed as a UUID.

### Catalog search

| Attribute      | Value                                        |
| -------------- | -------------------------------------------- |
| **Method**     | `GET`                                        |
| **Path**       | `/api/v1/dashboards/packages`                |
| **Auth level** | Admin (`AdminUser`; anonymous → 401, non-admin → 403) |

**Query parameters:**

| Parameter | Type | Default | Bounds | Description |
| --------- | ---- | ------- | ------ | ----------- |
| `q`       | str  | —       | `<= 200` | Case-insensitive substring match on the package **title** or **key**. |
| `offset`  | int  | `0`     | `>= 0`   | Rows to skip. |
| `limit`   | int  | `20`    | `1..100` | Page size. |

**Response** (`200 OK`, `DashboardPackageCatalogPage`):

```json
{
  "items": [{ "key": "theiss", "title": "Theiss", "version": "2.0.0" }],
  "total_count": 1,
  "offset": 0,
  "limit": 20
}
```

`total_count` is the number of *matching* packages before slicing, so a client can page with
`offset`/`limit`. Each item is a manifest-only projection (`key`, `title`, `version`); browsing
never loads the package's charts, metrics, filters, layout or processing documents. The picker
renders one page plus the current selection, so a large catalog costs a bounded number of rows.
The query key includes the session revision, the normalized search and the page offset, so a page
read under a previous session can never be shown in the next one.

### Preview a package

| Attribute      | Value                                                   |
| -------------- | ------------------------------------------------------- |
| **Method**     | `POST`                                                  |
| **Path**       | `/api/v1/dashboards/packages/{package_key}/preview`     |
| **Auth level** | Dashboard package guard (admin role or a grant)        |

**Request body** (`DashboardPackagePreviewRequest`; closed envelope): `{}` for a
new instance, or `{"dashboard_id": "<uuid>"}` to inspect how a package would
apply to an existing instance. Response (`200 OK`, `DashboardPackagePreview`)
reports the definition, binding and data state compatibility without persistent
writes.

### Create a dashboard instance from a package

| Attribute      | Value                                             |
| -------------- | ------------------------------------------------- |
| **Method**     | `POST`                                            |
| **Path**       | `/api/v1/dashboards/packages/{package_key}/apply` |
| **Auth level** | Dashboard package guard (admin role or a grant)   |

**Request body** (`DashboardPackageApplyRequest`; unknown keys are refused with `422` because the
boundary is `extra="forbid"`):

```json
{ "name": "Café Sales", "description": "Optional, max 200 characters" }
```

| Field         | Type   | Required | Bounds    | Description |
| ------------- | ------ | -------- | --------- | ----------- |
| `name`        | string | No       | 3..100    | Instance name (3..100 Unicode code points, stored verbatim; the same shared dashboard-name rule). Defaults to the package title. |
| `description` | string | No       | `<= 200`  | Instance description. |

**Creation-only semantics.** Omitting `dashboard_id` creates a **new** dashboard. Passing a
`dashboard_id` synchronizes an existing instance, and supplying `description` (even as `null`)
alongside it is refused with `422` (`"description can only be supplied when creating a new
instance"`); a description is creation metadata, and synchronization preserves the stored one. An
unknown key, layout, config or acknowledgment cannot be attached: the body carries only `name`
and `description`.

**Response** (`200 OK`, `DashboardPackageApplyResult`): the result already includes the full
binding, data state and preview. The creation UI projects only `dashboard_id` and navigates there;
it issues no follow-up detail request and no metadata update.

**Error responses:**

| Status | Condition | Detail |
| ------ | --------- | ------ |
| `409`  | A dashboard with the same name exists (`application/problem+json`, `DUPLICATE_RESOURCE`) | The unique `idx_dashboards_name` violation is translated; the whole apply is rolled back, leaving no orphan graphs or filters. |
| `422`  | Invalid body, `description` with `dashboard_id`, or an instance not bound to this package | Named `VALIDATION_ERROR`. |
| `403`  | Caller is not an admin and holds no grant | `PERMISSION_DENIED`. |

For callers that must not replay a mutation, send the apply once and treat a transport failure as
an **unknown** outcome (the dashboard may have been created) rather than retrying. The admin form
sets the client's `skipAuthRefresh` opt-out so a `401` cannot trigger the interceptor's
refresh-and-replay.

---

## Data Access Pattern

The legacy `GET /api/v1/data/aggregated` aggregate read was retired with the
Generic dashboard paths and answers `404`. Every product dashboard is
package-bound, so its single data read is
`POST /api/v1/dashboards/{dashboard_id}/package-query`, and all data writes go
through the managed ingestion-batch routes. The frontend `DashboardView` renders
`ManagedDashboardView` only; a stored row without a trusted template binding
fails closed with a configuration error instead of a legacy generic view. See
[Managed Dashboard Query API](dashboards-managed-query-api.md) for the complete
request/response contract and [Processing API](../03-processing/processing-api.md)
for the ingestion-batch write path.

The dashboard view issues **one** coherent managed query for the whole dashboard:
every requested chart and contextual option page is computed inside one
`REPEATABLE READ` snapshot. There is no per-graph fan-out and no client-side
filter-value fetch.

---

## UI Page References

The following frontend pages consume the dashboards API:

| UI Page                        | Path                    | Key Endpoints Used                                      |
| ------------------------------ | ----------------------- | ------------------------------------------------------- |
| Dashboard List                 | `/dashboards`           | `GET /api/v1/dashboards/my`                             |
| Dashboard View                 | `/dashboard/:id`        | `GET /api/v1/dashboards/:id`, `POST /api/v1/dashboards/:id/package-query`, managed ingestion-batch routes |
| Admin Dashboard Management     | `/admin`                | Dashboard list/detail/metadata update/delete, package catalog/preview/apply |

### Dashboard List Page (`/dashboards`)

- Opens after successful login
- Displays dashboards in a sortable DataGrid table (ID, Name, Created columns)
- Clicking a row navigates to `/dashboard/:id`
- Shows empty state when user has no dashboard access
- Redirects to `/login` if the session is expired

### Dashboard View Page (`/dashboard/:id`)

- Loads dashboard metadata and routes a dashboard with a trusted
  `config.package_binding` to `ManagedDashboardView`
- A row without a trusted template binding fails closed with the
  `DASHBOARD_UNBOUND_MESSAGE` configuration error; there is no
  `UnmanagedDashboardView`
- Renders the template's charts and contextual filter controls from the managed
  package-query response
- Upload uses `ManagedBatchUploadModal` over the managed ingestion-batch routes;
  after batch completion the managed query is refreshed

---

## Access Control

All dashboard-related endpoints enforce access control:

- **Dashboard endpoints:** Users must have an entry in `dashboard_access` for the requested dashboard
- **Managed query and ingestion routes:** Access to the dashboard is resolved before any chart calculation or batch operation; package creation is gated by the dashboard package guard
- **Generic graph, layout, filter, filter-value, processing-config, upload and log reads:** retired; they are not HTTP surfaces and are not reachable through the API

The `check_dashboard_access` function verifies the user's permission against the `dashboard_access` table for the specific dashboard resource being accessed.

---

## Cross-References

- [Database Schema](../09-database/schema-core.md) — Table definitions for `dashboards`, `layouts`, `graphs`, `filters`, `dashboard_access`, `dashboard_filters`, `processing_configs`, `aggregated_data` and the retained legacy tables
- [Access Control](../08-security/access-control.md) — Dashboard-level permission enforcement
- [Processing API](../03-processing/processing-api.md) — Managed ingestion-batch writes and processing lifecycle
- [Security Overview](../08-security/) — CORS, rate limiting, credential enforcement
- [Frontend Pages](../07-frontend/pages.md) — UI pages consuming the dashboards API
- [Managed Dashboard Query API](dashboards-managed-query-api.md) — the full managed package-query contract, per-chart `metric_coverage`, and the data-invalidating upgrade runbook
- [Database Enums](../09-database/enums.md) — `GraphType`, `FilterType`, and managed-query StrEnums (`DashboardQueryGroupKind`, `DashboardQueryRowStatus`, `DashboardQueryCoverage`, `DashboardQueryValueReason`)
- [Configuration](../06-backend/configuration.md) — managed-query work deadline and shared teardown-grace settings
- [Error Format](../08-security/error-format.md) — RFC 9457 error codes, including `DASHBOARD_PACKAGE_GENERATION_CONFLICT` and `DASHBOARD_PACKAGE_DATA_INCOMPATIBLE`
