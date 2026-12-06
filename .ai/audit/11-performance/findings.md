---
phase: "11"
phase_name: "performance"
id_prefix: "PERF"
mode: "problems-only"
report_status: "draft"
severity_taxonomy: ".kilo/commands/audit/phases/11-audit-performance.md#severity-taxonomy"
code_ref: "d7ff8516"
---

# Audit Findings — Performance

## Summary

Nine findings. One is critical: a routine dashboard-metadata request can consume most of the server's
memory in a single call and take seconds, so ordinary use of an installation that already holds
uploaded data can take the whole API offline for everyone. The remaining costs grow with the data a
customer uploads, with the number of charts on a dashboard, and with the depth of the upload queue;
one accepted upload can wait hours for a worker, the database connection ceiling that bounds the
deployment is declared nowhere, and one published capacity figure no longer describes the read path
it is attached to. No production data volume and no real traffic were measured — that limit is stated
in the appendix, and no finding rests on it.

| Severity | Count |
|---|---|
| CRITICAL | 1 |
| HIGH | 1 |
| MEDIUM | 5 |
| LOW | 2 |
| **Total** | **9** |

## Scope

**Examined:** the request-path statement inventory of the auth gate, dashboard metadata, the aggregate
read and its all-graphs branch, upload status/result polling, the processing-log list, dashboard-filter
binding, the processing-config read, and the dashboards list; the stored `aggregated_data` shape and
its index family; the RQ enqueue/consume seam and the reconciler sweep; worker, connection and
container ceilings; the frontend table/chart renderer; and the shipped performance instruments (edge
and application logs, harnesses, declared targets).
**Tools:** `rg`, `psql` against the test stack (PostgreSQL 19.0), a read-only inline SQLAlchemy probe
(`before_cursor_execute` statement capture, identity-map entity counts, `tracemalloc`) against a
scratch database created with `alembic upgrade head` and dropped at the end, `tracemalloc`.
**Not verified:** production data volume; any real concurrent traffic; browser rendering cost of a
2,000-row table (static only); live RQ queue depth under production load (static only); the applied
`--workers 4` / 1 GiB limits on a production host (read from the shipped files, not observed);
PostgreSQL 18's exact shipped default (documentation states 100; the test stack's 19.0 answered 100).
The shared `bidb_test` database was not mutated.

## Findings

| ID | Severity | Anchor | Title |
|---|---|---|---|
| PERF-201 | CRITICAL | `src/mkobi/db/repositories/layout_repo.py::LayoutRepository.get_all` | A one-line metadata read materialises every dashboard's whole aggregate table; 719 MB at 160k rows |
| PERF-202 | HIGH | `src/mkobi/api/routes/data.py::get_aggregated_data_endpoint` | The all-graphs read issues two statements per chart with no bound on the chart count and no exit at a spent row budget |
| PERF-203 | MEDIUM | `src/mkobi/db/models/aggregated_data.py::AggregatedData.__table_args__` | A uniqueness constraint over the serialised dimension document costs 87% of the table's size and has no width bound |
| PERF-204 | MEDIUM | `src/mkobi/rq_worker_wrapper.py::start_rq_worker` | One work horse with no depth bound: an accepted upload can wait hours before it starts |
| PERF-205 | MEDIUM | `src/mkobi/workers/data_worker.py::start_stale_processing_cleanup_task` | The periodic temp-file sweep runs blocking filesystem calls on the request-serving event loop |
| PERF-206 | MEDIUM | `docker/docker-compose.yml::"POSTGRES_DB: bidb"` | The store's `max_connections` is declared nowhere while the serving tier can reach 125 |
| PERF-207 | MEDIUM | `frontend/src/features/dashboards/ui/charts/TableChart.tsx::TableChart` | Every served row becomes DOM and every chart is re-derived on each parent render |
| PERF-208 | LOW | `src/mkobi/config.py::DataSettings` | The row budget is still derived from a per-row cost the bounded read no longer pays |
| PERF-209 | LOW | `docker/nginx/nginx.conf.template::"log_format mkobi_redacted"` | No shipped instrument records request duration, and no load profile reaches a production shape |

#### PERF-201 — [CRITICAL] A one-line metadata read materialises every dashboard's whole aggregate table

**Anchor:** `src/mkobi/db/repositories/layout_repo.py::LayoutRepository.get_all`
**Anchor:** `src/mkobi/db/repositories/layout_repo.py::LayoutRepository.get`
**Anchor:** `src/mkobi/db/repositories/layout_repo.py::LayoutRepository.get_layouts_by_dashboard_ids`
**Anchor:** `src/mkobi/db/repositories/processing_config_repo.py::ProcessingConfigRepository.get`
**Anchor:** `src/mkobi/db/repositories/filter_repo.py::FilterRepository.get`
**Anchor:** `src/mkobi/db/repositories/filter_repo.py::FilterRepository.get_all`
**Anchor:** `src/mkobi/db/repositories/processing_log_repo.py::ProcessingLogRepository.get_by_id`
**Anchor:** `src/mkobi/db/repositories/processing_log_repo.py::ProcessingLogRepository.get_by_dashboard`
**Anchor:** `src/mkobi/db/repositories/processing_log_repo.py::ProcessingLogRepository.get_filtered`
**Anchor:** `src/mkobi/db/repositories/processing_log_repo.py::ProcessingLogRepository.get_latest_by_dashboard`
**Anchor:** `src/mkobi/db/repositories/registration_request_repo.py::RegistrationRequestRepository.get_all`
**Anchor:** `src/mkobi/db/models/dashboard.py::Dashboard.aggregated_data`
**Anchor:** `src/mkobi/db/models/layout.py::Layout.dashboards`
**Anchor:** `src/mkobi/db/models/filters.py::Filter.dashboards`
**Disambiguator:** `"select(layout_model.Layout)"`
**Checked:** ran
**Why this band:** this is cost that exhausts a resource the whole system depends on, reached by a request any authenticated account can send on a path that is on. At four dashboards holding 160,000 aggregate rows, one `GET /api/v1/layouts` allocated **719 MB** of Python heap in one uvicorn worker (measured, `tracemalloc`) — most of the **1 GiB the four `--workers 4` processes share** — so one more populated dashboard reaches the cgroup ceiling and the kernel terminates the container: every caller loses the service, not just the caller. It is not graded HIGH because the consequence is process termination rather than a slow response, and not by mechanism.
**Problem:** `Dashboard` still configures nine `lazy="selectin"` relationships in the mapper, two of which reach `aggregated_data` directly and transitively (`graphs` → `Graph.aggregated_data`). `Layout`, `Filter`, `ProcessingConfig`, `ProcessingLog` and `RegistrationRequest` each add an eager edge to that entity (or, for `RegistrationRequest`, to `User`, whose `dashboards` edge reaches it), and their repositories read the entity with no loader options. The earlier remediation added `raiseload` only to `DashboardRepository`, `GraphRepository` and `UserRepository`; every other repository that touches the same graph still inherits the mapper default, so the aggregate table is loaded for responses whose DTOs declare none of it. `LayoutRead`, `ProcessingConfigRead`, `FilterRead` and `ProcessingLogRead` carry only scalars (plus `ProcessingLogRead.dashboard_name`).
**Repro:** against a scratch database at `alembic upgrade head`, with 4 dashboards (two holding 20,000 rows and one 100,000), one layout bound to all four, one filter bound to two of them, one processing config, and one upload log:
1. call `LayoutRepository().get_all(db, limit=100)` — the exact call behind `GET /api/v1/layouts` (`api/routes/layouts.py::get_layouts_endpoint` → `LayoutService.get_all_layouts`);
2. observe 14 statements, 160,000 `AggregatedData` entities in the identity map, 7.6 s wall without `tracemalloc` and 719.1 MB peak with it;
3. call `FilterRepository().get(filter_id, db)` (behind `POST /dashboards/{id}/filters`): 15 statements, 120,000 rows, 549.2 MB;
4. call `ProcessingConfigRepository().get(dashboard_id, db)` (behind `GET /processing-configs/{dashboard_id}`): 14 statements, 20,000 rows, 1.2 s;
5. poll the log read behind `GET /upload/status/{task_id}` 30 times: 450 statements, 600,000 row materialisations, 23.5 s (784 ms per poll).
**Impact:** any authenticated account can call `GET /api/v1/layouts`, and a reader can call the processing-config read; an editor who has uploaded one large CSV can put the installation in the state where that call kills the serving container. The upload poller pays 784 ms of database and object-construction work every 2 seconds to learn one row's status, and the admin log list pays the same per page. Clients see 502s from the edge until the container restarts.
**Root cause:** the eager cascade lives in the mapper default, and the remediation that removed it for three repositories was not applied to the other five entities whose DTOs need no relationship.
**Fix:** give `LayoutRepository`, `ProcessingConfigRepository`, `FilterRepository`, `ProcessingLogRepository` and `RegistrationRequestRepository` the loader-option helper already used by `DashboardRepository._metadata_only` — `raiseload(...)` for every relationship their DTOs do not read — and serve `ProcessingLogRead.dashboard_name` from a scalar `select(ProcessingLog, Dashboard.name)` join instead of loading the `Dashboard` entity.
**Verify:** new test needed: test_layout_list_does_not_load_aggregated_data
**Related:** PERF-202, PERF-203, PERF-207

**Evidence — the mapper default that every unadorned read inherits** *(supports: "nine eager Dashboard relationships, and eager edges from Layout, Filter, ProcessingConfig and ProcessingLog")*:
```text
src/mkobi/db/models/dashboard.py:91:        lazy="selectin",
src/mkobi/db/models/dashboard.py:99:        lazy="selectin",
src/mkobi/db/models/dashboard.py:107:        lazy="selectin",
src/mkobi/db/models/dashboard.py:115:        lazy="selectin",
src/mkobi/db/models/dashboard.py:123:        lazy="selectin",
src/mkobi/db/models/dashboard.py:131:        lazy="selectin",
src/mkobi/db/models/dashboard.py:140:        lazy="selectin",
src/mkobi/db/models/dashboard.py:152:        lazy="selectin",
src/mkobi/db/models/dashboard.py:160:        lazy="selectin",
src/mkobi/db/models/layout.py:66:        lazy="selectin",
src/mkobi/db/models/filters.py:72:        lazy="selectin",
src/mkobi/db/models/processing_configs.py:49:        lazy="selectin",
src/mkobi/db/models/processing_logs.py:96:        lazy="selectin",
```
*(the same mapper loads `Dashboard.aggregated_data`, `Dashboard.graphs` → `Graph.aggregated_data`, `Dashboard.users` and `Dashboard.accesses` on every one of these paths)*

**Evidence — the repositories read the entity with no loader options** *(supports: "five repositories bypass the raiseload pattern")*:
```text
src/mkobi/db/repositories/layout_repo.py:45:                select(layout_model.Layout).where(layout_model.Layout.id == layout_id)
src/mkobi/db/repositories/layout_repo.py:101:            query = select(layout_model.Layout)
src/mkobi/db/repositories/layout_repo.py:270:                select(layout_model.Layout)
src/mkobi/db/repositories/processing_config_repo.py:43:                select(processing_config_model.ProcessingConfig).where(
src/mkobi/db/repositories/filter_repo.py:41:                select(filter_model.Filter).where(
src/mkobi/db/repositories/filter_repo.py:177:            query = select(filter_model.Filter)
src/mkobi/db/repositories/processing_log_repo.py:136:                .options(selectinload(processing_log_model.ProcessingLog.dashboard))
src/mkobi/db/repositories/processing_log_repo.py:288:                .options(selectinload(processing_log_model.ProcessingLog.dashboard))
```

**Evidence — measured on the scratch database (read-only probe: `before_cursor_execute` counter, identity-map entity count, `tracemalloc`)** *(supports: "one metadata request materialises the whole aggregate table and can exceed the container budget")*:
```text
layout_repo.get_all (GET /layouts): result_type=list statements=14 dashboards_loaded=4 agg_rows_materialised=160000 wall_ms=7591
layout_repo.get (GET /layouts/{id}): result_type=Layout statements=14 dashboards_loaded=4 agg_rows_materialised=160000 wall_ms=7218
layouts=1 agg_rows_loaded=160000 wall_s=21.72 tracemalloc_peak_mb=719.1 tracemalloc_current_mb=437.5
filter_repo.get: found=True statements=15 agg_rows_materialised=120000 wall_ms=16073 tracemalloc_peak_mb=549.2
processing_config.get: found=True statements=14 agg_rows_materialised=20000 wall_ms=1196
status_poll_total_statements=15 log_read_statements=13 access_check_statements=2 allowed=True agg_rows_materialised=20000
polls=30 statements_total=450 statements_per_poll=15.0 agg_rows_total=600000 wall_s=23.52 wall_ms_per_poll=784.1
get_by_dashboard (all logs, no limit): logs_returned=25001 statements=13 agg_rows_materialised=20000 wall_ms=1295
get_filtered limit=100: logs_returned=100 statements=13 agg_rows_materialised=20000 wall_ms=803
```
*(the `16073 ms` filter figure is with `tracemalloc` enabled; the layout figures are both shown, and the poll figures are without it. Row counts are the seeded data, not production.)*

#### PERF-202 — [HIGH] The all-graphs read issues two statements per chart with no chart bound and no exit at a spent budget

**Anchor:** `src/mkobi/api/routes/data.py::get_aggregated_data_endpoint`
**Anchor:** `src/mkobi/db/repositories/graph_repo.py::GraphRepository.get_by_dashboard_id`
**Anchor:** `src/mkobi/services/data_service.py::DataService.get_bounded_aggregated_data`
**Anchor:** `src/mkobi/db/repositories/aggregated_data_repo.py::AggregatedDataRepository.get_by_graph_id_limited`
**Disambiguator:** `"remaining_budget"`
**Checked:** ran
**Why this band:** the cost is real now and scales linearly with a quantity the data controls, on a path that is on: each chart costs two sequential round trips, and nothing bounds how many charts a dashboard may hold. Measured at 5 charts / 10,000 rows = 10 statements and 188 ms; at 25 charts / 50,000 rows = 50 statements and 599 ms. It is not CRITICAL because the row budget still bounds the payload and one request does not exhaust the pool by itself; it is not MEDIUM because 400 statements and several seconds per page view is not a conditional future value.
**Problem:** the branch fetches the graph list with no `limit`, then for each graph executes a bounded row read and a separate `COUNT(*)` over the same predicate. `remaining_budget` bounds rows, not statements, and once it reaches zero the loop still issues `LIMIT 0` row reads plus a full `COUNT(*)` for every remaining chart. `POST /api/v1/graphs` has no chart-count ceiling, so an editor can create the condition and every viewer pays it.
**Repro:** on the scratch database, with one dashboard holding 5 graphs (4,000 rows each) and another holding 25 (4,000 each):
1. call `GraphRepository().get_by_dashboard_id(dashboard_id, db)` then, per graph, `AggregatedDataRepository().get_by_graph_id_limited(..., 2000)` and `count_by_graph_id(...)` — the exact sequence in the route loop;
2. observe `graphs=5 statements=10 rows_returned=10000 elapsed_ms=188` and `graphs=25 statements=50 rows_returned=50000 elapsed_ms=599`;
3. the route adds `count_dashboard_aggregated_data` and the readability guard, so the live figure is two statements higher.
**Impact:** dashboard page latency grows with the number of charts, not with the data shown; the request holds one pooled connection for the whole loop, so a wide dashboard under a few concurrent viewers contributes directly to pool exhaustion (30 per worker, `pool_timeout` 30 s). Truncation is honest but expensive: the charts beyond the row budget still pay a full count each.
**Root cause:** the per-graph read and the per-graph count were designed as two statements over the same predicate, and the graph list was never given the collection bound that every other list surface has (`list_limit_query`).
**Fix:** in `get_aggregated_data_endpoint`, break out of the loop when `remaining_budget <= 0`; return the graph's true count from `AggregatedDataRepository.get_by_graph_id_limited` with `COUNT(*) OVER ()` so the companion `count_by_graph_id` is not issued; and bound `GraphRepository.get_by_dashboard_id` with a declared chart-count ceiling whose truncation is reported beside `rows_truncated`.
**Verify:** new test needed: test_all_graphs_branch_statement_count_is_bounded
**Related:** PERF-201, PERF-203

**Evidence — the loop and the two-round-trip service call** *(supports: "two statements per chart, no chart bound, no exit at a spent budget")*:
```text
src/mkobi/api/routes/data.py:322:        graphs = await graph_repo.get_by_dashboard_id(dashboard_id, db)
src/mkobi/api/routes/data.py:327:        for graph_item in graphs:
src/mkobi/api/routes/data.py:333:                    max_rows=min(caps.max_rows_per_graph, remaining_budget),
src/mkobi/api/routes/data.py:339:            remaining_budget -= returned_rows
src/mkobi/services/data_service.py:325:        records = await self.agg_repo.get_by_graph_id_limited(
src/mkobi/services/data_service.py:328:        total_rows = await self.agg_repo.count_by_graph_id(
src/mkobi/db/repositories/graph_repo.py:138:            if limit is not None:
graphs=5 statements=10 rows_returned=10000 elapsed_ms=188
graphs=25 statements=50 rows_returned=50000 elapsed_ms=599
```
*(`get_by_dashboard_id` accepts a `limit` that this caller never passes; the loop has no `break`. The two last lines are the probe's own output, repeated from Appendix A so the claim and its measurement sit together.)*

#### PERF-203 — [MEDIUM] A uniqueness constraint over the serialised dimension document costs 87% of the table's size

**Anchor:** `src/mkobi/db/models/aggregated_data.py::AggregatedData.__table_args__`
**Anchor:** `src/mkobi/data/storage/manager.py::StorageManager._bulk_upsert`
**Anchor:** `src/mkobi/data/storage/manager.py::StorageManager._validate_single_aggregate`
**Disambiguator:** `"uq_aggregated_data_dashboard_graph_dims"`
**Checked:** ran
**Why this band:** the cost is demonstrated and grows with data the caller uploads, and the design is unbounded rather than the present value being large: every row carries a second full copy of its serialised dimension document in the index, and the document's width has no upper bound at the write boundary. It is not HIGH because it does not multiply statement work and is not reached by a single request; it is not LOW because 65 MB of index for 74 MB of heap at 320,000 rows is not a rounding error.
**Problem:** UPSERT conflicts are detected through a unique index on `(dashboard_id, graph_id, ((dims)::text))`, so the entire canonicalised dimension document is duplicated into a b-tree key for every aggregate row. `_validate_single_aggregate` checks only that `dims` is a `dict`; there is no cap on key count, key length or value length at the storage boundary, unlike the 64/256/4 KB bounds the *filter payload* carries on the read side. A wide CSV dimension therefore inflates every index entry, and a value near PostgreSQL's b-tree tuple limit makes the insert fail rather than the upload being refused earlier.
**Repro:** on the scratch database, seed 320,000 aggregate rows across 30 graphs with five dimension keys, `ANALYZE`, then:
1. `SELECT pg_size_pretty(pg_relation_size('aggregated_data')), pg_size_pretty(pg_relation_size('uq_aggregated_data_dashboard_graph_dims'));` → `74 MB` heap, `65 MB` index;
2. the same query at 240,000 rows → `56 MB` heap, `48 MB` index, while `idx_aggregated_data_dims_gin` held `7552 kB`;
3. `SELECT avg(pg_column_size(dims)), avg(length(dims::text)) FROM aggregated_data;` → `95 bytes` inline, `90 bytes` of text per row.
**Impact:** the uniqueness guarantee costs more storage than the primary key by an order of magnitude and is rewritten on every insert and every upsert; it inflates each backup, every `VACUUM` and every sequential scan of a table that the metadata read in PERF-201 already walks. An operator sizing the `app_data`/database budget from the heap figure alone under-provisions by roughly the size of the index.
**Root cause:** uniqueness is expressed as a serialised form of a document with no declared width, and the write boundary never bounds that width.
**Fix:** bound the stored dimension key/value length in `StorageManager._validate_single_aggregate` at the same order as the read-side filter bounds, and/or replace the `((dims)::text)` conflict target with a fixed-width digest column (generated `md5`/`sha256` of the canonical text); both are schema changes owned by phase 14.
**Verify:** new test needed: test_dims_width_is_bounded_at_the_write_boundary
**Related:** PERF-201

**Evidence — measured index family for the stored document shape** *(supports: "the serialised-document unique index is 87% of the heap and the GIN index is pure write cost")*:
```text
 aggregated_data                             | 56 MB      | 125 MB
 uq_aggregated_data_dashboard_graph_dims      | 48 MB      | 48 MB
 idx_aggregated_data_dims_gin                 | 7552 kB    | 7576 kB
 aggregated_data_pkey                         | 5280 kB    | 5280 kB
 idx_aggregated_data_dashboard_graph_audience | 2920 kB    | 2920 kB
 rows=320000, heap=74 MB, unique_idx=65 MB, pct_of_heap=86.9
 rows=320000, avg_dims_inline=95 bytes, avg_metrics_inline=75 bytes, avg_dims_text_bytes=90
```
*(the 240,000-row snapshot is the index census; the 320,000-row snapshot is the same two relations after a second seed. `idx_aggregated_data_dims_gin` is documented as unreached by the emitted `->>` predicates and retained by `D-14-B`, so its write cost is recorded there, not re-filed here.)*

#### PERF-204 — [MEDIUM] One work horse with no depth bound: an accepted upload can wait hours before it starts

**Anchor:** `src/mkobi/rq_worker_wrapper.py::start_rq_worker`
**Anchor:** `src/mkobi/core/task_queue.py::enqueue_job`
**Anchor:** `docker/docker-compose.yml::"  rq-worker:"`
**Disambiguator:** `"worker = rq.Worker([queue])"`
**Checked:** static
**Why this band:** the taxonomy's MEDIUM explicitly covers "a wait whose length nothing bounds", which is the latency property here. It is not HIGH because no single request multiplies statement work and no row is materialised while the job waits; it is not LOW because a client can wait hours past the window the server advertises, and the client keeps polling through that window at PERF-201's cost.
**Problem:** the deployment runs one `rq-worker` with no `deploy.replicas` or `scale:` key, and the wrapper constructs `rq.Worker([queue])` and calls the bare `worker.work()`, so exactly one job executes at a time. `enqueue_job` submits unconditionally; nothing reads the queue depth, rejects an admission when it is deep, or reports it. Under the tracked default each job may run for 900 s (RQ delivery 960 s), and under the shipped `THEISS-B07` overlay the managed deadline is 2400 s (RQ `job_timeout` 2460 s, monitor threshold 2520 s). A third upload accepted while two jobs are running therefore starts after roughly 80 minutes, and the depth is bounded only by how fast editors submit. The managed client is told `observation_window_seconds` = managed + 300 s (**2700 s** under the overlay) and then pauses observation; the legacy `useProcessingStatus` hook has no read cap and polls every 2 s indefinitely.
**Repro:** static: `rq_worker_wrapper.py` declares one `Worker` and one `work()`; `docker/docker-compose.yml`'s `rq-worker` has no replica count; `core/task_queue.py::enqueue_job` calls `queue.enqueue_job(...)` with no depth read; `MANAGED_DELIVERY_GRACE_SECONDS` makes RQ's bound 60 s above the managed deadline; `docs/07-frontend/upload-ui.md` records the 2700 s hint and the 300-read observation cap.
**Impact:** accepted work is not lost, but its start time is unbounded and unobservable. The client's polling turns the wait into load: on the legacy path a two-hour wait is ~3,600 polls, each measured at 784 ms and 20,000 materialised rows (PERF-201).
**Root cause:** the single-replica topology was accepted by ruling (`DP-11-D`) together with a queue-depth alert, but the alert has no metric source (OPS-025) and no admission bound was added in its place.
**Fix:** add a declared maximum queue depth to `enqueue_job` (refuse with a retryable contract when `rq.Queue(DEFAULT_QUEUE_NAME).count` exceeds it) and surface that depth on the existing health surface; keep the one replica the ruling requires.
**Verify:** new test needed: test_enqueue_refuses_when_queue_depth_exceeds_bound
**Related:** PERF-201, OPS-025 (cross-phase)

**Evidence — one consumer, no depth read, bounded only by the job deadline** *(supports: "unbounded wait, one job at a time")*:
```text
src/mkobi/rq_worker_wrapper.py:264:    worker = rq.Worker([queue])
src/mkobi/rq_worker_wrapper.py:265:    worker.work()
docker/docker-compose.yml:287:  rq-worker:
src/mkobi/core/task_queue.py:187:                              job_timeout=managed_delivery_timeout(timeout_seconds))
docs/07-frontend/upload-ui.md:456: ... its managed `job_timeout_seconds` **+ 300 s** ... Under the B07 overlay (2400 s managed deadline) the hint is **2700 s**.
```
*(`rg -n "replicas|scale:" docker/docker-compose.yml` returns no match; the only `deploy:` blocks in the file are resource limits)*

#### PERF-205 — [MEDIUM] The periodic temp-file sweep runs blocking filesystem calls on the request-serving event loop

**Anchor:** `src/mkobi/workers/data_worker.py::start_stale_processing_cleanup_task`
**Anchor:** `src/mkobi/services/file_cleanup.py::cleanup_stale_temp_files`
**Anchor:** `src/mkobi/services/file_cleanup.py::_sweep_directory`
**Disambiguator:** `"files = cleanup_stale_temp_files()"`
**Checked:** static
**Why this band:** a blocking cost is paid on the loop that serves requests and scales with the number of files retained under the per-user tree; it is conditional on volume, so MEDIUM. It is not HIGH because a single tick is bounded by the 24-hour file population and fires every 300 s, and not LOW because for the duration of the sweep every in-flight request on that worker is stalled.
**Problem:** the reconciler task is created in the FastAPI `lifespan` (`app.py`), so it runs on the request-serving event loop. Its tick calls `cleanup_stale_temp_files()` without an await boundary; that function walks the legacy upload directory and every per-user directory with `Path.iterdir()`/`glob()`, then one `stat()` and possibly one `unlink()` per candidate — all blocking syscalls executed inline. Every other blocking call on this path is offloaded with `asyncio.to_thread`; this one is the omission. When the Redis lease fails open, all four uvicorn workers run the sweep concurrently.
**Repro:** static: `start_stale_processing_cleanup_task` calls `files = cleanup_stale_temp_files()` directly inside `async def`; `cleanup_stale_temp_files`/`_sweep_directory` contain no `async`/`to_thread`; `app.py::lifespan` creates the task on the application loop.
**Impact:** each tick blocks request handling for the sum of the directory and per-file syscalls; on a container overlay or network-backed volume each call is one to two orders of magnitude more expensive than on a warm local disk. On a fail-open lease the stall is paid by all four workers at once.
**Root cause:** the sweep was moved from boot-only to the periodic loop without moving it off the event loop.
**Fix:** `files = await asyncio.to_thread(cleanup_stale_temp_files)` in `start_stale_processing_cleanup_task`, matching the Polars and unlink call sites in the same module.
**Verify:** new test needed: test_stale_temp_sweep_runs_off_the_event_loop
**Related:** PERF-206

**Evidence — a synchronous sweep called from an async loop** *(supports: "blocking syscalls on the request loop")*:
```text
src/mkobi/workers/data_worker.py:1761:            files = cleanup_stale_temp_files()
src/mkobi/services/file_cleanup.py:47:def cleanup_stale_temp_files(max_age_hours: int | None = None) -> CleanupResult:
src/mkobi/services/file_cleanup.py:120:        for user_dir in per_user_base.iterdir():
src/mkobi/services/file_cleanup.py:158:    for file_path in directory.glob("*.csv*"):
src/mkobi/services/file_cleanup.py:160:            file_age_seconds = current_time - file_path.stat().st_mtime
src/mkobi/services/file_cleanup.py:162:                file_path.unlink()
```

#### PERF-206 — [MEDIUM] The store's `max_connections` is declared nowhere while the serving tier can reach 125

**Anchor:** `docker/docker-compose.yml::"POSTGRES_DB: bidb"`
**Anchor:** `docs/06-backend/architecture.md::"Store Connection Ceiling"`
**Anchor:** `src/mkobi/config.py::DatabaseSettings.pool_size`
**Disambiguator:** `"POSTGRES_DB"`
**Checked:** ran
**Why this band:** the arithmetic is reachable but only under concurrency, and the store side of it is undeclared rather than merely large, which is the taxonomy's MEDIUM ("conditional on volume or on a configuration not yet in effect, where the design is unbounded"). It is not HIGH because nothing demonstrates it under the shipped load; it is not LOW because the reachable figure already exceeds the shipped default.
**Problem:** the serving tier's ceiling is `4 × (10 + 20) = 120` application-engine connections, plus `4 × 1` starter-engine connections at their sequential high-water mark, plus one connection for the work horse = **125 reachable** (and 210 if every pool saturates). The database declares `max_connections` nowhere in the repository; the shipped PostgreSQL default is 100 with 3 reserved, leaving 97 for application roles. The documentation records the comparison and the sizing ruling, but the store-side declaration it assigns to the deployment phase has no matching change.
**Repro:** `SHOW max_connections` and `SHOW superuser_reserved_connections` on the shipped test stack → `100` and `3`; `rg -n "max_connections" docker/` → no match; `docker/Dockerfile` prod `CMD` carries `--workers 4`; `docker/docker-compose.yml` supplies `DATABASE__POOL_SIZE: 10` and `DATABASE__MAX_OVERFLOW: 20` to both `app` and `rq-worker` and limits `app` to `memory: 1G`, `cpus: '1.0'`.
**Impact:** at a request burst the pools grow past 97 and PostgreSQL refuses new backends with `sorry, too many clients already`; the application surfaces that as failed requests after `DATABASE__POOL_TIMEOUT` (30 s) of queuing, while `/health`'s own `SELECT 1` can also be refused. The failure appears only under load, which is when it is least diagnosable.
**Root cause:** one side of the connection arithmetic is declared in configuration and the other is left at the image default.
**Fix:** declare `max_connections` (and `superuser_reserved_connections`) on the `db` service in `docker/docker-compose.yml` at or above the 125 reachable figure, and record the declared number beside the pool budget; phase 10 owns the compose edit, this finding establishes the comparison block 9 requires.
**Verify:** new test needed: test_compose_declares_max_connections_above_the_pool_ceiling
**Related:** PERF-201, TXN-203 (cross-phase)

**Evidence — the two sides of the arithmetic, one configured and one not** *(supports: "125 reachable against an undeclared 100")*:
```text
 max_connections            | 100
 superuser_reserved_connections | 3
docker/docker-compose.yml:162:      DATABASE__POOL_SIZE: "${DATABASE__POOL_SIZE:-10}"
docker/docker-compose.yml:163:      DATABASE__MAX_OVERFLOW: "${DATABASE__MAX_OVERFLOW:-20}"
docker/docker-compose.yml:348:      DATABASE__POOL_SIZE: "${DATABASE__POOL_SIZE:-10}"
docker/Dockerfile:254:CMD ["uvicorn", "src.mkobi.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "4"]
docker/docker-compose.yml:258:          memory: 1G
```
*(`rg -n "max_connections" docker/docker-compose.yml docker/docker-compose.override.yml docker/docker-compose.test.yml docker/init-scripts` returns no match)*

#### PERF-207 — [MEDIUM] Every served row becomes DOM and every chart is re-derived on each parent render

**Anchor:** `frontend/src/features/dashboards/ui/charts/TableChart.tsx::TableChart`
**Anchor:** `frontend/src/features/dashboards/ui/charts/ChartRenderer.tsx::ChartRenderer`
**Anchor:** `frontend/src/features/dashboards/ui/UnmanagedDashboardView.tsx::UnmanagedDashboardView`
**Disambiguator:** `"displayColumns"`
**Checked:** static
**Why this band:** the client pays materialisation it does not need for the visible viewport, and the cost scales with the server's own row cap, so MEDIUM. It is not HIGH because only the rendering process is affected, and not LOW because a table chart turns 2,000 rows into thousands of DOM nodes and every filter keystroke re-derives every chart.
**Problem:** `TableChart` maps every served row and every displayed column into `<td>` nodes, with no windowing and no cap below the server's `max_rows_per_graph`; `displayColumns` is derived from the row set. `ChartRenderer` is a plain function component with no `React.memo`, and `UnmanagedDashboardView` maps `aggregatedData.graphs` directly, so each parent render re-runs `convertToPlotlyData` (O(rows), plus the colour grouping) for every chart and rebuilds every table's DOM.
**Repro:** static: `TableChart` renders `data.rows.map(...)` × `displayColumns.map(...)`; `ChartRenderer` has no `memo`; `UnmanagedDashboardView` renders `<ChartRenderer graph={graph} />` inside `aggregatedData.graphs.map(...)` with no stabilised prop.
**Impact:** at the served 2,000-row cap and six columns, one table chart materialises ~12,000 cells per render; a 25-chart page re-derives 25 × O(2,000) points on every filter interaction. On a low-power client the page becomes unresponsive before the network is the bottleneck.
**Root cause:** the render components were written without a memo boundary or a viewport bound, and the server's row cap is treated as the client's display cap.
**Fix:** wrap `ChartRenderer` in `React.memo` (the `graph` object is stable in the query cache) and cap `TableChart`'s rendered rows to a declared constant while showing the `returned_rows`/`total_rows` counts the response already carries.
**Verify:** new test needed: test_table_chart_caps_rendered_rows
**Related:** PERF-201, PERF-202

**Evidence — all rows become nodes, and no memo boundary exists** *(supports: "rows × columns DOM per render, re-derived per parent render")*:
```text
frontend/src/features/dashboards/ui/charts/TableChart.tsx:31:  const displayColumns = data.columns || Object.keys(data.rows[0] || {})
frontend/src/features/dashboards/ui/charts/TableChart.tsx:70:          {data.rows.map((row, idx) => (
frontend/src/features/dashboards/ui/charts/TableChart.tsx:72:              {displayColumns.map((col) => (
frontend/src/features/dashboards/ui/charts/ChartRenderer.tsx:148:export function ChartRenderer({ graph }: ChartRendererProps) {
frontend/src/features/dashboards/ui/UnmanagedDashboardView.tsx:286:              {aggregatedData.graphs.map((graph: GraphDataWithConfig) => (
frontend/src/features/dashboards/ui/UnmanagedDashboardView.tsx:315:                    <ChartRenderer graph={graph} />
```
*(`rg -n "React.memo|memo\\(" frontend/src/features/dashboards/ui` returns no match)*

#### PERF-208 — [LOW] The row budget is still derived from a per-row cost the bounded read no longer pays

**Anchor:** `src/mkobi/config.py::DataSettings`
**Anchor:** `docs/06-backend/configuration.md::"3,402 B/row"`
**Anchor:** `docs/02-dashboards/dashboards-api.md::"3,402 B/row"`
**Anchor:** `tests/test_aggregate_row_caps.py::"3,402 B/row"`
**Disambiguator:** `"3,402 B/row"`
**Checked:** static
**Why this band:** the bound is in force; only the description beside it no longer prices the behaviour, which is the taxonomy's LOW. It is not MEDIUM because no cost is being incurred wrongly — the cap is merely more conservative than its own derivation claims.
**Problem:** `DataSettings` derives `max_rows_total = 20,000` from `3,402 B/row` → "roughly 68 MB", and qualifies that figure as "the 1,277 B/row floor after removing the eager ORM cascade is the raw JSONB payload". The bounded read in `AggregatedDataRepository._response_columns_only()` *is* the post-cascade path — it applies `load_only(...)` plus `noload(...)` — so the figure the budget is derived from is the pre-remediation one. At the docstring's own floor, 20,000 rows is ~26 MB, not 68 MB. The same pre-remediation number is restated in `docs/06-backend/configuration.md`, `docs/02-dashboards/dashboards-api.md` and the test module's docstring, and nothing measures the bounded read. The phase's block 1 also finds no declared latency or throughput objective anywhere: this row cap and the managed-query timeout are the only quantitative objectives, and neither is a target with a measurement behind it.
**Repro:** static: `DataSettings` docstring; `AggregatedDataRepository._response_columns_only`; `rg -n "3,402 B/row" src docs tests` → seven matches across four files, none re-measured. The measured payload on the scratch data was 90 bytes of `dims::text` and 75 bytes of `metrics` per row, far below either figure, so neither published number is anchored to a current measurement.
**Impact:** capacity decisions for the 1 GiB application container are made from a figure ~2.7× the documented post-fix cost, and an operator cannot tell whether the cap is protective or arbitrary. With no latency objective, a future regression in the read path is invisible until users report it.
**Root cause:** the derivation was written before the cascade was removed and was not revisited when the read path changed; no objective beyond the row cap was ever declared.
**Fix:** re-derive `DataSettings.max_rows_total` from the bounded path (the docstring's own 1,277 B/row floor, ~26 MB at 20,000 rows) or publish a fresh measurement, correct the three documents and the test docstring, and declare a latency/throughput objective (or state explicitly that none is adopted and why).
**Verify:** new test needed: test_bounded_read_stays_within_data_settings_budget
**Related:** PERF-201, PERF-209

**Evidence — the bound and the two per-row figures, side by side** *(supports: "the 20,000-row derivation uses the pre-remediation number")*:
```text
src/mkobi/config.py:1338:    roughly ``3,402 B/row`` (linear; the 1,277 B/row floor after removing the
src/mkobi/config.py:1343:    Derivation of the defaults: ``20,000 rows x 3,402 B/row`` is roughly **68
docs/06-backend/configuration.md:105:| `DATA__MAX_ROWS_PER_GRAPH`    | `data.max_rows_per_graph` | `2000` | Rows returned for one graph in one dashboard aggregate response. The read path allocates roughly 3,402 B/row and its linear memory curve crosses the 1 GiB application limit between 250k and 300k rows, so the read is capped. `ge=0`. |
docs/06-backend/configuration.md:106:| `DATA__MAX_ROWS_TOTAL`        | `data.max_rows_total`   | `20000` | Rows returned across the whole dashboard aggregate response. **Derivation:** 20,000 rows × 3,402 B/row ≈ **68 MB**, leaving comfortable headroom inside the 1 GiB application limit while `--workers 4` serve concurrently. Truncation is visible: the true counts travel alongside the bounded rows in the response. `ge=0`. |
docs/02-dashboards/dashboards-api.md:656: read path allocates roughly **3,402 B/row** (linear; the 1,277 B/row floor
tests/test_aggregate_row_caps.py:3:An uncapped read allocates roughly 3,402 B/row and crosses the application's
```

#### PERF-209 — [LOW] No shipped instrument records request duration, and no load profile reaches a production shape

**Anchor:** `docker/nginx/nginx.conf.template::"log_format mkobi_redacted"`
**Anchor:** `docs/06-backend/architecture.md::"Worker Topology and Throughput Ceiling"`
**Disambiguator:** `"mkobi_redacted"`
**Checked:** static
**Why this band:** a discipline whose declared scope is wider than its coverage: the system publishes capacity claims but ships nothing that could measure them. It is not MEDIUM because no current behaviour is mis-sized by it; the effect is that no future sizing can be evidence-based.
**Problem:** the edge `log_format mkobi_redacted` records status, bytes, referer and user agent but neither `$request_time` nor `$upstream_response_time`; the application configures no per-request duration log; `pyproject.toml`, `Makefile.ps1` and the workflows declare no load generator (no locust, k6, vegeta or jmeter target and no benchmark module); and the docs record "no measured throughput number" and a queue-depth alert that "reads zero". Every production request shape in blocks 3–9 is therefore un-reached by any instrument: the measured costs in this report had to be established with an ad-hoc probe.
**Repro:** no match for `rg -n -i "locust|vegeta|jmeter|wrk2|k6 run" pyproject.toml Makefile.ps1 .github docker`; `log_format` carries no `$request_time`; `rg -n "perf_counter|duration_ms" src/mkobi/api src/mkobi/services` returns no request-timing code.
**Impact:** tuning and capacity decisions are guesswork, and a regression on the paths measured here (PERF-201, PERF-202) would show up only as user complaints. The observation window an upload client is given cannot be validated against real queue waits.
**Root cause:** performance work was recorded as prose measurements rather than as a shipped instrument, and the edge log format was chosen for redaction only.
**Fix:** add `$request_time` and `$upstream_response_time` to `mkobi_redacted`, emit a duration field from the application access log, and add a load profile that exercises at least the aggregate read, the upload-status poll and the layouts list at production-shaped data.
**Verify:** new test needed: test_edge_access_log_records_request_time
**Related:** PERF-208, PERF-204, OPS-025 (cross-phase)

**Evidence — the format that ships, and the absent harness** *(supports: "no duration field at the edge; no load profile anywhere")*:
```text
docker/nginx/nginx.conf.template:21:    log_format mkobi_redacted '$remote_addr - $remote_user [$time_local] '
docker/nginx/nginx.conf.template:22:                              '"$request_method $uri $server_protocol" '
docker/nginx/nginx.conf.template:23:                              '$status $body_bytes_sent "$http_referer" '
docker/nginx/nginx.conf.template:24:                              '"$http_user_agent"';
docker/nginx/nginx.conf.template:25:    access_log /dev/stdout mkobi_redacted;
$ rg -n -i "locust|vegeta|jmeter|wrk2|k6 run" pyproject.toml Makefile.ps1 .github docker
(no matches)
```

## Fix Order

- **Dependencies:** PERF-209 should land first — it is the instrument that would confirm or refute the rest and is the only finding whose absence makes the others hard to regress-test. PERF-203 needs a schema migration (phase 14 owns the migration policy) and lands after the next migration window; PERF-206 recreates the database container and belongs in a maintenance window with phase 10's compose change. PERF-201 and PERF-202 are independent of each other and of the rest.
- **Merge candidates:** PERF-201 (its five repositories) and PERF-205 are both "work on the serving tier", but only PERF-201's sites share a root cause and can land as one commit. PERF-201 and PERF-202 both touch the aggregate read but do not share a root cause (mapper cascade vs per-chart statements) and must not be merged.
- **Conflicting evidence:** None.
- **Cross-phase conflicts:** PERF-206's store declaration is a compose change the project already assigns to phase 10; phase 10's current report does not file it, so this report records the comparison block 9 requires and leaves the edit with its owner. PERF-209 overlaps OPS-025's missing metrics surface but claims the *latency instrument and load profile*, not the metrics exporter. PERF-203's fix is migration DDL, owned by phase 14. PERF-204's single-replica topology is phase 01's and was ruled (`DP-11-D`); this finding claims only the unbounded wait, and its fix keeps one replica.
- **Rollout risk:** PERF-201 changes loader options on five repositories; every endpoint that reads a layout, filter, processing config or processing log must be exercised, and `tests/test_aggregate_row_caps.py` plus the dashboard/layout API suites must stay green (any test that asserts a relationship is loaded will now raise). PERF-202 changes the aggregate read's statement shape; the row-budget and truncation tests (`tests/test_aggregate_row_caps.py`, the dashboards API suite) must stay green. PERF-203 is a migration and must keep `migration-check` clean. PERF-204 changes an admission response and needs a retryable contract. PERF-205 is a one-line offload but must keep the reconciler's status counters green. PERF-206 recreates `db` on apply. PERF-207 changes rendering only and must keep `TableChart.test.tsx`/`ChartRenderer.test.tsx` green. PERF-208/209 are documentation/config and touch no runtime path.

## Appendices

### Appendix A — Measurement environment and probe

The scratch database was created on the repository's own test stack (`postgres:19-bookworm`, container
port published on the host), upgraded with `uv run alembic upgrade head` under `ENV=test`, seeded with
SQL over `generate_series`, and dropped with `DROP DATABASE audit_perf WITH (FORCE)` before this
report was written. The shared `bidb_test` database was never touched. Seed shape: 12 dashboards,
60 graphs, 240,000 aggregate rows (later 30 graphs / 320,000 rows on two dashboards), 25,001
processing logs, one layout bound to four dashboards, one filter bound to two, one processing config,
one viewer with a `view` grant.

The probe imported the project's own mappers, repositories and permission functions, attached an
SQLAlchemy `before_cursor_execute` listener to count statements, counted `AggregatedData` objects in
`Session.identity_map`, and used `tracemalloc` for peak Python heap. It issued only reads and rolled
every transaction back; the only writes were the seed statements above, in the scratch database.

```text
graphs_in_dashboard= 5
all_graphs_branch statements=10 rows_returned=10000 elapsed_ms=191.2
filtered_read statements=2 rows=0 count=0 elapsed_ms=18.5
perf-dash-1 graphs=5 statements=10 rows_returned=10000 elapsed_ms=188
perf-dash-2 graphs=25 statements=50 rows_returned=50000 elapsed_ms=599
```
*(supports: PERF-202's statement curve; the 20-key filtered read is two statements and 18.5 ms, which is why block 3 produced no finding)*

### Appendix B — Index census at 240,000 rows

```text
 aggregated_data                             | 56 MB      | 125 MB
 uq_aggregated_data_dashboard_graph_dims      | 48 MB      | 48 MB
 idx_aggregated_data_dims_gin                 | 7552 kB    | 7576 kB
 aggregated_data_pkey                         | 5280 kB    | 5280 kB
 idx_aggregated_data_dashboard_graph_audience | 2920 kB    | 2920 kB
 idx_aggregated_data_dashboard_graph          | 1952 kB    | 1952 kB
 idx_aggregated_data_graph_id                 | 1936 kB    | 1936 kB
 idx_aggregated_data_dashboard_id             | 1552 kB    | 1552 kB
```
*(supports: PERF-203; `idx_aggregated_data_dims_gin` is the documented, retained-by-`D-14-B` index and is not re-filed)*

### Appendix C — Identifier namespace and prior-pass continuity

`PERF-201 … PERF-209` are minted here. The namespace is **not** empty: `PERF-001 … PERF-010` were
minted in an earlier pass for this phase (cited by `.ai/plans/44-theiss-batch-4-verification-and-test-isolation.md`
and `.ai/plans/decisions/ADJUDICATED-2026-10-03-product-owner-rulings.md` as `PERF-004` and
`PERF-009`), and `PERF-101 … PERF-108` were minted by the preceding pass, whose report
`.ai/audit/11-performance/findings.md` was removed in `f517577c`. No identifier in this report collides
with either range, and no second namespace is created. Four of the preceding pass's findings are
still live at this `code_ref` and are re-established here with fresh measurement rather than
re-declared: its `PERF-103` (poll cascade) is folded into `PERF-201`, its `PERF-107` (2N+1 all-graphs)
is `PERF-202`, its `PERF-108` (table render) is `PERF-207`, and its `PERF-104` (a second `User` point
lookup in `check_dashboard_access`) is still present but is no longer a 13-statement cascade —
`UserRepository` raiseloads the relationships, leaving one indexed point lookup, which is below this
phase's reportability line. Its `PERF-101/102/106` are remediated (the raiseload work on
`UserRepository`, `GraphRepository`, `DashboardRepository`, and the `count_by_graph_id` switch), and
its `PERF-105`'s synchronous sweep is `PERF-205`. `VAL-11-*` is left unoccupied.

### Appendix D — Coverage notes (no finding)

- **Caller-controlled filter predicates (block 3).** `AggregatedFiltersRequest` bounds 20 keys,
  64-character key names, 256-character values and a 4 KB payload; each key compiles to one `->>`
  equality and a list to one `IN`; measured 20-key read = 2 statements, 18.5 ms, empty result. The
  managed query request bounds `chart_ids`, selection lists and option controls
  (`MAX_CHART_IDS`, `MAX_SELECTION_VALUES`, `MAX_OPTION_CONTROLS`). Bounded; no finding.
- **Store-backed decisions (block 8).** A protected request pays one pipelined Redis round trip
  (`are_tokens_revoked`: `EXISTS` + `GET`, `transaction=False`); login/refresh/register pay four
  sequential round trips (two keys × `GET` then `INCR`/`EXPIRE` pipeline). Each op is bounded at 1.0 s
  with no retries. Rate limiting fails closed (429) and the revocation read fails closed (503), so an
  outage refuses rather than admits. Bounded; no finding.
- **Probe request (block 4).** `/health` opens a session and runs `SELECT 1` per call; `/health/detailed`
  additionally pings Redis and resolves the bundle directory. Both are computed per call and cost one
  connection checkout and one or two round trips; no finding.
- **Write cost (block 5).** `StorageManager._write_set_based` issues one `INSERT … SELECT` over
  `jsonb_to_recordset` per 16,383-row chunk (two binds per statement); 80,000 rows with the full index
  set inserted in `1.598 s` on the scratch database. Set-based and chunked; no finding.
- **Rebuild transaction (block 6).** The delete plus chunked insert runs in one transaction under a
  per-dashboard `pg_advisory_xact_lock` bounded by `DATABASE__LOCK_TIMEOUT_MS`; readers keep the
  pre-commit snapshot, so no live request waits on the write. No finding.
- **Retention sweep (block 6).** One set-based `DELETE` at each worker's startup. `EXPLAIN (ANALYZE)`
  of its predicate at 25,001 rows chose a sequential scan and completed in 5.8 ms; the eligible set is
  bounded by the 90-day window. No finding at shipped scale.
- **GIN access path (block 5).** `EXPLAIN (ANALYZE, BUFFERS)` on `dims->>'region'='r3'` used
  `Bitmap Index Scan on idx_aggregated_data_graph_id` and filtered 3,600 rows in the heap; the GIN
  index is not reached by the emitted predicate, is documented as such, and is retained by `D-14-B`.
  Not re-filed.
- **Dashboard, graph and user metadata reads.** `DashboardRepository._metadata_only`,
  `GraphRepository._metadata_only` and `UserRepository` already refuse their unused relationships;
  these paths were measured bounded and are the pattern `PERF-201` extends.
- **Deferred work and restart (block 7).** Queued jobs live in Redis (`core/task_queue.py::enqueue_job`
  submits to `rq.Queue(DEFAULT_QUEUE_NAME)`), so a worker redeploy does not drop accepted-but-unstarted
  work, and the in-process `asyncio.Queue` that used to drain jobs inside the API process is gone
  (`TOPO-002`/`TOPO-003`). Mid-execution loss and retry are the RQ registry's behaviour and phase 01's
  mechanism; the only latency consequence is the absent depth bound, which is `PERF-204`.
- **Representative request cost and worker count (block 9).** The measured request paths are I/O-bound:
  a protected request is one pipelined Redis round trip plus one indexed user read, and the aggregate
  read adds only database round trips. The CPU-bound parts are bcrypt on login and the Polars batch in
  the worker. `--workers 4` is a literal in `docker/Dockerfile` rather than a function of the declared
  `cpus: '1.0'`; for an I/O-bound API tier that is deliberate oversubscription, so it is not filed —
  but it is why the connection ceiling, not the worker count, is the binding limit (`PERF-206`).

### Appendix E — Limits of this report

Production data volume, real concurrency, browser rendering cost, and live queue depth were not
measured; five findings (PERF-204, PERF-205, PERF-207, PERF-208, PERF-209) rest on static proof and say
so in `Checked`.
The statement/heap figures come from a synthetically shaped dataset on one host talking to a
containerised PostgreSQL over the loopback-published port, so they include host/DB round-trip time and
are not a throughput number. The 719 MB and 549 MB peaks are Python-heap peaks from `tracemalloc`, not
container RSS; they understate, not overstate, the process's total footprint.

