---
id: dashboard-configuration-api
domain: dashboards
tags:
  - dashboards
  - metadata
  - templates
  - retired
related:
  - dashboards-api
  - processing-api
  - schema-core
---

# Dashboard Configuration API

## Purpose

This document records the retired Generic dashboard-configuration surface and
the kept dashboard permission-reporting and metadata contract. Layout, graph,
filter-binding, filter-value and processing-configuration **write/read routes
were retired**; dashboards are created only from a trusted template package and
their structure is owned by the package definition and apply. All paths use
`/api/v1`.

For dashboard listing, detail, metadata-only update, deletion, access
management, the package catalog and package apply, see
[Dashboards API](dashboards-api.md). For managed queries and the
data-invalidating upgrade runbook, see
[Managed Dashboard Query API](dashboards-managed-query-api.md). For managed data
writes, see [Processing API](../03-processing/processing-api.md).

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

## Dashboard Metadata Update

`PUT /api/v1/dashboards/:id` is **metadata-only**: it accepts only `name` and
`description` and rejects `config`, `layout_id`, `template_release_id` and any
other undeclared key with a field-level RFC 9457 `422`. Metadata updates are
allowed on managed package-bound dashboards; template structure is owned by
package apply. See [Dashboards API → Update Dashboard](dashboards-api.md#dashboard-endpoints)
for the request/response contract.

## Retired Generic Configuration Surface

The following Generic paths were removed and are not HTTP surfaces. Removed path
templates answer `404`; `POST /api/v1/dashboards/` answers `405` on the surviving
collection path. No new `ErrorCode` was added, and retired modules/mutations are
refused on managed rows by `ManagedDashboardGuard`.

| Surface | Retired paths |
| --- | --- |
| Generic create | `POST /api/v1/dashboards/` |
| Layouts | `/api/v1/layouts`, `/api/v1/layouts/:id` |
| Graphs | `/api/v1/graphs/`, `/api/v1/graphs/:id`, `/api/v1/dashboards/{dashboard_id}/graphs` |
| Filters and bindings | `/api/v1/filters`, `/api/v1/filters/:id`, `/api/v1/dashboards/{dashboard_id}/filters`, `/api/v1/dashboards/{dashboard_id}/filters/{filter_id}` |
| Filter values | `GET /api/v1/dashboards/{dashboard_id}/filter-values` |
| Processing config | `/api/v1/processing-configs/:dashboard_id` |

The shared graph, layout, filter and processing-config services remain route-less
guarded internals for templates, workers, queries and shared infrastructure;
their tables remain in the schema. `/api/v1/filters` is a placeholder module that
registers no route. Generic graph/layout/filter/processing-config edits are not
possible through the API or UI.

## Layout Endpoints

Layout endpoints were retired. Layout rows are provisioned by package apply and
read by shared render/query internals; no public HTTP route lists or writes them.

## Layout Authorization and Binding

The layout write authorization guard and layout read-scope rules remain internal
to the shared service layer and package apply. They are not reachable through
removed HTTP routes. Binding a layout is owned by package apply rather than a
public dashboard write.

## Graph Endpoints

Graph endpoints were retired. Graphs are provisioned from the trusted template
package definition by package apply; no global or dashboard-scoped graph route
lists, creates, updates or deletes them.

## Graph Types

The validated graph-type vocabulary remains part of package definitions and the
managed chart renderer. The retired generic graph config write boundary no
longer accepts HTTP requests.

| Type     | Description                          | Plotly equivalent          |
| -------- | ------------------------------------ | -------------------------- |
| `bar`    | Vertical or horizontal bar chart     | `plotly.graph_objects.Bar` |
| `line`   | Line chart with optional markers     | `plotly.graph_objects.Scatter` (mode=lines) |
| `pie`    | Pie/donut chart                      | `plotly.graph_objects.Pie` |
| `table`  | Tabular data display                 | HTML `<table>`             |
| `scatter`| Scatter plot of individual points    | `plotly.graph_objects.Scatter` (mode=markers) |

The closed fifteen-key config vocabulary and its reserved keys are described in
[The config vocabulary](../11-guides/extend-graphs.md#the-config-vocabulary).
There is no graph-editing HTTP or UI surface; configuration comes from the
trusted package definition.

## Filter Endpoints

Filter CRUD and dashboard filter-binding endpoints were retired.
`/api/v1/filters` is a placeholder module that registers no route. Managed
filter controls are declared by the trusted template package and served by
`POST /api/v1/dashboards/{dashboard_id}/package-query`.

## Filter Types

The evaluability vocabulary survives for managed and shared filter evaluation.
`EvaluableFilterType` (`src/mkobi/models/dashboard.py`) is the closed set a
submitted value can be evaluated against:

| Type          | Description                              | Value shape |
| ------------- | ---------------------------------------- | ----------- |
| `select`      | Single value selection                   | Scalar |
| `multiselect` | Multiple value selection                 | **`list[str]`** (membership union); an empty list constrains nothing |
| `date`        | Single date selection                    | Scalar |

There is **no** evaluable `range`. The `range` filter type is **retired**: it has
no control in the filters panel, and a stored `range` filter is refused **by
name** at a write/evaluation boundary. A dashboard that already stores one
renders a **non-blocking warning inside the filters panel** and sends no value;
it is **not** blanked and it is **not** an empty state.

The `FilterType.RANGE` enum member and the `filter_type` PostgreSQL label **still
exist** and are inert; their removal is deferred to phase 14 (`C14-17`). The
`filters.type` column therefore still accepts the label — the retirement is in
the *evaluation*, not in the schema. See
[Database Enums](../09-database/enums.md#4-filtertype).

### Filter Value Source

The legacy `filter-values` endpoint was retired. The `dashboard_filter_values`
table remains for retained legacy history and shared infrastructure. Managed
controls and their option values are declared by the trusted template package
and served by `POST /api/v1/dashboards/{dashboard_id}/package-query`; the
frontend does not fetch values from a separate filter-values route.

### Backend Implementation

Managed filter evaluation runs inside the package-query snapshot. Filter
criteria are applied as parameterized SQL predicates against the stored
aggregate rows; values are never interpolated into SQL strings. The request
contract, admissibility rules and bounds for managed filters are owned by the
[Managed Dashboard Query API](dashboards-managed-query-api.md).

## Filter Values Endpoint

Retired. `GET /api/v1/dashboards/{dashboard_id}/filter-values` answers `404`.
Managed option pages are returned by the package-query endpoint; no standalone
filter-values endpoint exists.

## Processing Config Endpoints

Retired. `/api/v1/processing-configs/:dashboard_id` answers `404`. Processing
settings are owned by the trusted template package and applied as part of the
package definition; the shared processing-config table and service remain
internal infrastructure for the worker and package apply. Managed processing
modes and the ingestion contract are documented in
[Processing API](../03-processing/processing-api.md).
