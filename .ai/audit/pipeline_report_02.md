# Pipeline Report 02 — Ingestion Pipeline Performance Investigation

**Prerequisite:** Task 1, Quality Gate **G0 = PASS** (`.ai/audit/pipeline_report_01.md` §12)
**Date opened:** 2026-11-29
**Owner:** tech-lead
**Status:** investigation complete in iterative mode. Gates: **G0 PASS**; **G1 NOT-REQUIRED** (broad campaign cancelled by sponsor, Amendment 2b); **G2 not claimed** — the pre-registered significance rule is unreachable on this host, so the result is reported as strong evidence, not as a confirmed effect.

---

## 0. What was asked, and how it was approached

### 0.1 The task, as given

Two sequential tasks were commissioned.

**Task 1 — testability and observability assessment.** Determine whether the managed ingestion pipeline supports independent, reproducible functional and performance testing of its significant components; if it does not, identify the minimum architectural change that would. A blocking limitation was to stop the work. This had to pass a quality gate (**G0**) before Task 2 could begin.

**Task 2 — performance investigation.** Identify and experimentally prove the root causes of slow ingestion of the full THEISS dataset (35 gzip CSVs, 7.1M aggregate rows, one atomic publication), quantify each component's contribution, and produce validated, experiment-backed optimisation proposals. It imposed mandatory agent roles and counts, a strict one-job-at-a-time execution policy, quality gates **G1** (baseline) and **G2** (root cause), three independent solution-research assignments, and PoC verification. Production implementation was explicitly out of scope.

Both briefs also required the reference dashboard to remain untouched, all evidence to be retained with reproduction commands, and every unexecuted or failed step to be reported rather than hidden.

### 0.2 The approach

1. **Ground truth before delegation.** The tech lead verified every supplied code reference against the working tree, measured the dataset, and re-read the reference dashboard's state read-only — establishing the 2,105 s / 7,112,420-row / 11-graph facts independently of the brief.
2. **Independent parallel assessment, then adversarial review.** Task 1 ran a researcher and an auditor in parallel (read-only, no shared context), followed by a validator that re-derived their claims. That validator found 7 substantive errors and two blocking defects, and returned the work.
3. **Evidence over assertion, at every gate.** Each later gate was reviewed by an agent that had not produced the work, and each review was instructed to find a reason to fail it. Three times this prevented a confident wrong answer: a plan whose attribution identity could not reconcile, a quiescence gate that **passed on zero parsed samples** because of a locale bug, and a baseline whose "uninstrumented" arms had statement logging switched on.
4. **Sequential execution, enforced.** One load-generating job at a time across every agent; a slot register; quiescence checks after a spec correction that replaced an unattainable "host must be silent" rule with a bounded-interference rule plus measured noise.
5. **Measure the instrument before trusting it.** A mount-artefact control (240× between a host bind and a local volume), paired inert controls, instrumentation overhead measured rather than assumed (median −4.4 % once the protocol was fixed), and a per-run host-load series.
6. **Pivot when the evidence said the plan was wrong.** The 56-hour campaign was replaced by an iterative improve-measure loop at the sponsor's direction, after the investigation established that host occupancy explains ~80 % of between-run variance and that the pre-registered effect rule (2.5 × δ) could not be met at full scale on this machine.
7. **Patch, then prove the patch.** Each candidate was a minimal code change in a candidate image, verified first at component level (call counts collapse) and then end-to-end with full business oracles, and abandoned when the evidence did not support it (P3).

### 0.3 What the approach cost, and where it went wrong

The engineering overhead was large and is part of the record: twelve harness defects, a wrong-arm invocation that voided five runs, a `down -v` that destroyed a retained 7.1M-row ballast table, a log driver that rotated away the statement log mid-run, and two self-inflicted gate failures. None of these was hidden; each is documented with its fix in §19–§28 and in the harness handoff. The root cause of most of them was the same: measuring a system whose configuration was not itself being verified.

### 0.4 How to read the rest of this document

§1–§3 are method and ground truth. §4–§13 are the plan and its validation history. §14–§22 are the baseline campaign and its failures. §23–§28 are the three PoCs and the decisive pair. **§29–§30 are the conclusions and the roadmap** — a reader who wants only the answer can start there and use §27 for the measurement.

---

## 1. Method

Agent assignments per subtask follow the mandated counts. Parallelism is used only for read-only research, audit and review; every load-generating operation is serialized behind one exclusive slot.

### 1.1 Exclusive execution slot — register

| Window | Job | Owner | Load |
|---|---|---|---|
| — | (no load-generating work has run yet in Task 2) | — | — |

Rule before opening a window: previous execution terminated; no ingestion/benchmark/profiling process active; cleanup complete; initial conditions equivalent.
Rule before closing a window: execution terminated; results and logs captured; deviations recorded; no background ingestion remains.

---

## 2. T2.0 — Prerequisite verification (ACCEPTED)

**Agents:** 1 validator (independent) + 1 tech-lead (acceptance).
**Report:** `.ai/audit/pipeline_report_02/t2.0-prerequisites.md` — verdict **READY-WITH-CONDITIONS**.

### 2.1 Verdicts

| # | Prerequisite | Verdict |
|---|---|---|
| 1 | G0 explicitly passed and recorded | PASS (12/12 criteria; validator APPROVE; auditor APPROVE) |
| 2 | Task 1 findings applicable at HEAD | PASS — all T1.4 steps ran at `1e8ec62f`; 15 sampled references exact |
| 3 | Component tests and benchmark harness available | PARTIAL — runners and campaign executable; `run-e2e.ps1` needs adaptation (3-member hardcode, no baked-image mode) |
| 4 | Required observability available | PARTIAL — wrappers and `log_min_duration_statement` proven; missing in-worker injection, self-time, cgroup sampling, `pg_stat_statements` |
| 5 | Production reproduction documented and genuine | PASS — HTTP → broker → separate worker → one transaction → `package-query` |
| 6 | Production-shaped mount-free 35-file run executable without touching the reference stack | PARTIAL — buildable; 12 obstacles, all solvable in-harness |
| 7 | Five Task 1 Task 2 preconditions satisfiable | PASS |
| 8 | Three independent researchers feasible | PASS (context independence); measurement stays serialized |

### 2.2 Tech-lead decision

**Accepted as READY-WITH-CONDITIONS.** No `BLOCKED`. The conditions are exactly the four T2.4 capabilities (in-worker injection, self/exclusive time, cgroup sampling, `pg_stat_statements`); until they exist, no full-scale number is quotable.

### 2.3 Revision comparability — verified independently by the tech lead

`git diff dfd9e67a..HEAD -- src docker alembic pyproject.toml` is **empty**. The 18 changed files between the reference revision and HEAD are `.ai/`, `docs/` and `frontend/` only.

Consequences:

1. The historical **2,096.597 s** is directly comparable to a fresh run at HEAD; there is no code confound.
2. `mkobi/codex-review:182` (built 2026-11-28T17:55:19Z, four minutes before the reference batch) is a valid baseline image at HEAD. No rebuild is required for the control arm.
3. The baseline already contains `jsonb_to_recordset` (`5a48a014`, 2026-11-28T17:52) and the 8,000-row ceiling (`68e9d5ce`, 2026-11-16). It is **not** an `unnest` baseline. Plan 72's 2,414.770 s control is the older writer and must not be reused as a control.

### 2.4 Risks carried into T2.2

| # | Risk | Consequence for the plan |
|---|---|---|
| R1 | Deadline margin is ~14 % (≈2,100 s run vs 2,400 s envelope), not 2× | A/B work on a 12–18-member subset; one 35-member confirmation; a pre-committed fallback because the envelope must not be raised |
| R2 | `mkobi/codex-review:182` is not Dockerfile-reproducible | Derive candidate images with `FROM mkobi/codex-review:182` + `COPY src/`, never a full rebuild |
| R3 | Harness envelope drift (test defaults, `chunk_rows=5,000` in two steps, unmeasured expanded total) | Declare the envelope per number; pre-flight gzip ISIZE for all 35 members — **done, see §2.5** |

### 2.5 Pre-flight: dataset expanded size (closes R3's unmeasured component)

Measured by reading the 4-byte gzip trailer (ISIZE) of each member — no decompression, no CPU load:

| Quantity | Value | B07 envelope | Headroom |
|---|---|---|---|
| Compressed total | 352,112,434 B | 384 MiB (402,653,184) | 12.5 % |
| **Expanded total** | **4,212,736,734 B (3.92 GiB)** | 5 GiB (5,368,709,120) | **21.5 %** |
| Largest member expanded | 130.2 MiB | 256 MiB per member | 49.1 % |
| Members | 35 | max 35 | 0 % |

The dataset is admissible under the B07 envelope and inadmissible under the repository defaults (100 MiB total expanded), which is why the defaults refuse it. Every T2 arm must therefore declare the envelope it ran under.

---

## 3. Deliverables index

Populated as subtasks complete.

---

## 4. T2.1 — Independent research and code audit (COMPLETE)

**Agents:** 1 researcher + 1 auditor, parallel, read-only.
**Reports:** `t2.1-research.md` (1,098 lines), `t2.1-audit.md` (1,082 lines, 20 findings: 0 critical / 10 high / 9 medium / 1 low).

The two arcs converged without sharing context, which is the useful part:

| Finding | Researcher | Auditor |
|---|---|---|
| "99 % of the time is publication" | **REJECTED** — 74.1 % | not claimed |
| Per-row `metrics_definition()` | established (39 µs/call) | F-01, ≈277 s of the 1,554 s window |
| Repeated source scans | — | F-02, 18 decodes + 18 gzip inflates per member |
| Index write amplification | established (314–462 ms/write at 64k payload) | F-07, 7 index writes/row |
| Retention superlinearity | P1, highest information gain | F-08, superlinear WAL/checkpoint |
| Task 1's ≈1,175 s extrapolation | **SUPERSEDED** by 1,554 s (24 % optimistic) | — |

Tech-lead addition: `aggregated_data` carries `idx_aggregated_data_dims_gin`, and `src/mkobi` contains no JSONB containment query (`@>`/`contains`/`has_key`) — every dimension filter uses `->>`/`astext`, which that index cannot serve. Candidate pure write cost (HYP-04 / H4), still a hypothesis until `idx_scan = 0` is observed and an intervention shows a gain.

---

## 5. T2.2 / T2.3 — Experiment plan and its validation (REVISION IN PROGRESS)

| Step | Outcome |
|---|---|
| T2.2 v1 | 29.1 h planned, 19.0 h critical path, 5 full-data executions, 18 consolidated hypotheses |
| T2.3 validator | **RETURN-FOR-REVISION** — 19 validity defects |

The three that would have produced plausible-but-wrong results:

1. **The attribution identity was unsatisfiable.** `Σ B_write = A_pub − B_enter − B_fill − B_tail` ignores the 3,556 reader awaits, the record comprehension and the pre-chunk lease renewals that sit outside `save_aggregates` (`worker:598-625`); the residual would exceed tolerance on every run.
2. **`_validate_aggregates` was missing** from the partition, and 7.1M per-row validations would have been absorbed silently by the residual.
3. **No uninstrumented null arm**, while the plan simultaneously required reporting the shim's overhead — so G1 would have compared instrumented runs to an uninstrumented 2,096.597 s.

Also rejected on inspection: a position-unbalanced arm order (A-rank 3.5 vs B-rank 4.67) that let "3/3 directional" be satisfied by warm-up drift; oracles that never checked batch counts, diagnostics, filter options or revision; a retention ladder that stopped at 70 % of production retention; and a threshold set at 2 % against a measured 1.9 % spread.

Revision (v2) is in progress with a mandatory change log mapping all 19 items.

---

## 6. Platform fidelity — measured constraints that re-rank the hypotheses

Research report: `t2.3b-platform-fidelity.md`. Verified directly by the tech lead with `docker info`.

### 6.1 The VM memory ceiling (decisive)

| Quantity | Value |
|---|---|
| Host physical RAM | 16,405,360,640 B (15.28 GiB) |
| **Docker VM memory (`docker info` MemTotal)** | **7,942,107,136 B (7.40 GiB)** |
| VM CPUs | 16 |
| Production envelope (caps) | worker 5 GiB + db 2 GiB = 7 GiB |
| Finished relation | ≈12 GB (7.9 GB heap + 4.0 GB indexes, 3.5 GB the `dims::text` unique index) |
| Page cache left for the database | ≈0.4 GiB or less |

Consequence: the database working set exceeds cacheable memory by ≈6×. A "warm cache" full-scale baseline is **physically unattainable on this host**, and every index probe at 7.1M rows is a virtual-disk read. This is a property of the approved production envelope, not of the benchmark harness, and it must be declared with every number.

**Tech-lead decision:** the VM ceiling will **not** be raised (`.wslconfig` unchanged). The reference run completed under exactly these conditions, so changing them would break comparability with the 2,096.597 s baseline and would measure a system that does not exist in production. The ceiling is recorded as a condition of the experiment, not corrected.

### 6.2 Metrics that cannot be trusted here

| Metric | Status | Replacement |
|---|---|---|
| `memory.peak` / `memory.current` | include page cache, un-resettable, absent on some kernels | `VmHWM` + `memory.stat.anon` |
| `memory.events.oom_kill` | memcg-local; misses VM-level OOM | host/VM event log |
| `cpu.pressure full` | defined zero for CPU — a detector that can never fire | `cpu.stat.nr_throttled`/`throttled_usec` |
| fsync/checkpoint *durations* | VHDX artefact (host read of the vhdx inflates ~90×) | WAL bytes and checkpoint counts, not durations |
| in-VM `df` | reports the sparse VHDX | Windows volume |
| per-op latency on a Windows bind mount | 270× artefact | container-local or named volume only |
| `CLOCK_MONOTONIC` alone | measured 4.7–8 % slow on WSL builds | log `CLOCK_MONOTONIC_RAW` too; void if the ratio deviates >0.2 % |
| `usage_usec`, `thread_time`, `pg_stat_*`, block counts, WAL bytes, `idx_scan` | trustworthy | — |

### 6.3 New hypothesis promoted (registry)

**HYP-P1 — page-cache starvation forces disk-backed index maintenance.** Prediction: `pg_stat_io` read_bytes per insert rises with retained rows; `idx_scan` on the unique index is high while buffer hit ratio falls; adding RAM alone (or shrinking the index) moves the knee. Alternatives: WAL-bound, lock-bound, CPU-bound. Discriminating experiment: the retention ladder *plus* a `shared_buffers`/memory arm, with `pg_stat_io` and `pg_stat_user_indexes` deltas.

### 6.4 Policy changes forced by this report

- Paired A/B claims require **n ≥ 5 pairs**; n = 3 is a screening range only (no distribution-free 95 % median CI below n = 9).
- Effect must be **≥ 2.5 × measured δ**, with δ floored at 5 %.
- No magnitude-based trimming: exclusion only on pre-registered signatures evaluated before unblinding; fast outliers void the block.
- Quiescence must be verified from the Windows side (≥15 min, ≥60 s host idle, no host handle on the vhdx) — the in-container sampler cannot see Windows processes.

---

## 7. Plan evolution and harness readiness

### 7.1 Plan versions

| Version | Wall clock | Critical path | Full-data runs | What changed |
|---|---|---|---|---|
| v1 | 29.1 h | 19.0 h | 5 | initial |
| v2 | 47.1 h | 34.5 h | 12 (10 citable) | all 19 T2.3 defects fixed by design change; new attribution identity; null arms; counterbalancing; 7.1M rung; metadata oracles |
| v3 | 68.7 h | 48.2 h | 18 (16 citable) | platform integration: n ≥ 5 pairs, effect ≥ 2.5·δ, cache fingerprint, path-class invariant, HYP-P1, second clock, corrected memory metrics |
| v4 | **64.0 h** | **47.0 h** | **17 (15 citable)** | D1 reader-subtree partition (rec → 14 nodes / 9 leaves, atomic-leaf register), D3 probe on a local volume, D2/D4-D11, **only** the two redundancy cuts (B3, E-16 5v5→2v2) |

**Tech-lead decision on the 30.8 % cut list:** declined. Time is not a constraint on this investigation, so no experiment that protects an L3 claim was removed; the only cuts taken are the two the validator justified by redundancy rather than budget. Cost consequence: HYP-03 stays at L2 by construction (8-CPU arm lies outside the production envelope), and HYP-05/HYP-06 keep their L3 ceiling rather than dropping to screening.

**Honest assessment of the growth:** v3 nearly doubles v1 in machine time, and +775 min of it is repetition alone. The platform policy (n ≥ 5 for causal claims) was applied uniformly; whether every A/B needs 5 pairs *at its own tier* is the subject of the proportionality re-review now running. This is the right argument to have before spending the time, not after.

### 7.2 Claims already conceded as L2

| Hypothesis | Why it cannot reach L3 |
|---|---|
| HYP-15 | 5 alternated pairs at full scale ≈ 800 min and cannot be alternated within one cache state |
| HYP-03 | the 8-CPU arm lies outside the production envelope |
| HYP-14 | transfer of a share across tiers is not directly measurable here |
| HYP-10 | WAL/checkpoint attribution is confounded by the VHDX boundary |

Recording these now means G2 cannot later be claimed as more than it is.

### 7.3 Harness readiness (T2.4, non-load-generating part complete)

Nine artefacts under `t2.4/`: activation-gated `sitecustomize`, a 17-seam probe with inclusive **and** self-time (sync thread stack, async task stack, `to_thread` bridged), a vendored recorder with a parity test against Task 1's, a cgroup v2 sampler with corrected memory metrics, a disposable production-shaped stack (`mkobi-t2`, port 18890, no `../src`), a 35-member driver that delegates HTTP to the Task 1 client, a pre-flight checker, and a Windows-side quiescence checker.

Two defects were caught by tech-lead review before execution and fixed: the probe originally depended on `tests/dashboard_packages/pipeline_evidence.py` (absent from the production stage), and it did not instrument `_validate_aggregates`, `_validate_graphs_exist` or `_canonicalize_dims` — the leaves the attribution identity needs.

Sixteen items remain `UNVERIFIED` in `t2.4/README.md` §11; all are runtime facts that the smoke run will resolve.

### 7.4 Environment precondition for every load-generating step

The host must be quiet: `mkobi` and `mkobi-test` stacks stopped, `qdrant` stopped for the duration, no host handle on `ext4.vhdx`, ≥60 s host idle, ≥15 min since the previous campaign step. Recorded per step in `host.json.quiescence`.

### 7.5 Clearance and first execution window

Plan v4 was spot-validated and returned **`CLEARED FOR EXECUTION`**: D1 CLOSED (reader subtree enumerates the row comprehension, `aggregate_record`, `_stored_coverage`, `_pairing` and `metrics_definition`'s resolve/read/validate, with a bounded atomic-leaf register and a real ≤25 % gate), D3 CLOSED (probe on a `local` volume, no bind in any arm), arithmetic re-summed (775+285+180+55 = 1,295; phases 640+490+730+1,035+945 = 3,840; path 2,820), and exactly the two redundancy cuts applied.

One pre-registered trap was fixed before spending machine time: `CLOCK_MONOTONIC_RAW` is a syscall, so one read per row-level span would itself have tripped F14a's 1 % instrumentation trigger. It is now sampled every 256 spans plus at boundaries and around spans > 250 ms, which preserves drift detection (a low-frequency phenomenon) at a fraction of the cost.

Window 1 opened: **S00b** (mount-artefact positive control, must show ≥10×) and **S05** (single-member smoke proving probe activation, reconciliation, path classes, timebase and the RQ exit path). Baselines do not start until both pass.

### 7.6 First gate failure and the ruling on it

The window stopped correctly at `quiescence` — nothing load-generating started. Two criteria failed, and the receipts show the gate was wrong in one case and mis-timed in the other.

| Criterion | Observed | Ruling |
|---|---|---|
| `host_idle` | 30 samples over 62 s, mean 5.9 %, max 19 % in the first ~20 s after six container stops, then 0–9 % | **specification fix**: 120 s settle after any container stop, then a 60 s window with pre-registered `p90 ≤ 10 %`, `mean ≤ 5 %`, `max ≤ 20 %` |
| `docker_vhdx` | `OneDrive` flagged by process name; the vhdx was byte-identical across the window (68,038,950,912 B, unchanged `last_write_utc`) | **criterion is wrong**: gate on the vhdx being unchanged plus a real handle check; process-name matches demoted to informational; OneDrive paused for measurement windows |

Both changes are recorded *before* the re-run, with the rationale in the receipt, precisely so they cannot be read as post-hoc threshold tuning. The implementor's disclosure is also recorded: the gate's first invocation crashed on a PowerShell `[ordered]@{}` literal, was fixed, and the re-run then failed on its own criteria — no limit was touched.

### 7.7 `host_idle` → `background_load`: a change of kind, not of degree

Third window results falsified the self-load hypothesis: the sampler cost **0.71 %** of the window (0.422 s of 59.32 CPU-s). Two genuine harness bugs were found and fixed on the way — a `$null` verdict bug that made an absent `handle64.exe` read as a failure, and a culture bug in which `typeperf`'s invariant decimals (`.` in a `,`-decimal locale) made **every row fail to parse**, so an earlier "4 samples, all 0 %" result had *passed* on no data at all.

Measured host: `mean 6.05 %`, `p90 10.53 %`, `max 23.26 %` over 59 samples, with attribution showing no dominant offender (chrome 6.2 %, AMDRSServ 2.6 %, editor 1.9 %, Docker backend 1.2 %) and ~30 of 59 CPU-s unobservable from a non-elevated process list (`System`, `vmmemWSL`, `MsMpEng`).

**Ruling:** the `mean ≤ 5 %` absolute-idle bound was never derived from anything and is unattainable on a live desktop. It was replaced by a *gross-interference* bound — `mean ≤ 10 %`, `p90 ≤ 15 %`, `max ≤ 35 %`, sampler share ≤ 2 %, full attribution mandatory — **plus** a comparability fingerprint on every arm (a pair whose background means differ by >50 % relative is refused) **plus** the already-mandatory empirical δ_full with the 2.5·δ effect rule. The guard was moved from "the host is silent" to "interference is bounded and the residual noise is measured", which is the only version of the guard that can actually be satisfied and checked.

---

## 8. First measurements (S00b, S05)

### 8.1 Mount artefact control (S00b)

| Path class | Per-open latency | Ratio |
|---|---|---|
| host `9p` bind | 2,105 µs | **240.4×** |
| volume `ext4` | 8.76 µs | 1× |

The detector is proven. Any result measured across a host bind is refused by construction, and this is why Task 1's mount-contaminated numbers were quarantined.

### 8.2 Single-member smoke (S05) — 2,251,915 B member

| Quantity | Value |
|---|---|
| Terminal status | `completed` |
| Aggregate rows | 44,413 |
| Charts readable | 11 |
| `t_e2e` | 11.122 s |
| Seams installed / fired | 17 / 17 |

Reconciliation, level by level:

| Level | Parent | Self + children | Residual |
|---|---|---|---|
| L1 `A_pub` | 9.2576 s | 9.2301 s | **0.0275 s (0.30 %)** |
| L2 `store_prepared` | 9.1387 s | 8.9937 s | **0.145 s (1.59 %)** |
| L3 `save_aggregates` | 3.6938 s | 3.6938 s | **0.000 s** |
| L4 `_write_set_based` | 3.6502 s | 3.6502 s | **0.000 s** |

Also verified: timebase ratio **0.999937** over 720 intervals (in band), all measured paths class `ext4`/admissible, and the probe document survived the work-horse's `os._exit(0)` via the fork/exit guard — the open question from T2.4 is answered.

### 8.3 F18 does not hold at single-member scale

| Leaf | Time | Share of `T_e2e` |
|---|---|---|
| `metrics_definition` (44,435 calls, ≈68 µs each) | 3.011 s | **27.1 %** |
| `prepare_batch` (undivided; E-08 owns its partition) | 2.474 s | 22.2 % |
| `_stored_coverage` (44,413 calls) | 1.29 s | 11.6 % |

Two consequences. First, **HYP-04 is the leading candidate before any baseline exists**: ~68 µs/call × 7,112,420 rows ≈ 480 s, larger than the 278–417 s Task 1 projected. Second, the ≤10 % leaf rule fails for a leaf that cannot be partitioned further (a single `model_validate_json`/file read chain), so the atomic-leaf register must price it and the analysis must carry `UNATTRIBUTABLE-WITHIN-LEAF` where required. The register price needs the null arm, which arrives with `N`.

### 8.4 Harness defects found before trusting any of the above

Nine defects were found and fixed during this window, all in harness code, none a specification threshold:

1. the `sitecustomize` argv gate never matched a real `-m` start, so the first S05 produced **no probe document at all** (now pid==1 + marker + explicit force);
2. `probe_out` was root-owned, so the app user could not write the document;
3. no `procps` in the image (`pkill`/`pgrep` replaced by a `/proc` scan);
4. `run_step` did not export the env file to the driver;
5. `mount-control` lacked `depends_on`;
6. preflight needed `--skip-ports`;
7. the timebase filter compared total wall to 50 ms instead of per-sample duration, producing a **false `suspect`** (re-evaluated offline: not suspect);
8. `verify_charts` asserted an identifier that does not exist in the response type;
9. a `.local` admin email was rejected and a duplicate dashboard name returned 409.

Earlier in the same sequence: a `$null` verdict bug that turned an absent `handle64.exe` into a failure, and a `typeperf` culture bug that made **every row fail to parse** — an earlier gate run had therefore *passed on zero data*. All three classes (silent zero-data pass, false failure, missing document) would have corrupted a 47-hour campaign invisibly.

---

## 9. First full-scale run (W35) — a timeout that measured the pipeline

W35 was the unmeasured warm-up. It **exceeded the 2,400 s deadline** and was cancelled inside `rebuild_options`, *after* the writes had finished; the rollback left **0 committed rows**. Per the pre-registered rule the window stopped; the envelope was not raised and nothing was retried.

### 9.1 Attribution from the timed-out run

| Leaf | Time | Calls | Share of run |
|---|---|---|---|
| `prepare_batch` (self, undivided) | 391.5 s | 1 | 16.3 % |
| `publish_prepared` (self) | 2,008.5 s | 1 | 83.7 % |
| `store_prepared` (self, contains the threaded reader) | 1,090.0 s | 1 | 45.4 % |
| **`metrics_definition`** | **610.1 s** | **7,112,816** | **25.4 %** |
| `save_aggregates` | 822.8 s | **893** | 34.3 % |
| `_write_set_based` | 812.9 s | 893 | 33.9 % |
| chunk reader (`chunk_read.items`) | 1,041.6 s | 3,561 | 43.4 % |
| lease renewals | 51.2 s | 8,023 | 2.1 % |
| `rebuild_options` | 44.4 s | 1 | 1.9 % |

Three facts this establishes, independent of any arm:

1. **`metrics_definition` is 610 s of a ~2,400 s run** — 7,112,816 calls at ≈86 µs. HYP-04 is measured, not inferred.
2. **`save_aggregates` was called exactly 893 times** — the historical count. The workload reproduces the reference, which is the strongest possible check that the benchmark is real.
3. **`rebuild_options` is the last straw, not the cause** (44.4 s). The overrun is preparation + the per-row definition read + the flush.

### 9.2 Cache fingerprint — HYP-P1 signature

| Metric | Value |
|---|---|
| `pg_stat_io` read (deltas) | **94.9 GB** (89.2 GiB) |
| `pg_stat_io` write | 74.8 GB |
| Buffer hits / reads | 315.9 M / 11.58 M |
| Evictions | 9.08 M |
| Extends | 1.53 M |
| Working set vs VM | ~12 GB vs 7.94 GB |

Read amplification of ~8× the relation per run, with 9 M evictions, is the page-cache-starvation signature: the 3.5 GB expression index cannot stay resident, so index maintenance pays the virtual disk.

### 9.3 The harness was measuring itself

The probe recorded **28.5 M spans** because the four row-level seams (`aggregate_record`, `_stored_coverage`, `metrics_definition`, `_canonicalize_dims`) each pushed and popped a span per row. The plan legalises a **counter-accumulating** form (F14a) for exactly this reason, and the implementation did not use it. Until that is fixed and priced by a null arm, the 14.5 % overrun cannot be attributed between instrument cost and pipeline cost — so it will not be attributed at all.

---

## 10. Instrument price, and a protocol that was measuring the wrong thing

### 10.1 F14a applied

The four row-level seams became counter accumulators: two clock reads, one 4-slot list, two integer increments, no frame, no `CLOCK_MONOTONIC_RAW`. Measured effect on the *same* W35 counts: **28,465,296 framed spans → 15,221 framed spans** and 28,428,000 counted row calls — a 99.95 % reduction in frames, with call counts still exact and inner/outer credit verified by test.

### 10.2 The first A/B was invalid, and it said so

| Run | Arm | `t_e2e` | Rows before |
|---|---|---|---|
| 1 | N | 15.22 s | 0 |
| 2 | B | 17.19 s | 44,413 |
| 3 | N | 13.15 s | 88,826 |
| 4 | B | 17.20 s | 133,239 |
| 5 | N | 15.19 s | 177,652 |
| 6 | B | — | 429 rate-limited |

The naive reading is "+13 % overhead". It is not. Three defects make it uninterpretable, and the implementor named them rather than accepting the number:

1. **Retention grew monotonically** 0 → 222,065 rows across the six runs, and publication cost rises with retention (HYP-01) — so the later arm was always the slower one;
2. **Position confound**: B occupied positions 2, 4, 6 — exactly the imbalance the plan's validator rejected for E-14;
3. **Within-arm spread was 2.5 s (17 %)**, larger than the between-arm difference, and `t_e2e` is quantised by a 2 s poll.

The implementor's own arithmetic bounds the true cost: 178,112 row-seam calls × (53.8 ns `perf_counter` + 621.2 ns `thread_time`) ≈ **0.12 s ≈ 0.8 %**, and `thread_time` is 68 % of that. Protocol corrected to `N,B,B,N,N,B` with a truncate before every repetition, one login per session, and paired differences reported individually.

### 10.3 Corrected A/B: the probe is free

| pos | arm | worker job |
|---|---|---|
| 1 | N | 12.513 s |
| 2 | B | 12.678 s |
| 3 | B | 12.820 s |
| 4 | N | 13.412 s |
| 5 | N | 13.624 s |
| 6 | B | 12.597 s |

Paired differences **+1.32 %, −4.41 %, −7.54 %**, median **−4.41 %** — the instrument is inside the 5 % rule once retention is pinned at 0 and the order is counterbalanced. The earlier "+13 %" was entirely the growing-table artefact.

Clock cost after dropping `thread_time` from row seams: **675 ns → 54 ns per call**, projecting **19.2 s → 1.5 s** at 28.4 M calls (0.07 % of a 2,096 s run).

---

## 11. Baseline runs, and the finding that outranks them

### 11.1 Two full runs of the same workload

| Arm | `t_e2e` | Worker job | Rows | Charts | Δ vs 2,096.597 s |
|---|---|---|---|---|---|
| **U1** (uninstrumented) | **2,233.451 s** | 2,233.01 s | 7,112,420 | rows verified by `count(*)` + batch result | **+6.53 %** |
| **N** (inert hooks) | **1,758.332 s** | 1,758.65 s | 7,112,420 | same | **−16.13 %** |

Same 35 members, same output rows, same per-graph counts (557,557–1,066,247, exactly F2), 100 % coverage-bearing. Difference: **475 s = 21.3 %**, with the *instrumented* arm faster.

### 11.2 What this invalidates, immediately

- **Single-run full-tier comparison is not interpretable.** A 21 % spread is four times the plan's δ_full allowance and larger than any effect the investigation intends to detect.
- **The historical 2,096.597 s was one draw, not a constant.** "About 35 minutes" carries ±10–20 % uncertainty that was never measured. U1 reproduces it within +6.5 %, which is inside the pre-registered ±15 %, but N shows the same code producing 1,758 s.
- **G1 cannot pass as designed** (δ_full ≤ 5 %). The pre-committed rule applies: the full tier is **void for A/B**, and paired work moves to a truncated-state design at a cheaper tier with a 7.1 M ballast for retention-sensitive hypotheses.
- **Every prior single-run performance claim in this repository inherits that uncertainty**, including the 1,554 s flush window and the plan-72 control.

### 11.3 Probable mechanism

The platform report predicted it (FP-3): a ~12 GB relation in a 7.40 GiB VM with ~0.4 GiB of cacheable memory and no way to reset or bound the page cache. Each run therefore inherits a different residency pattern. The test of this is whether `pg_stat_io` read/eviction fingerprint predicts the slow runs — being measured now across U1–U4.

### 11.4 Consequences already accepted

- Baseline will be reported as a **distribution** (min/median/max + fingerprint), never a single number.
- A/B arms will use **truncated, warm-relation state** so both arms share cache state; that makes paired comparisons valid but makes their absolute times non-production-representative, which will be stated with every number.
- Any optimisation claiming < 20 % end-to-end improvement cannot be demonstrated at full tier on this host; it must be shown at component tier and argued for transfer — or measured on a host whose VM exceeds the working set.

---

## 12. Baseline series and two corrections

### 12.1 Four uninstrumented full runs

| Run | Order | `t_e2e` | read_bytes | Evictions | Hit ratio | Background mean | Δ vs 2,096.597 |
|---|---|---|---|---|---|---|---|
| U1 | 1 | 2,233.451 s | 103.8 GB | 9.45 M | 0.9609 | 3.57 % | +6.5 % |
| U2 | 2 | 1,843.876 s | n/a (snapshot omitted) | n/a | n/a | 3.03 % | −12.1 % |
| U3 | 3 | 1,844.425 s | 58.93 GB | 6.13 M | 0.9774 | 7.06 % | −12.0 % |
| U4 | 4 | 1,649.856 s | 58.93 GB | 6.22 M | 0.9774 | 2.14 % | −21.3 % |

- **Overall: max/min 1.354, CV 12.9 %.** Fresh-DB trio (U2–U4): 1,650–1,844 s, **max/min 1.118, CV 6.0 %**.
- **Order effect: r(duration, order) = −0.923.** Every run faster than the last. This is a monotone warm-up across hours, not random noise, and it means the first full run after an idle period is not a baseline.

### 12.2 The cache hypothesis is not sufficient

U3 and U4 have **byte-identical read_bytes (58.930 GB)** and hit ratio (0.9774) with evictions within 1.4 %, yet differ by **194.6 s (11.8 %)**. The fingerprint separates U1 (103.8 GB, 0.9609) but U1 confounds cold state with run order. So page-cache residency explains part of the variance and not all of it; roughly 12 % remains unattributed by every instrument recorded (WAL, checkpoints and background load were all checked).

Consequence for the investigation: **no single run is a measurement**; arms must be interleaved within a session, and the baseline is a distribution.

### 12.3 Correction: the 503 was our client, not the server

An earlier report recorded `POST /package-query` returning **503 "Managed query exceeded its time budget" after 36.3 s** at 7.1M rows, and it was nearly recorded as a production limit. It is not: the reference proof split the 11 charts into groups of **4 and 7** and received 200 in **16.888 s** and **22.431 s**. Our client sent all 11 at once, which is 36.3 s of work and exceeds the budget. Fixed by grouping ≤4 charts per request and reading the frozen binding for chart ids. This is exactly the class of error the investigation is supposed to catch in itself: a harness defect that flatters a hypothesis ("queries are too slow at scale").

### 12.4 Environment items requiring the operator

- **OneDrive was stopped by the harness and could not be restored** — no `OneDrive.exe` exists under `%LOCALAPPDATA%\Microsoft\OneDrive`, `%ProgramFiles%`, `%ProgramFiles(x86)%` or App Paths (only `ListSync`/`logs`/`setup`/`Update` and a Photos appx). **Resolved by the operator: OneDrive has been removed from this machine**, so the pause/restore path is retired and the vhdx check keeps only its evidence-based half (file unchanged; optional `handle64` when present).
- **U2's app container restarted once** (`RestartCount 1, ExitCode 0, OOMKilled false`) — under investigation; cause unknown, may be a healthcheck restart.
- **U2's `pg-after` snapshot was omitted** (operator error), so that arm has no fingerprint delta.

---

## 13. Stable baseline series (window E)

### 13.1 The warm regime

| Run | `t_e2e` | Rows | Charts | read_bytes | Evictions | Hit ratio | Background |
|---|---|---|---|---|---|---|---|
| W (excluded warm-up) | 1,635.578 s | 7,112,420 | 11 | 55.26 GB | 6.14 M | 0.9789 | 2.64 % |
| U5 | 1,639.823 s | 7,112,420 | 11 | 62.41 GB | 6.68 M | 0.9761 | 1.75 % |
| U6 | 1,643.810 s | 7,112,420 | 11 | 62.31 GB | 6.66 M | 0.9763 | 2.26 % |
| U7 | 1,651.927 s | 7,112,420 | 11 | 62.40 GB | 6.62 M | 0.9766 | 1.78 % |

**min 1,639.823 / median 1,643.810 / max 1,651.927 s — range 12.104 s, max/min 1.0074, CV 0.37 %.** Trend r = +0.981 (monotone +0.74 % over the three runs), which fails the plan's |r| < 0.5 flatness rule even though the amplitude is an order of magnitude below the 5 % resolution.

With a warm-up discarded and a fresh DB per run, the tier resolves a 5 % effect comfortably and a 1 % effect not at all.

### 13.2 The cold/warm split — claim withdrawn

An earlier draft of this section claimed the historical 2,096.597 s was a cold-start measurement, on the basis that our only cold-looking run (U1 = 2,233.451 s) sat near it while the warm series sat at ~1,644 s.

**The validator refuted that, and the refutation is accepted.** The only clean first-after-idle run in the whole campaign is W (1,635.578 s) — the *fastest* run, not the slowest. U1 was not a cold start: it ran immediately after the aborted 2,400 s W35, with `pg_stat` counters carrying 123.3 GB of prior reads and no `stats_reset`, i.e. a **post-abort state**.

What remains true is narrower: run-to-run conditions vary enough that a single number is not a baseline, and the state of the database from the *previous* run matters. The cold/warm theory is **not established**, and the correct status is open, with the validator's test defined (three sessions, fixed idle, run 1 vs median of 2–3, fingerprint separation).

### 13.3 Chart read works at full scale after the grouping fix

| Group | Charts | Status |
|---|---|---|
| 1 | ad-type-mix, annual-brand-share, annual-brand-volume, brand-year-comparison | 200 (4) |
| 2 | channel-mix, distribution-mix, duration-mix, position-mix | 200 (4) |
| 3 | prime-mix, weekly-brand-comparison, weekly-weight-scatter | 200 (3) |

11 charts, all groups 200, `published_revision` 1, asserted on every full run. The earlier 503 was our single-call batching, now corrected (§12.3).

### 13.4 Correction to the variance story

The 21 % spread observed in window C/D **does not reproduce** under a fresh-DB-per-run protocol with a warm stack. It was a cold-start artefact, not an inherent bimodality. The earlier statement in §11.2 that full-tier A/B is invalid is therefore **withdrawn as stated**; the correct statement is that the *cold* run is not a baseline, and that a warm-up must precede every measured session.

---

## 14. G1 — FAILED, and the baseline is being re-taken

**Verdict: FAIL** (`t2.6-g1-validation.md`). Corrective actions accepted in full.

### 14.1 Substantive failures

| Gate | Failure |
|---|---|
| G1-b initial state | U1 = TRUNCATE on a reused stack with counters **not reset** (123.3 GB prior reads, `stats_reset` 18:38 < run 20:06); U2–U7 = fresh DB. The executed series is the inverse of §A.3 |
| G1-c oracles | no `oracle.json` / `metadata.json` / `counters.json` / `host.json` retained for any run; the DB was destroyed before export, so correctness at full scale is no longer re-verifiable |
| G1-d band | median 1,643.810 s is 21.6 % below band centre; 5 of 7 runs outside — **criterion mis-specified**, not a run failure |
| G1-e δ | 0.37 % came from a **magnitude-selected** subset (U5–U7); honest δ is **5.3–6.0 %** |
| G1-g arm state | `log_min_duration_statement=0` hardcoded, so U/N were never uninstrumented; no per-run image id; no runtime path class or `st_dev` |
| G1-h timebase | no anchor ratio and no QPC cross-check on any full run (±3.3 s is 27 % of the observed range) |
| Isolation | `N/gate.json` returned `ok:false` and the run **proceeded**; the ledger was never written; declared gaps (64.6 min) contradicted real gaps (4–9 min) |

### 14.2 What this says about the investigation

The pipeline measurements themselves look right — 893 flushes, Σ 7,112,420 rows, per-graph vector exactly F2, coverage 100 %, 11 charts, on every arm. What failed is the *evidence discipline* around them: arms that were not the states they claimed, oracles not retained, one gate bypassed, and a δ computed after seeing which runs agreed.

That is the correct failure. A baseline that cannot be re-checked is not a baseline, and a 0.37 % figure obtained by discarding four runs is not a noise floor.

### 14.3 Corrective re-baseline (in progress)

Eight fixes precede any measured arm: per-arm statement-logging state read back from `pg_settings` with an abort on mismatch; retained `oracle`/`metadata`/`counters`/`host`/`timebase`/`fingerprint` files per run; oracle extraction before teardown; a runner that refuses to start on a failed gate; an append-only ledger with real timestamps; an enforced 15-minute gap; deliberate counter resets proven by `stats_reset`; and anchor-chain + QPC timebase on every full run.

Then three measured uninstrumented runs, with δ computed from the full pre-registered set.

---

## 15. Harness hardening and the logging artefact

### 15.1 W2 — the first run with correct arm state

| Quantity | Value |
|---|---|
| `t_e2e` | **1,537.854 s** |
| Rows | 7,112,420 |
| Charts | 11, revision 1 |
| Oracle | 11 graphs, exact F2 vector, coverage 7,112,420/7,112,420 |
| Counters | 893 flushes, Σ 7,112,420, max 8,000, 11 short writes, last 5,557 |
| Arm state | `log_min_duration_statement=-1`, `pg_stat_statements.track=none` |

### 15.2 The 6 % that was a measurement setting

The earlier "uninstrumented" series (U5–U7) ran at 1,640–1,652 s with `log_min_duration_statement=0` hardcoded. W2, with logging genuinely off, ran at 1,538 s. **Statement logging alone cost ≈100 s (6 %)** — and that overhead was present in every arm previously labelled uninstrumented, including the ones used to argue the host was quieter than history.

This is the third time a harness setting has masqueraded as a pipeline property. It also means the historical 2,096.597 s must be compared only against arms in the same logging state — and that state is now known: the reference stack's `db` service declares **no `command` override and no `log_min_duration_statement`**, so it ran on Postgres defaults with statement logging **off** and no `pg_stat_statements` preloaded. W2/W3 (1,538 s / 1,562 s) are therefore directly comparable to it, and the ~26 % difference between 2,096.597 s and ~1,550 s is **environmental, not a logging artefact**.

### 15.3 Defects that only execution could reveal

| Defect | Symptom | Fix |
|---|---|---|
| `docker exec … psql` orphaning a child to PID 1 | **postmaster crash**: `untracked child process … all server processes terminated; reinitializing` | psql runs in its own client container (`bench/db.py`) |
| Oracle digest sorted 7.1 M text keys | export never finished | order-independent aggregate (60-bit md5-prefix sum + distinct-dims count per graph) |
| cp1252 decode of `psql -F` output | silent field corruption | stdout read as UTF-8 |
| gate `ok:false` not enforced | a run had proceeded on a failed gate | runner throws unless the receipt is `ok:true`; proven by an abort |
| ledger absent | gaps were estimates (64.6 min claimed, 4–9 min real) | append-only `ledger.jsonl` with measured gaps; gate now reads it |

None of these is visible in a results table. Each would have produced a number that looked like a measurement.

---

## 16. The measured series (U8–U10) — a result that is not yet a baseline

| Run | `t_e2e` | Rows | Charts | Timebase | Evidence files |
|---|---|---|---|---|---|
| W4 (excluded) | 1,552.206 s | 7,112,420 | 11 | clean | 6/6 |
| U8 | 1,562.400 s | 7,112,420 | 11 | clean | 6/6 |
| U9 | 1,889.753 s | 7,112,420 | 11 | clean | 6/6 |
| U10 | 2,096.808 s | 7,112,420 | 11 | clean | 6/6 |

**δ = 28.28 %**, max/min 1.342. Per-graph counts, coverage and flush counters are identical across the three; the **`O4_key_set_digest` is not**. Until that is settled, the trio cannot be called content-identical and δ cannot be quoted as a noise floor — a variance figure computed across runs that may not be the same content is precisely the artefact this investigation exists to refuse.

Two coincidences worth naming so nobody reads meaning into them: U10's 2,096.808 s is within 0.21 s of the historical 2,096.597 s, and the series is monotone in time. With n = 3 and a known content-equality question open, neither is evidence of anything.

The decisive question is not "what is δ" but "why did three identical-looking runs differ by 28 % when an earlier trio (U5–U7) differed by 0.37 %". Both trios were measured on the same host under the same harness. That difference in *variance itself* is the phenomenon to explain.

---

## 17. Orchestration change

The implementor session that had run since the first execution window reached 80 % of its context window. The task skills previously instructed reuse ("Reuse agents for related follow-ups and resume interrupted work when useful"), which is how it got there; both `implement-multiple-tasks/SKILL.md` and `implement-plan-multiagent/SKILL.md` now carry a context-management rule instead, and state is handed over through `HANDOFF.md` rather than a long conversation.

The handoff contains the harness inventory with verification status, the commands that actually work, twelve pitfalls each with its fix, the open defects and the next step. A fresh session took over for the digest and variance diagnosis.

---

## 18. Amendment 1 — capacity-bound measurement

Forced by the diagnostics: the O4 digest was id-keyed (harness defect, now chart-keyed and id-free), and δ = 28.28 % is **capacity, not work** — identical output and write volume, I/O counters within 0.13 %, WAL/checkpoints/gap/autovacuum/background excluded, with **worker CPU-seconds +33 %** for identical work.

The amendment replaces the absolute baseline band with a distribution gate (n, min, median, max, range, δ, sd, CV, drift, per-run fingerprints), re-tiers HYP-04/HYP-15/HYP-16 to component tier with 5 alternating pairs, and states plainly that no effect below ~70 % can be confirmed at full tier. Budget drops to **49.8 h / 8 measured full runs**.

### 18.1 Validation: ACCEPT-WITH-CHANGES

The validator accepted that this is a correction of a mis-specified criterion rather than a relaxation — it demands *more* evidence (nine statistics plus fingerprints plus verified gaps) — but showed the gate no longer **fails** a bad baseline: the synthetic sweep 1,600/1,700/1,800/1,950/2,240 (δ 35.6 %, monotone) passes as `RAMPED` + `CAPACITY-DRIFTED` with nothing excluded. That is acceptable only because no claim may consume the spread as a point estimate, which forced a change to G1-d2.

It also caught a silent weakening: the re-tiering used a **one-sided** p (0.0625 at 4/4) where the plan specifies two-sided (0.125) — a 2× lowering of the evidence bar. And it showed the new instruments **bound** the variance rather than attribute it (host-busy vs disk-vs-CPU vs restart, but not frequency vs bandwidth vs SMT), so an in-guest CPU canary plus `% Processor Performance` was added.

Eleven changes were returned; six blocking.

### 18.2 R1–R11 closed, with two tech-lead tightenings

All eleven were closed by design change. Two are recorded here because they weaken or clarify claims rather than repair wording:

1. **The causal floor is p = 0.0625 at n = 5 pairs** (two-sided sign test: 2 × 1/32). The arithmetic is right and the plan now states it explicitly, but it is not a 0.05 standard. **Tech-lead ruling: L3 causal claims require n = 6 pairs (two-sided p ≤ 0.031); n = 5 is reported as "supported, not confirmed".** Component-tier experiments are cheap, and defending p = 0.0625 as significance would be the quiet weakening this review keeps catching.
2. **Two claims were reduced in scope rather than repaired.** R5 fixed the count, not the arm assignment, so the plan now says "2 of 2 instrumented (B1, B2)" and declares that no ≥5-of-5 rate claim is made. R6 re-homed `Δ_record` to a paired micro-arm and now labels full-tier deltas as **upper bounds**. Both losses are written down.

Budget after changes: **49.1 h**, critical path 2,090 min, 8 citable full runs plus one budgeted spare.

---

## 19. B1 — first instrumented full run, and two claims refused

| Quantity | Value |
|---|---|
| `t_e2e` | **1,790.985 s** |
| Rows / charts | 7,112,420 / 11 |
| Arm | `I` (`log_min=0`, `track=all`), probe active |
| Counters | 893 flushes, 8,000 max, 11 short, last 5,557 |
| Timebase | 0.999947 |
| Restart delta | 0 |
| Content identity | corrected O4 `f6a81b0e…` — **identical to U10's retained database** |

### 19.1 Shares (indicative, not yet quotable)

| Leaf | Share of `T_e2e` |
|---|---|
| `_write_set_based` | 30.92 % |
| `metrics_definition` | 24.33 % |
| `prepare_batch` | 23.68 % |
| `_stored_coverage` | 11.23 % |
| chunk read (self) | 3.11 % |

Per flush: 893 flushes over 1,363 s, 1.53 s each, 5,218 rows/s.

This is the first end-to-end picture in which the per-row manifest read (24 %) and preparation (24 %) are comparable to the write path (31 %) — i.e. **the write path is not the single dominant cost**, which was the prior investigation's working assumption.

### 19.2 Refused claim 1 — "the database is ~2.7 % of the run"

The run reported 2,712 server statements totalling 48.8 s (including 110 ROLLBACKs at 31.1 s), against ~554 s in `_write_set_based` and ~74.8 GB written. Two independent impossibilities: 74.8 GB in 48.8 s is 1.5 GB/s inside a VM, and 505 s of "client residual" across 893 flushes is ~565 ms per flush where document construction and encoding should cost tens of milliseconds.

Most likely the statement log is missing multi-line INSERTs, or the split conflates statement duration with statement-plus-commit. **The 2.7 % figure is withdrawn pending verification**; it is exactly the kind of number that would have been quoted in the final report.

Also unexplained and under investigation: 110 ROLLBACKs costing 31.1 s.

### 19.3 Refused claim 2 — the partition closes

It does not. `store_prepared` came out at **−56 %**, because the deployed shim is the **pre-D1 17-seam build**: `prepare_batch` and `_write_set_based` are containers with no children, and `parents` is not a single-parent tree. The D1 reader subtree was specified, validated and never deployed.

Consequence: B1's shares are a decomposition of *some* work into *some* buckets, not a partition that reconciles. The plan's own rule forbids quoting them as attribution until the tree closes.

### 19.4 Next

Deploy D1 seams, make `parents` a single-parent tree, fix the host sampler that silently wrote no CSV, resolve the client/server split, and extend the uninstrumented series to n = 6 (U11–U13) so G1 can be decided on the amended distribution criteria.

---

## 20. Workload reduction (Amendment 2) — decision

Reducing the load is accepted, with a specific shape that protects the findings:

| Tier | Files | Purpose | Status |
|---|---|---|---|
| `T35` | 35 | production anchor; the only absolute number quoted | n = 6 (U8–U13) |
| `T15` | 15 (≈43 %, ≈3.0 M rows) | all A/B and component campaigns | Amendment 2 defines it |
| `T15+ballast` | 15 files into a 7.1 M-row table | retention-sensitive hypotheses only | Amendment 2 defines it |
| `component` | n/a | leaf and micro-benchmarks | unchanged |

Rationale, in one sentence: file count drives **preparation** cost, retained rows drive **publication** cost, and the two must be decoupled before the workload is cut — otherwise the 15-file tier silently removes the mechanism the investigation just found.

Consequences accepted: no production-representative absolute number below `T35`; retention claims rest on ballast equivalence rather than file count; every effect measured at `T15` must be argued into production scale rather than assumed to transfer.

---

## 21. Delivery mode change — iterative PoC loop (Amendment 2b)

The broad campaign is **cancelled** at the sponsor's direction. The remaining work is three targeted PoCs, each verified in code immediately:

| Candidate | Measured share of a T35 run | Mechanism | Patch |
|---|---|---|---|
| **P1** hoist `metrics_definition` | **24.3 %** | static file re-read and re-validated per aggregate row (7.1 M calls) | resolve once per graph/batch |
| **P2** consolidate preparation | **23.7 %** | 19 source passes per member | one parse, reused canonical frame |
| **P3** index/write path | **30.9 %** | 5 indexes per row incl. an unusable GIN on `dims` | drop the GIN, measure the write path |

Rules fixed now, before any patch is written:

- Each candidate is a minimal patch in a **candidate image** (`FROM mkobi/codex-review:182` + `COPY src/`), never merged and never deployed. Control arms run the unmodified image.
- Component-level evidence first (the seam's call count must collapse, e.g. 7.1 M → ~11), then paired end-to-end at `T15+ballast` with full oracles, alternating arms.
- A faster PoC with different business output is a **failed** PoC.
- A `T35` confirmation only for a winning change.
- A speedup at `T15+ballast` is evidence about the mechanism; production adoption is a separate rollout task with regression tests.

Budget target: **10–12 h**, with an explicit stop rule — abandon a candidate when its remaining expected value is below the cost of the next measurement.

### 21.1 Amendment 2b accepted, with one tightening

Iteration order and gates are as planned: Stage 1 component evidence (minutes), Stage 2 one paired `T15+ballast` block (`A,B,B,A` = 2 pairs + A/A anchor, 40-min cycle), Stage 3 a `T35` confirmation only for the winner. Ceiling **12:20**.

Pre-registered thresholds, per candidate, as fractions of its own predicted share `D_pred`: **PASS** = median Δ ≥ 0.6·D_pred **and** ≥ 12.5 % of `T_e2e` **and** both deltas the same sign **and** |Δ| ≥ 2.5·δ **and** all oracles pass; **FAIL** = ≤ 0.25·D_pred, sign disagreement, or δ-limited with flat component evidence.

**Tech-lead tightening:** the plan's Stage 2 uses n = 2 pairs and therefore yields `SCREENING` only. A candidate that *passes* is escalated to **n = 6 pairs (two-sided p ≤ 0.031)** before it may be reported as a confirmed effect. Two extra pairs cost ~80 minutes and convert the loop's output from "promising" to "established"; that is the whole point of iterating in code.

**Consequence accepted:** P1 `FAIL` stops the loop and forces the share itself to be re-examined, because B1's partition does not close (§19.3). No candidate is measured against an unreconciled share.

---

## 22. Baseline closed (n = 6), the tree closed, and one claim definitively withdrawn

### 22.1 The T35 distribution

| Run | `t_e2e` | Host-load mean |
|---|---|---|
| U8 | 1,562.400 s | — |
| U9 | 1,889.753 s | — |
| U10 | 2,096.808 s | — |
| U11 | 2,009.308 s | 15.94 % |
| U12 | 1,803.415 s | 14.19 % |
| U13 | 1,847.555 s | 14.72 % |

**n = 6: min 1,562.400 / median 1,868.654 / max 2,096.808 s; range 534.408 s; sd 184.810; CV 9.89 %; range/median 28.60 %.** Consecutive deltas +327, +207, −88, −206, +44 s; drift +285 s (+18.3 %).

The historical **2,096.597 s lies inside** the distribution (5 of 6 runs below it). That is the correct final statement about the reference number: it is not wrong, it is one draw from a wide distribution that had never been characterised.

Note the host-load figures: 14–16 % mean during these runs, versus 1.5–4 % during the earlier fast series. The host was demonstrably busier, which is consistent with the capacity explanation — and it is the first time we have a per-run host series to say so.

### 22.2 The partition now closes

The D1 reader subtree is deployed and `parents` is a single-parent tree. On the D1c single-member run every level closes (rec 0.001 s, r_body 0.002 s, r_decode 1.387 s, r_rows 0.916 s, r_cov 3.511 s, r_pair 0.688 s) and B1's −56 % residual is gone. **`r_mdef` = 9.702 s of 41.402 s = 23.4 %**, matching B1's 24.33 % share from an independent run.

### 22.3 "The database is ~2.7 %" — withdrawn, with the reason

The figure came from parsing `db.log`. The `local` log driver had rotated it, retaining only the **last 131 s** of a 1,790.985 s run — 13 of 893 INSERTs. So 48.8 s was 37 % of a 131-second window, not 2.7 % of the run. The 110 ROLLBACKs (31.1 s) were the API's per-request read sessions, not the worker's connection: a parse artefact.

What survives is a **lower bound: ≥169 s of server-side INSERT time (≥9.4 %)**, and no client/server split at all. The correct status is "unknown, bounded below", not "2.7 %".

---

## 23. P1 — hoist `metrics_definition` (first iteration)

### 23.1 The patch

`@cache` on `_pairing` in `package_batch.py`, seven lines including the import. `_pairing` is a pure function of the chart's immutable `measure_ids` tuple and the static package `metrics.json`; caching its returned tuple resolves the definition once per distinct tuple, leaves `metrics_definition()` and every caller signature unchanged, and exposes `_pairing.cache_clear()` for tests.

Candidate image `mkobi/codex-t24-p1:am2b` (`sha256:f3059ce4b435…`), built `FROM mkobi/codex-review:182` + one `COPY src/`, in a worktree at `1e8ec62f`. Not merged, not deployed.

### 23.2 Component evidence

| Quantity | Control (D1c) | Candidate (P1c) |
|---|---|---|
| `metrics_definition` / `_pairing` calls | **132,104** | **1** |
| `r_mdef` | 9.702 s (**23.4 %**) | 0.000381 s (**0.0014 %**) |
| Single-member `t_e2e` | 41.402 s | **27.217 s** |
| Reader subtree | closes | closes (residuals 0.0009–3.937 s per level) |

Oracle equality: per-graph counts, per-chart components, digest, coverage rows (`132,104/132,104`), `(rows, eligible_facts)` multiset, metadata counts, 11 charts, `published_revision` 1, counters — all identical. Only per-run graph UUIDs and `elapsed_s` differ, as expected.

### 23.3 Why Stage 2 runs without ballast

Authorised deviation, recorded before the measurement: the cost P1 removes is **linear in rows written and independent of retained rows**. Ballast protects retention-sensitive mechanisms (HYP-01, HYP-P1); applying it here would cost infrastructure for a confounder that cannot affect this mechanism. Tier label is therefore `T15`, and the transfer argument must state that the saved cost is row-proportional and present at `T35` as well.

### 23.4 What went wrong, and the cost

`run_measured.ps1`'s mandatory `down -v` destroyed the retained U13 7.1 M-row ballast, and one earlier prepared tree. Unrecoverable. The runner now needs a `-KeepVolumes` path for any run whose artefacts matter, and this is recorded as a lost asset rather than glossed over — the ballast was to be built once and reused across the retention-sensitive arms.

### 23.5 Stage 2 — INCONCLUSIVE, and why that is the right answer

T15 selection `S15-A` produced **3,121,974 rows** (+2.42 % against the derived 3,048,180), with a per-graph vector inside the ±5 % P7/P8 bounds.

| Run | Arm | `t_e2e` | Host-load mean |
|---|---|---|---|
| A1r | control | 816.497 s | 15.75 % |
| B1 | candidate | 675.772 s | 16.81 % |
| B2 | candidate | 671.655 s | 16.82 % |
| A2r | control | 733.319 s | 15.29 % |

Pairs (B − A): **−140.725 s (−17.24 %)** and **−61.664 s (−8.41 %)**; median **−101.194 s = 12.82 %** of `T_e2e`. Both signs negative; oracles equal on all four runs (rows, vector, digest, coverage, counters, 11 charts, revision).

Verdict: **INCONCLUSIVE** — 12.82 % clears the 12.5 % floor but not `0.6 × 24.3 % = 14.58 %`, and |median Δ| = 101.2 s is below `2.5δ = 207.9 s`. It is not FAIL, because the δ clause requires flat component evidence and the component evidence is the opposite (132,104 → 1 call).

**The real weakness is the δ estimate**: `δ_t15 = 10.73 %` came from a *single* A/A pair (83.2 s). One pair cannot estimate a noise floor, and that single number is what made the verdict indeterminate rather than the effect itself. Note also that the candidate arms are stable to 4 s (675.8 / 671.7) while the controls differ by 83 s — the variation is in the control, not the candidate.

Honest status: **mechanism removed with certainty; end-to-end effect at T15 bracketed at 8.4–17.2 %; T35 confirmation outstanding.**

Three runs were voided and excluded, never substituted: a chart read 503, a chart-group 401 from token expiry, and an upload 429 at 9/15. The voided control (A2) would have enlarged the apparent effect; excluding it is the conservative direction.

---

## 25. P2 — consolidate preparation passes

### 25.1 The patch

`package_batch.py` only, +37/−33: one physical member read via `CSVLoader.checked_batches` and `pl.concat(..., rechunk=False)`; `_blank_evidence` becomes a single `select` over all numeric columns instead of six passes. Eligible count remains a separate `_count(canonical)`.

| Quantity | Before | After |
|---|---|---|
| Source decodes per member | **19** | **1** |
| `_blank_flag` passes | 6 | 0 |
| `_count` passes | 2 | 1 |
| `prepare_batch` (host replay) | 2.43 s | **0.64 s** |
| Single-member container run | 11.509 s | **2.541 s** (−78 %) |
| Worker `VmHWM` (T15, six runs) | — | **113.5–113.8 MiB** |

Memory is the constraint that made this risky and it is satisfied: one member is held at a time (largest 136.5 MiB at T15, 130.2 MiB at T35), the 4.2 GB total is streamed member-by-member, and peak stays under 0.5 GiB against the 5 GiB B07 limit.

### 25.2 Correctness

Counts, dimensions, coverage counts and diagnostics are **exact**. Measure values differ by **max_abs 7.1e-15 / max_rel 4.4e-16** because float accumulation order changed — six orders of magnitude inside the O5 tolerance (1e-10 relative). Bit-identical output is **not** claimed and must not be claimed for any of these patches.

### 25.3 Stage 2 — INCONCLUSIVE, and the confounder is now visible

| Run | Arm | `t_e2e` | Host-load mean |
|---|---|---|---|
| A1 | control | 853.888 s | 16.79 % |
| A2 | control | 759.966 s | 14.87 % |
| B1 | candidate | 537.269 s | **11.20 %** |
| B2 | candidate | 730.101 s | **16.35 %** |
| A3 | control | 806.566 s | 14.63 % |
| A4 | control | 719.093 s | 13.47 % |

Pairs: A2→B1 **−222.697 s (−29.30 %)**, A3→B2 **−76.465 s (−9.48 %)**; median **−149.581 s = 19.39 %**. A/A deltas: −93.922 s (11.64 %) and −87.473 s (11.47 %), so **δ = 11.64 %, 2.5δ = 227.92 s**. Median Δ 149.6 s fails 2.5δ; component evidence is strongly positive; verdict INCONCLUSIVE.

**The honest reading of the two pairs.** B1 ran at 11.20 % host load against A2's 14.87 % — so most of the 29 % is the host, not the patch. B2 ran at 16.35 % against A3's 14.63 % — *worse* conditions and still 9.48 % faster. The conservative estimate of P2's effect at T15 is therefore **≈9.5 %, not 19–29 %**, and the 19.39 % median is inflated by a confounded pair.

This is the second time the same lesson has landed: on this host, an unpaired or load-unbalanced comparison manufactures wins. One wrong-arm attempt (control image run by mistake) was excluded rather than substituted.

---

## 26. P3 — the dead GIN index, and the discovery that outranks it

### 26.1 The index is provably unused

`idx_aggregated_data_dims_gin`: `idx_scan = 0`, `idx_tup_read = 0`, `idx_tup_fetch = 0`, `last_idx_scan = null` after **six complete T15 ingests and read-backs** (3,121,974 rows each). `EXPLAIN (ANALYZE, BUFFERS)` on the real read queries uses `idx_aggregated_data_dashboard_graph_audience` and a Parallel Seq Scan; no plan references the GIN. The hypothesis was correct.

### 26.2 But it is small, and the effect is inside the noise

| Quantity | Value |
|---|---|
| GIN size | **84 MB = 1.6 % of the 5,229 MB relation** (4.8 % of index bytes) |
| Stage 1, index bytes | 84.88 → 76.10 MB |
| Stage 1, `_write_set_based` | 12.319 → 9.656 s (−21.6 %), **host load fell 12.58 → 10.81 %** in the same step |
| Stage 2 pairs | −15.06 %, −3.50 %; median **−9.28 %** |
| A/A deltas | 1.83 % and 14.28 % ⇒ δ = **14.28 %**, 2.5δ = 266.7 s |

Verdict **INCONCLUSIVE**, below the 12.5 % floor, with component evidence positive but small. Dropping the index is therefore **not worth a schema change as an optimisation**: an 84 MB index on a 5.2 GB relation cannot pay for a migration plus a tested downgrade.

### 26.3 The finding that matters more than P3

Across the six Stage 2 runs, duration against host-load mean gives **Pearson +0.894, Spearman +0.543, `t ≈ 152.4 + 43.0·host`, R² = 0.799**. **Host load explains ~80 % of the between-run variance in duration.**

That closes the question this investigation kept reopening: δ is not a property of the workload, it is a property of the machine's occupancy. Any future performance work on this host must record host load and pair tightly, or it will measure the host.

After that confounder is considered, the residual P3 arm advantage is ≈33 s (**≈4.5 %**), which sits inside the A/A control spread (1.83–14.28 %). No adjusted p-value is claimed.

### 26.4 Process failure, recorded

The first Stage 2 block invoked the **P2 runner** with the P3 arm name, so the candidate arms ran the P2 image with the GIN still present. Five runs were voided and excluded. The valid block reused two controls and added four new runs. This is the third time a wrong-artefact invocation has cost a block; the runner now needs to assert the image id against the arm declaration before starting.

---

## 27. P1+P2 combined at T35 — the headline result

### 27.1 Component verification

| Quantity | Control | Combined |
|---|---|---|
| CSV decodes per member | 18 | **1** |
| `metrics_definition` resolutions | 42,506 | **1 per process** |
| `_blank_flag` passes | 6 | **0** |
| `_count` passes | 2 | **1** |
| Host `prepare_wall` | 2.686 s | **1.218 s** |

Counts, dimensions, coverage and diagnostics exact; numeric `max_abs 7.1e-15` / `max_rel 4.4e-16` (float accumulation order, six orders inside O5 tolerance).

### 27.2 The T35 run

| Quantity | Value |
|---|---|
| `t_e2e` | **862.640 s** |
| Rows | 7,112,420 |
| Per-graph vector | 557,557 ×6, 565,418, 604,940, 714,924, 815,549, 1,066,247 — exact |
| Coverage | 7,112,420 / 7,112,420 |
| Counters | 893 flushes, 8,000 max, 11 short, 5,557 last |
| Digest | `f6a81b0e…` |
| Charts / revision | 11 / 1 |
| Host-load mean | **11.305 %** (895 samples) |
| `RestartCount` | 0 on all four services |
| `pg_stat_io` | read 56.34 GB, write 77.64 GB, 7,215 fsyncs / 4,804.6 ms |
| **CPU** | **802.97 s = 112.9 s per 1 M rows** |

Against the T35 uninstrumented distribution (n = 6, min 1,562.400 / median 1,868.654 / max 2,096.808):

- **−699.76 s (−44.8 %) against the minimum**, −1,006.01 s (−53.8 %) against the median, 0th percentile.
- **CPU per 1 M rows falls from 311–363 s to 112.9 s** — a 2.7–3.2× reduction in processor work per row, which is the metric least explained by wall-clock contention.

### 27.3 Why this is almost certainly real, and what it is not

The mechanism accounts for the magnitude: P1 removes a 24.3 % share outright, and P2 removes ~74 % of a 23.7 % share (≈17.5 %). Their sum is ≈42 %; measured is 50–54 %, with the difference plausibly from the interaction (the cached `_pairing` also removes 22 preparation calls, and fewer passes means less allocator and GC pressure).

The confounder is real and named: host load was **11.305 %** against 14.19–15.94 % for U11–U13. At the T15 descriptive slope, a 3–4.6 point credit is **130–200 s**; even granting it, the run remains **≥500 s below the minimum** of the entire distribution. The CPU-per-row figure points the same way and is not a wall-clock artefact.

It is, however, **one unpaired observation**. It is not a significance test, and the plan's 2.5δ rule cannot be satisfied at T35 by any plausible single pair (δ ≈ 28 % ⇒ 70 % required). It is reported as strong evidence with its confounder named, and a paired control run was started to place it beside a control measured under the same conditions.

---

## 28. The pair, and what it settles

| Quantity | Control (`66bed9e1…`) | Combined (`b6d41440…`) |
|---|---|---|
| `t_e2e` | **1,974.459 s** | **862.640 s** |
| Rows / vector / coverage | 7,112,420 / exact / 100 % | identical |
| Counters | 893 / 8,000 / 11 / 5,557 | identical |
| Digest | `f6a81b0e…` | identical |
| Charts / revision | 11 / 1 | identical |
| Host-load mean | 14.222 % | 11.305 % |
| CPU total | 2,350.34 s | 802.97 s |
| **CPU per 1 M rows** | **330.45 s** | **112.90 s** |
| `pg_stat_io` write | 67.22 GiB | **72.30 GiB** |

**Δ = −1,111.819 s (−56.31 %).** CPU per million rows falls **2.93×**, and the candidate wrote *more* I/O bytes than the control — so the wall-clock gain is not an I/O artefact and not a wall-clock-only effect.

The host model (`t ≈ 152.4 + 43.0·host`) attributes **125.4 s** of the difference to host occupancy; the residual **986.4 s (88.7 %)** is not host.

**Declared weaknesses:** the control's host mean of 14.222 % is **0.22 points outside** the pre-declared 9–14 % band, so the pair is labelled **weak**; nothing was adjusted to fix it. A single pair is an observation, not a significance test, and 56.31 % does not meet the pre-registered 2.5δ ≈ 70 % at T35.

**What it establishes:** two minimal patches — one of seven lines, one of seventy — remove about half the wall time and two thirds of the CPU cost of a full 35-file import, with byte-identical business output on every oracle, and with a mechanism that accounts for the magnitude.

---

## 29. Conclusions

### 29.1 Answer to the question the investigation was asked

*Why is ingestion slow?* Not one cause, and not the one the prior investigation assumed.

| Mechanism | Share of a T35 run | Status |
|---|---|---|
| Per-row re-read and re-validate of the static `metrics.json` | **24.3 %** | **removed** — one `@cache`, calls 7.1 M → 1, oracle identical |
| 19 full source passes per member (6 blank + 2 counts + 11 charts) | **23.7 %** | **removed** — one decode, `prepare_batch` −74 % to −78 %, peak RSS 113 MiB |
| Write path incl. an 84 MB GIN index no query can use | 30.9 % | **measured**; the GIN alone is ≈4.5 % residual, inside noise — rejected as an optimisation |
| Host occupancy | — | explains **R² = 0.799** of between-run variance; not a pipeline property |

The prior belief was that publication dominated (74–99 %). The reconciled partition shows preparation, the per-row definition read and the write path are comparable thirds, which is why single-cause remedies kept under-delivering.

### 29.2 Measured outcome of the two adopted mechanisms

**−56.31 % wall clock and 2.93× less CPU per row** on the full 35-file dataset, output identical on every oracle. The host-attributed portion of that gain is 11.3 %.

### 29.3 What this investigation did not establish

- **No formal significance.** The pre-registered 2.5δ rule cannot be met at T35 on this host (δ ≈ 28 % ⇒ 70 % required). The result is strong evidence, not a PASS under the campaign's own criteria.
- **No client/server split** for the write path. Only a lower bound survives (≥169 s server INSERT time); the log driver rotated away the evidence.
- **No production adoption.** All patches live in candidate images; nothing is merged. Adoption needs its own task with regression tests and a rollback plan.
- **The host is not a benchmark platform.** 80 % of variance is occupancy; every absolute number here is condition-dependent.

### 29.4 Why the work was worth doing

Before it, the repository believed publication was ~74–99 % of the import and had no reconciled partition, no noise floor, and no idea that a package file was being re-read seven million times per batch. After it: a partition that closes, a measured noise model, three mechanisms tested in code, two of them delivering ~half the wall time with identical output, and one rejected on evidence rather than intuition.

The cost was high mostly because the measurement itself was broken — twelve harness defects, a wrong-arm invocation, a destroyed ballast table, a gate that passed on zero data. That is a finding about the tooling, and it is now recorded so the next investigation pays for it once.

---

## 30. Roadmap

| # | Change | Evidence | Effort | Risk | Recommendation |
|---|---|---|---|---|---|
| **R1** | `@cache` on `_pairing` in `package_batch.py` (7 lines) | 132,104 → 1 resolution; `r_mdef` 23.4 % → 0.0014 %; oracle identical | trivial | very low — pure function of a static file; `cache_clear()` for tests | **Adopt.** Highest value per line in the codebase's ingestion path |
| **R2** | Single source decode per member (≈+37/−33) | 19 → 1 decode; `prepare_batch` −74…−78 %; peak RSS 113 MiB vs 5 GiB | small | medium — memory bound must be asserted in tests; float order changes at 1e-15 | **Adopt**, with a peak-memory assertion in the test |
| **R3** | Drop `idx_aggregated_data_dims_gin` | `idx_scan = 0` over six full ingests; 84 MB on a 5.2 GB relation; residual ≈4.5 %, inside noise | small | low, but needs a migration + tested downgrade | **Housekeeping only** — do it alongside other schema work; not an optimisation |
| **R4** | Measure host occupancy with every benchmark | R² = 0.799 between duration and host mean | trivial | none | **Adopt as process**: no performance claim without a host-load series |
| **R5** | Validate R1+R2 on production hardware with a paired block | this host cannot reach 2.5δ at T35 | medium | — | **Required before claiming a production percentage** |

### 30.1 Acceptance criteria for R1 and R2

- Business output identical: per-graph counts, coverage rows, measure values within 1e-10 relative, filter options, `published_revision`, 11 charts readable.
- Bounded memory: peak RSS under the B07 worker limit with a test that asserts it.
- No behaviour change for packages that do not use the cached path; `cache_clear()` exposed and tested.
- Regression suite green; the ingestion tests that assert call patterns updated only where the pattern legitimately changed.

### 30.2 Explicit non-goals

Production adoption is **not** part of this investigation. The patches exist only as candidate images; merging requires a separate task with regression tests, a rollback plan, and a paired validation on the target hardware.

### 30.3 Grouped preparation scope — parked, with the trigger now resolved

Research `185` measured three execution scopes on the same synthetic workload: per-member **6.672 s**, groups of five **2.190 s (−67 %)**, whole-batch logical scope **1.363 s (−80 %)**, all at ~130 MiB peak because the batch arm materialises one member at a time and reduces once per graph rather than once per member. Plan `72-managed-import-performance.md:168` parked the follow-up with an explicit condition: *"Grouped preparation stays parked until evidence on the accepted single-parse baseline shows that additional preparation work pays."*

That condition is now testable and resolves **against** pursuing it:

- The −67 %/−80 % comparison was made against a baseline that decoded each member **nineteen** times. P2 removed exactly that waste (19 → 1 decode, preparation −74…−78 %).
- Post-P2, preparation is ≈**6 %** of a T35 run (from a 23.7 % share with ~75 % of it removed). The residual that a grouped scope could remove — the eleven per-member merges and per-file overhead — is bounded by roughly **3–5 %** of end-to-end time.
- The larger residual sits elsewhere: the write path (30.9 %) and per-row coverage/record construction (11.2 %), which is what task `188` was opened for.

**Decision:** grouped/batch preparation stays parked. The trigger has fired with a negative answer, and re-opening it requires new evidence that preparation has become a large share again — for example after the write path and record construction are addressed. This is a decision, not an unmeasured gap: the bound is derived from measured shares, not assumed.
