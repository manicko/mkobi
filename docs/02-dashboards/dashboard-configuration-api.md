---
id: dashboard-configuration-api
domain: dashboards
tags:
  - layouts
  - graphs
  - filters
  - processing-config
related:
  - dashboards-api
  - processing-api
  - schema-core
---

# Dashboard Configuration API

## Purpose

This document describes layout, graph, filter, and processing-configuration endpoints.
All paths use `/api/v1`; each endpoint states its authentication requirements.
For dashboard CRUD, access management, and bindings, see
[Dashboards API](dashboards-api.md). For managed queries and the data-invalidating
upgrade runbook, see [Managed Dashboard Query API](dashboards-managed-query-api.md).

## Dashboard Permission Reporting

Dashboard list (`GET /api/v1/dashboards/my`), detail (`GET /api/v1/dashboards/:id`)
and update (`PUT /api/v1/dashboards/:id`) each report a `permission` field resolved
by one function, `resolve_effective_permission`:

| Principal | Reported `permission` |
| --- | --- |
| Global `admin` role | `admin` (role override, even with no access row) |
| Non-admin with a stored grant | the stored `view`/`edit`/`admin` |

On update, the response permission is derived from the **authenticated subject**
(the caller's id and role), not from a client-supplied label: the request body
carries no permission field and a caller cannot influence the reported grant. The
hard-coded summary `view` fallback and update `edit` label were removed so the
list, detail and update surfaces cannot disagree for one principal.

## Layout Endpoints

Layouts define the UI composition (grid, graph positions, filter bindings) without data bindings. They are reusable across dashboards.

### 6. List Layouts

| Attribute      | Value                          |
| -------------- | ------------------------------ |
| **Method**     | `GET`                          |
| **Path**       | `/api/v1/layouts`              |
| **Auth level** | Any authenticated user         |

**Query parameters:**

| Parameter | Type | Default | Bounds | Description |
| --------- | ---- | ------- | ------ | ----------- |
| `skip`    | int  | `0`     | `>= 0` | Records to skip (offset). |
| `limit`   | int  | `100`   | `1..1000` | Maximum records returned. |

**Response** (`200 OK`):

```json
[
  {
    "id": "660e8400-e29b-41d4-a716-446655440001",
    "name": "Two Column Grid",
    "definition": {
      "grid": [{"x": 0, "y": 0, "w": 6, "h": 4}],
      "graphs": ["g1", "g2"],
      "filters": ["year"],
      "bindings": [
        {"filter": "year", "graphs": ["g1", "g2"]}
      ]
    },
    "created_at": "2026-04-24T16:02:46+03:00"
  }
]
```

---

### 7. Get Layout Detail

| Attribute      | Value                          |
| -------------- | ------------------------------ |
| **Method**     | `GET`                          |
| **Path**       | `/api/v1/layouts/:id`          |
| **Auth level** | Any authenticated user         |

**Path parameters:**

| Parameter | Type   | Description        |
| --------- | ------ | ------------------ |
| `id`      | UUID   | Layout ID          |

**Response** (`200 OK`): Single layout object.

**Error responses:**

| Status | Condition                                      | Detail                            |
| ------ | ---------------------------------------------- | --------------------------------- |
| `403`  | Layout is referenced, but only by dashboards the caller cannot view | `You do not have read access to this layout` (`PERMISSION_DENIED`) |
| `404`  | Layout is missing, or is an unbound draft read by a non-admin | `Layout not found` (`LAYOUT_NOT_FOUND`) |

---

### 8. Create Layout

Admin only.

| Attribute      | Value                          |
| -------------- | ------------------------------ |
| **Method**     | `POST`                         |
| **Path**       | `/api/v1/layouts`              |
| **Auth level** | Admin                          |

**Request body:**

```json
{
  "name": "Three Column Grid",
  "definition": {
    "grid": [
      {"x": 0, "y": 0, "w": 4, "h": 4},
      {"x": 4, "y": 0, "w": 4, "h": 4},
      {"x": 8, "y": 0, "w": 4, "h": 4}
    ],
    "graphs": ["g1", "g2", "g3"],
    "filters": ["year", "category"],
    "bindings": [
      {"filter": "year", "graphs": ["g1", "g2", "g3"]},
      {"filter": "category", "graphs": ["g1"]}
    ]
  }
}
```

**Response** (`201 Created`): Layout object.

**Error responses:**

| Status | Condition                    | Detail                              |
| ------ | ---------------------------- | ----------------------------------- |
| `403`  | Caller is not admin          | `Admin access required` (`PERMISSION_DENIED`) |
| `409`  | Duplicate name               | `A layout with the name '<name>' already exists` |
| `422`  | Invalid request body         | `Request validation failed`         |

---

### 9. Update Layout

Admin only.

| Attribute      | Value                          |
| -------------- | ------------------------------ |
| **Method**     | `PUT`                          |
| **Path**       | `/api/v1/layouts/:id`          |
| **Auth level** | Admin                          |

**Request body:** Same structure as Create Layout.

**Response** (`200 OK`): Updated layout object.

**Error responses:**

| Status | Condition                    | Detail                            |
| ------ | ---------------------------- | --------------------------------- |
| `403`  | Caller is not admin          | `Admin access required` (`PERMISSION_DENIED`) |
| `404`  | Layout not found             | `Layout not found` (`LAYOUT_NOT_FOUND`) |
| `409`  | Duplicate name               | `A layout with the name '<name>' already exists` |
| `422`  | Invalid request body         | `Request validation failed`       |

---

### 10. Delete Layout

Admin only.

| Attribute      | Value                          |
| -------------- | ------------------------------ |
| **Method**     | `DELETE`                       |
| **Path**       | `/api/v1/layouts/:id`          |
| **Auth level** | Admin                          |

**Response** (`204 No Content`)

**Error responses:**

| Status | Condition                    | Detail                            |
| ------ | ---------------------------- | --------------------------------- |
| `403`  | Caller is not admin          | `Admin access required` (`PERMISSION_DENIED`) |
| `404`  | Layout not found             | `Layout not found` (`LAYOUT_NOT_FOUND`) |

---

## Layout Authorization and Binding

The layout **write** routes (`POST`/`PUT`/`DELETE`) require the global `admin`
role. Their role refusal is `403 PERMISSION_DENIED` through the layout-scoped
`require_layout_admin_role` dependency: register row `DP-12-C` normalises the
layout surface to the policy code, while every other `AdminUser` consumer keeps
`INSUFFICIENT_PERMISSIONS`. The detail is unchanged — `Admin access required`.
The layout **read** routes authorize against the
layout's whole referencing set: a global admin reads any layout, including an
unbound draft; a non-admin reads a layout only if at least one referencing
dashboard is in its accessible set. A non-admin reading an unbound draft gets
`404 LAYOUT_NOT_FOUND` (drafts are not enumerated) and a layout referenced only
by unreadable dashboards gets `403 PERMISSION_DENIED`.

Binding a layout is a dashboard write, not a layout write. The destination still
needs its own authorization — editing an existing dashboard needs edit access to
it, and creating a dashboard is global-admin-only. The layout itself must already
exist and be readable through its whole referencing set, so a non-admin may bind
only a layout it can read and a draft bind requires the global admin role.
Setting `layout_id: null` detaches the layout and needs no layout-read check. A
layout removed before the write commits is `404 LAYOUT_NOT_FOUND`.

## Graph Endpoints

Graphs define chart configurations within a dashboard. Each graph belongs to exactly one dashboard.

### 11. List Graphs

Returns every graph on every dashboard the user can access. A `dashboard_id` filter is **not** accepted here — the dashboard scope is resolved from the caller's own access, not supplied by the client, and a caller holding the `admin` role is unrestricted. To list the graphs of one specific dashboard use [31. List Graphs for Dashboard](dashboards-api.md#31-list-graphs-for-dashboard) (`GET /api/v1/dashboards/{dashboard_id}/graphs`).

| Attribute      | Value                          |
| -------------- | ------------------------------ |
| **Method**     | `GET`                          |
| **Path**       | `/api/v1/graphs/`              |
| **Auth level** | Any authenticated user         |

**Query parameters:**

| Parameter | Type | Default | Bounds | Description |
| --------- | ---- | ------- | ------ | ----------- |
| `skip`    | int  | `0`     | `>= 0` | Records to skip (offset). |
| `limit`   | int  | `100`   | `1..1000` | Maximum records returned. |

A `dashboard_id` parameter is ignored rather than rejected, so a client that sends one silently receives the unfiltered, bounded collection.

**Response** (`200 OK`):

```json
[
  {
    "id": "880e8400-e29b-41d4-a716-446655440003",
    "dashboard_id": "550e8400-e29b-41d4-a716-446655440000",
    "name": "Revenue by Month",
    "type": "bar",
    "config": {
      "x": "month",
      "color": "year",
      "metrics": ["revenue"],
      "orientation": "v",
      "barmode": "group"
    },
    "dimensions": ["month", "year"],
    "metrics": ["revenue", "cost"],
    "created_at": "2026-04-24T16:02:46+03:00"
  }
]
```

> The `config` keys in this example — and every other key it may carry — are drawn
> from a **closed declared vocabulary of fifteen keys**. `x_axis`, `y_axis` and
> `colors` are **not** keys: an undeclared key is refused by name at the request
> boundary. See [The config vocabulary](../11-guides/extend-graphs.md#the-config-vocabulary).

---

### 12. Get Graph Detail

| Attribute      | Value                          |
| -------------- | ------------------------------ |
| **Method**     | `GET`                          |
| **Path**       | `/api/v1/graphs/:id`           |
| **Auth level** | Any authenticated user (with dashboard access) |

**Path parameters:**

| Parameter | Type   | Description        |
| --------- | ------ | ------------------ |
| `id`      | UUID   | Graph ID           |

**Response** (`200 OK`): Single graph object.

---

### 13. Create Graph

Admin only.

| Attribute      | Value                          |
| -------------- | ------------------------------ |
| **Method**     | `POST`                         |
| **Path**       | `/api/v1/graphs/`              |
| **Auth level** | Admin                          |

**Request body:**

```json
{
  "dashboard_id": "550e8400-e29b-41d4-a716-446655440000",
  "name": "Profit Trend",
  "type": "line",
  "config": {
    "x": "date",
    "metrics": ["profit"],
    "layout": {
      "title": "Profit Trend",
      "yaxis": {"title": "Profit", "type": "linear"}
    }
  },
  "dimensions": ["date"],
  "metrics": ["profit"]
}
```

**Response** (`201 Created`): Graph object.

**Error responses:**

| Status | Condition                    | Detail                       |
| ------ | ---------------------------- | ---------------------------- |
| `403`  | Caller is not admin          | Forbidden                    |
| `409`  | Duplicate name in dashboard  | `Conflict: graph creation failed` |
| `422`  | Invalid graph type           | Validation error             |
| `422`  | Blank or whitespace-only `name` | `Graph name must not be blank` |

---

### 14. Update Graph

Admin only.

| Attribute      | Value                          |
| -------------- | ------------------------------ |
| **Method**     | `PUT`                          |
| **Path**       | `/api/v1/graphs/:id`           |
| **Auth level** | Admin                          |

**Request body:** Same structure as Create Graph (excluding `dashboard_id`).

**Response** (`200 OK`): Updated graph object.

---

### 15. Delete Graph

Admin only.

| Attribute      | Value                          |
| -------------- | ------------------------------ |
| **Method**     | `DELETE`                       |
| **Path**       | `/api/v1/graphs/:id`           |
| **Auth level** | Admin                          |

**Response** (`204 No Content`)

---

## Graph Types

Graphs support the following types, defined by the `GraphType` StrEnum:

| Type     | Description                          | Plotly equivalent          |
| -------- | ------------------------------------ | -------------------------- |
| `bar`    | Vertical or horizontal bar chart     | `plotly.graph_objects.Bar` |
| `line`   | Line chart with optional markers     | `plotly.graph_objects.Scatter` (mode=lines) |
| `pie`    | Pie/donut chart                      | `plotly.graph_objects.Pie` |
| `table`  | Tabular data display                 | HTML `<table>`             |
| `scatter`| Scatter plot of individual points    | `plotly.graph_objects.Scatter` (mode=markers) |

### Graph Features

Feature configuration is stored in the `config` JSONB field of the `graphs` table,
but **a declared key is not a working feature**. The keys below are *reserved*: they
are validated at the request boundary, stored and returned on read, and read by
nothing in `src/` or `frontend/src/`. They are kept deliberately rather than silently
ignored, and lifting them needs a consumer as well as a producer — nothing in this
repository can write them, because no graph-editing UI exists.

| Key          | Intended feature                                                              | Status |
| ------------ | ----------------------------------------------------------------------------- | ------ |
| `secondary_y` | Dual Y-axes for comparing metrics with different scales                       | **RESERVED** — no consumer |
| `combined`   | Mixed chart types (e.g. bar + line) in a single graph                        | **Not a config key** — refused by name |
| `yoy`        | Year-over-year comparison; modes: `absolute` (value diff) or `percent` (% change) | **RESERVED** — no consumer |
| `xaxis`, `yaxis` | Axis title, type and range, at the config level                         | **RESERVED** — deliberately unwired; the renderer reads axis configuration from the response's `layout` field only |

See [The config vocabulary](../11-guides/extend-graphs.md#the-config-vocabulary) for
the complete classification of all fifteen declared keys.

---

## Filter Endpoints

Filters are reusable across dashboards via the `dashboard_filters` many-to-many join table. They are applied globally to all graphs on a dashboard.

> **The global filter CRUD routes are removed.** Endpoints 16–20 below
> (`GET/POST/PUT/DELETE /api/v1/filters`) no longer exist: they were orphaned
> (no frontend caller) and `src/mkobi/api/routes/filters.py` is now a
> placeholder module that registers **no route**. Filter rows are seeded
> directly into the `filters` table. The live filter surfaces are the
> dashboard-scoped binding endpoints (27–29) and
> `GET /api/v1/dashboards/{dashboard_id}/filter-values` (see *Filter Values*).
> The entries below are retained only as a historical record of the removed
> API.
> See [Database Schema](../09-database/schema-core.md) for the intent behind
> retaining the `FilterService` service layer.

### 16. List Filters

Returns filters for dashboards the user has access to. Editor and above.

| Attribute      | Value                          |
| -------------- | ------------------------------ |
| **Method**     | `GET`                          |
| **Path**       | `/api/v1/filters`              |
| **Auth level** | Editor+                        |

**Query parameters:**

| Parameter      | Type   | Required | Description                    |
| -------------- | ------ | -------- | ------------------------------ |
| `dashboard_id` | UUID   | No       | Filter by specific dashboard   |
| `skip`         | int    | No       | Records to skip (offset), `>= 0`. Default `0`. |
| `limit`        | int    | No       | Maximum records returned, `1..1000`. Default `100`. |

**Response** (`200 OK`):

```json
[
  {
    "id": "990e8400-e29b-41d4-a716-446655440004",
    "name": "year",
    "type": "select",
    "config": {
      "field": "year",
      "source": "dims",
      "multi": false
    },
    "created_at": "2026-04-24T16:02:46+03:00"
  }
]
```

---

### 17. Get Filter Detail

Editor and above.

| Attribute      | Value                          |
| -------------- | ------------------------------ |
| **Method**     | `GET`                          |
| **Path**       | `/api/v1/filters/:id`          |
| **Auth level** | Editor+                        |

**Path parameters:**

| Parameter | Type   | Description        |
| --------- | ------ | ------------------ |
| `id`      | UUID   | Filter ID          |

**Response** (`200 OK`): Single filter object.

---

### 18. Create Filter

Admin only.

| Attribute      | Value                          |
| -------------- | ------------------------------ |
| **Method**     | `POST`                         |
| **Path**       | `/api/v1/filters`              |
| **Auth level** | Admin                          |

**Request body:**

```json
{
  "name": "category",
  "type": "multiselect",
  "config": {
    "field": "category",
    "source": "dims",
    "multi": true
  }
}
```

**Response** (`201 Created`): Filter object.

---

### 19. Update Filter

Admin only.

| Attribute      | Value                          |
| -------------- | ------------------------------ |
| **Method**     | `PUT`                          |
| **Path**       | `/api/v1/filters/:id`          |
| **Auth level** | Admin                          |

**Request body:** Same structure as Create Filter.

**Response** (`200 OK`): Updated filter object.

---

### 20. Delete Filter

Admin only.

| Attribute      | Value                          |
| -------------- | ------------------------------ |
| **Method**     | `DELETE`                       |
| **Path**       | `/api/v1/filters/:id`          |
| **Auth level** | Admin                          |

**Response** (`204 No Content`)

---

## Filter Types

Filters support the following types. The controlling vocabulary for what a filter
value may be is **not** `FilterType` — it is `EvaluableFilterType`
(`src/mkobi/models/dashboard.py`), which is the closed set a submitted value can
actually be evaluated against:

| Type          | Description                              | UI Control          | Value shape on `GET /data/aggregated` |
| ------------- | ---------------------------------------- | ------------------- | ------------------------------------- |
| `select`      | Single value selection                   | Dropdown            | Scalar (`->>` equality) |
| `multiselect` | Multiple value selection                 | Multi-select        | **`list[str]`** (membership union); an empty list constrains nothing |
| `date`        | Single date selection                    | Date picker         | Scalar (`->>` equality) |

There is **no** evaluable `range`. The `range` filter type is **retired**: it has no
control in the filters panel, and a stored `range` filter is refused **by name** —
`422` on a dashboard save naming the field and the supported set, and `422` on the
aggregate read naming the filter and its reason. A dashboard that already stores one
renders a **non-blocking warning inside the filters panel** and sends no value; it is
**not** blanked and it is **not** an empty state.

The `FilterType.RANGE` enum member and the `filter_type` PostgreSQL label **still
exist** and are inert; their removal is deferred to phase 14 (`C14-17`). The
`filters.type` column therefore still accepts the label — the retirement is in the
*evaluation*, not in the schema. See [Database Enums](../09-database/enums.md#4-filtertype).

### Filter Value Source

Filters can receive their option values from two different sources, controlled by the `config.source` field:

| Source       | Description |
| ------------ | ----------- |
| `dims` (default) | Static options defined in `config.options` |
| `data`       | Dynamic values extracted from aggregated data and stored in `dashboard_filter_values` table |

When `source === "data"`, the frontend fetches values from `GET /api/v1/dashboards/{dashboard_id}/filter-values?filter_name={name}` instead of using static options. Values are automatically extracted and persisted to the `dashboard_filter_values` table during each CSV upload processing run. See [Processing Schema](../09-database/schema-processing.md) for the table definition.

### Backend Implementation

Filters are applied on the backend through parameterized SQL queries against the `aggregated_data` table. Filter values are never interpolated into SQL strings — all queries use SQLAlchemy parameterized queries.

Example filter application flow:

1. Frontend sends selected filter values as a JSON-encoded `filters` query parameter
2. Backend validates the payload's shape and bounds, then checks each submitted key's **admissibility** against the dashboard's declared filter types
3. Each key becomes one predicate on `aggregated_data.dims`: a scalar uses `->>` `=`, a list uses `->>` `IN (…)`
4. Filtered results are returned as graph data

The `->>` extraction operator is what the predicates use, and `->>` does **not** reach
the `idx_aggregated_data_dims_gin` index; the read is served by
`idx_aggregated_data_dashboard_graph`. See [Indexes](../09-database/indexes.md#4-idx_aggregated_data_dims_gin)
for what does and does not reach that GIN index.

A submitted value is additionally checked for **admissibility** before any branch is
taken: a `range`-declared key is refused by name whatever the value's shape, and a
`list` is refused by name on any key not declared `multiselect`. Both refusals are
`422` RFC 9457 responses carrying `{filter, declared_type, reason}` in `details`. The
full rule, and the **bound** that a two-string value on an undeclared filter is
indistinguishable from a two-value multiselect, are documented once in
[Processing API → Filter values and admissibility](../03-processing/processing-api.md#filter-values-and-admissibility).

---

## Filter Values Endpoint

### 32. Get Filter Values

Returns distinct values for a specific filter/dimension of a dashboard. Values are extracted from aggregated data and cached in the `dashboard_filter_values` table. Used to dynamically populate filter UI controls when `config.source === "data"`.

| Attribute      | Value                                              |
| -------------- | -------------------------------------------------- |
| **Method**     | `GET`                                              |
| **Path**       | `/api/v1/dashboards/{dashboard_id}/filter-values`  |
| **Auth level** | Any authenticated user (with dashboard access)     |
| **Query param**| `filter_name` — Name of the filter/dimension       |

**Query parameters:**

| Parameter | Type | Default | Bounds | Description |
| --------- | ---- | ------- | ------ | ----------- |
| `filter_name` | str | — | — | Name of the filter/dimension. |
| `skip`    | int  | `0`     | `>= 0` | Values to skip (offset). |
| `limit`   | int  | `100`   | `1..1000` | Maximum values returned. |

`total_values` is the **true, untruncated** distinct-value count, reported from a `COUNT(*)` query rather than the length of the possibly bounded `values` list.

**Response** (`200 OK`):

```json
{
  "filter_name": "category",
  "values": ["Electronics", "Food", "Services"],
  "total_values": 3
}
```

**Error responses:**

| Status | Condition                    | Detail                       |
| ------ | ---------------------------- | ---------------------------- |
| `403`  | User lacks dashboard read access | `You do not have read access to this dashboard` (`PERMISSION_DENIED`) |
| `500`  | Database error               | `Error getting filter values` (`INTERNAL_ERROR`) |

---

## Processing Config Endpoints

Processing configs define how CSV data is parsed and aggregated for a specific dashboard.

### 21. Get Processing Config

Viewer and above.

| Attribute      | Value                                      |
| -------------- | ------------------------------------------ |
| **Method**     | `GET`                                      |
| **Path**       | `/api/v1/processing-configs/:dashboard_id` |
| **Auth level** | Viewer+                                    |

**Path parameters:**

| Parameter      | Type   | Description        |
| -------------- | ------ | ------------------ |
| `dashboard_id` | UUID   | Dashboard ID       |

**Response** (`200 OK`):

```json
{
  "dashboard_id": "550e8400-e29b-41d4-a716-446655440000",
  "settings": {
    "loader": "sales_loader",
    "date_column": "event_date",
    "timezone": "UTC"
  },
  "updated_at": "2026-04-24T16:02:46+03:00"
}
```

---

### 22. Update Processing Config

Editor and above.

| Attribute      | Value                                      |
| -------------- | ------------------------------------------ |
| **Method**     | `PUT`                                      |
| **Path**       | `/api/v1/processing-configs/:dashboard_id` |
| **Auth level** | Editor+                                    |

**Request body:**

```json
{
  "settings": {
    "loader": "sales_loader",
    "date_column": "event_date",
    "timezone": "Europe/Moscow"
  }
}
```

**Response** (`200 OK`): Updated processing config object.

---

### 23. Delete Processing Config

Editor and above.

| Attribute      | Value                                      |
| -------------- | ------------------------------------------ |
| **Method**     | `DELETE`                                   |
| **Path**       | `/api/v1/processing-configs/:dashboard_id` |
| **Auth level** | Editor+                                    |

**Response** (`204 No Content`)

---
