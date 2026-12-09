# Validation — Ingestion close-out batch (PA-ING-05 / PA-ING-06)

| Field | Value |
| --- | --- |
| Review type | Independent batch validation (delivery / quality / evidence) |
| Basis revision | `4d107446` — also verified unchanged at `9e556395` for every closed-set file |
| Range | `3b0a6928..4d107446` (48 commits; 24 task commits, 2 `feat/react` merges, 22 bookkeeping/decision commits) |
| Closed set | 27 implementation/verification tasks + 5 research tasks |
| Working tree | `C:\py_dev\mkobi\.worktrees\playful-cabin`, branch `worktree/mkobi-playful-cabin-0bd5150a` |
| Validator | Validator (DeepSeek V4.1 Flash) |
| Lane report | `.ai/tmp/validate-impl/ingestion-batch/report.md` |

Do not read this as milestone acceptance. Both milestones still carry open or blocked work
(PA-ING-05: `266`; PA-ING-06: `279`, `280`, `282`, `283`, `293`), so acceptance is not
available and no status was written to `.ai/roadmap.yaml`.

---

## Verdicts

| Milestone | Verdict | Basis |
| --- | --- | --- |
| **PA-ING-05** *Ingestion correctness and typed boundaries* | **ACCEPTED WITH ADVISORIES** (delivered batch) — milestone acceptance **NOT AVAILABLE** | All 15 delivered tasks (`259–272`, `284`, `297`) pass their gates and criteria; one major audit-trail defect (297's task file, F-01) must be waived or re-recorded before the milestone gate; `266` remains open. |
| **PA-ING-06** *Ingestion capacity, locks and residence* | **ACCEPTED WITH ADVISORIES** (delivered batch) — milestone acceptance **NOT AVAILABLE** | All 9 delivered tasks (`273–278`, `281`, `294`, `295`) pass; one minor documentation defect (F-02) and one plan-text defect (F-05); `279`, `280`, `282`, `283`, `293` remain open/blocked. |
| Theiss work in scope (`301`, `303`, `307`, `311`, `312`, `313`) | **ACCEPTED WITH ADVISORIES** | Delivered standalone (no milestone); 301's dynamic gate was contaminated mid-review and re-run on its clean files; 312/313 moved with content changes (F-01). |
| Unmilestoned (`285`, `300`) | **ACCEPTED WITH ADVISORIES** | Both delivered with real evidence (285 tree containment + genuine squash fixture; 300 real Trivy capture, narrowed registration, plan/doc correction); 300's evidence record has the count slip (F-03) and leaves a dead method (W-4). |

No release blocker was found in shipped behaviour. The only findings that must be closed
before a milestone gate are F-01 (audit trail) and F-05 (plan text).

---

## Per-task findings

Severity: `critical` / `major` / `minor` / `advisory`. Every task file carries
`status: pending` and `validate_gate: pending` by design (plan 87 D15); that is not a defect.

| Task | Commit | Verdict | Evidence (file+symbol / command) | Findings |
| --- | --- | --- | --- | --- |
| 259 | `0f2529f1` | delivered | `CSVLoader.load` docstring now typed (`loader.py:348-357`); no behaviour edit; 259's container gates inside E13/E14 | — |
| 260 | `329d2ef1` | delivered | `_handle_value_error` (`upload.py:77-99`) generic-only; route proof `tests/test_upload_api.py::TestUploadCSV::test_upload_wrong_mime`; `except AppException` order intact | — |
| 261 | `fe903321` | delivered | `-k yoy` 18 passed incl. the DB case (`test_yoy_config_stores_and_runs`) | — |
| 262 | `df1dcb35` | delivered | preflight before writes; `_empty_selection_detail` still called (`data_worker.py:1553`); `test_namespaced_grouping_and_option_extraction` in E12 | — |
| 263 | `e6251ed0` | delivered | `test_filter_values_consistency.py` 39 passed (E12); unconditional clear at `data_worker.py:1387-1390` docstring | — |
| 264 | `7e2f17fd` | delivered | `find_measure_key_mismatches` (`manager.py:608`); `test_overwrite_never_probes_the_stored_measures`; APPEND/OVERWRITE suites in E12 | — |
| 265 | `4257ab2c` | delivered | DP-205 renderer; `int/float` + boundary tests (3 passed targeted, 70 in module); rebuild `test_overwrite_rebuild_from_mixed_spellings_matches_a_clean_upload` | — |
| 267 | `6bf6d4d3` | delivered | `legacy_job_id`/`inspect_legacy_delivery`; `test_task_queue.py` 68 passed (E13) | — |
| 268 | `6537bb06` | delivered | rowcount-1 compensation (`update_status_if_current`); `test_upload_submission_failure_is_rfc7807` (`test_upload_api.py:687`) | — |
| 269 | `e44b251c` | delivered | conditional claim; `test_a_lost_claim_mutates_nothing_and_unlinks_no_file` (`test_legacy_delivery_claim.py:261`) | — |
| 270 | `0f078bfa` | delivered | unsafe arm `test_a_row_without_a_dashboard_is_unsafe_and_never_settled`; settlement 18 + health 34 reproduce | — |
| 271 | `102ce339` | delivered | lifecycle receipt: gate 1 = 149, gate 2 = 41, run tokens and image recorded; my E13/E11 reproduce the counts | — |
| 272 | `4f196055` | delivered | `test_documented_processing_examples.py` 2 passed (E9) | — |
| 273 | `bd59cb9a` | delivered | both routes declare storage `503` (`upload.py:435`, `ingestion_batches.py:205`); vocabulary guard 10 passed (E14); contracts clean (E3) | — |
| 274 | `92747c23` | delivered | `.env.example:34-36`; `staging_capacity` 24 passed (E6); catalog fresh (E2) | — |
| 275 | `46e4b4e0` | delivered | capacity/ENOSPC contracts in `test_upload_api.py` (40 passed) + `test_streaming_size_limit.py` (5 passed) | — |
| 276 | `3401ce25` | delivered | `LOCATOR_STRIPE_COUNT = 64`, `locator_stripe()` (`batch_staging.py:21-55`); batch suites in E14 | — |
| 277 | `a95561ef` | delivered | mutex-lifetime + lost-retirement assertions in `test_batch_namespace_cleanup.py` (7 passed, E11) | — |
| 278 | `1d35e433` | delivered | `_Budget` untouched; managed/worker capacity suites in E14 | — |
| 281 | `beafe50a` | delivered | `locks_{reclaimed,busy,unsafe}_count` on `ReconcilerStatus` (`reconciler_lease.py:223-225`), separate from sweep counters; health 34 passed | — |
| 284 | `4d107446` | delivered | runbook `file-cleanup.md:145`; five-document rule set cross-checked; SPEC 3.54 provenance fixed, 3.45 untouched | — |
| 285 | `14198d55` | delivered | `Get-WorktreeContainedSourceTree` tree containment; inverted negative + genuine `git commit-tree` positive; 32 passed (E6); `--no-squash` supported by `wt v0.83.0` | A-4 |
| 294 | `8721aac3` | delivered | `Settings.validate_guarded_data_volume_reserve` (`config.py:2503-2514`); ERR_4 + ERR_5 | — |
| 295 | `b1f55754` | delivered | `MultipartSpoolSlotRoute` acquires before `request.form()`; 8 spool tests (E11); the `spool` selection is part of the 59 passed in E8 | **F-02**, A-1 |
| 297 | `a01a7615` | delivered | `measure_keys.py`; CAS declared once and read by both writers; `GraphRead.model_validate`; DP-205 untouched | **F-01** |
| 300 | `e93d58e4` | delivered | plan 07 + `client-error-reporting.md` aligned; real Trivy 0.77.0 fixture; registration narrowed to 200-only; 25 + 10 passed | **F-03**, A-2 |
| 301 | `09845595` | delivered | 2-line move of `headerExtra` before the filter grid; `compareDocumentPosition` assertion at 1024/1366; E15 107 passed | A-3 |
| 303 | `dc285ec3` | delivered | `.ai/research/303-theiss-partial-metric-coverage.md` §8 `no-go`; 304/305 absent from `todo/`; withdrawal recorded in plan 87 §9 + `7638058e` | — |
| 307 | `3c01f161` | delivered | report with §0 verdict `go-with-changes`, layer inventory, candidate + timings, scale caveat | — |
| 311 | `1c1a15b6` | delivered | report reproduces the palette-E slot 8 collision; P14 (`42e15e91`) records the ruling; 302 now implements it | — |
| 312 | `b97c55eb` | delivered | report §4 state/request matrix; in-move rewrite of the `no-go` verdict line | **F-01** (minor) |
| 313 | `3ffa6615` | delivered | report with fixed 1838/390 surfaces, realised-stride inequality, 316 replay contract; additive `amendments:` | **F-01** (minor) |

---

## Approved Findings

### F-01 — Task-file move integrity is not enforced, and was broken three ways
**Type:** `SPEC-DEVIATION` (plan 87 D7 / DoD 4) · **Severity:** major (297), minor (312, 313)

* **297 (major).** `.ai/tasks/done/297-converge-ingestion-write-path-mechanisms_DONE.yaml`.
  Committed blob at `a01a7615` is `4a63edd5`; at `HEAD` it is `5c66d76e`.
  `git diff bdd65397^1 bdd65397 -- <path>` shows a 2-line `out_of_scope` rewrite replacing
  "The dimension identity rule itself (Q2-02) is task 291." with the 265/P11-sub-v2 wording.
  `bdd65397^2` does not contain the path, so the new blob is in **neither parent** — the edit
  was authored inside the merge commit, not by 297's task commit. The wording is required by
  D20 and the delivered text is correct, but `check_task_move.py verify` now fails at `HEAD`
  with "The committed task differs from the verified working file", so the batch's own DoD 4
  evidence cannot be reproduced.
* **312 (minor).** Move commit `b97c55eb` is `R095`: the `research_gate.verdicts.no-go`
  sentence was **replaced** in place of an `amendments:` record, destroying the original text.
* **313 (minor).** Move commit `3ffa6615` is `R055`: an attributed `amendments:` block was
  appended. This is the sanctioned amendment shape, but it landed with the move rather than
  before dispatch.

### F-02 — Stale parser-slot comment contradicts 295's enforcement
**Type:** `DOC-UPDATE` (also fails 295 AC5 "no comment still says the enforcement is future work") · **Severity:** minor
`src/mkobi/config.py:998-1000` (`DEFAULT_MULTIPART_PARSER_SLOTS`): "Plan 07 owns the
route-level guard that enforces this count; this setting only states the size." Since 295 the
setting sizes and enforces the limiter; the field-level comment at `:1105-1111` was corrected
but this constant was not, contradicting the 295 commit body ("config.py loses the stale
comment").

### F-03 — 300's evidence record misstates the committed Trivy capture
**Type:** `DOC-UPDATE` (commit message accuracy) · **Severity:** minor
`tests/fixtures/dependency_scan/uv-lock-trivy-0.77.0.json` contains 10 vulnerability records
(3 HIGH / 6 MEDIUM / 1 LOW) across 10 packages; the `e93d58e4` body says "9 vulnerability
records: 3 HIGH, 5 MEDIUM, 1 LOW". The fixture itself is a genuine `Trivy 0.77.0` capture and
no test hardcodes the MEDIUM count (`tests/test_dependency_scan.py` 10 passed).

### F-04 — Admitted-duration truncation makes a batch gate flaky
**Type:** `BEST-PRACTICE` (correctness + test reliability; pre-existing, outside the batch's task ownership) · **Severity:** major
`src/mkobi/services/ingestion_batch_service.py:773` — `timeout_seconds = int(deadline - now_mono)`,
where `effective_deadline` (`src/mkobi/core/task_queue.py:181-182`) returns `now_mono + d`.
Float addition followed by subtraction is not exactly `d`, so `int()` truncates an admitted
2400 s budget to 2399 s. It is the documented cause of the intermittent failure of
`tests/dashboard_packages/test_batch_recovery.py::test_delivery_uses_the_admitted_duration_not_live_settings[2400]`
(recorded, unfixed, in `0f2529f1`). Left unowned: no task or problem file references it
(`git grep` over `.ai/tasks`, `.ai/problems`). Owner should be the timing-code owner (task 221
lineage).

### F-05 — Plan 87 batch size and DoD disagree with the delivery
**Type:** `DOC-UPDATE` · **Severity:** minor
`.ai/plans/87-ingestion-closeout-and-residual-fixes.md` §1 lists `279` in the selected batch
and §8 DoD 1/4 state 27 moved task files. 26 moved; `279` remains in `todo/` (correctly, per
§2's hold behind `283`). §1/§8 need amendment so the close-out record matches reality.

---

## Rejected Findings

| Candidate | Verdict | Evidence |
| --- | --- | --- |
| "297 did not replace `_to_graph_read`" | **Rejected** | `data_worker.py:1358-1366` returns `GraphRead.model_validate(g)`; the name is a thin adapter. D4's stop-and-report condition was assessed: `graphs.config` is `JSONB nullable=False` (`db/models/graphs.py:64-66`) and `GraphService` already validates with the same call, so the rejected shape cannot be stored. |
| "The 291 revert left the tree diverging from DP-205" | **Rejected** | `render_dimension_scalar` matches D20 exactly; targeted DP-205 tests 3 passed, module 70 passed; order `a746a39d` → `4257ab2c` → `a01a7615`. |
| "`config-check --guarded` is red, so 294 AC4 is unmet" | **Rejected as a code defect** | Host exit 2 is libmagic unavailability on Windows (documented in 294). Reproduced in the pinned image: verdict `clean`, exit 0, both `refuse-zero-reserve` cases pass. |
| "`--no-squash` is an unsupported flag that breaks worktree-finish" | **Rejected** | `git-wt merge --help` (v0.83.0) documents `--no-squash`; it is redundant with `--no-commit` but valid. |
| "295's bound sits in the handlers, after parsing" | **Rejected** | `MultipartSpoolSlotRoute.get_route_handler` wraps the generated handler; both routes use `route_class_override`; 8 spool tests pass with the N+1 refusal and slot release. |
| "300 weakened `test_registration_flow`" | **Rejected** | The `(200, 404)` tuple became `200` + full empty-payload assertions — strictly stronger and contract-aligned (`processing-api.md:487`). |
| "A verify-and-finalize task silently re-implemented shipped code" | **Rejected** | Each of the 21 records "content present at `<commit>`; no code change"; the only production edits are the six planned tasks plus the D20 revert and the `loader.py` docstring 259 owns. |
| "`code:...` citations are dead SHAs (R2)" | **Rejected** | All commit citations are ancestors; the four plan-86 ledger SHAs are explicitly disclaimed in 271/284, `47a93788` in 278; remaining tokens are run ids, blob hashes or the compose project id. |

## Merged Findings

* **F-01** merges the 297 / 312 / 313 task-file integrity defects under one root cause: the
  "move the file unchanged" invariant is only enforced by a script run at move time, not by
  the repository. A pre-commit or CI check on `done/` immutability would prevent all three.
* **F-02** and **F-05** are both "the record no longer matches the code" documentation drift;
  keep them separate because the owners differ (295 implementor vs plan author).

---

## Rollout Analysis

1. **Ordering was correct.** The dependency graph in plan 87 §2 holds in the commit order:
   `259` before `297`, `265` after the DP-205 revert and before `297`, `262` before `265`,
   `273` alone (generated OpenAPI), `274` before `294`/`295`. No cycle or hidden edge was
   observed in the commit sequence.
2. **297 lands last in the write-path lane**, as required; its tests re-run green after the
   later doc-only commits.
3. **`295` after `260`** holds (`329d2ef1` → `b1f55754`); the `except AppException` chain was
   not narrowed afterwards.
4. **Rollback feasibility.** Every change is code/docs; no DDL, no new persisted column, no
   new state. Reverting any single task commit is self-contained except `295` (new module +
   two route registrations + catalog) and `297` (module move), both of which revert cleanly
   as one unit.
5. **`304`/`305` withdrawal is justified** by `303`'s `no-go` (`.ai/research/303-...md` §8 and
   §8.1 R1–R3) and is recorded in plan 87 §9 + `7638058e`; no dependent task is orphaned
   (`302`, `306`, `308`, `312` now point at the withdrawal).
6. **Operational sequencing risk.** The batch close (`roadmap-render`) must happen after the
   concurrent task-306/308/310 work is committed or shelved; otherwise the rendered Now block
   will bake in in-flight task statuses. See W-5.

## Execution Validation

* Targets still exist at `HEAD`; no plan line number is used as an anchor in any evidence
  record (all citations are symbols, files or commit ids).
* The batch is not stale: every task file moved, every `files:` target symbol resolves at
  `HEAD` (`git grep` per symbol in the lane report).
* Execution readiness of the **remaining** tasks is unaffected: `266` (data repair),
  `279` (no production consumer yet), `283` (blocked on X-7), `280`/`282` (blocked) keep their
  prerequisites. Nothing in this batch weakens them.
* No milestone status was written; `validate_gate: pending` preserved, as a validator gate
  expects.

---

## Warnings

* **W-1 — Review-integrity drift (must be recorded at close).** `HEAD` advanced from
  `4d107446` to `9e556395` (task 302) during the review and nine task-306 files were modified
  on disk. All Python/DB evidence was re-checked for relevance: `9e556395` touches only the
  302 task move and three chart files, none in this closed set. The first 301 frontend gate
  (221 passed) executed the 306 WIP and is discarded; the clean subset was re-run (107
  passed).
* **W-2 — Flaky gate (F-04).** `test_delivery_uses_the_admitted_duration_not_live_settings[2400]`
  can fail on timing alone. Any future "green suite" claim that includes it is unreliable
  until the truncation is fixed.
* **W-3 — Unauthenticated slot exhaustion (A-1).** The parser-slot limiter is acquired before
  authorization, per process. On the shipped single-worker topology this is correct, but a
  client that opens `spool_parser_slots` multipart bodies without credentials denies uploads
  for the whole process. Documented consequence, not a defect — but it belongs in the
  deployment guide's availability notes.
* **W-4 — Dead production surface (A-2).** Removing the only tests for
  `LayoutService.get_dashboard_id_for_layout` leaves an unexercised method in the service and
  two interfaces. Either it is a supported internal API (then it needs a caller or a
  contract test) or it is dead (then it should be removed under the repository's dead-code
  policy). This is an orphan-audit candidate, not a 300 regression.
* **W-5 — Stale Now block (batch-close item).** `roadmap-check` exits 1 with the exact text in
  the lane report: found `10 | 263 - ...`, expected `1 | 266 - Inventory and repair legacy
  numeric-dimension data`. Stable at both revisions. `roadmap-render` is the fix; it must run
  after the worktree quiesces (W-1) and must not be used to touch `.ai/roadmap.yaml` status.
* **W-6 — 34 accepted `done-status` WARNs** are the deliberate D15 state; a repository check
  that treats them as failures would be wrong. Do not normalize them at close.

## Required Fixes

1. **F-01 — restore the audit trail for 297 and record the 312/313 amendments.**
   Preferred: re-record 297's move as a new digest+commit pair (or add a one-line waiver to
   plan 87 §8 stating that the D20-mandated wording was applied by merge `bdd65397` and why
   the verifier now fails). For 312, re-add the replaced `no-go` sentence as an
   `amendments:` entry so the original task text is recoverable. Do not rewrite history.
2. **F-02 — fix `src/mkobi/config.py:998-1000`** so the constant comment says the guard is
   enforced by `api/multipart_spool_slots.py` (sized from this default) and drop "this setting
   only states the size".
3. **F-03 — correct the `e93d58e4` record** (or add an erratum) to 10 records / 6 MEDIUM.
4. **F-04 — open a task** for the `int(deadline - now_mono)` truncation and the flaky
   assertion it causes; owner is the timing-code lineage (`221`). Do not fold it into 266/279.
5. **F-05 — amend plan 87 §1/§8** to 26 moved and an explicit `279` hold, or state that the
   batch's 27th slot is deferred to the `283` unblock.
6. **W-5 — run `.\Makefile.ps1 roadmap-render`** as the batch-close item, after W-1 quiesces,
   then re-run `roadmap-check` to confirm exit 0 (WARNs only).

## Advisory Recommendations

* **A-1** — Add an availability note to `docs/06-backend/configuration.md` and
  `docs/10-deployment/deployment.md`: the parser-slot bound is process-wide and taken before
  authentication, so unauthenticated concurrency can exhaust it; scaling the app with
  `--workers > 1` multiplies the per-process bound while the tmpfs stays per container.
* **A-2** — Resolve `LayoutService.get_dashboard_id_for_layout` (see W-4) in the orphan audit;
  the `300` deletion is the trigger, not the cause.
* **A-3** — 301's width parametrization mocks `matchMedia` to `false` for both widths and only
  changes `innerWidth`; the component changes CSS only, so the second width adds no assertion
  power. Keep the DOM-order test and drop the width axis, or make the mock responsive to the
  width so the parametrization is meaningful.
* **A-4** — `285`'s task card has an empty `files:` list while the change spans `Makefile.ps1`,
  `tests/test_makefile_worktree_isolation.py` and the guide. Under-specified task metadata;
  the change itself matches D9. Fill `files:` for future verification tasks of this shape.
* **A-5** — Consider a CI check that `done/` task blobs are immutable after the move commit
  (or that `check_task_move.py verify` runs on the merge that closes a batch). This is the
  structural fix for F-01 and costs one script invocation.

---

## Checks not run

| Check | Why |
| --- | --- |
| `.\Makefile.ps1 check` (ruff + mypy + full pytest) | Not a per-task gate; behaviour gates were re-run instead. |
| `mypy` / `ruff` on 294/295/297 paths | Recorded verbatim in each commit body; not re-executed. |
| `fe-lint` and `npm --prefix frontend run build` for 301 | Pinned in the 301 commit; tests re-run instead. |
| Research gates for 303/307/311/312/313 (`test-select tests/dashboard_packages/test_theiss_preprocessing.py tests/dashboard_packages/test_dashboard_query_coverage.py`, `fe-test-fast managedChartConversion...`) | The deliverables are reports; each report file, verdict line and evidence reference was verified, not re-executed. |
| `.\Makefile.ps1 migration-check` | No DDL or migration in the batch (plan 87 constraint). |
| 301 `ManagedDashboardView.test.tsx` | Modified on disk by task 306 during the review; cannot be revision-pinned without a Git mutation. |
| Manual disposable-repo reproduction of 285 | The suite already builds real repositories in `tmp_path` and covers both the refusal and the genuine squash case. |

## Environment notes captured

* `config-check --guarded` host = exit 2 (`libmagic`); pinned image = clean exit 0.
* `test_config.py` skip: `test_rejects_symlink_to_unowned...` (`WinError 1314`, symlink
  privilege) — environmental, pre-existing.
* `test_batch_recovery.py` emits three `StarletteDeprecationWarning` lines for
  `HTTP_422_UNPROCESSABLE_ENTITY` in `test_registration_flow.py` / `test_layouts.py` — not a
  batch regression.
* `tests/test_data_transformations.py -k yoy` requires `TEST_DB_HOST_PORT=22733`; without it
  the DB case errors with `WinError 1225`. Recorded because it is easy to misread as a defect.

---

Signed: Validator (DeepSeek V4.1 Flash), 2026-12-09, revision 4d107446 (re-verified at
9e556395; no closed-set file differs); evidence: `.ai/tmp/validate-impl/ingestion-batch/report.md`
(commands E1–E16, counts, commit/blob proofs), `.ai/tmp/validate-impl/ingestion-batch/commit-files.txt`,
`criteria.txt`, `verify_moves.ps1`, `check_cited.ps1`, `check_cited_ctx.ps1`.
