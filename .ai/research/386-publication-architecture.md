# 386 — Publication path: architecture audit and measured internal split (PERF-02, Phase A)

- **Task:** `386` — audit, research, decide and apply the publication phase's dominant term.
- **Milestone:** `PERF-02`; batch plan `.ai/plans/97-publication-capacity-and-test-environment.md`.
- **Audited revision:** `5a6fafe7` (`git rev-parse HEAD` of the measurement tree).
- **Phase:** A only. No production change survives this phase; the instrumentation used to obtain the split is reverted before the A6 checkpoint (proven by `git diff --quiet -- src tests alembic`).
- **Scope of this file:** the publication path map and its boundaries, the guarantees those boundaries carry and the cost of breaking them, the couplings, the future debt, the assumptions and their invalidators, and the measured internal split of `publication_committed.store_ms` at corpus scale, ending in the ranked candidate list that Phase B researches and Phase C chooses from.

The publication phase is the dominant term of the managed import: on the recorded `PERF-01` corpus it was `311.558 s` of a `450.317 s` T1 (`69.2 %`, commit `df0d98c9`). What sat inside `publication_committed.store_ms` had never been measured. This document maps the path and replaces that uninstrumented number with a measured split, on the same corpus and the same accepted policy and container envelope, at this revision.

---

## 1. The path and its boundaries

The publication is one transaction that turns a prepared, merged aggregate set into the stored `aggregated_data` rows of one managed dashboard, then rebuilds that dashboard's filter-option vocabulary, then commits once. The path, with `path::symbol` anchors:

| # | Boundary (`path::symbol`) | What it owns |
|---|---|---|
| B1 | `src/mkobi/workers/ingestion_batch_worker.py::run_ingestion_batch` | The attempt: claims the execution lease, prepares the members off-loop (via `prepare_batch` in `src/mkobi/data/processing/package_batch.py`), then calls `publish_prepared`. Owns the attempt lifecycle and the failure settlement, not the publication transaction. |
| B2 | `package_batch.py::iter_prepared_graph_chunks` → `PreparedGraphChunk` / `PreparedAggregateRecord` | The Polars frame boundary. Reads the prepared Parquet parts with `pl.scan_parquet` + `CSVLoader.checked_batches`, slices chunks of `chunk_rows` (2,000), and builds one `PreparedAggregateRecord(dims, metrics)` per row (including `__mkobi_coverage`). Yields graph-contiguous chunks. This is the "staging read + record construction" that the publication loop consumes. |
| B3 | `ingestion_batch_worker.py::publish_prepared` | The single transaction and the timers. Opens `async with maker() as db`, takes the per-dashboard advisory lock via `managed_target(lock=True)` → `dashboard_rebuild_lock_key` → `pg_advisory_xact_lock`, stops the heartbeat, renews the lease, times the overlap probe (`overlap_ms`, outside `store_ms`), runs the one `graphs_empty_at_start` gate query, calls `store_prepared`, `rebuild_options` (`options_ms`), bumps the revision, calls `complete_publication`, and performs the single `await db.commit()`. The stage event `publication_committed` is emitted after the commit. |
| B4 | `ingestion_batch_worker.py::store_prepared` | The flush loop. Renews the lease before each chunk read and before each flush, reads chunks off-thread (`asyncio.to_thread(next_chunk, iterator)`), buffers per graph up to `PUBLICATION_ROWS_PER_WRITE = 8000`, builds the per-row dicts (`graph_id`, `dims`, `metrics`), and calls `StorageManager(db).save_aggregates(..., merge=ADDITIVE, graphs_empty_at_start=...)` once per flush. Never commits. |
| B5 | `src/mkobi/data/storage/manager.py::save_aggregates` | The write entry. Refuses an OVERWRITE that asks to merge; short-circuits an empty list but never skips a `clear_old` clear; calls `_validate_aggregates` (per-row `_validate_single_aggregate` → dims-dict/metrics-dict type guard and `_enforce_dims_byte_budget`), then `_validate_graphs_exist` (one statement per flush), then `_bulk_upsert`. |
| B6 | `manager.py::_bulk_upsert` → `_write_set_based` | The statement builder and the write. `_write_set_based` loops in `ROWS_PER_STATEMENT` (16,383) slices — one slice per 8,000-row flush — canonicalises `dims` at the write surface (`_canonicalize_dims`), binds one JSONB document and expands it with `jsonb_to_recordset`, and issues exactly one `INSERT … (SELECT … FROM jsonb_to_recordset(...))` per flush. |
| B7 | `manager.py::_merge_additive_chunk` / `_existing_metrics_by_key` | The APPEND additive merge. Reads the stored `metrics` of the chunk's own `(graph_id, dims)` keys (skipped for a graph in `graphs_empty_at_start`), runs the store-independent per-row `validate_additive_metrics` on every row, and combines stored+incoming with `merge_additive_metrics` for a conflicting key. `_aggregate_key` renders each row's canonical `(dims)::text` key. |
| B8 | The upsert on `((dims)::text)` — `_write_set_based` → `stmt.on_conflict_do_update(index_elements=[dashboard_id, graph_id, text("((dims)::text)")])` | The conflict target is the unique expression index `uq_aggregated_data_dashboard_graph_dims` on `(dashboard_id, graph_id, ((dims)::text))`. `DO UPDATE SET metrics = excluded.metrics`. This is the statement whose server execution and index maintenance dominate the DB side. |
| B9 | The seven index relations on `aggregated_data` — `src/mkobi/db/models/aggregated_data.py::AggregatedData.__table_args__` | Maintained by every inserted/updated row: `idx_aggregated_data_graph_id`, `idx_aggregated_data_dashboard_id`, `idx_aggregated_data_dashboard_graph`, `idx_aggregated_data_dashboard_graph_audience` (expression `dims->>'audience'`), `idx_aggregated_data_dashboard_graph_date` (expression `dims->>'date'`), `idx_aggregated_data_dims_gin` (GIN on `dims`), and the unique `uq_aggregated_data_dashboard_graph_dims` (`dims::text`, the conflict target). The primary key on `id` is maintained too and is counted separately. |
| B10 | `ingestion_batch_worker.py::rebuild_options` | The option vocabulary rebuild, timed as `options_ms`, outside `store_ms`. For each retained filter control, reads the distinct values from the just-published rows and writes them through `save_filter_values`. Its own lease renewals are inside `options_ms`. |
| B11 | The commit and the stage event — `publish_prepared` `await db.commit()` then `logger.info("managed_batch_stage", …)` | One atomic commit after every stage timer, then one `publication_committed` event carrying `store_ms`, `options_ms`, `overlap_ms`. |

**Exact `store_ms` boundaries.** In `publish_prepared` the timer `store_started = time.perf_counter()` is taken immediately before the `graphs_empty_at_start` gate query, and `store_ms = round((time.perf_counter() - store_started) * 1000.0, 3)` immediately after `store_prepared` returns. So `store_ms` = the gate query + the whole staging read/assembly/flush loop + the lease renewals inside it. The single atomic commit happens later and is **not** inside `store_ms`. `options_ms` and `overlap_ms` are measured separately and are outside `store_ms`.

---

## 2. Guarantees and the cost of breaking them

Each boundary carries a guarantee. Breaking it changes observable behaviour for a named observer.

| Guarantee | Carried by | What breaks if it is broken | Who observes it |
|---|---|---|---|
| **Publication atomicity** — the aggregate rows, the revision bump, the `package_data_state`, and `complete_publication` commit once or not at all | B3 single transaction; one `await db.commit()`; `except BaseException: await db.rollback(); raise` | A partial publication: aggregate rows committed without the revision bump, or a revision bumped with rows rolled back; a reader sees a "new revision" whose data is stale or half-written. A crash mid-flush would leave rows with no completed batch. | The dashboard reader (wrong/absent data at a claimed revision); the reconciler (settlement of a batch that looks completed but is not); the operator watching `published_revision`. |
| **Idempotency of a repeated Load** — re-applying the same logical publication does not duplicate rows or double-count silently, and a retried attempt never double-commits | B7/B8 unique `(dashboard_id, graph_id, dims)` identity ⇒ upsert, not insert-dup; the execution claim + `enter_publication`/`complete_publication` CAS fences an attempt; a crashed attempt rolls back | Drop the unique identity and a repeated write inserts duplicate rows; drop the CAS and a retried attempt publishes twice. | Row counts (`677,349` invariant), the revision number, `complete_publication` result shape, the additive metric totals. |
| **APPEND additive semantics** — a managed APPEND of a conflicting key combines additively (measure sums, observation counts, pair sums, `eligible_facts`, coverage) exactly | B7 `_merge_additive_chunk` + `merge_additive_metrics`; `validate_additive_metrics` on every incoming row | A REPLACE would overwrite a stored sum with the last delta (data loss); skipping `validate_additive_metrics` would admit a value/observed-count mismatch and corrupt every later additive merge of that key. | Every downstream additive figure (sums, counts, coverage) and the reader's value/count invariant. |
| **Canonical `dims` identity** — one logical dimension tuple is one stored row, and the bytes PostgreSQL indexes are the bytes stored | B6 `_canonicalize_dims` at the write surface; B8 conflict target `((dims)::text)` | If the canonicalisation used by the conflict target differs from the stored value, the same logical row is written twice (one per key spelling), the additive merge reads the wrong stored row, and the read path's filter match breaks (an `int` `1` and a `float` `1.0` become two categories). | Row counts, additive totals, filter-option values, every filtered read. |
| **No partial artefact** — an over-budget `dims`, a missing graph, or a malformed value is refused before any destructive write | B5 `_validate_aggregates` / `_validate_graphs_exist` before the delete/upsert; `DimensionWidthExceededError` before any delete | A refusal after the `clear_old` delete leaves the dashboard empty with the old rows gone and the new rows refused. | Operator seeing a cleared dashboard after a rejected import; the batch's failure detail. |
| **No partial publication on refusal** — any refusal rolls back the whole attempt and settles through the owned failure path | B3 `except BaseException: await db.rollback(); raise`; the worker's settlement handler | A caught-and-swallowed refusal would leave the transaction half-applied or the batch stuck. | The batch status (failed vs completed), the reconciler, the operator. |

**The gate query's guarantee.** `graphs_empty_at_start` is proved once per publication, inside the advisory-locked transaction, that a graph held **zero** stored rows at transaction start. It licenses skipping the additive stored-row probe: because the managed publisher and the legacy rebuilder both take `dashboard_rebuild_lock_key` for their whole transaction, no concurrent writer can insert a row for this dashboard between the proof and the flushes. Breaking that lock discipline (a writer that touches `aggregated_data` for the dashboard without the key) makes the skip unsafe: a graph that was empty at start could receive a concurrent row, and the additive merge for it would be skipped, silently losing that row's contribution. The invariant is "all writers take the key", not "the graph happens to be empty now".

---

## 3. Coupling

**Changes that must land together (cannot be reviewed separately):**

- **`PUBLICATION_ROWS_PER_WRITE` ↔ `StorageManager.ROWS_PER_STATEMENT` ↔ the JSONB document size.** The publication ceiling is asserted below the statement bound so every coalesced flush is one bounded statement. Raising the flush size to reduce statement count without checking `ROWS_PER_STATEMENT` and the bind-document size turns one flush into two statements or an oversized document; the arithmetic and the test that pins it must move together.
- **`_canonicalize_dims` ↔ the conflict target `((dims)::text)` ↔ the read-path filter spelling.** The canonicalisation is shared with `db/repositories/aggregated_data_repo.py` via `utils/dimension_identity.render_dimension_scalar`. A writer-only normalisation splits categories and breaks filter matches; a change to the canonical form must move the writer, the conflict target, and the reader's filter rendering together.
- **`_merge_additive_chunk` ↔ `validate_additive_metrics` ↔ `merge_additive_metrics` ↔ the `__mkobi_coverage` contract.** The additive merge, the per-row value/count validation, and the stored coverage object are one semantics. Changing how metrics combine without changing the validation (or vice versa) admits rows that later merges refuse or silently mismatches counts.
- **`graphs_empty_at_start` ↔ `dashboard_rebuild_lock_key` ↔ the only-writers-take-the-key invariant.** The probe-skip is only sound while the managed publisher and the legacy rebuilder are the only `aggregated_data` writers and both take the advisory key. Any new writer path is a coupled change.
- **`store_ms`/`options_ms`/`overlap_ms` boundaries ↔ `docs/03-processing/processing-api.md#managed-batch-stage-and-timing` ↔ `docs/06-backend/logging.md`.** If a change moves a timer boundary or a stage-event field, the stage contract and the logging page must move in the same delivery.

**Changes that can be reviewed separately:**

- A pure Python memoisation of canonical `dims` within `_write_set_based`/`_merge_additive_chunk` (same output, fewer recomputations) does not move the conflict target or the stored bytes, and can be reviewed on its own as long as a test proves the canonical text is byte-identical.
- An index addition/removal is reviewable on its own **only** against the accepted read-path gates (the coverage/refusal cases, `TestAggregateRowCaps`, and the T2 read-regression protocol) and the migration index policy; without that evidence it is not separable.
- The per-flush staging read (`iter_prepared_graph_chunks`) is separable from the write path: it is preparation-owned output consumed graph-contiguously, so its cost can be optimised without touching `save_aggregates`.
- `rebuild_options` is separable (its timer is outside `store_ms`), provided the option vocabulary it produces is unchanged.

---

## 4. Future debt

| Pressure | What fails first |
|---|---|
| **More templates** (more graphs, wider `dims`) | The canonical `dims` per row grows toward `MAX_CANONICAL_DIMS_BYTES` (1 KiB); the unique index on `((dims)::text)` grows with it (already the single largest relation — see §6). More templates also mean more expression indexes (`dims->>'audience'`, `dims->>'date'`) if each new template adds dimension access paths. The option-cardinality refusal (`max_filter_dim_values`) is the first hard limit that triggers. |
| **More rows** | Index maintenance is super-linear in the accumulated table: the unique `dims::text` btree is already ~1.3 GiB against `shared_buffers = 128 MB`, so every insert is a random-IO index probe. As the table grows, per-flush `execute_ms` rises (the corpus ramp in §6 is the early shape of that curve). `PUBLICATION_ROWS_PER_WRITE` bounded flushes keep the statement safe but not the index cost. The `max_aggregate_rows` budget is the first ceiling that refuses, but the *cost* ceiling arrives before it. |
| **A concurrent import** | Two publications for the same dashboard serialise on `dashboard_rebuild_lock_key` (good: no interleaved rows), but two publications for *different* dashboards do **not** block on that key, and both write the same unpartitioned `aggregated_data` table and its global indexes. They contend on the index pages and the DB's single CPU (`db` cgroup is 1.0 CPU), so wall time inflates and the additive/`graphs_empty_at_start` proofs remain per-dashboard-correct but throughput collapses. The queue's single shared slot and admission gate bound this only if used. |
| **Crash recovery** | A crash mid-publication rolls the one transaction back, so no partial rows survive (good). The residual risk is the lease/reconciler: the attempt settles as failed and may be retried up to `max_attempts`; a retried attempt re-prepares and re-publishes. The `graphs_empty_at_start` proof is recomputed per attempt, so correctness holds; the cost is a full re-run. If the crash happens after `complete_publication` but before commit, the whole transaction rolls back and the batch is re-driven. |
| **A restore during a load** | A `pg_restore`/`pg_dump` concurrently with a publication reads a consistent snapshot but competes for the DB's single CPU and the disk; more importantly a *restore into this database* while a publication holds `dashboard_rebuild_lock_key` and an open transaction either blocks or, if forced, discards the in-flight publication. The advisory key is per-dashboard, so a restore of another dashboard is not excluded by it. Operator guidance, not code, owns this today. |

---

## 5. Assumptions and invalidators

**Assumptions the current design rests on:**

| # | Assumption | Invalidated by |
|---|---|---|
| A-1 | The managed publisher and the legacy rebuilder are the **only** writers of `aggregated_data`, and both hold `dashboard_rebuild_lock_key` for their whole transaction. | Any new code path that writes `aggregated_data` for a dashboard without taking that key. |
| A-2 | `_canonicalize_dims` produces the exact byte text PostgreSQL evaluates for `((dims)::text)`. | A change to canonicalisation on one side only, or a PostgreSQL JSONB text rendering change. |
| A-3 | Every incoming managed row carries additive primitives and passes `validate_additive_metrics` against its coverage. | A template that stores a derived (non-additive) value, or a producer that emits a value without its observation count. |
| A-4 | The prepared chunk stream is graph-contiguous, so a buffer never straddles two graphs. | A change to the merge/prepare ordering that interleaves graphs. |
| A-5 | `shared_buffers = 128 MB` and `work_mem = 4 MB` with `jit = off`; the DB has 1.0 CPU. | A deployment that lowers these, or that raises them as a "remedy" (forbidden by `PERF-R3`). |
| A-6 | The worker has 0.5 CPU / 512 MiB and the table's global indexes fit the *working set* well enough that per-flush cost is dominated by index maintenance, not swap. | More rows/templates that push the index working set past what the DB container can cache, or a memory-limit cut. |
| A-7 | A batch's `eligible_rows == applicable_rows` and `output_limit` is truthful (`PERF-R2`). | Any sampling/truncation/limit change. |
| A-8 | `options_ms`/`overlap_ms` are measured outside `store_ms`, and `store_ms` starts at the gate query and ends before `store_prepared` returns. | A timer-boundary change in `publish_prepared`. |

**Invalidators to watch (conditions that would make this audit or its split wrong):**

- The stored row count on the corpus is not `677,349` (the identity/completeness guards moved).
- The flush count is not the measured value (the per-graph remainder changes it; the "85" derived figure is an approximation — the measured count is 89 in the sample run, §6).
- The upsert no longer targets `((dims)::text)` or the index set changes without a re-measure.
- The migration index policy or the four frozen gate artefacts are edited (they are frozen to `df0d98c9`).
- The DB or worker envelope is changed (a resource increase is a `PERF-R3` violation and invalidates comparability).

---

## 6. The measured split (A4)

### 6.1 Environment manifest (recorded before the first measured run, A5)

The measurement re-establishes, and records here, the environment `PERF-01` accepted. It is the reproducibility contract for the split; deviations are listed with their reason.

| Item | Recorded value (measured at run time) |
|---|---|
| Revision | `5a6fafe7` (`HEAD` of the measurement tree) |
| Host | AMD Ryzen 7 250 w/ Radeon 780M; 8 physical / 16 logical CPUs; 16,405,360,640 bytes RAM |
| Docker / Compose | Docker server 29.9.2; Docker Compose v5.6.1 |
| Images (built at this revision) | `mkobi/app:local-mkobi-neon-pixel-926ae853` = `e238fa402220`; `mkobi/rq-worker:local-mkobi-neon-pixel-926ae853` = `2b71c16065cd`; `mkobi/migrate:local-mkobi-neon-pixel-926ae853` = `8cb42731da4a` |
| Worker cgroup | `Memory=536870912` (512 MiB), `MemorySwap=1073741824`, `NanoCpus=500000000` (0.5 CPU) — read from `/sys/fs/cgroup/memory.max` = `536870912` and `cpu.max` = `50000 100000` |
| app / db cgroup | each `Memory=1073741824` / `MemorySwap=2147483648` / `NanoCpus=1000000000` (1.0 CPU) |
| redis cgroup | `Memory=268435456` / `MemorySwap=536870912` / `NanoCpus=500000000` |
| PostgreSQL | 19.0 (Debian 19.0-2.pgdg12+1); `shared_buffers=16384` (128 MB), `work_mem=4096` kB, `effective_cache_size=524288` (4 GB), `jit=off`, `max_connections=100`, `shared_preload_libraries` empty (`pg_stat_statements` is **not** preloaded, so server-side per-statement time is taken from `EXPLAIN (ANALYZE, BUFFERS)`, not `pg_stat_statements`) |
| Corpus | 11 `.csv.gz` members, `34,220,706` compressed bytes; per-member SHA-256 recorded in `.ai/tmp/386/manifest.txt`. Matches the recorded `PERF-01` corpus exactly |
| Accepted policy (worker env) | `MANAGED_BATCH__MAX_TOTAL_EXPANDED_BYTES=536870912`, `MANAGED_BATCH__MAX_AGGREGATE_ROWS=1400000`, `MANAGED_BATCH__JOB_TIMEOUT_SECONDS=3600`; other managed keys at their shipped defaults (`MAX_INTERMEDIATE_BYTES=134217728`, `MAX_MEMBER_EXPANDED_BYTES=104857600`, `MAX_TOTAL_COMPRESSED_BYTES=536870912`, `MAX_MEMBER_COMPRESSED_BYTES=104857600`, `CHUNK_ROWS=2000`) |
| Sample figures on this corpus | `1,044,533` source / `886,198` eligible / `158,335` excluded / `677,349` stored aggregate rows; `published_revision` increments once; `8` graphs |

**Measurement protocol (reused verbatim from `PERF-01`).** One fresh disposable `theiss` dashboard per run (`POST /dashboards/packages/theiss/apply`); one managed batch of eleven members declared `extension: "csv.gz"`, uploaded sequentially, finalized, polled to terminal; one process, one attempt. The corpus import is the **manual measurement protocol**, not a test; its corpus checksum, policy and cgroup readings above are the reproducibility contract.

**Deviations, with reason.** The host was *not* quiet: other worktrees were running test processes concurrently for part of the window (host `% Processor Time` sampled between 54 % and 96 %). This violates the plan's "exclusive host window" ideal. One run (run 2) was therefore abandoned as contended: every component, including the pure-Python timers that cannot be affected by the database, inflated roughly five- to ten-fold, which is the signature of CPU starvation rather than of the workload. The runs that are reported were taken in the quieter sub-windows and are noted per run; the spread they produce is the significance threshold and already reflects the residual host concurrency. No resource limit was raised and the envelope above is unchanged.

### 6.2 Route used to obtain the split

Two sanctioned routes were combined, and named as the task requires:

- **Route 3 — temporary instrumentation, reverted before the checkpoint.** `store_prepared` and `StorageManager.save_aggregates`/`_write_set_based`/`_merge_additive_chunk` were instrumented with `time.perf_counter()` spans that aggregate per-flush component times and append one JSON line per flush to a sink under the app data volume. The instrumentation writes nothing unless the sink is reachable; it is reverted before the A6 checkpoint and the revert is proven by `git diff --quiet -- src tests alembic`. This produced: staging read, worker assembly, per-row validation, additive merge, key rendering, document assembly, the upsert client round-trip, lease renewals, the gate query, the per-flush distribution and the total `store_ms`.
- **Route 1 — DB-side evidence.** `EXPLAIN (ANALYZE, BUFFERS)` on the real upsert shape and on disposable clone tables that differ only in their index set (the index-maintenance diagnostic); `pg_stat_user_indexes` tuple counts; index and table sizes. This separates the *server* execution and the *index maintenance* from the *client* round trip, which route 3 alone cannot do.

<!-- SPLIT_TABLES_PLACEHOLDER -->

### 6.3 Three measured runs

Three complete eleven-archive imports at the same policy and envelope produced the full `store_ms` decomposition. (A fourth attempt, run 2, was abandoned as host-contended before publication completed and is excluded; see 6.1.) Each run stored exactly `677,349` rows over `8` graphs and incremented `published_revision` from `0` to `1`. The **absolute** magnitudes differ by ~6× because the host CPU was concurrently loaded by other worktrees (host `% Processor Time` 54–100 %); the **share** each component takes of `store_ms` is stable to a few percentage points across the three runs, which is the reproducible result Phase A establishes.

Absolute component times (ms):

| Component | run 1 | run 3 | run 4 | median | range | spread % |
|---|---:|---:|---:|---:|---|---:|
| **`store_ms`** | **239,810.7** | **1,182,801.0** | **1,408,890.6** | **1,182,801.0** | 239,810.7 – 1,408,890.6 | 98.84 |
| gate query (`graphs_empty_at_start`) | 3.0 | 21.4 | 13.8 | 13.8 | 3.0 – 21.4 | 134.1 |
| staging read + record construction (`iter_prepared_graph_chunks` off-thread) | 85,713.5 | 470,730.3 | 525,483.9 | 470,730.3 | 85,713.5 – 525,483.9 | 93.42 |
| worker dict assembly (`store_prepared` list building) | 4,724.4 | 11,325.3 | 14,808.7 | 11,325.3 | 4,724.4 – 14,808.7 | 89.04 |
| **flush total** (`save_aggregates`, 89 flushes) | 140,744.1 | 671,680.6 | 833,120.8 | 671,680.6 | 140,744.1 – 833,120.8 | 103.08 |
| — `_validate_aggregates` (dims budget, type guards) | 14,140.3 | 84,180.8 | 92,671.6 | 84,180.8 | 14,140.3 – 92,671.6 | 93.29 |
| — `_validate_graphs_exist` | 479.6 | 1,102.5 | 1,154.8 | 1,102.5 | 479.6 – 1,154.8 | 61.25 |
| — additive merge total (`_merge_additive_chunk`) | 42,694.9 | 219,767.1 | 265,570.2 | 219,767.1 | 42,694.9 – 265,570.2 | 101.41 |
| — — `validate_additive_metrics` (per row) | 23,192.8 | 133,601.2 | 157,615.8 | 133,601.2 | 23,192.8 – 157,615.8 | 100.62 |
| — — key rendering (`_aggregate_key`, canonicalise+`json.dumps`) | 19,008.5 | 84,146.6 | 105,918.7 | 84,146.6 | 19,008.5 – 105,918.7 | 103.28 |
| — — stored-row probe (`_existing_metrics_by_key`; skipped here) | 483.1 | 1,993.1 | 2,006.8 | 1,993.1 | 483.1 – 2,006.8 | 76.45 |
| — document assembly (`_canonicalize_dims`) | 12,099.9 | 54,105.5 | 56,286.2 | 54,105.5 | 12,099.9 – 56,286.2 | 81.67 |
| — **upsert client round-trip** (`db.execute`, one statement/flush) | 69,970.5 | 307,745.1 | 411,595.3 | 307,745.1 | 69,970.5 – 411,595.3 | 111.01 |
| — lease renewals inside flush | 686.4 | 2,167.3 | 2,900.0 | 2,167.3 | 686.4 – 2,900.0 | 102.13 |
| unattributed remainder (loop renews, event loop, admit, emit I/O) | 8,625.8 | 29,043.3 | 35,463.4 | 29,043.3 | 8,625.8 – 35,463.4 | 92.41 |

Shares of `store_ms` (%) — the reproducible quantity:

| Component | run 1 | run 3 | run 4 | median share |
|---|---:|---:|---:|---:|
| staging read + record construction | 35.74 | 39.80 | 37.30 | **37.30** |
| **Python write-side assembly + validation** (`validate` + `addval` + `key` + `doc`) | 28.55 | 30.10 | 29.29 | **29.29** |
| worker dict assembly | 1.97 | 0.96 | 1.05 | 1.05 |
| **DB upsert round-trip** (`execute`) - **not** pure server time: ~25.7 % of this span is the client-side JSON encode on the worker (~7.5 % of `store_ms`; see section 3), so server execution is ~21.7 % and every figure that reads this row as server time inherits the error | 29.18 | 26.02 | 29.21 | **29.18** |
| DB probes (`graphs_exist` + stored-row probe) | 0.40 | 0.26 | 0.22 | 0.26 |
| lease renewals (inside flush) | 0.29 | 0.18 | 0.21 | 0.21 |
| gate query | 0.001 | 0.002 | 0.001 | 0.001 |
| unattributed remainder | 3.60 | 2.46 | 2.52 | 2.52 |

### 6.4 Reconciliation and the dominant terms

`store_ms = gate + staging + worker assembly + Σ(flush) + remainder`. For run 1: `3.0 + 85,713.5 + 4,724.4 + 140,744.1 = 231,185.0 ms`; `store_ms − 231,185.0 = 8,625.8 ms` (3.60 %) is the explicitly unattributed remainder (loop-level lease renewals — two per chunk read — plus event-loop scheduling, the `admit` buffering, and the per-flush timing-sink write). Inside `Σ(flush)`, the sub-components account for `140,071.6 ms`; the remaining `672.5 ms` (0.28 %) is per-flush bookkeeping. Nothing is assigned by guess.

The publication is therefore **not** dominated by one term at corpus scale; it is split across three first-order costs:

1. **Staging read + record construction — ≈ 37 % of `store_ms`.** The `next_chunk` off-thread read runs `pl.scan_parquet` + `CSVLoader.checked_batches` + per-row `iter_rows(named=True)` + `aggregate_record(...)` (including `__mkobi_coverage`). This is Polars decode plus per-row Python record construction, on the critical path because the reader is shielded and awaited sequentially.
2. **DB upsert round-trip — ≈ 29 % of `store_ms`.** One `INSERT … ON CONFLICT DO UPDATE` per flush (89 statements). This is where **index maintenance lives** (see 6.6).
3. **Python write-side assembly + validation — ≈ 29 % of `store_ms`.** Per row, `_canonicalize_dims` + `json.dumps` runs up to three times (dims byte-budget check in `_validate_single_aggregate`, `_aggregate_key` rendering, and the document's `dims`), `validate_additive_metrics` parses the metrics/coverage, and the worker builds the per-row dict. The `validate`/`key`/`doc` lines (18.9 % of store) are canonicalise+serialise passes; `addval` (9.7 %) is the value/count validation a correct ADDITIVE store cannot skip.

`options_ms` and `overlap_ms` are outside `store_ms` and are not part of this split (they are reported by the stage event separately; `overlap_ms` was ~10 ms and `options_ms` sub-second on the `PERF-01` baseline, and both were measured outside the timer in every run here).

### 6.5 Per-flush distribution and the bimodality question

There are **89 flushes**, not the derived 85 (`677,349 / 8,000 ≈ 84.7`): the buffer flushes at each graph boundary, so the eight graphs add remainder flushes. The per-flush `flush_ms` for run 1 (the least-contended run) is:

`145, 243, 345, 453, 681, 881, 968, 996, 1003, 1049, 1097, 1101, 1104, 1126, 1128, 1135, 1140, 1142, 1144, 1145, 1168, 1220, 1233, 1235, 1237, 1249, 1260, 1264, 1275, 1311, 1312, 1315, 1323, 1324, 1330, 1335, 1345, 1354, 1361, 1362, 1373, 1373, 1375, 1378, 1399, 1413, 1418, 1422, 1438, 1483, 1486, 1487, 1512, 1523, 1539, 1586, 1643, 1644, 1683, 1688, 1726, 1740, 1796, 1802, 1805, 1813, 1889, 1969, 1973, 2088, 2092, 2097, 2100, 2184, 2202, 2214, 2284, 2292, 2293, 2427, 2466, 2596, 2600, 2803, 2824, 2884, 3112, 3185, 3783`
(sorted; `min 145`, `p50 1,399`, `p90 2,427`, `p99 3,185`, `max 3,783`, `mean 1,581` ms).

**Bimodality answer: the fixture-scale bimodality does not reproduce as two discrete modes at corpus scale.** The recorded fixture-scale observation was two classes, `1.4–1.6 s` and `3.1–3.7 s` per write. At corpus scale the flush durations form one continuous, right-skewed distribution spanning exactly those values: the `1.4–1.6 s` band is the median region and the `3.1–3.7 s` band is the upper tail; the small `145–881 ms` values are the graph-boundary remainder flushes (and the first flushes against an emptier page cache). The sequence is not monotone: per-flush `execute_ms` correlates **negatively** with cumulative rows within run 1 (`Pearson r = −0.285`; first-quartile mean 1,034 ms vs last-quartile 770 ms), so there is no within-publication "slow mode" that switches on at a row threshold — the variation is the ordinary tail of index maintenance and page-cache pressure against the growing `aggregated_data` relations. The "slow class" of fixture scale is the tail of this single distribution, not a second regime. The full distribution above is the observation that discharges the "explain or record not reproduced" requirement.

### 6.6 Statement and index evidence — where the DB term goes

**The table is the cost centre, and the index maintenance inside it is first-order.** The retained volume held the corpus after the accepted run, so its relation sizes were measured directly and the clone experiment reused it.

Index/table sizes (measured on the retained `aggregated_data`, which at the time held the three `PERF-01` baseline dashboards plus this session's rows — ~4.3 M rows), and index scans since the statistics were reset:

| Relation | Size | `idx_scan` | Note |
|---|---:|---:|---|
| `uq_aggregated_data_dashboard_graph_dims` (`(dashboard_id, graph_id, ((dims)::text))`, **the conflict target**) | **1,676 MB** | 4,739,328 | unique btree; the arbiter probed on every upsert |
| `idx_aggregated_data_dims_gin` (GIN on `dims`) | 107 MB | **0** | maintained on every write, never scanned since reset |
| `aggregated_data_pkey` (`id`) | 92 MB | 0 | btree on bigint |
| `idx_aggregated_data_dashboard_graph_date` (`dims->>'date'`) | 43 MB | 804 | used by reads |
| `idx_aggregated_data_dashboard_graph` (`dashboard_id, graph_id`) | 35 MB | 0 | |
| `idx_aggregated_data_dashboard_graph_audience` (`dims->>'audience'`) | 35 MB | 635 | used by reads |
| `idx_aggregated_data_graph_id` | 31 MB | 34 | |
| `idx_aggregated_data_dashboard_id` | 31 MB | 179 | |

**The one-flush statement (captured, `EXPLAIN (ANALYZE, BUFFERS)`).** The upsert is `INSERT INTO aggregated_data (dashboard_id, graph_id, dims, metrics) SELECT … FROM jsonb_to_recordset($2::JSONB) ON CONFLICT (dashboard_id, graph_id, ((dims)::text)) DO UPDATE SET metrics = excluded.metrics`. For an 8,000-row flush against the full index set the plan reports `Conflict Arbiter Indexes: uq_aggregated_data_dashboard_graph_dims`, `Tuples Inserted: 8000`, `Conflicting Tuples: 0` (a fresh graph inserts only; the additive probe was skipped because `graphs_empty_at_start` covered all eight graphs), `Buffers: shared hit=179460 read=1070`, `Execution Time: 2,510 ms` (measured while the host was saturated, so a *server-side upper-bound shape*, not a run-1-comparable number).

**Index-maintenance clone diagnostic (labelled diagnostic; nothing shipped).** The same 677,349-row publication workload was replayed into disposable scratch tables that differ only in which indexes they carry, back-to-back under identical conditions. Server `Execution Time` of the bulk insert:

| Variant | Indexes carried | Execution time | Δ from FULL | Share of FULL |
|---|---:|---:|---:|---:|
| **FULL** | PK + 5 secondary + GIN + unique | 367,597.9 ms | — | 100 % |
| **NO-GIN** | PK + 5 secondary + unique (GIN dropped) | 167,004.8 ms | GIN = **200,593.2 ms** | **54.6 %** |
| **NO-SECONDARY** | PK + unique only | 90,322.1 ms | 5 secondary btrees = 76,682.7 ms | 20.9 % |
| **NO-INDEX** | PK only | 75,730.8 ms | unique = 14,591.3 ms; heap+PK+WAL = 75,730.8 ms | 20.6 % |

Reading the deltas: **index maintenance is ~79.4 % of the insert** (`FULL − NO-INDEX = 291,867.1 ms`), and within it the **GIN on `dims` is the single largest component at ~54.6 % of the whole insert** — roughly 2.6× the five secondary btrees combined and ~13× the unique btree *in a fresh build*. The unique `((dims)::text)` btree is only ~4.0 % of a *fresh* build, but that is a **lower bound**: a fresh clone builds its btree into a growing, cache-resident structure, whereas the live publication inserts randomly into a 1.68 GB btree against `shared_buffers = 128 MB`, whose random-IO cost the fresh-build clone cannot reproduce. So the honest attribution of the ~29 % `execute` share is: the majority is index maintenance, and the GIN is the largest provably-maintained index; the 1.68 GB unique btree is the largest *relation* and the binding constraint for the "more rows" debt (§4), even though its fresh-build share is small.

Two caveats, stated because they bound the claim: the clone times are inflated by the same host contention as runs 3–4 (the one-flush upsert measured 2,510 ms versus a run-1 flush `execute` of ~0.8 s), so only the *ratios* are used; and `idx_scan = 0` for the GIN is measured since the database container started and reflects that no dashboard read executed in that window — it is strong evidence that the write path carries the GIN for no measured read return, **not proof** that no read ever uses it. The read-path gates are the proof that would license removing it (§7, candidate 1).

### 6.7 Peak worker RSS

Peak worker memory was sampled from a **single** sampler writing `.ai/tmp/386/worker-rss-sampler.txt`, at a **3 s target interval**, reading `docker stats` `MemUsage` (the baseline-comparable figure, `memory.current` minus inactive file) and cgroup `memory.stat` `anon`/`file`/`swap` (bytes). It covers runs 3–4 (`11:42:01Z`–`12:35:29Z`, 700 samples; run 1 preceded the sampler). The accepted baseline's 405.7 / 430.5 MiB was likewise sampled at ~2–3 s, so the method is comparable.

| Metric | Peak | Note |
|---|---:|---|
| `docker stats` MemUsage | **405.2 MiB / 512 MiB** | at `12:04:05Z` |
| cgroup `anon` RSS | **411.3 MiB** | at `12:02:24Z` |
| `file` (page cache) | 176.1 MiB | charged to the cgroup, not process RSS |
| swap | **0.0 MiB** | no swap used |
| mean anon / p95 anon | 204.8 / 259.4 MiB | |

The worker stayed **inside the 512 MiB ceiling** (peak anon 411.3 MiB ≈ the accepted 430.5 MiB, and no swap). The cgroup `memory.peak` read per run is `536,870,912` bytes for every run, but that counter includes page cache (`file` up to 176 MiB); the process RSS is the 405–411 MiB above. No limit was raised.

---

## 7. Ranked candidate list (A7)

Ranked by **measured effect per unit of risk**, not novelty. "Measured share" is from §6; "arithmetic" is derived from the measured components and labelled as such.

**1. Drop (or replace) the GIN index `idx_aggregated_data_dims_gin` if the read path does not require it.**
- *Mechanism:* the GIN on `dims` is maintained on every inserted row but was never scanned since statistics reset; remove it (or narrow it) so the write stops maintaining it.
- *Measured effect + arithmetic:* GIN maintenance is **54.6 % of the DB insert** (`FULL 367,597.9 ms − NO-GIN 167,004.8 ms = 200,593.2 ms`). The DB round-trip is ~29.2 % of `store_ms`; if the GIN is ~55 % of that insert, removing it removes on the order of **0.55 × 0.79 ≈ 43 % of the server insert time**, i.e. a first-order fraction of the ~29 % `execute` share (bound: the server portion of `execute`; the client protocol overhead is unaffected). This is the largest measured single object.
- *Adoption cost:* a migration dropping the index plus proof the read path does not depend on it; must follow `docs/09-database/migration-index-policy.md` (out-of-band build/drop on a populated table) via a planner-authored task, and stay byte-identical to `df0d98c9` on the frozen policy page.
- *Blast radius:* the **read path** — if any managed query uses JSONB containment (`@>`/`?`/`?|`) on `dims`, the GIN is load-bearing; completeness/coverage are not endangered but read latency could regress.
- *Verification:* the three named coverage/refusal cases in `tests/dashboard_packages/test_dashboard_query_coverage.py`, `tests/test_aggregate_row_caps.py::TestAggregateRowCaps`, and the T2 protocol (`duration_ms`/payload vs `df0d98c9`); `EXPLAIN` of every managed read showing it did not switch to a worse plan.
- *Falsifier:* any read regression under T2, or any managed read whose plan depends on the GIN.

**2. Canonicalise `dims` once per row and reuse it (remove redundant Python passes).**
- *Mechanism:* today `_canonicalize_dims` + `json.dumps` runs up to three times per row (dims byte-budget check, `_aggregate_key`, and the document's `dims`). Canonicalise once at the caller and thread the canonical dict/serialised key through `_validate_single_aggregate`, `_aggregate_key`, and `_write_set_based`.
- *Measured effect + arithmetic:* the canonicalise/serialise components are `validate 5.90 % + key 7.93 % + doc 5.05 % = 18.9 %` of `store_ms` (run 1: `14,140.3 + 19,008.5 + 12,099.9 = 45,248.7 ms`). Removing two of three passes saves a bounded fraction of that; a conservative **8–13 % of `store_ms`** (derived, pending Phase D measurement).
- *Adoption cost:* small; all inside the write path, no schema, no migration.
- *Blast radius:* canonical `dims` identity (A-2) — the stored bytes and the `((dims)::text)` key must remain byte-identical.
- *Verification:* a golden test asserting `octet_length(canonical_dims::jsonb::text)` and the stored `dims` are byte-identical to today for a representative row set; identical `677,349` rows; T1.
- *Falsifier:* any byte difference in the conflict key or stored `dims`, or a row-count change.

**3. Vectorise / streamline the staging read and record construction.**
- *Mechanism:* `iter_prepared_graph_chunks` builds each record one at a time (`iter_rows(named=True)` + `aggregate_record` + coverage). Replace with columnar construction (`frame.to_dicts()` batching) and defer coverage assembly, keeping the identical record output.
- *Measured effect + arithmetic:* staging is **35.7–39.8 % of `store_ms`** (run 1: 85,713.5 ms). A 30–50 % cut is **≈ 11–20 % of `store_ms`** (derived; the split cannot separate Polars decode from Python record construction without a further instrumented run).
- *Adoption cost:* medium; touches the prepared-record producer, which is shared with preparation.
- *Blast radius:* prepared-record semantics and the `__mkobi_coverage` contract.
- *Verification:* byte-identical prepared records and `677,349` stored rows; T1.
- *Falsifier:* any record or coverage difference.

**4. Drop unused / redundant secondary btree indexes.**
- *Mechanism:* `idx_aggregated_data_graph_id` and `idx_aggregated_data_dashboard_id` are largely covered by `idx_aggregated_data_dashboard_graph` and had tiny `idx_scan` counts; the five secondary btrees cost **20.9 % of the insert** (`NO-GIN 167,004.8 − NO-SECONDARY 90,322.1 = 76,682.7 ms`).
- *Measured effect + arithmetic:* up to the full 20.9 % of the insert if all five were removable (they are not); realistically **≈ 3–8 % of `store_ms`** for the provably-unused ones (derived).
- *Adoption cost:* migration; read-path and FK verification.
- *Blast radius:* read path and foreign-key planning.
- *Verification:* read-path gates + T2; `EXPLAIN` of the reads that used each index before removal.
- *Falsifier:* a read that regresses or needs the index.

**5. Address the 1.68 GB unique `((dims)::text)` btree in the conflict key.**
- *Mechanism:* the unique index key is the full canonical `dims` text (up to 1 KiB/row); replace it with a fixed-width digest (`(dashboard_id, graph_id, dims_hash)`, collision-checked) so the arbiter index is small and cache-resident.
- *Measured effect + arithmetic:* only ~4.0 % in a *fresh* build, so this is **not** justified by the clone number alone (derived: it is a lower bound). Its value is the **"more rows" debt** (§4): the 1.68 GB relation is the binding growth constraint against `shared_buffers = 128 MB`, and its random-IO cost on the populated table is the unmeasured part of the `execute` share.
- *Adoption cost:* high — schema change to the canonical identity, migration, read-path and completeness proof.
- *Blast radius:* canonical `dims` identity, the conflict target, and every reader that relies on `dims`.
- *Verification:* identity golden tests, read-path gates, T2, `tests/test_migration_index_policy.py`.
- *Falsifier:* any identity change, or a demonstrated read regression.

**Do not take.** (a) Raising the worker/CPU/memory, the job deadline, or any cap/budget (`PERF-R3`). (b) Skipping, sampling or truncating `validate_additive_metrics` to save its ~9.7 % — it is the value/count invariant. (c) Reducing `PUBLICATION_ROWS_PER_WRITE`/coalescing to trade statement count for memory beyond the statement bound. (d) Reducing lease renewals: measured at ≤ 0.3 % (`flush_lease`) plus part of the 2.5–3.6 % remainder — negligible. (e) Any change that drops the GIN without the read-path gates proving no dependence, or touches atomicity/idempotency/completeness/APPEND semantics.

---

## Attributed correction (Phase C, 2026-12-12)

Appended after the audit. The audit's text above is Phase A's and is left as written; where it disagrees with this section, this section governs, and §7's ranked list is superseded rather than amended. Sources, cited as claims and re-checked against the tree: `.ai/research/386-publication-validation.md` (Phase C) and the three independent Phase B lane reports `.ai/research/386-publication-research/lane-1.md`, `.ai/research/386-publication-research/lane-2.md`, `.ai/research/386-publication-research/lane-3.md`. No new measurement is introduced here.

### 1. Two candidates are withdrawn, not de-ranked

**Ranked candidate 1 — "drop (or replace) the GIN index" — is withdrawn.** No gate `386` names can license it. The presence predicate that would read the GIN is never issued for a package-bound dashboard (`data_service.py:702`, `dashboard_service.py:879`), and the T2 protocol carries no vocabulary-silent filter; a GIN regression is therefore invisible to every gate the task owns. A change no gate can judge is outside the licence. Its status is **not licensed**, which is not the same as "postponed".

**Ranked candidate 5 — "digest the unique `((dims)::text)` btree" — is withdrawn.** A digest arbiter (`md5`, `hashtextextended`, truncated `sha256`) trades injectivity for width. A collision silently merges two categories, and every later additive merge of that key then sums unrelated rows that no reader can audit; the guarded variant converts the corruption into a silently dropped row. `PERF-R2`'s exactness gate and DP-103's injectivity rule make it **forbidden**.

A de-rank would read as "postponed"; the correct statuses are "no gate could authorise it" (candidate 1) and "the exactness of the conflict key forbids it" (candidate 5). For candidate 1 the conclusion is unanimous across the three lanes; for candidate 5 lanes 2 and 3 propose the withdrawal explicitly and lane 1 refuses any smaller identity.

### 2. The GIN arithmetic is corrected

`54.6 %` is the GIN's share of the **clone insert** (`FULL 367,597.9 − NO-GIN 167,004.8 = 200,593.2 ms`) and is the only fraction that transfers. The audit's `0.55 × 0.79 ≈ 43 %` multiplies that share by the index-maintenance share of the same insert, counting the same time twice; the first-order ceiling is `0.546 × execute_share`. All three lanes catch the double count and restate the ceiling as ≤ 15.9 % of `store_ms`; lanes 1 and 2 discount part of the client-side encode (to ≤ 13.6 % and 10–13 %) but neither removes the measured 25.7 % of `execute`. Corrected one step further (§3), the server insert span is ≈ 21.7 % of `store_ms`, so the transferable ceiling is `0.546 × 21.7 % ≈` **11.8 % of `store_ms`** — not 43 %, not 15.9 %.

### 3. `execute_ms` is mislabelled: part of it is Python

The span the audit calls the "DB upsert round-trip" contains the client-side `json.dumps` of the 8,000-row document, executed inside the timed `await self.db.execute(...)` on the half-core worker. At `15.74 µs/row` that is ≈ **25.7 % of `execute`** and ≈ **7.5 % of `store_ms`**: Python time charged to the database. Every figure that treats `execute` as pure server time — the GIN share, any prefetch window, the index-maintenance attribution — inherits the error. Two of the three lanes repeat the mislabel; the third subtracts only part of it.

### 4. The 1.68 GB btree's cause is undiagnosed

The unique `((dims)::text)` arbiter is 1,676 MB over ≈ 4.3 M rows — ≈ 390 B/row against ≈ 204 B/row expected for a 132-byte canonical `dims` — so either the key is wider than expected or the relation is ≈ 2× bloated. The audit attributes the whole size to "more rows" without separating the two. One read-only query pair settles it: `SELECT avg(octet_length(dims::text)) FROM aggregated_data` and `SELECT * FROM pgstattuple('uq_aggregated_data_dashboard_graph_dims')` (fallback `pg_relation_size` plus `pg_stat_user_indexes.idx_tup_write`). **No key change is licensed by this audit.** If the diagnosis is bloat, `REINDEX CONCURRENTLY` is an operator action with no code change, and that is the successor's decision to take.

---

The licensed scope, the `no-go` precondition and the two register rows are stated in `.ai/research/386-publication-validation.md` §5–§6; `PERF-R4` and `PERF-R5` are ruled in `docs/00-overview/decision-register.md` in the commit that precedes this one.
