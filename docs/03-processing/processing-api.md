---
id: processing-api
domain: processing
tags:
  - upload
  - csv
  - polars
  - aggregation
  - background-tasks
  - data-endpoints
  - processing-logs
related:
  - task-queue
  - file-cleanup
  - dashboards-api
  - schema-processing
  - data-flow
  - security-overview
---

# Processing API

## Overview

The processing API handles **managed ingestion batches**, data processing (via
Polars), background execution and managed dashboard reads through the
package-query API. All endpoints are part of the `/api/v1` route group. The
legacy upload, status, result, aggregate-read, processing-configuration and
processing-log HTTP routes were retired and answer `404`; the shared services and
tables remain internal infrastructure and retained legacy history.

**Processing trigger:** A managed ingestion batch creates membership, uploads
member files, finalizes preparation and loads (publishes) the batch. APPEND
semantics are determined by the trusted template's `append_policy` — see
[Processing Modes](#processing-modes).

**Base path:** `/api/v1`

---

## Managed Ingestion Contract

Managed data writes use the ingestion-batch routes under
`/api/v1/dashboards/{dashboard_id}/ingestion-batches`:

| Operation | Method and path |
| --- | --- |
| Discover capabilities | `GET /api/v1/dashboards/{dashboard_id}/ingestion-batches/capabilities` |
| Create a batch | `POST /api/v1/dashboards/{dashboard_id}/ingestion-batches` |
| Read batch status | `GET /api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}` |
| Upload a member | `PUT /api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}/members/{member_id}` |
| Finalize preparation | `POST /api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}/finalize` |
| Load (publish) the prepared batch | `POST /api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}/load` |
| Cancel a batch | `POST /api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}/cancel` |
| Clear dashboard data | `DELETE /api/v1/dashboards/{dashboard_id}/data` |

Every operation is dashboard-scoped and requires write access to the managed
dashboard. The capability read declares the member ceiling and accepted
extensions; clients never invent a policy default. The batch status is the
authoritative state machine, and `BatchStatus.overlap` carries the shared
overlap report described under [Processing Modes](#processing-modes). See the
[API capability inventory → Ingestion batches](../99-reference/api-capability-inventory.md#ingestion-batches-managed-eight-operations)
for the operation-by-operation contract.

**Managed member admission.** A member file is streamed to the per-user staging
residence `<UploadSettings.temp_dir>/users/<uuid>` under the configured staging
root (`UPLOAD__TEMP_DIR`), read once, and then removed. File history is not
retained, and a run that reaches a terminal state leaves nothing on disk to
reprocess from — see [Temp File Cleanup](file-cleanup.md#the-terminal-state-rule).

- Allowed file extensions: `.csv`, `.csv.gz`
- **Admitted MIME types**: exactly the three `MimeTypeEnum` members —
  `text/csv`, `application/gzip`, `application/x-gzip`. `UPLOAD__ALLOWED_MIME_TYPES`
  was removed; `MimeTypeEnum` is the single declaration site of what is
  admitted. See [Configuration](../06-backend/configuration.md).
- **MIME type detection:** Server-side content sniffing using `python-magic`
  (the first 2 KB; the client `Content-Type` is not trusted). `libmagic` is a
  hard startup dependency. When libmagic reports `text/plain`, bytes are
  re-checked with Polars; comma-structured input with two or more columns is
  admitted as `text/csv` (stored extension `.csv`). Semicolon-delimited plain
  text is refused. Rejection is RFC 9457 `415 INVALID_FILE_TYPE`.
- **Character support:** UTF-8 with full Cyrillic and Latin character support.
  All string data is stored and rendered in Unicode without restrictions.
- **Date format:** Input dates are parsed according to the processing
  configuration's `date_format`; the standard user-facing display format is
  `dd/mm/yyyy`.
- Managed member transfer attempts are quota-bounded per actor; intake also enforces the dashboard write authorization, request-body admission bound, and effective storage policy.
- **Staging free-space reserve** (`UPLOAD__DATA_VOLUME_RESERVE_BYTES`) and the
  **aggregate artefact-and-log budget** (`UPLOAD__DATA_VOLUME_BUDGET_BYTES`)
  refuse an intake before a partial exists with the retryable
  `503 UPLOAD_STORAGE_UNAVAILABLE` problem and a finite `Retry-After`; no partial
  file, accepted row or accepted member is left behind. See
  [Temp File Cleanup → The Aggregate Budget](file-cleanup.md#the-aggregate-budget-dp-10-7-v2)
  and [Health API → The capacity observation](../05-health/health-api.md#the-capacity-observation).
- Maximum file size is enforced on the backend, including cumulative byte
  tracking during streaming writes. The ceiling comes from configuration
  (`UploadSettings.max_file_size_mb`, default 100 MB) and applies to the
  **decompressed** stream for `.csv.gz`, measured through `gzip.open` in bounded
  chunks.
- The input file is **removed on every terminal state** — see
  [Temp File Cleanup](file-cleanup.md#the-terminal-state-rule).

### What a stored artefact is called

Once a member is accepted the file is moved to
`{UPLOAD__TEMP_DIR}/{processing_log_id}{extension}` — the log id, plus an
extension **derived from the detector's verdict at admission**, never from the
caller's filename. The mapping lives on `MimeTypeEnum.extension`:

| Detected type | Stored extension |
| ------------- | ---------------- |
| `text/csv` | `.csv` |
| `application/gzip`, `application/x-gzip` | `.csv.gz` |

So a plain CSV the uploader named `*.csv.gz` is stored as `.csv`, and a real gzip
the uploader named `.csv` is stored as `.csv.gz`. **The stored name can never claim a
compression the bytes do not have.**

---

## Processing Pipeline

### Pipeline Stages

The data processing pipeline is triggered by a managed ingestion batch. There is no
manual trigger: the `POST /upload/:dashboard_id/process` endpoint described in
earlier revisions of this page does not exist, and no legacy upload or re-run
endpoint exists for an already-uploaded file.

```
Ingestion batch member → Parse (Polars) → Transform (processing configuration) → Aggregate → Save to PostgreSQL
```

The stages are a contract about **work**, not only about output: one member's transformation
executes once and every aggregate reduction reuses it, and a chart's completeness is derived
from its own reduction. The rule, its memory escape hatch and its exactness gate are stated once
in [Backend Architecture → Single-pass transformation and derived completeness](../06-backend/architecture.md#single-pass-transformation-and-derived-completeness-perf-r1-perf-r2)
and ruled in [the decision register](../00-overview/decision-register.md#performance-and-single-pass-processing);
a stage that repeats another stage's work on the same member is a defect against that rule, not
an implementation detail of this page.

### Stage Details

| Stage | Description |
| ----- | ----------- |
| **1. Intake** | File streamed to the per-user staging residence `<UploadSettings.temp_dir>/users/<uuid>` under the configured staging root (`UPLOAD__TEMP_DIR`, the admission temp dir; see [Docker Guide](../11-guides/docker.md#application-data-directories) for mounted paths). MIME type and size validated; the stored extension is derived from the detector's verdict, not the caller's filename (see [What a stored artefact is called](#what-a-stored-artefact-is-called)). |
| **2. Parse** | File read using Polars; CSV parsing config (separator, encoding) applied from the processing configuration. The generic loader reads and validates the frame only — `column_types` is not a parse setting, and its casts belong to stage 3. |
| **3. Cast and rename** | `column_types` casts applied per column, then `renames` applied. A `column_types` key naming an absent column is logged and skipped; a `date` declared without a `date_format` is not parsed, and the validator reports the uncast dtype as a warning. |
| **4. Validate** | `DataValidator.validate(df)` runs **after** the casts and the renames, so it inspects the namespace the frame actually has. `required_columns` naming a post-rename name resolves; a `column_types` check inspects the post-cast dtype. Failures fail the run with `VALIDATION_ERROR`; warnings are carried into the completion message. |
| **5. Transform** | Row `filters` applied, then base `groupby`, then `computed_fields` |
| **6. Aggregate** | `groupby` + `aggregations`, then `yoy_config`, `share_config`, `custom_metrics` |
| **7. Limit** | `sort_by` / `descending` order the frame, then `limit` truncates it — **after** aggregation |
| **8. Save** | Aggregated records written to `aggregated_data`; `dashboard_filter_values` is cleared unconditionally, then rebuilt from one bounded `SELECT DISTINCT` read over the accumulated rows (both modes) |
| **9. Cleanup** | The input file is unlinked. On success this happens **after** the transaction commits, never before — see [Temp File Cleanup](file-cleanup.md#the-terminal-state-rule) |

**Important:** Recalculation semantics follow the trusted template's declared
processing mode. There is no incremental aggregation within either mode.

- **`OVERWRITE`**: a **full recalculation** — `aggregated_data` is deleted and
  rebuilt from the ingested batch, which is the single source of truth for the
  dashboard.
- **`APPEND`**: the new aggregates are merged onto the existing rows (every prior
  row is kept) rather than rebuilding from the batch, so the result accumulates
  across appends. For a **managed package batch**, `APPEND` **adds**: a key that
  already exists merges the incoming additive components, while a new key
  inserts; a **partial batch is valid** and there is no channel-completeness rule.
  The legacy upload `APPEND` route that replaced an existing key's finished metric
  value was retired with the Generic dashboard paths. The three overlap outcomes,
  the grain and key selection and the confirmation rule are stated once under
  [Processing Modes](#processing-modes); this stage only writes the prepared batch.
  Before writing, it enforces a **stored measure-key contract**: for each
  affected chart the expected keys — one `models/measure_keys.py::build_measure_key`
  result per declared metric, the same `f"{metric}_{agg}"` builder the aggregation
  service writes with, with computed metrics included and `_`-prefixed helper
  aliases excluded — are compared against the measure-key set of
  **every** stored row, including rows the append would not touch. Key order is
  irrelevant, and the managed `__mkobi_coverage` key is excluded. Any differing
  row fails the run with `VALIDATION_ERROR` **before any aggregate row or filter
  option is written**, names the affected charts (sorted, bounded) and directs
  the operator to upload the complete data set with an explicit full `OVERWRITE`.
  A chart with no stored rows may take its first append; a stored row carrying no
  measure keys — including one with only the coverage key — is incompatible and
  is refused. `OVERWRITE` is unchanged and never runs the probe.

The filter vocabulary behaves identically in both modes. After the aggregates are
persisted, `dashboard_filter_values` is **cleared unconditionally** and then rebuilt
from **one** bounded, deterministic `SELECT DISTINCT dims ->> key` read over the
dashboard's accumulated `aggregated_data` rows in the caller's transaction, capped at
`DataSettings.max_filter_dim_values` (default `10000`; see
[Configuration](../06-backend/configuration.md)). There is no second source, so
identical stored data publishes identical option membership, and the cap applies in
both modes. Because the clear runs before the "has filters" check, removing all of a
dashboard's filters and uploading drops its stale options — reusing a filter name later
does not resurrect them. Aggregates, the vocabulary rebuild and the terminal
`COMPLETED` status share one transaction.

The empty-selection guard is unconditional within each mode: an upload whose selection
matches no graph is a **failed run**, not a silent success — the worker raises **before
either** clear, names the skipped graphs in the `detail`, and the previous rows and
filter values survive intact.

Before any aggregation, every **declared** graph dimension and metric is validated
against the post-transform frame. A declared field that is absent is a configuration/data
mismatch that would otherwise silently shrink the chart's grain, so it fails the run with
`PROCESSING_EMPTY_SELECTION` — naming every affected chart and the fields each is missing,
deterministically, and never carrying file contents — again **before either** clear. An
**empty declared dimension list is valid**: the effective grouping still includes the
declared dimensions and the resolved dashboard-filter columns (a filter name is resolved
through the package alias map when one is bound; graph dimensions are never alias-mapped).
When that effective grouping is empty the chart is skipped, and the unconditional guard
above still fails the run for any chart that produces no rows.

### Clear incompatible dashboard data before uploading

A managed package `apply` that moves the **data-contract fingerprint** (for example the grain
change that dropped `source_channel`) invalidates the dashboard's retained rows. Until the data
is reset, both reads and uploads are refused (the legacy read route is retired):

- a managed package query (`POST /api/v1/dashboards/{dashboard_id}/package-query`) returns
  `409 application/problem+json` with `code: DASHBOARD_PACKAGE_DATA_INCOMPATIBLE` and
  `detail: "Dashboard data requires reupload"`;
- a managed-batch admission (`POST /api/v1/dashboards/{dashboard_id}/ingestion-batches`) returns
  the same `DASHBOARD_PACKAGE_DATA_INCOMPATIBLE` code with
  `detail: "Clear incompatible dashboard data before uploading"`.

The recovery is **Reset + re-import**, never a migration:

1. Acknowledge the definition change and apply the package. The apply sets the package data status
   to `REUPLOAD_REQUIRED` and advances `reset_epoch` by one.
2. Reset the data with `DELETE /api/v1/dashboards/{dashboard_id}/data`. Reset deletes **every**
   aggregate row for the dashboard, sets the package data status to `EMPTY`, and bumps
   `reset_epoch`; it writes no aggregate rows and runs under the same per-dashboard publication
   lock, so a concurrent publication serialises behind it.
3. Import the archives again through a fresh managed batch. Because the dashboard starts empty,
   the first import is a normal (additive) publication and the package data status returns to
   `COMPATIBLE`.

There is **no backfill, data-migration revision or republish** for this path: the archives are the
single source of truth, and a re-import reproduces exactly what a fresh load would. The import needs
its aggregate-row ceiling widened (`MANAGED_BATCH__MAX_AGGREGATE_ROWS`; the default stays
`250000`, and each operator records the value actually used). Do not confuse Reset + re-import with
the overlap confirmation warning: here it is the recovery from an incompatible data definition — Reset data,
then a fresh import — not a step of the upload contract. Appending never replaces; it adds.
`Reset data` remains its own operation.

### Aggregation Architecture

The `AggregationService` (`src/mkobi/services/aggregation_service.py`) performs per-chart Polars GROUP BY aggregation. Per-chart grouping is a **reduction** over the member's single transformed result, not a licence to re-run that member's transformation per chart: the transformation stage executes once per upload member and every chart's reduction reads its result, or the chunked bounded-memory variant that stands in for it (`PERF-R1`), and the counts a chart reports are derived from that chart's own reduction (`PERF-R2`). See [Backend Architecture → Single-pass transformation and derived completeness](../06-backend/architecture.md#single-pass-transformation-and-derived-completeness-perf-r1-perf-r2). Key characteristics:

- GROUP BY columns for each graph = `graph.dimensions` + `dashboard.filters.dimensions`, **de-duplicated in first-seen order** — a filter named like a graph dimension does not repeat the key, and graph dimensions stay ahead of filter-only names
- Dimension values are coerced for JSON serialisation by `_coerce_dim_value` (native scalars preserved, dates and datetimes to ISO, a missing or non-finite value to `None`); the **stored**, injective identity is enforced one layer down at the write boundary, in `StorageManager._canonicalize_dims`, which delegates the numeric and null arms to one neutral renderer, `src/mkobi/utils/dimension_identity.py::render_dimension_scalar` — the same function the read path uses, so a filter value renders exactly as the identity that was stored
- **Dimension identity is injective.** A missing value stores a real JSON `null`, distinct from the empty string `""`, and a non-finite number (`nan`, `inf`) stores `null` rather than the text `"nan"`. Two logically distinct categories therefore never share one stored row. Before this rule both canonicalisers collapsed `None`/`""` onto `""` and `nan`/`"nan"` onto `"nan"`, so under `APPEND` the upsert's `ON CONFLICT DO UPDATE` silently replaced one group's aggregate with another's across uploads (DP-103). The numeric spelling is canonical and independent of the source type: a `bool` renders `"True"`/`"False"` (never `1`/`0`), an `int` keeps its exact decimal text, and a `float` renders `"0"` for signed zero, the integer spelling when the value is integral and `abs(value) <= 2**53` inclusive, and its shortest `repr` otherwise (e.g. `"1e-07"`, `"1e+22"`); above `2**53` an equal `int` and `float` deliberately diverge, because the float cannot represent every integer there (DP-205). Non-numeric scalars are unchanged — dates keep `isoformat()` on write, and literal strings stay literal. The read path matches each identity with an explicit null arm and renders every filter value through the same function before matching, so a filter spelled `1`, `1.0` or `"1"` addresses the one stored number identity, while numeric-looking strings such as `"1.0"`, `"001"` and `"1e3"` stay literal and do not match the number `1`; a scalar `null` filter selects only the JSON-null identity, and `extract_filter_values()` skips `None` (a missing value is not a selectable label and must not become the string `"None"`), so a stored text `"None"` is no longer mistaken for missing and the skipped value is absent from the filter-value list
- The aggregation function comes from `metric_agg`, read from the **top level** of the processing-config payload the producer builds. All ten `AggregationFunctionEnum` members (`sum`, `mean`, `count`, `min`, `max`, `median`, `std`, `var`, `first`, `last`) are reachable and each produces its own value through `AGG_FUNC_MAP`. An unrecognised function name is **rejected** with `VALIDATION_ERROR` rather than silently stored as a sum
- Filter values are extracted after aggregation: both write modes read each filter dimension's distinct values from `aggregated_data` with one bounded `SELECT DISTINCT dims ->> key`, and `extract_filter_values()` collates the per-(key, value) results into sorted value sets; values are written as text at the storage boundary

#### Dimension-identity migration and rollout [HIGH-RISK]

The injective identity rule is what a fresh database from the consolidated head produces: a missing value stores a real JSON `null` and a non-finite number stores `null`, so two logically distinct categories never share one stored row. The Alembic chain contains **no historical DML** for `aggregated_data` — the baseline creates the table with the injective identity and no revision rewrites stored rows — so there is no migration to schedule and no maintenance window to run.

The historical rewrite that normalised pre-existing rows (top-level `""` dims values to JSON `null`) belonged to the pre-consolidation chain and is **omitted** from the consolidated baseline. It was **lossy by necessity**: the pre-fix code destroyed the `None`/`""` and `NaN`/`"nan"` distinctions at write time, so a `""` that once came from a `None` cannot be recovered; only the surviving bytes were re-mapped to the new identity. A pre-consolidation volume is unsupported — a confirmed disposable one follows the reset procedure in SPEC row 3.48 (drop and recreate), which is the only supported disposition. The previously published maintenance-window and roll-back-by-revision instructions are withdrawn, because the revision they named is not in the chain.

The `APPEND` duplicate risk follows from the same identity change: a stored JSON-`null` identity is not matched by an old-code `str(None)` filter, so under `APPEND` the upsert can insert a duplicate group instead of updating the existing one. That is a property of the identity rule, not a migration step; see [Processing Modes](#processing-modes) for the `APPEND` accumulation contract.

**DP-205 changes the spelling the renderer produces; it does not repair stored rows through Alembic.** An integral `float` such as `1.0` now stores as `"1"` — the same identity a numeric `1` gets — while literal text `"1.0"` keeps its spelling. That is the whole requirement: this release has no legacy or production dashboards to migrate (see [`D-05-Q`](../00-overview/decision-register.md#data-retention-and-storage)), because development dashboards are disposable and recreated from scratch, and a pre-consolidation volume is unsupported and reset rather than migrated (SPEC row 3.48). There is therefore no inventory to run, no rebuild step and no `APPEND` hold, and no DDL is introduced for DP-205.

### Transformation Semantics

These are the settings keys the worker actually reads, and what each one does.

| Setting | Behaviour |
| ------- | --------- |
| `filters` | Row-level `where` conditions, applied first |
| `groupby` **without** `aggregations` | **Deterministic de-duplication.** Each group collapses to one representative row: the frame is sorted by every remaining (non-group) column in the frame's own column order with `nulls_last=True`, then the first row of each group is taken. The representative is therefore the lexicographic minimum across the non-group columns — reproducible, and independent of input row order |
| `groupby` **with** `aggregations` | Base aggregation; the group key is not de-duplicated |
| `aggregations` | Per-column functions from `AGG_FUNC_MAP`, aliased `{column}_{function}` |
| `yoy_config` | **Supported.** Growth is always computed against the **same entity's** previous period. The entity is the configured `group_cols` when supplied; otherwise it is the declared `groupby` keys minus the year, value, month and alias columns, so the declared grain decides identity and a second aggregate column never fragments the series. Only a frame with no declared `groupby` falls back to discovering the entity from its remaining columns, and when no entity remains the series is compared frame-wide. `month_column` shifts within the month and the entity columns |
| `share_config` | **Supported.** `value / group total * 100` when `group_cols` is supplied, otherwise against the frame-wide total; a zero total yields `0.0` |
| `custom_metrics` | **Supported.** Formula expressions evaluated by `_add_computed_fields` on the aggregated frame |
| `sort_by` + `descending` | Orders the aggregated frame, so the sort and the limit describe one operation ("top N by this metric"). A configured sort key is commonly an aggregate column that does not exist until aggregation has run |
| `limit` | Applied **after** aggregation, not before. A bare `limit` therefore keeps N groups of a fully aggregated frame instead of aggregating a truncated one. The truncation is **global across the frame** - `limit` is a frame-level setting, not per-graph - and a bare limit without `sort_by` keeps N groups but does not define which |

### Processing settings boundary

`ProcessingSettingsModel` (`src/mkobi/models/types.py`) is the strict
`extra="forbid"` settings boundary for a template's processing definition. Worker-read
keys are `separator`, `encoding`, `column_types`, `required_columns`,
`decimal_separator`, `date_format`, `renames`, `computed_fields` and `metric_agg`;
the transformation keys above are reached through `ProcessingConfig`, and the guide's
[processing settings reference](../11-guides/create-dashboard.md#processing-settings-reference)
lists the complete vocabulary.

| Boundary | Accepted keys |
| --- | --- |
| Accepted compatibility keys | `loader`, `date_column`, `timezone` - accepted compatibility fields with no worker behaviour; year-over-year reads `yoy_config` (`year_column`, `month_column`) |

An example settings object inside a template's processing definition:

```json
{
  "settings": {
    "encoding": "utf-8",
    "separator": ",",
    "date_format": "%Y-%m-%d"
  }
}
```

### Validation Warnings

Validation warnings are no longer discarded. They are summarised into the
`processing_logs.message` of a completed run, appended after the `" | Warnings: "`
separator to the completion sentence and capped at the column's declared length of
**1000** characters:

- The **completion sentence is written first and is never truncated** while it fits on its own — it is the text a client renders.
- The warning summary is the only part shortened. On overflow it is cut to the remaining budget and `...[truncated]` is appended, so a shortened summary is distinguishable from a short one.
- If the completion sentence plus the separator already fills the cap, the summary is **dropped whole** rather than displacing or mangling the sentence.

A declared `float` column is now actually cast to `Float64`, so its type warning stops
firing on every run.

### Failure Classification

Failures are classified by their **error code first**. An exception carrying a usable
`ErrorCode` — an `AppException` above all, including the `VALIDATION_ERROR` raised by
config validation — is reported as that code and is never overwritten by a message
substring. Message matching exists only as a **documented fallback for code-less
driver and library exceptions** (a `SQLAlchemyError`, a Polars exception, a bare
`ValueError`), and a rebuild that contended for the dashboard's exclusion and timed
out is reported as in-progress rather than failed.

| Code | Raised when |
| ---- | ----------- |
| `VALIDATION_ERROR` | `DataValidator` rejected the frame, the processing config is malformed, an unsupported aggregation function was requested, or an `APPEND` found stored measure keys that differ from the configured metrics and aggregation (see [Processing Modes](#processing-modes)); the repair is an explicit full `OVERWRITE` from complete inputs |
| `FILE_UPLOAD_ERROR` | The input file was not found |
| `FILE_PROCESSING_ERROR` | In the worker: an encoding fault, or a CSV read/parse fault. On the **admission** path, separately: the job could not be submitted to RQ |
| `FILE_TOO_LARGE` | The file — the **decompressed** stream for `.csv.gz` — exceeds the configured ceiling |
| `INVALID_FILE_TYPE` | The detected MIME type is not one of `MimeTypeEnum`'s members. On the **admission** path this is a refusal (`415`); in the **worker** it is a malformed archive or a path ending `.gz` over non-gzip bytes, refused by the loader's reader boundary |
| `UPLOAD_STORAGE_UNAVAILABLE` | The staging volume cannot currently accept the declared bytes above the configured free-space reserve (`UPLOAD__DATA_VOLUME_RESERVE_BYTES`; `0` disables the check), or the aggregate artefact-and-log budget (`UPLOAD__DATA_VOLUME_BUDGET_BYTES`, default 50 GiB, `DP-10-7-v2`) cannot hold the write plus the in-flight preparation reservation. The refusal is **retryable**: wait for the finite `Retry-After` interval before retrying, and no partial file, accepted row or accepted member is left behind. A busy volume lock and a filesystem-reported `ENOSPC` answer the same code, so a temporary storage condition is never reported as a generic failure. The last decision is visible on `/health/detailed` (`stale_processing_reconciler.capacity`: observed free, required, reserve, refusal count, and the budget counters) — see [Health API → The capacity observation](../05-health/health-api.md#the-capacity-observation) |
| `UPLOAD_QUEUE_UNAVAILABLE` | The shared RQ queue is at its admission depth (`waiting jobs + outstanding admission permits` against the derived depth). The refusal is **retryable**: wait for the finite `Retry-After` interval before retrying, and it is raised **before** anything durable exists, so no processing log, `QUEUED` row, batch transition, generation bump or artefact change is left behind. The same answer is returned when the broker cannot be verified (fail closed). The permit set and refusal counter are exported by `queue-metrics` (`mkobi_rq_queue_admission_*`) — see [Deployment → Queue telemetry](../10-deployment/deployment.md#queue-telemetry-collected-internally-alerting-operator-gated) |
| `PROCESSING_IN_PROGRESS` | Another rebuild holds this dashboard's exclusion and the wait timed out |
| `PROCESSING_EMPTY_SELECTION` | The aggregation produced no records for one or more dashboard graphs, or the dashboard has no graphs at all (a graph-less dashboard). The run is failed **before** either clear, so the previous aggregate rows and filter values are preserved |
| `PROCESSING_FAILED` | Anything else |

The empty-selection detail names up to twenty skipped graphs (and how many remain), so
the detail stays inside the 1000-character `detail` column. It is written to
`processing_logs.detail` and surfaced on `ProcessingStatusResponse.detail`; the durable
`processing_logs.message` is the fixed class sentence, never the graph names. For a
graph-less dashboard the detail is a fixed sentence naming the missing charts. Neither
surface ever carries raw exception text.

### Processing Configuration Wiring

The managed ingestion pipeline reads the dashboard's processing configuration from the trusted
package definition and passes it through to the background worker. This ensures that data
transformations (loader settings, custom metrics, timezone settings defined in the
processing configuration JSONB) are applied consistently without manual intervention. The
generic `/api/v1/processing-configs/{dashboard_id}` HTTP endpoints were retired.

### Processing Modes

| Mode | Enum Value | Description |
| ---- | ----------- | ----------- |
| Overwrite | `UploadMode.OVERWRITE` | Replaces all existing aggregated data for the dashboard |
| Append | `UploadMode.APPEND` | Adds the incoming data to the dashboard's existing aggregates |

#### The APPEND overlap contract (product-wide standard)

This subsection documents the shipped Managed APPEND behavior. `TRR-R13` lets
each template choose a date or full-key check through its manifest
`append_policy`. This release admits `date_only` only (`PackageAppendPolicy`);
the reserved `full_key` token is refused at manifest validation until its
contract exists, and every admitted publishable release must declare a policy.
Theiss and the managed Demo declare `date_only`. Under the selected policy a
match warns of possible duplication and offers **Cancel upload** or **Append
anyway**. [Target behavior](../90-adr/adr-007-mergeable-generic-aggregate-states.md#target-append-behavior)

**APPEND adds incoming data.** A new aggregate key is inserted. A key that already
exists merges the underlying aggregate **components**, and a derived metric is
recomputed from those components rather than summed as a finished value. In the
managed write contract the merged components are the four measure sums with their
per-measure observation counts, the pair joint counts and jointly observed sums,
`eligible_facts` and the `__mkobi_coverage` object
(`models/ingestion_batch.py::merge_additive_metrics`); shares, `Av`, AWW and the
summary means are read-time derivations and are never stored or merged. A **partial
batch is valid**: channel completeness is not a prerequisite, and no upload is
classified as a correction.

**Scope and identity.** Incoming keys are compared with the keys already published in
the **same dashboard** — never across dashboards — reusing that dashboard's canonical
aggregate identity. The stored identity in the current model is
`(dashboard_id, graph_id, dims)`, enforced by `uq_aggregated_data_dashboard_graph_dims`,
so within one dashboard a key is `(graph_id, dims)`. `dims` is compared in the storage
canonical form (`StorageManager._canonicalize_dims`, via
`utils/dimension_identity.py::render_dimension_scalar`), so an incoming numeric segment
matches the identity it will actually be written as.

**Date-only grain and two stages.** The worker resolves the policy from the frozen
binding snapshot (`binding.snapshot.manifest.append_policy`); a missing or
unsupported policy fails closed and never falls back to a key probe. Empty incoming
dates perform no overlap SQL. Otherwise `detect_append_overlap`
(`workers/ingestion_batch_worker.py`) evaluates the stored base graph — the chart
whose dimensions equal `PackageProcessingDefinition.base_grain` — in two bounded
statements:

1. **Bounds.** One scalar aggregate reads the stored graph's minimum and maximum
   `dims ->> 'date'` values (`AggregatedDataRepository.stored_period_bounds`). An
   empty store or disjoint incoming bounds exits with `level=none`; no exact-date
   query runs.
2. **Exact represented dates.** Only when the bounds intersect, one bounded
   `SELECT DISTINCT dims ->> 'date'` reads stored dates inside the intersection
   `[max(stored_min, incoming_min), min(stored_max, incoming_max)]`
   (`represented_dates_in_range`), intersected with the incoming dates in Python.
   An empty intersection publishes normally; a represented date in common yields
   `level=date_overlap`.

No segment-key, full-key, hash or recordset probe runs in date mode, and no
prepared-chunk stream is opened. One execution-lease renewal runs between the two
stages when the bounds intersect. The retained key-probe repository methods
(`segment_key_overlap`, `represented_dates_for_graph`) remain as repository-level
regression only; no production caller invokes them in date mode. For the grain
decision, see [Create Dashboard → Plan the overlap grain](../11-guides/create-dashboard.md#plan-the-overlap-grain).

**Only the declared policy decides; metric values never do.** In date mode the
overlap evidence is the shared represented date set. In key mode the level is
decided by aggregate keys alone; `GraphOverlap.identical` counts incoming rows
whose whole `metrics` document equals the stored one and stays diagnostic only.
Equal and unequal values produce the same level.

**The outcomes.**

| Level / gate | Condition | Required behaviour |
| --- | --- | --- |
| `none` | No represented date (or key) overlap | Publish normally, with no notice and no decision. |
| `date_overlap`, `confirmation_required=false` | Informational shared date (legacy/non-date policy form) | Publish additively and show an informational notice. No confirmation. |
| `date_overlap`, `confirmation_required=true` | Date-only template shares a represented date | Warn before publication. Offer **Append anyway**, which adds the entire batch, and **Cancel upload**, which leaves published data unchanged. |
| `key_overlap` | Key-checking template matches at least one aggregate key (reserved future policy) | Warn before publication. Offer **Append anyway** and **Cancel upload**. |

A match signals **possible double counting**; it does not prove the source records are
duplicates. The persisted report carries `level`, `confirmation_required`,
`incoming_dates`, `overlapping_dates`, `aggregate_rows` and `excluded_chart_ids` and
a computed `digest`. A date-mode report carries all-zero `aggregate_rows` with an
empty `per_graph` because no key probe ran, and names every chart in
`excluded_chart_ids`. It is published as `BatchStatus.overlap`
(`OverlapLevel`, see [Enums](../09-database/enums.md)); `status` stays the
authoritative batch state machine.

**Worked cases.**

| Incoming batch | Stored data | Outcome | What happens |
| --- | --- | --- | --- |
| Disjoint date range | Any stored dates | `none` | Bounds exit without evaluating exact dates; publishes silently. |
| Intersecting bounds with no common represented date | Stored dates inside the incoming span | `none` | Bounded exact-date query finds no shared date; publishes normally with no warning. |
| A represented date in common, distinct keys or equal values | Stored date `D` | `date_overlap`, confirmation required | Warns and waits; **Append anyway** adds the whole batch, **Cancel upload** leaves published data and writes none of the batch's rows. |
| A key-checking policy with the same key and metrics **equal** | Key `K` = 100 | `key_overlap` | Warns and waits; equality is a diagnostic, not a reason to skip the warning. |
| A key-checking policy with the same key carrying 50 | Key `K` = 100 | `key_overlap` | **Append anyway** publishes 150; **Cancel upload** leaves 100 published and writes none of the batch's rows. |

**Confirmation freshness.** A confirmation-requiring batch pauses in
`AWAITING_CONFIRMATION` and the report is persisted on
`ingestion_batches.overlap_report`. Load is the confirmation — there is no separate
confirm endpoint:

`POST /api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}/load` with
`{generation, warning_revision, report_digest}`.

The confirmation is bound to the **prepared batch** and to the **overlap report the
operator saw**, which is why the body echoes the observed `generation`,
`warning_revision` and `report_digest`. The digest covers the **decision-relevant**
report content — the level, the incoming and overlapping dates, the excluded charts,
the confirmation requirement and the aggregate `incoming` / `matching` totals — and
deliberately excludes the `identical` diagnostic
(`models/ingestion_batch.py::overlap_report_digest`), so a re-preparation that only
moves a diagnostic count cannot invalidate a confirmation. A missing or stale tuple
answers `400 INVALID_TRANSITION` (problem+json), carrying `details.current_report` when
a report is persisted, so the client re-reads the status and re-confirms against the
current report.

Publication re-runs detection under the dashboard's publication lock, so the overlap
check, the merge and the completion are one atomic commit. If the published revision
moved since the confirmation, the overlap is re-evaluated and fresh confirmation
is required **when the policy still requires one** (a shared represented date in date
mode or a key match in key mode); a moved revision with no remaining overlap
publishes without a new warning.

> **Verified behaviour (2026-12-18).** `workers/ingestion_batch_worker.py::publish_prepared`
> resolves the frozen policy and re-requests confirmation only when the policy-aware
> gate is true **and** the published revision moved or the decision digest changed, so
> an informational `date_overlap` notice never re-pauses and a drifting diagnostic count
> never blocks a confirmed warning. The same transaction performs the check, the
> additive merge, the revision bump and the completion.

**Cancellation.** **Cancel upload** leaves the published data exactly as it was: no
aggregate row, `published_revision` or `reset_epoch` changes. The route is
`POST /api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}/cancel`; it answers
`200 BatchStatus` with `cancelled`, writes only the batch's status and terminal
instants, and refuses a publishing, terminal or expired batch with
`400 INVALID_TRANSITION`. The managed dialog's warning **Cancel upload** sends this
request (`useManagedBatchController.ts::cancel` via `BatchProgress.tsx`), so the batch
ends `cancelled` rather than staying loadable. See
[Upload UI → Overlap warning and Load](../07-frontend/upload-ui.md#overlap-warning-and-load-three-levels).

**Idempotency and atomicity.** A retry of the same prepared batch never adds its values
twice: `IngestionBatchRepository.confirm_load` compare-and-sets
`(status, generation, warning_revision, digest)`, so a repeated Load with a consumed
tuple is refused (`400 INVALID_TRANSITION`) instead of republished. A publication still
commits its aggregate writes, filter vocabulary, revision bump and completion in one
transaction.

**An explicit reset is a separate operation.** APPEND has no replacement mode and no
correction classification. Replacing a dashboard's data is
`DELETE /api/v1/dashboards/{dashboard_id}/data`, which deletes every aggregate row and
bumps `reset_epoch`; a full re-import then starts from an empty dashboard. An
incompatible data definition is recovered by reset then re-import — see
[Clear incompatible dashboard data before uploading](#clear-incompatible-dashboard-data-before-uploading).

**Shipped write contracts.** The **managed** write contract is the only HTTP
write surface (`POST /api/v1/dashboards/{dashboard_id}/ingestion-batches`,
published under `AggregateMergePolicy.ADDITIVE`). It implements additive component
merging and reports the three overlap levels. The legacy upload route and the
unmanaged ordinary-dashboard write path were retired with the Generic dashboard
paths and are not HTTP surfaces.

### Managed batch stage and timing

`BatchStatus` publishes an **additive, optional** observational stage contract on
the managed status surfaces (create, member upload, finalize, cancel, Load and
`GET`). It is server-owned and measurement-only:

| Field | Type | Meaning |
| --- | --- | --- |
| `stage` | `BatchStage \| null` | What the server is doing now: `admitting`, `queued`, `preparing`, `finalizing` or `awaiting_confirmation`. `null` when the batch is terminal, the owning execution lease is dead, or an older row has no instants; the surface falls back to `status`. Owned-artifact cleanup is never a stage: it runs only after a terminal settlement. |
| `stage_started_at` | `datetime \| null` | When the current stage began; present exactly when `stage` is present. |
| `stages` | `BatchStageSpan[]` | The observed ordered spans (`stage`, `started_at`, `ended_at`), at most 8 with at most one open, ordered by start. A retry starts a new chain, but a preserved `confirmation_started_at` from an earlier attempt can remain in the chain and merge that pause into the span before it; the spans are observed timing, not a complete per-attempt history. A terminal batch retains its closed spans even when `stage` is `null`. |
| `created_at` / `finished_at` | `datetime \| null` | The admission start and the terminal settlement instant, on the database clock. |
| `attempts` | `int \| null` | How many execution claims the batch has recorded, including the current claim (`0` before the first claim; `null` when unknown or legacy). Past-attempt timings are not persisted. |
| `BatchMemberStatus.preparing_started_at` / `prepared_at` | `datetime \| null` | When a file entered preparation and when it was prepared. |
| `BatchMemberStatus.compressed_bytes` | `int \| null` | The stored/uploaded compressed bytes the producer observed for this member, read from the member row the status query already loads. Present from upload acknowledgement onward (`null` or absent when not observed: declared, failed before storage, legacy row; never `0`). It adds no SQL statement, read, scan, storage or migration; clients render absent or null as unavailable and show a stored-byte total only when every member has an observed value, kept distinct from selected local file sizes. |

**This narrows one earlier decision and keeps the rest.** Task 178 (accepted
2026-11-28) decided *no new telemetry table, no status polling loop, no weighted
percent or ETA*, and introduced the truthful indeterminate finalization view.
THF-07 supersedes the "no telemetry" part **for the managed upload path only**:
stages and durations are now measured from database-clock instants (five nullable
batch columns plus two member columns), because the indeterminate view alone
cannot say what the server is doing. 178's decisions that still hold are retained:
there is **no new table** (only columns and the single best-effort marker), still
**no weighted percent and no ETA** (`progress` stays a member-milestone ratio),
the polling loop is unchanged (no SSE, no new endpoint, no extra reads), and the
indeterminate presentation stays the **fallback** whenever `stage` is absent (old
server, legacy row, dead lease). 178's task file is no longer in the tree; it is
readable from history at `git show 28ad617c^:.ai/tasks/done/178-*_DONE.yaml`.

`progress` is unchanged: a count-based milestone ratio over member states, kept
for compatibility and never presented as time. The one state the state machine
cannot commit — members prepared while the atomic finalization runs — is what
`stage = finalizing` fills: the fenced marker is written just before the single
publication transaction, never inside it, and the publication remains one atomic
commit. The persistence and migration are owned by
[Schema Processing → Managed batch stage instants](../09-database/schema-processing.md#managed-batch-stage-instants);
the budget that bounds its cost is measured in
`tests/dashboard_packages/test_batch_stage_timing.py`.

**The APPEND overlap pass renews the execution lease between its date stages.** The
date-only pass runs one bounds aggregate and, only when the bounds intersect, one
bounded exact-date query, renewing the same execution lease once between the two
statements. Disjoint ranges exit after the bounds statement with no inter-stage
renewal. The lease renewal, the check and the single publication commit remain inside
the same transaction, so a pass longer than the lease remains bounded to one stage's
work at a time.

---

## Background Processing

CSV loading and processing runs asynchronously through a background task queue.
The legacy status and result HTTP routes (`/api/v1/upload/status/:task_id` and
`/api/v1/upload/result/:task_id`) were retired; managed progress is read through
`GET /api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}`.

### Task Lifecycle

```
started → queued → processing → completed/failed
started → uploaded → processing → completed/failed   (legacy: `uploaded` is retained but not written by new admissions)
queued  → failed  (settlement/compensation: a deliberate conditional compare-and-set declared as ProcessingStatus.compare_and_set_transitions(), not a state-machine edge)
```

The worker's entry transition is a **conditional claim**: it moves a row from `queued`
or legacy `uploaded` to `processing`, and only while the row still carries one of those
statuses. A **lost claim** (another actor already settled or claimed the row) and a
**missing row** both return **before** any mutation, aggregate rebuild or file unlink, and
a missing row is never created. The claim is committed in its own short transaction
*before* the pipeline runs, and the terminal transition commits with the aggregate write in
the main transaction. The row is therefore truthful to an independent reader for the whole
run, and a worker killed mid-job leaves the row in `processing` for the periodic
stale-processing sweep to find.

A still-`queued` row can also be settled directly to `failed` — by the acceptance path's
compensation after a **definite** delivery refusal, or by the cohort-gated settlement sweep
when the row's derived job is conclusively absent or terminal. That write is a deliberate
**conditional compare-and-set** (`queued` → `failed`, applied only while the row is still
`queued`) declared once beside the closed map as
`ProcessingStatus.compare_and_set_transitions()`, which both writers read; it bypasses
`ProcessingStatus.valid_transitions()`, whose closed map intentionally has no
`queued → failed` edge, so it must not be "fixed" into one. A `pending` or `running`
job, an unreachable broker and any other unverifiable delivery are left untouched. The
sweep is disabled unless `UPLOAD__LEGACY_DELIVERY_COHORT_STARTED_AT` names a timezone-aware
cutover, and it settles rows only — the accepted file is reclaimed by the age sweep. The
cutover is the instant the deterministic job identity was deployed, and the rows to
inventory before naming it are listed in
[Temp File Cleanup → Activating the cohort](file-cleanup.md#activating-the-cohort-the-operator-runbook).
See [Temp File Cleanup](file-cleanup.md).

| Status | Enum Value | Description |
| ------ | ----------- | ----------- |
| Started | `ProcessingStatus.STARTED` | Task created, file upload initiated |
| Queued | `ProcessingStatus.QUEUED` | File accepted, awaiting worker pickup |
| Uploaded | `ProcessingStatus.UPLOADED` | Legacy: file saved to temporary storage, not yet picked up by a worker. Retained for backward compatibility; not written by new admissions. |
| Processing | `ProcessingStatus.PROCESSING` | Pipeline execution in progress |
| Completed | `ProcessingStatus.COMPLETED` | Processing completed successfully |
| Failed | `ProcessingStatus.FAILED` | Processing encountered an error |

A worker's status response can genuinely return `status="processing"` with
`progress=50` mid-job; previously the row stayed `uploaded` until it
jumped straight to `completed`, so that branch was unreachable.

A `completed` or `failed` row is the **end of the file's life**, though the unlink timing
differs by path. On the **success** path the terminal `completed` row is committed first
and the input file is removed only **after** the transaction commits — so there is a
brief window in which a committed `completed` row still has its file present on disk.
On the **failure** path the unlink runs in the `except BaseException` handler and so
precedes the terminal row write. A run that was **hard-killed** mid-job is the exception
— it reaches no terminal state and no removal, so its file survives until the age-based
sweep. See [Temp File Cleanup](file-cleanup.md#the-terminal-state-rule).

### Task Queue

Background work is submitted to a **Redis-backed RQ queue** and executed by the
`rq-worker` container. `src/mkobi/core/task_queue.py` is the single submission seam
(`enqueue_job`, `get_rq_queue`); the application process holds no queue of its own. The
in-process `asyncio.Queue` implementation was removed in 2026-09-30 and a test asserts
its symbols stay absent. See [Task Queue](task-queue.md) for the historical record and
[Task Queue Migration](../11-guides/task-queue-migration.md) for the migration record.

### Processing Status and Result Surfaces

The legacy status (`GET /api/v1/upload/status/:task_id`) and result
(`GET /api/v1/upload/result/:task_id`) routes were retired and answer `404`.
Managed processing progress is the authoritative `BatchStatus` returned by
`GET /api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}` and the
other ingestion-batch operations. The durable `processing_logs` table remains
retained history for worker diagnostics; generic admin log reads were retired.
The former `ProcessingStatusResponse` display-contract notes (`detail` carrying
structured failure context, `filename` being display-only, and the deleted
`find_task_file` / `DataService.trigger_processing` helpers) are retained only
as historical implementation records in git.

---

## Custom Metrics (Formula Parser)

Custom metrics are defined as formulas referencing column names with basic arithmetic operators.

### Supported Syntax

- Simple binary expressions with column names: `revenue - cost`, `profit / revenue * 100`
- **Numeric literals** (e.g., `100`, `3.14`, `-50`) are supported and can be used directly in expressions like `revenue * 100` or `cost + 50`
- Operators: `+`, `-`, `*`, `/`

### Limitations [HIGH-RISK]

The formula parser has the following limitations:

- **Not supported:** parentheses, nested expressions
- **Not supported:** column names with special characters or spaces
- **Not supported:** unary operators (except negative numeric literals like `-50` in expressions)

Formulas are validated before processing. Invalid formulas produce clear error messages indicating the position and nature of the syntax error.

---

## Managed Data Read

Dashboard data is served only through the managed package-query operation,
`POST /api/v1/dashboards/{dashboard_id}/package-query`, documented in
[Managed Dashboard Query API](../02-dashboards/dashboards-managed-query-api.md).
The legacy `GET /api/v1/data/aggregated` endpoint, its per-graph fan-out and its
flat scalar payload were retired and answer `404`. Shared query helpers and
the stored `aggregated_data` schema remain internal infrastructure for the
managed query, ingestion batches and retained legacy history.

---

## Retired Upload Endpoint Version History

Historical record of the retired legacy upload endpoint (`POST /api/v1/upload/:dashboard_id`). The route and its status/result companions no longer exist.

| Version | Date       | Change Description                              |
| ------- | ---------- | ----------------------------------------------- |
| 2.0     | 2026-04-24 | Initial upload endpoint: `POST /api/v1/upload/:dashboard_id` |
| 2.1     | 2026-05-10 | Added multipart/form-data support, file validation |
| 2.2     | 2026-05-16 | Integrated with processing pipeline, task tracking |
| 2.3     | 2026-05-18 | Added `mode` query param (overwrite/append), processing_log_id in response |
| 2.4     | 2026-05-19 | **UploadModal implementation** - modal dialog instead of page navigation, inline progress feedback, react-hot-toast notifications |

---

## Processing Configuration and Logs Surfaces (Retired)

The processing-configuration endpoints (`GET`/`PUT`/`DELETE
/api/v1/processing-configs/:dashboard_id`) and the admin processing-log
endpoints (`GET /api/v1/admin/logs/` and `GET /api/v1/admin/logs/:log_id`)
were retired and answer `404`. Processing configuration is owned by the
trusted template package; the `processing_configs` and `processing_logs`
tables remain internal infrastructure and retained history for workers and
diagnostics. No new `ErrorCode` was added.

---

## Data Storage

Only aggregated data is stored. The structure uses a single `aggregated_data` table with JSONB columns for all dashboards:

- `dims` — dimension values (key-value pairs for filters and axes), canonicalised to strings at the write boundary
- `metrics` — metric values (key-value pairs for display); **not** canonicalised, because the numbers are the data
- One row equals one data point for a graph
- Data is shared across users (not user-specific)

---

## Cross-References

- [Task Queue](task-queue.md) — Historical record of the in-process queue and its removal
- [Task Queue Migration](../11-guides/task-queue-migration.md) — The RQ migration decision record and operational documentation
- [Temp File Cleanup](file-cleanup.md) — Temp file cleanup architecture and the age-based reconciler sweeps
- [Dashboards API](../02-dashboards/dashboards-api.md) — Dashboard listing, metadata, access, package catalog/apply
- [Managed Dashboard Query API](../02-dashboards/dashboards-managed-query-api.md) — Managed package-query read contract
- [Authentication API](../01-auth/auth-api.md) — JWT auth and role definitions
- [Database Schema](../09-database/schema-core.md) — `aggregated_data`, `processing_configs`, `processing_logs` table definitions (retained infrastructure and history)
- [Security Overview](../08-security/security-overview.md) — Rate limiting, MIME-type validation, file size limits
- [Overview](../00-overview/overview.md) — System architecture and data flow
- [Data Flow](../00-overview/data-flow.md) — End-to-end managed ingestion-to-display pipeline
- [Upload UI](../07-frontend/upload-ui.md) — Managed ingestion batch dialog and file handling
