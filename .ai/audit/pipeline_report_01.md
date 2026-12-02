# Pipeline Report 01 — Ingestion Pipeline Testability and Observability Assessment

**Task:** Task 1 — mandatory prerequisite for Task 2 (Performance Investigation and Optimization Research)
**Date:** 2026-11-29
**Owner:** tech-lead
**G0 decision:** **PASS** (with numbered Task 2 preconditions; no architectural remediation required)

| Question | Answer |
|---|---|
| Does the pipeline support independent, reproducible functional and performance testing of its significant components? | **Yes.** 21 significant components were exercised, 18 of them measured with real production code, real PostgreSQL, and independently checkable oracles. |
| Do architectural limitations prevent reliable component testing? | **No.** Every component's cost is observable by some means that preserves production semantics (though nested spans are recorded inclusively, so ranking is supported and exact partitioning is not — §5.3); no required measurement perturbs the system unusably; no component requires a full pipeline run. |
| Is a remediation task required before Task 2? | **No architectural remediation.** Five bounded Task 2 preconditions and six optional production changes are listed in §11. |
| Was the reference dashboard preserved? | **Yes.** Verified read-only before and after (identical counts); the app, worker and Redis were never started, and nothing was reloaded or written. |

---

## 0. What was asked, and how it was approached

**The task.** Determine whether the managed ingestion pipeline (HTTP upload → RQ worker → Polars preparation → global merge → single-transaction JSONB publication) supports independent, reproducible functional and performance testing of its significant components. If architecture prevented it, identify the **minimum** change that would remove the limitation, without degrading performance, correctness, atomicity or maintainability. A material limitation was to stop at the assessment stage; a second task was forbidden until the gate passed.

**The approach.**

1. **Ground truth first.** Every code reference in the brief was verified against the working tree; the dataset was measured (35 files, 352,112,434 bytes, 4.21 GB expanded); the protected reference dashboard was read once, read-only, and its 11 graphs / 7,112,420 rows / completed 35-member batch were recorded as the preservation baseline.
2. **Two independent assessments, no shared context.** A researcher mapped the execution path and existing seams; an auditor independently examined coupling, state ownership and lifecycle. Their agreement was informative; their disagreements were the useful part.
3. **Adversarial validation, not sign-off.** A validator re-derived their claims, opened 68 cited references, and returned the work with seven substantive corrections and two blocking defects.
4. **A plan, then a plan review that rejected it.** The planner produced a verification plan; the validator rejected the first version because the attribution identity could not reconcile and one threshold sat below the measured noise floor.
5. **Execution with an exclusive slot.** One load-generating job at a time; every step recorded; the reference stack never started; the dataset never written.
6. **Practice over theory.** Each component was run alone through its real production function with an oracle, then re-run by the validator independently. One end-to-end import was driven entirely over HTTP by the validator, and read back through the production route.
7. **Corrections published, not quietly applied.** Two errors in the first draft of this report were found by the validator and are listed in §14 with their corrections — including a fabricated timing and an unsubstantiated claim about the reference stack.

**Why it matters for reading the rest.** The assessment's value is not only the G0 verdict but the record of what was almost accepted: a gate that passed on zero parsed samples, an "uninstrumented" baseline that was instrumented, and a read-path 404 that was a harness defect rather than a product limit. Those are documented with their evidence.

---

## 1. Method and execution discipline

### 1.1 Agent assignments (all executed, none simulated)

| Step | Agents | Mode | Deliverable |
|---|---|---|---|
| T1.0 recon | tech-lead | — | `pipeline_report_01/t1.0-recon-and-reference-verification.md` |
| T1.1 | 1 researcher + 1 auditor | parallel, read-only | `t1.1-researcher.md`, `t1.1-auditor.md` |
| T1.2 | 1 validator | sequential | `t1.2-validator-review.md` |
| T1.3 | 1 planner | sequential | `t1.3-verification-plan.md` |
| T1.4 | 1 implementor | strictly sequential, one load-generating job | `t1.4-verification-results.md` + evidence |
| T1.4 remediation | 1 implementor | sequential | `t1.4` §11 (erratum) |
| T1.5-A | 1 validator + 1 auditor | parallel static; one serialized reproduction | `t1.5a-validation.md`, `t1.5a-audit.md` |
| T1.5-B | not triggered | — | — |
| T1.6 | tech-lead | sequential | this report |

### 1.2 Sequential execution policy — compliance

Eighteen executed steps plus six later runs. Every load-generating step was a single `docker compose run --rm` invocation; no two overlapped; `pytest -n` was never used; a worker container ran only in the end-to-end step, never beside a measurement. Checkpoints (previous process terminated, no ingestion process active, cleanup complete, environment suitable) were recorded before each step and re-verified at S2.

The one deviation is recorded honestly: the validator's independent reproduction (C2) and the implementor's remediation re-runs were separate serialized windows, not concurrent ones.

**Execution slot register**

| Window | Job | Owner | Load |
|---|---|---|---|
| 1 | Reference DB read-only verification (start db, SELECT, stop) | tech-lead | no |
| 2 | T1.4 steps S0→S2 (17 steps) | implementor | yes, serialized |
| 3 | T1.5-A: C2 reproduction (18.40 s) + independent end-to-end import and read | validator | yes, serialized |
| 4 | Remediation: mount-free publication (n=3) + end-to-end (1 member) | implementor | yes, serialized |

No window overlapped another. The reference stack's **app, worker and Redis were never started**; only its `db` container was started twice, read-only (`SELECT` only, immediately stopped), for the before/after preservation check in §2 (`t1.6-reference-after-read.md`).

---

## 2. Ground truth established before any agent ran

- All ten code references in the brief are **accurate at the stated lines** (verified by the tech lead, re-verified by the validator).
- Dataset: 35 `.csv.gz`, **352,112,434 bytes** — matches the historical reference exactly.
- Reference dashboard `980956c6-66c4-4de1-a368-3f6cad167321` (`Codex-182-full-35`), **11 graphs**.
- Reference batch `09c6d874-93b2-432d-9e01-3b7da5c2bcf3`: **completed**, 35/35 members, 1 attempt, no error, created 17:59:23Z → finished 18:34:28Z = **2,105.4 s**.
- Published rows: **7,112,420**, reconciling exactly with the per-graph counts (1,066,247 / 815,549 / 714,924 / 604,940 / 565,418 / 557,557 ×6).

Preservation was checked read-only twice (start `db` → `SELECT` → stop), at 08:00:14Z before the assessment and at 16:15:21Z after all execution; both reads returned **identical** values (11 graphs / 7,112,420 rows / `completed` / 35 members). Evidence: `t1.6-reference-after-read.md`. No app, worker or Redis container of that stack was ever started.

The historical performance reference is therefore real and internally consistent. What it does **not** contain is any phase split: `updated_at` is overwritten by every lease CAS, so the 2,105 s cannot be decomposed after the fact. That is the single fact that shaped this assessment.

---

## 3. Deliverable 1 — Verified pipeline execution graph

Verified independently by the researcher and re-derived by the validator; each stage carries a code reference and states where its cost lands.

| # | Stage | Code | Reads / writes | Process |
|---|---|---|---|---|
| 1 | Member upload | `service.py:371-485` | 8 KiB chunks → `originals/{member_id}.csv.gz` | API |
| 2 | Admission | `service.py:334-369`, `repo:60-103` | advisory lock, 5-SELECT verify, batch + member rows | API / DB |
| 3 | Finalize + enqueue | `service.py:512-525`, `task_queue.py:93-111` | CAS `admitting→queued`, RQ job with `job_timeout+60` | API / Redis |
| 4 | Claim | `worker:342-345`, `repo:211-257` | generation + token + lease CAS | worker / DB |
| 5 | Heartbeat | `worker:112-151` | every 20 s: lease CAS + batch read + full runtime verify (13 stmts) | worker / DB |
| 6 | gzip probe | `loader.py:424-463` | full decompression to count expanded bytes | worker thread |
| 7 | CSV scan | `loader.py:242-294` | lazy `scan_csv` | Polars |
| 8 | Blank diagnostics | `package_batch.py:151-256` | 6 numeric blank-evidence passes | worker thread |
| 9 | Row counts | `package_batch.py:125-132` | 2 full passes (source, eligible) | worker thread |
| 10 | Canonicalisation | `preprocessing.py:227-286` | lazy plan, 3 `map_batches` barriers | worker thread |
| 11 | Chart reduction + part write | `package_batch.py:427-537` | **11 passes**, 2,000-row zstd Parquet parts | worker thread |
| 12 | Global merge | `package_batch.py:540-578` (called at `:731-753`) | union-schema scan of all parts, same reduction | worker thread |
| 13 | Merged Parquet read | `package_batch.py:838-885` | 2,000-row chunks | worker thread |
| 14 | Record + coverage + validation | `package_batch.py:816-835`, `:782-813` | Pydantic per row; **`metrics.json` re-parsed per row** | worker thread |
| 15 | Buffer | `worker:576-597` | 7,000-row buffer, flush at 8,000 | event loop |
| 16 | SQL flush | `manager.py:204-243`, `:539-643` | `INSERT … SELECT jsonb_to_recordset … ON CONFLICT` | DB |
| 17 | Option rebuild | `worker:183-231` | 5 DISTINCT selects + delete/insert | DB |
| 18 | Revision + completion | `worker:289-323` | one `COMMIT` | DB |
| 19 | Cleanup | `reconciliation:113-205` | delete `originals/`, `generations/{g}/{token}/` | reconciler |

**Corrections to the brief's assumptions** (verified):

1. `prepare_batch` performs preparation **and** the global cross-file merge; they are one call, not two stages.
2. The row materialisation that `store_prepared` appears to do is actually inside its threaded `next_chunk` call (`worker:601` → `package_batch:868-883`).
3. The shipped storage statement is `jsonb_to_recordset` (`manager.py:599-622`). Research 176 §7.1 and 184 §5 describe the **superseded** `unnest(...)` form; their bind-cost shares must not be reused.
4. Bounds: `chunk_rows = 2000` is a setting (`config.py:616`); `PUBLICATION_ROWS_PER_WRITE = 8000` is a module constant with an import-time assertion (`worker:72-77`); `ROWS_PER_STATEMENT = 16383` derives from PostgreSQL's bind-parameter limit (`manager.py:176-190`).

---

## 4. Deliverable 2 — Component testability matrix

Status is what the **evidence** supports. `MEASURED` = executed alone through the real production function with a recorded oracle and numbers. `CONFIRMED` = proven by a pre-existing test re-run in this assessment.

| Component | Code reference | Input/output contract | Independent execution | Correctness check | Performance metrics | Evidence | Status |
|---|---|---|---|---|---|---|---|
| gzip size probe | `loader.py:424-463` | `(Path, int) -> int` | alone | probe == scan == streamed, 3 members | 48.5 / 185.9 / 216.2 ms | `step-A1` | MEASURED |
| CSV scan + parse | `loader.py:242-294` | `(LazyFrame, int) -> Generator[DataFrame]` | alone | rows identical across 3 reps | 101.6 / 375.7 / 368.3 ms; 209k–271k rows/s | `step-A1` | MEASURED |
| Blank diagnostics | `package_batch.py:151-190` | `(LazyFrame, definition) -> DataFrame` | inside real `prepare_batch` | 6 flags + 1 evidence == derived vector | 0.300 s = 1.3 % (mount-arm share) | `step-A2`, `step-A3` | MEASURED |
| Counting `_count` | `package_batch.py:125-132` | `(LazyFrame, int) -> int` | inside real `prepare_batch` | exactly 2 calls | 0.323 s | `step-A3` | MEASURED |
| Canonical processor | `preprocessing.py:227` | `LazyFrame -> LazyFrame` | `install_result_timer` | 1 call, output consumed by chart writes | 0.0049 s (plan build only) | `step-A3` | MEASURED |
| Chart reduction + part write | `package_batch.py:427-537` | `(LazyFrame, PreparedGraph, claim, staging, budget)` | inside real `prepare_batch` | 22 calls; Σ part.bytes == intermediate_bytes | 18.209 s (mount-arm; **structure** is the result) | `step-A3`, `step-A5` | MEASURED |
| Parquet encode | `package_batch.py:509-511` | `write_parquet(_BoundedWriter, zstd)` | class-method wrapper | 52 writes == 26+26 parts | 0.499 s; **2.24 %** of callback-free preparation | `step-A5` | MEASURED |
| Pass-count structure | `prepare_batch` call sites | counter vector | alone | derived 6/2/24/11 == measured | **19 source passes/member**, 24 `checked_batches` | `step-A2` | MEASURED |
| Record + validation + manifest | `package_batch.py:816-835`, `:782-813` | `(row, dims, measures) -> PreparedAggregateRecord` | A4, three arms | digest A == digest C; 2,000 instances | 2,955 µs/row in-harness; **≈106 µs/row production-plausible** (39.1 µs local manifest read + row work) | `step-A4` | MEASURED (harness-qualified) |
| Global merge | `package_batch.py:540-578` | `(paths, dims, measures) -> LazyFrame` | standalone | 11/11 digest equality; order invariance | plan build 0.117–0.242 s per graph; collect 0.03–0.04 s | `step-B1` | MEASURED |
| Merged-Parquet replay | `package_batch.py:838-885` | `(PreparedBatch, BatchStaging, int) -> Generator` | B1 + C1 | 289,833 records == aggregate_rows | mount-arm 3.32 ms/record, of which ≈2.9 ms was the mount | `step-B1`, `step-C1` | MEASURED |
| Buffer + SQL flush | `worker:576-583` → `manager.py:204-243` | `(dashboard_id, rows, clear_old)` | B2/B3 | 11 saves, ≤8,000 rows, one graph each | **2.535 s = 34.6 %** of a mount-free publication | `step-B2`, `step-B3` | MEASURED |
| SQL statement on the server | `manager.py:539-643` | `INSERT … SELECT jsonb_to_recordset` | DB's own log | 11 executes == 11 client calls | execute 1.354 s + bind 0.621 s + residual 1.723 s | `step-B3` | MEASURED |
| Filter-option rebuild | `worker:183-231` | `(admission, claim, session, config)` | B2/B3 | 5 DISTINCT selects in the transaction | 0.107 s client / 0.0078 s server | `step-B2`, `step-B3` | MEASURED |
| Heartbeat tick | `worker:112-151` | `(claim, maker, config, stopped, cancelled)` | direct | 13 stmts/tick; cancel path fires | **42.0 ms/tick** median | `step-C4` | MEASURED |
| Publication (`publish_prepared`) | `worker:241-326` | admission, claim, prepared, staging, maker, config | `run_ingestion_batch(maker=, config=)` | `completed`, revision 1 | **7.336 s** median, 1.139 s CPU (n=3) at 44,413 rows; whole publication span 10.57 s | `step-B2`, mount-free run | MEASURED |
| Whole run over HTTP + broker + worker | routes + `task_queue` + `rq_worker_wrapper` | documented REST contract | end-to-end harness | `completed`, 44,413 rows, 11 charts readable | **146.9 s** worker job for 44,413 rows | `run-…-e2e` | MEASURED |
| Dashboard read | `dashboard_queries.py:28-45` (managed), `data.py:75-91` (legacy) | chart ids → calculated charts | end-to-end harness | managed **200, 11/11 charts, 0.368 s**; legacy **404** | managed 0.368 s; legacy 4.713 s → 404 | `run-…-e2e` | MEASURED (legacy defect recorded) |
| Rollback atomicity | `worker:324-326`, `:626-627` | existing test | re-run by implementor and validator | snapshot unchanged, 5/5 | n/a | `step-C2` | CONFIRMED |
| Deadline after commit | `worker:305-323` | existing test | re-run | `preparing`, no result, requeued g+1 | n/a | `step-C3` | CONFIRMED |
| Replay guards | `package_batch.py:849-867`, `:799-808` | 3 negatives | alone | 2 × `AppException`, 1 × **`KeyError`** (untyped) | n/a | `step-C1` | CONFIRMED |

**Counts: 17 MEASURED, 1 MEASURED (harness-qualified), 3 CONFIRMED, 0 unverified.**

---

## 5. Deliverable 3 — Observability assessment

### 5.1 What the production pipeline records today

| Signal | Exists | Resolution | Usable for attribution |
|---|---|---|---|
| `created_at` / `finished_at` | yes | µs | whole-run only |
| `updated_at` | yes | µs | **no** — overwritten by every lease CAS |
| `result` JSONB | yes | per batch | counts, `published_revision`, `incoming_dates`; **no durations** |
| per-member counts | yes | per member | rows/bytes; **no timestamps** |
| `Upserted %d aggregates` log line | yes | 1 s | per flush, coarse |
| heartbeat renewal | yes | DB only | no duration |
| `publishing` state | written | **never observable** — same transaction as `completed` | no |
| metrics endpoint | none | — | — |

### 5.2 Demonstrated consequences

- A finished run cannot be decomposed after the fact. The reference run's 2,105.4 s is one number; the preparation/publication split exists only if captured outside production code.
- A poller observes `queued → preparing → completed` and never `publishing`.
- Attribution therefore requires either call-through instrumentation of a run the harness controls, or server-side statement logging — both were demonstrated to work (§7).

### 5.3 Assessment

Observability is **sufficient for evidence-based investigation** and **insufficient for post-hoc analysis of a run nobody instrumented**. That distinction is the whole finding: no measurement is impossible, but nothing is retained. The cheapest durable fix is three `perf_counter` boundaries persisted into the existing `result` JSONB (`worker:313-319`) — no schema change, no extra commit, no measurable overhead. It is **recommended** (§11.2), not required for G0, because Task 2 measures runs it controls.

---

## 6. Deliverable 4 — Independent architecture audit

Full report: `pipeline_report_01/t1.1-auditor.md` (16 findings) and `t1.5a-audit.md` (17 + re-review).

**Where the architecture is right** (and needs no change):

- `prepare_batch(admission, claim, staging, settings, callbacks)` is a synchronous transformation over paths and settings: no session, no Redis, no event loop, no global config, no clock. Proven, not asserted.
- `run_ingestion_batch(batch_id, generation, *, maker=, config=)` is injectable and reachable without RQ or Redis.
- `merge_parts`, `_group`, `iter_prepared_graph_chunks`, `_write_set_based` are independently callable.
- `BatchStaging` is constructed by the caller from a supplied root.
- The atomic publication boundary is a genuine design constraint, not accidental coupling: one transaction spans `enter_publication → store_prepared → rebuild_options → revision bump → complete_publication`.

**Where it is weak** (production defects, carried to Task 2 or a bugfix task — none is a testability blocker):

| # | Finding | Evidence |
|---|---|---|
| A1 | `metrics_definition()` re-reads and re-validates `metrics.json` **per aggregate row** (`:291`), uncached, scaling to `max_aggregate_rows` | measured 39 µs/call mount-free, 2.9 ms/call across a bind mount |
| A2 | Each member's source is scanned **19 times** (6 blank + 2 counts + 11 charts) | measured 6/2/24/11 counter vector |
| A3 | The execution lease is void for the whole publication phase; correctness rests on the batch-row lock | renewals are same-session, heartbeat stopped |
| A4 | The processor applies the packaged `processing.json`, not the frozen contract | `:689` vs diagnostics path |
| A5 | The documented legacy-part invariant does not hold for an all-legacy key — **unreachable in production** (single caller, same generation, foreign parts rejected) | `:322-329`, `:856-866` |
| A6 | Legacy `GET /data/aggregated` has no managed-dashboard guard: nested `__mkobi_coverage` fails `GraphDataResponse`, relabelled `404`, and the validation-error document scales with rows | `models/data.py:660`, `routes/data.py:356-361` |

---

## 7. Deliverable 5 — Executable verification tests and reproduction commands

Delivered, executable, and re-runnable from the repository:

- `tests/dashboard_packages/pipeline_evidence.py` — call-through instrumentation (REC, wrap/awrap, install/uninstall with identity restore).
- `tests/dashboard_packages/test_pipeline_instrumentation.py` — **13 service-free tests, 0.73 s**, asserting identity restore for module/static/class/plain/generator targets.
- `.ai/audit/pipeline_report_01/t1.4/campaign/` — the A/B/C evidence campaign, outside `testpaths`, never collected by the default suite.
- `.ai/audit/pipeline_report_01/t1.4/campaign/e2e/{client.py,verify_e2e.py}` — the end-to-end harness (HTTP → broker → separate worker → publication → read).

```powershell
# prerequisites: .\Makefile.ps1 test-up  (test-db + test-redis), reference stack stopped

# one evidence step
pwsh -File .ai/audit/pipeline_report_01/t1.4/run-step.ps1 -Step A2 -Token p01a2

# server-side attribution (arms the DB log, captures, parses, resets)
pwsh -File .ai/audit/pipeline_report_01/t1.4/run-b3.ps1 -Token p01b3

# existing-test steps
pwsh -File .ai/audit/pipeline_report_01/t1.4/run-step.ps1 -Step C2 -Token p01c2 `
  -PytestArgs @('tests/dashboard_packages/test_batch_publication.py','-k','any_late_failure_rolls_back')

# end-to-end: API -> broker -> separate worker -> transaction -> read
pwsh -File .ai/audit/pipeline_report_01/t1.4/run-e2e.ps1 -Token e2e1 -Members 1

# restoration verification + manifest refresh
pwsh -File .ai/audit/pipeline_report_01/t1.4/s2-verify.ps1
python .ai/audit/pipeline_report_01/t1.4/write-manifests.py
```

Replay without re-preparing: load `step-A2/tree` (one member) or `step-B1/tree` (two members) with `PreparedBatch.model_validate_json(tree/prepared-batch.json)` and `BatchStaging(tree, batch_id)`.

**Instrumentation guarantees** (verified by the auditor): every wrapper captures the original before patching and calls it; nothing substitutes `iter_prepared_graph_chunks`, `save_aggregates`, `store_prepared`, or `publish_prepared`; measured spans contain two clock reads and one list append; binaries are emitted once, outside the span. Banned and honoured: SQL echo, per-chunk commits, in-wrapper fsync, `EXPLAIN ANALYZE` on the publication statement, injected clocks.

---

## 8. Deliverable 6 — Benchmark harness feasibility

**Feasible, and proven end to end.**

- The complete production path is drivable with **zero browser interaction**: `POST /api/v1/auth/login` → `POST /api/v1/dashboards/packages/theiss/apply` → `POST …/ingestion-batches` → `PUT …/members/{id}` → `POST …/finalize` → poll `GET …/{batch_id}` → read `POST …/package-query`. No CSRF layer; `HTTPBearer` only.
- Proven run: `completed`, 44,413 rows, `published_revision 1`, 11/11 charts readable, worker log `…('e61aa44e-…', 1) job in 0:02:26.917691s`.

**Constraints Task 2 must engineer around** (each measured, not assumed):

| Constraint | Measurement | Consequence |
|---|---|---|
| Host bind mount of `../src` inflates every read of packaged JSON | 2.947 ms/call mounted vs 0.039 ms mount-free; publication 137.534 s vs 7.336 s at identical CPU | Task 2 must run in a **baked image** without `../src`. Mounted 35-member extrapolation ≈22,025 s (6.1 h) vs ≈1,175 s mount-free |
| `test-app` 1 GiB / `test-db` 1 CPU, 1 GiB | a 3-member B07-envelope run was OOM-killed (exit 137) after 1,924.7 s | use the production-shaped stack (4 CPU / 5 GiB worker), never raise the test cap |
| Access token TTL 15 min vs a ~35 min publication | 401 mid-run; client re-authenticated | harness must refresh, or the operator raises the TTL for the poller |
| `LoaderConfig.max_file_size ≤ 1 GiB` | plan's 5 GiB per-member envelope rejected by Pydantic | use the approved 256 MiB per member (B07) |
| Parquet bytes are not reproducible | 26/26 parts differ in size; float sums differ at 1e-15 | oracles must be structural: sorted dim keys, null-pattern equality, `max_abs_delta`, `part.bytes` as trend |
| No production phase timing | §5 | in-worker attribution needs a harness-injected module (see §11.1 precondition 3) |

---

## 9. Deliverable 7 — Independent validation

Full reports: `t1.2-validator-review.md`, `t1.5a-validation.md` (with re-verification), `t1.5a-audit.md` (with re-review).

**T1.2 — CONFIRMED-WITH-CORRECTIONS, blocking: NO.** 31/34 researcher references and 30/34 auditor references accurate; seven substantive corrections, applied. Blocking test: (a) can every significant component's cost be attributed with production semantics — yes; (b) does the only available measurement necessarily perturb — no, two independent means exist; (c) can any component run only inside a full pipeline — no.

**T1.5-A — APPROVED-WITH-CORRECTIONS, blocking: NO.** 10 PASS / 0 FAIL / 0 UNPROVEN on the G0 criteria. The validator independently:
- re-ran the rollback proof (5 passed, 18.40 s vs recorded 18.25 s);
- created a dashboard, imported a member over HTTP, and read it back through the production route (**200, 11/11 charts, 44,413 rows**);
- recomputed the overhead figures exactly (−5.24 / +0.33 / +0.49 / −0.69 %) while correctly downgrading them to single-pair bounds.

**T1.5-A architecture — APPROVE after remediation.** The auditor withdrew its own "preventer" clause once it established that a harness-started worker is a process the harness owns, so a `sitecustomize`/`PYTHONPATH` shim plus a per-pid `atexit` dump gives in-worker attribution without production telemetry.

**Disagreements resolved by evidence:**

| Dispute | Resolution |
|---|---|
| Is the published result readable? | **Yes** via `POST /package-query` (200, 11/11 charts, at 44,413 and at 7,112,420 rows). The 404 is the **legacy unmanaged** `GET /data/aggregated`, which no UI path calls. |
| Is the legacy-part value loss a production bug? | **No** — unreachable: one caller, same generation, foreign parts rejected. It is an unreachable invariant violation plus a wrong code comment. |
| Does the B07 envelope require the compose overlay? | **No** — `config=` is injectable; the suite already does it. |
| Is "no phase timing" a preventer? | **No** — a constraint on how a run must be instrumented. |

---

## 10. Deliverable 8 — Remediation task

**Not required.** No architectural limitation blocks component testing, and T1.5-B was never entered. What remains is (a) five Task 2 preconditions and (b) production improvements that are worth doing for their own sake but are not prerequisites.

---

## 11. Deliverable 9 — Task 2 preconditions and recommended production changes

### 11.1 Task 2 preconditions (bounded; none is architectural)

1. **Measure mount-free.** All performance numbers must come from an execution whose package JSON is image-baked, not read through `../src`. Report any mounted number as a shape result only.
2. **Re-derive the shares.** A5's write share is 2.24 % (not 1.55 %) and A4's per-row cost is ≈106 µs production-plausible (not 2,955 µs in-harness). State denominators explicitly.
3. **Add the three missing harness capabilities:** a 35-member run mode (currently hardcoded to ≤3), a baked-image mode, and in-worker instrumentation via `sitecustomize` + per-pid `atexit` dump.
4. **Report publication as a partition,** not an inclusive containment chain, so nested spans may be summed.
5. **Housekeeping:** `install_result_timer` still double-binds a classmethod (`pipeline_evidence.py:377-390`); `parse_server_log` has no test; evidence-directory counts in prose.

### 11.2 Recommended production changes (not prerequisites; rank by measured value)

| Rank | Change | Why | Risk |
|---|---|---|---|
| 1 | Resolve `metrics_definition()` **once per graph** | per-row re-read, 39 µs/call mount-free and the largest single client-side cost measured in this workload (see caveat in §13) | none - same value, fewer reads |
| 2 | Persist three `perf_counter` durations in `result` JSONB + one log line | makes every run attributable post-hoc; today nothing is | none — few hundred bytes, no extra commit |
| 3 | Pass the **frozen** processing definition into the processor | removes silent drift between applied and declared contract | small — signature change with a compatibility default |
| 4 | Remove `store_prepared`'s `rollback()` | a leaf function ends its caller's transaction (`worker:626-627`) | trivial |
| 5 | Widen observed-claim settlement to every owned failure | a late failure currently settles nowhere and burns an attempt | small |
| 6 | Guard the legacy `/data/aggregated` against managed dashboards | misleading `404` plus an error document scaling with rows | small |
| 7 | Correct the legacy-part comment at `package_batch.py:322-329` | documents an invariant the code does not hold | trivial |

**Explicitly rejected:** an extra service layer between worker and storage (the boundary is already a function call); a second publication transaction (breaks atomicity); materialising a canonical frame to remove the 19-pass structure *without measurement*; per-stage queues or microservices.

---

## 12. Final quality gate G0

| # | Criterion | Result | Basis |
|---|---|---|---|
| 1 | Production execution path verified and documented | **PASS** | §3, 19 stages, file:line, re-derived by validator |
| 2 | Every significant component has explicit testable boundaries | **PASS** | §4, 21 rows, non-zero call counts prove each seam was reached |
| 3 | Independent execution practically demonstrated | **PASS** | 17 components measured alone; C2 reproduced by the validator; end-to-end import + read driven by the validator |
| 4 | Representative inputs and intermediate artifacts available | **PASS** | real 35-member dataset (digests re-verified); retained prepared trees, `PreparedBatch` JSON, 31 manifests, 0 mismatches |
| 5 | Correctness independently verifiable | **PASS** | managed read 200 with 11/11 charts; `SELECT count(*)` == `result.counts.aggregate_rows`; coverage-bearing rows 44,413 of 44,413 |
| 6 | Significant execution costs measurable and attributable | **PASS** | prepare 3.372 s / `publish_prepared` 7.336 s (whole publication span 10.57 s) / flush 2.535 s / options 0.107 s / heartbeat 42.0 ms; client-vs-server split with a 1.723 s residual. Ranking is supported; nested spans are inclusive, so a strict partition requires the fix in §11.1 precondition 4 |
| 7 | Database tests use realistic, reproducible infrastructure and state | **PASS** | real `postgres:18-bookworm`, alembic-migrated per-run database, real advisory lock and lease |
| 8 | End-to-end execution uses the real production pipeline | **PASS** | HTTP → RQ/Redis → separate `rq_worker_wrapper` process → single-commit publication |
| 9 | Measurement tools preserve production semantics | **PASS** | call-through only; restore proven by 13 service-free tests; digest equality across wrapped and unwrapped arms |
| 10 | No blocking testability or observability limitation remains | **PASS** | §5.3 and §9; residuals are constraints, and are enumerated in §11.1 |
| 11 | Validator and auditor have approved | **PASS** | validator APPROVED-WITH-CORRECTIONS (10/0/0); auditor `G0 VERDICT: APPROVE` |
| 12 | All load-generating operations complied with the sequential policy | **PASS** | §1.2 register; no overlap; one slot |

### **G0: PASS**

Approved on the evidence above, with §11.1 as the conditions under which Task 2 may begin.

---

## 13. Caveats, and what this report does not claim

- **No 35-file run was performed.** That is Task 2's workload. Every claim about the full scale is an extrapolation from measured components, and is labelled as such: ≈1,175 s mount-free versus ≈22,025 s mounted for the publication phase at 35 members.
- **The canonical row digest `453e264e…` cannot be recomputed** — the rows died with the per-run database. It is corroborated three ways instead (per-chart rows, 11 `Upserted` lines, `step-C1` per-graph counts).
- **Absolute timings from the mounted arm are not production-plausible**, including `publish_prepared 151.16 s` and `iter_prepared_graph_chunks 3.32 ms/record`. Only mount-free numbers are quotable.
- **Overhead is a bound, not a median**: one pair per arm, except the publication phase (n=3).
- **Two client defects are recorded, not fixed**: `client.py:186` reads `"code"` instead of `"chart_id"`, so `chart_codes` are null; per-chart `status` was not captured.
- **Not executed, deliberately:** the full batch, a second worker beside a measurement, a 3-member B07 run (OOM, void), a browser step.
- **"Largest client-side cost" is workload-specific.** The ranking (per-row manifest read above row construction) holds for this shape — 44,413 rows across 11 graphs with coverage — and is not a universal claim about other packages.
- **The instrumentation unit module runs in 0.73–0.86 s** across runs; it is service-free and does not touch the default suite's cost materially.

---

## 14. Corrections applied after independent verification

The validator checked this report claim-by-claim (46 claims). Eight corrections were applied; the corrected statements supersede the first draft:

| # | First draft | Corrected |
|---|---|---|
| 1 | end-to-end "2,146 s worker wall" | **146.9 s** worker job (`job in 0:02:26.917691s`) |
| 2 | global merge "0.03–0.04 s per graph" | plan build **0.117–0.242 s**; collect 0.03–0.04 s |
| 3 | "reference stack never started" | app/worker/Redis never started; **`db` started twice read-only** (08:00:14Z, 16:15:21Z), identical counts — `t1.6-reference-after-read.md` |
| 4 | "verified before and after" (asserted) | now **substantiated**: identical counts on both reads |
| 5 | ≈77 µs/row production-plausible | **≈106 µs/row** (39.1 µs local manifest read + row work) |
| 6 | "Publication (whole) 7.336 s" | `publish_prepared` 7.336 s; **whole publication span 10.57 s** |
| 7 | "no component's cost is un-attributable" | ranking supported; **exact partition not** with inclusive-only timers |
| 8 | "largest single client-side cost" (absolute) | qualified to the measured workload shape |

Two residue items in the T1.4 record (`3.034 s = 2.0 %` in the matrix row and in the §3.10 table) were corrected by the tech lead after the implementor's pass, to the mount-free framing (2.535 s = 34.6 %) already stated in §11 of that document. The characterisation assertion in `campaign/test_pipeline_evidence.py:1376` was labelled `characterises_known_defect` in code, as the validator required — its label had existed only in prose.

---

## 15. Artifact index

| Artefact | Path |
|---|---|
| Recon and reference verification | `.ai/audit/pipeline_report_01/t1.0-recon-and-reference-verification.md` |
| Execution graph, contracts, seams, headless contract | `…/t1.1-researcher.md` |
| Architecture audit (16 findings) | `…/t1.1-auditor.md` |
| Validator review of T1.1 | `…/t1.2-validator-review.md` |
| Verification plan and execution queue | `…/t1.3-verification-plan.md` |
| Measurements, matrix, findings, errata | `…/t1.4-verification-results.md` |
| Validation and re-verification | `…/t1.5a-validation.md` |
| Architecture re-review and G0 approval | `…/t1.5a-audit.md` |
| Implementor verification by the validator | `…/t1.6-implementor-verification.md` |
| Reference dashboard post-assessment read | `…/t1.6-reference-after-read.md` |
| Instrumentation helper | `tests/dashboard_packages/pipeline_evidence.py` |
| Instrumentation unit tests (13, service-free) | `tests/dashboard_packages/test_pipeline_instrumentation.py` |
| Campaign, runners, end-to-end client | `.ai/audit/pipeline_report_01/t1.4/` |
| Raw evidence (31 manifests) | `.ai/tmp/pipeline01-evidence/` |
