---
id: dashboards-api
domain: dashboards
tags:
  - dashboards
  - layouts
  - graphs
  - filters
  - crud
  - access-control
  - data-access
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

The dashboards API provides CRUD operations for dashboards, layouts, graphs, and filters. It also serves aggregated data for visualization. All endpoints are part of the `/api/v1` route group.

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

**Effective-filter projection.** Every detail-shaped response (detail, create and
update) also carries `effective_filters`: one typed control per canonical filter
field, assembled from the stored `config.filters` declarations plus the filters
bound to the dashboard, with normalized `options`/`default`. `origins` names the
inputs that produced a control (`["config"]`, `["binding"]`, or both), so
config-only, binding-only and matching fields are distinguishable by field. A
declared field is published even when no graph groups on it. `conflicts` reports
a field an operator must reconcile — `reason` is one of
`filter_type_not_evaluable`, `conflicting_declarations`, `conflicting_bindings`
(a blocking conflict publishes no control) or `duplicate_bindings` (advisory,
reported alongside the renderable definition) — and never fails the read. The
field is
`null` for a package-bound dashboard, whose controls come from the managed
package binding, and on the admin dashboard list. `config` is served unchanged:
the projection is derived, never stored, and
`GET /api/v1/dashboards/{dashboard_id}/filters` still returns filter IDs only.

**Filter readiness.** Each published definition also carries `availability` and,
when unavailable, `unavailable_reason`:

| `availability` | Meaning | Aggregate read |
| --- | --- | --- |
| `ready` | The canonical field is addressable in the stored rows. | Filtered reads are served (a value with no matches is an ordinary empty chart). |
| `unavailable` | Stored rows exist but the field cannot be addressed yet. `unavailable_reason` is `dimension_absent` or `generation_mixed`. | A filtered read is refused with `409 DASHBOARD_FILTER_DIMENSION_UNAVAILABLE`. |
| `no_data` | The dashboard has no stored rows at all. | Ordinary zero-row answer; never a conflict. |

Readiness is derived per request — the published option vocabulary first, as one
grouped `filter_name IN (...)` statement served for every submitted field from
the index-only `idx_dashboard_filter_values_lookup` path (flat in the number of
controls), then one aggregate presence statement for each field that vocabulary
is silent about — so no rebuild-invalidation protocol exists on the server.
The detail projection and the aggregate boundary are one rule: the
`availability` a client renders is exactly the answer a direct API client
receives. The unfiltered read of the same dashboard is never affected, and a
package-bound dashboard keeps its
[package-query refusal](#managed-dashboard-query) rather than a dimension
refusal.

---

### 3. Create Dashboard

Create a new dashboard. Admin only.

| Attribute      | Value                          |
| -------------- | ------------------------------ |
| **Method**     | `POST`                         |
| **Path**       | `/api/v1/dashboards/`          |
| **Auth level** | Admin                          |

**Request body:**

```json
{
  "name": "Marketing Dashboard",
  "description": "Marketing campaign metrics",
  "layout_id": "660e8400-e29b-41d4-a716-446655440001"
}
```

| Field         | Type            | Description                                              |
| ------------- | --------------- | -------------------------------------------------------- |
| `name`        | `string`        | Dashboard name (required, unique). **3..100 Unicode code points**, stored verbatim; a supplementary character counts once. |
| `description` | `string`        | Optional dashboard description.                          |
| `layout_id`   | `UUID`          | Optional associated layout.                              |

`DashboardCreate` is a **closed write envelope**: `extra="forbid"` refuses an undeclared
top-level key with an RFC 9457 `422` that names the offending field. Only the nested
`config` object (`filters`, `charts`, `aggregations`) and the read shape stay tolerant,
because they carry extension data.

The created row also carries a `created_by` column (`UUID REFERENCES users(id) ON DELETE SET NULL`, nullable — see [Database Schema](../09-database/schema-core.md)). It is **server-set**: the service records the authenticated caller's id as `created_by`; it is **not** a client-supplied request field. **`created_by` records authorship and confers no access.** A user with no `dashboard_access` grant row for the dashboard cannot read it even if they created it, and a later administrator may revoke the creator's grant. The creator's readable access at creation time comes from the explicit `dashboard_access` row the service grants, not from `created_by`.

**Response** (`201 Created`): Dashboard detail object.

**Error responses:**

| Status | Condition                    | Detail                       |
| ------ | ---------------------------- | ---------------------------- |
| `403`  | Caller is not admin          | Forbidden                    |
| `409`  | Duplicate name               | `DUPLICATE_RESOURCE`         |
| `422`  | Name outside 3..100 code points, or an undeclared top-level key | RFC 9457 problem naming the field |

---

### 4. Update Dashboard

Update an existing dashboard. Requires edit permission on the dashboard.

| Attribute      | Value                          |
| -------------- | ------------------------------ |
| **Method**     | `PUT`                          |
| **Path**       | `/api/v1/dashboards/:id`       |
| **Auth level** | Editor (or admin on dashboard)  |

**Path parameters:**

| Parameter | Type   | Description        |
| --------- | ------ | ------------------ |
| `id`      | UUID   | Dashboard ID       |

**Request body:**

```json
{
  "name": "Updated Dashboard Name",
  "description": "Updated description",
  "layout_id": "660e8400-e29b-41d4-a716-446655440001"
}
```

**Response** (`200 OK`): Updated dashboard detail object.

**`name` is optional but not null.** Omit the field to keep the stored value (patch
semantics); an explicit `"name": null` is refused with a field-level `422` because the
column is `NOT NULL`. A supplied name follows the same 3..100 Unicode code-point rule
as creation and is stored verbatim. Because an unchanged name may be omitted, a legacy
row whose stored name falls outside that rule can still receive an unrelated edit.

`DashboardUpdate` is also `extra="forbid"`: an undeclared top-level key is a `422`.
Only nested `config` data (`filters`, `charts`, `aggregations`, presentation settings)
stays open for extension.

#### Closed write envelopes

The dashboard, layout and user write families are closed at the top level. An
undeclared key is rejected with an RFC 9457 `application/problem+json` `422` that names
the field, never silently dropped:

| Family | Closed write models |
| ------ | ------------------- |
| Dashboard | `DashboardCreate`, `DashboardUpdate` |
| Layout | `LayoutCreate`, `LayoutUpdate` |
| User | `UserCreateRequest`, `UserUpdateRequest`, `UserUpdateActiveRequest` |

Nested extension data remains tolerant, so stored presentation data round-trips: the
dashboard `config` maps (filters, charts, settings), the layout `definition`, and every
read model accept keys this service does not interpret. See
[Layout Endpoints](dashboard-configuration-api.md#layout-endpoints) for the layout
field rules.

**Error responses:**

| Status | Condition                              | Detail                       |
| ------ | -------------------------------------- | ---------------------------- |
| `403`  | User lacks edit permission on dashboard  | `You don't have access to this dashboard` |
| `404`  | Dashboard not found                    | `Dashboard not found`        |
| `422`  | Validation error                       | Error message                |
| `422`  | Name outside 3..100 code points, explicit `null`, or an undeclared key | RFC 9457 problem naming the field |

---

### 5. Delete Dashboard

Delete a dashboard and all associated data (graphs, aggregated data, access entries). Requires admin permission on the dashboard.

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

**Cascading effects:** Deleting a dashboard removes all associated graphs, aggregated data, dashboard access entries, dashboard-filter links, and processing configs (via `ON DELETE CASCADE`).

---

## Layout Endpoints

See [Layout Endpoints](dashboard-configuration-api.md#layout-endpoints) for the configuration API.

<a id="6-list-layouts"></a> <a id="7-get-layout-detail"></a> <a id="8-create-layout"></a> <a id="9-update-layout"></a> <a id="10-delete-layout"></a>

## Graph Endpoints

See [Graph Endpoints](dashboard-configuration-api.md#graph-endpoints) for the configuration API.

<a id="11-list-graphs"></a> <a id="12-get-graph-detail"></a> <a id="13-create-graph"></a> <a id="14-update-graph"></a> <a id="15-delete-graph"></a>

## Graph Types

See [Graph Types](dashboard-configuration-api.md#graph-types) for the configuration API.

<a id="graph-features"></a>

## Filter Endpoints

See [Filter Endpoints](dashboard-configuration-api.md#filter-endpoints) for the configuration API.

<a id="16-list-filters"></a> <a id="17-get-filter-detail"></a> <a id="18-create-filter"></a> <a id="19-update-filter"></a> <a id="20-delete-filter"></a>

## Filter Types

See [Filter Types](dashboard-configuration-api.md#filter-types) for the configuration API.

<a id="filter-value-source"></a> <a id="backend-implementation"></a>

## Filter Values Endpoint

See [Filter Values Endpoint](dashboard-configuration-api.md#filter-values-endpoint) for the configuration API.

<a id="32-get-filter-values"></a>

## Processing Config Endpoints

See [Processing Config Endpoints](dashboard-configuration-api.md#processing-config-endpoints) for the configuration API.

<a id="21-get-processing-config"></a> <a id="22-update-processing-config"></a> <a id="23-delete-processing-config"></a>

---

## Dashboard Access Management

Managing access to a dashboard requires an `admin` permission on that dashboard or the `admin` role, which bypasses the per-dashboard check; an administrator who is neither owner nor grantee may manage access.

### 24. Grant Dashboard Access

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

### 25. List Dashboard Access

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

### 26. Revoke Dashboard Access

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

## Dashboard-Filter Binding

Filters are linked to dashboards via the `dashboard_filters` many-to-many join table. Bound filters appear on the dashboard's filter panel.

### 27. Bind Filter to Dashboard

| Attribute      | Value                                              |
| -------------- | -------------------------------------------------- |
| **Method**     | `POST`                                             |
| **Path**       | `/api/v1/dashboards/{dashboard_id}/filters`        |
| **Auth level** | Dashboard admin (an `admin` grant on this dashboard, or the `admin` role) |
| **Query param**| `filter_id` — UUID of the filter to bind           |

A caller outside that audience receives `403` whether or not the dashboard and filter exist, because the dashboard admin gate runs before the handler body.

**Response** (`200 OK`):

```json
{
  "message": "Filter bound to dashboard",
  "bound": true
}
```

**Error responses:**

| Status | Condition                    | Detail                       |
| ------ | ---------------------------- | ---------------------------- |
| `403`  | Caller holds neither an `admin` grant on this dashboard nor the `admin` role | `You do not have admin access to this dashboard` |
| `404`  | Dashboard not found          | `Dashboard not found`        |
| `404`  | Filter not found             | `Filter not found`           |

---

### 28. Unbind Filter from Dashboard

| Attribute      | Value                                              |
| -------------- | -------------------------------------------------- |
| **Method**     | `DELETE`                                           |
| **Path**       | `/api/v1/dashboards/{dashboard_id}/filters/{filter_id}` |
| **Auth level** | Dashboard admin (an `admin` grant on this dashboard, or the `admin` role) |

A caller outside that audience receives `403` whether or not the dashboard exists, because the dashboard admin gate runs before the handler body.

**Response** (`200 OK`):

```json
{
  "message": "Filter unbound from dashboard"
}
```

**Error responses:**

| Status | Condition                    | Detail                       |
| ------ | ---------------------------- | ---------------------------- |
| `403`  | Caller holds neither an `admin` grant on this dashboard nor the `admin` role | `You do not have admin access to this dashboard` |
| `404`  | Dashboard not found          | `Dashboard not found`        |
| `404`  | Filter not bound to the dashboard | `Filter not bound to this dashboard` |

---

### 29. List Dashboard Filters

| Attribute      | Value                                              |
| -------------- | -------------------------------------------------- |
| **Method**     | `GET`                                              |
| **Path**       | `/api/v1/dashboards/{dashboard_id}/filters`        |
| **Auth level** | Any authenticated user (with dashboard access)     |

**Query parameters:**

| Parameter | Type | Default | Bounds | Description |
| --------- | ---- | ------- | ------ | ----------- |
| `skip`    | int  | `0`     | `>= 0` | Records to skip (offset). |
| `limit`   | int  | `100`   | `1..1000` | Maximum records returned. |

**Response** (`200 OK`): List of filter IDs bound to the dashboard.

---

## Dashboard Graph Endpoints

In addition to the global graph endpoints, graphs can be created and listed via dashboard-scoped endpoints.

### 30. Create Graph for Dashboard

| Attribute      | Value                                              |
| -------------- | -------------------------------------------------- |
| **Method**     | `POST`                                             |
| **Path**       | `/api/v1/dashboards/{dashboard_id}/graphs`         |
| **Auth level** | Dashboard admin (an `admin` grant on this dashboard, or the `admin` role) |

A caller outside that audience receives `403` whether or not the dashboard exists, because the dashboard admin gate runs before the handler body.

**Request body:** Same structure as global Create Graph.

**Response** (`201 Created`): Graph object.

**Error responses:**

| Status | Condition                    | Detail                       |
| ------ | ---------------------------- | ---------------------------- |
| `403`  | Caller holds neither an `admin` grant on this dashboard nor the `admin` role | `You do not have admin access to this dashboard` |
| `409`  | Duplicate name in dashboard  | `Conflict: graph creation failed` |

---

### 31. List Graphs for Dashboard

| Attribute      | Value                                              |
| -------------- | -------------------------------------------------- |
| **Method**     | `GET`                                              |
| **Path**       | `/api/v1/dashboards/{dashboard_id}/graphs`         |
| **Auth level** | Any authenticated user (with dashboard access)     |

**Query parameters:**

| Parameter | Type | Default | Bounds | Description |
| --------- | ---- | ------- | ------ | ----------- |
| `skip`    | int  | `0`     | `>= 0` | Records to skip (offset). |
| `limit`   | int  | `100`   | `1..1000` | Maximum records returned. |

**Response** (`200 OK`): List of graph objects for the dashboard.

---

## Managed Dashboard Query

An activated `dashboard.config.package_binding` selects the server-calculated
`POST /api/v1/dashboards/{dashboard_id}/package-query` API instead of the legacy
`GET /data/aggregated` read, which answers `409 DASHBOARD_PACKAGE_QUERY_REQUIRED`
for such a dashboard. The complete managed contract — request and response
bodies, per-chart `metric_coverage`, chart states, applied timeout budgets, error
responses, and the operational consequence of a data-invalidating package upgrade
— lives in [Managed Dashboard Query API](dashboards-managed-query-api.md).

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

The admin **Create Dashboard → From package** mode is backed by two endpoints. Both live under
`/api/v1/dashboards/packages` and are registered **before** the dynamic `/dashboards/{dashboard_id}`
route, so `packages` is never parsed as a UUID.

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
| `name`        | string | No       | 3..100    | Instance name (3..100 Unicode code points, stored verbatim; the same shared rule as Create Dashboard). Defaults to the package title. |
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

This section describes unmanaged dashboards; managed packages use the
[managed query contract](dashboards-managed-query-api.md). A package-bound dashboard is
refused by `GET /data/aggregated` with `409 DASHBOARD_PACKAGE_QUERY_REQUIRED` — its
retained rows carry a chart result and coverage that the flat scalar body cannot
express.

Aggregated data is served through the data endpoints (see [Data API](../03-processing/processing-api.md) and [Data Flow](../00-overview/data-flow.md)). The typical flow:

```
Browser                          FastAPI                     PostgreSQL
  │                                │                           │
  │  GET /data/aggregated          │                           │
  │  ?dashboard_id=:id             │                           │
  │  &filters=...                  │                           │
  │  (graph_id omitted)            │                           │
  │ ──────────────────────────────►│                           │
  │                                │  Check dashboard access   │
  │                                │  Apply filters (JSONB)    │
  │                                │  SELECT dims, metrics     │
  │                                │  FROM aggregated_data     │
  │                                │  WHERE dashboard_id = :id │
  │                                │  ORDER BY id LIMIT ...    │
  │                                │──────────────────────────►│
  │                                │                           │
  │                                │  { dims: {...},           │
  │                                │    metrics: {...} }[]     │
  │                                │◄──────────────────────────│
  │  200 OK                        │                           │
  │  {graphs:[...], total_rows,    │                           │
  │   truncated}                   │                           │
  │ ◄──────────────────────────────│                           │
  │                                │                           │
  │  Plotly.js renders chart       │                           │
```

The dashboard view issues **one** request for the whole dashboard with
`graph_id` **absent** — there is no per-graph fan-out (`DP-13-A`). The
`graph_id` parameter remains accepted by the endpoint but the client never sends
it; each chart reads its own graph out of the single bounded response.

---

### Aggregate read bounds and the truncation contract

The aggregate read is **bounded** and served set-based. An uncapped read was the
defect; the shipped read returns at most the two caps below from **one** page
statement and materialises no aggregate ORM entity, so the delivered cost is the
served JSON plus one flat row tuple per returned row — not the pre-fix per-row
entity graph. The earlier "3,402 B/row, 1 GiB between 250k and 300k rows"
arithmetic priced that removed eager cascade and is retired.

Two settings bound it (`src/mkobi/config.py`, `DataSettings`):

| Setting | Default | Meaning |
| --- | --- | --- |
| `DATA__MAX_ROWS_PER_GRAPH` | `2000` | Rows returned for one graph in one response. |
| `DATA__MAX_ROWS_TOTAL` | `20000` | Rows returned across the whole dashboard response. |
| `DATA__MAX_GRAPHS_PER_DASHBOARD` | `50` | Maximum number of stored graph rows one dashboard may hold. A chart may share a stored graph, so the chart count can exceed the row count (Theiss: 11 charts, 8 rows). Bounds the all-graphs read's plan/subplan count and its per-request latency, and is enforced before a chart is created or imported that would add a row. |

**One page statement.** The filtered per-chart counts and the bounded rows are
read by a single statement, so they come from the same snapshot. Each chart's
allocation is derived in ascending `Graph.id` order from its true filtered count,
its per-graph cap and the budget the preceding charts consumed; a chart holding
fewer rows than its cap does not reserve the difference. A chart whose allocation
is exhausted still appears, in its original position, with its true filtered
`total_rows` and an empty `data` — no chart is dropped, and `rows_truncated` is
always `total_rows > returned_rows`.

**Derivation (measured).** Measured **2026-12-07**, revision **`f0259b43`**,
against the local dev stack on a production-shaped dataset: one dashboard,
**10 charts**, **2,000 aggregate rows per chart** (2,000 distinct synthetic
dimension values), **20,000 rows total** — exactly the per-chart and dashboard
caps. Every aggregate row was produced through the normal upload endpoint and the
single worker's rebuild; none was hand-inserted. Reproduce with
`.ai/tools/load_profile.py` after seeding the same shape.

| Measurement | Value |
| --- | --- |
| `GET /api/v1/data/aggregated` p50 / p95 (20 samples) | `754 ms` / `954 ms` |
| Served payload, 20,000 rows | `1,060,569 B` ≈ `1.01 MiB` (`53.0 B/row`) |
| `GET /api/v1/layouts` p50 / p95 | `60.3 ms` / `72.5 ms` |
| `GET /api/v1/upload/status/{id}` p50 / p95 (`404`) | `68.4 ms` / `79.5 ms` |
| `GET …/ingestion-batches/capabilities` p50 / p95 | `64.1 ms` / `69.1 ms` (`422 A managed dashboard is required`; this dashboard is legacy) |
| `POST /api/v1/upload/{id}` burst p50 / p95 (8 requests, concurrency 4) | `14,214 ms` / `15,650 ms` |
| Returned rows across 20 reads | `400,000` (`20 × 20,000`) |
| Scanned-row delta (`pg_stat_user_tables`) | `1,281,610` |
| PostgreSQL connection high-water (workload) | `6` |
| App resident memory (`docker stats`) | `430.7 MiB` |
| Queue depth / oldest wait after the run | `4` / `0.654 s` |
| Refusals (`429` / `503` / `413`) | `0` / `0` / `0` |
| Storage headroom (host volume filesystem) | `94.5 GiB` free of `419.5 GiB` |
| `queries/request` | `unavailable: pg_stat_statements is not installed` |

A concurrent-startup variant (app and the single RQ worker force-recreated
together, then a 4-read / 4-upload burst once healthy) reached a PostgreSQL
connection high-water of **4**, with the app healthy after **15.76 s** — the
PERF-206 envelope evidence for plan 10. A package-bound managed dashboard was not
provisioned for this run, so the managed capabilities success path is
`unavailable: no managed dashboard provisioned`; the legacy-dashboard `422`
above is what that endpoint returns for an unmanaged dashboard.

The defaults are **kept**: at the measured shape a full cap-sized response is
about one MiB of JSON with a sub-second p95, and the two caps bound both the
per-chart payload and the whole response. The figures describe the measured
shape, not an arbitrary row width; a deployment whose rows are materially wider
should re-measure before raising a cap.

**Truncation is visible, never silent.** The response reports the true,
untruncated counts alongside the bounded rows:

```json
{
  "graphs": [
    {
      "graph_id": "…",
      "type": "bar",
      "name": "Sales by Category",
      "data": [ {"category": "A", "revenue_sum": 1000} ],
      "metrics": ["revenue_sum"],
      "dimensions": ["category"],
      "returned_rows": 1,
      "total_rows": 5000,
      "rows_truncated": true,
      "layout": null,
      "config": {"x": "category", "metrics": ["revenue"]}
    }
  ],
  "total_rows": 5000,
  "truncated": true
}
```

- `GraphDataResponse.returned_rows` — the number of rows the server placed in
  `data`. The lower bound of "Showing N of M" renders from this field
  (`DP-13-C`): a client-side `data.length` would stop describing what the
  server sent once the client transforms the array. **Mandatory**.
- `GraphDataResponse.total_rows` — the graph's true row count, from a
  `COUNT(*)` query, never the length of the bounded page. **Mandatory**
  (`DP-11-B`).
- `GraphDataResponse.rows_truncated` — true exactly when `data` holds fewer
  rows than `total_rows`.
- `GraphDataResponse.metrics` / `.dimensions` — the **served, post-alias** column
  names actually present on the served rows, in first-seen order. Optional with an
  empty default, so neither is in the OpenAPI `required` list. These are **not**
  `config["metrics"]` / `config["x"]`, which are the operator's pre-alias input; a
  client reading the served names applies no `_{metric_agg}` suffix rule to them.
- `GraphDataResponse.layout` — the graph's served layout. The nested
  `config["layout"]` is authoritative; the legacy top-level `config["title"]` and
  `config["showlegend"]` are lifted **only** when the corresponding nested
  member is absent, so an explicit nested `showlegend: false` or `title: ""`
  wins. Config-level `xaxis` / `yaxis` are never lifted. `null` when there is no
  nested layout and no liftable fallback. The stored `config` is served
  unchanged in `GraphDataResponse.config`.
- `GraphDataResponse.config` — the graph's stored `config` object, unchanged.
- `AggregatedDataResponse.total_rows` — the dashboard-wide true row count.
- `AggregatedDataResponse.truncated` — true when any graph was bounded.

When the dashboard-wide budget is exhausted, the remaining graphs still appear
in the response with their counts and an empty `data` list. Which rows come
back is **deterministic**: the `ORDER BY aggregated_data.id` order is
preserved, so identical requests return the identical slice. The graphs are
iterated in ascending `Graph.id` order, so which graphs retain rows under the
shared `max_rows_total` budget — and therefore which are truncated when it is
exhausted — is itself stable across identical requests (DP-108). The server does
**not** aggregate to fit the cap — the row content and its shape are unchanged;
only the number of rows is bounded. The client renders "Showing N of M" from
the server's `returned_rows`/`total_rows`/`rows_truncated` fields (`DP-13-C`),
not from any client-side count.

**Graph-row ceiling and the drift refusal.** `DATA__MAX_GRAPHS_PER_DASHBOARD`
bounds the stored **graph rows** a dashboard may hold, not its charts: several
charts may share one stored graph
([ADR-006](../90-adr/adr-006-graph-identity-and-shared-host-graphs.md)), so a
dashboard can legitimately show more charts than it holds rows (Theiss: 11
charts, 8 rows). Both creation routes and package apply refuse a result that
would add a row above the ceiling with `409 DASHBOARD_CHART_LIMIT_EXCEEDED`. A
dashboard that already holds more graph rows than the ceiling — externally
drifted data — is refused on the all-graphs read with
`500 DASHBOARD_CHART_LIMIT_DRIFT`, an RFC 9457 problem whose `details` carry
`observed_at_least`, `ceiling` and a recovery hint. The refusal runs before any
aggregate statement and does not list the graphs. The single-graph read
(`?graph_id=`) is never ceiling-checked: it, and graph management
(`GET`/`DELETE /api/v1/graphs`), are the recovery paths until the excess rows are
removed — removing the chart or charts that use an excess row removes the row.

---

### Filter payload bounds (`PRF-5`)

The `filters` query parameter is a JSON-encoded object. Each key becomes one
predicate on `aggregated_data.dims` in the aggregate query, and nothing previously
bounded its width, so any caller could make the planner build an arbitrarily large
predicate set. The application now validates the payload against four bounds
(`src/mkobi/models/data.py`, `AggregatedFiltersRequest`):

| Bound | Value | Constant |
| --- | --- | --- |
| Filter keys | 20 | `MAX_FILTER_KEYS` |
| Key-name length | 64 characters | `MAX_FILTER_KEY_LENGTH` |
| Value length | 256 characters **per element** | `MAX_FILTER_VALUE_LENGTH` |
| Serialised payload | 4 KB | `MAX_FILTER_PAYLOAD_BYTES` |

**Derivation.** Phase-1 measurement found that query *execution* time stays in
a 16.4–33.1 ms band regardless of key count, with the plan node staying
`Index Scan` at every key count; it is *planning* time that grows — 0.889 ms at
zero keys to 37.971 ms at one thousand keys (43×). Bounding the payload is
therefore about the plan, not the scan: 20 keys with realistic key/value
lengths holds planning time to roughly 1.6 ms instead of the 38 ms a thousand
keys produce. The edge applies nginx's default 8 KB request-line limit (no
`large_client_header_buffers` directive exists repository-wide), so a payload
that reaches the application is already under ~8 KB; 20 keys sit comfortably
inside that ceiling. The bound is enforced in the application layer, not at the
proxy.

A payload that violates any bound is rejected with the same RFC 9457
`VALIDATION_ERROR` (HTTP `422`) as malformed JSON, raised through
`AppException`. The length bound is measured **element-wise** for a list value
rather than through the scalar `len(str(value))` branch: it *attributes* the
violation, naming the offending key and the offending element's length, and it
*widens* acceptance for multi-element lists the scalar branch used to refuse.
No per-key element-count bound is applied — a list compiles to **one** membership
predicate regardless of length, so the plan-time rationale does not apply, and
the payload-size bound already caps the total element count.

### Filter values: membership and admissibility

A value may be a **scalar** or a **`list[str]`**, and the two are decided in two
different layers:

- **Shape**, in `AggregatedFiltersRequest`: the union above. A payload that violates
  the union is a `422`.
- **Admissibility**, in `DataService.validate_filter_values`: whether the *declared
  type* of the submitted key can evaluate the value at all. A `range`-declared key is
  refused **by name** whatever the shape; a `list` is refused **by name** on any key
  not declared `multiselect`. The same boundary refuses a submitted field whose
  stored rows cannot address it yet with `409 DASHBOARD_FILTER_DIMENSION_UNAVAILABLE`
  (`details.state` is `dimension_absent` or `generation_mixed`; the remedy is
  re-running processing). That refusal is scoped to standalone dashboards: a
  package-bound dashboard answers its package-query refusal instead, and an
  unfiltered request is never refused by it.

A **list** means *membership*: the returned rows are the union over the listed values.
An **empty list** imposes **no** constraint and returns everything. A **scalar**
filter's behaviour is unchanged. A value is bounded per element; the whole payload
remains bounded.

The complete admissibility table, the RFC 9457 refusal shape, and the **bound** — a
two-string value on a dashboard that declares no filters is permitted and matched as a
membership test, because it is indistinguishable on the wire from a legitimate
two-value multiselect and is unreachable from anything the application produces — are
stated once in [Processing API → Filter values and admissibility](../03-processing/processing-api.md#filter-values-and-admissibility). That bound is **not** a claim that the retired `range` hole is closed.

---

## UI Page References

The following frontend pages consume the dashboards API:

| UI Page                        | Path                    | Key Endpoints Used                                      |
| ------------------------------ | ----------------------- | ------------------------------------------------------- |
| Dashboard List                 | `/dashboards`           | `GET /api/v1/dashboards/my`                             |
| Dashboard View                 | `/dashboard/:id`        | `GET /api/v1/dashboards/:id`, `GET /api/v1/data/aggregated`, `POST /api/v1/upload/:dashboard_id` |
| Admin Dashboard Management     | `/admin`                | CRUD endpoints for dashboards, layouts, graphs, filters |

### Dashboard List Page (`/dashboards`)

- Opens after successful login
- Displays dashboards in a sortable DataGrid table (ID, Name, Created columns)
- Clicking a row navigates to `/dashboard/:id`
- Shows empty state when user has no dashboard access
- Redirects to `/login` if the session is expired

### Dashboard View Page (`/dashboard/:id`)

- Displays the dashboard title, description, and filter panel
- Renders charts in a grid layout using Plotly.js React
- Upload button visible for `admin` and `editor` roles; opens UploadModal dialog (no page navigation)
- Filters panel dynamically renders controls based on filter configuration
- An edit stages a local draft; **Apply** triggers new data requests with the
  updated filter parameters, and **Discard** returns the draft to the applied
  selection
- After upload completion, dashboard data refreshes automatically

---

## Access Control

All dashboard-related endpoints enforce access control:

- **Dashboard endpoints:** Users must have an entry in `dashboard_access` for the requested dashboard
- **Graph endpoints:** Graph definitions are filtered by dashboard access
- **Filter endpoints:** Filters are only returned if the user has access to the associated dashboard

The `check_dashboard_access` function verifies the user's permission against the `dashboard_access` table for the specific dashboard resource being accessed.

---

## Cross-References

- [Database Schema](../09-database/schema-core.md) — Table definitions for `dashboards`, `layouts`, `graphs`, `filters`, `dashboard_access`, `dashboard_filters`, `processing_configs`, `aggregated_data`
- [Access Control](../08-security/access-control.md) — Dashboard-level permission enforcement
- [Processing API](../03-processing/processing-api.md) — Upload, processing triggers, and aggregated data retrieval
- [Security Overview](../08-security/) — CORS, rate limiting, credential enforcement
- [Frontend Pages](../07-frontend/pages.md) — UI pages consuming the dashboards API
- [Managed Dashboard Query API](dashboards-managed-query-api.md) — the full managed package-query contract, per-chart `metric_coverage`, and the data-invalidating upgrade runbook
- [Database Enums](../09-database/enums.md) — `GraphType`, `FilterType`, and managed-query StrEnums (`DashboardQueryGroupKind`, `DashboardQueryRowStatus`, `DashboardQueryCoverage`, `DashboardQueryValueReason`)
- [Configuration](../06-backend/configuration.md) — managed-query work deadline and shared teardown-grace settings
- [Error Format](../08-security/error-format.md) — RFC 9457 error codes, including `DASHBOARD_PACKAGE_GENERATION_CONFLICT` and `DASHBOARD_PACKAGE_DATA_INCOMPATIBLE`
