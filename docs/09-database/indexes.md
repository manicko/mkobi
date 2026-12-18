---
id: indexes
domain: database
tags:
  - indexes
  - btree
  - gin
  - jsonb-indexing
  - query-optimization
  - unique-indexes
related:
  - schema-core
  - schema-processing
  - schema-access
  - enums
---

# Database Indexes

## Overview

This document lists all indexes defined across the 16 database tables (15
application tables plus Alembic's own `alembic_version`). Most indexes are created
in the single baseline migration (`alembic/versions/000000000000_initial_schema.py`);
revisions `000000000002`, `000000000003`, `000000000007`, `000000000009`,
`000000000013` and `000000000014` add the remainder (see the [Model/chain index
census](#modelchain-index-census)).
Every index is declared in the ORM models under `src/mkobi/db/models/` so
`alembic check` stays clean.

**Total indexes:** 53 (measured on the migrated schema at revision
`000000000014`; see [Model/chain index census](#modelchain-index-census)). The
managed audience expression index added by revision `000000000003` is among them, as
are the ingestion paging B-tree (`ix_ingestion_paging`) added by revision
`000000000007`, the managed ISO-date expression index added by revision
`000000000009`, the managed audience-and-period expression index added by
revision `000000000013`, and the trusted template-release projection and dashboard
reference indexes added by revision `000000000014`
(`dashboard_template_releases_pkey`, `uq_dashboard_template_releases_digest`,
`uq_dashboard_template_releases_package_version` and
`idx_dashboards_template_release_id`).

---

## Index Reference

### 1. `idx_aggregated_data_graph_id`

**Table:** `aggregated_data`
**Type:** B-tree
**Column(s):** `graph_id`

```sql
CREATE INDEX idx_aggregated_data_graph_id ON aggregated_data(graph_id);
```

**Purpose:** Accelerates lookups of aggregated data by graph. Used when fetching chart data for a specific graph.

---

### 2. `idx_aggregated_data_dashboard_id`

**Table:** `aggregated_data`
**Type:** B-tree
**Column(s):** `dashboard_id`

```sql
CREATE INDEX idx_aggregated_data_dashboard_id ON aggregated_data(dashboard_id);
```

**Purpose:** Accelerates lookups of aggregated data by dashboard. Used when loading all data for a dashboard view.

---

### 3. `idx_aggregated_data_dashboard_graph`

**Table:** `aggregated_data`
**Type:** B-tree (composite)
**Column(s):** `dashboard_id`, `graph_id`

```sql
CREATE INDEX idx_aggregated_data_dashboard_graph ON aggregated_data(dashboard_id, graph_id);
```

**Purpose:** Accelerates queries that filter by both dashboard and graph simultaneously. Optimizes the most common data retrieval pattern.

---

### 4. `idx_aggregated_data_dims_gin`

**Table:** `aggregated_data`
**Type:** GIN (Generalized Inverted Index)
**Column(s):** `dims`

```sql
CREATE INDEX idx_aggregated_data_dims_gin ON aggregated_data USING GIN (dims);
```

**Purpose:** A GIN index on the `dims` column, and **the readiness presence probe
uses it**. `AggregatedDataRepository.dimension_presence_statement` emits
`dims ? :key` (bind-typed as text, the jsonb key-existence operator the default
`jsonb_ops` opclass indexes) for the field a request's vocabulary probe left
silent. Whether the planner takes the GIN depends on the key's distribution
across the store; the three answers were measured on the delivery store at the
reachable shape (a standalone 100,000-row dashboard as a minority of a
777,349-row table, planner defaults, `EXPLAIN (ANALYZE, BUFFERS)`, 2026-12-14):

| answer | measured path | rows examined | time |
|---|---|---:|---:|
| key present on this dashboard | Index Only Scan on `idx_aggregated_data_dashboard_id` (1 row) + 1-row Seq Scan | 2 | 0.017-0.031 ms |
| key absent here, carried by 269,892 corpus rows | Seq Scan of the whole table (the GIN's candidate set is too large to win) | 777,350 | 3.6-4.2 s |
| key absent from the store entirely | **Bitmap Index Scan on `idx_aggregated_data_dims_gin`** (0 index tuples) + Bitmap Heap Scan | 1 | 0.034 ms |

The third answer exists only because the GIN's posting list is empty: without the
index it becomes the same whole-table scan the second answer already pays. The
index is therefore kept on a live measurement, not on a declaration — decision
`PERF-R10` in the [decision register](../00-overview/decision-register.md), with
the gate evidence in `tests/test_aggregated_dims_index_gate.py`.

**What the *filter* predicates use.** `AggregatedDataRepository._graph_filter_conditions`
builds one predicate per submitted filter key, over the `dims` column:

| Submitted value | Compiled predicate | Reaches `idx_aggregated_data_dims_gin`? |
| --------------- | ------------------ | ---------------------------------------- |
| Scalar | `dims ->> :key = :value` (`==`) | **No** |
| `list[str]` (non-empty) | `dims ->> :key IN (…)` (`.in_()`) | **No** |
| `list[str]` (empty) | no predicate at all — imposes no constraint | n/a |
| (count query) | the same predicate set over a `COUNT(*)` | **No** |

**Which operators are reachable, corrected.** Only the **extraction** operators —
**`->>`**, **`->`**, **`#>`** and **`#>>`** — are unreachable on this index shape; none
is a GIN-indexable operator for a bare column. What makes them unreachable is that
they **return `text` or `jsonb`**, not a key-containment result, so the default
`jsonb_ops` opclass does not index them. That is the precise claim; it is **not**
true that `@>` is unreachable, and **not** true that `jsonb_exists_any` is
unreachable:

- **`?` (key existence) reaches it**, and is what the readiness probe emits: the
  third row of the table above is a Bitmap Index Scan on this index.
- **`@>` (containment) does reach it.** A predicate such as `dims @> '{"year":"2024"}'`
  produces a **Bitmap Index Scan** on this index whenever the planner is not permitted
  to fall back to a sequential scan (`enable_seqscan = off`). A previous revision of
  this document asserted that neither `@>` nor `->>` reaches the index; the `@>` half of
  that was measured-false and is corrected here.
- **`@@` (jsonb path match) does reach it** too, for the same reason: it is one of the
  operators the default `jsonb_ops` opclass indexes.
- **`jsonb_exists_any` (the `?|` operator, "do any of the strings in this `text[]`
  exist as top-level keys or array elements") does reach it.** The default `jsonb_ops`
  GIN opclass indexes exactly six operators — `@>`, `@?`, `@@`, `?`, **`?|`** and `?&` —
  and `?|` is one of them, so a predicate such as `dims ?| ARRAY['year','region']`
  produces a **Bitmap Index Scan** on this index. A previous revision of this document
  listed `jsonb_exists_any` among the unreachable operators; that was false and is
  corrected here.

`pg_stat_user_indexes` reports `idx_scan = 0` for this index on a quiet store. That
counter cannot separate "unused" from "unexercised": it was read in a window in
which no readiness probe ran. The use above is measured with `EXPLAIN (ANALYZE,
BUFFERS)` on a live presence statement, not inferred from the counter.

**Note:** GIN is not the optimal index type for the range-shaped queries this schema
runs, and its write cost travels with every upsert. It is kept because one live
answer path needs it (`PERF-R10`); a change to that assessment needs a delivery-store
measurement in which no live answer uses it. GIN index size tracks the number of
distinct keys and distinct values per document rather than the row count (43.3 MiB
here, `pg_relation_size`), so no per-volume write-cost constant can be derived from
it.

---

### 5. `idx_dashboard_access_user`

**Table:** `dashboard_access`
**Type:** B-tree
**Column(s):** `user_id`

```sql
CREATE INDEX idx_dashboard_access_user ON dashboard_access(user_id);
```

**Purpose:** Accelerates lookups of all dashboards a user has access to. Used when listing a user's accessible dashboards (`GET /api/v1/dashboards/my`).

---

### 6. `idx_dashboard_access_dashboard`

**Table:** `dashboard_access`
**Type:** B-tree
**Column(s):** `dashboard_id`

```sql
CREATE INDEX idx_dashboard_access_dashboard ON dashboard_access(dashboard_id);
```

**Purpose:** Accelerates lookups of all users who have access to a specific dashboard. Used for access management in the admin panel.

---

### 7. `idx_graphs_dashboard`

**Table:** `graphs`
**Type:** B-tree
**Column(s):** `dashboard_id`

```sql
CREATE INDEX idx_graphs_dashboard ON graphs(dashboard_id);
```

**Purpose:** Accelerates lookups of all graphs belonging to a dashboard. Used when loading graph definitions for a dashboard view.

---

## Additional Indexes

The following indexes are also defined in the schema:

| Index Name                                | Table                | Type      | Column(s)              | Purpose                          |
| ----------------------------------------- | -------------------- | --------- | ---------------------- | -------------------------------- |
| `idx_users_email`                         | `users`              | `UNIQUE`  | `email`                | Enforce unique emails            |
| `idx_users_role`                          | `users`              | B-tree    | `role`                 | Filter users by role             |
| `idx_layouts_name`                        | `layouts`            | `UNIQUE`  | `name`                 | Enforce unique layout names      |
| `idx_dashboards_name`                     | `dashboards`         | `UNIQUE`  | `name`                 | Enforce unique dashboard names   |
| `idx_dashboards_layout_id`                | `dashboards`         | B-tree    | `layout_id`            | Resolve dashboards by layout     |
| `idx_dashboards_template_release_id`      | `dashboards`         | B-tree    | `template_release_id`  | Resolve dashboards by trusted template release (added by revision `000000000014`) |
| `idx_dashboards_created_by`               | `dashboards`         | B-tree    | `created_by`           | Resolve dashboards by creator    |
| `dashboard_template_releases_pkey`        | `dashboard_template_releases` | `UNIQUE` | `id` | Primary key index over the deterministic release id |
| `uq_dashboard_template_releases_digest`   | `dashboard_template_releases` | `UNIQUE` | `release_digest` | Content-addressed release uniqueness (revision `000000000014`) |
| `uq_dashboard_template_releases_package_version` | `dashboard_template_releases` | `UNIQUE` | `package_key`, `version` | One immutable release digest per package version (revision `000000000014`) |
| `idx_graphs_dashboard_name`               | `graphs`             | `UNIQUE`  | `dashboard_id`, `name` | Enforce unique graph names per dashboard |
| `idx_filters_name`                        | `filters`            | `UNIQUE`  | `name`                 | Enforce unique filter names      |
| `dashboard_filters_pkey`                  | `dashboard_filters`  | `UNIQUE`  | `dashboard_id`, `filter_id` | Primary key index over the join table |
| `idx_registration_requests_reviewed_by`   | `registration_requests` | B-tree | `reviewed_by`          | Resolve requests by reviewing admin |
| `registration_requests_email_key`         | `registration_requests` | `UNIQUE` | `email`             | Enforce unique request emails   |
| `idx_processing_logs_dashboard_id`        | `processing_logs`    | B-tree    | `dashboard_id`         | Filter logs by dashboard         |
| `idx_processing_logs_status_finished_at`  | `processing_logs`    | B-tree    | `status`, `finished_at` | Status-based filtering for completed-log cleanup |
| `idx_processing_logs_status_started_at`   | `processing_logs`    | B-tree    | `status`, `started_at` | Status-based filtering for stale-log cleanup |
| `idx_processing_logs_started_at`          | `processing_logs`    | B-tree    | `started_at`           | Satisfy the repository's unconditional `ORDER BY started_at DESC` |
| `uq_aggregated_data_dashboard_graph_dims` | `aggregated_data`    | `UNIQUE`  | `dashboard_id`, `graph_id`, `((dims)::text)` | UPSERT conflict detection and additive merge target (expression index) |
| `idx_aggregated_data_dashboard_graph_audience` | `aggregated_data` | B-tree | `dashboard_id`, `graph_id`, `((dims ->> 'audience'))` | Managed audience predicate access path (expression index) |
| `idx_aggregated_data_dashboard_graph_date` | `aggregated_data` | B-tree | `dashboard_id`, `graph_id`, `((dims ->> 'date'))` | Managed period predicate access path; serves the exact represented-date stage of date-only APPEND overlap detection (expression index) |
| `idx_aggregated_data_dashboard_graph_audience_date` | `aggregated_data` | B-tree | `dashboard_id`, `graph_id`, `((dims ->> 'audience'))`, `((dims ->> 'date'))` | Managed audience-and-date scope in one index condition; stops the planner falling back to a dashboard-wide scan at the shipped `random_page_cost` (expression index) |
| `uq_dashboard_filter_values`              | `dashboard_filter_values` | `UNIQUE` | `dashboard_id`, `filter_name`, `filter_value` | Idempotent filter value writes |
| `idx_dashboard_filter_values_lookup`      | `dashboard_filter_values` | B-tree | `dashboard_id`, `filter_name` | Fast lookup of filter values by dashboard + name |
| `ix_ingestion_recovery`                   | `ingestion_batches`  | B-tree    | `status`, `expires_at`, `lease_deadline` | Recovery eligibility sweep |
| `ix_ingestion_dashboard`                  | `ingestion_batches`  | B-tree    | `dashboard_id`, `created_at` | Resolve batches by dashboard |
| `ix_ingestion_cleanup`                    | `ingestion_batches`  | B-tree    | `cleanup_status`, `cleanup_deadline` | Cleanup eligibility sweep |
| `ix_ingestion_paging`                     | `ingestion_batches`  | B-tree    | `updated_at`, `id`     | Ordered recovery/cleanup keyset sweep |
| `uq_ingestion_member_order`               | `ingestion_batch_members` | `UNIQUE` | `batch_id`, `ordinal` | Unique member position per batch |
| `uq_ingestion_member_original`            | `ingestion_batch_members` | `UNIQUE` | `batch_id`, `original_reference` | Unique original reference per batch |
| `ingestion_batches_job_id_key`            | `ingestion_batches`  | `UNIQUE`  | `job_id`               | Enforce unique job ids           |

> The ingestion indexes are created by revision `000000000002`
> (`ix_ingestion_recovery`, `ix_ingestion_dashboard`, `ix_ingestion_cleanup`,
> `ingestion_batches_job_id_key`, `uq_ingestion_member_order`,
> `uq_ingestion_member_original`) except `ix_ingestion_paging`, added by revision
> `000000000007` as the ordered access path for the two reconciler keyset sweeps.

> **Date-only APPEND overlap detection needs no new aggregate index.** The
> represented-dates probe (`represented_dates_in_range`), run only inside intersecting
> stored/incoming bounds, uses `idx_aggregated_data_dashboard_graph_date` on
> `((dims ->> 'date'))`; the stored bounds aggregate uses the published period
> access path. A reserved future full-key policy would probe
> `uq_aggregated_data_dashboard_graph_dims` on `(dashboard_id, graph_id,
> ((dims)::text))` at its declared aggregate grain. The measured plan (task 328)
> nested-loops into that unique index with all three key columns bound and
> index-scans the date expression, so no additional aggregate index shipped. The
> `ix_ingestion_*` indexes below serve batch recovery and cleanup, not the aggregate
> read.

> The join table `dashboard_filters` carries exactly one index,
> `dashboard_filters_pkey`, over `(dashboard_id, filter_id)`; its composite
> primary key builds it. A separate non-unique index over the same columns was
> dropped by revision `f47ac18b5b9e` because it only duplicated the primary
> key's column set.

---

## Expression Indexes

### `uq_aggregated_data_dashboard_graph_dims`

This is a **unique expression index** — it includes a PostgreSQL expression rather than a plain column reference:

```sql
CREATE UNIQUE INDEX uq_aggregated_data_dashboard_graph_dims
ON aggregated_data (dashboard_id, graph_id, ((dims)::text));
```

The `((dims)::text)` expression casts the JSONB `dims` column to text for deterministic comparison. This is necessary for UPSERT conflict detection because PostgreSQL JSONB equality is sensitive to key ordering. Combined with recursive key sorting in the application layer, this ensures that dimension sets with identical semantics produce identical text representations.

**Important:** The `ON CONFLICT` clause in SQLAlchemy UPSERT statements must use the matching expression:

```python
text("((dims)::text)")
```

A plain column reference (`AggregatedData.dims`) would fail with `InvalidColumnReferenceError` because no unique index matches that specification.

**Measured size, width and bloat** (delivery store, 677,349 rows, 2026-12-14;
decision `PERF-R11`): the relation is **317,923,328 B (303.2 MiB)** while the
`dims::text` keys it copies total 139,556,265 B (133 MiB) at an average of
206.0 B (`octet_length(dims::text)`: min 127, p50 202, p95 250, max 282).
`pgstattuple` puts 178,935,320 B (56.3 %) in tuple data and 110,590,940 B
(34.79 %) in free space; `pgstatindex` reports 0 empty and 0 deleted pages,
leaf density 63.37 % and leaf fragmentation 47.64 %. The free space is inside
leaf pages from page splits on a random-UUID key, **not** reclaimable dead
entries: a fresh build would approach ~90 % density (~200 MiB, ~30 % smaller),
at the cost of one `REINDEX CONCURRENTLY` whose gain new inserts erode. The
rebuild is an operator recommendation, not an action the application or a
migration takes; the index definition and the conflict target are unchanged.

### `idx_aggregated_data_dashboard_graph_audience`

The managed audience access path, created by revision
`000000000003` (not the baseline). It is a B-tree over the dashboard/graph prefix
and the text expression for the audience dimension:

```sql
CREATE INDEX idx_aggregated_data_dashboard_graph_audience
ON aggregated_data (dashboard_id, graph_id, ((dims ->> 'audience')));
```

The managed query repository renders the trusted `audience` key as a SQL
**literal** (`DashboardQueryRepository._audience_key`) so this expression matches
the predicate even under a generic prepared plan; every client value stays a bind
parameter. The operator path for a populated database (concurrent build and the
invalid-index retry) is the section 5 procedure in
[Migration Index-DDL Policy](./migration-index-policy.md).

### `idx_aggregated_data_dashboard_graph_date`

The managed period access path, created by revision `000000000009` (not the
baseline). It is a B-tree over the dashboard/graph prefix and the text expression
for the date dimension:

```sql
CREATE INDEX idx_aggregated_data_dashboard_graph_date
ON aggregated_data (dashboard_id, graph_id, ((dims ->> 'date')));
```

The typed form `((dims ->> 'date')::date)` cannot be indexed: casting `text` to
`date` is `STABLE` because it depends on `DateStyle`, and PostgreSQL refuses a
non-`IMMUTABLE` index expression. The stored value is always `date.isoformat()`
(`package_batch`), so text order is chronological order and a text range is the
exact day range. `DashboardQueryRepository.row_conditions` therefore emits the
implied ISO-text bound beside each typed date predicate and the
`[Y-01-01, Y-12-31]` text range beside the profile-year predicate, with the
trusted `date` key rendered as a SQL **literal** (`_date_key`) so the same
expression matches under a generic prepared plan. The bounds are implied and
cannot change a result; they only make the period sargable, which removes the
per-query heap disk reads and cuts `EXPLAIN (ANALYZE)` time by 76–82 % on a
period clipped to two months or less. A full-span read keeps its existing plan.
The operator path for a populated database (concurrent build and the
invalid-index retry) is the section 5 procedure in
[Migration Index-DDL Policy](./migration-index-policy.md).

### `idx_aggregated_data_dashboard_graph_audience_date`

The managed audience-and-period access path, added by revision `000000000013` (not
the baseline). It is a B-tree over the dashboard/graph prefix and the text
expressions for the audience and date dimensions:

```sql
CREATE INDEX idx_aggregated_data_dashboard_graph_audience_date
ON aggregated_data (dashboard_id, graph_id, ((dims ->> 'audience')), ((dims ->> 'date')));
```

The audience equality and the ISO-text period range become **one** index condition,
so the planner reads a graph's low-selectivity scope by index instead of falling back
to a dashboard-wide scan. At the shipped `random_page_cost = 4` the `channel` graph's
10× scope is 313,760 of 6,773,490 rows (4.63 %), and each of the two half-covering
indexes prices that scope's random heap fetches above a whole-table sequential scan.
The composite is 50 MB on the 6.77 M-row table. Every insert or upsert appends to it,
so it is a real write-path cost as well as a read path.

The revision records state only. On a populated table it raises
`AudienceDateIndexRequiresOutOfBandBuild` rather than building under a table-wide
write lock, so the index is created first, outside Alembic, with
`CREATE INDEX CONCURRENTLY` on the populated table; the revision's own statement is a
no-op once the valid index exists, and its refusal message prints that statement. The
build-and-retry procedure is the section 5 procedure in
[Migration Index-DDL Policy](./migration-index-policy.md). The choice and its
write-path cost are recorded in
[`TRR-R9`](../00-overview/decision-register.md#capacity-and-admission).

---

## Managed read access paths

The managed package-query read builds its predicates in
`DashboardQueryRepository.row_conditions`: equality on `dashboard_id` and `graph_id`,
the trusted `audience` key, optional `category` and `advertiser` equality or
membership predicates, and an ISO-text range over the trusted `date` key whenever the
chart's scope carries dates. Both trusted keys are rendered as SQL literals, so a
generic prepared plan still matches the expression index.

| Predicate combination | Index reached | What the index does |
| --- | --- | --- |
| `(dashboard_id, graph_id, audience)` | `idx_aggregated_data_dashboard_graph_audience`, whose three columns the composite's leading prefix matches as well | Returns the chart's audience scope from the index; the graph and audience are index conditions, not heap filters |
| `(dashboard_id, graph_id, date)` | `idx_aggregated_data_dashboard_graph_date`; in the composite, `date` sits behind an audience equality this predicate does not supply | Returns the chart's period scope from the index; the date range is an index condition |
| `(dashboard_id, graph_id, audience, date)` | `idx_aggregated_data_dashboard_graph_audience_date` | The audience equality and the period range in one condition, so a 4.63 % scope is read by index instead of scanning the dashboard |
| Any of the above `+ category` | none | `category` has no index of its own and stays a residual predicate over the rows the chosen index returns |
| Any of the above `+ advertiser` | none | `advertiser` has no index of its own and stays a residual predicate over the rows the chosen index returns |

Before revision `000000000013` the audience-and-date combination had no covering
index: each half-covering index matched only its own predicate, and at the shipped
`random_page_cost = 4` the planner preferred a whole-table scan to the heap fetches
that a 4.63 % scope implied. `category` and `advertiser` still have none; adding them
never changes which index is chosen, only how many returned rows are rechecked.

---

## Index Strategy Summary

| Pattern                    | Index Type | Tables Affected                          |
| -------------------------- | ---------- | ---------------------------------------- |
| Primary key lookups        | Hash (implicit) | All tables                          |
| Foreign key lookups        | B-tree     | `aggregated_data`, `dashboard_access`, `dashboards` (`template_release_id`), `graphs`, `processing_logs` |
| JSONB containment queries  | GIN        | `aggregated_data` (dims) - declared but **not used by the application**; see [`idx_aggregated_data_dims_gin`](#4-idx_aggregated_data_dims_gin) |
| Unique constraints         | `UNIQUE`   | `users`, `layouts`, `dashboards`, `graphs`, `filters`, `aggregated_data`, `dashboard_template_releases` |
| Composite filters          | B-tree     | `aggregated_data`, `dashboard_access`, `dashboard_filters` |

---

## Model/chain index census

A short factual record of the migrated schema, measured on the hermetic test
stack (`.\Makefile.ps1 test-up`). The figures are the live ones, not the plan's.

| Quantity                        | Measured |
| ------------------------------- | -------- |
| Base tables (incl. `alembic_version`) | 16 |
| Application tables              | 15 |
| Foreign-key constraints         | 17 |
| PostgreSQL ENUM types           | 9 |
| Indexes (all, incl. primary keys) | 53 |

The table count includes the two `ingestion_batches` tables added by revision
`000000000002` (14 application tables plus `alembic_version` is 15 before revision
`000000000014`), and revision `000000000014` adds `dashboard_template_releases`
(15 application tables plus `alembic_version` is 16). The index total includes the
managed audience expression index added by revision `000000000003`
(`idx_aggregated_data_dashboard_graph_audience`), the managed ISO-date expression
index added by revision `000000000009`
(`idx_aggregated_data_dashboard_graph_date`) and the managed audience-and-date
expression index added by revision `000000000013`
(`idx_aggregated_data_dashboard_graph_audience_date`), which raise
`aggregated_data` to nine indexes, the ingestion paging B-tree added by revision
`000000000007`, and revision `000000000014`'s three
`dashboard_template_releases` indexes plus `idx_dashboards_template_release_id`.
The `ingestion_batches` table now carries four B-trees
(`ix_ingestion_recovery`, `ix_ingestion_dashboard`, `ix_ingestion_cleanup`,
`ix_ingestion_paging`) plus its primary key and its unique `job_id` key.

Indexes declared by a model versus created by the chain: **every index on an
application table is both created by the chain and declared in a model**, which
is why `.\Makefile.ps1 migration-check` reports *"No new upgrade operations
detected."* The two filter-value indexes (`uq_dashboard_filter_values`,
`idx_dashboard_filter_values_lookup`, both created by the baseline (`alembic/versions/000000000000_initial_schema.py`)
are declared in `src/mkobi/db/models/dashboard_filter_values.py::__table_args__`.
The only index not declared by a model is `alembic_version_pkc`, which belongs to
Alembic's own version table, not to the application schema.

---

## Cross-References

- [Core Schema](./schema-core.md) — Core table definitions
- [Processing Schema](./schema-processing.md) — Processing table definitions
- [Access Schema](./schema-access.md) — Access table definitions
- [Enums](./enums.md) — All StrEnum definitions
- [Dashboards API](../02-dashboards/dashboards-api.md) — Query patterns using these indexes
- [Processing API](../03-processing/processing-api.md) — Data retrieval and filter query patterns
