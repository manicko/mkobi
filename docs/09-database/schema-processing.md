---
id: schema-processing
domain: database
tags:
  - aggregated-data
  - processing-logs
  - processing-configs
  - polars
  - jsonb-normalization
  - upsert
related:
  - schema-core
  - schema-access
  - indexes
  - processing-api
  - enums
---

# Processing Schema

## Overview

The processing schema contains tables related to data processing: aggregated data storage, retained processing logs history, and package-owned processing configuration. These tables support the managed ingestion-batch, transformation, aggregation and managed query pipeline. The generic upload, aggregate-read, processing-configuration and admin-log HTTP routes were retired; these tables remain internal infrastructure and retained history.

**Schema file:** `src/mkobi/db/models/`

---

## Storage Context

The system stores only aggregated data — raw CSV files are processed and discarded. The processing pipeline:

1. CSV/CSV.gz batch member uploaded to the per-user staging residence `<UploadSettings.temp_dir>/users/<uuid>` under the configured staging root (`UPLOAD__TEMP_DIR`)
2. File parsed with **Polars**
3. Data transformed per the trusted template package's processing configuration (`processing_configs.settings`)
4. Aggregations computed (groupby, YoY, shares, custom metrics)
5. Results stored in `aggregated_data` (`dims` + `metrics` JSONB)
6. Temporary file deleted

**JSONB normalization:** Before writes, `dims` keys are sorted recursively **and** every scalar value is canonicalised to an injective stored form (see [Dimension identity](#dimension-identity) below). Key sorting alone made semantically equal objects render identically for deterministic UPSERT conflict detection; the scalar canonicalisation makes two logically distinct categories never share one stored row identity. PostgreSQL JSONB equality is sensitive to key ordering; without normalization, records with identical semantics but different key insertion orders would be treated as distinct, causing duplicate data.

---

## Tables

### `aggregated_data` — Aggregated Chart Data (CORE)

Stores pre-computed aggregated data for dashboard graphs. Each row represents one chart data point.

```sql
CREATE TABLE aggregated_data (
    id              BIGSERIAL PRIMARY KEY,
    dashboard_id    UUID NOT NULL REFERENCES dashboards(id) ON DELETE CASCADE,
    graph_id        UUID NOT NULL REFERENCES graphs(id) ON DELETE CASCADE,
    dims            JSONB NOT NULL,
    metrics         JSONB NOT NULL
);
```

| Column        | Type         | Constraints                              | Description                    |
| ------------- | ------------ | ---------------------------------------- | ------------------------------ |
| `id`          | `BIGSERIAL`  | `PRIMARY KEY`                            | Auto-incrementing identifier   |
| `dashboard_id`| `UUID`       | `NOT NULL`, `REFERENCES dashboards(id) ON DELETE CASCADE` | Parent dashboard               |
| `graph_id`    | `UUID`       | `NOT NULL`, `REFERENCES graphs(id) ON DELETE CASCADE` | Associated graph               |
| `dims`        | `JSONB`      | `NOT NULL`                               | Dimension values (key-value)   |
| `metrics`     | `JSONB`      | `NOT NULL`                               | Metric values (key-value)      |

**`dims` JSONB example:**
```json
{
  "year": "2024",
  "month": "January",
  "category": "Electronics"
}
```

**`metrics` JSONB example:**
```json
{
  "revenue": 150000.00,
  "cost": 95000.00,
  "profit": 55000.00
}
```

**Indexes:**
- `idx_aggregated_data_graph_id` — B-tree index on `graph_id`
- `idx_aggregated_data_dashboard_id` — B-tree index on `dashboard_id`
- `idx_aggregated_data_dashboard_graph` — Composite B-tree index on `(dashboard_id, graph_id)`
- `idx_aggregated_data_dims_gin` — GIN index on `dims`. The *filter* predicates use
  `->>` extraction (`=` for a scalar, `IN (…)` for a list), which does not reach it;
  the **readiness presence probe** emits `dims ? :key`, which does, and the planner
  takes the index for a key absent from the store entirely (an empty bitmap, 1 tuple,
  0.034 ms measured on the delivery store at the reachable shape). It is kept on that
  live measurement, not on a declaration (`PERF-R10`) — see
  [Indexes](./indexes.md#4-idx_aggregated_data_dims_gin)
- `uq_aggregated_data_dashboard_graph_dims` — Unique index on `(dashboard_id, graph_id, dims::text)` for UPSERT conflict detection. Row identity treats a JSON `null` dimension value and the empty string `""` as **distinct** (see [Dimension identity](#dimension-identity)). Measured 317,923,328 B (303.2 MiB) over 677,349 rows at a 206.0 B average key, 63.37 % leaf density and 34.79 % free space (`PERF-R11`); a `REINDEX CONCURRENTLY` is an operator recommendation, not a change this schema makes.

**JSONB normalization note:** The `dims` column uses recursive key sorting plus injective scalar canonicalisation before writes. Key sorting ensures that `{"a": 1, "b": 2}` and `{"b": 2, "a": 1}` produce identical JSONB representations; canonicalisation ensures that a missing value (JSON `null`) and the empty string `""`, and a non-finite number and the text `"nan"`, are distinct identities. Together they make the unique index on `dims::text` a reliable UPSERT conflict target *and* injective.

### The reserved metric coverage object

Managed ingestion writes a reserved `__mkobi_coverage` object into the same
`metrics` JSONB as the measures. It records how many source facts each stored
row stands for. The key cannot collide with a declared measure: a resource
measure id starts with a letter, so it can never equal the `__mkobi_`-prefixed
key, and a reader that addresses measures by name never matches it. **No schema
migration is involved** — it is a key inside the existing column.

```json
{
  "rtg_per_sum": 12.5,
  "duration_sec": null,
  "__mkobi_coverage": {
    "eligible_facts": 3,
    "measures": {"rtg_per_sum": {"observed": 3}, "duration_sec": {"observed": 2}},
    "pairs": {"rtg_per_sum+duration_sec": {"joint_observed": 2,
                                            "raw_sum": 25.0, "standard_sum": 2.25}}
  }
}
```

| Key | Type | Description |
| --- | --- | --- |
| `eligible_facts` | `int \| null` | Source facts the row aggregates. `null` = "not stated". |
| `measures[m].observed` | `int \| null` | Source facts that carried a numeric value for measure `m`. |
| `pairs[raw+standard].joint_observed` | `int \| null` | Source facts that observed **both** measures of a duration-family pair. |
| `pairs[raw+standard].raw_sum` / `standard_sum` | `float \| null` | The pair's jointly observed sums; present exactly when `joint_observed` is stated and positive — a stated `0` carries no sums. |

Rules that hold at the storage boundary:

- **An explicit `0` is an observation; a blank cell is not.** Version 2 of the
  processor records a blank declared numeric cell as `null` (a missing
  observation); a supplied `0` stays a real `0` and increments `observed`.
- **Null is "not stated", never zero.** A count of `0` means "measured and
  observed nothing"; `null` means the row states no coverage for that key. The
  two are never interchangeable.
- **A legacy-plus-covered merge states only what was recorded.** A row written
  before coverage existed (a "legacy part") carries no counters. When a merge
  combines it with covered rows, its present measure value counts **once** as an
  observation, while its fact and observation counts stay `null`. A key fed only
  by legacy rows therefore keeps every count `null` rather than claiming a zero.
- **A joint pair count never exceeds either of its marginal counts**, and every
  non-null count is within `eligible_facts`.
- **Legacy rows stay exactly readable.** A row with no `__mkobi_coverage` key
  reads as legacy: no count is invented and no value is reinterpreted. The
  managed query reports such charts with no `metric_coverage` object (see
  [Managed Dashboard Query API → Per-chart metric coverage](../02-dashboards/dashboards-managed-query-api.md#33-calculate-managed-dashboard-charts-and-contextual-options)).

The boundary enforces six invariants in total, enumerated once in [Backend Architecture → One authoritative schema at the storage boundary (PERF-R6)](../06-backend/architecture.md#one-authoritative-schema-at-the-storage-boundary-perf-r6); the two invariant rules listed above are the ones that bear on the read path this section describes.

The managed query repository reads these counts through an explicit JSONB path
rather than through the measure allowlist, so a legacy row yields a SQL `NULL`
count and the caller applies the value-only rule.

### Managed batch overlap state

A managed APPEND batch's overlap decision is stored on the batch row, never on an
aggregate row. Two nullable columns carry it:

| Column | Type | Meaning |
| --- | --- | --- |
| `overlap_report` | nullable `JSONB` | The persisted typed overlap report — the level, confirmation requirement, dates, per-graph counts (empty with all-zero totals in date mode), `excluded_chart_ids` and the digest. Written after preparation and before publication on both the `AWAITING_CONFIRMATION` pause and the proceed path, so a status reload can show the informational notice or the warning again after completion. |
| `confirmed_report_digest` | nullable string | The digest of the report the operator confirmed, echoed by `BatchLoadRequest.report_digest`. `confirm_load` compare-and-sets `(status, generation, warning_revision, digest)` and verifies the digest against the **persisted** report, so a stale tuple is refused with `400 INVALID_TRANSITION` and `details.current_report`. The digest covers the decision-relevant report content only — level, dates, excluded charts, confirmation requirement and the aggregate `incoming`/`matching` totals — and excludes the `identical` diagnostic, so a re-preparation cannot invalidate a confirmation. |

Both columns are derived from the batch's own prepared and published state and are
backfilled by nothing, so a historical batch reads as "no overlap decision". The
confirmation binding — prepared batch plus the report the operator saw, re-evaluated
when the published revision changes — is the canonical rule in
[Processing API → Processing Modes](../03-processing/processing-api.md#the-append-overlap-contract-product-wide-standard).
The DDL, the forward-only revisions and the downgrade behaviour are owned by
[Migration Index Policy → Forward-only nullable APPEND overlap columns](./migration-index-policy.md#11-forward-only-nullable-append-overlap-columns-000000000010-000000000011);
the operator surface is
[Upload UI → Overlap warning and Load](../07-frontend/upload-ui.md#overlap-warning-and-load-three-levels).

### Managed batch stage instants

The managed upload's observational stage timing is stored as nullable
`timestamptz` columns on the batch and member rows, written by the
compare-and-set statement that already performs each transition (plus one fenced
best-effort `finalizing` marker). `updated_at` cannot serve this role: every CAS
and the 20-second lease heartbeat overwrite it.

| Table | Column | Meaning |
| --- | --- | --- |
| `ingestion_batches` | `queued_at` | Entered `queued` (finalize, Load or redelivery). |
| `ingestion_batches` | `preparation_started_at` | The worker claimed the attempt (`preparing`). |
| `ingestion_batches` | `preparation_completed_at` | The last member was recorded prepared. |
| `ingestion_batches` | `finalizing_started_at` | The one new marker, written just before the atomic publication transaction. |
| `ingestion_batches` | `confirmation_started_at` | Entered `awaiting_confirmation`; survives a retry so the pause stays measurable. |
| `ingestion_batch_members` | `preparing_started_at` | The member entered `preparing`. |
| `ingestion_batch_members` | `prepared_at` | The member became `prepared`. |

Every column is nullable and backfilled by nothing, so an older batch or member
reads with no instants and the status projection falls back to `status`. A retry
resets the queue instant and `preparation_started_at`,
`preparation_completed_at`, `finalizing_started_at` and the member instants, so no
span from a superseded attempt enters the new chain; `confirmation_started_at` is
retained. Owned-artifact cleanup keeps its own `cleanup_status`/token columns and
is never published as a stage. The status contract that publishes these instants is
[Processing API → Managed batch stage and timing](../03-processing/processing-api.md#managed-batch-stage-and-timing);
the DDL and downgrade are owned by
[Migration Index Policy → Forward-only nullable batch stage instants](./migration-index-policy.md#12-forward-only-nullable-batch-stage-instants-000000000012).

### Dimension identity

Row identity on `aggregated_data` is the unique index `uq_aggregated_data_dashboard_graph_dims` over `(dashboard_id, graph_id, dims::text)`, so the canonical form of each dimension value must be **injective** — two logically distinct categories must never share one stored row.

**Measured width** (delivery store, 677,349 rows, 2026-12-14; `PERF-R11`): the
canonical `dims::text` identity averages **206.0 B** (min 127, p50 202, p95 250,
max 282) and the unique index that stores it is **303.2 MiB** - 56 % tuple data,
34.8 % free space from random-order page splits, and no dead entries.

The numeric and null arms are **one** rule, `utils/dimension_identity.py::render_dimension_scalar`, applied by `data/storage/manager.py::_canonicalize_dim_scalar` at every write surface and by the read path's filter predicate — so a filter value renders exactly as the identity that was stored (DP-205). The service layer (`services/aggregation_service.py::_coerce_dim_value`) deliberately keeps native scalars: the rule is applied once, at the storage boundary, where the rendered value and the `((dims)::text)` conflict target are provably identical.

| Input | Stored form |
| --- | --- |
| `None` (missing) | JSON `null` |
| non-finite `float` (`nan`, `inf`, `-inf`) | JSON `null` (`math.isfinite` guard) |
| `bool` | `"True"` / `"False"` (checked before `int`, so it never collides with `0`/`1`) |
| `int` | the exact decimal spelling, lossless at every magnitude |
| `float`, signed zero | `"0"` (`-0.0 == 0.0` is one numeric value) |
| `float`, integral and `abs(value) <= 2**53` | the integer spelling, so a `Float64` `1.0` and an `Int64` `1` are one row |
| `float`, otherwise | the shortest round-tripping `repr` (`"2.5"`, `"1e-07"`, `"1e+22"`) |
| `date` / `datetime` | `isoformat()` (keeps the `T` separator) |
| any other | `str(value)` |

Consequences:

- JSON `null` (missing) and `""` (empty string) are **distinct** identities, so a missing-value group and an empty-string group are two rows.
- A non-finite number is not a meaningful category and shares the `null` identity; it never renders to the text `"nan"` / `"inf"`, so it cannot collide with a literal text dimension. The `isfinite` guard is defense-in-depth for dimension columns the metric validator does not cover.
- Above `2**53` an equal `int` and `float` deliberately diverge: the integer keeps every digit while the float renders as its `repr`, because `2**53 + 1` is not representable as a double. Rendering that float as an integer would invent a category the source never held.
- The read path matches each identity with an explicit **null arm**: `->>` on JSON `null` yields SQL `NULL`, and `NULL = x` / `NULL IN (…)` never match, so each filter predicate is `or_(dims[key].astext <op> value, dims[key].astext.is_(None))`, added only when the filter selects the missing category (`None`). `extract_filter_values` skips `None` (it is not a selectable filter label and must not become the string `"None"`).

**Migration:** The baseline revision `000000000000` creates `aggregated_data` and all six of its indexes; no later revision rewrites stored rows, so a fresh database from the head already carries the injective identity and there is no data migration to run. The historical rewrite that normalised existing rows belonged to the pre-consolidation chain and is **omitted** from the baseline; it was **lossy by necessity**: the pre-fix code destroyed the `None`/`""` and `NaN`/`"nan"` distinctions at write time, so a `""` that once came from a `None` is indistinguishable from a genuine empty string and cannot be recovered. That history is why a pre-consolidation volume is unsupported and is reset per SPEC row 3.48 (drop and recreate). See `docs/03-processing/processing-api.md` for the identity behaviour and the APPEND duplicate risk.

### Dimension width budget

Each row's `dims` document is copied into the `((dims)::text)` unique index key,
so an unbounded document inflates the index and every upsert that touches it.
The write boundary measures the UTF-8 byte length of the canonical JSONB text
(the same serialization PostgreSQL stores) and refuses a document wider than
`MAX_CANONICAL_DIMS_BYTES` (`1024`, a module constant in
`data/storage/manager.py::MAX_CANONICAL_DIMS_BYTES`). The refusal is a typed
`DimensionWidthExceededError` raised **before** any destructive delete or upsert,
so a refused overwrite leaves the previous rows intact. It is surfaced as a
processing failure (`ErrorCode.VALIDATION_ERROR`) with a fixed, content-free
detail sentence.

Reads are **not** bounded: a row stored before the guard existed stays readable.
The guard only refuses to write a new over-budget document.

**Census (read-only).** Run this against a database before enabling new writes
for a board that may already carry oversized rows. It reports the affected
`(dashboard_id, graph_id)` pairs; repair the source data and re-ingest, or take
an explicit operator decision, before re-writing that board. Never delete or
rewrite the rows blindly -- the census is evidence, not a cleanup command.

```sql
SELECT dashboard_id,
       graph_id,
       count(*)                       AS oversized_rows,
       max(octet_length(dims::text))  AS widest_bytes
FROM aggregated_data
WHERE octet_length(dims::text) > 1024
GROUP BY dashboard_id, graph_id
ORDER BY widest_bytes DESC;
```

For the individual rows behind a pair:

```sql
SELECT id, dashboard_id, graph_id, octet_length(dims::text) AS dims_bytes
FROM aggregated_data
WHERE octet_length(dims::text) > 1024
ORDER BY dims_bytes DESC;
```

### UPSERT Expression Index

The unique index `uq_aggregated_data_dashboard_graph_dims` is defined as an **expression index**:

```sql
CREATE UNIQUE INDEX uq_aggregated_data_dashboard_graph_dims
ON aggregated_data (dashboard_id, graph_id, ((dims)::text));
```

Because the index includes a PostgreSQL expression (`((dims)::text)`), the `ON CONFLICT` clause in UPSERT statements must use the exact same expression rather than a plain column reference. The code uses `text("((dims)::text)")` in SQLAlchemy to match the expression index:

```python
stmt.on_conflict_do_update(
    index_elements=[
        AggregatedData.dashboard_id,
        AggregatedData.graph_id,
        text("((dims)::text)"),
    ],
    set={"metrics": stmt.excluded.metrics},
)
```

Using `AggregatedData.dims` (a plain column reference) would generate `ON CONFLICT (dashboard_id, graph_id, dims)`, which fails with `InvalidColumnReferenceError` because no unique index matches that plain column specification. The expression index requires the explicit `((dims)::text)` form.

**Affected methods:** `StorageManager.upsert_aggregate()` (single-row UPSERT) and `StorageManager._bulk_upsert()`, which delegates the set-based statement to `StorageManager._write_set_based()`.

**Bind form:** the rows of one chunk are bound as a single typed JSON document — one `JSONB` bind plus one dashboard UUID bind — and expanded by `jsonb_to_recordset` into the insert-from-select, so a statement carries two parameters regardless of its row count; the conflict target and the canonical `dims` are unchanged. The conflict action still assigns
`excluded.metrics` (a **replace**), which the route-less shared/legacy internal callers keep;
the managed APPEND path pre-merges the incoming document additively before this unchanged
UPSERT (see [APPEND additive merge](#append-additive-merge-managed-write-contract)). The single document replaced the array form because that form encoded every UUID and JSON value client-side per row, and that encoding dominated the write's client CPU.

**Measured shape** (delivery store, 677,349 rows, 2026-12-14; `PERF-R11`): the
arbiter is 317,923,328 B (303.2 MiB); the keys it copies total 139,556,265 B at a
206.0 B average; `pgstattuple`/`pgstatindex` report 63.37 % leaf density, 34.79 %
free space, and 0 empty or deleted pages. The free space is page-split density on
a random-UUID key, not dead entries: `REINDEX CONCURRENTLY` would recover roughly
30 % once and regress as inserts continue, so it is an operator recommendation,
never a migration or an application change.

#### APPEND additive merge (managed write contract)

For an existing `(dashboard_id, graph_id, dims)` key the **managed** APPEND merges
the stored document `E` and the incoming `I` per component, and writes the result
through the unchanged UPSERT:

- **Measure value `m`.** `obs = both stated ? E.obs + I.obs : null`; the result is
  `null` when both values are `null`, otherwise `coalesce(E.m, 0) + coalesce(I.m, 0)`.
  An observed `0.0` is preserved (the producer stores `null` only when the
  observation count is `0`); a value with zero observations, or observations with
  no value, is refused rather than guessed.
- **Counts.** `measures[m].observed`, `pairs[p].joint_observed` and `eligible_facts`
  sum when both sides state them and are `null` when either is `null` (`0` is a real
  count; `null` is unknown).
- **Pair sums.** `pairs[p].raw_sum` / `standard_sum` are `null` when the merged joint
  count is `null` or `0`, else `coalesce(E.sum, 0) + coalesce(I.sum, 0)` — the sums
  exist exactly when the pair was jointly observed.
- **Coverage.** `__mkobi_coverage` is **omitted** from the merged row when **either**
  side lacks the object (the merged population is not fully stated, so the reader
  keeps value-only arithmetic); when both carry it, its fields are merged by the
  rules above.
- **Derived values** (share, `Av`, AWW, summary means) are not stored and are never
  merged; `placements`, `duration_seconds` and `channel` are dimensions, not metrics.

A differing measure-key set is refused before the write. A matching key updates the
existing row in place — no new aggregate row or dimension is created — so the
conflict target and canonical `dims` are unchanged. A new key inserts.

---

### `dashboard_filter_values` — Filter Value Cache

Stores distinct filter values extracted from aggregated data during CSV processing. Used to populate filter UI checkboxes when a filter's `config.source` is set to `"data"`.

```sql
CREATE TABLE dashboard_filter_values (
    id              BIGSERIAL PRIMARY KEY,
    dashboard_id    UUID NOT NULL REFERENCES dashboards(id) ON DELETE CASCADE,
    filter_name     VARCHAR(255) NOT NULL,
    filter_value    VARCHAR(1024) NOT NULL
);
```

| Column        | Type         | Constraints                              | Description                    |
| ------------- | ------------ | ---------------------------------------- | ------------------------------ |
| `id`          | `BIGSERIAL`  | `PRIMARY KEY`                            | Auto-incrementing identifier   |
| `dashboard_id`| `UUID`       | `NOT NULL`, `REFERENCES dashboards(id) ON DELETE CASCADE` | Parent dashboard               |
| `filter_name` | `VARCHAR(255)` | `NOT NULL`                             | Filter/dimension name          |
| `filter_value`| `VARCHAR(1024)` | `NOT NULL`                             | Distinct value for the filter  |

**Lifecycle:** Values are extracted from aggregated data after each managed ingestion publication and cleared/re-populated on subsequent publications (idempotent overwrite). The standalone filter-values endpoint was retired; the table remains shared infrastructure for retained history and internal filter vocabulary. This table acts as a cache — it contains no data that cannot be regenerated from `aggregated_data`.

**Indexes:**
- `uq_dashboard_filter_values` — `UNIQUE` index on `(dashboard_id, filter_name, filter_value)` for idempotent writes
- `idx_dashboard_filter_values_lookup` — B-tree index on `(dashboard_id, filter_name)` for fast lookup by dashboard + filter name

See [Filter Value Source](../02-dashboards/dashboard-configuration-api.md#filter-value-source) for details on how filters use this table vs. static options.

---

### `processing_logs` — Processing History (retained)

Retains the status history of data processing tasks from start to completion or failure.
The admin processing-log HTTP routes were retired and the table remains retained history
for worker diagnostics and cleanup sweeps.

```sql
CREATE TABLE processing_logs (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    dashboard_id    UUID REFERENCES dashboards(id) ON DELETE CASCADE,
    status          processing_status NOT NULL,
    message         VARCHAR(1000),
    started_at      TIMESTAMPTZ,
    finished_at     TIMESTAMPTZ,
    error_code      VARCHAR(50),
    detail          VARCHAR(1000)
);
```

| Column        | Type            | Constraints                              | Description                    |
| ------------- | --------------- | ---------------------------------------- | ------------------------------ |
| `id`          | `UUID`          | `PRIMARY KEY`, `DEFAULT gen_random_uuid()` | Unique identifier              |
| `dashboard_id`| `UUID`          | `REFERENCES dashboards(id) ON DELETE CASCADE` | Associated dashboard (optional) |
| `status`      | `processing_status` | `NOT NULL`                           | Current processing status      |
| `message`     | `VARCHAR(1000)` | Nullable                                 | Status or fixed failure-class message |
| `started_at`  | `TIMESTAMPTZ`   | Nullable                                 | Processing start timestamp     |
| `finished_at` | `TIMESTAMPTZ`   | Nullable                                 | Processing end timestamp       |
| `error_code`  | `VARCHAR(50)`   | Nullable                                 | Machine-readable `ErrorCode` for RFC 9457 reporting |
| `detail`      | `VARCHAR(1000)` | Nullable                                 | Structured, client-facing failure detail (e.g. names of skipped charts); never raw exception text |

**Retention on dashboard deletion (197 §12):** `dashboard_id` is
`ON DELETE CASCADE`, so deleting a dashboard deletes its processing logs in the
same transaction. That explicit deletion trigger overrides the 90-day retention
window for that dashboard's logs; the `cleanup_old_logs` sweep remains the bound
for logs of dashboards that still exist. See
`.ai/research/197-processing-log-retention-policy.md` §12.

**ENUM type:** `processing_status` = `('started', 'queued', 'uploaded', 'processing', 'completed', 'failed')`

**Status lifecycle:**
```
started → queued → processing → completed
started → uploaded → processing → completed   (legacy: `uploaded` is no longer written by admission)
                             ↘ failed
queued → failed   (settlement/compensation: a deliberate conditional compare-and-set, not a valid_transitions() edge)
```

There is no `success` value — it was a legacy alias of `completed` and was removed
by revision `4479eb53fd4e`. The `queued` value was added by revision
`c3d4e5f6a7b8`. `uploaded` is retained for pre-deployment rows and remains the age
sweep's selector; `queued` is **excluded** from that sweep, because age alone cannot
distinguish a stranded accepted upload from a merely backlogged one. A `queued` row can
still be moved to `failed` by the acceptance path's compensation or by the cohort-gated
settlement sweep, both as a deliberate conditional compare-and-set that does not consult
`ProcessingStatus.valid_transitions()`. **No job id is persisted** for these rows and no
column was added; the identity is derived as `legacy-upload-{task_id}`. The `error_code`
column was added by revision `82739c97fde1`;
the nullable `detail` column was added by revision `e5f6a7b8c9d0` (DP-104).

**Indexes:**
- `idx_processing_logs_dashboard_id` — B-tree index on `dashboard_id`
- `idx_processing_logs_status_finished_at` — B-tree index on `(status, finished_at)`
- `idx_processing_logs_status_started_at` — B-tree index on `(status, started_at)`
- `idx_processing_logs_started_at` — B-tree index on `started_at`, satisfying the repository's unconditional `ORDER BY started_at DESC`

---

### `processing_configs` — Processing Configuration

Stores data processing settings for each dashboard. One-to-one relationship with `dashboards`.
The generic processing-config HTTP endpoints were retired; the table is provisioned by
trusted template package apply and read by the worker and package internals.

```sql
CREATE TABLE processing_configs (
    dashboard_id    UUID PRIMARY KEY REFERENCES dashboards(id) ON DELETE CASCADE,
    settings        JSONB NOT NULL,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

| Column        | Type         | Constraints                              | Description                    |
| ------------- | ------------ | ---------------------------------------- | ------------------------------ |
| `dashboard_id`| `UUID`       | `PRIMARY KEY`, `REFERENCES dashboards(id) ON DELETE CASCADE` | Dashboard ID (also primary key) |
| `settings`    | `JSONB`      | `NOT NULL`                               | Processing configuration       |
| `updated_at`  | `TIMESTAMPTZ` | `NOT NULL`, `DEFAULT now()`             | Last update timestamp          |

**`settings` JSONB example:**
```json
{
  "loader": "sales_loader",
  "date_column": "event_date",
  "timezone": "UTC",
  "encoding": "UTF-8",
  "separator": ",",
  "decimal_separator": null,
  "column_types": {
    "revenue": "float",
    "cost": "float"
  },
  "date_format": null,
  "metric_agg": "sum"
}
```

**Available settings fields:**
| Field | Type | Description |
| ----- | ---- | ----------- |
| `loader` | string | Loader identifier for data source type |
| `date_column` | string | Primary date column for time-based operations |
| `timezone` | string | Timezone for date processing (default: "UTC") |
| `encoding` | string | File encoding (default: "UTF-8") |
| `separator` | string | CSV delimiter character (default: ",") |
| `decimal_separator` | string | Decimal separator for float columns (e.g., "," for EU format) |
| `column_types` | object | Column type casting map (e.g., `{"age": "int", "price": "float"}`) |
| `date_format` | string | Date format string for parsing input dates |
| `renames` | object | Column renaming map |
| `computed_fields` | array | Computed column expressions via formula parser |
| `filters` | array | Row-level filter conditions |
| `groupby` | array | Columns to group by |
| `aggregations` | array | Aggregation configuration definitions |
| `yoy_config` | object | Year-over-year comparison settings |
| `share_config` | object | Share calculation configuration |
| `custom_metrics` | array | Custom metric formulas |
| `metric_agg` | string | Default aggregation function for metrics (`sum`, `mean`, `min`, `max`, `count`) |

**Note:** This table stores configuration only, not business logic. Processing logic is implemented in the service layer (`src/mkobi/services/`).

---

## Entity Relationship Diagram (Processing)

```
dashboards (1) ──────── (*) aggregated_data
  │                      │
  │                      │ (*)
  │                      │
  │ (1)                  graphs
  │
  │ (1) ──────── (1) processing_configs
  │
  │ (1) ──────── (*) processing_logs
```

---

## Cross-References

- [Core Schema](./schema-core.md) — `users`, `layouts`, `dashboards`, `graphs`, `filters`
- [Access Schema](./schema-access.md) — `dashboard_access`, `registration_requests`, `dashboard_filters`
- [Indexes](./indexes.md) — All index definitions
- [Enums](./enums.md) — All StrEnum definitions
- [Processing API](../03-processing/processing-api.md) — Managed ingestion batch contract, processing modes and reset
- [Task Queue](../03-processing/task-queue.md) — Background processing architecture
- [Data Flow](../00-overview/data-flow.md) — End-to-end data processing pipeline
- [Admin API](../04-admin/admin-api.md) — Processing log viewer
