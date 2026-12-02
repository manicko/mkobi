# Task 176 — Managed import performance: corrected attribution and one measured remedy

> **Corrected 2026-11-28 (supersedes the 2026-11-27 edition).** This revision
> answers every item of the controlling review
> ([72-managed-import-performance.md § Codex review on 0c8aabdd](../plans/codex/72-managed-import-performance.md#codex-review-on-0c8aabdd)).
> The publication-timeout diagnosis is retained. Several 2026-11-27 conclusions
> are **withdrawn** because their benchmarks compared different work; one
> recommendation (a bind-form change) is measured. Codex accepted this corrected
> research at `4cfcd3cc`. The source findings below describe that research revision;
> the later implementation and acceptance are recorded in the follow-up below.

> **Verified follow-up, 2026-11-28:** [180](../tasks/done/180-use-single-json-bind-for-aggregate-publication_DONE.yaml)
> implemented the bind-form change. Repeated actual-driver write medians improved
> 33–37%. With the same 35 inputs and approved limits, the candidate published
> 7,112,420 rows in 2,096.597 s after finalize; the old-writer control exhausted its
> 2,400 s execution budget and rolled back to zero rows. `G-IMPORT-PERF` is accepted.
> See [the later measurements and their limits](../plans/codex/72-managed-import-performance.md#whole-flow-control-acceptance).
> Section 14's full-inventory comparison is therefore completed, not a new research
> prerequisite. Remaining upload-speed work needs a focused profile of the current
> worker/database publication path; the old bind-cost shares must not be applied
> unchanged after 180. The separate concurrent dashboard-read failure is addressed
> by tasks 182/183 and does not explain the upload's 99% plateau.

Status: research only. No production code, schema, API, progress, configuration
or service was changed by the research task. Research validation passed; verification owner Codex.

Signed: researcher

---

## 0. How to read this document

| Label | Meaning |
|---|---|
| **FACT (source)** | Read directly in the repository at the revision in §2, with file and line. |
| **FACT (measurement)** | Observed in an owned, disposable sandbox or from retained sanitized logs; the artefact and method are named. |
| **INFERENCE** | Follows from facts by reasoning; not directly measured. |
| **OPEN** | Not established either way; the smallest next measurement is given in §14. |
| **REFUTED** | Tested and contradicted, with the test stated. |
| **WITHDRAWN** | A claim from the 2026-11-27 edition that this revision retracts. |

Raw artefacts: `.ai/tmp/176-managed-import-performance/` (git-ignored, populated
for inspection). Every number that supports a conclusion is inlined here so the
report survives a clone. The benchmark is
[`.ai/research/176-managed-import-performance/reproduce.py`](176-managed-import-performance/reproduce.py).

---

## 1. What changed against the 2026-11-27 edition

| 2026-11-27 claim | Correction now supported by evidence |
|---|---|
| "1 407 upserts / 11 167 990 rows" are preparation or merge throughput | **WITHDRAWN.** They are publication writes from **three separate attempts** (622/4 955 059; 129/985 872; 656/5 227 059). Re-derived independently from the retained log; the sum reproduces exactly (§5). |
| "375 s / 6 members ≈ 14 s per member before any publication" | **WITHDRAWN.** 375 s is whole-flow wall time → 62.5 s/member. The same run gives publication 275 s (74 %) and pre-publication 94 s (15.7 s/member) (§5). |
| "Unique-index arbitration is refuted: 8 000 tuples inserted with 0 conflicting tuples" | **WITHDRAWN as a refutation.** Zero conflicts removes the `DO UPDATE` heap write only; every upsert still probes the unique index. Measured: the conflict clause costs ≈0 (1 337 vs 1 342 ms) while the unique index itself sits inside the 314–462 ms (27–34 %) secondary-index share measured across sessions (§8.4, §9). |
| "Raise the deadline and the batch will finish — refuted" | **WITHDRAWN.** A 2 400 s timeout was *observed*. At measured write rates the budget is ~11–26 % short, so a longer deadline is *untested*, not disproven (§5.3). |
| "21 statements on every member-progress commit **and every lease renewal**" | **WITHDRAWN.** 21 verification SELECTs at `0e5137ce`; at HEAD (`2f219fd4`, task 179) it is **5**. Verification runs at `managed_target` boundaries only; `renew_publication` issues a lease CAS and no verification (§6). |
| "Per-member reload duration is never timed" | **Measured:** 4.18 ms per 5-SELECT verification cycle → 0.64 s for a whole 2 400 s attempt (§6). |
| `EXPLAIN ANALYZE` matched by a client-time run of the same statement | **WITHDRAWN.** `EXPLAIN ANALYZE` executes the modifying statement; the timed run then re-inserted the same keys. This revision never runs `EXPLAIN ANALYZE`; only `EXPLAIN` (no execution) for plan identity, on fresh databases, with exact `count(*)` for rows and conflicts (§8). |
| "COPY → staging is 138 ms + 417 ms vs 1 087 ms (1.8× saving)" | **WITHDRAWN as a comparison** (different work, autocommit, `synchronous_commit=local`, no `ON CONFLICT`). The corrected atomic prototype is fast (692 ms/write) but **no better than the bind-form remedy** (736 ms) and needs a staging relation → not selected (§8.5, §10). |
| "Row `VALUES` is slower: 1 698 ms vs 2 557 ms" | **WITHDRAWN.** The old VALUES arm took the conflict path for all 8 000 rows. With fresh keys and one atomic transaction, inline `VALUES` is *faster* than the shipped `unnest` form — but it cannot be used in production because values must stay bind parameters (§8.5). |
| Python/preparation shares unmeasured | **Partly measured:** client CPU per 64 000 rows is 5.89 s for the shipped bind form vs 0.95 s for a single-JSON document (0.74 s vs 0.12 s per 8 000-row write), of which ~0.05 s per write is `json.dumps`; the rest is asyncpg bind encoding (§7.3, §10). |
| "Live `pg_stat_activity`/`pg_locks` sampling was forbidden" | **WITHDRAWN.** The task allows bounded read-only sampling; this revision performed it by mapping the writing backend's own PID, and found no blocking (§8.6). |
| Tuple statistics used as row counts | **WITHDRAWN.** Exact `count(*)` and exact `rows sent − rows persisted` are used throughout (§8.2). |
| "The ~70 s/write case is an unexplained hazard" | **Still unexplained, but not reproduced** in 840 first-pass write samples (48 of them from two defective prototype arms); a per-run guard and a bounded candidate analysis is given (§8.7). |
| Ranked bottlenecks with shares | Replaced by §12: only measured shares are stated; publication ≈ 78 % of the flow at the observed rate (derived), preparation ≈ 22 % (window, not decomposed). Options/query/render remain **OPEN**. |

Retained from 2026-11-27 without change: the 99 % formula; the single atomic
publication transaction and its external invisibility; the image-baked worker
source and ext4 named data volume; the fact that the full 35-member attempt
times out inside aggregate publication.

---

## 2. Environment and identity

| Item | Value |
|---|---|
| Repository revision | `2f219fd499793e4078ebd4a951d4cd4c69ec32de` (`feat/react`), 2026-11-28 13:24 +0100 |
| Relevant commits since the reviewed revision | `f91b042f` perf(ingestion): batch runtime-definition verification reads (task 179); `2f219fd4` test(ingestion): prove the verification runs inside the fence count |
| Working tree at report time | Peer changes, untouched by this task: `M frontend/src/features/dashboards/model/managedDashboardPdfPlan.test.ts`, `M frontend/src/features/dashboards/ui/managed/useManagedBatchLane.ts`, `?? .ai/plans/62-…`, `?? frontend/src/features/dashboards/__tests__/useManagedBatchLane.test.tsx`. This task's own additions are listed in §16. |
| Benchmark container | `mkobi-176-bench`, `mkobi-176-supp`, `mkobi-176-ret`, `mkobi-176-smoke` — all created and removed by this task, label `mkobi.task=176` |
| Image | `postgres:18-bookworm`, id `sha256:e742a2668255221388004f3a42b6150a2103f5054ab3a4a93ae9e4f01e551c35`, server **18.7 (Debian 18.7-1.pgdg12+5)** |
| Pinned envelope | `--cpus 2`, `--memory 4g`, `--memory-swap 4g`, loopback-only publish on a Docker-assigned port |
| Effective server settings | `shared_buffers=128MB` (16 384 × 8 kB), `work_mem=4MB`, `max_wal_size=1GB`, `fsync=on`, `synchronous_commit=on`, `wal_level=replica`, `autovacuum=on`, `checkpoint_timeout=300 s` — asserted by the script (`durability_ok`) |
| Schema identity | `aggregated_data` columns `id bigserial PK, dashboard_id uuid, graph_id uuid, dims jsonb, metrics jsonb`; indexes `aggregated_data_pkey`, `idx_aggregated_data_dashboard_id`, `idx_aggregated_data_graph_id`, `idx_aggregated_data_dashboard_graph`, `idx_aggregated_data_dims_gin`, `idx_aggregated_data_dashboard_graph_audience`, `uq_aggregated_data_dashboard_graph_dims`; `indexdef_sha256 = db8a6d8f4e0f4b8813b952be10c85d8edbd00acc78cbe3fe5a8893cc39e669bf`. The script checks every index name against `alembic/versions/000000000000_initial_schema.py`, revision `000000000003` and `src/mkobi/db/models/aggregated_data.py` |
| Hardware | one Windows 11 host, Docker Desktop, 16 logical CPUs; the benchmark container was capped at 2 CPUs / 4 GiB |

**Host contention was not controlled.** Another agent's test suite was running
concurrently for part of the campaign. This is reported, not hidden: run-to-run
drift between the first and last repetition of the same arm was 1.01×–1.41×
(§8.3), so only differences larger than that are treated as real. No claim in
this report depends on a difference smaller than the observed drift.

---

## 3. What "99 %" measures — FACT (source, unchanged)

`src/mkobi/services/ingestion_batch_service.py:296-298`:

```python
progress = (
    100 if batch.status == State.COMPLETED
    else min(99, (uploaded + prepared) * 99 // (2 * len(members)))
)
```

1. The denominator is `2 × member_count`; one half for uploaded members, one
   half for prepared members.
2. Only `COMPLETED` yields 100.
3. **Publication contributes nothing to the number.** `publish_prepared`
   (`ingestion_batch_worker.py:240-325`) writes aggregates, rebuilds filter
   options, bumps the revision and completes the batch without touching
   progress.

99 therefore means "every member uploaded and prepared", not "1 % of the time
remains", and not a chart or browser stage. A batch that spends 29 minutes in
publication displays 99 for 29 minutes.

---

## 4. Atomic visibility and the smallest safe observation boundary — FACT (source)

`publish_prepared` performs all of its work in one session transaction
(`async with maker() as db:` at `ingestion_batch_worker.py:255`) that contains
the aggregate writes, the filter option rebuild, the revision update,
`PUBLISHING`, `COMPLETED` and a single `await db.commit()` at `:322`.

Consequences:

- `PUBLISHING` is written and overwritten before commit, so no external reader
  can ever observe it.
- External readers can see only `status`, `updated_at`, `generation`,
  `attempts`, `lease_deadline` and, after commit, `finished_at`.
- Row counts cannot be used as progress: uncommitted rows are invisible, and
  counting them would be a multi-million-row scan.
- The smallest safe external boundary is "the job is inside the publication
  transaction", observable as "all members prepared, status PREPARING, no
  further `updated_at` change". The only truthful completion signal is
  `COMPLETED`.

This is unchanged from the 2026-11-27 edition and still governs the progress
recommendation in §13.4. The UI work for it is task 178, not this task.

---

## 5. Corrected phase attribution of the observed attempts

Source: the retained sanitized worker log (`worker-log-since-0920.jsonl`),
re-parsed by `rederive_publication_windows.py` → `publication-windows.json`.
Each `Upserted N aggregates` line is a `StorageManager.save_aggregates` call,
i.e. a publication write. The log keeps timestamps and batch ids; dashboard and
user identifiers were redacted before retention.

| Window | Batch | Job start → stop | Wall | Pre-publication | Writes | Rows | Write span | s/write | rows/s | Outcome |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| A | `99bf95db…` (35 members) | 09:27:19 → 10:07:22 | 2 403 s | 701 s | 622 | 4 955 059 | 1 696 s | 2.73 | 2 922 | deadline |
| B | `38a7d53f…` (6 members) | 10:23:36 → 10:29:46 | 370 s | 94 s | 129 | 985 872 | 275 s | 2.15 | 3 585 | **success** |
| C | `249951ee…` (35 members) | 10:37:55 → 11:17:56 | 2 401 s | 673 s | 656 | 5 227 059 | 1 726 s | 2.64 | 3 028 | deadline |
| | **totals** | | | | **1 407** | **11 167 990** | 3 697 s | | | |

*Job A/B/C start lines are `process_ingestion_batch(...)`; stops are the
`Managed batch execution stopped` warning (A, C) and RQ `Job OK` (B).*

### 5.1 Correct arithmetic (FACT, measurement)

- The three windows sum exactly to the figure the previous edition attributed to
  "preparation": 622 + 129 + 656 = **1 407** writes and
  4 955 059 + 985 872 + 5 227 059 = **11 167 990** rows. They are three
  publication windows across 62 minutes, not one preparation phase.
- Window B, the only completed publication in the log: whole flow 370 s,
  pre-publication 94 s, publication 275 s (74 %), completion 1 s. Its
  15.7 s/member pre-publication figure covers queue, claim, loader
  construction, member parsing and aggregation parts; it is **not** decomposed
  further here (§14).
- A and C stopped 3 s and 1 s after start + 2 400 s, i.e. exactly on the
  configured `MANAGED_BATCH__JOB_TIMEOUT_SECONDS=2400`.
- The final 35 writes of C (280 000 rows) are a *tail*, not the publication.
  C wrote **656 writes / 5 227 059 rows** (73.5 % of the historical
  7 112 420-row inventory) before the deadline fired inside the upsert.

### 5.2 Why the previous edition's "14 s per member" was wrong

`375 s ÷ 6 = 62.5 s` of whole-flow wall time per member. The split measured
above is publication 275 s + pre-publication 94 s, i.e. publication is the
larger half even for a small batch. No per-member preparation time was ever
derived from 375 s correctly; the correct statement is 15.7 s/member
pre-publication for a 600 000-source-row batch.

### 5.3 Budget arithmetic — INFERENCE, bounded

Using C's own measured rate and its published row count:

- rows remaining: 7 112 420 − 5 227 059 = 1 885 361 → 236 more writes;
- 236 × 2.64 s = 623 s → publication need ≈ 1 726 + 623 = **2 349 s**;
- pre-publication spent: 673 s → total need ≈ **3 022 s** against a 2 400 s
  budget: **≈622 s (26 %) short**.
- Cross-check from B's row rate: 7 112 420 ÷ 985 872 × 275 s = **1 983 s** of
  publication → 2 656 s total, still **256 s (11 %) short**.

So at the observed rates the deadline cannot cover preparation plus publication.
This does **not** prove that a longer deadline can never finish: later writes
could be faster (warm cache) or slower (deeper indexes, more WAL). A longer
deadline is therefore **untested**, and raising it is not proposed as an
optimization (§13.3).

**The historical 7 112 420-row figure is the inventory identity from tasks
047/141; the expected count for a specific upload must be derived from that
input.** No claim here depends on the exact total beyond the statement that
publication had not finished.

---

## 6. Where runtime verification and lease renewal actually run

### 6.1 Call sites — FACT (source, HEAD `2f219fd4`)

| Site | Line | What it does |
|---|---|---|
| `prepare_owned` → `progress(None)` | `ingestion_batch_worker.py:429` | one `managed_target` before preparation starts |
| `progress(member)` | `:375-403` | `managed_target` + lease CAS + member record, once per prepared member (35×) |
| `execution_heartbeat` | `:111-150` | every `heartbeat_seconds` (20 s): lease CAS + batch read + `managed_target` |
| `publish_prepared` entry | `:257-259` | one `managed_target` when publication begins |
| `renew_publication` | `:171-179` | **only** `IngestionBatchRepository.renew_execution` — a CAS `UPDATE`; no verification |
| `store_prepared` | `:575-623` | `renew_publication` before each chunk read, once after each `admit`, once before each flush |

`managed_target` → `_verify_runtime` (`ingestion_batch_service.py:178-263`)
issues **five** SELECTs at HEAD (graphs, filters, dashboard-filter
associations, layout, processing config — batched by task 179). At the revision
the previous edition measured (`0e5137ce`) the same method issued 21.

### 6.2 Counts per attempt — INFERENCE from the call sites

| Boundary | Count for a 35-member, 2 400 s attempt |
|---|---:|
| `progress(None)` | 1 |
| `progress(member)` | 35 |
| heartbeat (20 s cadence over ~2 400 s) | ~115–120 |
| publication entry | 1 |
| **verification boundaries** | **≈152–157** |
| verification SELECTs at HEAD (5 each) | ≈760–785 |
| verification SELECTs at `0e5137ce` (21 each) | ≈3 200–3 300 |

### 6.3 Measured cost — FACT (measurement, `verify-runtime-cost.json`)

Owned replica with the Theiss shape (11 graphs, 7 filters, 1 layout,
1 processing config), 157 cycles, same container envelope:

| Component | Median | Model total |
|---|---:|---:|
| 5-SELECT verification cycle | 4.178 ms (p90 5.238) | **0.64 s** per attempt |
| per-chunk lease CAS (`renew_execution` shape) | 1.818 ms | **15.05 s** for 8 003 CAS statements |
| per-write `_validate_graphs_exist` SELECT | 0.848 ms | **0.79 s** for 889 writes |

These are independent round trips over loopback and exclude SQLAlchemy ORM
hydration and the authorization query, so they are lower bounds. Even at 3× the
measured cost, verification is <0.1 % of a 2 400 s attempt and the lease CAS
≈2 % of the publication need. **Statement round trips in the verification and
lease paths are not the bottleneck.** The previous edition ranked the "per-member
invariant reload" second by unmeasured assertion; that ranking is withdrawn.

---

## 7. Publication write path: structure, statement counts, client cost

### 7.1 Structure — FACT (source)

- Buffer ceiling `PUBLICATION_ROWS_PER_WRITE = 8000`
  (`ingestion_batch_worker.py:71`), below `StorageManager.ROWS_PER_STATEMENT =
  16383` (`manager.py:189`).
- `save_aggregates` per 8 000-row buffer (`manager.py:203-300`):
  `_validate_aggregates` (full walk), one `_validate_graphs_exist` SELECT, and
  one `INSERT … SELECT FROM unnest(uuid[], uuid[], jsonb[], jsonb[])
  ON CONFLICT (dashboard_id, graph_id, ((dims)::text)) DO UPDATE SET metrics`
  (`_write_set_based`, `manager.py:536-619`).
- `_canonicalize_dims` runs per row in that loop (`:568`). It is also the
  guarantee that the bytes stored and the bytes indexed are identical; it is a
  correctness mechanism, not an optional step.

For 7 112 420 rows: `ceil(7 112 420 / 8 000) = 889` writes → 889 INSERT + 889
graph-existence SELECTs; `ceil(7 112 420 / 2 000) = 3 557` chunk reads →
7 114 chunk CAS + 889 flush CAS. Approximately **9 800 statements inside one
transaction**.

### 7.2 Client-side Python cost — FACT (measurement, `python-per-row-cost.json`)

Production functions, 8 000 realistic rows, 5 repetitions, no database:

| Step | Median | All samples (ms) |
|---|---:|---|
| `StorageManager._validate_aggregates` | 4.58 ms | 6.13, 4.58, 4.09, 4.47, 6.00 |
| `_canonicalize_dims` × 8 000 (real function) | 69.12 ms | 66.27, 69.12, 91.14, 67.42, 69.56 |
| `json.dumps` of the dims/metrics arrays | 47.79 ms | 50.33, 47.79, 48.62, 43.53, 46.53 |
| **total** | **121.5 ms** | 15.2 µs/row → **≈108 s** over 889 writes (≈4.6 % of the 2 349 s publication need) |

### 7.3 Bind encoding dominates the rest of the client cost — FACT (measurement)

`time.process_time()` around the atomic transaction in the sandbox, per 64 000
rows (three runs each):

| Arm | Client CPU median | Per 8 000-row write |
|---|---:|---:|
| shipped `unnest` + 4 arrays (`uuid[], uuid[], jsonb[], jsonb[]`) | 5.89 s | **0.74 s** |
| inline `VALUES` prototype | 1.62 s | 0.20 s |
| single JSONB document (`jsonb_to_recordset`) | 0.95 s | **0.12 s** |
| COPY into an unlogged staging relation | 1.33 s | 0.17 s |

The shipped form spends ~0.74 s of CPU per 8 000-row write encoding four bind
arrays, of which `json.dumps` accounts for ~0.05 s (measured 47.79 ms per
8 000 rows, §7.2) and asyncpg's per-element `jsonb[]`/`uuid[]` encoding for the
remainder (~0.69 s). Server-side buffer touches are identical across the two
fast forms (§10), so this is a client-side and wire-format cost, not extra SQL
work.

---

## 8. Owned atomic benchmark — method and results

### 8.1 Method fidelity (answers the review's benchmark bullets)

- **One atomic transaction per run**, exactly like `publish_prepared`: N
  8 000-row writes then a single `COMMIT`, `fsync=on`,
  `synchronous_commit=on`. The previous edition used autocommit and
  `synchronous_commit=local`; that comparison is withdrawn.
- **Fresh database per run**, freshly built index set, `ANALYZE`, `CHECKPOINT`
  before the transaction. No run inherits another run's heap, dead tuples, cache
  or query history.
- **No `EXPLAIN ANALYZE` anywhere.** `EXPLAIN` (without `ANALYZE`, no
  execution) is used only for plan identity. Rows persisted come from exact
  `count(*)`; conflicts are exact `rows sent − rows persisted`.
- **Identical payload bytes across arms**: the payload is a deterministic
  function of (write index, row) with an injective `(dashboard, graph, dims)`
  key. The script computes the SHA-256 of the persisted rows per run and
  compares it with the SHA-256 of the sent payload; the digest is identical
  across all arms within a repetition.
- **Repetition**: 3 independent runs per arm (each a new database), arms
  interleaved rep-major so drift affects every arm. All per-write samples are
  retained in the JSON.
- **Resource attribution**: WAL from `pg_current_wal_lsn()` deltas,
  `pg_stat_database` (blocks, temp, tuples) and `pg_stat_io` deltas; waits from
  a bounded 200 ms sample of `pg_stat_activity`, `pg_locks` and
  `pg_blocking_pids` for the **writing backend's own PID** (`pg_backend_pid()`),
  not `application_name`.

Command (exact):

```
uv run --with asyncpg python .ai/research/176-managed-import-performance/reproduce.py \
    --name mkobi-176-bench --reps 3 --writes 8 --retained 250000
```

Each run: 8 × 8 000 = 64 000 rows, 11 graphs, 16 dims including a real JSON
`null` in 10 % of rows, 4 measures plus a `__mkobi_coverage` block. The command
above was executed **end to end as written** on 2026-11-28 (15 arms × 3 reps,
18 min 50 s wall, artefact `bench-20261128T142717Z.json`,
`evidence_sha256 90d1f24d…`). Its medians repeat the earlier sessions within the
reported ranges:

| Arm (confirmation run) | median ms/write | min–max | previous sessions |
|---|---:|---|---|
| `upsert_unnest` | 1 369.2 | 1 236.4–1 559.3 | 1 337.1, 1 312.1, 1 546.9 |
| `recordset_prototype` | 719.5 | 702.7–741.5 | 735.6, 792.3 |
| `recordset_prototype_retained` | 806.7 | 762.4–850.1 | 856.2 |
| `upsert_unnest_retained` | 1 359.6 | 1 277.4–1 479.6 | 1 341.3, 1 557.9 |
| `copy_staging_prototype` (truncated) | 667.3 | 665.6–767.1 | 692.1 (unlogged variant) |
| `insert_plain_control` | 1 160.9 | 1 123.9–1 174.7 | 1 342.3 |
| `index_none_insert` | 846.9 | 818.2–1 015.5 | 880.5 |

The three campaigns that supply each table below were produced by the same
script with `--arms` subsets; the confirmation run is the single-invocation
check of the delivered command.

### 8.2 Main campaign — FACT (measurement)

`bench-20261128T125827Z.json`, `evidence_sha256 d25613df43389ffb6d8de7798adbf175e920c183db803cb129e084ac006311c6`

| Arm | Reps | median ms/write | min | max | transaction s (median) | rows/s | WAL B/row | conflicts | value+null check |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `upsert_unnest` (shipped) | 3 | **1 337.1** | 1 057.2 | 1 471.6 | 10.85 | 5 898 | 3 644.6 | 0 | ok |
| `upsert_values_prototype` | 3 | 1 037.5 | 753.1 | 1 392.4 | 8.19 | 7 816 | 3 644.5 | 0 | ok |
| `copy_staging_prototype` | 3 | 3 122.6 | 2 565.6 | 3 587.4 | 27.78 | 2 304 | 16 848.8 | 0 | ok (arm defective — §8.5) |
| `insert_plain_control` | 3 | 1 342.3 | 952.7 | 1 503.5 | 10.79 | 5 930 | 3 596.5 | 0 | ok |
| `upsert_conflicts_control` | 3 | 1 303.5 | 1 037.0 | 1 457.1 | 21.04 | 3 041 | 7 042.3 | **64 000** | ok |
| `index_no_gin` | 3 | 1 115.0 | 918.0 | 1 149.0 | 9.09 | 7 039 | 2 287.7 | 0 | ok |
| `index_no_audience` | 3 | 1 311.4 | 1 133.5 | 1 415.6 | 10.59 | 6 042 | 3 539.8 | 0 | ok |
| `index_only_unique` | 3 | 1 155.2 | 1 004.0 | 1 155.2 | 9.31 | 6 872 | 1 945.6 | 0 | ok |
| `index_none_insert` (pkey only) | 3 | 880.5 | 868.6 | 917.6 | 7.11 | 8 999 | 991.9 | 0 | ok |
| `upsert_unnest_retained` (250 k rows) | 3 | 1 341.3 | 1 253.0 | 1 496.9 | 10.79 | 5 930 | 3 809.2 | 0 | ok |
| `copy_staging_prototype_retained` | 3 | 3 398.1 | 2 942.3 | 6 852.5 | 28.63 | 2 235 | 17 030.8 | 0 | ok (defective — §8.5) |

Every run persisted exactly 64 000 payload rows (314 000 with 250 k retained),
`mismatched_rows = 0`, and the same null coverage (6 400 rows with
`dims->>'audience' IS NULL`; 51 855 with the retained seed). `tup_updated = 0`
in the 0-conflict arms.

**Within-transaction slope** (last half ÷ first half of each transaction's
writes): 1.03× for the shipped form, 1.00× retained, 0.94–1.07× for the index
variants. Over 64 000 rows the per-write cost is flat, so the ~2× gap between
these numbers and the production 2.15–2.73 s/write is *not* intra-transaction
growth over 8 writes; it must come from retention at millions of rows or from
the production I/O path (§14). No production-rate claim is made here.

### 8.3 Noise, drift and overhead — FACT (measurement)

- Per-rep medians for the shipped arm: 1 057.2 / 1 471.6 / 1 337.1 ms (drift
  last/first 1.26×). Same arm in the two other sessions: 1 312.1 ms and
  1 546.9 ms.
- Largest clean single-write outlier: 3.60 s (2.39× the run median,
  `insert_plain_control` rep 2 write 4) — an `IO:DataFileExtend`-adjacent
  pause, not an isolated case.
- Sampling overhead: the wait sampler is a separate connection issuing four
  catalog queries every 200 ms; it is <1 % of the run's statements and its CPU
  is included in the client-CPU figures above, i.e. already accounted for, not
  hidden.
- Reported *differences* below are all ≥ the observed drift (1.4×) or are
  supported by two independent sessions.

### 8.4 What the arms separate — FACT (measurement)

- **Conflict arbitration is not a cost at 0 conflicts**: shipped upsert
  1 337.1 ms vs plain insert without a conflict clause 1 342.3 ms (overlapping
  ranges). A conflicting write is measurable: the control arm writes every
  payload twice and pays 1 303.5 ms per *first-pass* write (the second pass
  measured separately: the run's transaction is 21.04 s vs 10.79 s, i.e. +95 %)
  with 64 000 exact conflicts and 7 042 B WAL per payload row.
- **The unique index is still probed in the 0-conflict case** (both statement
  forms maintain it); removing it is part of the 462 ms index share, not of an
  "arbitration" term.
- **Retained size**: 250 k pre-loaded rows raise the shipped write from
  1 337.1 to 1 341.3 ms in this campaign (+0.3 %, inside noise). This does not
  reproduce the previous edition's ×2.15 claim at 6.63 M rows; that claim is
  **withdrawn** as unsupported at this scale, and the production gap remains
  **OPEN** (§14).
- **Dead tuples**: deleting 250 000 rows and writing into the resulting heap
  (`upsert_after_delete_dead_tuples`, supplement) gives 1 389.7 ms vs
  1 388.9 ms for the clean 250 k retained arm — **no measurable effect** at
  this size. A "vacuum before retry" remedy is therefore not supported and is
  not proposed.

### 8.5 Prototype corrections and withdrawn prototype results

- `copy_staging_prototype` (temp table) accumulated the staged rows: each move
  re-upserted every earlier write's rows. The evidence of the defect is in the
  data itself — its within-transaction slope is **3.04×** (last write 2.6× the
  first) and its WAL is 16.8 KB/row, ~4.6× the shipped arm. That arm is
  **superseded** and not used for any conclusion.
- The corrected prototype (truncate the staging relation after each move,
  unlogged relation, same transaction, same rows, same `ON CONFLICT`) is
  measured in §8.5b.
- Inline `VALUES` was compared on fresh keys with one atomic transaction, so
  the previous edition's 8 000-conflict artifact is not present. It is faster
  than the shipped form, but it inlines every value into SQL text; that is not
  acceptable for user data (no bind parameters, 4.5 MB statements) and it is
  reported only as attribution evidence.

### 8.5b Form comparison — FACT (measurement)

Same payload, same index set, same atomic transaction, three independent runs:

| Campaign | Arm | median ms/write | min | max | WAL B/row | client CPU per 8 k rows |
|---|---|---:|---:|---:|---:|---:|
| `bench-…T130936Z` (`8f7379d8…`) | `upsert_unnest` | 1 312.1 | 1 296.7 | 1 319.7 | 3 644.6 | 0.74 s |
| | `recordset_prototype` (single JSONB document) | **735.6** | 693.5 | 753.2 | 3 644.5 | 0.12 s |
| | `copy_staging_unlogged_prototype` (truncated) | 692.1 | 678.1 | 725.6 | 3 645.0 | 0.17 s |
| | `upsert_after_delete_dead_tuples` | 1 389.7 | 1 371.2 | 1 452.7 | 3 808.9 | — |
| `bench-…T131755Z` (`886c3dca…`) | `upsert_unnest` | 1 546.9 | 1 287.7 | 1 563.8 | 3 644.6 | — |
| | `recordset_prototype` | **792.3** | 791.8 | 924.2 | 3 644.5 | — |
| | `upsert_unnest_retained` (250 k) | 1 557.9 | 1 502.8 | 1 581.9 | 3 809.7 | — |
| | `recordset_prototype_retained` (250 k) | **856.2** | 797.3 | 1 123.3 | 3 809.4 | — |

The single-document form is **1.69–1.95× faster** (1.78×/1.95× at empty table,
1.82× at 250 k retained, 1.69× retained in the confirmation run), with identical
WAL per row, identical persisted values, identical null coverage and zero
conflicts. `pg_stat_database.blks_hit` is 38.4 per row for both forms — the
server does the same index and heap work; the difference is parameter encoding
and decoding.

### 8.6 Waits, locks and I/O — FACT (measurement)

Across all clean runs: `max_ungranted_locks = 0`, `pg_blocking_pids` always
empty, cluster-wide ungranted locks 0. The writing backend's sampled states were
dominated by `none:active` (51–72 %) and `Client:ClientRead` (18–41 %, i.e. the
client encoding/serialising the next payload), with occasional
`IO:DataFileExtend`, `IO:WalWrite`, `IO:WalSync`, `LWLock:WALWrite`. No lock
wait of any kind was observed — the publication transaction is **not** blocked
by another session in this environment. Whether the *dev* run was blocked was
never established and is not claimed.

I/O deltas are retained per run in the artefact (`io_delta`, `wal`,
`db_counters`). Example (`upsert_unnest`, rep 1): 233 251 632 WAL bytes for
64 000 rows, `blks_hit` 2 457 640 (38.4/row), `blks_read` 7, `temp_bytes` 0,
`tup_inserted` 64 000, `xact_commit` 2.

### 8.7 The ~70 s/write hazard — not reproduced; guard added

840 first-pass write samples across the four campaigns (48 of them from the two
defective staging arms of the first campaign) contain no outlier above 2.6× the
run median; the slowest clean single write is 3.60 s, and the confirmation run's
largest ratio is 1.42×. The previous edition's
~70 s/write observation is therefore **not reproduced** under the corrected
method. Candidate explanations and what the evidence now says:

| Candidate | Status |
|---|---|
| Pre-existing rows made every write a conflict/update | **REFUTED**: the conflicts control (100 % conflicts) costs 1.30 s/write first pass and 2.6 s including the repeat — nowhere near 70 s. |
| Staging-table accumulation | **REFUTED for this case**: reproduced deliberately (§8.5) and produces 3×, not 60×. |
| Checkpoint/WAL saturation immediately after a 6.63 M-row seed | **OPEN**: plausible and untested at that size; the 250 k retained arm shows +0.3 %. Smallest next measurement: seed 6.63 M rows, run the same atomic transaction twice with wait sampling. |
| Host I/O starvation while the user's import and other agents ran | **OPEN**: plausible; the original observation shares the host with the user's live import. Not controllable here. |

`reproduce.py` therefore records every write sample, and the summariser reports
the max/median ratio per run so a re-occurrence is visible rather than silent.

---

## 9. Index-cost experiment — finished, partial resolution

The 2026-11-27 experiment aborted on duplicate synthetic keys. It is now
finished: injective keys per row and per write, three repetitions per variant,
fresh database per run. Outcome (all at 0 conflicts, exact counts):

| Variant | Indexes present | median ms/write | min–max |
|---|---|---:|---|
| `index_none_insert` | pkey only, plain insert | **880.5** | 868.6–917.6 |
| `insert_plain_control` | pkey + all six secondary, plain insert | **1 342.3** | 952.7–1 503.5 |
| `upsert_unnest` | pkey + all six secondary, upsert | 1 337.1 | 1 057.2–1 471.6 |
| `index_only_unique` | pkey + `uq_…_dims` | 1 155.2 | 1 004.0–1 155.2 |
| `index_no_gin` | all except GIN | 1 115.0 | 918.0–1 149.0 |
| `index_no_audience` | all except audience | 1 311.4 | 1 133.5–1 415.6 |

**Resolvable:** the whole secondary index set costs **1 342.3 − 880.5 =
461.8 ms/write ≈ 34 %** of a write at this size and retention (ranges do not
overlap). The confirmation run reproduces the same comparison at
1 160.9 − 846.9 = **314.0 ms ≈ 27 %**; the measured share is therefore
**314–462 ms (27–34 %)** across sessions, and only that range is claimed.

**Not resolvable at 3 reps:** per-index shares. `no_gin` (1 115.0) is faster
than `only_unique` (1 155.2), which cannot be true if the GIN index were the
only difference; the ordering is non-monotonic within the ±10 % noise, and the
confirmation run repeats the same non-monotonic ordering (`no_gin` 1 072.6,
`only_unique` 1 051.9). A point estimate of ~220 ms for GIN is visible but
**not separable**. Increasing repetitions, not the design, is what this needs.

**Consequence:** the experiment now prices the index set as a whole and does not
support removing any single index. Removals remain a decision for Codex and
would additionally need query-usage evidence (no runtime query plan evidence was
collected here). No index change is proposed by this research.

---

## 10. The one measured remedy: a single-JSONB bind form

**Finding (FACT, measurement).** The shipped write statement binds four arrays,
one of them 8 000-element `jsonb[]`. Encoding those arrays costs ~0.74 s of
client CPU per write, and the server pays the matching decode. Replacing the
four parameters with **one JSONB document** plus a set-returning function keeps
every value a bind parameter, keeps the same conflict target and index set, and
does the same heap and index work:

```sql
INSERT INTO aggregated_data (dashboard_id, graph_id, dims, metrics)
SELECT $1::uuid, r.graph_id, r.dims, r.metrics
FROM jsonb_to_recordset($2::jsonb) AS r(graph_id uuid, dims jsonb, metrics jsonb)
ON CONFLICT (dashboard_id, graph_id, ((dims)::text))
DO UPDATE SET metrics = excluded.metrics
```

Measured effect (same rows, same transaction, same index set): 1 312.1 →
735.6 ms (empty table) and 1 557.9 → 856.2 ms (250 k retained); the confirmation
run gives 1 369.2 → 719.5 ms and 1 359.6 → 806.7 ms. Relative saving
**−44 % to −47 % at empty table and −41 % to −45 % at 250 k retained**;
identical WAL/row (3 644.6 vs 3 644.5), identical `blks_hit`/row (38.4),
identical persisted values and null coverage, 0 conflicts.

Why this preserves every guard:

- `_canonicalize_dims` still runs per row before the document is built, so the
  bytes stored and indexed are unchanged; the conflict target is unchanged.
- Values stay bind parameters; no SQL text is built from data.
- Same single publication transaction, same lease renewals, same statement
  count per 8 000-row buffer, same `MAX_INTERMEDIATE_BYTES`-bounded payload
  (one document per buffer, ≤8 000 rows).
- Failure mode: a malformed document raises a SQL error inside the transaction,
  which rolls back exactly like a failed array bind today.

What remains unproven: the gain at production retention and scale. The delta is
a fixed per-write saving; whether the *relative* saving survives at millions of
retained rows and on the dev I/O path must be measured on the full 35-member
flow before any whole-import claim.

---

## 11. Hypotheses: refuted, withdrawn, open

| Hypothesis | Status | Evidence |
|---|---|---|
| Raising the deadline finishes the batch | **OPEN** (was "refuted") | §5.3: 11–26 % short at measured rates; untested |
| Unique-index conflict arbitration dominates the write | **REFUTED** | §8.4: 1 337 vs 1 342 ms with/without the conflict clause; conflicts cost +95 % only when they exist |
| Zero conflicts means no unique-index probe | **FALSE** | the probe is part of the 462 ms index share in both forms |
| Row `VALUES` is slower than `unnest` | **REFUTED** (old A/B invalid) | §8.2: 1 037.5 vs 1 337.1 ms; not usable in production |
| COPY staging is 1.8× faster than the upsert | **WITHDRAWN** (invalid comparison) | §8.5b: corrected prototype 692.1 ms is real but no better than the bind-form remedy |
| Dead tuples from a rolled-back attempt slow the retry | **REFUTED at 250 k rows** | 1 389.7 vs 1 388.9 ms |
| Retained data doubles the write at 250 k rows | **NOT SUPPORTED at this size** | +0.3 %; the ×2.15 claim at 6.63 M is withdrawn |
| Runtime verification is a leading bottleneck | **WITHDRAWN** | 4.18 ms/cycle → 0.64 s/attempt |
| Lease CAS per chunk is a leading bottleneck | **REFUTED as leading; measured** | 1.818 ms × 8 003 = 15.05 s ≈ 0.6 % of the publication need |
| The write is blocked by locks | **REFUTED in the owned environment** | 0 ungranted locks, empty `pg_blocking_pids`, 0 cluster-wide ungranted locks |
| Python per-row work dominates | **NOT SUPPORTED** | 121.5 ms per 8 000 rows ≈ 4.6 % of the publication need; bind encoding is 6× larger (§7.3) |
| The ~70 s/write case is a real per-write rate | **NOT REPRODUCED** | §8.7 |
| Windows bind-mounted source slows publication | **REFUTED (retained)** | image-baked `/app/src`, ext4 named volume |

---

## 12. Ranked bottlenecks with measured shares

Shares are relative to the **publication window of a 35-member attempt at the
observed rate** (≈2 349 s, §5.3). No share is invented for anything unmeasured.

1. **Aggregate upsert statement execution — dominant, measured components.**
   Per 8 000-row write at empty table / 250 k retained: 1 337 ms / 1 341 ms
   (1 369 ms / 1 360 ms in the confirmation run). Two additive components are
   measured inside that write: the secondary index set costs **314–462 ms
   (27–34 %)** and the four-array bind form costs **~576–650 ms (44–47 %)** —
   the part §10 removes. What remains after that removal (≈720–736 ms, of
   which 314–462 ms is still index maintenance) is heap insertion, WAL, the
   primary key and the round trip.
2. **Publication phase as a whole — ≈78 % of the flow** (2 349 s of the
   ≈3 022 s the attempt needs at measured rates; derived, §5.3).
3. **Preparation phase — ≈22 % of the flow** (673–701 s for 35 members in A/C;
   94 s for 6 members in B). Not decomposed into loader/parse/aggregate/parts
   (**OPEN**).
4. **Filter-option rebuild inside the publication transaction — unmeasured.**
   `rebuild_options` (`ingestion_batch_worker.py:182-230`) runs 3 lease CAS plus
   one `SELECT DISTINCT` per filter field over that graph's freshly written
   rows, plus a save. Bound: a handful of statements; cost unknown at 7.1 M rows
   (**OPEN**, §14).
5. **Verification boundaries — measured, negligible** (0.64 s per attempt).
6. **Per-chunk lease CAS — measured, small** (15.05 s ≈ 0.6 % of the
   publication need), plus 0.79 s of graph-existence SELECTs.
7. **Frontend query and render — entirely unmeasured** (**OPEN**). Nothing in
   this report attributes the plateau to the browser; the plateau is arithmetic
   (§3) regardless of what the browser does.

---

## 13. Recommendations

### 13.1 R1 — Replace the four-array bind form with one JSONB document (implementation-ready)

- **Justification:** §7.3 and §10. Measured −44 % to −47 % per write (empty
  table) and −41 % to −45 % (250 k retained) across four sessions, with
  identical SQL work, values, nulls and conflict semantics.
- **Scope:** `src/mkobi/data/storage/manager.py::_write_set_based` — change the
  statement to `jsonb_to_recordset` and build one document parameter instead of
  four arrays. No schema, migration, durability, validation or lease change.
- **Files:** `src/mkobi/data/storage/manager.py`; tests under
  `tests/` that assert statement shape/rows written (e.g. the existing storage
  manager tests) and a new case for an 8 000-row buffer.
- **Dependencies:** none.
- **Compatibility risks:** `jsonb_to_recordset` requires an array of objects
  with the declared keys — a malformed element raises inside the transaction
  (rollback, same failure class as a bad bind today); a single document is
  larger than each array but the buffer ceiling already bounds it; PostgreSQL
  versions before 9.4 are irrelevant here (deployment is 18.x).
- **Tests:** identical stored `dims`/`metrics` JSON and identical
  `(dims::text)` index keys before/after; invalid payload still rejected;
  duplicate canonical keys within one `ON CONFLICT DO UPDATE` statement
  still refuse atomically; separate-statement updates and `clear_old` remain unchanged.
- **Measurable target:** per-write median ≤ 900 ms at 8 000 rows with the same
  index set and ≤250 k retained rows in the owned container (measured
  735.6–856.2 ms); then a full 35-member replay must show a shorter publication
  window with unchanged persisted data and unchanged revision/lease behaviour.

### 13.2 R2 — Keep canonicalisation, validation and every guard; do not cache runtime verification

- The previous edition proposed caching the verified runtime per token and
  generation and skipping canonicalisation for "already prepared" rows. **Both
  are withdrawn.** A token/generation does not prove that graph, filter, layout
  or processing rows are unchanged, and prepared Pydantic records are not proof
  of storage-canonical JSON.
- What is already authorized and already delivered: task 179 batched the
  verification reads from 21 to 5 SELECTs at fixed boundaries. Measured cost
  after that change is 0.64 s per attempt (§6.3), so **no further optimization
  of this path is warranted**; it is not a bottleneck.

### 13.3 R3 — Do not present a deadline increase as an optimization

At measured rates the 2 400 s budget is 11–26 % short (§5.3). If Codex wants to
test a larger deadline, the smallest experiment is: rerun one 35-member baseline
with `MANAGED_BATCH__JOB_TIMEOUT_SECONDS` raised by ~50 % on an owned
environment, sampling `pg_stat_activity`/`pg_stat_wal` throughout, and compare
per-write cost in the second half of the window with the first half. Until that
exists, "longer deadline" is untested, and it cannot make the import faster.

### 13.4 R4 — Truthful progress (unchanged, separately authorized as task 178)

1. Two determinate stages only: "uploading n/N" and "preparing n/N" from the
   member counts the server actually has.
2. Everything after preparation is an indeterminate named stage ("publishing",
   "building filter options"); never a percentage, never 99 as "almost done".
3. Never show an ETA or a committed row count — publication rows are
   uncommitted and invisible, and per-write cost is not constant.
4. Say "prepared; publication in progress" rather than implying numeric
   nearness; `PUBLISHING` is not externally observable (§4).
5. Distinguish "failed while reading member 4" from "all members prepared, then
   failed inside publication"; today both read
   `PROCESSING_FAILED / Managed batch could not be processed`.

### 13.5 R5 — Index evidence for Codex, no removal proposed

The measured secondary-index share is 34 % of a write (§9). Per-index shares
are not resolvable at 3 reps, and no query-usage evidence was collected. Any
index change should first be justified by query plans of the real dashboard
reads, which is the smallest next measurement in §14.

### 13.6 R6 — Withdrawn recommendations

- Skip/soften `_validate_aggregates` or `_canonicalize_dims` (measured 4.6 %
  client share; the canonicalisation is what makes the unique index key equal to
  the stored value).
- Cache runtime verification (see 13.2).
- COPY → staging as an unqualified win (corrected prototype is 692 ms/write but
  needs a staging relation and is no better than R1's 736 ms).
- "Raise the deadline and it finishes."
- "Zero conflicts proves index arbitration is free."
- "Retained data doubles the write" at 250 k rows (not supported).

---

## 14. What is still unmeasured, with the smallest next measurement

| Item | Status | Smallest executable next measurement |
|---|---|---|
| `rebuild_options` cost (`SELECT DISTINCT` × filter fields over freshly written rows) at full size | **OPEN** | Time the seven DISTINCT queries inside one transaction against an owned 7.1 M-row table loaded from a bounded deterministic seed; report median of 3. |
| Preparation internals (loader, parse, aggregate, part write) per member | **OPEN** | One worker process with an owned dataset and per-phase monotonic timestamps; or reuse the 141 timing harness with `worker-log` durations at INFO. |
| Dashboard option/aggregate query cost | **OPEN** | `EXPLAIN (ANALYZE, BUFFERS)` of the exact option and chart queries against an owned full-size dataset (read-only, no production rows). |
| Browser figure construction | **OPEN** | Frontend performance marks around the chart data fetch and the first painted figure on a loopback dev stack, with the same 11-graph dashboard. |
| Full 35-member replay before/after R1 | **OPEN** | The B07 bounds with the historical inventory in an owned environment, one baseline + one R1 build, publication window and persisted-data comparison. |
| Per-index cost resolution | **OPEN** | Repeat §9 with ≥10 reps per variant on an idle host. |
| The ~70 s/write case | **OPEN** | Seed 6.63 M rows, then run the same atomic transaction twice with wait sampling and checkpoint logging. |
| Production's 2.15–2.73 s/write vs the sandbox's 1.31–1.56 s | **OPEN** | In-worker instrumentation of one owned full-size publication: per-write client CPU, server-side statement time, and `pg_stat_io` deltas. |
| Whether a longer deadline completes | **OPEN** | §13.3. |

A 64 000-row atomic transaction with 250 k retained rows is a **bounded model**,
not a full-inventory proof. No whole-import speedup is claimed from it.

---

## 15. Cleanup proof (owned resources)

Every container was created by this task with `--label mkobi.task=176` and a
`mkobi-176-` name, and removed by the same script run that created it
(`docker rm -f -v`). Verification executed after the last campaign:

```
$ docker ps -a --filter label=mkobi.task=176 --format '{{.Names}}|{{.Status}}'
(no output)
$ docker ps -a --filter name=mkobi-176- --format '{{.Names}}|{{.Status}}'
(no output)
$ docker volume ls --filter label=mkobi.task=176 --format '{{.Name}}'
(no output)
$ docker volume ls --format '{{.Name}}' | Select-String "mkobi-176"
(no output)
$ docker network ls --format '{{.Name}}' | Select-String "mkobi-176"
(no output)
```

The shared `postgres:18-bookworm` image remains (it is a public base image, not
an owned resource). The user's dev stack (`mkobi-app-1`, `mkobi-rq-worker-1`,
`mkobi-db-1`, `mkobi-redis-1`, `qdrant`) and the test stack
(`mkobi-test-test-db-1`, `mkobi-test-test-redis-1`) were never started,
stopped, reconfigured or written to. Databases created inside owned containers
were dropped with the container; no database or user was created on any shared
server.

Interruption during the campaign left no residue: the smoke container was
removed after the failed `pg_isready` probe, and the debug container
(`mkobi-176-debug`) was removed with its anonymous volume.

---

## 16. Artefacts and reproduction

### 16.1 Deliverable

`.ai/research/176-managed-import-performance/reproduce.py` — clone-runnable,
stdlib + `asyncpg` only:

```
uv run --with asyncpg python .ai/research/176-managed-import-performance/reproduce.py \
    --name mkobi-176-bench --reps 3 --writes 8 --retained 250000
```

It creates its own container, asserts the durability settings and the repository
schema identity, records plain `EXPLAIN` (no execution) plan identity, runs the
arms rep-major in fresh databases, verifies every persisted row, prints the
summary and removes the container. `--keep` leaves it for inspection; `--arms`
selects a subset. Raw JSON goes to `.ai/tmp/176-managed-import-performance/`.

### 16.2 Raw evidence (git-ignored, retained)

| Path under `.ai/tmp/176-managed-import-performance/` | Content |
|---|---|
| `bench-20261128T125827Z.json` | main campaign, 11 arms × 3 reps, all per-write samples, `sha256 d25613df…` |
| `bench-20261128T130936Z.json` | form comparison + dead tuples, 5 arms × 3 reps, `sha256 8f7379d8…` |
| `bench-20261128T131755Z.json` | retained A/B (`upsert_unnest` vs `recordset`, 0 and 250 k), 4 arms × 3 reps, `sha256 886c3dca…` |
| `bench-20261128T142717Z.json` | **confirmation run of the exact documented command**, 15 arms × 3 reps, `sha256 90d1f24d…` |
| `bench-20261128T143044Z.json` | post-edit smoke run of the delivered script (2 arms × 1 rep) after a lint-only change, `sha256 da76320c…` |
| `campaign-20261128*.log` | console output of the four campaigns |
| `python-per-row-cost.json` | `_validate_aggregates` / `_canonicalize_dims` / `json.dumps` samples |
| `verify-runtime-cost.json` | 5-SELECT cycle, lease CAS, graph-existence timings |
| `publication-windows.json` + `rederive_publication_windows.py` | the three publication windows re-derived from the log |
| `rederive_publication_windows.py`, `python_per_row_cost.py`, `verify_runtime_cost.py`, `summarize_campaign.py` | scratch analysis scripts |
| `worker-log-since-0920.jsonl`, `worker-upsert-timeline.csv`, `worker-window-1037-1119-nonmanager.txt`, `app-log-since-1030.log` | retained 2026-11-27 sanitized logs, re-parsed here |
| `publication-bench.json`, `explain-publication.json`, `prototype-b.json`, `bench_publication.py`, `explain_probe.py`, `prototype_ab.py`, `bench_indexes.py`, `bench_indexes_run.log`, `count_verify_runtime_statements.py`, `observe_worker_log.py`, `show_plans.py` | **2026-11-27 artefacts, retained for audit; superseded by the corrected benchmark and not used for any conclusion except where §1 says so** |

No private or production rows are retained: payloads are synthetic and
deterministic, and the logs were sanitized at capture time.

---

## 17. Scope statement

This report identifies the phase that consumes the time (aggregate publication),
quantifies the cost components it can measure (secondary indexes 34 %, bind form
44 % removable, Python 4.6 %, lease/verification ≤2 %), withdraws the claims the
review listed, and proposes one small, guard-preserving implementation with a
measured target. It does **not** accept `G-IMPORT-PERF`, does not claim a
whole-import completion time, and does not modify production code.

Signed: researcher
