# 184 — Where current managed publication time goes

Owner of the decision: Codex. Executor: DeepSeek V4.1 Flash. Milestone P02. Research only:
no production, test, dependency or configuration change was made. The probe and its raw
samples live under `.ai/tmp/184-publication-profile/` (ignored); the clone-runnable probe is
`.ai/research/184-managed-publication-profile/reproduce.py`.

**Verdict in one paragraph.** On a bounded, production-shaped publication (302,793 aggregate
rows, 41 writes, one atomic transaction, current source image, DB 2 CPU / 2 GiB no swap,
worker 4 CPU / 5 GiB no swap) the publication interval is **64.3 % client-side reader
materialisation and 30.8 % storage write**, of which only **17.6 % is PostgreSQL execution**
(plus 3.9 % server-side bind decode). The largest single component is
`metrics_definition()`: the packaged `metrics.json` is re-read and re-Pydantic-parsed **once
per stored row** inside `_stored_coverage → _pairing`, costing **24.2 s of 68.0 s (35.6 %,
80 µs/row)**. The second is the per-row coverage Pydantic build + `model_dump` (13.5 s,
19.8 %). Both are scale-independent client CPU. SQL execution grows with the retained table
(+52 % at 1.5 M retained rows) but is not the dominant cost at this scale. The measurement
also found that **every 8,000-row upsert spills a ~7.4 MB temporary file** (38 files /
281.65 MB per publication), a previously unrecorded cost of the accepted JSON-document
writer.

This is research evidence, not an implementation, and it does not claim a whole-import
speedup, an ETA or an SLA.

---

## 1. What was asked, and what was measured

Task 184 asks for a code-level and measured decomposition of the current publication loop,
because the accepted JSON-document writer still leaves a **1,554 s first-to-last completed
storage-write window** on the 35-file import. That window is a mixed client/file/driver/
database interval, not SQL-only time, and the old array-bind shares from 176 no longer
explain it.

Measured here, on one consistent representative workload:

| Stage | Symbol path | Measured |
| --- | --- | --- |
| file_read | `iter_prepared_graph_chunks` → `CSVLoader.checked_batches` (Parquet scan) | yes, exclusive |
| row_materialization | `aggregate_record` → `_stored_coverage` → `PreparedAggregateRecord` | yes, inclusive and exclusive |
| buffer | `store_prepared` dict projection + `admit` + ceiling flush | yes, residual |
| storage_validation | `save_aggregates` → `_validate_aggregates` / `_validate_graphs_exist` | yes |
| parameters | `_write_set_based` → `_canonicalize_dims` + document build | yes, residual |
| sql_execution | `AsyncSession.execute` → server execute + server bind + driver/transport | yes, split |
| coordination | `renew_publication`, coroutine/thread handoffs, logging, loop overhead | yes (lease buckets + residual) |
| outside_window | `publish_prepared` guard/overlap/enter, `rebuild_options`, `complete_publication`, `commit` | yes, separately |

## 2. Environment identity and ownership

| Item | Value |
| --- | --- |
| Source | current working tree at `dfd9e67a`; every measured module hash-verified identical to the image (`workers/ingestion_batch_worker.py`, `data/processing/package_batch.py`, `data/storage/manager.py`, `db/repositories/ingestion_batch_repo.py`, `dashboard_packages/theiss/preprocessing.py`, `.../metrics.json`, `services/ingestion_batch_service.py`) |
| Client | project application image `mkobi/codex-review:182` (`sha256:66bed9e1…`), Python 3.12.15, Linux, `--cpus 4 --memory 5g --memory-swap 5g`, `POLARS_MAX_THREADS=1` |
| Database | owned `postgres@sha256:3725f4e2…` = PostgreSQL 18.6, `--cpus 2 --memory 2g --memory-swap 2g` (no swap), loopback only, label `mkobi.task=184` |
| DB settings | stock postgres:18 defaults: `fsync=on`, `synchronous_commit=on`, `full_page_writes=on`, `wal_level=replica`, `shared_buffers=128MB`, `work_mem=4MB`, `max_wal_size=1GB`, autovacuum on, locale provider builtin C.UTF-8. Diagnostic-only additions for the run: `log_min_duration_statement=0`, `log_parameter_max_length=0`, `log_temp_files=0` (logging only; no planner/executor setting changed) |
| Broker | owned `redis:7.4-alpine` (upload rate limit + one enqueue; outside the measured interval) |
| Schema | Alembic head `000000000003`, applied per repetition; the seven production aggregate indexes (pkey + six) were recorded from `pg_stat_user_indexes` in every run |
| Fixture | Codex's read-only `mkobi-082-review182` at `127.0.0.1:18880` was only read (aggregate `SELECT`s). It was not written, restarted or stopped. Its input bytes were not touched. |
| Other load | one interfered sample is reported (§6). Analysis script runs overlapped one repetition; no other import or benchmark ran |

Owned resources created and removed by this task: containers `mkobi-184-db`, `mkobi-184-redis`
and network `mkobi-184-net`, all labelled `mkobi.task=184`. Cleanup evidence in §12.

## 3. Workload identity and shape fidelity

Deterministic synthetic Theiss-shaped source rows, uploaded once as one `.csv.gz` member
through the real service (`create` → `upload_member` → `finalize`), then the real
`run_ingestion_batch`: claim → real `prepare_batch` in a thread → real `publish_prepared`
(the single atomic transaction). No worker or storage algorithm was re-implemented and no
storage guard was mocked.

| Identity | Value |
| --- | --- |
| synthetic base groups / facts | 23,750 / 92,032 |
| CSV.gz | 2,562,947 bytes (one member) |
| published aggregate rows | 302,793 in all 11 measured runs |
| writes | 41: 30 × 8,000, 6 × 7,750, tails 6,401 / 5,362 / 2,676 / 1,770 / 84 |
| rows per graph | 6 × 23,750; position 24,084; duration 25,770; ad_type 30,401; distribution 34,676; prime 45,362 |
| persisted payload shape | dims 194 B avg / 6.61 keys; metrics 547 B avg; coverage on 100 % of rows; 2 pairs on 100 % |
| zero / missing measures | TVR zero 1,807 rows (0.60 %); SalesRtgPerSum null 99 rows (0.03 %) |
| content digest (graph-id independent) | `95451d475a782d874a0f3d7a322535d5` in all 11 runs |
| identity digest (dims only) | `937822a209eebbad5b8853adfd306533` in all 11 runs |

The fan-out ratios were derived from the retained fixture's own committed distribution
(§4) and match it within 0.2 %:

| Chart | fixture rows / base | synthetic rows / base |
| --- | --- | --- |
| base grain + channel (6 charts) | 557,557 → 1.000 | 23,750 → 1.000 |
| position-mix | 565,418 → 1.0141 | 24,084 → 1.0141 |
| duration-mix | 604,940 → 1.0849 | 25,770 → 1.0851 |
| ad-type-mix | 714,924 → 1.2823 | 30,401 → 1.2798 |
| distribution-mix | 815,549 → 1.4627 | 34,676 → 1.4600 |
| prime-mix | 1,066,247 → 1.9124 | 45,362 → 1.9100 |

Shape differences to keep in mind: dims are 194 B vs the fixture's sampled 268 B (shorter
synthetic advertiser/brand strings) and row-level TVR zeros are 0.60 % vs 4.37 % (a
multi-fact group sums to a non-zero value more often). Metrics bytes (547 vs 560) and dim
key count (6.61) match. These affect payload bytes slightly, not the mechanism.

## 4. Read-only reference facts from the retained fixture

Used only as trusted shape/scale statistics (bounded aggregate `SELECT`s, no export):

- 7,112,420 committed aggregate rows across 11 graphs:
  1,066,247 / 815,549 / 714,924 / 604,940 / 565,418 / 6 × 557,557.
- table 12 GB: heap 7,915 MB, indexes 4,009 MB; unique index
  `uq_aggregated_data_dashboard_graph_dims` alone 3,495 MB, GIN 182 MB.
- sample of 21,612 rows (`TABLESAMPLE SYSTEM (0.3)`): dims 268 B avg (median 267, max 383),
  metrics 560 B avg (median 552, max 632), 6.62 dim keys avg; coverage present on 100 %;
  2 pairs per row; SalesRtgPerSum null 53 (0.25 %); TVR zero 927 (4.37 %).
- worker log of the accepted full run (dashboard `980956c6-…`): **893** completed
  `Upserted N aggregates` calls, **7,112,420** rows, first 18:07:29, last 18:33:23 →
  **1,554 s**. 882 writes are exactly 8,000 rows; 11 tails are 2,247 / 2,924 / 4,940 /
  5,418 / 7,549 / 6 × 5,557 — one per graph and consistent with the per-graph remainder
  modulo 8,000. Inter-write gaps (1 s log resolution): 247 × 1 s, 628 × 2 s, 17 × 3 s;
  mean 1.742 s, median 2 s.

That log is the *completed write* window the task refers to. It contains, between
consecutive `Upserted` lines, the next 8,000 rows' parquet read, per-row materialisation,
buffer, lease renewals, document build, driver call, server execution and server bind — and
it excludes the pre-first-write work and the final commit (§7).

## 5. Traced call chain and operation counts per publication (measured run)

```
run_ingestion_batch
  claim_execution, repo.get, repo.members                     (outside publication)
  prepare_owned (thread) → prepare_batch                      (outside publication)
  publish_prepared (ONE transaction, dashboard row lock)
    managed_target(lock=True)          advisory lock + dashboard SELECT + authorize
                                       + _verify_runtime (graph/filter/assoc/layout/
                                       processing SELECTs)                 1 call, 5 SELECTs
    stop_heartbeat                                                          1 join
    renew_publication                                                       1 UPDATE
    repo.get                                                                1 SELECT
    represented_dates_for_graph        overlap SELECT, IN(1000 dates)       2 executes
    renew_publication                                                       1 UPDATE
    enter_publication                                                       1 UPDATE
    store_prepared
      per part (2000 rows): renew → to_thread(next chunk) → [graph change: flush]
                            → dict projection + admit → renew
      155 chunks, 352 lease renewals inside store
      flush = renew + save_aggregates
        41 writes: _validate_aggregates (302,793 row checks)
                   _validate_graphs_exist (41 SELECTs → 42 executes)
                   _write_set_based: document build + canonicalise 302,793 rows,
                                     then 41 × INSERT..jsonb_to_recordset..ON CONFLICT
                   logger.info per write
    rebuild_options                    4 controls × (renew + SELECT DISTINCT + renew
                                       + save_filter_values + renew)        1 call
                                       → 6 DISTINCT SELECTs, 4 DELETEs,
                                         1 executemany = 1,110 server executes
    renew_publication, lease_deadline SELECT, complete_publication
    (batch UPDATE + member UPDATE), clock_timestamp SELECT
    COMMIT
```

Counts per publication are identical in every measured run (rows, writes, tails, chunk count,
lease calls), so the repetitions are matched.

## 6. Attributed phase table

All values are wall seconds unless stated. **Primary sample: median of 6 clean
full-instrumentation repetitions** (70.851 / 68.794 / 67.113 / 72.266 / 66.074 / 57.140 s;
median 67.954 s). The spread is host load, not workload: the client is CPU-bound (§6.4) and
the quietest repetition is 19 % faster than the slowest while every phase share is stable.
A seventh full repetition (151.618 s) is reported separately in §6.3 — it was interfered and
is excluded from medians. Coarse-control and retained samples are separate arms.

### 6.1 Disjoint top level of `publish_prepared`

| Component | s | % of publication | per 8000 rows |
| --- | ---: | ---: | ---: |
| `store_prepared` | 67.659 | 99.6 % | 1,788 ms |
| `rebuild_options` | 0.202 | 0.3 % | 5.3 ms |
| `enter_publication` | 0.003 | 0.0 % | — |
| `complete_publication` | 0.006 | 0.0 % | — |
| `managed_target` (lock + SELECT + authorize + verify) | 0.013 | 0.0 % | — |
| `overlap_select` | 0.011 | 0.0 % | — |
| `batch_read` | 0.002 | 0.0 % | — |
| `heartbeat_join` | 0.0001 | 0.0 % | — |
| lease renewals outside store | 0.043 | 0.1 % | 1.1 ms |
| commit (client-observed) | 0.005 | 0.0 % | 0.1 ms |
| **residual** | **−0.015** | **0.0 %** | instrumentation boundary |

The small negative residual (−0.015 s, −0.02 %) is the instrumentation boundary: nested
timers are read at slightly different instants. It is reported, not hidden, and it is three
orders of magnitude below the components ranked below.

### 6.2 `store_prepared` decomposition (disjoint, with nested inclusive parents)

| Level | Component | s | % publication | per 8000 rows |
| --- | --- | ---: | ---: | ---: |
| inclusive | chunk wait (`to_thread(next(iterator))`) | 43.680 | 64.3 % | 1,154 ms |
|  | ├ row materialisation (`aggregate_record`) | 40.416 | 59.5 % | 1,068 ms |
|  | │ ├ coverage build (`_stored_coverage`) | 37.643 | 55.4 % | 995 ms |
|  | │ │ ├ **`metrics_definition()` (nested)** | **24.187** | **35.6 %** | **639 ms** |
|  | │ │ └ coverage model/mapping (exclusive) | 13.455 | 19.8 % | 356 ms |
|  | │ └ record build (exclusive) | 2.774 | 4.1 % | 73 ms |
|  | └ parquet scan/decode (exclusive) | 3.226 | 4.7 % | 85 ms |
| inclusive | `save_aggregates` | 20.904 | 30.8 % | 552 ms |
|  | ├ `_write_set_based` | 20.499 | 30.2 % | 542 ms |
|  | │ ├ `db.execute` client-observed | 14.810 | 21.8 % | 391 ms |
|  | │ │ ├ server execute | 11.964 | 17.6 % | 316 ms |
|  | │ │ ├ server bind / parameter decode | 2.623 | 3.9 % | 69 ms |
|  | │ │ └ driver + transport residual | 0.364 | 0.5 % | 10 ms |
|  | │ └ **document build + `_canonicalize_dims`** (exclusive) | 6.041 | 8.9 % | 160 ms |
|  | └ validation + graph ownership (exclusive) | 0.309 | 0.5 % | 8 ms |
|  | lease renewals inside store (352 calls) | 1.280 | 1.9 % | 34 ms |
|  | **buffer/dict/loop residual** | **1.755** | **2.6 %** | 46 ms |

`06_graph_ownership_select` executes 42 times (41 flushes + one explicit call); the
per-call median is 1.7 ms; the whole category is 0.07 s and is not a candidate.

### 6.3 Interfered sample (reported, excluded from medians)

The sixth full repetition took 151.618 s. Evidence that it was host interference, not a
property of the path:

- reader thread CPU per 2,000-row chunk rose to a median 3.7 s vs 0.26 s, and one chunk had
  7.8 s wall / 3.7 s CPU (the thread was also descheduled);
- server execute rose to 35.8 s vs 11.3 s and bind to 8.6 s vs 2.7 s;
- the first write started 17.1 s into the publication instead of 1.3 s;
- published content, counts and digests were still identical.

No conclusion below depends on this sample; it is kept because every sample must be reported.

### 6.4 CPU

| Metric | Value |
| --- | ---: |
| process CPU during publication | 53.619 s |
| reader thread CPU (`to_thread`) | 42.853 s |
| main/event-loop thread CPU | 10.261 s |
| CPU / wall | 78.9 % |

The reader thread's CPU equals its wall time (42.85 s CPU in 43.68 s wall), and process CPU
is fully accounted for by the reader plus the event loop: **row materialisation is
single-threaded Python CPU**, not hidden native/rayon work. Polars' own scan/decode is the
4.7 % residual. This answers the "profile native reader threads" requirement: there is no
hidden parallel reader CPU to attribute.

### 6.5 Instrumentation-overhead control

Same workload, same image, fresh database, only the per-row wrappers, per-row payload
sampling and per-statement ledger disabled (`--mode coarse`):

| Arm | publication | rows | digest |
| --- | ---: | ---: | --- |
| full (median of 6) | 67.954 s | 302,793 | `95451d47…` |
| full (quietest / slowest) | 57.140 / 72.266 s | 302,793 | `95451d47…` |
| coarse control (2 samples) | 60.603 / 51.608 s | 302,793 | `95451d47…` |
| **overhead (median pair)** | **+21.1 %** | | identical |
| **overhead (quietest pair)** | **+10.7 %** | | identical |

Absolute client cost varies with host load: the two coarse controls alone differ by 17 %,
and the quietest full run is below the slower coarse control. The honest reading is that the
per-row instrumentation costs **~5.5 s absolute (11–21 %)** and the coarse control bounds the
near-uninstrumented publication at **51.6–60.6 s** (1.36–1.60 s per 8,000 rows) for this
workload. Full-mode absolute per-row numbers are therefore inflated; the *shares* are stable
across every run, and the exact per-row client costs are also measured directly by the
microbenchmark in §8.

## 7. The 1,554 s window: what it does and does not contain

Measured window boundaries of the probe's publication (three clean repetitions):

| Run | publication | first→last write | pre-first-write | post-last-write |
| --- | ---: | ---: | ---: | ---: |
| A2-1 | 72.266 s | 70.524 s (97.6 %) | 1.503 s | 0.240 s |
| A2-3 | 66.074 s | 64.545 s (97.6 %) | 1.291 s | 0.238 s |
| A3-1 | 57.140 s | 55.609 s (97.3 %) | 1.074 s | 0.457 s |

- **Pre-first-write** is 1.1–1.5 s: `managed_target`, overlap, `enter_publication`, the first
  lease renewals and the first four 2,000-row chunks that fill the first 8,000-row buffer. A
  first-to-last log window omits all of this.
- **Post-last-write** is 0.24–0.46 s: `rebuild_options` (0.20–0.42 s), completion UPDATEs and
  `COMMIT`. A first-to-last log window omits all of this too.
- The final `COMMIT` is client-observed at **4–6 ms** here because WAL is spread across the
  writes; with `synchronous_commit=on` it still performs its own WAL flush, so it is not
  zero, only small at this payload.
- Production log timestamps have one-second resolution, so the 1,554 s window is also
  quantised: the measured distribution of gaps (1 s: 247, 2 s: 628, 3 s: 17) is a truncated
  view of intervals between 1 and 3 s.

The probe's first-to-last write rate is **1.51–1.91 s per 8,000 rows** in full mode (median
1.795 s), **1.36–1.60 s** in the coarse controls, and **2.207 s** with 1.5 M retained rows.
Production's own window is **1.742 s per 8,000 rows** (1,554 s / 892 intervals of 8,000
rows), i.e. inside the instrumented fresh range and above the coarse range. That similarity
corroborates the phase mix; it is **not** a measured production attribution.

## 8. Direct client-cost microbenchmark (no database, image-baked code)

On the same image and Python, over production-shaped rows (`aggregate_record` input):
2000 iterations, thread CPU:

| Call | wall / call | thread CPU / call |
| --- | ---: | ---: |
| `metrics_definition()` | 58.6 µs | 58.7 µs |
| `_stored_coverage(row, measures)` | 79.8 µs | 79.3 µs |
| `aggregate_record(row, dims, measures)` | 95.5 µs | 95.3 µs |

This is pure CPU (wall == CPU), not file-cache wait: `metrics_definition()` opens the
packaged `metrics.json`, reads it and runs `PackageMetricsDefinition.model_validate_json`
on **every call**. `_stored_coverage` calls `_pairing(measures)`, which calls it. Therefore
every stored row pays one file open + read + Pydantic JSON parse. The same measurement on a
Windows bind mount cost 3.75 ms/call (a 40–60× mount artifact), which is why the probe runs
image-baked source and why the mount of every role was verified before attribution.

## 9. PostgreSQL side

| Observation (median of clean runs) | Value |
| --- | ---: |
| server execute, aggregate upserts (41) | 11.964 s (17.6 %) |
| server bind / parameter decode (41) | 2.623 s (3.9 %) |
| driver + transport residual | 0.364 s (0.5 %) |
| lease renewals (367 server executes) | 0.222 s server, 0.738 s client |
| option rebuild (6 DISTINCT, 4 DELETE, 1 executemany → 1,110 server executes) | 0.084 s server, 0.13 s client |
| WAL generated | 807 MB → **2,665 B/row** |
| shared buffer hits | 33.4 per row (10.0 M per publication) |
| blocks read from storage | 3.3 k (26 MB) |
| **temporary files written** | **281.65 MB in 38 files, ~7.4 MB per 8,000-row write** |

**The temp-file finding is new and distinct from the accepted writer.** With
`log_temp_files=0` on the owned database, each 8,000-row `INSERT … SELECT
jsonb_to_recordset(…) … ON CONFLICT` creates one ~7.2–7.7 MB temp file; 38 files /
281.65 MB over 41 writes, matched by PID and by statement interval. A standalone reproduction
of the same statement shape spilled 14.96 MB at 16,000 rows and nothing at 8,000 rows, so the
tuplestore/temporary-file threshold sits between those batch sizes and the spilled bytes
match the full row width. The exact internal node is not identified (no `EXPLAIN ANALYZE` of
the real statement was taken; the statement is an insert and would be executed by it). The
mechanism is therefore "the upsert statement itself spills ~payload bytes per row to a
temporary file at 8,000 rows", supported by creation time, PID and byte count, and bounded by
the standalone threshold test.

Wait sampling of the publication backend (10 Hz, by PID) showed the backend mostly
`active` or `Client:ClientRead`, with occasional `IO:WalWrite/DataFileExtend/BuffileWrite`;
no `Lock` waits and no ungranted locks. So at this scale the database is not lock- or
I/O-starved; the writer is client-bound.

## 10. Scale sensitivity (retained table)

Two matched repetitions of the same payload after 1,500,000 disjoint ballast rows were
loaded and the six non-primary indexes rebuilt (`CREATE INDEX` after load, `ANALYZE`,
`CHECKPOINT`; ballast load 79.3 s each, outside the measured window). Ballast keys are
disjoint from the measured keys and dates are outside the measured range, so **all measured
aggregate writes are inserts in every arm** (`n_tup_upd` for `aggregated_data` is 0; the
374–468 updated rows are `dashboard_filter_values`).

| Arm | publication | save_aggregates | server execute | bind | blocks read | WAL |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| fresh | 67.954 s | 20.904 s | 11.964 s | 2.623 s | 3.3 k | 807 MB |
| 1.5 M retained | 83.549 s (79.560 / 87.537) | 27.851 s | 18.234 s | 2.619 s | 1,161 k | 2.3 GB |

- **+22.9 % publication, +33.2 % storage write, +52 % server execute**; the client reader cost
  is unchanged (it depends on the parquet part, not on the table). The extra wall time is
  database work: 1.16 M blocks read (~9.3 GB) because the 745 MB index set no longer fits in
  `shared_buffers=128MB`.
- The published content, row counts and both digests are identical to the fresh arm.
- Production is at 7.1 M rows and a 4.0 GB index set, so its per-write SQL cost is *at least*
  the 1.5 M retained arm's; the bounded arm cannot prove how much more. The measured
  direction is unambiguous: **the SQL share grows with the retained table; the client
  materialisation share does not shrink.** That is why §11 ranks the client work first at
  this scale but does not claim it dominates at 7.1 M rows.

## 11. Ranked, evidence-supported costs and the smallest next steps

Ranked by measured contribution to the bounded publication (median of clean runs; percentages
of 67.954 s; per-8,000-row rates are the scale-free unit):

| Rank | Cost | s | % | per 8000 rows | Scale-independent? |
| --- | --- | ---: | ---: | ---: | --- |
| 1 | `metrics_definition()` re-read/re-parse per stored row | 24.187 | 35.6 % | 639 ms | yes |
| 2 | coverage Pydantic build + `model_dump` (excl. #1) | 13.455 | 19.8 % | 356 ms | yes |
| 3 | PostgreSQL execute of the upsert | 11.964 | 17.6 % | 316 ms | no (+52 % at 1.5 M) |
| 4 | document build + `_canonicalize_dims` | 6.041 | 8.9 % | 160 ms | yes |
| 5 | Parquet scan/decode | 3.226 | 4.7 % | 85 ms | yes |
| 6 | record build (dims/metrics dicts, model) | 2.774 | 4.1 % | 73 ms | yes |
| 7 | server bind / parameter decode | 2.623 | 3.9 % | 69 ms | partly |
| 8 | buffer/dict/loop residual | 1.755 | 2.6 % | 46 ms | yes |
| 9 | lease renewals (352 + 15) | 1.323 | 1.9 % | 35 ms | yes |
| 10 | temporary-file spill (volume, not a separate timer) | — | inside #3 | ~7.4 MB/write | volume ∝ rows |

### 11.1 Rank 1 — `metrics_definition()` per row (smallest, highest value)

Exact locations:

- `src/mkobi/data/processing/package_batch.py:284` `_pairing()`;
  `:291` `metrics = metrics_definition()` — executed on **every** call.
- `src/mkobi/data/processing/package_batch.py:782` `_stored_coverage()`;
  `:794` `for raw, standard in _pairing(measures):` — once per stored row.
- `src/mkobi/dashboard_packages/theiss/preprocessing.py:75-81` `metrics_definition()` —
  `files(...).joinpath("metrics.json").read_text()` + `model_validate_json` on every call
  (no cache). `processing_definition()` at `:66-72` has the same shape.

Smallest compatible change (for Codex to decide): memoise `_pairing`, not the definition
model. `_pairing(measures)` is a pure function of the frozen package metrics and the chart's
measure tuple, and returns an immutable tuple of `(raw, standard)` pairs:

```python
@functools.lru_cache(maxsize=None)
def _pairing(measures: tuple[str, ...]) -> tuple[tuple[str, str], ...]: ...
```

One decorator, no signature change, no call-site change, identical result type. It removes one
file open + read + Pydantic parse per stored row (and per `_group` call in preparation).
Alternative: cache `metrics_definition()` itself; that also removes ~11 parses per
publication in preparation, but returns a shared mutable Pydantic model, so it needs the
model to be frozen or a copy-on-return, which is a larger contract change.

Correctness and negative controls Codex should require:

- byte-identical persisted content (`95451d47…` / `937822a2…` digests and per-graph digests
  in this report are the expected values for the synthetic workload);
- coverage null/zero/count semantics unchanged (the same `AggregateCoverage` is still built
  per row from the same pairs);
- `tests/dashboard_packages/test_batch_preparation.py` and the publication suite
  (`test_batch_publication.py`) unchanged and passing;
- a negative control that mutates the packaged `metrics.json` between two calls in a test
  process would now be served from cache: the packaged resource is immutable per image, but
  any test that monkeypatches it must clear the cache (mirror `clear_config_cache()`);
- a positive control asserting one `metrics.json` read per process (or per publication), not
  per row.

Expected effect at this scale: 24.2 s of the instrumented 68.0 s. Against the near-uninstrumented
coarse range (51.6–60.6 s), where the wrapper overhead (~0.8 s of the 24.2 s) is absent, that
is ~23.4 s, i.e. **~38–45 % of one bounded publication**. This is a bounded measurement, not a
speedup claim for the 35-file import.

### 11.2 Rank 2 — per-row coverage Pydantic object

`src/mkobi/data/processing/package_batch.py:782-813`: per row it constructs
`AggregateCoverage` + four `MeasureObservation` + two `PairObservation` and calls
`model_dump(mode="json")` — 45.6 µs/row. Options: build the plain mapping directly and keep
one `AggregateCoverage.model_validate` per graph (the contract is already validated at the
record boundary and covered by tests), or hoist the pair list per graph. Both are larger than
a decorator and touch the coverage contract; they should follow Rank 1 and be justified by a
second measurement. The pairs/coverage semantics (null vs 0, `joint_observed` gating the
sums) must be preserved exactly.

### 11.3 Rank 3 and the temp spill — database side, not selected here

Server execute is 17.6 % at 303 k rows and grows with the retained table (+52 % at 1.5 M).
The new temp-file observation (one ~7.4 MB file per 8,000-row write) is inside that
execution. Candidate remediations all cross an architecture boundary Codex owns: smaller
statement batches (more round trips), an explicit `work_mem` allowance (a budget change,
prohibited here), a staging/COPY path (not authorized), or removing indexes (prohibited).
This report therefore does **not** recommend one; it records the volume, the threshold
evidence and the fact that the accepted writer creates it.

### 11.4 What should not be optimised

- Lease renewals (1.9 %), `rebuild_options` (0.3 %), `complete_publication` (0.0 %), commit
  (0.0 %), graph-ownership SELECTs (0.07 s), `_validate_aggregates` (0.22 s). They are already
  small at this scale and none is on the critical per-row path.
- `metrics_definition` is called 11 times during preparation too, but that is outside the
  measured publication; it is not the reason to touch preparation.
- Do not remove or weaken the coverage, null/zero, lease, atomicity or ownership semantics to
  buy any of these numbers. Do not raise `work_mem`, drop indexes or change the aggregate
  grain on the basis of this report.

## 12. Verification, artefacts and cleanup

- Persisted equality across all 11 measured runs (7 full-instrumentation, 2 coarse, 2
  retained): row count 302,793, identical per-graph digests (keyed by chart id, not graph
  UUID), identical graph-id-independent content digest and identity digest, identical
  per-measure sums within 1e-9 relative tolerance, coverage on every row, both pairs on every
  row, and `rows_sent == rows_persisted`.
- The bound-payload row/value sample was added during the campaign: the final repetition
  (A3) compared **164 of 164 sampled rows exactly** (dims equality after the production
  `_canonicalize_dims`, metrics structurally with 1e-9 relative tolerance). The earlier
  repetitions are covered by the database-computed digest/identity/per-graph/measure-sum
  checks, which are independent of the send path; they have no per-row sample because the
  capture was not yet in place. This is stated so the earlier arms are not overstated.
- Float sums are not bit-reproducible across runs (last-ULP non-associativity in the Polars
  reduction). The content digest therefore rounds measure and pair sums to 6 decimals and
  keeps coverage counts exact; the exact sums are compared with 1e-9 relative tolerance, and
  row identity (dims) is compared byte-exactly. This is documented rather than hidden: the
  persisted *bytes* of a float sum can differ between two identical imports, the values and
  counts cannot.
- Raw evidence (ignored, on this machine): `.ai/tmp/184-publication-profile/arm-a*`,
  `arm-b`, `arm-c`, `temp-diag*`, `db-arm-*.log`, plus the analysis scripts. Each run JSON
  contains every write, every 2,000-row chunk, every statement with its category and
  client-observed duration, the wait samples, the snapshots and the \`io_delta\`.
- Cleanup: both owned containers, the owned network and the probe container are removed. The
  verification commands and their output after teardown:

  ```text
  docker ps -a --filter label=mkobi.task=184 --format '{{.Names}}'   -> (empty)
  docker volume ls --filter label=mkobi.task=184 --format '{{.Name}}' -> (empty)
  docker network ls --filter label=mkobi.task=184 --format '{{.Name}}' -> (empty)
  docker ps -a --filter name=mkobi-184 --format '{{.Names}}'          -> (empty)
  ```

  The retained read fixture was never mutated: after teardown it still reports 7,112,420
  committed aggregate rows and `completed` / `published_revision = 1`, its containers are
  healthy, and its own PostgreSQL logging settings are still the defaults. Its input bytes
  were never read, copied or modified.

## 13. Reproduction

```bash
# owned database (PostgreSQL 18.6, exactly the fixture's pinned digest)
docker network create --label mkobi.task=184 mkobi-184-net
docker run -d --name mkobi-184-db --label mkobi.task=184 --network mkobi-184-net \
  --cpus 2 --memory 2g --memory-swap 2g -p 127.0.0.1::5432 \
  -e POSTGRES_DB=bidb -e POSTGRES_USER=postgres -e POSTGRES_PASSWORD=... \
  -e MKOBI_APP_PASSWORD=... -e POSTGRES_INITDB_ARGS="--locale-provider=builtin --locale=C.UTF-8" \
  -v "$PWD/docker/init-scripts:/docker-entrypoint-initdb.d:ro" \
  postgres@sha256:3725f4e2499eef5134592b3b4ab79a543ed7f8e533b05b5b637af926630f6650 \
  -c log_min_duration_statement=0 -c "log_line_prefix=%m [%p] " \
  -c log_statement=none -c log_parameter_max_length=0

# owned broker (upload rate limit + one enqueue only)
docker run -d --name mkobi-184-redis --label mkobi.task=184 --network mkobi-184-net \
  --cpus 1 --memory 512m --memory-swap 512m redis:7.4-alpine

# one measurement, run inside the project's own application image
docker run --rm --network mkobi-184-net --cpus 4 --memory 5g --memory-swap 5g \
  -e PROBE_APP_ROOT=/app -e PROBE_STAGING=/tmp/probe-staging \
  -e PROBE_DB_HOST=mkobi-184-db -e PROBE_DB_PORT=5432 \
  -e PROBE_REDIS_HOST=mkobi-184-redis -e PROBE_REDIS_PORT=6379 \
  -e PROBE_DB_PASSWORD=... -e PROBE_ADMIN_PASSWORD=... \
  -v "$PWD/.ai/research/184-managed-publication-profile:/probe" \
  -v "$PWD/.ai/tmp/184-publication-profile:/raw" \
  --entrypoint /app/.venv/bin/python mkobi/codex-review:182 /probe/reproduce.py \
  --groups 23750 --reps 3 --out /raw/arm-a

# server-side split from the database's own log
docker logs mkobi-184-db > .ai/tmp/184-publication-profile/db.log 2>&1
docker run --rm --network mkobi-184-net -e PROBE_APP_ROOT=/app \
  -e PROBE_DB_PASSWORD=x -e PROBE_ADMIN_PASSWORD=x \
  -v "$PWD/.ai/research/184-managed-publication-profile:/probe" \
  -v "$PWD/.ai/tmp/184-publication-profile:/raw" \
  --entrypoint /app/.venv/bin/python mkobi/codex-review:182 /probe/reproduce.py \
  --parse-only /raw/arm-a/run-*.json --db-log /raw/db.log

# scale arm and instrumentation control
... --reps 2 --retained 1500000 --out /raw/arm-c
... --reps 1 --mode coarse --out /raw/arm-b
```

`reproduce.py` requires a Linux host with the project's dependencies and `libmagic` (the
project image), two credentials and a disposable PostgreSQL 18. `--groups`, `--reps`,
`--retained`, `--mode`, `--warmup/--no-warmup`, `--out`, `--db-log` and `--parse-only` are the
only knobs; the workload is deterministic and the database is recreated per repetition. The
probe never re-implements a worker or storage algorithm and never mocks a storage guard.

## 14. Unknowns and the smallest missing measurements

1. **Production-scale attribution is not measured.** The bounded probe reproduces the
   production per-8,000-row cycle within ~8 % and the fan-out within 0.2 %, but the production
   division between client and SQL at 7.1 M rows is *derived*, not measured. The smallest
   missing measurement is the same phase instrumentation on a full-size run (or an in-process
   profiler around `publish_prepared` in the owned full-data replay), which would replace the
   derived 35–40 % share with a measured one.
2. **The temp-file spill's exact internal node is unproven.** Creation time, PID, file size
   and the 8k/16k threshold test identify the upsert statement, not the executor node. The
   smallest missing measurement is `EXPLAIN (ANALYZE, BUFFERS)` of one real 8,000-row
   statement (it inserts, so it must run in a disposable DB) or `pg_stat_statements` with
   `temp_blks_written`, on the same owned database.
3. **`temp_bytes` at 281 MB is not a wall-time share.** It is recorded as volume; it is
   inside the 11.3 s server execute and is not separately timed.
4. **The interfered sample** shows the measurement is sensitive to host CPU/file-cache
   contention. The clean medians are stable (66–72 s) and the digests never differ; a future
   campaign should idle the host.
5. **Not claimed:** any whole-import speedup, ETA, SLA, production row rate, or that the
   accepted 180 improvement was insufficient. The probe's production-log comparison uses
   one-second timestamps and cannot partition a single 1.74 s interval.

## 15. Interim acceptance statement

This is research acceptance material only. It claims no implementation and no speedup. It
does establish, with reproducible evidence, that at bounded representative scale:

- the publication interval is dominated by client-side per-row work (64.3 % reader / 59.5 %
  materialisation / 35.6 % one uncached packaged-JSON read), and PostgreSQL execution is
  17.6 % plus 3.9 % bind;
- the accepted JSON-document writer spills ~7.4 MB of temp file per 8,000-row write;
- the SQL share grows with the retained table (+52 % at 1.5 M rows), while the client
  materialisation share is scale-independent;
- the smallest compatible change with the largest measured effect is memoising the pure
  `_pairing` lookup that currently re-reads `metrics.json` once per stored row.
