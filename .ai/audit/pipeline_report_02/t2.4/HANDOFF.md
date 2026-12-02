# T2.4 harness — handoff

Written at the 80 %-context stop, 2026-11-30. Assume no prior knowledge of this
work. Everything below is either verified in a receipt or explicitly marked
unverified.

## 1. What this is

The managed-ingestion benchmark harness for Task 2 of the pipeline investigation.
It runs a **production-shaped, mount-free, 35-member ingestion** against a
disposable stack, and records enough evidence per run for the campaign's gates
(G1) to be judged. Production code is never modified; everything lives under
`.ai/audit/pipeline_report_02/t2.4/`.

Evidence goes to `.ai/tmp/t24-evidence/` (git-ignored scratch, but the only copy
of the receipts — treat it as data).

## 2. Harness inventory

### `t2.4/bench/` — the run path

| File | Role | Verified |
|---|---|---|
| `docker-compose.bench.yml` | disposable stack: project `mkobi-t2`, own volumes, `app` on `127.0.0.1:18890`, image `mkobi/codex-review:182`, B07 limits, probe code in a **named volume** (`probe_code`, seeded by the one-shot `probe-seed` service), evidence in `probe_out` | yes — `docker compose config` renders, and 10+ full runs executed |
| `bench.uninstrumented.yml` | arm **U**: no probe volume, empty `PYTHONPATH`/probe env (`!override` replaces the worker volume list) | yes — every U run used it |
| `bench.inert.yml` | arm **N**: probe installed, `MKOBI_PROBE_INERT=1` (seams patched, wrappers inert) | yes — the 1-member A/B used it |
| `run_measured.ps1` | **the measured-arm runner**: gate-receipt check → ledger gap → fresh DB → arm read-back → counter reset → run → evidence export (stack still up) → worker stop → teardown → ledger append | yes — W4/U8/U9 ran through it |
| `run_step.ps1` | older smoke runner (1 member); still works but lacks the arm/ledger/evidence discipline | partially — used for S05 and the A/B |
| `run_full.py` | 35-member driver over the REST contract; delegates HTTP to the Task 1 client; groups charts ≤4 per request; asserts 11 charts, `published_revision`, per-group counts | yes — 11 charts on every run since window E |
| `preflight.py` | dataset / B07 envelope / stack shape / **path classes** / disk / ports / quiescence | yes — 7/7 on every run |
| `quiescence.ps1` | Windows-side gate: containers, `background_load` (mean/p90/max + attribution + sampler share), vhdx evidence, **gap read from `ledger.jsonl`** | yes — passes on every run |
| `ledger.py` | append-only `ledger.jsonl`: `append` / `last` / `gap` | yes |
| `pg_snapshot.py` | db-side before/after snapshot: relation sizes, rows, coverage, per-graph, `pg_stat_io`, `pg_stat_wal`, `pg_stat_database`, `stats_reset`, arm state | yes (after the quoting fix) |
| `evidence_export.py` | writes the six per-run files: `oracle.json`, `metadata.json`, `counters.json`, `host.json`, `timebase.json`, `fingerprint.json` | yes — W4/U8/U9 produced all six |
| `db.py` | psql from a **throwaway client container** (never `docker exec` into the postmaster) | yes |
| `mount_control.py` | S00b positive control: host bind vs container-local, ≥10× per open | yes — 240× |
| `compare_background.py` | refuses a pair whose background means differ > 50 % | implemented, not exercised |
| `Dockerfile.candidate`, `bench.override.yml` | candidate image derived from the control image | renders, never built |

### `t2.4/shim/` — in-worker probe (arm I)

`sitecustomize.py` (activation gate: `MKOBI_PROBE_DIR` + **pid==1** or argv
marker or `MKOBI_PROBE_FORCE`), `worker_probe.py` (17 seams, self-time tree,
two clocks, row-level seams in F14a counter form, `path_classes`), `probe_recorder.py`
(vendored recorder), `test_span_model.py` (10 checks), `test_recorder_parity.py`
(field-identical vs Task 1's recorder).

### `t2.4/cgroup_sampler.py`

cgroup v2 series + `CLOCK_MONOTONIC_RAW` per tick + `timebase` block
(ratio, count, band, suspect). Runs **inside** the measured container.

## 3. Commands that work today

```powershell
# 0. prerequisites
$env:PATH = "C:\py_dev\mkobi\.venv\Scripts;" + $env:PATH
$py = "C:\py_dev\mkobi\.venv\Scripts\python.exe"
# private env file (already exists): .ai\tmp\t24-evidence\bench.env

# 1. static checks
& $py -m py_compile .ai\audit\pipeline_report_02\t2.4\bench\*.py      # (expand the glob)
ruff check --isolated --select E,F,W,I,B,UP,SIM --line-length 100 .ai\audit\pipeline_report_02\t2.4
& $py .ai\audit\pipeline_report_02\t2.4\shim\test_span_model.py
& $py .ai\audit\pipeline_report_02\t2.4\shim\test_recorder_parity.py

# 2. gate (stack must be DOWN), then preflight
pwsh -File .ai\audit\pipeline_report_02\t2.4\bench\quiescence.ps1 -Step <step>-gate -Out <dir>\gate.json
& $py .ai\audit\pipeline_report_02\t2.4\bench\preflight.py --json <dir>\preflight.json

# 3. one measured arm (does down -v, up, arm check, reset, run, export, teardown, ledger)
pwsh -File .ai\audit\pipeline_report_02\t2.4\bench\run_measured.ps1 `
  -Step U11 -Arm U -GateReceipt <dir>\gate.json `
  -ExtraCompose ".ai\audit\pipeline_report_02\t2.4\bench\bench.uninstrumented.yml" `
  -WorkDir <dir>
```

`run_measured.ps1` refuses to start without a gate receipt whose `ok` is true,
and refuses when the ledger gap is under 15 minutes. It ends with
`docker compose down` (volumes kept).

## 4. Where the campaign stands

| Window | What ran | Numbers |
|---|---|---|
| S05 | 1-member smoke, probe active | completed, 44,413 rows, 11 charts, probe doc via `os._exit` |
| A | W35 (35-member, instrumented) | **TIMEOUT** 2,400.19 s, `PROCESSING_FAILED`, 0 rows |
| B | row-seam F14a form + 1-member A/B | A/B invalid (growing table) |
| C | 1-member A/B (corrected) + U1 + N | A/B median **−4.41 %**; U1 **2,233.451 s**; N **1,758.332 s** |
| D | U2/U3/U4 | 1,843.876 / 1,844.425 / 1,649.856 s; chart read 503 at full scale |
| E | W + U5/U6/U7 | 1,635.578 / 1,639.823 / 1,643.810 / 1,651.927 s; chart read fixed (≤4 per request) |
| F | G1 re-baseline attempt | three harness defects found; no measured run |
| **G (last completed)** | **W4, U8, U9, U10** — first series with the full six-file evidence set | W4 **1,552.206 s** (excluded); **U8 1,562.400 s, U9 1,889.753 s, U10 2,096.808 s**; **δ = 28.28 %** (range 534.4 s, max/min 1.342) |

### Window G outcome, stated exactly

- All four runs produced **all six files, non-empty**, exported while the stack
  was up.
- **Timebase clean on every run**: ratios 0.999959 / 0.999956 / 0.999934 /
  0.999949 over 1,733–1,740 anchor intervals, QPC tick recorded.
- Oracle: **per-graph vector identical**, **coverage identical** (7,112,420),
  **counters identical** (893 flushes, Σ 7,112,420, max 8,000, 11 short, last
  5,557) — but the **`O4_key_set_digest` differs between U8, U9 and U10**. That
  mismatch is **settled** (2026-11-30, `digest-and-variance.md` §1): the old digest
  hashed the per-run `graph_id`, so it could never match; the exporter is fixed
  (chart-keyed, id-free, schema `/2`) and every retained content invariant agrees.
- **δ over the pre-registered set (U8–U10) = 28.28 %**, not the 0.37 % window E
  reported. The tier is not stable across these three runs, and the variance is
  host-side capacity, not data or cache: 89.7 % of δ is the upsert phase, I/O
  volume and fsync latency are flat, worker CPU-seconds rose 33 % for identical
  work. What remains unattributed is *which* host mechanism (§2.8 of the same file).


Reference: the historical baseline is **2,096.597 s** (P72). Every recent run is
**~25 % faster** than that, with identical workload (893 flushes, 7,112,420 rows,
max 8,000, 11 short writes, last 5,557, the F2 per-graph vector, 100 % coverage).
That gap is unexplained and is the campaign's live question.

## 5. Next step (exactly)

**SUPERSEDED 2026-11-30 by Amendment 2b: the campaign is cancelled and replaced by
the iterative PoC loop. Read §10 instead. Nothing below is authorisation to run a
full-tier arm.**

**See §9: four instruments were added and B1 (arm I, instrumented) completed on
2026-11-30 — use it, and fix the three items §9 lists before the next full run.**

1. **The digest question is settled — do not redo it.** `.ai/audit/pipeline_report_02/t2.4/digest-and-variance.md`
   (`§1`) shows `O4_key_set_digest` hashed the per-run `graph_id`
   (`uuid5(NS, f"{dashboard_id}:…")`, dashboard id fresh per run), reproduced the U10 value
   byte-for-byte from the retained database, and fixed the exporter to a chart-keyed,
   id-free digest (`oracle` schema `/2`, `O4_per_chart_components` recorded). The same file
   attributes δ (§2) and states the baseline protocol the campaign should adopt (§3):
   paired same-session A/B, 5–7 run distribution, plus the four missing per-run measurements
   (`pg_stat_io` latency columns, `RestartCount`, whole-run host load, gate gap arithmetic).
2. **δ = 28.28 % (U8–U10) is a property of the host, not proven to be a property of the
   tier**, and it contradicts window E's 0.37 % on the same workload. Until a paired baseline
   exists, no full-tier effect below ~20 % is purchasable; do not quote window-E precision.
3. The campaign decision the validator left open still stands: full-tier A/B can
   only claim ≥ 12.5–15 % effects, so only HYP-04's candidate and the direct
   quantities are worth the ~5.5 h; everything else belongs on the 7.1 M ballast
   rung.


## 6. Open defects and unverified items

- **`O4_key_set_digest` (fixed 2026-11-30)**: was keyed on the per-run `graph_id`; now
  chart-keyed and id-free, schema `mkobi.t24.oracle/2`, with `O4_per_chart_components`
  recorded so a future mismatch is diffable. The 200-row sample was also contentless
  (psql `-F '|'` split the concatenated column); it now stores `{graph_id, dims_md5,
  metrics_md5}`.
- **Gate gap arithmetic (open)**: `gate.json`'s `since_previous_step` overstates the
  interval by a constant **+63.1 min** in all three window-G gates (12.3/12.5/14.0 min
  actual vs 75.4/75.6/77.1 min reported). Do not quote that number; use the ledger.
- **`pg_stat_io` latency columns (open)**: `track_io_timing` was on and PG 18.6 exposes
  `read_time`/`write_time`/`writeback_time`/`fsyncs`/`fsync_time`, but `pg_snapshot.py`
  selects none of them — the measurement that would separate disk from CPU was discarded.
- **`RestartCount` (open)**: never recorded, and the containers are gone; the logs show
  no in-run restart (`db.log` has two `ready to accept connections` and no reinit).
- **`stats_reset` semantics**: `fingerprint.json` records the reset time, which is
  *before* the run start (it must be — a reset during the run would zero the
  counters). The requirement "later than the run start" should be read as "later
  than the previous run's end". Do not "fix" this by resetting mid-run.
- **`path_classes`**: `/opt/probe` and `/var/lib/postgresql` are empty in the U
  arm because they do not exist in the worker's namespace (recorded
  `exists: false`). That is correct, not a defect, but a checker expecting five
  non-empty classes will complain.
- **Arm I (instrumented) full run has never completed** since the row-seam
  counter form: W35 timed out before it. `Δ_shim` is therefore unmeasured.
- **`compare_background.py`** is written but never run.
- **OneDrive**: stopped since window C and **not restorable by the harness** (no
  `OneDrive.exe` findable). The gate refuses to pause it when no restore path
  exists. The user must start it.
- **`run_step.ps1`** still copies the sampler into `/tmp`, which fails on the
  read-only rootfs; only `run_measured.ps1` has the fix (copy into
  `/opt/probe-out`).
- **U2's `pg-after`** was never taken (window D operator error).

## 7. Pitfalls that cost hours (each with its fix)

1. **`docker exec … psql` into the db container reinitialises the cluster.**
   The postmaster sees a foreign child exit ("untracked child process … exited")
   and panics. *Fix*: always use `bench/db.py`, which runs psql in a throwaway
   client container on `mkobi-t2_default`.
2. **`docker cp` into the worker fails** (`rootfs is marked read-only`). *Fix*:
   copy into the writable evidence volume (`/opt/probe-out/…`).
3. **Sorting 7.1 M text keys in SQL** (a full `order by dims::text` digest) is
   unfinishable in a 2 GiB db. *Fix*: the order-independent aggregate in
   `evidence_export.oracle`.
4. **psql output is not cp1252.** Decode subprocesses as UTF-8
   (`encoding="utf-8", errors="replace"`), or the export dies mid-write.
5. **Doubled quotes in SQL** (`current_setting(''x'')`) are a syntax error when
   the statement arrives as an argv string. *Fix*: single quotes.
6. **The activation gate cannot use `-m` argv**: CPython has not populated
   `sys.argv` with the module name at `site` time. *Fix*: `os.getpid() == 1`.
7. **Sampling `CLOCK_MONOTONIC_RAW` per span** costs a syscall per span (621 ns
   vs 54 ns for `perf_counter`). *Fix*: sample every 256th span, anchor on spans
   > 250 ms, and never read `thread_time` on row seams.
8. **Per-span timebase ratios mixed denominators** (sampled raw vs all wall).
   *Fix*: `raw_wall_total`; and gate the per-span list on per-sample duration.
9. **A/B on a shared DB** grows the table between arms and confounds retention.
   *Fix*: TRUNCATE before **every** repetition, counterbalanced order, one login
   per session (`E2E_ACCESS_TOKEN`).
10. **The upload rate limit is 100 per hour per user** (`upload.py:206`). Three
    35-member runs plus smoke runs exhaust it; the counter lives in Redis under
    `upload:<user-uuid>` and a measured window must not delete it silently.
11. **`docker compose config` renders profiled services only with `--profile`.**
    `mount-control` is behind `profiles: ["control"]`.
12. **The gate reads `ledger.jsonl`**, not a passed timestamp — a hand-passed
    time produced a "−14.3 min" gap and a false failure.

## 8. Evidence layout per run

`<step>/` contains `gate.json`, `preflight.json`, `pg-before.json`,
`pg-after.json`, `driver/{result.json,client.json,driver.log}`,
`rq-worker.log`, `db.log`, `probe/cgroup/…`, and the six exported files.
`ledger.jsonl` (one line per step) is at `.ai/tmp/t24-evidence/ledger.jsonl`.

## 9. B1 window: instruments added and the first instrumented full run

### 9.1 Four instruments (added and verified 2026-11-30, no load)

| Instrument | Where | Verified by |
|---|---|---|
| `pg_stat_io` latency: `read_time`, `write_time`, `writeback_time`, `fsyncs`, `fsync_time` (12-column row, ms) plus a derived `io_latency` block with per-call ms | `pg_snapshot.py` `stat_io`, `evidence_export.fingerprint` (schema `/2`) | real `pg_snapshot before/after` + `fingerprint()` against the retained db: 12 columns, `read_ms_per_call` 0.5474, no query errors |
| `RestartCount` per service (db, redis, app, rq-worker) before **and** after, with the delta | `run_measured.ps1 Save-RestartCounts` → `restarts-{before,after}.json` → `host.json.restart_counts` (schema `/2`) | live in B1: 4 services, `restart_count` 0/0, `delta` all 0, image ids recorded |
| Whole-run host load (typeperf), not just the gate's 60 s | `run_measured.ps1`: sampler started before the driver, stopped after; `hostload.json` → `host.json.host_load_whole_run` | **partially**: the instrument works (20 s smoke: 8 samples, mean 1.7 %, max 3.2 %), but **B1 itself has no series** — the first version used a bare `typeperf` with a relative `-o` and wrote no CSV. Fixed to the gate's quoted, absolute-path invocation with captured stderr. |
| Gate gap arithmetic | `quiescence.ps1` `since_previous_step` now calls `ledger.py last` (one implementation, one number) and records `computed_by`/`evaluated_utc` | gate B1 reported 45.2 min; `ledger.py gap` and an independent recomputation agree to **0.0000 min** (window G: constant +63.1 min error). |

### 9.2 B1 (arm I, probe active, `log_min_duration_statement=0`, track=all)

`completed`, **T_e2e 1,790.985 s** (driver wall 1,972.1 s), 7,112,420 rows, 11 charts, six
evidence files non-empty, timebase **0.999947 clean**, counters 893 / Σ 7,112,420 / max
8,000 / 11 short / last 5,557, restart delta **0** on all four services, and
`O4_key_set_digest` **`f6a81b0e…f1c0`** — *the same value the corrected oracle produced
from U10's retained database*, so the id-free oracle now reproduces across runs. I/O:
read 62.29 GB, evictions 6.543 M, miss 2.3722 %, fsync 0.685 ms/call over 8,056 fsyncs.

Exclusive-time partition (`t24-timing/partition_b1.py` → `B1/partition.json`): self times
sum to **100.74 %** of T_e2e. Top five: `write_set_based` 30.92 %, `metrics_definition`
24.33 %, `prepare_batch` 23.68 %, `stored_coverage` 11.23 %, `chunk_read.items` 3.11 %.
Per flush: 893 writes over 1,363 s (mean 1.53 s, 5,218 rows/s). Server-side statements:
2,712 logged, **48.8 s total** (ROLLBACK 31.1 s / 110 calls, COMMIT 3.65 s) — the database
executes ~2.7 % of the run; the client path owns the rest.

**F18 is NOT met on this build.** Four leaves exceed 10 % of T_e2e (sum 90.2 %; clause
(ii)(d) allows ≤ 25 %), and two of them (`prepare_batch`, `write_set_based`) are containers
with no children in the document. Cause: the deployed shim has **17 seams** and none of the
D1 partition (`r_mdef*`, `r_cov*`, `r_pair*`) — the partition F18 requires does not exist in
the probe build. Per-level residuals also do not close (`store_prepared` −56 %) because
`parents` is not a single-parent tree in the document; the level test needs a real tree
rebuild from the recorder, not the `parents` sets.

### 9.3 Next step (blocking, in order)

1. **Restore the missing probe partition** (D1 seams) and rebuild the tree; until then no
   F18 verdict at any level is quotable and `write_set_based` (30.9 %, the largest leaf and
   the likely home of HYP-04) is unattributed.
2. **Get one whole-run host-load series** (the fix is in `run_measured.ps1`; B1's was lost)
   before quoting any host-capacity number.
3. Then the window-G baseline protocol (`digest-and-variance.md` §3): 5–7 unpaired runs for
   the distribution plus 4–5 same-session alternating pairs for a causal claim.
4. For the plan owners: 110 ROLLBACKs against 2,231 COMMITs in the write path is
   unexplained and worth one look before the next A/B. **Answered in §10.3: they
   are the API's per-request read sessions, not the write path.**

---

## 10. Closing window H (2026-11-30): every item's exact status

Written at the campaign stop. Amendment 2b cancels the full-tier series and
replaces it with the iterative PoC loop; **T35 anchor frozen at U8-U10 + B1
(n = 4)** and G1 closes as `NOT-REQUIRED`. Nothing below starts PoC work.

### 10.1 Three repairs, all verified by execution

| Item | Status | Evidence |
|---|---|---|
| Whole-run host sampler | **FIXED and proven** | `run_measured.ps1` starts `typeperf` with the gate's shape: counter quoted, absolute `-o`, `-sc 5400 -si 1`, stderr captured to `hostload-sampler.err`. 20 s smoke: finite `-sc 20` -> 19 rows, mean 2.223 %; a long `-sc` killed at 20 s -> 18 rows, mean 2.194 %, and all 18 rows were already on disk *before* the kill, so the kill does not truncate the series. Live: U11 2,182 samples / mean 15.943 %, U12 1,964 / 14.190 %, U13 2,018 / 14.715 %, D1b 157 / 9.659 %, D1c 164 / 12.582 %. **A run without a series is now VOID**: the runner writes `hostload.json` (`available:false` + stderr), appends `outcome = "void: no host-load series"`, prints `step ... is VOID`, exits non-zero. |
| D1 reader subtree | **DEPLOYED and verified** | `t2.4/reader-subtree-d1.md`: `rec` -> `r_hop`, `r_body` -> `r_decode` -> `r_rows` (`r_build` = its self) -> `r_cov` -> `r_pair` -> `r_mdef`, every row node in the F14a counter form. Nesting survives `asyncio.to_thread` through a `ContextVar` carrying the `rec` frame into the reader thread (`_push_attached`); every other `to_thread` call is forwarded untouched. Verified on two one-member runs (35.275 s and 41.402 s, 70 hops each, 132,104 rows, `install.error = null`). |
| `parents` single-parent tree | **IN PLACE** | Row seams record the structural parent name on their own frame, so a level residual can be computed from the document. `_pairing`'s second call site (the preparation reduction plan) is booked as `r_pair_other` via `ONLY_UNDER`, so no reader node carries two parents; `test_span_model.py::reader_tree` pins it. `db.commit` (2 sites) and `renew_publication` (3) keep several call sites by design and the verifier excludes them from level sums instead of double counting. |

### 10.2 D1 residual check, per level (D1c, one member, T_e2e 41.402 s)

| level | parent wall | sum(children) | residual | % of parent |
|---|---|---|---|---|
| `publish_prepared` | 30.138 s | 30.050 s | 0.087 s | 0.29 % |
| `store_prepared` | 29.961 s | 28.725 s | 1.236 s | 4.13 % |
| `rec` -> `r_hop` + `r_body` | 16.240 s | 16.239 s | 0.001 s | 0.008 % |
| `r_body` -> `r_decode` | 16.206 s | 16.204 s | 0.002 s | 0.013 % |
| `r_decode` -> `r_rows` | 16.204 s | 14.818 s | 1.387 s | 8.56 % |
| `r_rows` -> `r_cov` (`r_build` 0.916 s) | 14.818 s | 13.902 s | 0.916 s | 6.18 % |
| `r_cov` -> `r_pair` | 13.902 s | 10.390 s | 3.511 s | 25.26 % |
| `r_pair` -> `r_mdef` | 10.390 s | 9.702 s | 0.688 s | 6.63 % |

`r_mdef` = **9.702 s = 23.4 % of T_e2e** (132,104 calls, 73.4 us/call): HYP-04's
target is now an attributed leaf, not part of `rec`. `r_hop` = 1 ms over 70 hops.
B1's `store_prepared` -56 % residual is gone; its cause was reader children
attaching to no parent. Not instrumented, and declared in residuals:
`r_mdef_resolve` / `r_mdef_read` / `r_mdef_validate` (they need boundaries inside
`dashboard_packages/theiss/preprocessing.py:75-81`) sit in `R_r_mdef = 9.702 s`,
and `r_paircell` / `r_covctor` / `r_covdump` sit in the 3.511 s `R_r_cov`.

### 10.3 B1 client/server verdict: **not obtainable, and why**

Full note: `t2.4/b1-statement-log.md`. The daemon's `local` log driver rotated
`db.log` at its default 100 MB, so the artefact holds **130.95 s of a 1,790.985 s
run** (its first line is mid-JSON: the head was discarded) and **13 of 893**
publication INSERTs. The 48.8 s figure is therefore the server time of the *last
131 s* (37 % of that window), not 2.7 % of the run. The 110 ROLLBACKs / 31.1 s
cannot be reproduced: the retained window holds 40 ROLLBACKs, sum 0.071 s,
mean 1.78 ms, max 47.59 ms, all on API pids (100/1135/3180) as per-request
`BEGIN; SELECT; ROLLBACK;` read sessions, and **none on the worker's connection
(pid 250)**; the old figure is a parse artefact of per-phase `duration:` records
and multi-line statement bodies. Bound only: the retained INSERTs average
188.7 ms server-side, so 893 x 189 ms >= **169 s** is a *lower bound*, on the
fastest 131 s of the run. A valid split needs `pg_stat_statements` exported in
`fingerprint.json` (arm I turns track=all on; `pg_snapshot.py` does not select
it) plus a `count(execute INSERT INTO aggregated_data) == flush_count` check.

### 10.4 Measurement inventory (every run, its tier, its validity)

| Run | Arm / tier | `t_e2e` | Valid? |
|---|---|---|---|
| W4 | I, 35 | 1,552.206 s | excluded by pre-registration |
| U8 | U, 35 | 1,562.400 s | valid, six files, timebase clean |
| U9 | U, 35 | 1,889.753 s | valid, six files |
| U10 | U, 35 | 2,096.808 s | valid, six files |
| B1 | I, 35 | 1,790.985 s | valid as a partition run; **void as a capacity sample** (`hostload.json` missing) and its statement log is truncated |
| D1b | I, 1 | 35.275 s | verification run, superseded by D1c |
| D1c | I, 1 | 41.402 s | valid; **the D1 proof** |
| U11 | U, 35 | 2,009.308 s | **valid**: six files + `hostload.json` (2,182 samples) |
| U12 | U, 35 | 1,803.415 s | **valid**: six files + `hostload.json` (1,964) |
| U13 | U, 35 | 1,847.555 s | **valid**: six files + `hostload.json` (2,018); last measured step, DB retained |

U8-U13 (n = 6, U arm, uninstrumented, fresh DB, `chunk_rows=2000`, 2,400 s
envelope): min 1,562.400, median 1,868.654, max 2,096.808, range 534.408 s,
sd 184.810, CV 9.89 %, range/median **28.60 %**; signed deltas +327.353,
+207.055, -87.500, -205.893, +44.140 s; first-vs-last drift +285.155 s
(+18.25 %); the 2,096.597 s reference **is inside** the distribution (5 of 6 runs
at or below it). Content identity: **U11, U12, U13 and B1 all carry the corrected
chart-keyed O4 digest `f6a81b0e...f1c0`** with 893 flushes, sum 7,112,420 rows,
max 8,000, 11 short, last 5,557, 11 charts. `RestartCount` delta 0 on all four
services (U11-U13, B1). CPU-s per 1 M rows 272.3 / 333.7 / 362.8 (U8-U10) and
347.4 / 321.1 / 311.7 (U11-U13): wall tracks CPU-seconds, not I/O or content.
**Whole-run host load is not monotone with duration** (U11 15.9 % mean was slower
than U12 14.2 %, U13 14.7 % was faster than U11), so the window-G reading that
background load orders the durations does not survive the three new runs.

### 10.5 Harness state (exact)

* **Stack down.** `docker ps` is empty; no `mkobi-t2` container exists; the
  reference stack `mkobi-082-review182-*` is stopped and untouched. Volumes
  `mkobi-t2_postgres_data` (**U13's 7,112,420 rows**), `_app_data`, `_redis_data`,
  `_probe_code`, `_probe_out` are retained.
* Dataset untouched: 35 members, 352,112,434 B compressed; preflight 7/7 on every
  run this window; every gate passed on its own ledger arithmetic (the window-G
  +63.1 min defect did not recur in six gates, because the gate now calls
  `ledger.py`).
* `shim/worker_probe.py`: 21 seams + the hop bridge. `test_span_model.py` 11
  checks pass (new: `reader_tree`, the `r_pair_other` diversion);
  `test_recorder_parity.py` passes; `ruff --isolated --select E,F,W,I,B,UP,SIM
  --line-length 100` clean on `shim/` and `bench/`.
* `run_measured.ps1`: mandatory host-load series, restart counts before/after,
  gate and 15-minute ledger gap enforced, teardown last. `evidence_export.py`:
  corrected O4 (schema `/2`).
* Scratch produced this window (all `.ai/tmp/t24-evidence/t24-timing/`):
  `verify_d1.py`, `series_ud.py`, `b1_statements.py`, `smoke_hostload.ps1`,
  `hostload-smoke/`.
* Ledger ends with `windowH-close / WINDOW_CLOSED_CAMPAIGN_CANCELLED`
  (2026-11-30T13:40:39Z, 15 entries).
* Still open: `pg_stat_statements` not exported; `pg_stat_io` latency columns are
  exported but not used as costs; `compare_background.py` never exercised;
  OneDrive stopped; `run_step.ps1` still copies the sampler into `/tmp`.
* **Do not start a measured full-tier run.** A fresh session takes P1 of the PoC
  loop under Amendment 2b.
