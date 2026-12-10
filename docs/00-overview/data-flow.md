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

## End-to-End Flow: Upload to Display

```
User (Browser)
    │
    ▼
┌─────────────────────────────────────────────────────────┐
│  1. UPLOAD                                              │
│  POST /api/v1/upload/:dashboard_id?mode=overwrite|append │
│  ├─ File streamed to <temp_dir>/users/<uuid> residence  │
│  ├─ MIME-type detected from bytes (libmagic, required)  │
│  ├─ Stored name = log id + extension from the verdict   │
│  ├─ File size checked                                   │
│  └─ Processing task submitted to Redis / RQ             │
└─────────────────────┬───────────────────────────────────┘
                      │
                      ▼
┌─────────────────────────────────────────────────────────┐
│  2. PARSE                                               │
│  ├─ Read file with Polars (UTF-8 encoding)              │
│  └─ Validate structure against processing config        │
└─────────────────────┬───────────────────────────────────┘
                      │
                      ▼
┌─────────────────────────────────────────────────────────┐
│  3. TRANSFORM                                           │
│  ├─ Apply transformations per LoaderConfig              │
│  ├─ Custom metrics evaluated (formula parser)           │
│  └─ Data types normalized                               │
└─────────────────────┬───────────────────────────────────┘
                      │
                      ▼
┌─────────────────────────────────────────────────────────┐
│  4. AGGREGATE                                           │
│  ├─ Per-chart GROUP BY (graph.dims + filter.dims)       │
│  ├─ YoY (Year-over-Year) calculations                   │
│  ├─ Share/ratio computations                            │
│  ├─ Custom metric aggregation                           │
│  ├─ Filter values extracted from aggregated data        │
│  └─ Full recalculation (all aggregates rebuilt)         │
└─────────────────────┬───────────────────────────────────┘
                      │
                      ▼
┌─────────────────────────────────────────────────────────┐
│  5. SAVE TO POSTGRESQL                                  │
│  ├─ Write to aggregated_data table (JSONB dims+metrics) │
│  ├─ Write to dashboard_filter_values table (filter UI)  │
│  ├─ Dim VALUES stringified, so one category is one row  │
│  └─ Temp file unlinked AFTER the commit                 │
│     (and on every terminal state — see below)           │
└─────────────────────┬───────────────────────────────────┘
                      │
                      ▼
┌─────────────────────────────────────────────────────────┐
│  6. FRONTEND REQUESTS DATA                              │
│  GET /api/v1/data/aggregated                            │
│     ?dashboard_id=:id&graph_id=:id&filters=...          │
│  ├─ Access check (user ↔ dashboard)                     │
│  ├─ Filters applied (backend: SQL/Polars)               │
│  └─ JSON response with chart data                       │
└─────────────────────┬───────────────────────────────────┘
                      │
                      ▼
┌─────────────────────────────────────────────────────────┐
│  7. RENDER                                              │
│  ├─ React SPA receives data via TanStack Query          │
│  ├─ Plotly.js React renders charts                      │
│  └─ Filters update all linked graphs                    │
└─────────────────────────────────────────────────────────┘
```

## Upload Details

* **Formats**: `.csv`, `.csv.gz`
* **Admission**: the MIME type is detected from the **bytes** with libmagic, which is a hard startup dependency — the backend refuses to start without it, and a host without libmagic cannot start at all. The admitted verdict is always one of `MimeTypeEnum`'s three members (`text/csv`, `application/gzip`, `application/x-gzip`); there is no configuration key widening or narrowing that set. Because the verdict is the image's rather than the host's, **semicolon-delimited** text is classified `text/plain` and **refused**. libmagic reports `text/plain` for small or unterminated CSVs, so such bytes receive a narrow structural re-check with Polars and are admitted as `text/csv` only when they parse to two or more comma-separated columns. See [Processing API → MIME type detection](../03-processing/processing-api.md#upload-csv-file).
* **Stored name**: `{processing_log_id}{extension}`, where the extension comes from the detector's verdict — a plain CSV named `*.csv.gz` is stored as `.csv`, a real gzip named `.csv` as `.csv.gz`. No record stores the name or the path.
* **Encoding**: UTF-8 (or as specified in `processing_config.settings.encoding`)
* **Character Support**: Full Cyrillic and Latin character set support across database, backend, and frontend
* **Date Format**: Standard user-facing format is `dd/mm/yyyy`; processing config supports flexible input parsing via `date_format` setting
* **Lifecycle**: File is uploaded → read once → removed on **every** terminal state (`completed` or `failed`). It is **not** retained past a terminal state and **cannot be reprocessed**; the only recourse after a failure is to ask the uploader for the file again. A hard process kill mid-job reaches no removal and is reclaimed by the age-based sweep. See [Temp File Cleanup](../03-processing/file-cleanup.md#the-terminal-state-rule).
* **History**: Not stored (only aggregated results persist)
* **Mode**: `overwrite` (replaces all data) or `append` (a managed batch merges the incoming additive primitives into an existing key and inserts a new key; legacy/generic APPEND still replaces by key). `Reset data` remains its own operation, never a step of the upload contract.
* **CSV parsing**: Separator, encoding, column types, and decimal separator are read from the dashboard's `processing_config` and applied during the parse phase
* **Manual re-run**: none. There is no manual trigger endpoint; an already-accepted upload cannot be reprocessed from disk

## Processing Details

* **Trigger**: File upload
* **Pipeline**:
  1. Read with Polars
  2. Transform per dashboard configuration
  3. Aggregate: groupby, YoY, shares, custom metrics
* **Result**: Full recalculation, written to PostgreSQL
* **Background**: Processing runs asynchronously on a **Redis-backed RQ queue**. The application process only *submits*; the `rq-worker` container is the only executor. `src/mkobi/core/task_queue.py` is a thin RQ seam (`enqueue_job`, `get_rq_queue`) and holds no queue of its own. There is no in-process queue: the in-memory `asyncio.Queue` implementation was removed, and a test asserts the retired symbols are absent. See [Task Queue](../03-processing/task-queue.md) for the history and [Task Queue Migration](../11-guides/task-queue-migration.md) for the migration record.
* **File processing service**: `file_processing.py` handles validation, upload, and task orchestration.
* **Background worker**: `data_worker.py` provides `process_csv_background` (async) and `process_csv_background_sync` (sync RQ wrapper) with mode-aware data persistence (`overwrite` clears old data; `append` keeps it and, for the legacy/generic path, replaces by key — the managed package batch merges additively).
* **Status tracking**: `processing_logs` table. The vocabulary is exactly the six `ProcessingStatus` members — `started` → `queued` → `processing` → `completed` / `failed`. `uploaded` is retained for backward compatibility but is not written by new admissions. There is **no** `success` member; the retired database value was removed by a landed migration. The `queued` state is written at transaction commit before the file move and `enqueue_processing_job`; `processing` is entered by a conditional claim (`queued`/`uploaded` → `processing`) committed in its own transaction before the work starts, and a lost claim returns before any work; the terminal state commits with the aggregate write afterwards, so a killed worker's row stays `processing` for the periodic stale-processing sweep to find.
* **Processing config wiring**: The dashboard's `processing_config` (from `processing_configs` table) is automatically fetched and passed through the upload pipeline to the background worker, ensuring transformations use the correct loader settings and custom metrics.
* **Transaction safety**: The accepting path in `process_upload_with_session` **commits first**, then moves the file, then enqueues. The commit is the transaction boundary: a failure before it leaves no job in RQ and no file at a final path, and neither effect can be retracted by a rollback once done. A commit failure therefore leaves the file at the temp path, where the upload route's `finally` unlinks it; if the process dies before that, the age-based sweep reclaims it. The residual runs the other way. Submission uses the deterministic RQ id `legacy-upload-{task_id}` (derived at call time, never persisted — there is no job-id column), so a failure can be classified: a **definite refusal** — a verified pre-write enqueue absence or a move refusal — conditionally moves the still-`queued` row to `failed` and removes the correct artefact only when that transition won; an **ambiguous delivery** (job present, broker unavailable, transport timeout, cancellation) keeps both the row and the file. A retained `queued` row is settled later by the cohort-gated settlement sweep on the **periodic** lease-guarded reconciler loop when its derived job is absent or terminal, while the file itself is reclaimed only by the age sweep — the settlement sweep cannot derive the per-user path and never touches the artefact. The age sweeps run on the loop rather than only at boot, so a failed removal is retried on the next tick instead of waiting for a process restart. See [Temp File Cleanup](../03-processing/file-cleanup.md).
* **The artefact area is bounded by age and an aggregate budget**: `STALE_FILE_THRESHOLD_HOURS` decides when a legacy file becomes eligible for removal, and the enforced 50 GiB artefact-and-log budget (`UPLOAD__DATA_VOLUME_BUDGET_BYTES`, `DP-10-7-v2`) caps retained bytes at upload admission as `counter + R * C_attempt + L + required <= B`, with oldest-first reclamation limited to already-eligible artefacts. The volume sizing remains phase 10's, under hand-over **C06-04** (volume layout, disk budget, backup story, alerting); the admission refusal is **plan 06**'s (`ART-204`). The charge order, correcting walk and residual are in [Temp File Cleanup → The Aggregate Budget](../03-processing/file-cleanup.md#the-aggregate-budget-dp-10-7-v2).
* **Full recalculation is unconditional, because an empty selection now fails**: every upload rebuilds both `aggregated_data` and `dashboard_filter_values` from scratch. A selection that matches no graph is a **failed run**, not a silent success: the worker raises before either clear, names the skipped graphs in the detail, and leaves the previous rows and filter values in place.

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
* **APPEND adds; a key match warns**: a managed batch merges the stored additive components with the incoming ones for an existing key and inserts a new key, so a partial batch is valid and no channel-completeness rule exists. The overlap rule is a **product-wide standard**: incoming keys are compared with the published keys of the same dashboard at the most detailed aggregate grain that dashboard declares, and metric values never decide the level. Level 1 (no date overlap) publishes silently; Level 2 (dates overlap, distinct keys) publishes additively with an informational notice and no confirmation; Level 3 (at least one key matches) warns of possible double counting with **Append anyway** (the whole batch is added) or **Cancel** (published data unchanged). Theiss G05–G10 is the current package's grain, not a product constant; each new dashboard chooses its own. See [Processing API → Processing Modes](../03-processing/processing-api.md#the-append-overlap-contract-product-wide-standard). The legacy/generic APPEND still replaces by key until the generic component state (ADR-007) exists, and runs no overlap detection.
* **Read order is a stated contract**: the aggregated-data read paths order by ascending row id, which under `overwrite` reproduces the computed chart order because the dashboard's rows are deleted before re-inserting. `append` mode is the documented exception — see [Processing API](../03-processing/processing-api.md).

## Related Documentation

* [Technology Stack — overview.md](./overview.md)
* [Auth & Access Control](../01-auth/auth-api.md) — Authentication and role-based access
* [Database Schema](../09-database/schema-core.md) — Core table definitions for `dashboards`, `graphs`, `filters`
* [Processing Configuration](../03-processing/processing-api.md) — Upload, processing pipeline, and data endpoints
* [Security Overview](../08-security/security-overview.md) — Rate limiting, file upload security, credential enforcement
* [Task Queue](../03-processing/task-queue.md) — Historical record of the in-process queue and its removal
* [Managed Dashboard Query](../02-dashboards/dashboards-managed-query-api.md#33-calculate-managed-dashboard-charts-and-contextual-options) — Managed package-query endpoint, REPEATABLE READ snapshot, and generation semantics
