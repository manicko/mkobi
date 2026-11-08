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
| `name`        | `string`        | Dashboard name (required, unique).                       |
| `description` | `string`        | Optional dashboard description.                          |
| `layout_id`   | `UUID`          | Optional associated layout.                              |

The created row also carries a `created_by` column (`UUID REFERENCES users(id) ON DELETE SET NULL`, nullable — see [Database Schema](../09-database/schema-core.md)). It is **server-set**: the service records the authenticated caller's id as `created_by`; it is **not** a client-supplied request field. **`created_by` records authorship and confers no access.** A user with no `dashboard_access` grant row for the dashboard cannot read it even if they created it, and a later administrator may revoke the creator's grant. The creator's readable access at creation time comes from the explicit `dashboard_access` row the service grants, not from `created_by`.

**Response** (`201 Created`): Dashboard detail object.

**Error responses:**

| Status | Condition                    | Detail                       |
| ------ | ---------------------------- | ---------------------------- |
| `403`  | Caller is not admin          | Forbidden                    |
| `409`  | Duplicate name               | `DUPLICATE_RESOURCE`         |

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

**Error responses:**

| Status | Condition                              | Detail                       |
| ------ | -------------------------------------- | ---------------------------- |
| `403`  | User lacks edit permission on dashboard  | `You don't have access to this dashboard` |
| `404`  | Dashboard not found                    | `Dashboard not found`        |
| `422`  | Validation error                       | Error message                |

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

An activated `dashboard.config.package_binding` selects this server-calculated
API instead of the legacy `GET /data/aggregated` read. Charts, contextual options,
resource definition, and published data state belong to one fresh `REPEATABLE READ`
snapshot. A concurrent publish or clear cannot interleave with that calculation.
SQL applies allowlisted filters, display-group folding, and additive reductions;
the service calculates shares, duration-family ratios, AWW, and population means
from bounded, complete typed inputs. Clients format these supplied values.

### 33. Calculate Managed Dashboard Charts and Contextual Options

| Attribute | Value |
| --- | --- |
| **Method** | `POST` |
| **Path** | `/api/v1/dashboards/{dashboard_id}/package-query` |
| **Path parameter** | `dashboard_id`: UUID |
| **Auth level** | Authenticated actor with active `VIEW`, rechecked inside the snapshot by `ManagedDashboardGuard` |

Only the actor UUID is taken from the authentication session; this operation
neither reads nor commits that session's transaction. Every frozen chart-to-graph
mapping must identify a distinct graph belonging to this dashboard inside the
snapshot, including for options-only requests.

**Request body** (`DashboardPackageQueryRequest`, closed and frozen):

| Field | Type | Default | Description |
| --- | --- | --- | --- |
| `chart_ids` | `list[str] \| null` | `null` | `null` = all charts; `[]` = options only; duplicate IDs refused (422). Max 64. |
| `measure` | `str \| null` | `null` | Resource measure ID; resolves to the resource default. |
| `audience` | `str \| null` | `null` | Required when any chart is requested. |
| `category` | `str \| null` | `null` | Row category filter. |
| `advertisers` | `list[str]` | `[]` | Advertiser membership filter. Max 10,000. |
| `date_interval` | `QueryDateInterval \| null` | `null` | Inclusive `{start, end}`; reversed dates refused (422). Does not constrain G11. |
| `display_brands` | `list[str]` | `[]` | Selected brands retain distinct identities; other brands pool into `OTHERS`. Max 10,000. |
| `profile_year` | `int \| null` | `null` | Calendar year for profile charts; omitted year resolves to the latest eligible year. Does not constrain G11. |
| `active_week_threshold` | `float \| null` | `null` | Non-negative scatter qualifying-week threshold; affects the active-week denominator, not eligible observations. |
| `options` | `list[QueryOptionControl]` | `[]` | Contextual option discovery requests. Max 8. |
| `expected_generation` | `ExpectedGeneration \| null` | `null` | Optional stale-client guard. |

Each option control has `control_id` (1–256 characters), `offset` (≥ 0), and
`limit` (1–200). The compact normalized model JSON, including default fields,
must encode to at most **1,048,576 UTF-8 bytes**; model validation rejects larger
requests with 422. This is a parsed-model bound, independent of raw HTTP-body
formatting and the individual field/count limits.

**Generation semantics:**

The optional request guard contains four fields:

```json
{"published_revision":3,"reset_epoch":0,"definition_revision":2,"fingerprint":"sha256-of-resource-snapshot"}
```

All four are compared inside the authorized snapshot. A mismatch returns
`409 DASHBOARD_PACKAGE_GENERATION_CONFLICT`; refetch the whole dashboard under
the new generation. `409 DASHBOARD_PACKAGE_DATA_INCOMPATIBLE` instead requires
reupload of retained data under the activated definition. Neither returns a
partial calculation. The response generation retains all nine fields:
`dashboard_id`, `package_key`, `schema_version`, `version`, `definition_revision`,
`data_contract_fingerprint`, `fingerprint`, `published_revision`, and `reset_epoch`.
See [Conflict Errors](../08-security/error-format.md#errorcode-reference-table).

**Snapshot lifecycle and deadlines:**

`get_dashboard_query_session()` sets `REPEATABLE READ` before the first statement,
shares the existing engine/pool, and rolls back and closes on exit without a commit.
The operation deadline covers connection acquisition, in-snapshot authorization,
all chart/option/coverage queries, cooperative bounded assembly, and normal session
exit. Transaction-local PostgreSQL `statement_timeout` additionally limits each SQL
statement; it alone does not bound cumulative work or Python assembly.

`DATA__MANAGED_QUERY_TIMEOUT_SECONDS` supplies the work budget (default 30 seconds).
Cancellation/rollback/close/draining share **one absolute**
`DATA__MANAGED_QUERY_TEARDOWN_GRACE_SECONDS` allowance (default 3 seconds), which
is never restarted for another cleanup step. Still-owned connections are discarded
when graceful teardown cannot finish; owned work is drained before return. The
supported cooperative paths are bounded by work plus this shared grace; arbitrary
coroutines that suppress cancellation and remote failure modes outside those paths
have no universal finite-completion guarantee. Owned expiry or SQLSTATE `57014`
returns `503 SERVICE_UNAVAILABLE`, without partial results; external cancellation
and existing `AppException` outcomes remain distinct. Setting validation is defined
in [Configuration](../06-backend/configuration.md#environment-variables).

**Response** (`200 OK` — `DashboardPackageQueryResponse`):

| Field | Type | Description |
| --- | --- | --- |
| `generation` | `DashboardQueryGeneration` | One complete generation for every result. |
| `context` | `QueryContext` | Measure vocabulary, controls, business timezone, and reference date. |
| `charts` | `list[ChartResult]` | Typed rows, comparisons, annotations, scatter points/summaries, and effective scope. |
| `options` | `list[OptionPage]` | Contextual candidates and full selected-value validity. |
| `coverage` | `CoverageMetadata` | Observed-only date range and gap evidence. |
| `total_returned_rows` | `int` | Returned rows/endpoints across complete charts. |
| `output_limit_reached` | `bool` | Whether any chart was refused by the output budget. |

A `TypedValue` is either a finite numeric `value` with `reason:null`, or
`value:null` with an explicit reason. Known zero remains numeric zero. Chart
states `complete`, `empty`, `output_limit`, and `unavailable` remain distinct;
see [row statuses](../09-database/enums.md#19-dashboardqueryrowstatus) and
[value reasons](../09-database/enums.md#21-dashboardqueryvaluereason).

**Complete-result bounds and contextual options:**

The repository counts the complete final SQL grouped relation before transferring
chart rows. It fetches in stable order only if the exact count fits
`min(max_rows_per_graph, remaining_total)`; raw rows, denominator contributors,
and weeks are never capped before complete reductions. Budgets are allocated in
frozen resource-layout order, independent of request chart order. A refused chart
consumes no returned-row budget, so later small charts can still fit.

An `output_limit` result has its exact positive `true_row_count`,
`returned_row_count:0`, and `unavailable_reason:"output_limit"`; `groups`, `rows`,
`comparisons`, `annotations`, `scatter_points`, and `scatter_summaries` are empty.
Prior-week/duration auxiliary reads and typed payload assembly are skipped on
refusal. Empty relations have zero counts and no fabricated annotations. For G11,
the exact count is twice the actual distinct display-group union across both YTD
windows; selected brands absent from both add no endpoints. Successful weekly
transfer is bounded by 53 times that union size per year, with all transferred
weeks pooled before AWW and full-population means are calculated.

Options use exact SQL candidate counts and stable SQL `ORDER BY/OFFSET/LIMIT`.
Selected values are excluded from alternative candidates; their validity is checked
against the complete eligible relation, independently of the current page. Each
control clears its own predicate (including audience), while retaining other
applicable row context; profile year, display grouping, ratings, and threshold do
not remove otherwise eligible options. Date bounds use scalar min/max projections.
A page is not a complete selection universe; subsequent pages retain the generation
guard. Measures come from the resource vocabulary.

**Required annotation contract and rendering:**

Each `ChartAnnotation` requires `key`, `value:TypedValue`, `kind`, and `dimensions`.
Kinds are `stack_total` and `duration_average`; dimension values are strings,
integers, or null. Numeric dimensions serialize as integers. There is no wire
position field.

| Producer | `kind` | `key` | `dimensions` |
| --- | --- | --- | --- |
| G01 annual bucket | `stack_total` | `stack:year:<year>` | `{"year":<integer>}` |
| G04 ISO bucket | `stack_total` | `stack:iso:<year>:<week>` | `{"iso_year":<integer>,"iso_week":<integer>}` |
| G05 duration Av | `duration_average` | `<group_id>` | `{"group":"<group_id>"}` |

Example elements of `ChartResult.annotations`:

```json
[
  {"key":"stack:year:2026","value":{"value":500.0,"reason":null},"kind":"stack_total","dimensions":{"year":2026}},
  {"key":"stack:iso:2026:53","value":{"value":0.0,"reason":null},"kind":"stack_total","dimensions":{"iso_year":2026,"iso_week":53}},
  {"key":"brand:A","value":{"value":16.0,"reason":null},"kind":"duration_average","dimensions":{"group":"brand:A"}}
]
```

These illustrate separate charts. With `show_totals`, G01/G04 supply exactly one
stack annotation per returned bucket. `segment_labels` uses supplied row
`values.value` for absolute labels or `values.share` for percentages;
`show_duration_average` selects the supplied duration annotation by group.
Clients position and format supplied totals and Av, without adding traces,
recomputing shares/family ratios/AWW/means, or dispatching semantics by chart ID.

**Effective ISO scopes:**

G04 `scope.weekly_periods` contains one `QueryWeekScope` per distinct returned
current ISO bucket, shared across brands. Required fields are `iso_year`,
`iso_week`, `week_start`, `week_end`, `effective_start`, `effective_end`, and
`current_partial_week`. Nullable `prior_start`/`prior_end` are present together
with null `prior_reason`, or both null with `prior_reason:"missing_iso_week"`.
Current dates intersect the selected interval with the full ISO week; the prior
baseline always covers the full matching prior ISO week. For example:

```json
{"iso_year":2026,"iso_week":2,"week_start":"2026-01-05","week_end":"2026-01-11","effective_start":"2026-01-05","effective_end":"2026-01-06","current_partial_week":true,"prior_start":"2025-01-06","prior_end":"2025-01-12","prior_reason":null}
```

G11 ignores general dates and profile year. It uses the server's single business
reference date in `Europe/Podgorica`: current ISO week 1 Monday through that date,
with the prior ISO year through the matching week's Sunday. Scope `date_start`
and `date_end` report those effective current dates; `iso_year`, `iso_week_start`,
and `iso_week_end` report the range. `profile_year` serializes as **null**,
`weekly_periods` as `[]`; `current_partial_week` is false on Sunday. Scope-level
`prior_date_start`/`prior_date_end` follow the same paired-date/reason invariant.
For reference date 2026-12-31, the effective `QueryScope` is:

```json
{
  "audience":"A1","category":null,"advertisers":[],
  "date_start":"2025-12-29","date_end":"2026-12-31","profile_year":null,
  "iso_year":2026,"iso_week_start":1,"iso_week_end":53,
  "current_partial_week":true,"active_week_threshold":10.0,"weekly_periods":[],
  "prior_date_start":null,"prior_date_end":null,"prior_reason":"missing_iso_week"
}
```

An impossible prior ISO week 53 preserves current results but marks G04's matching
prior comparison, or G11's entire prior window/endpoints/summaries, unavailable
with `missing_iso_week`; it never substitutes week 52. A real period with no
observations retains its valid prior dates and null scope reason: G04 uses
`no_prior_data`; G11 uses `no_current_data`/`no_prior_data` for counts and
`no_defined_aww` for undefined AWW. Observed data with zero qualifying weeks has
numeric zero counts and AWW reason `no_qualifying_weeks`, never a point at y=0.
Clients display server periods, reasons, partial flags, and context clock without
reconstructing ISO boundaries. `coverage:observed_only` and a full-week scope do
not establish complete source ingestion.

**Error responses** use [RFC 9457](../08-security/error-format.md):

| Status | Condition | Error code |
| --- | --- | --- |
| `403` | Actor lacks active `VIEW` | `ACCESS_DENIED` / `PERMISSION_DENIED` |
| `404` | Dashboard absent / mapped graph absent or not owned | `DASHBOARD_NOT_FOUND` / `GRAPH_NOT_FOUND` |
| `409` | Stale expected generation | `DASHBOARD_PACKAGE_GENERATION_CONFLICT` |
| `409` | Retained data incompatible with definition | `DASHBOARD_PACKAGE_DATA_INCOMPATIBLE` |
| `422` | No activated binding; duplicate mapping; unknown chart/control; malformed or oversized normalized request | `VALIDATION_ERROR` |
| `503` | Owned work/grace expiry, SQL timeout, or backend unavailable | `SERVICE_UNAVAILABLE` |

---

## Data Access Pattern

This section describes unmanaged dashboards; managed packages use the
[managed query contract](#managed-dashboard-query) above.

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

The aggregate read is **bounded**. Before this change it had no row bound; the
read path allocates roughly **3,402 B/row** (linear; the 1,277 B/row floor
after removing the eager ORM cascade is the raw JSONB payload), and the linear
memory curve crosses the application's 1 GiB cgroup limit between **250,000 and
300,000 rows**. An uncapped read was the defect.

Two settings bound it (`src/mkobi/config.py`, `DataSettings`):

| Setting | Default | Meaning |
| --- | --- | --- |
| `DATA__MAX_ROWS_PER_GRAPH` | `2000` | Rows returned for one graph in one response. |
| `DATA__MAX_ROWS_TOTAL` | `20000` | Rows returned across the whole dashboard response. |

**Derivation.** 20,000 rows × 3,402 B/row is roughly **68 MB** for one dashboard
response, which leaves comfortable headroom inside the 1 GiB application limit
while `--workers 4` serve concurrently. The per-graph cap keeps any single
chart's payload small; the total cap bounds the whole response.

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
- `GraphDataResponse.layout` — the graph's stored `config["layout"]`, served as
  stored, or `null` when none was stored. **Not** a merge of the config-level
  `title` / `showlegend` / `xaxis` / `yaxis` twins.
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
  not declared `multiselect`.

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
- Filter changes trigger new data requests with updated filter parameters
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
- [Database Enums](../09-database/enums.md) — `GraphType`, `FilterType`, and managed-query StrEnums (`DashboardQueryGroupKind`, `DashboardQueryRowStatus`, `DashboardQueryCoverage`, `DashboardQueryValueReason`)
- [Configuration](../06-backend/configuration.md) — managed-query work deadline and shared teardown-grace settings
- [Error Format](../08-security/error-format.md) — RFC 9457 error codes, including `DASHBOARD_PACKAGE_GENERATION_CONFLICT` and `DASHBOARD_PACKAGE_DATA_INCOMPATIBLE`
