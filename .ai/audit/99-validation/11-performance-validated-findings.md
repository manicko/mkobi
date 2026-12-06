---
phase: "11"
phase_name: "performance"
id_prefix: "PERF"
mode: "problems-only"
report_status: "validated"
executor: "validator"
severity_taxonomy: ".kilo/commands/audit/phases/11-audit-performance.md#severity-taxonomy"
code_ref: "d7ff8516"
---

# Audit Findings — Validation Report

## Summary

Nine audited findings (`PERF-201`–`PERF-209`) were re-derived from this tree (`d7ff8516`). All nine
are confirmed at their audited bands; none is rejected, merged, re-graded, recorded as not
substantiated or left unsettled. Seven are confirmed in place. Two carry a recorded correction to
their supporting arithmetic, not their substance: `PERF-202` counts two statements per chart where
the executing path issues three, and `PERF-203`'s "87%" is a seed-shape-dependent ratio (an
independent 320,000-row census measured 66 MB of index against 89 MB of heap). Both defects and both
fixes stand.

Four runtime claims were reproduced on a scratch database created with `alembic upgrade head` and
dropped afterwards: the metadata-read cascade (one `LayoutRepository.get_all` materialised 400
aggregate rows; a processing-config read materialised 11,429 rows at 4,789 B/row, which scales to
~731 MB at 160,000 rows against the input's 719.1 MB), the all-graphs statement curve (75 statements
at 25 charts, and two statements still issued once the row budget is spent), the serialised-document
index census (66 MB at 320,012 rows), and the store's connection settings (`19.0`, `100`, `3`). The
shared `bidb_test` database was not touched.

The audit's own output carries three LOW defects (`VAL-11-008`–`VAL-11-010`): a false namespace claim
(`VAL-11-*` is called unoccupied while two shipped tests carry `VAL-11-004` and `VAL-11-007`), the
`PERF-202` statement arithmetic, and contract drift between phase 99's template description, the
shared template and phase 11's "runtime evidence" rule. None changes a verdict.

## Scope

**Examined:** all 39 anchors and 9 disambiguators of `PERF-201`–`PERF-209`; the nine mapper-level
`selectin` relationships on `Dashboard` and the eager edges on `Layout`, `Filter`, `ProcessingConfig`,
`ProcessingLog` and `RegistrationRequest`; the five repositories the input names; the all-graphs route
loop, `DataService.get_bounded_aggregated_data` and its readability guard; `StorageManager`
`_bulk_upsert` / `_validate_single_aggregate`; `rq_worker_wrapper`, `core/task_queue`, the base Compose
file and the B07 overlay; `app.py::lifespan` and the temp-file sweep; the nginx template, the
Dockerfile command, `DatabaseSettings`/`DataSettings`; the frontend chart components; the phase-11
severity taxonomy; the fifteen sibling raw reports and the ten validated reports already written.

**Tools:** static reading with `read`/`grep`; `git ls-files`, `git log`, `git rev-parse`; read-only
`psql`/`docker exec` for `SHOW server_version`, `SHOW max_connections`,
`SHOW superuser_reserved_connections`; an inline SQLAlchemy probe on a scratch database
(`audit_val_11`, `alembic upgrade head` → `000000000006`) attaching `before_cursor_execute`,
counting `Session.identity_map` entities and using `tracemalloc`; `pg_relation_size` for the index
census. The scratch database was dropped; no row of `bidb_test` was read or written.

**Not verified:** the 160,000-row absolute peaks (`719.1 MB`, `549.2 MB`) were not re-run; the
input's wall-clock figures, its 30-poll total and its 240,000-row snapshot were not re-timed;
production data volume and real concurrent traffic were not exercised; browser rendering cost was not
observed; live RQ queue depth was not read; whether a production host applies the declared 1 GiB /
`cpus: '1.0'` limits is phase 10's question and was not observed here. No source, test, documentation,
`.kilo`/`.agents`/`.codex` file, or the raw findings report was modified.

## Distribution

| Severity | Audited | Confirmed in place | Confirmed with adjustment | Re-graded | Merged | Rejected | Not substantiated | Unsettled |
|---|---|---|---|---|---|---|---|---|
| CRITICAL | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 0 |
| HIGH | 1 | 0 | 1 (`PERF-202`) | 0 | 0 | 0 | 0 | 0 |
| MEDIUM | 5 | 4 | 1 (`PERF-203`) | 0 | 0 | 0 | 0 | 0 |
| LOW | 2 | 2 | 0 | 0 | 0 | 0 | 0 | 0 |
| **Total** | **9** | **7** | **2** | **0** | **0** | **0** | **0** | **0** |

After adjudication the actionable bands are unchanged: CRITICAL 1 (`PERF-201`), HIGH 1 (`PERF-202`),
MEDIUM 5 (`PERF-203`–`PERF-207`), LOW 2 (`PERF-208`, `PERF-209`). Validation-level findings are
counted separately in the `VAL-11-` section and are never interleaved with these bands.

## Findings

| ID | Audited band | Disposition | Final band | Anchor resolved |
|---|---|---|---|---|
| PERF-201 | CRITICAL | confirmed (reproduced) | CRITICAL | yes (14/14) |
| PERF-202 | HIGH | confirmed (statement arithmetic corrected) | HIGH | yes (4/4) |
| PERF-203 | MEDIUM | confirmed (ratio is seed-shape dependent) | MEDIUM | yes (3/3) |
| PERF-204 | MEDIUM | confirmed | MEDIUM | yes (3/3) |
| PERF-205 | MEDIUM | confirmed | MEDIUM | yes (3/3) |
| PERF-206 | MEDIUM | confirmed (reproduced) | MEDIUM | yes (3/3) |
| PERF-207 | MEDIUM | confirmed | MEDIUM | yes (3/3) |
| PERF-208 | LOW | confirmed | LOW | yes (4/4) |
| PERF-209 | LOW | confirmed | LOW | yes (2/2) |

### PERF-201 — [CRITICAL] — CONFIRMED (reproduced)

**Anchor:** all fourteen resolve: `LayoutRepository.{get_all,get,get_layouts_by_dashboard_ids}`,
`ProcessingConfigRepository.get`, `FilterRepository.{get,get_all}`,
`ProcessingLogRepository.{get_by_id,get_by_dashboard,get_filtered,get_latest_by_dashboard}`,
`RegistrationRequestRepository.get_all`, `Dashboard.aggregated_data`, `Layout.dashboards`,
`Filter.dashboards`. **Disambiguator:** `select(layout_model.Layout)` occurs inside `get_all`
(lines 45, 101, 270). **Checked:** ran (input); the mechanism was re-run here on a scratch database,
not at the input's 160,000-row volume.

**Re-derived:** `Dashboard` configures nine `lazy="selectin"` relationships
(`accesses`, `users`, `layout`, `graphs`, `aggregated_data`, `filters`, `processing_config`,
`processing_logs`, `filter_values`), and `aggregated_data` is reached both directly and through
`graphs` → `Graph.aggregated_data`. `Layout.dashboards`, `Filter.dashboards`,
`ProcessingConfig.dashboard`, `ProcessingLog.dashboard` and `RegistrationRequest.reviewer` are all
`lazy="selectin"` as well, and none of the five repositories applies a loader option: `get_all`,
`get`, `get_by_dashboard`, `get_filtered` and `get_by_id` issue a bare `select(Model)`, and the two
`selectinload(ProcessingLog.dashboard)` sites load the entity that carries the cascade. Among the
repositories, only `DashboardRepository`, `GraphRepository` and `UserRepository` import `raiseload` —
the partial remediation the input describes. The module's own comment in `managed_dashboard_guard.py` states
the consequence: loading the `Dashboard` entity "fires every `selectin` default … turning a read into
the cascade those tasks bounded". One `LayoutRepository.get_all` on the scratch shape returned
12 statements and left 4 `Dashboard`, 4 `Graph` and **400** `AggregatedData` objects in the identity
map; a `ProcessingConfigRepository.get` on one dashboard holding 11,429 aggregate rows returned
12 statements and a 52.2 MB `tracemalloc` peak — **4,789 B/row**, which at 160,000 rows is ~731 MB
against the input's 719.1 MB (4,494 B/row). The statement count is two lower than the input's "14"
because this seed granted no viewer access: adding one `dashboard_access` row reproduced 14 statements
for the same read, since `Dashboard.users` then loads a `User` whose own `lazy="selectin"` `dashboards`
edge adds the extra loads. The object count is the claim and it reproduces.

**Band:** CRITICAL retained under phase 11's rubric ("cost that exhausts a resource the whole system
depends on … so that one request can deny the service to every other caller"). The per-row cost is
measured, the request is reachable by any authenticated account, and four workers share the declared
1 GiB. It is not HIGH because the consequence is process termination for every caller.

**Limit:** the 160,000-row absolute allocation and the 549 MB filter figure were not re-run (host
memory); the per-row measurement corroborates them within 6%. Whether a production host actually
applies `memory: 1G` is phase 10's question, not this one's.

**Disposition:** confirmed; the fix (extend the `raiseload` helper to the five repositories and serve
`ProcessingLogRead.dashboard_name` from a scalar join) names existing targets and removes the
cascade. See Execution Validation for its ordering against `TXN-201`.

```text
scratch db (alembic upgrade head -> 000000000006), read-only probe
layout_repo.get_all(limit=100): layouts=1 statements=12
identity_map={'Layout':1,'Dashboard':4,'Graph':4,'AggregatedData':400}
processing_config_repo.get(d2): statements=12
identity_map={'ProcessingConfig':1,'Dashboard':1,'Graph':1,'Layout':1,'AggregatedData':11429}
tracemalloc_peak_mb=52.2 bytes_per_agg_row=4789
  -> 160000 rows x 4789 B = ~731 MB (input measured 719.1 MB at 160000)
```
*(supports: one metadata read materialises the whole aggregate table, at a per-row cost that reaches the container budget)*

### PERF-202 — [HIGH] — CONFIRMED (statement arithmetic corrected)

**Anchor:** `data.py::get_aggregated_data_endpoint`, `GraphRepository.get_by_dashboard_id`,
`DataService.get_bounded_aggregated_data`, `AggregatedDataRepository.get_by_graph_id_limited` all
resolve. **Disambiguator:** `remaining_budget` occurs in the loop. **Checked:** ran (input); the
loop was re-run here.

**Re-derived:** the all-graphs branch fetches the graph list with no `limit` (the repository accepts
one; the caller does not pass it) and the `for` loop has no `break`: `remaining_budget` shrinks by
`returned_rows` but the next iteration still calls the service with
`min(caps.max_rows_per_graph, remaining_budget)`. `get_bounded_aggregated_data` always issues a
bounded row read **and** a separate `count_by_graph_id`, and it first issues
`guard.readable` → `read_dashboard_config`, a scalar `SELECT dashboards.config` **per graph**. The
executing path therefore costs **three** statements per chart, not two: a graph list of 25 measured
75 statements in the loop plus one for the list. With `max_rows=0` the service still issued two
statements and returned the true count (`100`), which is the "no exit at a spent budget" defect
exactly as filed. `POST /api/v1/graphs` applies no chart-count ceiling (`max_graph*` has no match in
`src/`).

**Adjustment recorded:** the input's `Repro` step 3 says "the route adds
`count_dashboard_aggregated_data` and the readability guard, so the live figure is two statements
higher". That is wrong twice: `count_dashboard_aggregated_data` belongs to the **single-graph**
branch (`data.py` lines 297–299, before its `return`), and the readability guard is paid per chart,
not once. The live all-graphs figure is `1 + 3N`, not `2 + 2N`. The defect, the cause and the band are
unaffected — the input understates the cost it reports.

**Band:** HIGH retained: the cost is real now, linear in a quantity the data controls, on a path that
is on, and the graph count is unbounded by any declared ceiling. It is not CRITICAL because the row
budget still bounds the payload and one request does not exhaust the pool by itself.

**Disposition:** confirmed; the fix (`break` at a spent budget, `COUNT(*) OVER ()`, a declared chart
ceiling) is executable. The `break` changes the response shape — see Execution Validation.

```text
25 graphs on one dashboard, route-loop shape (readable + limited read + count):
graphs=25 loop_statements=75 rows_returned=340 elapsed_ms=78.1   (+1 graph-list statement)
max_rows=0: rows=0 count=100 statements_with_max_rows_0=2
```
*(supports: three statements per chart, no break, and a full count still issued at a spent budget)*

### PERF-203 — [MEDIUM] — CONFIRMED (ratio is seed-shape dependent)

**Anchor:** `AggregatedData.__table_args__`, `StorageManager._bulk_upsert`,
`StorageManager._validate_single_aggregate` all resolve. **Disambiguator:**
`uq_aggregated_data_dashboard_graph_dims` occurs in `__table_args__` (line 66) and in the database.
**Checked:** ran (input); the census was re-run here at 320,012 rows.

**Re-derived:** `__table_args__` declares a unique index on
`(dashboard_id, graph_id, text("dims::text"))`; `_bulk_upsert` delegates to `_write_set_based`, which
conflicts on the same expression; `_validate_single_aggregate` checks only `isinstance(dims, dict)`
and `isinstance(metrics, dict)` — no key count, key length or value length bound, unlike the read-side
filter bounds (`MAX_FILTER_KEYS`/`_KEY_LENGTH`/`_VALUE_LENGTH`/`_PAYLOAD_BYTES`). An independent census
on 320,012 rows with five dimension keys measured `aggregated_data` 89 MB and the unique index 66 MB
(74.4%), against the input's 74 MB / 65 MB / 86.9%.

**Adjustment recorded:** the index's absolute size reproduces (66 MB vs 65 MB; ~213 B/row in both),
but the "87%" is a ratio whose denominator is heap row width: the input's seed carried ~95 B of
`dims` and ~75 B of `metrics` inline, this census ~112 B and ~100 B. At the input's own stated shape
the ratio is ~87%; with wider metrics it is ~74%. The defect — a second full copy of the serialised
dimension document in a b-tree key, with no width bound at the write boundary — is confirmed either
way, and no band depends on the percentage.

**Band:** MEDIUM retained ("a cost demonstrated but conditional on volume … where the design is
unbounded rather than the present value being large"). Not HIGH: it multiplies no statement work and
is not reached by one request. Not LOW: 66 MB of index for 89 MB of heap is not a rounding error.

**Disposition:** confirmed; the fix (bound the document at `_validate_single_aggregate` and/or a
fixed-width digest conflict target) is executable but is migration DDL owned by phase 14. A digest
column needs a backfill of existing rows; see Execution Validation.

```text
320,012 rows, five dimension keys, ANALYZE
aggregated_data                             | 89 MB
uq_aggregated_data_dashboard_graph_dims     | 66 MB   (74.4% of heap)
idx_aggregated_data_dims_gin                | 8624 kB
aggregated_data_pkey                        | 7040 kB
avg dims inline=112 B, dims::text=107 B, metrics=100 B
```
*(supports: the serialised-document unique index approaches the heap in size and is rewritten per row)*

### PERF-204 — [MEDIUM] — CONFIRMED

**Anchor:** `rq_worker_wrapper.py::start_rq_worker`,
`core/task_queue.py::enqueue_job`, `docker/docker-compose.yml::"  rq-worker:"` all resolve.
**Disambiguator:** `worker = rq.Worker([queue])` occurs in the wrapper (line 264). **Checked:** static.

**Re-derived:** the wrapper constructs `rq.Worker([queue])` and calls the bare `worker.work()`; the
Compose `rq-worker` service declares no `deploy.replicas` and no `scale:` (search exit 1 for both
tokens across the base and override files; no `deploy:` block declares a replica count), so exactly
one job executes at a time. `enqueue_job` calls `queue.enqueue` unconditionally and reads no depth.
`ManagedBatchSettings.job_timeout_seconds` defaults to `900` and `managed_delivery_timeout` adds the
60 s `MANAGED_DELIVERY_GRACE_SECONDS`; the B07 overlay sets `2400` on both roles, with RQ `2460` and
the monitor `2520`. `docs/07-frontend/upload-ui.md` records the client hint as managed deadline
`+ 300 s` (**2700 s** under B07) and a 300-read observation cap, while the legacy
`useProcessingStatus` hook returns `2000` from its `refetchInterval` until a terminal status and has
no read cap. Two queued B07 jobs therefore delay a third accepted upload by ~80 minutes of wall time
while the client keeps polling at PERF-201's cost.

**Band:** MEDIUM retained — "a wait whose length nothing bounds" is named in the rubric. Not HIGH: no
single request multiplies statement work and no row is materialised while the job waits.

**Limit:** live queue depth and the 80-minute figure were not observed; both are arithmetic from
`job_timeout_seconds` and the overlay, plus the static single-consumer path.

**Disposition:** confirmed; the fix adds a declared depth bound and reuses the health surface. It
must be ordered against admission (see Execution Validation) because the `QUEUED` row is committed
before the enqueue.

### PERF-205 — [MEDIUM] — CONFIRMED

**Anchor:** `data_worker.py::start_stale_processing_cleanup_task`,
`file_cleanup.py::cleanup_stale_temp_files`, `file_cleanup.py::_sweep_directory` all resolve.
**Disambiguator:** `files = cleanup_stale_temp_files()` occurs at line 1761, inside the `async def`.
**Checked:** static.

**Re-derived:** `app.py::lifespan` creates the reconciler with `asyncio.create_task(...)` on the
application loop of every uvicorn worker (line 160), so its tick runs on the request-serving loop.
The tick awaits two async database sweeps and the managed reconciler, then calls
`files = cleanup_stale_temp_files()` with no await boundary. That function and `_sweep_directory`
contain no `async` and no `to_thread`: `Path.iterdir()`, `glob("*.csv*")`, one `stat()` and possibly
one `unlink()` per candidate are inline blocking syscalls. Every other unlink on the same module's
paths is offloaded (`await asyncio.to_thread(file_path.unlink)` at lines 1025, 1046, 1147, 1176), so
this is the omission the input names. The lease docstring confirms the fail-open direction: with
Redis unreachable every replica sweeps.

**Band:** MEDIUM retained ("a cost demonstrated but conditional on volume … where the design is
unbounded"). Not HIGH: a tick is bounded by the 24-hour file population and fires every 300 s. Not
LOW: for the sweep's duration every request on that worker is stalled, and on a network-backed
volume each call is far more expensive.

**Limit:** the stall was not observed; the blocking path is a static proof of the executing code.

**Disposition:** confirmed; `await asyncio.to_thread(cleanup_stale_temp_files)` matches the
neighbouring call sites and is executable as one line. `TXN-205` (phase 03) shares this anchor with a
different subject (lease renewal mid-tick), not the same defect.

### PERF-206 — [MEDIUM] — CONFIRMED (reproduced)

**Anchor:** `docker/docker-compose.yml::"POSTGRES_DB: bidb"` (line 22),
`docs/06-backend/architecture.md::"Store Connection Ceiling"` (heading at line 539) and
`src/mkobi/config.py::DatabaseSettings.pool_size` (field in `DatabaseSettings`, class at line 373)
all resolve. **Disambiguator:** `POSTGRES_DB` occurs once, on the `db` service. **Checked:** ran
(input); the store settings were re-read here from the running test stack.

**Re-derived:** the shipped stack answers `SHOW server_version` → `19.0 (Debian)`,
`SHOW max_connections` → `100`, `SHOW superuser_reserved_connections` → `3` — exactly the input's
figures. A repository-wide `rg -n "max_connections" docker/` returns no match: the store side is
declared nowhere. The serving side is configured: `DATABASE__POOL_SIZE: 10` and
`DATABASE__MAX_OVERFLOW: 20` on both `app` (lines 162–163) and `rq-worker` (lines 348–349), and the
image command is `--workers 4` (`docker/Dockerfile` line 254). The documentation states the
arithmetic (`4 × (10 + 20) = 120`, plus `4 × 1` starter connections at their sequential high-water
mark, plus one work horse = **125 reachable**; `210` unconstrained) and assigns the store-side
declaration to the deployment phase. `docs/06-backend/architecture.md` line 550 states the same
absence in prose.

**Band:** MEDIUM retained — the rubric's "conditional on volume or on a configuration not yet in
effect, where the design is unbounded". It is not HIGH because nothing demonstrates the refusal
under the shipped load, and not LOW because the reachable figure already exceeds the shipped default
by 28 connections (97 usable for application roles).

**Limit:** no burst was run and no pool saturation was observed; `125` is the documented arithmetic
ceiling, confirmed from the configured values, not a measured connection count.

**Disposition:** confirmed; declaring `max_connections` (and `superuser_reserved_connections`) on the
`db` service is a phase 10 Compose change, and phase 10's report files no such finding. Raising the
ceiling also consumes server memory per backend; see Advisory Recommendations.

```text
docker exec <test-db> psql -U postgres -tAc "SHOW server_version; SHOW max_connections; SHOW superuser_reserved_connections;"
19.0 (Debian 19.0-2.pgdg12+1)
100
3

rg -n "max_connections" docker/                     -> no match
docker/docker-compose.yml:162/163, 348/349         -> POOL_SIZE 10 / MAX_OVERFLOW 20
docker/Dockerfile:254                              -> --workers 4
```
*(supports: the store ceiling is undeclared at 100 while the serving tier can reach 125)*

### PERF-207 — [MEDIUM] — CONFIRMED

**Anchor:** `TableChart.tsx::TableChart`, `ChartRenderer.tsx::ChartRenderer`,
`UnmanagedDashboardView.tsx::UnmanagedDashboardView` all resolve. **Disambiguator:**
`displayColumns` occurs in `TableChart` (line 31). **Checked:** static.

**Re-derived:** `TableChart` derives `displayColumns` from the row set
(`data.columns || Object.keys(data.rows[0] || {})`) and renders `data.rows.map(...)` ×
`displayColumns.map(...)` with no windowing and no cap below the server's `max_rows_per_graph`
(`2,000`): 2,000 rows × 6 columns is ~12,000 `<td>` per render. `ChartRenderer` is a plain exported
function (line 148) with no `memo` and no `useMemo`; it calls `convertToPlotlyData(graph)` on every
render. `rg -n "React.memo|memo\(" frontend/src/features/dashboards/ui` returns no match.
`UnmanagedDashboardView` maps `aggregatedData.graphs` (line 286) and renders
`<ChartRenderer graph={graph} />` (line 315) without a stabilised prop, so every parent render
re-derives every chart and rebuilds every table's DOM.

**Band:** MEDIUM retained ("materialisation a request pays for without needing it"). Not HIGH: only
the rendering process is affected. Not LOW: a 25-chart page re-derives 25 × O(2,000) points on every
filter interaction.

**Limit:** no browser was driven and no render time was measured; the cost is a static consequence of
the component tree.

**Disposition:** confirmed; `React.memo` on `ChartRenderer` plus a declared render cap in `TableChart`
(keeping the response's `returned_rows`/`total_rows` visible) is executable. The concern is inside
phase 11's remit because phase 13's own scope paragraph defers "measurable latency" to phase 11; no
sibling report files it.

### PERF-208 — [LOW] — CONFIRMED

**Anchor:** `config.py::DataSettings`, `docs/06-backend/configuration.md::"3,402 B/row"`,
`docs/02-dashboards/dashboards-api.md::"3,402 B/row"`,
`tests/test_aggregate_row_caps.py::"3,402 B/row"` all resolve. **Disambiguator:** the string occurs
seven times across four files. **Checked:** static.

**Re-derived:** `DataSettings`' docstring derives `20,000 × 3,402 B/row ≈ 68 MB`, and qualifies the
same sentence with "the 1,277 B/row floor after removing the eager ORM cascade is the raw JSONB
payload". The bounded read that consumes the cap is
`AggregatedDataRepository._response_columns_only()`, which applies `load_only(...)` to
`id/dashboard_id/graph_id/dims/metrics` and de-emphasises both relationships — i.e. it is the
post-cascade path, so the figure the budget is derived from is the pre-remediation one. At the
docstring's own floor, 20,000 rows is ~25.5 MB, not 68 MB. The same pre-remediation number is
restated in `docs/06-backend/configuration.md` (lines 105–106),
`docs/02-dashboards/dashboards-api.md` (lines 656, 668) and the test module's docstring (line 3), and
nothing measures the bounded read. No declared latency or throughput objective exists anywhere in the
tree (block 1's absence, filed as part of this finding).

**Band:** LOW retained ("a description … that no longer prices the behaviour beside it"). Not MEDIUM:
no cost is incurred wrongly — the cap is merely more conservative than its own derivation claims.

**Disposition:** confirmed; re-deriving the constant and correcting the three documents plus the test
docstring is executable. The code is not wrong in behaviour; the load-bearing correction is the
documentation and the derivation.

```text
src/mkobi/config.py:1338,1343
docs/06-backend/configuration.md:105,106
docs/02-dashboards/dashboards-api.md:656,668
tests/test_aggregate_row_caps.py:3
all restate "3,402 B/row"; 20000 x 3402 = 68 MB; 20000 x 1277 = 25.5 MB
```
*(supports: the cap's published derivation prices a read path the code no longer takes)*

### PERF-209 — [LOW] — CONFIRMED

**Anchor:** `docker/nginx/nginx.conf.template::"log_format mkobi_redacted"` (line 21) and
`docs/06-backend/architecture.md::"Worker Topology and Throughput Ceiling"` (heading at line 570)
both resolve. **Disambiguator:** `mkobi_redacted` occurs in the `log_format` and its `access_log`.
**Checked:** static.

**Re-derived:** the shipped edge format records `$remote_addr`, `$remote_user`, `$time_local`,
`$request_method $uri $server_protocol`, `$status`, `$body_bytes_sent`, `$http_referer` and
`$http_user_agent` — neither `$request_time` nor `$upstream_response_time`. A search for any load
generator (`locust|vegeta|jmeter|wrk2|k6`) across `pyproject.toml`, `Makefile.ps1`, `.github` and
`docker` returns no match; `rg -n "perf_counter|duration_ms" src/mkobi/api src/mkobi/services`
returns nothing; the application's middleware stack is CORS, GZip and security headers only. The
architecture document states "There is **no measured throughput number**" and that the queue-depth
alert "**reads zero** because no component emits the metric". Every production request shape priced
in this phase's blocks is therefore un-reached by any shipped instrument.

**Band:** LOW retained ("a discipline whose declared scope is wider than its coverage"). Not MEDIUM:
no current behaviour is mis-sized by it; the effect is that no future sizing can be evidence-based.

**Disposition:** confirmed; adding `$request_time`/`$upstream_response_time`, an application duration
field and a production-shaped load profile is executable. The edge format is also touched by phase
04's legacy-temp-password finding and by phase 10's edge surface; one owner must land the format
change (see Cross-Finding Analysis). The metrics *exporter* is `OPS-025`, not this finding.

## Validation-Level Findings

### VAL-11-008 — [LOW] The namespace appendix declares `VAL-11-*` unoccupied and omits two in-source markers

**Observation:** `Appendix C` of the raw report ends "`VAL-11-*` is left unoccupied." Two shipped
tests carry that prefix: `tests/test_filter_payload_bounds.py` line 1 is
`"""PRF-5 / VAL-11-004: ..."""` and `tests/test_collection_route_bounds.py` line 1 is
`"""PRF-6 / VAL-11-007: ..."""`. The same appendix also omits the `PERF-` markers that exist in the
tree: `tests/test_aggregate_row_caps.py` line 1 (`PERF-001`) and
`tests/test_storage_set_based_write.py` line 3 (`PERF-003`). The claim that is right — no
`PERF-201`–`PERF-209` identifier collides with `PERF-001`–`PERF-010` or the removed
`PERF-101`–`PERF-108` — is not affected, and the `PERF-` provenance note it does carry reproduces
(`PERF-004`/`PERF-009` in the plan corpus; `f517577c` removed the prior 711-line report).

**Band:** LOW — a phase note that cannot be reproduced against the working tree, with no remediation
consequence today. The consequence if repeated is real: a future phase-11 validation following the
appendix could mint `VAL-11-001` and collide with the shipped `004`/`007`.

**Disposition:** recorded, not repaired. **Ruling this phase owes:** the low `VAL-11-` range is
already in use by load-bearing provenance (markers that pin two validation findings to shipped
tests), so this pass mints from `VAL-11-008`, above the highest in-tree marker, and the markers are
retained rather than retired. The `PERF-` low range is spent and `PERF-201`–`209` correctly continues
it (the same ruling phase 08's validated report records), so the audited namespace is the declared one
and no second namespace is created.

```text
tests/test_filter_payload_bounds.py:1:"""PRF-5 / VAL-11-004: the ``filters`` query payload is bounded and validated.
tests/test_collection_route_bounds.py:1:"""PRF-6 / VAL-11-007: every collection-returning GET is bounded.
tests/test_aggregate_row_caps.py:1:"""PERF-001: the aggregate read is bounded and truncation is visible.
tests/test_storage_set_based_write.py:3:PERF-003 (HIGH): ``StorageManager`` chunked its writes, so an N-row save issued
.ai/audit/11-performance/findings.md:427:its `PERF-105`'s synchronous sweep is `PERF-205`. `VAL-11-*` is left unoccupied.
```
*(supports: the `VAL-11-` claim is false and the `PERF-` markers are unrecorded)*

### VAL-11-009 — [LOW] `PERF-202`'s supporting statement arithmetic does not reproduce

**Observation:** the input states "two statements per chart" and that the live figure is "two
statements higher". The executing path issues **three** statements per chart: `guard.readable`
(a scalar `SELECT dashboards.config`, one per graph), the bounded row read and the count. At 25 charts
the loop issued 75 statements plus one graph-list statement. `count_dashboard_aggregated_data` is on
the single-graph branch, not the all-graphs branch, so it adds nothing to this loop. The finding's
defect, cause, fix and HIGH band do not depend on the number, and the correction makes the cost
larger, not smaller.

**Band:** LOW — a supporting figure that does not reproduce, with no remediation consequence; the
primary finding survives.

**Disposition:** recorded, not repaired; the correction lives in the `PERF-202` adjudication above.
Any bound or regression test written from this finding must budget `1 + 3N`, not `2 + 2N`.

### VAL-11-010 — [LOW] The audit contract's template description, the template, and phase 11's evidence rule disagree

**Observation:** phase 99 block 8 names "its six front-matter fields" and a rule that "the zone be the
block title quoted verbatim"; the resolving template
(`.codex/templates/audit-findings.md`) carries seven front-matter fields and **no** `Zone` field, so
the zone rule is unrealisable against it and no finding can be faulted for omitting a field the
template does not mandate. Separately, phase 11's `Report Output` requires "runtime evidence" for
every finding, while its `Audit Blocks` accept "a static proof that a stated bound does not hold" and
state that a measurement that could not be taken is a limit on the report, never a finding. Five
findings (`PERF-204`, `PERF-205`, `PERF-207`, `PERF-208`, `PERF-209`) rest on that allowance and
declare `Checked: static`; the report is consistent with the blocks and the appendix, not with the
one-line output rule. The template path in phase 99's output contract (`.ai/audit/templates/…`) also
does not resolve in this checkpoint; that is already recorded as `VAL-10-101` and is not re-filed. The
shared template's phase-99 comment points at `.agents/skills/99-validate/references/workflow.md`, which
is absent here; this run used the approved legacy `.kilo/commands/audit/phases/99-audit-validate.md`
as the authoritative procedure.

**Band:** LOW — shared-artefact and contract drift with no consequence for any verdict here. The
consequence if uncorrected is that a future run may read the "runtime evidence" line as a bar and
suppress exactly the static-proof findings this phase is built to accept.

**Disposition:** recorded, not repaired. A follow-up must reconcile the phase-99 prose with the
template and settle which evidence rule governs. Neither the template nor any phase file is edited
from this run.

## Rejected and Merged Findings

**Rejected:** none. **Merged:** none. No two audited findings share a root cause. `PERF-201` and
`PERF-202` both touch the aggregate read but are different mechanisms (mapper cascade vs per-chart
statements); `PERF-203` is the storage shape; `PERF-204` is an unbounded wait; `PERF-205` is a
blocking call on the loop; `PERF-206` is the connection ceiling; `PERF-207` is client materialisation;
`PERF-208` and `PERF-209` are documentation/instrument disciplines. The seam check found zero
findings outside the input's declared scope paragraph: all nine fall inside the request-path,
storage-shape, queue, connection-ceiling, renderer or instrument surfaces that paragraph names.

## Cross-Finding Analysis

- **Namespace ruling (block 7).** Phase 11 declares `PERF-` in its own `Report Output`; the raw report
  mints `PERF-201`–`PERF-209`. The low range is spent and continues correctly: `PERF-001` and
  `PERF-003` are in shipped tests, `PERF-004`/`PERF-009` are cited by the plan corpus, and
  `PERF-101`–`PERF-108` were minted by the pass whose 711-line report `f517577c` removed. No other
  phase report uses a `PERF-` identifier; the compound form is the front-matter phase value `11`
  paired with `PERF`; the template enumerates no prefixes. **Ruling:** the run reuses the declared
  namespace and mints no second one. The `PERF-001`/`PERF-003` markers are load-bearing provenance
  (they pin the aggregate-read bound and the set-based write tests to prior findings) and are retained,
  not retired. The `VAL-11-` claim is the separate defect `VAL-11-008`; this pass mints `VAL-11-008`+
  so the shipped `004`/`007` are not reused.
- **Cross-phase ownership (block 6).** Compared against the fifteen raw sibling reports and the ten
  validated reports. `PERF-206`'s Compose declaration is phase 10's edit and phase 10 files no
  `max_connections` finding — a cross-reference, not a duplicate. `PERF-203`'s migration DDL is phase
  14's; phase 14's `MIG-002` is the dims *backfill chain*, not the index cost — adjacent, distinct.
  `PERF-204`'s single replica is a phase 01 ruling (`DP-11-D`) and phase 01's `TOPO-203` is the lost-job
  defect, not the wait — adjacent, distinct. `PERF-201` and phase 03's `TXN-201` share the mapper
  default but have different sites (the user deletion guard vs the layout/filter/config/log/registration
  reads) and different consequences (lock hold vs read amplification); they are one remediation family
  and should be verified together, but they are not one finding. `PERF-205` and `TXN-205` share an
  anchor and nothing else. `PERF-209` and `OPS-025` are the latency instrument/load profile against the
  metrics exporter; `PERF-209` and phase 04's legacy-temp-password finding both edit the same
  `log_format`, which phase 10's edge surface owns — one owner must land that format change. No two
  phases reach opposite conclusions about one subject.
- **Shared angles (block 11).** Phase 99 defines both angles; phases 09, 10 and 02 bind the
  vacuous-control angle by name. Phase 11 binds neither by name and claims neither: it *applies* the
  angle (the `_validate_single_aggregate` type-only check in `PERF-203`, the zero-reading queue-depth
  alert in `PERF-204`/`PERF-209`) without declaring ownership, which is not the "bound by a phase that
  does not bind it" defect. Phase 05's "unit of atomicity" block is adjacent to the cross-resource
  angle but does not name it. No angle is cited with no definition anywhere in the set.
- **Template conformance (block 8).** All seven front-matter fields are present and honest (`phase`
  `11`, `id_prefix` `PERF`, `report_status` `draft`, `code_ref` matches HEAD, `severity_taxonomy`
  resolves to the phase-11 file). All nine findings carry the eleven per-finding fields (`Anchor`,
  `Disambiguator`, `Checked`, `Why this band`, `Problem`, `Repro`, `Impact`, `Root cause`, `Fix`,
  `Verify`, `Related`); `Repro` is present on every `static` finding (permitted) and every `ran`
  finding carries its fence. Anchor rule met: `path::Symbol` or `path::"exact token"`, no locator
  carries a line number, 39/39 resolve. The empty-state string is not applicable. Required sections
  (Summary, Scope, Findings, Fix Order, Appendices) are present; the count table and the cross-finding
  analysis live in Summary and Fix Order because the template has no separate Distribution section.
- **Grade against the rubric (block 3).** All nine bands reproduce against phase 11's taxonomy; no
  re-grade is applied. `PERF-201` CRITICAL ("one request can deny the service to every other caller"),
  `PERF-202` HIGH ("one input able to multiply a statement's work without bound"), the five MEDIUMs
  match "conditional on volume or a configuration not yet in effect … materialisation … a wait whose
  length nothing bounds", and the two LOWs match "a description that no longer prices the behaviour"
  and "a discipline whose declared scope is wider than its coverage". No band is empty.
- **Input rests on its declared blocks (block 9).** Every finding maps to a named block: `PERF-201`
  (4), `PERF-202` (3, 4, 9), `PERF-203` (5), `PERF-204` (9), `PERF-205` (6, 7), `PERF-206` (9),
  `PERF-207` (4), `PERF-208` (1, 5), `PERF-209` (2). One finding's subject is not named by any block:
  `PERF-207`'s client-DOM cost (block 4 speaks of per-page-view payload and element counts, not the
  renderer). It is corroborated here and is not excluded by the phase's scope paragraph, but a future
  revision of the phase file should name the renderer.

## Fix Order and Roadmap

The input's order is executable. Four corrections must be attached.

- **Dependencies:** `PERF-203` after the next migration window (phase 14 owns the DDL); `PERF-206` in
  a maintenance window because it recreates `db`; `PERF-204` before the admission change it needs (see
  Correction 2). `PERF-201` and `PERF-202` are independent of each other and of the rest. The input's
  "`PERF-209` should land first" is a preference, not a dependency: the costs it would observe are
  already established by probe here, so it blocks no remediation.
- **Correction 1 — `PERF-202` changes the response shape.** `break`ing at a spent budget removes the
  remaining `GraphDataResponse` entries; `UnmanagedDashboardView` maps `aggregatedData.graphs`
  one-for-one, so the page silently loses charts, and no per-graph `rows_truncated` exists for the
  omitted ones. The declared chart-count ceiling in the same fix is the mechanism that makes the
  truncation visible beside `rows_truncated`; the two must land together, or the loop must emit a
  zero-row entry with a cheap count for each remaining chart.
- **Correction 2 — `PERF-204` is ordered against admission, not only against the queue.** The `QUEUED`
  row is committed before the file move and the enqueue (phase 01's `TOPO-203`). Refusing in
  `enqueue_job` after that commit leaves exactly the stuck row `TOPO-203` describes. The depth check
  belongs before the admission commit, or the refusal must move the row to a terminal state.
- **Correction 3 — `PERF-203`'s digest option is a data migration.** A generated `md5`/`sha256` column
  with a unique index requires a backfill of every retained row inside the same revision (or a
  two-step expand/contract), and `migration-check` must stay clean. The width bound in
  `_validate_single_aggregate` can land first and is not a migration.
- **Correction 4 — `PERF-201` and phase 03's `TXN-201` are one verification, not one finding.** The
  remaining `UserRepository` sites (`get_all`, `get_admins_for_update`, `delete`) load the same mapper
  cascade. Dispatching `PERF-201`'s five repositories without them leaves the family half-fixed and
  pays for a second acceptance run; the two work items should be sequenced together while their
  findings stay separate.
- **Merge candidates:** `PERF-201`'s five repositories share one root cause and can land as one
  commit. No other two findings may be merged: `PERF-201` and `PERF-202` touch one read path but not
  one cause.
- **Conflicting evidence:** none. `PERF-202`'s and `PERF-203`'s corrections make their costs larger or
  shape-dependent, never contradictory.
- **Cross-phase conflicts:** none. The ownership notes in Cross-Finding Analysis are cross-references.

## Rollout Safety

| Finding | What the fix disturbs | What must stay green |
|---|---|---|
| PERF-201 | Loader options on five repositories; `ProcessingLogRead.dashboard_name` moves to a scalar join | `tests/test_aggregated_read_path.py`; layout, filter, processing-config and log API/service suites; every test that touches a relationship the DTOs do not read will now raise |
| PERF-202 | The aggregate read's statement shape and the per-graph entries of one response | `tests/test_aggregate_row_caps.py`; the dashboards API suite; the truncation contract (`DP-11-B`) |
| PERF-203 | A migration (width bound, or a digest column plus backfill) | `migration-check`; `tests/test_storage_set_based_write.py`; the upsert conflict target |
| PERF-204 | The admission response and a new depth read | The upload admission tests; the retryable contract the client reads; `TOPO-203`'s row lifecycle |
| PERF-205 | One offloaded call; the reconciler's tick timing | The reconciler status counters and `TXN-205`'s lease tests |
| PERF-206 | `db` recreation; a new server setting; every connection on the old ceiling | The health probe (`SELECT 1`) under the new ceiling; the configuration-tier tests; phase 10's Compose contract |
| PERF-207 | Rendering only: a memo boundary and a render cap | `TableChart.test.tsx`; `ChartRenderer.test.tsx`; the visible `returned_rows`/`total_rows` text |
| PERF-208 | Configuration docstring, three documents, one test docstring | The cap values themselves (`2000`/`20000`) and their boundary tests |
| PERF-209 | The edge `log_format`, the application log, a new load profile | `tests/test_nginx_edge_listener.py`; phase 04's redaction requirement on the same format |

## Execution Validation

All nine fixes name a target that exists, and all nine `Verify:` values name a test that does not yet
exist (searched: no `test_layout_list_does_not_load_aggregated_data`,
`test_all_graphs_branch_statement_count_is_bounded`,
`test_dims_width_is_bounded_at_the_write_boundary`,
`test_enqueue_refuses_when_queue_depth_exceeds_bound`,
`test_stale_temp_sweep_runs_off_the_event_loop`,
`test_compose_declares_max_connections_above_the_pool_ceiling`,
`test_table_chart_caps_rendered_rows`, `test_bounded_read_stays_within_data_settings_budget`,
`test_edge_access_log_records_request_time`). Readiness is qualified per finding.

- **Ready now as scoped:** `PERF-205` (one-line offload at the exact call site), `PERF-208` (config
  plus three documents plus one test docstring), `PERF-207` (memo boundary plus a declared row cap),
  and `PERF-201`'s five-repository change (the helper it extends exists as
  `DashboardRepository._metadata_only`; the five repositories and the `dashboard_name` join are
  named).
- **Needs one decision first:** `PERF-202` — response shape at a spent budget (Correction 1);
  `PERF-203` — width bound now versus a digest column plus backfill (Correction 3, phase 14 dispatch);
  `PERF-204` — where the depth check sits relative to the admission commit (Correction 2);
  `PERF-206` — the declared ceiling value and the phase 10 ownership of the Compose edit;
  `PERF-209` — the edge format's single owner with phases 04 and 10.
- **Not ready to dispatch in isolation:** `PERF-201` without `TXN-201`'s remaining `UserRepository`
  sites (Correction 4) — the fix is correct but partial for the family.

## Warnings

- `PERF-201`'s CRITICAL band rests on the declared `memory: 1G` / `--workers 4` posture. Whether a
  production host applies those limits is phase 10's question and was not observed; the same request
  still allocates ~719 MB in one worker, so the band does not change, only the failure mode does.
- `PERF-202`'s live cost is **three** statements per chart plus one for the list (`1 + 3N`), not the
  input's `2 + 2N`. Do not size a chart ceiling or a statement regression test from the smaller figure.
- `PERF-203`'s "87%" is a ratio against heap width. The index's absolute cost reproduces (66 MB at
  320,012 rows); with wider metrics rows the ratio falls to ~74%. Quote the index size, not the
  percentage, in capacity notes.
- `PERF-204`'s ~80-minute wait is the B07 overlay's `2400 s`; the tracked default is `900 s` (~30
  minutes for a third job). The unbounded-wait defect is independent of which value is deployed.
- `PERF-206`'s `125` is an arithmetic ceiling, not an observed connection count, and raising
  `max_connections` consumes server memory per backend. Do not set it from the arithmetic alone
  without a measured pool census.
- `PERF-207` was not measured in a browser; the cost is a static consequence of the component tree.
- `PERF-208` states that no published per-row figure is anchored to a current measurement. Treat both
  the `3,402` and the `1,277` as unverified in any capacity decision.
- `PERF-209`'s `log_format` is also the subject of phase 04's legacy-temp-password finding and phase
  10's edge surface; landing three edits to one block without one owner will produce a merge conflict
  in a security-relevant line.
- The phase-11 output rule requiring "runtime evidence" for every finding contradicts its own blocks'
  allowance of static proof (`VAL-11-010`); five findings are correctly static.

## Required Fixes

No audited finding requires correction before remediation: all nine are confirmed and none is
rejected, merged or re-graded. The only defects are audit-output defects and are recorded, not
repaired: `VAL-11-008` (the `VAL-11-`/`PERF-` marker record in `Appendix C`), `VAL-11-009` (`PERF-202`'s
statement arithmetic) and `VAL-11-010` (contract drift). The raw findings report is not edited. If it
is reused as evidence, correct its namespace appendix and its per-chart statement count.

## Advisory Recommendations

- Dispatch `PERF-201` with phase 03's remaining `UserRepository` sites as one verification run; the
  mapper default is the same root cause and a half-fixed family invites a second regression.
- Declare the chart-count ceiling in `DataSettings` rather than as a route literal, so `POST /graphs`
  and the all-graphs read compare one value — the pattern `DATA__MAX_ROWS_*` already establishes.
- Add the statement-count regression with the readability read included, so a future refactor that
  re-introduces a per-chart query fails the test.
- Place `PERF-204`'s depth check before the admission commit, or make the refusal terminal for the
  `QUEUED` row; a refusal that strands the row is worse than the wait.
- Size `max_connections` from a measured pool census (and the starter engine's high-water mark), not
  only from `4 × (pool_size + max_overflow)`.
- Make the load profile in `PERF-209` reach the three shapes the probe priced: the layouts list, the
  upload-status poll and the all-graphs read, at production-shaped data.

## Appendices

### Appendix A — Reproductions performed by this validation

```text
1. Scratch database (never bidb_test):
   CREATE DATABASE audit_val_11;  DATABASE_URL=postgresql+asyncpg://.../audit_val_11; ENV=test
   uv run alembic upgrade head  -> 000000000006
   before: bidb_test counts (dashboards|layouts|aggregated_data|graphs) = 0|0|0|0
   after:  audit_val_11 dropped with FORCE; bidb_test untouched

2. PERF-201 metadata cascade (1 layout, 4 dashboards, 4 graphs, 400 aggregate rows):
   layout_repo.get_all(limit=100) -> layouts=1 statements=12
   identity_map={'Layout':1,'Dashboard':4,'Graph':4,'AggregatedData':400}
   same read with one dashboard_access row -> statements=14 (User.dashboards joins the cascade)
   processing_config_repo.get(d2) -> statements=12
   identity_map={'ProcessingConfig':1,'Dashboard':1,'Graph':1,'Layout':1,'AggregatedData':11429}
   tracemalloc_peak_mb=52.2  bytes_per_agg_row=4789  -> 160000 rows ~= 731 MB (input 719.1 MB)

3. PERF-202 route-loop shape (25 graphs, then a spent budget):
   graphs=25 loop_statements=75 rows_returned=340 elapsed_ms=78.1   (+1 graph-list statement)
   max_rows=0: rows=0 count=100 statements_with_max_rows_0=2

4. PERF-203 index census (320,012 rows, 5 dimension keys, ANALYZE):
   aggregated_data 89 MB | uq_aggregated_data_dashboard_graph_dims 66 MB (74.4%)
   idx_aggregated_data_dims_gin 8624 kB | pkey 7040 kB
   avg dims inline=112 B, dims::text=107 B, metrics=100 B

5. PERF-206 store settings (running test stack):
   SHOW server_version / max_connections / superuser_reserved_connections -> 19.0 / 100 / 3
   rg -n "max_connections" docker/ -> no match
   rg -n "replicas|scale:" docker/docker-compose.yml docker/docker-compose.override.yml docker/docker-compose.test.yml -> exit 1

6. Static searches:
   rg -n "React.memo|memo\(" frontend/src/features/dashboards/ui -> exit 1
   rg -n "3,402 B/row" src docs tests -> 7 matches, 4 files
   rg -n -i "locust|vegeta|jmeter|wrk2|k6 run" pyproject.toml Makefile.ps1 .github docker -> exit 1
   rg -n "perf_counter|duration_ms" src/mkobi/api src/mkobi/services -> no match
   docker/nginx/nginx.conf.template:21-25 -> log_format carries no $request_time

7. Verify-name collisions:
   rg -n "def test_(layout_list_does_not_load_aggregated_data|all_graphs_branch_statement_count_is_bounded|
   dims_width_is_bounded_at_the_write_boundary|enqueue_refuses_when_queue_depth_exceeds_bound|
   stale_temp_sweep_runs_off_the_event_loop|compose_declares_max_connections_above_the_pool_ceiling|
   table_chart_caps_rendered_rows|bounded_read_stays_within_data_settings_budget|
   edge_access_log_records_request_time)" tests frontend -> exit 1 (all nine are free)
```

### Appendix B — Coverage ledger (residual footer)

| Phase-99 block | Items examined | Result |
|---|---|---|
| 1. Claim re-derived from the executing path | 9 findings, 39 anchors, 9 disambiguators | 39/39 anchors resolve; 9/9 claims re-derived from code (4 re-run on a scratch DB); `PERF-202` arithmetic and `PERF-203` ratio corrected |
| 2. Vacuous-control angle and bindings | `_validate_single_aggregate`, the queue-depth alert, the row-budget cap, the readability guard | 4 controls examined; two are the findings themselves (type-only validation; a zero-reading alert); phase 11 binds the angle by application, not by name |
| 3. Grade against the audited rubric | 9 findings against 4 bands | 9/9 reproduce; 0 re-grades; `PERF-201` CRITICAL and `PERF-202` HIGH tested against the adjacent bands |
| 4. Which side moves | 9 findings; specification/documentation corpus | 7 code/config/process; 2 documentation-or-instrument (`PERF-208`, `PERF-209`); 0 re-typed, 0 merged |
| 5. Recommendation executable | 9 fixes and 9 verify targets | 9/9 targets resolve; 9/9 verify names are free; 5 need one decision each first |
| 6. Cross-phase conflict, ownership, seam | 9 findings vs 15 raw siblings and 10 validated reports | 0 conflicts; 7 cross-references (`10` Compose, `14` DDL, `01` topology, `03` `TXN-201`/`TXN-205`, `10` `OPS-025`, `04` `log_format`); 0 seam defects |
| 7. Finding-ID namespace | 1 prefix, 9 IDs, 4 in-source markers, 16 phase prefixes | `PERF-201+` continues a spent low range; 0 collision; `VAL-11-004/007` found in source, so `VAL-11-008+` minted; 1 false claim (`VAL-11-008`) |
| 8. Shared findings template | 7 front-matter fields, 11 per-finding fields × 9, empty-state rule | fields present; 39 anchors, no line-number locators; empty state N/A; 1 contract-drift note (`VAL-11-010`) |
| 9. Input rests on its declared blocks | 9 findings | 9/9 map to declared blocks; one subject not named by any block (`PERF-207` client DOM) |
| 10. Validated report as an artefact | 9 verdicts, 1 tally, 9 preserved IDs, 3 `VAL-` items | tally matches the per-finding verdicts; IDs preserved; `PERF-` and `VAL-` kept in separate sections |
| 11. Shared angles | vacuous-control and cross-resource definitions | neither bound by phase 11 by name; phase 11 claims neither; no angle cited undefined anywhere in the set |

### Appendix C — Unsettled claims and limits

| Item | Reason | Effect on the verdict |
|---|---|---|
| `PERF-201` 160,000-row `719.1 MB` / 549 MB peaks | not re-run (host memory); measured at 11,429 rows | none; 4,789 B/row reproduces the input's 4,494 B/row within 6% |
| `PERF-201` wall times and the 30-poll total | not re-timed | none; the cascade and per-row cost are reproduced |
| `PERF-203` 240,000-row snapshot | one 320,012-row census was taken instead | none; the absolute index size reproduces |
| `PERF-206` live connection count | no burst was run | none; the configured values and the store's `100` were read |
| `PERF-204` live queue depth and the 80-minute wait | static arithmetic | none; the single consumer and the deadlines reproduce |
| `PERF-205` event-loop stall | not observed | none; the blocking path is the executing code |
| `PERF-207` render cost | no browser | none; the component tree is static |
| `PERF-209` production-shaped load | no load generator exists | none; the absence is the finding |
| 1 GiB / `cpus: '1.0'` applied on a production host | phase 10's question, not observed | none; the band does not depend on it |

**Unsettled findings:** 0. **Not substantiated:** 0. **Rejected:** 0. **Merged:** 0.
**Re-graded:** 0. **Confirmed:** 9 (2 with a recorded adjustment: `PERF-202`, `PERF-203`).
**Validation-level defects:** 3 LOW (`VAL-11-008`–`VAL-11-010`).

### Appendix D — Anchor resolution inventory

| Finding | Anchors | Disambiguator | Resolved |
|---|---|---|---|
| PERF-201 | 14 | `select(layout_model.Layout)` | yes |
| PERF-202 | 4 | `remaining_budget` | yes |
| PERF-203 | 3 | `uq_aggregated_data_dashboard_graph_dims` | yes |
| PERF-204 | 3 | `worker = rq.Worker([queue])` | yes |
| PERF-205 | 3 | `files = cleanup_stale_temp_files()` | yes |
| PERF-206 | 3 | `POSTGRES_DB` | yes |
| PERF-207 | 3 | `displayColumns` | yes |
| PERF-208 | 4 | `3,402 B/row` | yes |
| PERF-209 | 2 | `mkobi_redacted` | yes |
| **Total** | **39** | **9** | **39/39** |
