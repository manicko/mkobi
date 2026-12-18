---
id: data-flow
domain: overview
tags:
  - data-pipeline
  - upload
  - processing
  - aggregation
  - storage
  - visualization
related:
  - system-overview
  - processing-api
  - schema-core
  - dashboards-api
---

# Data Flow

## End-to-End Flow: Managed Ingestion to Display

```
Template selection (Admin)
    │
    ▼
POST /api/v1/dashboards/packages/{package_key}/apply  → trusted package binding
    │
    ▼
User (Browser) → ManagedDashboardActions → ManagedBatchUploadModal
    │
    ▼
1. MANAGED INGESTION BATCH
   ├─ GET  /api/v1/dashboards/:id/ingestion-batches/capabilities
   ├─ POST /api/v1/dashboards/:id/ingestion-batches        (create batch)
   ├─ PUT  /api/v1/dashboards/:id/ingestion-batches/:batch/members/:member
   ├─ POST /api/v1/dashboards/:id/ingestion-batches/:batch/finalize
   ├─ POST /api/v1/dashboards/:id/ingestion-batches/:batch/load
   │    ├─ File streamed to <temp_dir>/users/<uuid> residence (staging)
   │    ├─ MIME type detected from bytes (libmagic, required)
   │    ├─ Stored name = log id + extension from the verdict
   │    └─ Processing task submitted to Redis / RQ
   └─ Overlap report decides: none (silent) / date warning with
      AWAITING_CONFIRMATION (Append anyway or Cancel upload)
    │
    ▼
2. PREPARE AND PARSE
   ├─ Read file with Polars (UTF-8 encoding)
   └─ Validate structure against the trusted processing configuration
    │
    ▼
3. TRANSFORM
   ├─ Apply transformations per loader configuration
   ├─ Custom metrics evaluated (formula parser)
   └─ Data types normalized
    │
    ▼
4. AGGREGATE
   ├─ Per-chart GROUP BY (graph dimensions + filter dimensions)
   ├─ YoY (Year-over-Year) calculations
   ├─ Share/ratio computations
   ├─ Custom metric aggregation
   └─ Additive components merged on APPEND; full rebuild on OVERWRITE
    │
    ▼
5. SAVE TO POSTGRESQL
   ├─ Write to aggregated_data table (JSONB dims+metrics)
   ├─ Rebuild shared dashboard_filter_values vocabulary
   ├─ Dim values stringified, so one category is one row
   └─ Temp file unlinked AFTER the commit
      (and on every terminal state — see below)
    │
    ▼
6. FRONTEND REQUESTS DATA
   POST /api/v1/dashboards/{dashboard_id}/package-query
   ├─ Access check inside one REPEATABLE READ snapshot
   ├─ Filters and additive reductions applied (SQL / service)
   └─ Typed chart results + contextual options + coverage metadata
    │
    ▼
7. RENDER
   ├─ React SPA receives data via TanStack Query
   ├─ ManagedDashboardView renders Plotly.js chart cards
   └─ Draft/Apply filter controls; exports PNG/PDF client-side
```

## Managed Ingestion Details

* **Formats**: `.csv`, `.csv.gz`
* **Admission**: the MIME type is detected from the **bytes** with libmagic, which is a hard startup dependency — the backend refuses to start without it. The admitted verdict is always one of `MimeTypeEnum`'s three members (`text/csv`, `application/gzip`, `application/x-gzip`); no configuration key widens or narrows that set. Semicolon-delimited text is classified `text/plain` and refused; when libmagic reports `text/plain`, a narrow structural re-check with Polars admits comma-structured input. See [Processing API → Managed Ingestion Contract](../03-processing/processing-api.md#managed-ingestion-contract).
* **Stored name**: `{processing_log_id}{extension}`, where the extension comes from the detector's verdict — a plain CSV named `*.csv.gz` is stored as `.csv`, a real gzip named `.csv` as `.csv.gz`. No record stores the name or the path.
* **Encoding**: UTF-8 (or as specified in the processing configuration's `encoding`)
* **Character Support**: Full Cyrillic and Latin character set support across database, backend, and frontend
* **Date Format**: Standard user-facing format is `dd/mm/yyyy`; processing configuration supports flexible input parsing via `date_format`
* **Lifecycle**: Each member is uploaded → read once → removed on **every** terminal state (`completed`, `failed`, `cancelled`). It is **not** retained past a terminal state and **cannot be reprocessed**; the only recourse after a failure is to ask the uploader for the file again. A hard process kill mid-job reaches no removal and is reclaimed by the age-based sweep. See [Temp File Cleanup](../03-processing/file-cleanup.md#the-terminal-state-rule).
* **History**: Not stored (only aggregated results persist)
* **Mode**: `OVERWRITE` replaces all data; managed `APPEND` merges additive components into an existing key and inserts a new key. The legacy upload route and its replace-by-key APPEND were retired. `Reset data` (`DELETE /api/v1/dashboards/{id}/data`) remains its own operation, never a step of the upload contract.
* **CSV parsing**: Separator, encoding, column types and decimal separator come from the trusted package processing configuration and are applied during parse/transform
* **Manual re-run**: none. There is no manual trigger endpoint; an already-accepted batch cannot be reprocessed from disk
* **Overlap warning**: the template's declared `append_policy` decides. Under the admitted `date_only` policy (Theiss and Demo) disjoint bounds or no shared represented date (`none`) publish silently; a shared represented date yields `date_overlap` with `confirmation_required=true` and pauses in `AWAITING_CONFIRMATION` for **Append anyway** or **Cancel upload**. `date_overlap` with `confirmation_required=false` is the legacy informational-notice path, and `key_overlap` is reserved for the future full-key policy (see [Processing API → Processing Modes](../03-processing/processing-api.md#processing-modes)).

## Processing Details

* **Trigger**: Managed ingestion batch load
* **Pipeline**:
  1. Read with Polars
  2. Transform per trusted package processing configuration
  3. Aggregate: groupby, YoY, shares, custom metrics
* **Result**: Managed additive publication or full rebuild, written to PostgreSQL
* **Background**: Processing runs asynchronously on a **Redis-backed RQ queue**. The application process only *submits*; the `rq-worker` container is the only executor. `src/mkobi/core/task_queue.py` is a thin RQ seam (`enqueue_job`, `get_rq_queue`) and holds no queue of its own. There is no in-process queue: the in-memory `asyncio.Queue` implementation was removed, and a test asserts the retired symbols are absent. See [Task Queue](../03-processing/task-queue.md) for the history and [Task Queue Migration](../11-guides/task-queue-migration.md) for the migration record.
* **File processing service**: `file_processing.py` handles admission validation, member uploads and task orchestration.
* **Background worker**: `data_worker.py` provides `process_csv_background` (async) and `process_csv_background_sync` (sync RQ wrapper) with managed publication semantics; the legacy/generic upload route was retired.
* **Status tracking**: `ingestion_batches` rows and `BatchStatus` are the authoritative managed state. The retained `processing_logs` history uses the six `ProcessingStatus` members — `started` → `queued` → `processing` → `completed` / `failed`; `uploaded` is retained for backward compatibility but is not written by new admissions. There is **no** `success` member; the retired database value was removed by a landed migration.
* **Processing config wiring**: The dashboard's processing configuration comes from the trusted package definition and is passed through the ingestion pipeline to the worker, ensuring transformations use the correct loader settings and custom metrics. Generic `/api/v1/processing-configs/{dashboard_id}` routes were retired.
* **Atomic publication**: The prepared batch, overlap check, additive merge/revision bump and completion commit together in the worker's transaction; `DELETE /api/v1/dashboards/{dashboard_id}/data` clears every aggregate row and advances the generation as a separate confirmed action. Retained legacy delivery rows and duplicate-processing history are documented under [Temp File Cleanup](../03-processing/file-cleanup.md).
* **Full recalculation is conditional on mode**: an `OVERWRITE` run rebuilds `aggregated_data` from scratch; a managed `APPEND` merges into existing keys. An empty selection fails the run before either clear, names the skipped graphs in the detail, and preserves previous rows and filter values.
## Aggregation Architecture

The aggregation step uses `AggregationService` which performs **per-chart GROUP BY** with Polars. For each graph, the GROUP BY columns include both the graph's dimensions and the dashboard's filter dimensions. The list is **de-duplicated in first-seen order**, so a filter whose name coincides with a graph dimension does not repeat the key (graph dimensions stay ahead of filter-only names). This produces one row per unique combination of dimension values with aggregated metric values (sum by default).

After aggregation, sorting is applied to ensure proper chart visualization:
- X-axis sorted chronologically (uses `year`/`month` columns if present, otherwise sorts by X dimension directly)
- Color dimension sorted by total metric volume (descending) so larger values appear at the bottom of stacked bars

The `_apply_chart_sorting()` method calculates color totals via GROUP BY, joins back to the main dataframe, and applies multi-column sort before converting to output records. Helper columns (prefixed with `_`) are excluded from the final metrics output.

After sorting, distinct filter values are extracted from the aggregated records and persisted to the `dashboard_filter_values` table. These values are used to dynamically populate filter UI controls (checkboxes, dropdowns) when the filter's `config.source` is set to `"data"`. A missing dimension value (a stored JSON `null`) is **skipped** during extraction — it is not a selectable label and must never become the string `"None"`.

```
CSV data → AggregationService.aggregate_for_dashboard()
         ├─ For each graph: GROUP BY (graph.dims + filter.dims, de-duplicated)
         ├─ Produce aggregated records (dims + metrics)
         ├─ Apply chart sorting (_color_total desc, x-axis asc)
         ├─ StorageManager.save_aggregates() → aggregated_data table
         ├─ extract_filter_values() → dashboard_filter_values table
         └─ (no records for a graph) → run FAILS, naming the skipped graphs
```

## Storage Details

* **Only aggregated data is stored** (raw files are not persisted)
* **Structure**: Single `aggregated_data` table using JSONB for all dashboards
  * `dims` — dimension values (key-value for filters and axes)
  * `metrics` — metric values (key-value for display)
* **Filter value cache**: `dashboard_filter_values` stores distinct values per (dashboard, filter_name). Automatically rebuilt on each upload. See [Processing Schema](../09-database/schema-processing.md) for the table definition.
* **Data is shared** (not user-dependent; access controlled via `dashboard_access` table). See [Access Control](../08-security/access-control.md) for the permission model.
* **Dimension value canonicalisation is injective**: every scalar `dims` value is canonicalised at the storage boundary (`StorageManager._canonicalize_dims` / `_canonicalize_dim_scalar`), so the same logical category is one row whether the frame held it as `Utf8` or `Int64`. A missing value stores a real JSON `null` (distinct from the empty string `""`) and a non-finite number (`nan`, `inf`) stores `null` — never the text `"nan"`; a finite `int`/`float`/`bool` stores its `str()`; a `date`/`datetime` keeps its ISO `T` separator. Two logically distinct categories therefore never share one stored row (DP-103). The service-layer coercion mirrors the rule in `AggregationService._coerce_dim_value`, kept separate from the storage layer. `metrics` are **not** canonicalised, because numbers there are the data.
* **Key sorting is cosmetic, not the identity rule**: `dims` keys are still sorted recursively before writes, but JSONB canonicalises object key order itself, so the sorting never provided index stability. What makes the UPSERT work is the scalar rule above; what makes it safe is that the scalar rule is injective.
* **The lossy dims rewrite is historical, not runnable**: the consolidated baseline creates the injective identity on a fresh database, and the chain contains no data rewrite for `aggregated_data`, so there is nothing to backfill. The rewrite that normalised pre-existing rows (top-level `""` dims values to JSON `null`) belonged to the pre-consolidation chain and is **omitted** from the baseline; it was lossy by necessity — the original identities the old canonicaliser destroyed cannot be recovered, only the surviving bytes re-mapped to the new identity. A confirmed disposable pre-consolidation volume — the only environment that would need the backfill — follows the reset procedure in SPEC row 3.48 (drop and recreate), which is the only supported disposition. See [Processing Schema](../09-database/schema-processing.md#dimension-identity) for the rule and [Processing API](../03-processing/processing-api.md#dimension-identity-migration-and-rollout-high-risk) for the identity behaviour.
* **Managed APPEND** adds retained components. The template's declared `append_policy` decides overlap: Theiss and Demo declare `date_only`, which compares stored bounds first and exact represented dates only inside an intersecting range (no key, segment or hash probe runs in date mode). A shared represented date warns of possible duplication and requires **Append anyway** or **Cancel upload**; the legacy replace-by-key APPEND and generic HTTP write paths were retired. [Processing API → Processing Modes](../03-processing/processing-api.md#the-append-overlap-contract-product-wide-standard)
* **Read order is a stated contract**: the shared aggregate read helpers order by ascending row id, while the managed package-query calculates each chart inside its coherent snapshot and serves the typed chart result.

## Related Documentation

* [Technology Stack — overview.md](./overview.md)
* [Auth & Access Control](../01-auth/auth-api.md) — Authentication and role-based access
* [Database Schema](../09-database/schema-core.md) — Core table definitions for `dashboards`, `graphs`, `filters` and retained configuration tables
* [Processing API](../03-processing/processing-api.md) — Managed ingestion batch contract, processing modes and reset
* [Security Overview](../08-security/security-overview.md) — Rate limiting, file upload security, credential enforcement
* [Task Queue](../03-processing/task-queue.md) — Historical record of the in-process queue and its removal
* [Managed Dashboard Query](../02-dashboards/dashboards-managed-query-api.md#33-calculate-managed-dashboard-charts-and-contextual-options) — Managed package-query endpoint, REPEATABLE READ snapshot, and generation semantics
