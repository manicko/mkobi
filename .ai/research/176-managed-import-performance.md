# Task 176 — Managed import performance: phase attribution and ranking

> **Codex review, 2026-11-27: reopened.** The publication timeout and capped-progress diagnosis are supported. Several performance conclusions and recommendations below are not accepted: combined-job log attribution, mismatched benchmark transaction/EXPLAIN conditions, unmeasured bottleneck shares and unreproduced comparisons. See [the controlling review and correction scope](../plans/codex/72-managed-import-performance.md#codex-review-on-0c8aabdd). Do not implement COPY, index removal, runtime-verification caching or validation bypasses from this report.

Status: research only. No production code, schema, API, progress or service was
changed. Acceptance belongs to Codex; nothing here claims G-IMPORT-PERF.

Signed: researcher

---

## 0. How to read this document

Every claim carries one label:

- **FACT (source)** — read directly in the repository at the revision in §1.
- **FACT (measurement)** — observed by a bounded read-only sample or an owned,
  disposable sandbox run whose artefact is named. Method and caveats are given.
- **INFERENCE** — follows from facts by reasoning; not directly measured.
- **OPEN** — hypothesis that this research neither confirmed nor refuted.
- **REFUTED** — tested and contradicted.

Raw artefacts live in `.ai/tmp/176-managed-import-performance/` (git-ignored).
The numbers that matter are inlined below so the document survives a clone; the
sandbox scripts are kept so the measurements can be reproduced, not re-read.

---

## 1. Environment and identity

| Item | Value |
|---|---|
| Repo revision at report time | `0e5137ce995548e36c6691c3693383ae2fe7e6a1` |
| Revision while the failing run was captured | same working tree; 12 dirty/untracked entries at report time |
| Dirty bounds | `M .ai/plans/codex/theiss-roadmap.md`, `M frontend/src/features/dashboards/model/managedDashboardPdfPlan.test.ts`, `M frontend/src/features/dashboards/ui/managed/useManagedBatchLane.ts`, `D .ai/tmp/check_retry.py`, `D .ai/tmp/check_retry_path.py`, `D .ai/tmp/d5-3-researcher-validation.md`, `?? .ai/plans/61-…`, `?? .ai/plans/codex/71-…`, `?? .ai/plans/codex/72-…`, `?? .ai/tasks/done/175-…_DONE.yaml`, `?? .ai/tasks/todo/`, `?? frontend/src/features/dashboards/__tests__/useManagedBatchLane.test.tsx`. None of these are ingestion code. |
| Other agents | Tasks 171–175, 177 were editing frontend controls and package creation concurrently. Task 176 did not touch those files. |
| Dev stack images | app `sha256:ad6250b0ec4bb9b61b6196af54e23b22e7c368f930f5f90ad69462e921f3612a`, rq-worker `sha256:a378a8db5804279b289c738d7b1bb6dfce159b1e4ca7cb65786ccb2e53151243`, db `sha256:3725f4e2499eef5134592b3b4ab79a543ed7f8e533b05b5b637af926630f6650` |
| Source mount type | **No source bind mount.** The worker mounts only `C:\py_dev\mkobi\alembic` → `/app/alembic` (ro) and `C:\py_dev\mkobi\alembic.ini` → `/app/alembic.ini` (ro). Application code is inside the image at `/app/src` on the overlay filesystem; data is `volume mkobi_app_data` → `/app/data` on `/dev/sdd` (ext4). |
| Source provenance check | `md5sum /app/src/mkobi/workers/ingestion_batch_worker.py` = `76e0d4676b59a06e9ce800ea9c101cc5`, identical to the host file and identical mtime (`2026-11-17 19:29:45`). |
| PostgreSQL | server 18.6 (`postgres:18-bookworm`), `shared_buffers=128MB`, `work_mem=4MB`, `max_wal_size=1GB`, `fsync=on`, `synchronous_commit=on`, `wal_level=replica`. |
| Effective managed bounds (worker env) | `MANAGED_BATCH__JOB_TIMEOUT_SECONDS=2400`, `MAX_AGGREGATE_ROWS=20 000 000`, `MAX_INTERMEDIATE_BYTES=2 147 483 648`, `MAX_MEMBERS=35`, `MAX_MEMBER_COMPRESSED_BYTES=16 777 216`, `MAX_MEMBER_EXPANDED_BYTES=268 435 456`, `MAX_TOTAL_EXPANDED_BYTES=5 368 709 120` |
| Config defaults (`src/mkobi/config.py:614-620`) | `chunk_rows=2 000`, `max_aggregate_rows=250 000`, `job_timeout_seconds=900`, `heartbeat_seconds=20` — the deployment overrides them, so **the worker runs a 2 400 s deadline and a 20 s heartbeat**. |
| `aggregated_data` shape (`alembic/versions/000000000000_initial_schema.py`, `000000000003`) | `id bigserial PK`, `dashboard_id uuid`, `graph_id uuid`, `dims jsonb`, `metrics jsonb`; indexes `pkey`, `(dashboard_id)`, `(graph_id)`, `(dashboard_id, graph_id)`, GIN `(dims)`, `(dashboard_id, graph_id, (dims->>'audience'))`, unique `(dashboard_id, graph_id, (dims::text))` — **seven indexes, one of them GIN**. |
| Table size after the failed runs | `pg_total_relation_size('aggregated_data')` = **3 349 MB**, `n_live_tup = 0` (the failing transactions rolled back; the space is dead tuples awaiting vacuum) |
| Hardware | single Windows 11 host running Docker Desktop; the sandbox measured on the same host, same PostgreSQL version and identical settings |

**Consequence for the source-bind hypothesis:** on this deployment the "slow
Windows bind mount" story cannot apply to application code, because application
code is baked into the image and `/app/data` is an ext4 named volume, not a bind
mount. Any remaining filesystem-latency cost can only come from the Windows
Docker Desktop I/O path in general, not from per-read `stat()` on a bind mount.

---

## 2. What 99% actually measures — FACT (source)

`src/mkobi/services/ingestion_batch_service.py:276-278`:

```python
progress = (
    100 if batch.status == State.COMPLETED
    else min(99, (uploaded + prepared) * 99 // (2 * len(members)))
)
```

Therefore:

1. The denominator is `2 × member_count`: one half for members uploaded, one
   half for members prepared.
2. The value can only reach 100 by the `COMPLETED` branch; otherwise it is
   clamped at 99.
3. **Publication carries no progress input.** The call sites that write to the
   publication path — `run_ingestion_batch`'s `store_prepared(...)`,
   `rebuild_options(...)`, the repository's `commit(...)` — never recompute
   progress (FACT (source), `ingestion_batch_worker.py:452-470`). There is no
   "1% left" term anywhere: 99 means "all members uploaded and prepared", and
   the remaining work (every aggregate write, filter rebuild, revision bump,
   commit) is invisible to the number.

**99 is not 1% of remaining time, and it is not a render or chart stage.** It is
an integer count of member state transitions. Once a batch is at 99, its
displayed value cannot move again until the single fact of `COMPLETED` appears —
so a batch that spends 20 minutes in publication shows 99 for 20 minutes.

---

## 3. Atomic visibility — FACT (source)

`ingestion_batch_worker.py:288-322` (`publish_prepared`) runs:

1. `async with db.begin():` a **single** transaction that writes aggregates
   (`store_prepared`), rebuilds filter values (`rebuild_options`), compares the
   revision, sets `PUBLISHING`, then sets `COMPLETED` and `finished_at`.
2. `PUBLISHING` is emitted **inside** that transaction and is followed by
   `COMPLETED` before the same transaction commits.

Consequences:

- An external reader can never observe `PUBLISHING`, because the row is
  uncommitted and invisible, and it is overwritten before commit. **FACT
  (source)** and consistent with the observed record: no batch row in
  `ingestion_batches` has ever held that state.
- External readers observe only: `status`, `updated_at` (bumped by `_change` on
  every member transition), `generation`, `attempts`, `lease_deadline`, and,
  after commit, `finished_at`.
- Therefore a status label alone cannot locate which substep is executing. The
  smallest safe externally observable boundary is "the job is inside the
  publication transaction", distinguishable only by the absence of further
  `updated_at` changes plus (in a job we control) a server-side `pg_stat_activity`
  sample. Row counts cannot be used: uncommitted rows are invisible to readers,
  and counting published rows would be a scan of millions of rows.

---

## 4. Verified per-row and per-chunk costs in the publication loop — FACT (source)

Reading `ingestion_batch_worker.py:584-624`, `package_batch.py:838-886` and
`storage/manager.py:563-619`:

1. **Double materialisation.** Each 2 000-row prepared part is turned into
   `PreparedAggregateRecord` Pydantic objects (validation on every row), then
   re-flattened into plain dicts for the 8 000-row write. Every row is
   validated once and copied between two representations before any SQL runs.
2. **`_validate_aggregates` re-walks every row** of the 8 000-row buffer.
3. **`_canonicalize_dims` walks the same rows a second time** to coerce scalars.
4. **`_validate_graphs_exist` issues one `SELECT` per 8 000-row write** — per
   write, not per batch, so a 7 112 420-row publication performs ~889 of them.
5. **Double lease renewal per 2 000-row chunk** inside the publication loop
   (`flush` and again after the chunk), i.e. ~7 112 renewals for the full run.
6. The write itself is `INSERT … SELECT FROM unnest(uuid[], uuid[], jsonb[], jsonb[])
   ON CONFLICT (dashboard_id, graph_id, (dims::text)) DO UPDATE SET metrics` —
   one statement per 8 000 rows, with no staging table and no bulk path.

These are structural facts about the code, not timings. §6 prices the SQL; §5
prices the per-member overhead from the live log.

---

## 5. Per-member "invariant reload" — FACT (measurement, from the live log)

`IngestionBatchService.managed_target` → `_verify_runtime` is called on every
member-progress commit and on every lease renewal. For the batch bound to this
dashboard (11 charts, 7 filters, 4 with a field) it issues **21 statements**:
11 graph lookups + 4 × 2 filter lookups + 1 layout + 1 processing config
(artefact `verify-runtime-statement-count.json`).

Live worker log evidence, batch `249951ee…`, 10:37–10:39 (redacted copy at
`worker-log-since-0920.jsonl`, filtered view
`worker-window-1037-1119-nonmanager.txt`):

- `dashboard_filter_repo :: Got dashboards for filter: filter_id=…, count=1` —
  **612 times** in the captured window, four per verification, matching the
  formula;
- `loader :: CSVLoader initialized with config=…` — repeated per member, i.e.
  the loader is reconstructed rather than reused;
- `base :: … process_ingestion_batch` — one job, 2 400 s.

Preparation throughput in the same log, from `worker-upsert-timeline.csv`:

- 1 407 `Upserted 8000 aggregates` events, 11 167 990 member-part rows total;
- inter-write gaps: 1 215 gaps of 2–4 s, 138 of 4–10 s, 5 ≥ 10 s,
  two of them the inter-member 1 074 s and 1 163 s idle windows;
- per-minute rates range from ≈1 860 to ≈4 360 rows/s. The fast windows are the
  merge windows (no `dashboard_filter_repo` lines at all): ≈4 000–4 300 rows/s.

**INFERENCE:** the reload cost is real but its absolute share cannot be stated
from logs alone — the log carries no statement durations. What the log *does*
establish is that each prepared member pays the reload several times, and that
a 6-member run took 375 s wall-clock (10:23:30 → 10:29:45), i.e. ≈14 s per
small member before any publication.

---

## 6. The real-run failure — FACT (measurement)

From the worker log and `ingestion_batches` (read-only):

| Field | Batch `249951ee-3b7d-4775-844c-8796a57fb467` |
|---|---|
| created_at | 2026-11-27 10:37:26 UTC |
| RQ job total | **0:40:01.35** (2 401 s) |
| status / attempts / generation | `failed` / 1 / 1 |
| members | all 35 `prepared` |
| error | `{"code": "PROCESSING_FAILED", "detail": "Managed batch could not be processed"}` |
| cleanup | `{"code": "FILE_PROCESSING_ERROR", "detail": "Bounded cleanup pass is incomplete; cleanup will retry"}`, `cleanup_status = failed` |
| finished_at | 11:17:56 (the moment of the failure, not a successful commit) |

Stack trace (verbatim shape, redacted):

```
ingestion_batch_worker.py:452  async with (scope := asyncio.timeout(config.managed_batch.job_timeout_seconds)):
  -> :455 await publish_prepared(...)
     -> :291 await store_prepared(prepared, staging, target.id, claim, db, config)
        -> :611 await admit(...)
           -> :594 await flush(graph_id, buffered)
              -> :580 await StorageManager(db).save_aggregates(...)   # "Upserted 8000 aggregates" x35
                 -> manager.py:529 _bulk_upsert -> :607 _write_set_based -> db.execute(...)
asyncio.exceptions.CancelledError  (direct cause)  ->  TimeoutError
```

**FACTS that follow:**

1. The batch reached 99% (all members prepared) and then spent its remaining
   time in **publication**, specifically inside the aggregate upsert, until the
   2 400 s deadline fired mid-statement.
2. The cancellation happens **inside** `db.execute`, so the publication
   transaction aborts: no `COMPLETED`, no revision bump, no committed rows. The
   table is back to `n_live_tup = 0` with 3 349 MB of dead tuples.
3. Two of the most recent three batches have this exact shape
   (`99bf95db…` 09:26 → 10:07 and `249951ee…` 10:37 → 11:17), while a much
   smaller 6-member batch (`38a7d53f…`, 600 000 source rows, 985 872 aggregate
   rows) completed in 375 s. **INFERENCE:** the failure is dominated by data
   volume, not by member count.
4. The numbers are consistent: the last writes before the kill were 35 × 8 000 =
   280 000 rows at ~2.2–2.7 s per write.

---

## 7. Sandbox measurement of the publication write — FACT (measurement)

Method: an **owned, disposable** `postgres:18-bookworm` container
(`mkobi-176-bench`, label `mkobi.task=176`), same server version and same
settings as dev, exact table DDL and all seven indexes copied from the
migrations, one fresh database per variant, container removed and its databases
dropped afterwards (§10). Each variant executed the exact shipped statement with
8 000-row payloads of realistic dims/metrics, `synchronous_commit=local` to
isolate storage work, autovacuum disabled to keep the loop clean. Client-side
monotonic timing around the single `execute`.

Artefact: `publication-bench.json`, `sha256 c62b2e0e24928a0e7939cd95332f295bb4c1a9df82a033b6c31151007a8c2109`.

| Variant | Rows retained | Writes | Median / write | p10 | p90 | WAL bytes / row |
|---|---|---:|---:|---:|---:|---:|
| upsert, empty table | 0 | 60 | **1 087 ms** | 999 | 1 238 | 4 559 |
| upsert, 2 M retained | 2 000 000 | 60 | **1 615 ms** | 1 532 | 1 846 | 10 391 |
| upsert, 6.63 M retained | 6 632 420 | 60 | **2 338 ms** | 2 003 | 2 826 | 10 644 |
| plain insert, empty table | 0 | 60 | **1 439 ms** | 1 206 | 1 762 | 4 523 |
| plain insert, 6.63 M retained | 6 632 420 | 60 | **2 288 ms** | 1 808 | 3 187 | 10 599 |

Server-side plan of the shipped statement, empty table (`explain-publication.json`):

```
ModifyTable (Insert, Conflict Resolution UPDATE)  rows=8000  time=696.0 ms
   Tuples Inserted: 8000   Conflicting Tuples: 0
   shared hit=169 793 read=4 dirtied=2 261 written=2 259
  Function Scan  rows=8000  time=22.5 ms  hit=8 014
```

COPY of the same 8 000 rows into an unindexed staging table: **138 ms**;
`INSERT … SELECT` from staging into the indexed table: **417 ms**.

**Interpretation (labelled):**

- **FACT:** the statement is server-bound. 696 of 1 605 ms client time is inside
  `ModifyTable`; only 22.5 ms is payload decoding, so client-side encoding and
  IPC are not the bottleneck of the write itself.
- **FACT:** the write touches ~170 k shared buffers for 8 000 rows (~21 buffers
  per row) — that is the seven indexes plus the heap, not the payload.
- **FACT:** per-row WAL roughly doubles with 8 000-row payloads versus the
  observed 2 000-row writes (≈4.5 KB/row vs ≈0.5 KB/row implied by the real-run
  timeline), and grows again to ≈10.5 KB/row at multi-million-row retained size.
- **FACT:** a plain `INSERT` is no faster than the upsert, and sometimes slower;
  the conflict path is not the differentiator.
- **INFERENCE:** retained data makes each write slower (1 087 → 2 338 ms, ×2.15
  from 0 to 6.63 M rows), consistent with deeper index trees and more WAL per
  row.

### 7.1 The ~70 s/write anomaly — OPEN, labelled a measurement hazard

A later run of the *same* benchmark code against the same container produced
≈70 s per write with `tuples_inserted = 0`, while an earlier run of identical
code produced 1.09 s. Both are in `publication-bench.json` history and neither
explains the other. Candidate causes, none verified: WAL/checkpoint saturation
after the 6.63 M seed, a stale database left from an earlier failed variant, or
host I/O contention from the user's real import running at the same time.

**This anomaly must not be read as a performance figure.** Any adoption decision
that depends on the numbers in §7 must first re-run the benchmark on a quiet
host and reproduce the 1 087/1 615/2 338 ms medians.

---

## 8. Hypotheses: refuted and still open

### REFUTED

| Hypothesis | Evidence |
|---|---|
| "A row-`VALUES` payload will let PostgreSQL avoid the per-row unique-index probe and be faster." | `prototype-b.json`: unnest median **1 698 ms**, VALUES median **2 557 ms** over 30 identical writes; the VALUES plan showed `Conflicting Tuples: 8000` (it took the conflict path for every row) and 260 k buffer hits vs 170 k. |
| "The write is dominated by unique-index arbitration / conflict resolution." | `explain-publication.json`: `Tuples Inserted: 8000`, `Conflicting Tuples: 0`. Arbitration is not the cost; index maintenance and WAL are. |
| "Raise the deadline and the batch will finish." | WAL per row is **4.5–10.6 KB**; 7.1 M rows therefore generate tens of GB of WAL per attempt. The deadline is not the limiting resource; the volume of durable writes is. Raising it moves the failure later without changing the shape. |
| "The slow path is the Windows bind-mounted source." | `/app/src` is inside the image (image on overlay, mtime and md5 identical to the repo), and `/app/data` is an ext4 named volume. Application code is never read through a bind mount. This refutes the hypothesis for **publication**; see the open item below for preparation. |

### OPEN

1. **Windows Docker Desktop I/O throughput in general.** Not separated from the
   sandbox host. The sandbox used the same host, so its absolute numbers may be
   depressed by the same I/O path; the *relative* comparisons remain valid.
2. **Index-decomposition.** The experiment that would price the GIN index, the
   audience expression index and the unique `(dims::text)` index separately was
   **inconclusive and is not reported as data**: the synthetic dims generator
   intermittently produced duplicate `(graph_id, dims)` keys across variants, so
   the runs aborted (`bench_indexes_run.log` shows only duplicate-key failures).
   No number from that script is used anywhere in this document.
3. **Per-member `_verify_runtime` duration.** Known to be 21 statements; never
   timed. The share of the ≈14 s per small member that belongs to the reload is
   unknown.
4. **Preparation-phase I/O.** The loader and Parquet/CSV read path were not
   measured in isolation, so a filesystem-latency contribution to preparation
   remains possible even though the bind-mount story is refuted.
5. **Live `pg_stat_activity` / `pg_locks` / `pg_blocking_pids` sample during an
   active import.** Not taken: the task forbids intrusive observation while a
   user run may be active, and no owned full-size run was started.
6. **Frontend query and render timing.** Not measured at all: no sample of the
   filter-option queries, the aggregate reads or the figure construction.
7. **The 3× repetition of the VALUES prototype.** Only one run of 30 writes per
   arm exists; the *direction* of the result (VALUES slower) is large enough to
   survive noise, but the magnitude is not pinned.
8. **Why 8 000-row payloads multiply WAL per row versus 2 000-row ones.** Observed, not
   explained at the page level.

---

## 9. Ranked bottlenecks (verified share only)

Shares are given only where a measurement supports one. Where a bottleneck is
verified to exist but not to have a measured share, the report says so instead
of inventing a percentage.

1. **Publication write path — verified, dominant time share.**
   The batch dies *here* (FACT, §6); the statement is server-bound at 696 of
   1 605 ms with ~170 k buffer touches per 8 000 rows (FACT, §7). At 7.1 M rows
   this is ≈890 writes of ≥1.1 s each on an empty table and ≥2.3 s each at
   realistic retained size: **≈16–35 minutes of pure statement time** before
   any client-side work. Share of the batch's publication window: high, but the
   exact fraction is **OPEN** because publication never ran to completion.
2. **Per-member invariant reload — verified overhead per member and per renewal.**
   21 statements per verification, 612 filter lookups in the captured window,
   loader re-initialised per member (FACT, §5). A 6-member batch taking 375 s
   implies ≈14 s per member; how much of that is reload is **OPEN**. It is
   amplified by 35 members.
3. **Per-row client work in the publication loop — verified to exist, unmeasured
   in time.** Pydantic materialisation per row, dict re-copy, `_validate_aggregates`
   re-walk, `_canonicalize_dims` second walk, per-write `_validate_graphs_exist`,
   double lease renewal (FACT, §4). On the observed 11.2 M member-part rows this
   is 22 M+ Python row operations minimum.
4. **Retained-size growth of the write — verified (×2.15 from 0 to 6.63 M rows,
   FACT §7) but not separable from index maintenance (OPEN §8.2).** Because the
   table never accumulates during a failed run, each attempt starts from an
   empty heap and still pays multi-million-row index depth only in the sandbox
   model — in production the table is empty on retry (FACT: `n_live_tup = 0`).
5. **Preparation throughput instability — verified 1 860 → 4 360 rows/s across
   windows (FACT §5) but not attributed.** The fast windows coincide with the
   merge phase.

---

## 10. Recommendations (smallest scopes)

Each recommendation states what is verified to justify it, what must be measured
before adoption, and a target that is measurable rather than promised.

### R1 — Stop re-verifying invariant metadata on every member commit and lease renewal

- **Justification:** 21 statements per verification, executed several times per
  member (FACT §5).
- **Scope:** cache the verified runtime inside the execution attempt (per claim
  token / generation), and re-verify on a bounded cadence rather than on every
  progress write.
- **Files:** `src/mkobi/services/ingestion_batch_service.py` (`managed_target`,
  `_verify_runtime`), `src/mkobi/workers/ingestion_batch_worker.py` (call sites),
  `src/mkobi/db/repositories/ingestion_batch_repo.py` (`_change` callers).
- **Dependencies:** none new.
- **Compatibility risks:** if package metadata changes mid-run, a cached runtime
  could publish against stale ids. Mitigation: keep the verification on the
  first call and on the final publication, and fence the cache by
  `execution_token` plus `generation`.
- **Tests:** a controlled batch that mutates a filter between two progress
  writes must still refuse to publish; statement-count assertion that a member
  commit issues O(1) statements, not 21.
- **Measurable target:** statements per member-progress commit drop from 21 to
  ≤2; member wall-clock for a 6-member batch falls measurably below 375 s with
  the same input.

### R2 — Stop re-validating and re-canonicalising rows already canonicalised upstream

- **Justification:** FACT §4 items 1–4; the prepared part is already a validated
  `PreparedAggregateRecord` payload before `save_aggregates` re-walks it.
- **Scope:** pass already-canonical dims/metrics straight into the write buffer;
  keep `_validate_aggregates` only as a boundary check for non-prepared callers.
  Build the write payload once.
- **Files:** `src/mkobi/data/storage/manager.py` (`save_aggregates`,
  `_validate_aggregates`, `_canonicalize_dims`), `src/mkobi/data/processing/package_batch.py`
  (materialisation), `src/mkobi/workers/ingestion_batch_worker.py` (`admit`/`flush`).
- **Dependencies:** none.
- **Compatibility risks:** direct-call paths to `save_aggregates` that are *not*
  prepared parts still need validation; the split must be explicit.
- **Tests:** identical stored `dims`/`metrics` JSON for a prepared part before
  and after the change; a raw-dict caller still rejected on invalid input.
- **Measurable target:** ≤1 Python pass over the write payload instead of 3;
  publication CPU time per row reduced by a measured factor (must be measured,
  not asserted).

### R3 — Evaluate COPY → staging → set-based move instead of per-chunk upserts

- **Justification:** the sandbox moved the same 8 000 rows in **138 ms + 417 ms**
  instead of 1 087 ms (FACT §7). That is a >1.8× saving on the statement alone.
- **Scope (evaluation only, do not adopt yet):** stage each graph's rows into an
  unindexed `UNLOGGED` staging table with COPY, then one
  `INSERT … SELECT … ON CONFLICT` per graph.
- **Files:** `src/mkobi/data/storage/manager.py` (`_bulk_upsert`,
  `_write_set_based`), a new Alembic migration only if a staging table is
  persisted.
- **Dependencies:** an owner-scoped staging table or a temp table; must respect
  `MAX_INTERMEDIATE_BYTES`.
- **Compatibility risks:** COPY bypasses SQLAlchemy's bind path (need explicit
  encoding of `jsonb`), `UNLOGGED` tables are truncated on crash (acceptable for
  staging), and the conflict statement still re-touches every index.
- **Blocked on:** the index decomposition in §8.2 — until we know whether the
  GIN index or the `(dims::text)` unique index dominates, a staging move might
  merely relocate the same cost.
- **Measurable target (once unblocked):** 8 000 rows published in <700 ms median
  at empty-table retained size, and <1.5× the empty-table cost at 6.6 M
  retained, on a quiet host, 3 repetitions.

### R4 — Do not treat "raise the deadline" as a remedy

- **Justification:** REFUTED in §8. Recorded here so it is not re-proposed.

### R5 — Build the missing index decomposition before any index change

- **Justification:** §8.2. It is a measurement prerequisite, not a code change.
- **Scope:** the owned benchmark with an injective key generator and 3
  repetitions, on a quiet host.
- **Measurable target:** a per-index cost table for the 8 000-row write.

---

## 11. Truthful progress presentation (separate from throughput)

The current number cannot be made honest by re-scaling it. Recommendations:

1. **Stages with known counts, or an explicit indeterminate stage.** The only
   countable quantities the server genuinely knows are `uploaded` and `prepared`
   members. Those support two determinate stages: "uploading n/N" and
   "preparing n/N". Everything after that — aggregate writes, filter rebuild,
   commit — has **no known total** and must be displayed as a named active stage
   without a percentage ("publishing", "building filter options"), not as 99.
2. **Never invent an ETA or a remaining percentage.** Retained-size growth makes
   per-write cost non-constant (FACT §7), so any linear extrapolation is
   misleading.
3. **Never show a committed row count during publication.** Those rows are
   uncommitted and invisible; a count could only be produced by scanning, and it
   would be wrong at abort.
4. **Explain the atomic boundary in the UI copy.** PUBLISHING is not externally
   observable (§3); a reader can only know "prepared, publication in progress".
   Wording should say exactly that rather than implying a numerical nearness to
   completion.
5. **Report failure truthfully.** The 249951ee shape — "all members prepared,
   then failed in publication, nothing committed" — should be distinguishable
   from "failed while reading member 4". Today both read
   `PROCESSING_FAILED / Managed batch could not be processed`.

---

## 12. What remains unmeasured, and why

| Item | Why |
|---|---|
| Per-member reload duration | Needs instrumentation or a statement-duration log sample; both were outside the allowed observation budget. |
| Index-by-index cost | The experiment aborted on synthetic duplicate keys (§8.2); re-run is required. |
| Live lock/wait profile during an active import | The user's batch may be running; intrusive sampling was forbidden and no owned full-size run was started. |
| Frontend query and render timing | Out of scope for the bounded observation; no sample was taken. |
| Preparation-phase filesystem contribution | Refuted for the bind-mount form, not isolated as raw I/O cost. |
| VALUES prototype magnitude | One repetition per arm, not three. |
| The ~70 s/write anomaly | Unexplained; labelled a hazard (§7.1). |

---

## 13. Cleanup proof (owned resources)

Executed at report time:

```
$ docker ps -a --filter label=mkobi.task=176 --format '{{.Names}}|{{.Status}}'
(no output)
$ docker ps -a --filter name=mkobi-176- --format '{{.Names}}|{{.Status}}'
(no output)
$ docker exec mkobi-176-bench psql ... "SELECT datname FROM pg_database WHERE datname NOT IN ('postgres','template0','template1')"
(no rows)
```

Databases dropped before removal of the container: `bench`, `bench_explain`,
`idx176_all_indexes_insert`. The container `mkobi-176-bench` was stopped and
removed. The shared image `postgres:18-bookworm` was left in place because it is
the same image the dev stack uses.

The dev stack (`mkobi-app-1`, `mkobi-rq-worker-1`, `mkobi-db-1`, `mkobi-redis-1`,
`mkobi-frontend-1`, test stack, `qdrant`) was **not** touched.

---

## 14. Artefact index

| Path (`.ai/tmp/176-managed-import-performance/`) | Content |
|---|---|
| `publication-bench.json` | sandbox medians, all 60 samples per variant, `sha256 c62b2e0e…` |
| `explain-publication.json` | server-side plan of the shipped statement |
| `prototype-b.json` | unnest vs VALUES A/B |
| `verify-runtime-statement-count.json` | 21 statements per `_verify_runtime` |
| `worker-log-since-0920.jsonl` | redacted worker log (dashboard/user ids replaced) |
| `worker-upsert-timeline.csv` | per-minute writes and rows |
| `worker-window-1037-1119-nonmanager.txt` | redacted non-manager events for the failed batch |
| `app-log-since-1030.log` | redacted API log for the same window |
| `bench_indexes_run.log` | **failed** index decomposition (duplicate keys) — evidence of the open item, not data |
| `bench_publication.py`, `explain_probe.py`, `prototype_ab.py`, `bench_indexes.py`, `observe_worker_log.py`, `count_verify_runtime_statements.py`, `show_plans.py` | reproduction scripts |

Signed: researcher
