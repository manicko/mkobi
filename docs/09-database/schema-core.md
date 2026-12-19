---
id: schema-core
domain: database
tags:
  - schema
  - users
  - dashboards
  - layouts
  - graphs
  - filters
  - jsonb
  - uuid
related:
  - schema-processing
  - schema-access
  - indexes
  - enums
  - dashboards-api
---

# Core Schema

## Overview

The core schema contains the foundational tables for the BI Dashboard system: users, layouts, trusted dashboard template releases, dashboards, graphs, and filters. These tables define the structural backbone of the application.

**Schema file:** `src/mkobi/db/models/`

---

## Design Principles

- **UUID primary keys** for all entity tables (except `aggregated_data` which uses `BIGSERIAL`)
- **JSONB columns** for flexible, schema-less data (graph configs, layout definitions, filter configs)
- **PostgreSQL ENUM types** for role, permission, graph type, and filter type columns
- **UTF-8 encoding** for full Cyrillic and Latin character support across all text columns
- **`ON DELETE CASCADE`** for dependent child records (graphs, aggregated data)
- **`ON DELETE SET NULL`** for optional references (layout_id, created_by)
- **`ON DELETE RESTRICT`** for required immutable references (`dashboards.template_release_id` -> `dashboard_template_releases.id`)
- **`TIMESTAMPTZ`** for all timestamp columns to preserve timezone information
- **`gen_random_uuid()`** as the default for UUID primary keys (PostgreSQL native)

---

## Tables

### `users` — System Users

Stores user accounts with role-based access control.

```sql
CREATE TABLE users (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email           VARCHAR(255) UNIQUE NOT NULL,
    password_hash   VARCHAR(255) NOT NULL,
    role            user_role NOT NULL DEFAULT 'viewer',
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    force_password_change BOOLEAN NOT NULL DEFAULT FALSE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

| Column          | Type         | Constraints                              | Description                    |
| --------------- | ------------ | ---------------------------------------- | ------------------------------ |
| `id`            | `UUID`       | `PRIMARY KEY`, `DEFAULT gen_random_uuid()` | Unique identifier              |
| `email`         | `VARCHAR(255)` | `UNIQUE`, `NOT NULL`                    | User email address             |
| `password_hash` | `VARCHAR(255)` | `NOT NULL`                              | Bcrypt password hash           |
| `role`          | `user_role`  | `NOT NULL`, `DEFAULT 'viewer'`           | `admin` \| `editor` \| `viewer` |
| `is_active`     | `BOOLEAN`    | `NOT NULL`, `DEFAULT TRUE`               | Account activation flag        |
| `force_password_change` | `BOOLEAN` | `NOT NULL`, `DEFAULT FALSE`       | Forces password change on next login |
| `created_at`    | `TIMESTAMPTZ` | `NOT NULL`, `DEFAULT now()`             | Creation timestamp             |
| `updated_at`    | `TIMESTAMPTZ` | `NOT NULL`, `DEFAULT now()`             | Last update timestamp          |

**ENUM type:** `user_role` = `('admin', 'editor', 'viewer')`

**Indexes:**
- `idx_users_email` — `UNIQUE` index on `email`
- `idx_users_role` — B-tree index on `role`

> `email` holds the **canonical account identity**: the validated address with
> surrounding whitespace stripped and characters lower-cased, applied by one
> writer rule and compared exactly against the byte-exact unique index. A
> read-only case-insensitive fallback still resolves a pre-migration mixed-case
> row; it is transitional and ends once revision `000000000008` is universal.
> See [Migration Index-DDL Policy → Transitional read-only lookup fallback](./migration-index-policy.md#106-transitional-read-only-lookup-fallback).

> The `force_password_change` column is set to `TRUE` when an admin resets a user's password or approves a registration request. The `change_password()` service method clears this flag (`force_password_change=False`) after a successful password change, preventing an infinite force-change loop. The frontend checks this field in the login response and redirects to `/profile/change-password?force=true` when set.

---

### `layouts` — UI Layouts

Stores dashboard UI composition (grid structure, graph positions, filter bindings) without data bindings. Layouts are reusable across dashboards.

```sql
CREATE TABLE layouts (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name            VARCHAR(255) UNIQUE NOT NULL,
    definition      JSONB NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

| Column       | Type         | Constraints                              | Description                    |
| ------------ | ------------ | ---------------------------------------- | ------------------------------ |
| `id`         | `UUID`       | `PRIMARY KEY`, `DEFAULT gen_random_uuid()` | Unique identifier              |
| `name`       | `VARCHAR(255)` | `UNIQUE`, `NOT NULL`                    | Layout name                    |
| `definition` | `JSONB`      | `NOT NULL`                               | UI structure (grid, graphs, filters, bindings) |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, `DEFAULT now()`             | Creation timestamp             |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL`, `DEFAULT now()`             | Last update timestamp          |

**`definition` JSONB structure:**
```json
{
  "grid": [{"x": 0, "y": 0, "w": 6, "h": 4}],
  "graphs": ["g1", "g2"],
  "filters": ["year"],
  "bindings": [
    {"filter": "year", "graphs": ["g1", "g2"]}
  ]
}
```

**Indexes:**
- `idx_layouts_name` — `UNIQUE` index on `name`

---

### `dashboards` — Dashboards

Stores dashboard definitions. Each dashboard references a layout, a trusted template release and is created by a user.

```sql
CREATE TABLE dashboards (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name            VARCHAR(255) UNIQUE NOT NULL,
    description     TEXT,
    config          JSONB,
    layout_id       UUID REFERENCES layouts(id) ON DELETE SET NULL,
    template_release_id UUID NOT NULL REFERENCES dashboard_template_releases(id) ON DELETE RESTRICT,
    created_by      UUID REFERENCES users(id) ON DELETE SET NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT fk_dashboards_template_release_id
        FOREIGN KEY (template_release_id)
        REFERENCES dashboard_template_releases(id) ON DELETE RESTRICT
);
```

| Column               | Type         | Constraints                              | Description                    |
| -------------------- | ------------ | ---------------------------------------- | ------------------------------ |
| `id`                 | `UUID`       | `PRIMARY KEY`, `DEFAULT gen_random_uuid()` | Unique identifier              |
| `name`               | `VARCHAR(255)` | `UNIQUE`, `NOT NULL`                    | Dashboard name                 |
| `description`        | `TEXT`       | Nullable                                 | Dashboard description          |
| `config`             | `JSONB`      | Nullable                                 | Dashboard-level configuration, including the typed `package_binding` and `package_data_state` runtime projection |
| `layout_id`          | `UUID`       | `REFERENCES layouts(id) ON DELETE SET NULL` | Associated layout (optional)   |
| `template_release_id` | `UUID`      | `NOT NULL`, `REFERENCES dashboard_template_releases(id) ON DELETE RESTRICT` | Authoritative trusted template release, set from the first write and changed only by package apply |
| `created_by`         | `UUID`       | `REFERENCES users(id) ON DELETE SET NULL` | Creator user (optional)        |
| `created_at`         | `TIMESTAMPTZ` | `NOT NULL`, `DEFAULT now()`             | Creation timestamp             |
| `updated_at`         | `TIMESTAMPTZ` | `NOT NULL`, `DEFAULT now()`             | Last update timestamp          |

**Indexes:**
- `idx_dashboards_name` - `UNIQUE` index on `name`
- `idx_dashboards_layout_id` - B-tree index on `layout_id`
- `idx_dashboards_template_release_id` - B-tree index on `template_release_id`
- `idx_dashboards_created_by` - B-tree index on `created_by`

**Cascading behavior:** Deleting a dashboard removes all associated graphs, aggregated data, access entries, filter links, and processing configs via `ON DELETE CASCADE`. The referenced `dashboard_template_releases` row is never deleted (`ON DELETE RESTRICT` by the FK and immutability trigger).

---

### `dashboard_template_releases` - Trusted Template Releases

Immutable read-only projection of the validated repository package registry. The deployment/migration authority is its only writer; the table is environment-independent and carries no user-authored configuration.

```sql
CREATE TABLE dashboard_template_releases (
    id                 UUID PRIMARY KEY,
    package_key        VARCHAR(255) NOT NULL,
    schema_version     INTEGER NOT NULL,
    version            VARCHAR(64) NOT NULL,
    processor_key      VARCHAR(255) NOT NULL,
    processor_version  INTEGER NOT NULL,
    release_digest     VARCHAR(64) NOT NULL,
    definition         JSONB NOT NULL,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_dashboard_template_releases_digest UNIQUE (release_digest),
    CONSTRAINT uq_dashboard_template_releases_package_version UNIQUE (package_key, version)
);
```

| Column              | Type           | Constraints                     | Description |
| ------------------- | -------------- | ------------------------------- | ----------- |
| `id`                | `UUID`         | `PRIMARY KEY`                   | Deterministic UUIDv5 from `(package_key, schema_version, version, release_digest)` |
| `package_key`       | `VARCHAR(255)` | `NOT NULL`                      | Reviewed registry key (`theiss`, `demo`, ...) |
| `schema_version`    | `INTEGER`      | `NOT NULL`                      | Package contract schema version |
| `version`           | `VARCHAR(64)`  | `NOT NULL`                      | Immutable release manifest version |
| `processor_key`     | `VARCHAR(255)` | `NOT NULL`                      | Reviewed processor key |
| `processor_version` | `INTEGER`      | `NOT NULL`                      | Reviewed processor version |
| `release_digest`    | `VARCHAR(64)`  | `UNIQUE`, `NOT NULL`            | Canonical complete release SHA-256 digest |
| `definition`        | `JSONB`        | `NOT NULL`                      | Validated `DashboardPackageDefinition` snapshot (manifest + resources, including APPEND policy) |
| `created_at`        | `TIMESTAMPTZ`  | `NOT NULL`, `DEFAULT now()`     | Projection row creation timestamp |

**Constraints and immutability:**

- `uq_dashboard_template_releases_digest` makes a content-addressed release row single.
- `uq_dashboard_template_releases_package_version` prevents silently changing the digest under one immutable `(package_key, version)`.
- `trg_dashboard_template_release_guard` (on `INSERT OR UPDATE OR DELETE`) admits `INSERT` only when the effective user is the relation owner role or a member of it (`pg_has_role(current_user, relowner, 'MEMBER')`, the migration/release authority), and refuses every `UPDATE`/`DELETE` with SQLSTATE `42501`.
- `trg_dashboard_template_release_no_truncate` refuses `TRUNCATE` with SQLSTATE `42501`.
- The runtime application role (`mkobi_app`) holds `SELECT` only on `dashboard_template_releases`: the shared grant artefact, cluster-globals export, test-tier recreation path and migration/release reconciliation revoke `INSERT`, `UPDATE`, `DELETE` and `TRUNCATE` and re-grant `SELECT` idempotently. Role and grant DDL stays outside Alembic; revision `000000000015` carries only the owner-guard function replacement for databases already at `000000000014`.

**Indexes:**
- `dashboard_template_releases_pkey` - `PRIMARY KEY` index on `id`
- `uq_dashboard_template_releases_digest` - `UNIQUE` index on `release_digest`
- `uq_dashboard_template_releases_package_version` - `UNIQUE` index on `(package_key, version)`

---

### `graphs` — Graph Definitions

Stores chart configurations within a dashboard. Each graph belongs to exactly one dashboard.

```sql
CREATE TABLE graphs (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    dashboard_id    UUID NOT NULL REFERENCES dashboards(id) ON DELETE CASCADE,
    name            VARCHAR(255) NOT NULL,
    type            graph_type NOT NULL,
    config          JSONB NOT NULL,
    dimensions      JSONB NOT NULL,
    metrics         JSONB NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (dashboard_id, name)
);
```

| Column        | Type         | Constraints                              | Description                    |
| ------------- | ------------ | ---------------------------------------- | ------------------------------ |
| `id`          | `UUID`       | `PRIMARY KEY`, `DEFAULT gen_random_uuid()` | Unique identifier              |
| `dashboard_id`| `UUID`       | `NOT NULL`, `REFERENCES dashboards(id) ON DELETE CASCADE` | Parent dashboard               |
| `name`        | `VARCHAR(255)` | `NOT NULL`                              | Graph name (unique per dashboard) |
| `type`        | `graph_type` | `NOT NULL`                               | `bar` \| `line` \| `pie` \| `table` \| `scatter` |
| `config`      | `JSONB`      | `NOT NULL`                               | Axis config, colors, display options |
| `dimensions`  | `JSONB`      | `NOT NULL`                               | List of dimension fields       |
| `metrics`     | `JSONB`      | `NOT NULL`                               | List of metric fields          |
| `created_at`  | `TIMESTAMPTZ` | `NOT NULL`, `DEFAULT now()`             | Creation timestamp             |

**ENUM type:** `graph_type` = `('bar', 'line', 'pie', 'table', 'scatter')`

**`config` JSONB example:**
```json
{
  "x_axis": "month",
  "y_axis": "revenue",
  "orientation": "v",
  "barmode": "group",
  "colors": ["#1f77b4", "#ff7f0e"],
  "sort_x": {"by": "month", "direction": "asc"},
  "sort_color": {"by": "revenue_sum", "direction": "desc"}
}
```

**Indexes:**
- `idx_graphs_dashboard_name` — `UNIQUE` index on `(dashboard_id, name)`
- `idx_graphs_dashboard` — B-tree index on `dashboard_id`

---

### `filters` — Global Filters

Stores reusable filter definitions. Filters are not tied to a specific dashboard; they are linked via the `dashboard_filters` many-to-many join table.

```sql
CREATE TABLE filters (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name            VARCHAR(255) UNIQUE NOT NULL,
    type            filter_type NOT NULL,
    config          JSONB NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

| Column       | Type         | Constraints                              | Description                    |
| ------------ | ------------ | ---------------------------------------- | ------------------------------ |
| `id`         | `UUID`       | `PRIMARY KEY`, `DEFAULT gen_random_uuid()` | Unique identifier              |
| `name`       | `VARCHAR(255)` | `UNIQUE`, `NOT NULL`                    | Filter name                    |
| `type`       | `filter_type` | `NOT NULL`                              | `select` \| `multiselect` \| `range` \| `date` |
| `config`     | `JSONB`      | `NOT NULL`                               | Filter configuration           |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, `DEFAULT now()`             | Creation timestamp             |

**ENUM type:** `filter_type` = `('select', 'multiselect', 'range', 'date')`

**`config` JSONB example:**
```json
{
  "field": "year",
  "source": "dims",
  "multi": false
}
```

**Indexes:**
- `idx_filters_name` — `UNIQUE` index on `name`

> **Intent note (CQ-101b):** Filter rows are provisioned by trusted template packages and
> shared infrastructure — there is no global-filter or dashboard-filter-binding HTTP route at
> all. The global filter CRUD routes (`GET/POST/PUT/DELETE /api/v1/filters`) and the
> dashboard filter/filter-values routes were retired; `src/mkobi/api/routes/filters.py` is a
> placeholder module that registers no route. The shared service layer (`FilterService` /
> `IFilterService` / `get_filter_service` in `src/mkobi/services/filter_service.py` and
> `src/mkobi/api/deps.py`) is retained as route-less guarded internal infrastructure and must
> not be treated as dead code. See [Dashboards API](../02-dashboards/dashboards-api.md)
> for the retirement notice.

---

## Entity Relationship Diagram (Core)

```
users                  layouts                dashboard_template_releases
  │ 1                    │ 1                         │ 1
  │                      │                           │
  │ *                    │ *                         │ *
dashboards ─────────── layouts (layout_id)    dashboards (template_release_id, ON DELETE RESTRICT)
  │ 1
  │
  │ *
graphs
  │
  │ (referenced by aggregated_data)

filters
  │
  │ (linked via dashboard_filters)
dashboards
```

---

## Cross-References

- [Processing Schema](./schema-processing.md) — `aggregated_data`, retained `processing_logs`, and internal `processing_configs`
- [Access Schema](./schema-access.md) — `dashboard_access`, `registration_requests`, `dashboard_filters`
- [Indexes](./indexes.md) — All index definitions
- [Enums](./enums.md) — All StrEnum definitions
- [Dashboards API](../02-dashboards/dashboards-api.md) — Dashboard, access, package catalog/apply and managed query endpoints
- [Auth API](../01-auth/auth-api.md) — Authentication and user management
- [Data Flow](../00-overview/data-flow.md) — How data flows through these tables
- [Access Control](../08-security/access-control.md) — Permission model and enforcement
