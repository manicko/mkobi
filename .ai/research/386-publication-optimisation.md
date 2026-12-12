# 386 — Publication baseline re-establishment (PERF-02, Phase D step D0)

- **Task:** `386` — re-derive the publication phase's dominant term. **Milestone:** `PERF-02`.
- **Step:** **D0 only** — re-establish the publication baseline and its run-to-run spread in an exclusive host window. No source, test or migration was changed. L1–L4 are separate, Tech-Lead-gated steps and were **not** started.
- **Repo:** `C:\py_dev\mkobi\.worktrees\neon-pixel`, HEAD `ece52c8b`, `src`/`tests`/`alembic` unchanged since the Phase A revision `5a6fafe7` (`git diff --quiet -- src tests alembic` → exit 0). The running images therefore already represent HEAD's publication code.
- **Licensed scope this baseline feeds:** `.ai/research/386-publication-validation.md` §5 (L1–L4 and the §5.4 `no-go` precondition). D0 does not implement any of it.

## 0. Verdict

- The reference for Phase D is **runs 5–6** (verified-empty table, frozen instrument): `store_ms` **median 390,584.5 ms (390.6 s)**, **spread 0.51 %**, T1 **median 466.7 s** (spread 0.89 %), `preparation` **median 47.6 s** (spread 7.48 %), peak worker RSS **429.5–438.4 MiB** (inside 512 MiB). Runs 5 and 6 agree to 0.51 % (≪ 8 %), so two runs are accepted per the agreed rule.
- The spread does **not** approach the 28 % `no-go` ceiling, so the licensed scope is **not** empty and the `no-go` clause is **not** triggered. (Whether to spend the licence is the Tech Lead's call; D0 stops here.)
- **Table size is ruled out** as the driver of the earlier contamination: a verified-empty run (run 4, `store_ms` 432.8 s) is indistinguishable from the populated invalid set (444.2 s median). The separation between Phase A's quiet window and this one is a **1.6× store-phase slowdown** while `preparation` is unchanged — an environmental property of the window, quantified in §8.
- The significance threshold is **max(reference spread, after spread)**, together with a **drift control** taken after the last licensed change (§10). A change is a finding only if its delta exceeds the after-spread *and* the drift control; anything smaller is reported as below the measurement's resolution (`PERF-R4`).

## 1. Window proof (start and end)

`docker ps` at both ends shows only the expected projects: the `code_base` project (its sole container is `qdrant`, label `com.docker.compose.project=code_base`), this worktree's `mkobi-neon-pixel-926ae853` (app, rq-worker, redis, db) and `mkobi-test-neon-pixel-926ae853` (test-db, test-redis). The only additional container is `buildx_buildkit_default` — an idle Docker build-cache builder (0.01 % CPU, ~10 MiB, no compose project, up 31 h); recorded, not a foreign workload.

| | START `2026-12-12T17:03:46Z` | END `2026-12-12T18:10:42Z` |
|---|---|---|
| Free / total physical RAM | 3,026 / 15,645 MiB (80.7 % used) | 2,238 / 15,645 MiB (85.7 % used) |
| Host CPU (avg logical, `Win32_Processor`) | 0 % | 1 % |
| Live compose projects | `code_base`, `mkobi-neon-pixel-926ae853`, `mkobi-test-neon-pixel-926ae853` | identical |

Raw proofs: `.ai/tmp/386/d0-window-start.txt`, `.ai/tmp/386/d0-window-end.txt`.

**Host caveat (recorded, not hidden).** Throughout the invalid window the host was busy: 67 of 132 host-monitor samples (~51 %) had a non-ours process above 25 % CPU (Defender `MsMpEng` to 92 %, `svchost` to 167 %, `dllhost` 58 %, the OpenCode agent to 185 %, plus the measurement's own `pwsh` samplers to 289 %), and free memory fell to 1,244 MiB. This is the ambient load that separates this window from Phase A's "least-contended" run (§8); it was **not** the containers (all inside their cgroup caps).

## 2. Environment manifest (frozen; re-read at run time)

| Item | Recorded value |
|---|---|
| Revision | HEAD `ece52c8b`; `src`/`tests`/`alembic` byte-identical to `5a6fafe7` |
| Host | AMD Ryzen 7 250 w/ Radeon 780M; 16 logical CPUs; 15,645 MiB RAM |
| Images (same IDs as Phase A) | app `e238fa402220`, rq-worker `2b71c16065cd` |
| Worker cgroup | `Memory=536870912` (512 MiB), `MemorySwap=1073741824`, `NanoCpus=500000000` (0.5 CPU) |
| app / db cgroup | each `Memory=1073741824` / `MemorySwap=2147483648` / `NanoCpus=1000000000` |
| redis cgroup | `Memory=268435456` / `MemorySwap=536870912` / `NanoCpus=500000000` |
| PostgreSQL | 19.0 (Debian 19.0-2.pgdg12+1); `shared_buffers=128MB`, `work_mem=4MB`, `effective_cache_size=4GB`, `jit=off`, `max_connections=100` |
| Accepted policy (worker env) | `MANAGED_BATCH__MAX_TOTAL_EXPANDED_BYTES=536870912`, `MANAGED_BATCH__MAX_AGGREGATE_ROWS=1400000`, `MANAGED_BATCH__JOB_TIMEOUT_SECONDS=3600`; `MAX_INTERMEDIATE_BYTES=134217728`, `CHUNK_ROWS=2000` at defaults |
| Corpus | 11 `.csv.gz`, **34,220,706** compressed bytes; per-file SHA-256 in `.ai/tmp/386/d0-corpus-sha256.txt`. The retained corpus archives were present and reused; each run imports them into a **fresh** dashboard per protocol. |
| Sample figures (every run) | 1,044,533 source / 886,198 eligible / 158,335 excluded / 677,349 stored aggregate rows; 8 graphs; `published_revision` → 1; 89 flushes (1,216–8,000 rows each) |

## 3. Instrumentation per run (a) worker, (b) host, (c) PostgreSQL

The **frozen reference instrument** is the last row's configuration (see §9).

| Runs | (a) Worker-process timing | (b) Host monitors | (c) PostgreSQL GUCs |
|---|---|---|---|
| 1–3 (invalid) | shipped `managed_batch_stage` only; **no added in-process timers** | RSS sampler `docker stats --no-stream` **3 s** + WMI `Win32_PerfFormattedData_PerfProc_Process` **10 s** | `log_statement=none`, **`log_min_duration_statement=0`**, `log_duration=off`, `log_min_duration_sample=-1`, `log_statement_stats=off`, `log_parameter_max_length=-1` (parameters **not** emitted) |
| 4 (control) | same | same (both on) | same (logging **on**, `=0`) |
| 5–6 (reference) | same | RSS sampler **3 s** only; WMI **off** | **`log_min_duration_statement=-1`**; rest unchanged |
| 7 (logging pair) | same | RSS sampler 3 s only; WMI off | `log_min_duration_statement=0` (on); rest unchanged |

Change points: `log_min_duration_statement` `-1 → 0` at **17:03:5xZ** (before run 1); `0 → -1` at **~17:43:0xZ** (after run 4 finished 17:42:26, before run 5); `-1 → 0` at **~18:00Z** (before run 7); `RESET` to default `-1` at **18:10Z**. `log_parameter_max_length` stayed at its default throughout but **no bind parameters were written** (0 `parameters:` lines; max log line 1,771 chars), so statement logging did not dump the 8,000-row JSON documents. WMI host monitor ran 17:04:44Z → ~17:43Z only.

## 4. Reset protocol and per-run table state (unchanged; verified empty each run)

Before every measured run: **delete the previous run's dashboard** (API `DELETE /dashboards/{id}`, 204), then `TRUNCATE aggregated_data, dashboard_filter_values`, then `VACUUM (ANALYZE)`, then assert `count(*)=0`, `pg_total_relation_size` in the hundreds of kB, each index at its minimum, `n_dead_tup=0`. Every reset printed `RESET_OK`; the POST-RESET state is **identical on runs 4–7**.

| Run | Prev dashboard deleted | PRE-RESET (rows / size / dead) | POST-RESET (verified) | POST-RUN (rows / size / dead) |
|---|---|---|---|---|
| 4 | run 3 `728d95ba…` | 4,295,702 / 6,703 MB / 0 | **count=0 / 80 kB / heap 0 / dead 0 / max index 16 kB** | 677,349 / 1,013 MB / 0 |
| 5 | run 4 `28a56184…` | 677,349 / 1,013 MB / 0 | identical (count=0 / 80 kB / dead 0 / max index 16 kB) | 677,349 / 1,013 MB / 0 |
| 6 | run 5 `0014b9aa…` | 677,349 / 1,013 MB / 0 | identical | 677,349 / 1,012 MB / 0 |
| 7 | run 6 `cc416aa0…` | 677,349 / 1,012 MB / 0 | identical | 677,349 / 1,013 MB / 0 |

The three reference/control runs therefore share one comparison unit: identical verified-empty start (`0 / 80 kB`) and identical post-state (`677,349 / ~1,012 MB / dead 0`). Raw captures: `.ai/tmp/386/d0-run{4..7}-reset.txt`, `d0-run{4,5,6}-tablestate-post.txt`.

## 5. Per-run results

| Run | Role | Table start | `store_ms` | `prep_ms` | T1 (s) | peak RSS MiB | store/wall |
|---|---|---|---:|---:|---:|---:|---:|
| 1 | invalid (populated, logging+WMI on, contended) | 2,263,655 | 444,188.421 | 47,447.993 | 532.117 | 406.3 | 83.0 %* |
| 2 | invalid (same) | 2,941,004 | 446,198.659 | 57,493.944 | 542.381 | 417.1 | — |
| 3 | invalid (same) | 3,618,353 | 434,185.076 | 51,094.270 | 513.505 | 443.2 | — |
| 4 | **instrument control** (empty, logging+WMI on) | 0 | 432,822.032 | 54,329.732 | 510.51 | 441.9 | 84.9 % |
| 5 | **reference** (empty, frozen) | 0 | 389,593.330 | 49,419.149 | 468.751 | 438.4 | 83.1 % |
| 6 | **reference** (empty, frozen) | 0 | 391,575.702 | 45,854.445 | 464.590 | 429.5 | 84.4 % |
| 7 | logging pair (empty, logging on, WMI off) | 0 | 424,360.961 | 51,371.522 | 502.585 | 434.7 | 84.9 % |

`*` run 1 wall = 292.146 s from the retained Phase A harness fact.

**Medians / spreads:**

| Metric | Reference runs 5–6 | Invalid runs 1–3 |
|---|---|---|
| `store_ms` | **min 389,593.3 / median 390,584.5 / max 391,575.7 → spread 0.51 %** | min 434,185.1 / median 444,188.4 / max 446,198.7 → 2.70 % |
| `prep_ms` (duration_ms) | min 45,854.4 / median 47,636.8 / max 49,419.1 → 7.48 % | min 47,448.0 / median 51,094.3 / max 57,493.9 → 19.66 % |
| T1 (s) | min 464.590 / median 466.670 / max 468.751 → 0.89 % | min 513.505 / median 532.117 / max 542.381 → 5.43 % |
| peak RSS MiB | 438.4 / 429.5 (max 438.4, inside 512) | 406.3 / 417.1 / 443.2 |

## 6. Why the invalid set is invalid (and *not* because of table size)

`aggregated_data` at the start of run 1 already held **2,263,655** live rows (three 677,349-row dashboards left by earlier PERF-02 Phase A imports plus two 115,804-row partials), i.e. **run 1 did not start empty**. Runs 2 and 3 then added one 677,349-row dashboard each (starts 2,941,004 and 3,618,353). The set is inadmissible for comparison because **rows accumulated with no reset** *and* the window was instrumented/host-contended — **not** because of table size and **not** because of dead tuples.

The clue that first pointed at the environment was the **2.70 % spread across a 60 % difference in starting row count** (2.26 M → 3.62 M): if table size drove `store_ms`, a 60 % row swing could not produce a 2.7 % time swing. The instrument control confirms it: **run 4 on a verified-empty table (432.8 s) is indistinguishable from the populated invalid set (444.2 s median)**. Table size does not slow the import at this scale.

Correction to an earlier reading: the retained multi-dashboard table showed `n_dead_tup=0` throughout with autovacuum running (last observed 18:10:35Z). The ~6.7 GB was **accumulated live rows** (4.3 M rows across dashboards), not dead-tuple volume.

## 7. Same-field proof (store_ms ⊆ finalize→terminal)

Phase A's `239,810.7 ms` and the D0 reference's `390,584.5 ms` are the **same field** (`store_ms`), not a reconstruction-vs-shipped mismatch. The store span lies inside the finalize→terminal wall, and both numbers are the same fraction of it:

| Run | `store_ms` (s) | finalize→terminal wall (s) | store / wall |
|---|---:|---:|---:|
| Phase A run 1 | 239.81 | 292.146 | 82.1 % (validation §1.4) |
| D0 run 4 | 432.82 | 509.772 | 84.9 % |
| D0 run 5 | 389.59 | 468.903 | 83.1 % |
| D0 run 6 | 391.58 | 463.953 | 84.4 % |
| D0 run 7 | 424.36 | 499.684 | 84.9 % |

A 390 s store cannot fit inside Phase A's 292.146 s wall, so Phase A's 239.8 s is the *real* store span of the same field, ~82–85 % of the wall in both window. Phase A's figure is **not** relabelled. The two numbers differ because the **store phase is 1.6× slower in this window** (§8), while `preparation` is unchanged (~50 s both).

## 8. The store-phase environmental slowdown (a window property, not a footnote)

Phase A (quiet, "least-contended" run 1) → D0 reference (this window, frozen instrument): `store_ms` **239.8 s → 390.6 s (+150.8 s)** while `preparation` stays ~50 s. The slowdown is confined to the store phase. Its measured decomposition:

- **Instruments (measured, instrument control):** run 4 (empty, logging+WMI on) 432.8 s vs runs 5–6 (empty, frozen) 390.6 s → **≈ 41.2 s**. Run 7 isolates it: logging `run7 − run6 = 32.8 s`; WMI monitor `run4 − run7 = 8.5 s`.
- **DB server execution (excluded):** on the empty table the surviving per-flush `execute` durations in run 4 are 165–490 ms → **≤ 45 s for 89 flushes**. The server is not the residual.
- **commit + WAL, stage-event emission (excluded by boundary):** both occur **after** the store timer closes (architecture §1); they are outside `store_ms`.
- **gate query, lease renewals, `graphs_exist` (excluded):** measured at ms-scale.
- **Ambient residual ≈ 150.8 s (bounded, not isolated):** the store phase running 1.6× slower under this window's host load (Defender/agent/WSL, §1), affecting the worker-side store (staging Parquet decode + per-row Python write-side + DB waits). It **could not be isolated** into components without re-instrumenting `store_prepared` (the route-3 timers), which D0 forbids (no source change). It is therefore reported as a **property of the measurement window**, not a code cost.

**Consequence:** the reference (390.6 s) is only valid for comparisons taken **in the same window**. A before/after that crosses a window change is not comparable (plan §7.2). This is why D0 adds a drift control (§10).

## 9. The frozen reference instrument

**Frozen configuration = the shipped `managed_batch_stage` events (`publication_committed.store_ms/options_ms/overlap_ms`, `preparation_completed.duration_ms`) + shipped per-flush `Upserted N aggregates` INFO log + a single RSS sampler (`docker stats --no-stream`, 3 s) + PostgreSQL statement logging OFF + WMI host monitor OFF.**

Why this is fair and must be held constant on **both** sides of every Phase D comparison:
- The timing Phase D must move is the **shipped** `store_ms`/`preparation_completed`, present in every after-run and impossible to remove; so both sides are timed by those (not by Phase A's reverted route-3 timers and not by external probes).
- The **single RSS sampler** is retained because Phase A used it and the 512 MiB peak-RSS invariant must be read every run; it is a cheap cgroup read, and the logging pair (run 6 vs 7) holds it constant.
- The **WMI host monitor** and **PostgreSQL statement logging** are the only things Phase A did not have; both are OFF on both sides by this freeze.

Phase A's 239.8 s used in-process timing + a single RSS sampler with no DB logging and no WMI, so it is instrument-comparable to this reference in kind; the residual 150.8 s gap is window/host load, not the instrument.

## 10. Phase D obligations derived from D0

1. **Significance threshold = `max(reference spread, after spread)`.** With the reference at **0.51 %** on `store_ms`, a change is a finding only if its `store_ms` delta **exceeds the after-run spread *and* the drift control**. Anything smaller is reported as **below the measurement's resolution** (`PERF-R4`), not as an effect.
2. **Drift control is the first obligation after the last licensed change.** Because the window moved 1.6× between two windows, a ~30 s effect could be swamped by a window change despite the 0.51 % within-window spread. After the last licensed change (L1–L4), take **one control run of the unchanged baseline** — revert the code commits with a **path-scoped** `git stash push -- <explicit public paths>` + `git stash pop`, or run them in a throwaway worktree at the pre-change revision — and compare it with the reference's **390.6 s**:
   - if the control **drifts from the reference by more than the spread**, every delta in the set is **bounded by that drift** and reported as `effect ≥ measured delta − drift`, not as a point value;
   - if the control **reproduces within the spread**, the deltas stand as measured;
   - the control's **table state and instrumentation are recorded exactly as every other run** (§3–§4).
3. Every comparison set keeps the frozen instrument (§9); a comparison crossing a window change is reported as not comparable.

## 11. Operational note (beyond this task)

The retained multi-dashboard table reached **6,703 MB at ~4.3 M live rows** with `n_dead_tup=0`; **autovacuum ran regularly** (observed at 17:24, 17:33, 17:51, 18:00, 18:10Z) and kept dead tuples at zero. The volume is **accumulated live rows across dashboards**, not dead-tuple buildup. Separately, run 4 shows an empty table (80 kB) and a populated table (6.7 GB) import at the **same** speed, so at this scale **growth is a storage/ops concern, not an import-throughput concern**; it belongs to the residual list (partitioning / retention), not to Phase D's code work.

## 12. Licensed scope this baseline serves

`.ai/research/386-publication-validation.md` §5.1–§5.2 (L1 guard the additive key render; L2 dict-level additive check; L3 Pydantic-free record; L4 one-slot prefetch) and §5.4 (`no-go` clause). D0 establishes the admissible baseline and spread those changes must be judged against; it implements none of them.

## 13. Artefacts (`.ai/tmp/386/`)

`d0-window-start.txt`, `d0-window-end.txt`, `d0-corpus-sha256.txt`, `d0-run{1..7}-result.json`, `d0-run{1..7}-worker.log`, `d0-run{1..7}-db.log`, `d0-run{4..7}-reset.txt`, `d0-run{4,5,6}-tablestate-post.txt`, `d0-run123-tablestate.txt`, `d0-run123-tablestate-post.txt`, `d0-rss.txt`, `d0-hostmon.txt`, and the harness (`d0_run.ps1`, `d0_reset.ps1`, `d0_runset_reset.ps1`, `d0_rss_sampler.ps1`, `d0_hostmon.ps1`, `d0_tablestate.ps1`, `d0_summarize.ps1`). None of these is shipped.
