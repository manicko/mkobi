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

`docker ps` at both ends shows only the expected projects: the `code_base` project (its sole container is a foreign unmanaged service, label `com.docker.compose.project=code_base`), this worktree's `mkobi-neon-pixel-926ae853` (app, rq-worker, redis, db) and `mkobi-test-neon-pixel-926ae853` (test-db, test-redis). The only additional container is `buildx_buildkit_default` — an idle Docker build-cache builder (0.01 % CPU, ~10 MiB, no compose project, up 31 h); recorded, not a foreign workload.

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

---

# Phase D, `L1`: the append path (recorded before `L2`)

- **Revision:** `3f81f492` (`L1`), worker image named per section; `src` tree was `3f81f492` for the guarded side and `42016391` for the pre-change side (see §15.1).
- **Evidence label:** **[M]** measured in the 0.5-CPU worker container against the recorded corpus or its declared slice; **[C]** read from the code named.

## 14. A dashboard that already holds the corpus cannot be re-loaded (functional finding, outside the licence)

**This is the most consequential measurement of Phase D and it is not a performance figure.** It is
a functional defect recorded here because it was found here. `386`'s licence does not cover it:
`.ai/research/386-publication-validation.md` §5.3 names `detect_append_overlap`'s second full staging
pass as "named as a next measurement", not licensed. The successor is task `389`
(`.ai/tasks/todo/389-append-overlap-outlives-the-execution-lease.yaml`), which is independent of
`386` and must not be folded into a performance commit.

**The block [M].** On dashboard `c2253fe2-c361-41c3-b0ae-e5b7cf8056a9` the first publication of the
eleven corpus members completed normally (run 20: 677,349 stored rows, one revision increment,
`store_ms` 272,658.4, peak RSS 433.4 MiB). The **second** publication of the same members — the
APPEND path — failed on **all three attempts** (batch `b98258c7-1f79-4014-a183-7d02f9025f61`,
created 19:52:44.787Z):

| attempt | `finalizing_started` | stopped | wall | failure site |
|---|---|---|---|---|
| 1 | 19:53:36 | 19:56:49 | 193 s | `renew_publication`, `ingestion_batch_worker.py:475` |
| 2 | 20:02:08 | 20:05:00 | 172 s | same |
| 3 | 20:07:15 | 20:12:34 | 319 s | same |

All three raise `AppException: Batch state changed or its deadline elapsed`. **No `Upserted …
aggregates` line exists for the batch**, so no flush ever ran: neither the stored-row probe
(`_existing_metrics_by_key`) nor any branch of `_merge_additive_chunk` executed.

**The mechanism, read from the code and confirmed by the timing [C/M].** `stop_heartbeat` runs at
`:452`; the same-session renewal at `:453` succeeds; the only work between that renewal and the
failing one at `:475` is `detect_append_overlap` (`:463-474`) — a second full pass over the prepared
stream (`iter_prepared_graph_chunks` again) plus `segment_key_overlap` — and **nothing renews the
120 s execution lease while it runs**. The pass therefore outlives the lease, and the post-overlap
renewal finds it expired.

**The measurement of that pass [M].** It is not instrumented per stage, so it is priced from the
slice where it *does* complete. Its own `overlap_ms` on three runs at **80,688 stored rows**:
**22,495.7 / 20,379.7 / 21,570.3 ms = 0.2788 / 0.2526 / 0.2673 ms per stored row**, i.e.
**0.25–0.28 ms/row**. × **677,349** = **171–189 s**, against a **120 s** lease. The full-corpus
failure was observed at 193 s, inside that projected band — the projection and the observation agree.

**Atomicity held [M].** The next pre-reset read on that dashboard, taken after the batch was
declared failed, showed exactly **677,349 rows**, the same heap size, and no second
`publication_committed` event: the failed publication wrote nothing and the dashboard kept
revision 1.

**Recorded consequence, stated plainly: a dashboard that already holds this corpus cannot be
re-loaded with the accepted envelope.** That is a functional defect, not a performance figure. It
is not fixed here; fixing it is task `389`'s licence, and it must not ride in on a `perf(PERF-02):`
commit.

## 15. Oracle (c): the guard's neutral branch on a live append

### 15.1 Scope substitution, declared before the numbers

`386` §5.2's oracle (c) is *"a second publication onto an already-published dashboard, proving the
merged totals are unchanged and that the guard's neutral branch is neutral"*, and it is a
**correctness** oracle, independent of any timing window. Its full-corpus form is **blocked by
§14**: a second full-corpus publication cannot start, on either revision. The identical protocol
therefore ran on a **declared slice**: the first **10,000 data rows of each of the same eleven
members** (3,721,178 compressed bytes; 110,000 source rows → **80,688** published and stored
aggregate rows; 8 graphs; **12** flush writes).

Per dashboard: reset and prove the table empty (count 0, 81,920 B, largest index 16,384 B,
`n_dead_tup` 0), apply the Theiss package, publish the eleven members once, then publish the same
eleven members **again to the same dashboard with no reset in between**. The second publication is
the APPEND path: the store is non-empty, the probe runs, keys are rendered, the merge fires. The
overlap arm was exercised on every second publication (level `key_overlap`, confirmed through
`POST …/load` with generation, warning revision and report digest).

Two fresh dashboards carry the comparison: **A** on the pre-change source (`42016391` — see §16.1),
worker image `0333749a…`; **B** on `L1`, image `c10f1b1e…`. A third pre-change dashboard **A′**
(runs 34/35) exists only because the reset before B deletes A and truncates the table: the per-key
join below needs a live pre-change dashboard beside B. A′ ran with B's 80,688 rows still in the
table, so neither its `store_ms` nor its RSS is used for anything.

### 15.2 Both branches exercised, and the result

| dashboard | code | pub 1 `store_ms` | pub 2 `store_ms` | rows after pub 2 | revision | `publication_committed` per batch | flush writes (pub 2) | attempts (pub 1 / pub 2) | peak RSS MiB (pub 1 / pub 2) |
|---|---|---:|---:|---:|---|---|---:|---|---|
| **A** `df39dadd` | pre-change | 32,370.5 | 69,336.2 | **80,688** | 1 → 2 | 1 + 1 | 12 | 1 / 2 | 418.0 / 432.0 |
| **B** `ed62063a` | `L1` | 35,180.3 | 75,024.9 | **80,688** | 1 → 2 | 1 + 1 | 12 | 1 / 3 | 272.7 / 342.1 |
| **A′** `7920b7b9` | pre-change | 39,465.2 | 77,443.2 | **80,688** | 1 → 2 | 1 + 1 | 12 | 1 / 3 | not sampled |

- Publication 1 on each dashboard exercises the guard's **taken** branch (empty store: no probe,
  no key render). Publication 2 exercises the **neutral** branch (non-empty store: probe runs, keys
  render, merge fires). Both are now measured end to end on the same data.
- **The stored row count after the second publication is 80,688 on all three dashboards** — the
  unique-key count of the first publication, not twice it: the second publication merged in place.
- **Revision and commits:** each batch emitted exactly **one** `publication_committed` event and
  advanced the revision by exactly one (1 → 2). No revision moved inside a batch. The extra attempts
  on a second publication (A 2, B 3, A′ 3) are confirmation/queue round-trips and committed
  nothing — the atomicity evidence, and it is code-independent: A and A′ differ in attempt count on
  the *same* pre-change code.

**Per-key comparison, rule stated exactly.** Dashboards A′ (pre-change, live) and B (`L1`), joined
on the stored identity `(graph name, dims::text)`, read in one ordered merge pass; every float leaf
compared as `repr(float(f"{value:.12g}"))` (**twelve significant decimal digits**), every string,
null, key and list compared exactly, key sets required to match one for one:

- keys: 80,688 vs 80,688, **0 mismatches, 0 one-sided**;
- **rounded 12-significant-digit mismatches: 0 of 80,688**;
- raw equality: **8,322 of 80,688** rows differ (10.31 %), float tails only. Example — one key
  (`Динамика объемов`, 2024-01-03, `RENEWAL`): `112.84826360799998` on A′ vs `112.848263608` on B,
  with every count `118` on both sides. That is the aggregation's tail, the class the byte-identity
  differential already documented, not the merge's.
- **Exact-merge signature on both sides:** across 80,688 `eligible_facts` values, **322,752**
  measure `observed` counts and **161,376** pair `joint_observed` counts, **zero are odd** — the
  second publication doubled every additive count exactly, on A′ and on B alike.

**Readiness surface.** Identical between A and B, because a package-bound dashboard emits no
verdict by construction (`data_service.py:702` returns before `filter_fields_readiness`;
`dashboard_service.py:879` returns `None` before `publish_filter_readiness`):

- detail read: `package_binding` present, `effective_filters` **null**, no declared filters;
- flat aggregated read, with the submitted `audience` filter **and** without any filter:
  **409 `dashboard_package_query_required`**, response bodies byte-equal between A and B;
- managed package query (`audience: "W 30-50"`, `entity_scope.dimension_mode: brand`, empty
  scopes): **200**, 11 charts, payloads equal under the same twelve-significant-digit rule with the
  response's own `generation.dashboard_id` masked (its only differing leaf).

No `generation_mixed` outcome can arise here, and nothing the four verdicts could reach differs
between the two sides.

### 15.3 What this oracle does and does not cover

- The comparison ran on **12 flush writes**, not the corpus's 85, and the slice's dimension-value
  distribution is not the corpus's. It exercises every code path in order (fresh publish → probe →
  key render → merge → in-place update) but not the corpus's key width, cardinality or per-flush
  cost distribution.
- It is a **correctness** result. No timing conclusion is drawn from any of these six publications.
- The full-corpus append path — the production re-load shape — remains **blocked** (§14), so there
  is no corpus-scale append evidence for or against `L1`; the guard's neutral branch is proven on
  the slice only.

## 16. The append path's per-row `store_ms` is roughly double the fresh path's, and nothing here attributes it

On this slice the second publication's `store_ms` is **1.96–2.14×** the first for identical row
counts (A 69,336.2 / 32,370.5 = 2.14; B 75,024.9 / 35,180.3 = 2.13; A′ 77,443.2 / 39,465.2 = 1.96),
with `overlap_ms` reported and counted **separately** (20,379.7–22,495.7 ms, outside `store_ms`).

The candidates, named but **not attributed** — nothing in this set separates them:

1. the per-chunk stored-row probe, `_existing_metrics_by_key` (`manager.py`): one `LATERAL` join per
   chunk whose `dims::text` equalities seek the 1.27 GB unique arbiter;
2. in-place update of 80,688 existing rows against seven indexes (the UPSERT's conflict arm), which
   the fresh path never pays;
3. the merge itself (`merge_additive_metrics` per row, and — today — three
   `validate_additive_metrics` calls per row; see the correction in
   `.ai/research/386-publication-validation.md` §1.2).

Recorded as: **the append path's per-row cost is roughly double the fresh path's**, which is the
production re-load shape (`W-4`) and is measured nowhere else. It is not attributable from this
data, and no share is claimed.

### 16.1 Provenance of the two sides (for a hostile reader)

The pre-change side was **not** a `git stash` and **not** a throwaway worktree: the `L1` change was
already committed, so the single file `src/mkobi/data/storage/manager.py` was overwritten in place
with `git show 42016391:src/mkobi/data/storage/manager.py`, verified with
`git diff --quiet 42016391 -- src` → exit 0 (the whole `src` tree equalled `42016391`), the worker
image rebuilt, and the committed file restored afterwards (`git diff --quiet -- src` → 0). `tests/`
is never copied into the production image (`docker/Dockerfile` prod copies pyproject/lock/README,
`src/`, the frontend dist and `alembic` only), and a 324-file content comparison of a retained
pre-change image against the `L1` image differs in exactly two entries —
`src/mkobi/data/storage/manager.py` and its compiled `__pycache__/manager.cpython-313.pyc` — with
`frontend/dist` and `alembic` byte-identical. The only image difference between the sides is the
`mkobi` source file.

### 16.2 Artefacts (`.ai/tmp/386/`)

`l1-oracle-run21-result.json`, `l1-oracle-run2{1,3,5}-worker.log`, `d0-run{20,30,32,34}-result.json`,
`l1-oracle-run{31,33,35}-result.json`, `l1-oracle-run{31,33,35}-worker.log`,
`l1-oracle-{A,B}-docs.txt`, `l1-oracle-{A,B}-components.txt`, `l1-oracle-compare-live.txt`,
`l1-readiness-oracle-{A,B}-{detail,flat,package}.json`, `l1-oracle-reset-{A,A2,B}.txt`,
`l1-rss-*.txt`, `l1-oracle-corpus`-slice scripts and the sliced corpus under `oracle-corpus/`.
Scratch only; none of it is shipped.

# Phase D window: the gate, the interference, and the spans

**No run of the set was taken.** The pre-registered gate failed before the first import and the set
was not started. This part records, as analysis of the gate and **not as a result of the set**: the
gate reading, the three pinned images, the two-arm differential, the characterisation of the
interference the gate mis-measured, and `L1`'s span spread. The protocol
(`.ai/research/386-publication-window-protocol.md`) was **not amended**; its rules are the judge's.

## 17. The gate reading, verbatim

Probe: `.ai/tmp/386/window_calibration.py`, pure stdlib, no `mkobi` import — a fixed 200-key
`json.dumps` × 20,000 plus a fixed integer loop × 28,000,000, three repetitions, the minimum
recorded, run through `docker exec` in the worker container under its declared
`NanoCpus=500000000` / `Memory=536870912`.

| # | time (UTC) | min (s) |
|---|---|---:|
| 1 | 22:06:53 | 2.690 |
| 2 | 22:07:22 | 2.713 |
| 3 | 22:07:51 | **3.014** |
| 4 | 22:08:20 | 2.699 |
| 5 | 22:08:48 | 2.701 |
| 6 | 22:09:13 | 2.690 |

min 2.690 / max 3.014 / median 2.700 → `(max − min) / median` = **12.02 %** (`/min` = 12.07 %).
Five of the six minima lie within **0.86 %** of one another; the sixth is 11.6 % above the median.
The pre-gate sizing run had already shown the same shape: `2.716288, 2.687135, 4.590869` (a 4.59 s
repetition). **No import was taken, no run of the set was started.** Evidence:
`.ai/tmp/386/window-gate.txt`, `stall-characterisation-raw.txt`.

## 18. The three pinned images (verified by content, not by tag)

| variant | revision | image ID | `src/mkobi` content check |
|---|---|---|---|
| **V0** | `42016391` | `sha256:706b4f033f4af51217c9206fd89910f74a45f7ea70de21668cd455903a974ac7` | 161 `.py` files, 0 missing, 0 extra, **0 content differences** (2 files differ only CRLF↔LF) |
| **V1** | `3f81f492` manager + `42016391` models | `sha256:7b0b263755da4237a5c35b590038b038eddab2e82f3fa0adef3739f5c3fce8b7` | 161 files, **0 content differences** (1 encoding-only) |
| **V2** | `dfb368e4` (`src` of HEAD `7ffbf893`) | `sha256:cc27b93a6b11a583f2c726588d2771043b491ca62123fd23a6d8bd077b031acb` | 161 files, **0 content differences** (2 encoding-only) |

Outside `src/mkobi` the three are identical — `frontend/dist`, `alembic`, `pyproject.toml`,
`uv.lock`, the full `site-packages` listing and every distribution's `METADATA` hash compare equal
across V0/V1/V2 — so they differ only in the `mkobi` source layer. The raw CRLF↔LF differences are
an encoding artefact of building from LF working copies over a CRLF checkout; normalised, the trees
are equal to the revisions.

## 19. The two-arm differential (`7ffbf893`)

Two cases violate two arms at once. **Verdicts agree (both refuse) in both; the messages narrow.**

- **A population overrun beside a pair with sums but no joint count.** The model builds nested pair
  models *before* the coverage validator runs, so the pair arm pre-empts the population arm on both
  sides: the old text names `A pair without a joint observation has no pair sums` only, the new text
  is that sentence bare, and `Observed count exceeds eligible facts` appears in **neither**.
- **Two pairs, one without a joint count and one missing a sum.** The old path reports
  `2 validation errors` naming **both** pair sentences; the fast path raises the **first** pair's
  sentence only. Verdict equal, message narrower.

No test depended on message aggregation; the divergence is pinned by two tests rather than fixed,
and the 28-case differential still has **0 verdict differences**.

## 20. The interference the gate measured — and why its threshold is dimensionally wrong

Same probe, unchanged, **40 invocations back to back** (2026-12-13 22:13:27–22:20:22 UTC, 422.9 s,
worker container on image V1, `NanoCpus=500000000`); every invocation logs its three repetition
durations and its minimum.

**Minima distribution (n = 40):** median **2.693 s**, min **2.630**, max **3.276**, p10 **2.632**,
p90 **2.722** (nearest rank); 36 of 40 lie within 3.8 % of the floor; **4 of 40 (10.0 %) exceed
median + 2 %** (2.766, 2.788, 3.136, 3.276).

**Implied stall magnitude and the bias on a run** — the judge's arithmetic:

- `Δ = max − median = 3.276 − 2.693 = 0.583 s`;
- `k = 4 events / (422.9 s / 3600) = 34.05 per hour`;
- **bias on a 200 s run** = `k × Δ / 200 = 34.05 × 0.583 / 200 = 0.0992 s = 0.050 %`.

**The repetition-level view, which the minimum hides.** 120 repetitions: median 2.744 s, **mean
3.433 s**, floor 2.630 s, max 5.392 s; **42 of 120 (35 %) exceed 3.5 s** and 35 exceed 4 s; the mean
excess over the floor is 0.803 s, i.e. **96.3 s of the 422.9 s (22.8 %) of probe wall time is lost to
discrete stalls**. The stalls are ~2 s long and hit roughly one window in three; the minimum of three
repetitions discards a single stalled repetition by construction, which is why the minima sit at the
floor while a third of the windows do not.

**Episodic, not continuous.** The floor is stable — 36/40 minima inside a 3.8 % band, no drift across
seven minutes — and the interruptions are discrete. That is the first kind the protocol names: a
stable floor with discrete interruptions, absorbed by a long run and controlled by the pair rule,
not a drifting floor. But at ~0.57 interruption per minute the duty cycle is high, so the reading
that matters for a 200 s run is the raw one, not the minima one: if the run met the probe's duty
cycle it would be inflated by up to `200 × (3.433 / 2.630 − 1) ≈ 61 s (30.5 %)`, and if it met only
the minima tail it would be inflated by 0.05 %.

**The inflated and the false verdict.** The gate **failed** on a 0.32 s exceedance of one 2.7 s
minimum, whose effect on a 200 s run is `0.32 / 200 = 0.16 %` — 74 % of the probe's 12.02 %, and
far inside 5 %. At the same time, five of its six minima agreed to 0.86 % while the probe was losing
22.8 % of its wall time to stalls the minimum hides. So on this host the gate is **falsely rejecting
a run-level jitter of 0.16 % and blind to a probe-level loss of 22.8 %**: it certifies short-window
jitter, not the set's noise floor. That is the measurement's conclusion about the rule, and it is
the reason the answer to "is this host runnable" belongs to the paired, interleaved set — not to a
2.7 s probe.

## 21. `L1`'s span: three determinations and their spread

Identical method (sum of 85 per-chunk `perf_counter` intervals around `_aggregate_key`, 8,000-row
chunks, the corpus's own 677,349 stored rows of dashboard `abdbac62`, no publication), same
container, image **V1** `7b0b2637…` for the new determinations so the function is the pre-guard one:

| determination | `S` (ms) | µs/row | chunk min / max ms | image |
|---|---:|---:|---|---|
| original (Phase D) | **10,908.6** | 16.10 | 32.9 / 294.0 | `c10f1b1e…` |
| new 1 | **9,968.5** | 14.72 | 39.0 / 202.9 | `7b0b2637…` |
| new 2 | **9,113.4** | 13.45 | 25.7 / 201.3 | `7b0b2637…` |
| new 3 (extra replicate) | **8,848.0** | 13.06 | 42.9 / 200.0 | `7b0b2637…` |

The three the protocol needs (original + the two requested) give **median 9,968.5 ms, spread 18.01 %**;
all four give **median 9,540.95 ms, spread 21.60 %**; the three V1 determinations alone give median
9,113.4 ms, spread 12.30 %. The values fall monotonically over about an hour of measurements
(10.91 → 8.85 s), which is a window property, not a code property. `S` is therefore a **band,
8.85–10.91 s, median 9.54 s** (or 9.97 s on the prescribed three), and `R2`'s ratio inherits that
±10 % denominator.

## 22. The defect, named

*The gate's 5 % threshold is applied to a 2.7 s probe and was never normalised to the duration of
the runs it certifies; as written it is ~74× stricter than the same 5 % applied to a 200 s run.*

The protocol is not amended here — its rules are the judge's to change before anything is re-run.

---

# Phase E — the recorded shares, and the 0.74 pp that is not an error

The split's shares are **medians across three runs**, and a median of a sum is not the sum of
medians: the recorded Python write-side total is **29.29 %** while its four named components
(5.90 + 9.67 + 7.93 + 5.05) add to **28.55 %**, a 0.74 pp difference that is left unrepaired on
purpose — it is not a missing 0.74 pp of work, and it must not be redistributed into the
components or the remainder.

The table itself stays where it was recorded and is not re-issued here:
`.ai/research/386-publication-architecture.md` §6.3 (the measured split) and
`.ai/research/386-publication-validation.md` §5.4(a) (the consolidated shares and the
unattributed remainder). Task `386`'s Phase E criterion E1 carries the same sentence, so the
criterion and this record agree rather than diverging.

---

# Phase E - the licence as executed

This is the record `.ai/research/386-publication-validation.md` §7.8 requires and to which `386`'s E6
evidence line points: the licensed scope of validation §5.2 as it was actually spent. Every figure
below is already carried by a section of this file, by the validation record, or by a commit body;
nothing here is a new measurement.

## E1. Scope, and how it was spent

| change | revision | state | record |
|---|---|---|---|
| `L1` guard the additive key render | `3f81f492` | **applied** | commit body; §15 (oracle); §21 (span) |
| `L2` dict-level additive check | `dfb368e4` | **built, then removed** by `8367c1a2` | commits `dfb368e4`, `7ffbf893`, `8367c1a2`; decision `29c041a4` |
| `L3` Pydantic-free publication record | - | **not started** | validation §5.2/L3 |
| `L4` one-slot prefetch | - | **not started** | validation §5.2/L4 |

Four changes were licensed (validation §5.2). One shipped, one was built and removed, two were
never started.

## E2. `L1`, and the basis it is accepted on

With the stored-row map empty the identity lookup cannot match, so the key render and the per-row
copy were removed and the chunk is returned as-is (commit `3f81f492`). The evidence:

- output identity over the corpus's own **677,349** stored rows, replayed through the pre-change
  branch and the shipped method and compared under `json.dumps(..., sort_keys=True, default=str)`:
  one sha256 per side, equal (`20f5ad31…da09e6`), with the populated-graph negative control proving
  the guard cannot silently disable merging (commit `3f81f492`); the slice-scope append oracle in
  §15 shows the same identity end to end on a live second publication;
- the removed work's span, **8.85–10.91 s per publication across four determinations, median 9.54 s,
  spread 21.6 %** (§21);
- two paired deltas of **40.1 s and 8.7 s** (commit `3f81f492`), both inside the **18.7–26.6 %**
  spread that the same commit records between runs of identical code. **No phase-level effect is
  claimed.**

The acceptance basis is therefore not a measurement above a threshold: it is that the removed work
is **unreachable** -- with an empty stored-row map the lookup cannot match, so the render cannot
change a result -- which is a proof about the code, not a timing (decision `29c041a4`, register row
`PERF-R6`). That decision is the recorded supersession of the window protocol's revert rule for this
change: the threshold governs timing-based changes, and this change is judged by unreachability.

## E3. `L2`: proved, then removed on the principle

`L2` read the six invariants out of a shape-certain dict instead of
`AggregateCoverage.model_validate`, and fell back to the model for anything else (commit
`dfb368e4`). It was proved: the differential cost of the replaced function was **5.05–5.75 s per
publication** (25.8 µs/row pre-change against 17.3 µs/row shipped -- a **1.49×** ratio, not the
15.0–20.8× the lanes' microbenchmark implied, validation §1.2), and the equivalence held over the
corpus's **677,349** stored rows and over the **28** adversarial documents -- the 26 cases of the
original differential plus the two two-arm cases added by `7ffbf893` -- with no verdict difference
(commits `dfb368e4`, `7ffbf893`).

It was removed anyway (commit `8367c1a2`, decision `29c041a4`). The shape predicate mirrored the
model's schema -- a widened model would disable it silently, a narrowed one would leave it more
permissive -- and the refusal class became branch-dependent. The recorded principle is **one
authoritative schema: the boundary validates through the model, and performance may not fork the
contract** (`PERF-R6`). **The effect was real and the removal is on the principle**; it was measured,
not discarded as wrong, and its 2.6–3.2 % of `store_ms` is recorded as real (decision `29c041a4`).
Retained with it: `enforce_population_invariants` and `enforce_pair_sum_parity`, with the
module-level `_pair_measures` they need, as the single implementation of the rules, called by the
model validators (commit `8367c1a2`) -- the store reaches them only through
`AggregateCoverage.model_validate`, so they are not a second path.

## E4. `L3` and `L4`, unspent, and what reopens each

`L3` (14–28 % of `store_ms`, validation §5.2/L3) never started: its estimate came from the same
host-microbenchmark × 1.686 bridge that overestimated `L2` by 3–4× (decision `29c041a4`). It reopens
only on a direct measurement of the staging decode-versus-construction split, its own falsifier
(staging at ≥ 70 % Polars decode falsifies the estimate and must revert the change, validation
§5.2/L3 rollback) and measured RSS headroom against the 512 MiB ceiling (the same row's oracle).
`L4` never started because its ceiling is `min(staging, DB-busy)` (validation §5.2/L4, §2 D-3):
shrinking staging first lowers that ceiling, so `L4` is measured only after `L3`. The two licences
are cumulative -- `L3`'s conditions must all hold and `L4` waits on `L3`'s result -- and neither
reopens alone.

## E5. What the licence never touched, and the share each carries

| component | share of `store_ms` |
|---|---:|
| staging + record construction | **37.30 %** |
| DB round-trip | **29.18 %**, of which ~**25.7 %** of `execute` is a client-side `json.dumps` on the worker (validation §1.3) |
| Python write-side, total | **29.29 %** |
| — `validate` (dims bytes + record validation) | 5.90 % |
| — `addval` (returns to its recorded share now that `L2` is removed) | 9.67 % |
| — `key` (the term `L1` removes by unreachability) | 7.93 % |
| — `doc` (document build) | 5.05 % |
| worker dict assembly | 1.05 % |
| DB probes | 0.26 % |
| lease renewals | 0.21 % |
| the gate query | 0.001 % |
| explicitly unattributed remainder | 2.52 % |

The shares are **medians across three runs** (validation §5.4(a)), and a median of a sum is not the
sum of medians: the write-side total is 29.29 % while its four named components add to 28.55 %, and
that 0.74 pp difference is left unrepaired on purpose (the Phase E section immediately above).

The **untimed publication remainder** -- the single commit and its WAL flush of ~677 k rows over
seven indexes plus the heap, the advisory lock, `enter_publication`, `store_overlap_report`, the
deadline CAS and `complete_publication` -- sits outside `store_ms` by construction and is measured by
nothing in this record (validation §5.3). It is the largest named unknown and carries **no figure
assigned**, because nothing measured it.

## E6. The environment finding, as a property of the measurement

§20 measured the host, not the code: over 120 probe repetitions the floor is 2.630 s, the median
2.744 s and the mean 3.433 s, so **22.8 % of wall time is lost** to discrete ~2 s bursts recurring at
roughly one every two minutes, while the floor itself does not drift (36/40 minima inside a 3.8 %
band). Runs of identical code in this window spread **18.7–26.6 %** (commit `3f81f492`). The
consequence is a property of the measurement: **on this host an effect below ~3 % cannot be
demonstrated by the phase timer** -- `L2`'s differential effect was 2.6–3.2 % of `store_ms` (decision
`29c041a4`) -- which is why its licence could not be spent as a timing, and why no further
Python-side change is proposed here.

## E7. What the successors owe

- **`389`** makes a corpus-scale APPEND startable: the append-overlap pass outlives the 120 s
  execution lease before the first flush (§14), and `389`'s scope is to remove exactly that.
- **`390`** profiles a fresh publication and an APPEND end to end at corpus scale and prices the
  staging split, and delivers the environment duty cycle and the decode-versus-construction split as
  its headline results -- the two measurements `L3` is waiting on.
- **`388`** audits and decides the `aggregated_data` index block against `390`'s two-path profile
  (decision `29c041a4`, register row `PERF-R7`).
