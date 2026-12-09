# 87 — Ingestion close-out and residual fixes

## Header

| Field | Value |
| --- | --- |
| Plan | 87 (next free number; `.ai/plans/` holds 85 and the two `86-*` plans) |
| Worktree / revision | `C:\py_dev\mkobi\.worktrees\playful-cabin` · plan authored at `3b0a6928`, wave-2 audits taken at `3401ce25` · tree carries three edits at plan time: `loader.py` belongs to the running 259 implementor, and the two generated config docs are stat-dirty but byte-identical — see D14 and Constraints |
| Milestone PA-ING-05 | *Ingestion correctness and typed boundaries* · `track: pa-ing` · `review_by: 2026-12-22` |
| Milestone PA-ING-06 | *Ingestion capacity, locks and residence* · `track: pa-ing` · `review_by: 2026-12-22` |
| Unmilestoned work | 285 and 300 carry no `roadmap_milestone` by their own terms; they are delivered standalone |
| Theiss wave | tasks 301–316 carry no `roadmap_milestone`; their dispatch plan is §9 |
| Inputs (read, not restated) | `.ai/tmp/audit-{259,260,261,272,273,274,276,285,291,297,300,253}.md`, `.ai/tmp/audit-batch-deepseek-29.md`; `.ai/tasks/todo/<id>-*.yaml`; `.ai/plans/86-ingestion-artifacts-execution-plan.md` |
| Authoring contract | [development-process.md › Plan authoring](../../docs/00-overview/development-process.md#plan-authoring) |

This plan carries no task or milestone status. Milestone lifecycle lives only in `.ai/roadmap.yaml`; task state only in the task files.

## 1. Selected batch (27 selected; 26 delivered)

`259, 261, 272, 273, 274, 276, 285, 297, 300, 260, 262, 275, 277, 294, 295, 263, 264, 265, 267, 268, 269, 270, 271, 279, 281, 278, 284`

21 are **verify-and-finalize** (content already at HEAD per the plan-86 block ledger); 6 carry real work (`260, 285, 294, 295, 297, 300`). 265 is now in the batch as the task that matches the surviving DP-205 rule (D20); 291 is withdrawn and moves to the exclusions table. **26 tasks are delivered and moved; `279` is now closed by verification** — plan 88 D6 verified it at `3021c96b` against the helper shipped at `ed58b13b` with no source change, so the deferred-27th-slot placement no longer applies. The authoritative direction is `283` `depends_on` `279`, not the reverse.

### Exclusions and reasons

| Task(s) | Reason |
| --- | --- |
| 253 | Operator-gated verification: its acceptance needs OpenCode Desktop UI interaction an agent session cannot drive. Its recorded evidence index (`.ai/tmp/253-env/...`) is gitignored and gone, and its verdict is 283 commits behind HEAD. Needs an operator session, not an implementor. |
| 291 | Withdrawn by maintainer ruling (2026-12-08): register row **P11-sub** is repudiated, so 291's text is no longer authoritative and its commit `bd4abf60` is being reverted. Do not dispatch, plan or implement it against its current text. |
| 252, 280, 282, 283 | `status: blocked` at HEAD (280/283 on plan 09 harness ownership `X-7`; 282 on 280 plus external release inputs; 252 on 210/registry). Not dispatchable. |
| 210, 216, 286, 287, 288, 289, 290, 292, 293, 296, 298, 299 | `executor` is not DeepSeek V4.1 Flash (Codex / operator+agent / data owner / Tech lead / docs-specialist / other implementers). Outside this batch's executor scope. 293 in particular is the Tech-lead-owned bookkeeping reconciliation and is not replaced here. |

> **Amendment — the `252, 280, 282, 283` row's "not dispatchable" reading is superseded (Tech Lead, 2026-12-09; plan [91 — ingestion queue reconciliation](./91-ingestion-queue-reconciliation.md), D5).** The row above is kept as the record it was. `280` and `283` are delivered by [plan 90](./90-residence-sweep-and-config-alignment.md) — `283` at `9711de34` + `e448766a` (moved at `02164ca4`) and `280` at `dd0d87f1` (moved at `489668f5`) — and both sit in `.ai/tasks/done/` with `blocked_by: []`. The plan 09 harness-ownership `X-7` discharge that unblocked them is recorded at the `X-7` row of [the decision register](../00-overview/decision-register.md). `282` is the only open ingestion gate, blocked on the live constrained-volume production-shape stack and the plan 11 `PERF-208`/`PERF-209` measurement with the `X-8` reserve value it derives; `252` remains maintainer-blocked on its release deployment model and its `210` edge. No task status changes by this note, and nothing in this batch's history is rewritten.

## 2. Dependency tiers and dispatch order

Declared edges verified with no cycle and no missing prerequisite (batch audit §1). The order below is the dispatch order; a task never starts before an earlier order that its `depends_on` names.

```
T0 259,261,272,273,274,276,285,297*,300
T1 260,262,275,277,294,295
T2 263,265,267,278   T3 264,268,281      T4 269
T5 270             T6 271,279           T7 284
```

\* 297 declares no dependency but is **serialized last** in the write-path lane: it edits `data_worker.py`, `manager.py` and `aggregation_service.py`, which 259–264 and 265 also touch.

Dispatch order: `259, 261, 272, 273, 274, 285, 300, 276, 260, 294, 295, 275, 277, 262, 265, 263, 267, 278, 264, 268, 281, 269, 270, 271, 279, 284, 297`.

Forced serializations inside a tier: `273` lands alone (generated OpenAPI + client); `262` before `265` (its declared dependency); `265` before `297`; `259` before `297`; `285` is the only writer of `Makefile.ps1` and `tests/test_makefile_worktree_isolation.py` in this batch; `274` before `294`/`295`. `279` is no longer held behind `283` (plan 88 D6 verified it at `3021c96b` against the helper shipped at `ed58b13b`, with `C tests/test_file_utils.py tests/test_upload_api.py tests/test_file_cleanup.py` as its gate and no source change): it is closed, and the authoritative direction is `283` `depends_on` `279`. Its declared `depends_on: ['270']` remains a B07 lane artifact over disjoint files.

## 3. Task classification

| Order | Task | Tier | Kind | Complexity | Risk |
| --- | --- | --- | --- | --- | --- |
| 1 | 259 | T0 | verify-and-finalize | low | low |
| 2 | 261 | T0 | verify-and-finalize | trivial | low |
| 3 | 272 | T0 | verify-and-finalize | low | low |
| 4 | 273 | T0 | verify-and-finalize | low | medium |
| 5 | 274 | T0 | verify-and-finalize (+ D2 gaps) | medium | high |
| 6 | 285 | T0 | implementation | medium | medium |
| 7 | 300 | T0 | implementation | low | medium |
| 8 | 276 | T0 | verify-and-finalize | medium | high |
| 9 | 260 | T1 | small implementation | small | low |
| 10 | 294 | T1 | implementation | medium | medium |
| 11 | 295 | T1 | implementation | medium | high |
| 12 | 275 | T1 | verify-and-finalize | medium | medium |
| 13 | 277 | T1 | verify-and-finalize | medium | high |
| 14 | 262 | T1 | verify-and-finalize | medium | high |
| 15 | 265 | T2 | verify-and-finalize | low | low |
| 16 | 263 | T2 | verify-and-finalize | medium | medium |
| 17 | 267 | T2 | verify-and-finalize | medium | high |
| 18 | 278 | T2 | verify-and-finalize | medium | high |
| 19 | 264 | T3 | verify-and-finalize | medium | high |
| 20 | 268 | T3 | verify-and-finalize | medium | high |
| 21 | 281 | T3 | verify-and-finalize | low | low |
| 22 | 269 | T4 | verify-and-finalize | medium | high |
| 23 | 270 | T5 | verify-and-finalize | medium | very high |
| 24 | 271 | T6 | verify-and-finalize | medium | medium |
| 25 | 279 | T6 | verify-and-finalize | medium | high |
| 26 | 284 | T7 | verify-and-finalize | low | low |
| 27 | 297 | T0 (serialized last) | implementation | high | high |

## 4. Fixed decisions

**D1 — Verify-and-finalize, not re-implement.** For the 21 shipped tasks the implementor re-runs the task's named gates at the current revision, records revision + commands + exit status, changes code only for a mismatch the task itself owns (e.g. 259's stale `CSVLoader.load` `Raises:` docstring, 274's two gaps under D2), and moves the original task file unchanged to `done/<stem>_DONE.yaml`. No rewriting shipped code to look busy; no test re-derivation where the suite already pins the new rule.

**D2 — 274 closes exactly two gaps.** (a) Add the commented optional `UPLOAD__DATA_VOLUME_RESERVE_BYTES` entry to `.env.example`. (b) In `UploadSettings.data_volume_reserve_bytes` `valid_range` (and the regenerated catalog plus the two generated doc blocks) state: plan 06 requires a positive reserve in a deployed tier; `0` is a non-guarded-tier-only escape; the guarded-tier refusal is owned by **294**, not by this field's constraints. The shipped field name `data_volume_reserve_bytes` is kept (the task's `min_free_bytes` wording is historical) and `ge=0` stays.

**D4 — 297 ownership.** `resolve_metric_agg` (public name) and `build_measure_key(metric, aggregation)` move into a new small module `src/mkobi/models/measure_keys.py` in the vocabulary layer (imports `AggregationFunctionEnum` and `AppException`); the aggregation service and the worker both import them; `_resolve_metric_agg` and the cross-boundary private import disappear; the private-alias filter stays inside the builder. The deliberate compare-and-set `QUEUED -> FAILED` edge is declared exactly once beside the closed transition map and both writers reference it, with CAS semantics and the rowcount-1 guard unchanged. `_to_graph_read` is replaced by the model's declared attribute loading **only after proving** `GraphRead.model_validate(graph_orm)` accepts every stored config shape (seeded dev data writes `config={"x":…,"color":…,"metrics":[…]}`); if any shape is rejected, stop and report — do not force it. 297 must not change dimension identity: its gate proves the existing DP-205 suite stays green, including `test_int_and_float_dimension_values_share_one_identity`. 297 is the next write-path task after the `bd4abf60` revert.

**D5 — 300.** (a) D4-01 option two: keep both admission arms as shipped; the false criterion in plan 07 is corrected under D12, and the middleware-ordering paragraph of `docs/08-security/client-error-reporting.md` is tightened to "before and during parsing". (b) E1-07: delete the mock-only test after confirming no API caller. (c) E1-08 follows D13. (d) E1-09 follows D11.

**D6 — Environment.** Use the running `mkobi-test` stack for this worktree (test-db **22733**, test-redis **22734**); start it with `.\Makefile.ps1 test-up` only if `docker ps` shows no containers for this worktree's test project, because a healthy stack is not restarted. `conftest.py` defaults host DB runs to **15434**, so export `$env:TEST_DB_HOST_PORT='22733'` for hand-typed DB runs; run libmagic-blocked modules through `.\Makefile.ps1 test-select <paths> -q`. Record the exact commands in the evidence.

**D7 — One task per commit.** Subject names the task id and its milestone id; body states the decision or the rejected alternative where the change encodes one. Stage only explicit paths; the only Git mutation is the task move plus the task's own files. Never `git add -A`; never rewrite history. The implementor moves the task file unchanged (the `status` field is not rewritten); acceptance is not the implementor's action.

**D8 — Milestone state.** `status` is never written by anyone in this batch except a validator/maintainer at a gate, and only in `.ai/roadmap.yaml`.

**D9 — 285 content proof (chosen and justified).** Replace the `target_before != target_after` heuristic with **tree containment in the recorded target's history**: when ancestry fails, compute `git rev-parse <recorded source_tip>^{tree}` and accept only if that tree id appears in `git log --format=%T <recorded target_after>`; otherwise refuse and preserve the branch. Rationale: it compares exact objects (no patch heuristics), needs no merge base, and stays conservative. Rejected: `git cherry`/patch-id (a multi-commit squash yields one new patch identity, so every source commit looks missing → false negatives, and the check would need the same base), and `git range-diff` (a display tool requiring a base). Failure modes and handling: target advanced after the squash → the squashed commit is still an ancestor, so containment holds; squash tree differs because the target had advanced before squash → containment fails and purge **refuses** (safe; the operator integrates by merge so the ancestry path applies); source tip object gone → refuse. **Schema decision:** the evidence record keeps its current fields (`branch, source_tip, target, target_before, target_after, recorded_at`) — no `merge_base`/tree field is added, so `Invoke-WorktreeFinish` is untouched and task 286's acceptance run observes the same schema. Fixtures: invert `test_worktree_purge_force_deletes_with_squash_evidence` (its `_commit_on` target has a base-identical tree — the negative case) so it expects refusal and branch preservation, and add a genuine content-matching squash fixture (`git commit-tree <source tip tree>`) that still purges with the printed justification.

**D11 — 300/E1-09 is not blocked.** The published contract exists: `docs/03-processing/processing-api.md` documents `200 OK` for `/api/v1/data/aggregated`; the 404 arm belongs to a missing dashboard or graph, not to "no data yet". Narrow the `tests/test_registration_flow.py` assertion to that documented 200-with-empty-data contract after confirming the route returns it; if the live route disagrees, stop and report the contract mismatch instead of loosening the assertion.

**D12 — 300 owns the plan-07 correction.** The false D4-01 criterion sentence in `.ai/plans/postaudit/http-boundaries/07-external-boundary-remediation-plan.md` is already corrected in this authoring pass with an attributed note: the declared-size arm is refused before parsing, while the streamed arm enters the route and aborts mid-read (`RequestBodyAdmissionMiddleware`; `tests/test_request_body_admission.py`). The 300 implementor commits that plan file together with its test changes; no other plan prose changes.

**D13 — 300/E1-08 attempts the real image.** `docker pull ghcr.io/aquasecurity/trivy:0.77.0` and capture a minimal real report for the fixture. If the pull fails, record E1-08 blocked with the exact error. Never hand-author the fixture.

**D14 — dirty-tree ownership.** `src/mkobi/data/loaders/loader.py` is the running 259 implementor's change and is adopted under 259. The two generated config docs are stat-dirty but byte-identical (`git diff` empty) and must never be staged. `git update-index --refresh` is allowed as housekeeping and is recorded.

**D15 — `done/` status.** Moved task files keep their existing `status` field; the resulting `roadmap-check` WARNs are accepted (exit 0). Only a validator or the maintainer sets `status: done` at an acceptance gate. Do not normalize.

**D16 — 260 is a small implementation.** Criterion 5 is live: `_handle_value_error`'s typed arms are unreachable because `except AppException` precedes `except ValueError` in `upload_file_endpoint` and `AppException` is not a `ValueError` (`issubclass` probe false). Remove the dead typed arms and restate the docstring: an `AppException` never reaches this helper — the route re-raises it with its own code, detail and headers; the helper classifies only code-less exceptions into the generic `VALIDATION_ERROR`. Reject routing `AppException` through the helper: it would replace `detail` with the error title and drop `Retry-After`, regressing the 273/275 surface. Re-derive the direct-call tests into a route-level proof; do not delete them. Record that the batch ledger's B01 acceptance (`audit-batch-deepseek-29.md`) was over-broad — "type-first mapping present" was never a reachability proof.

**D17 — 262 stays verify-and-finalize.** No code change. Record for the gate: the current target is `tests/dashboard_packages/test_package_data_boundaries.py::test_namespaced_grouping_and_option_extraction` (any older name in the task text is stale), and the plan-86 preflight wording `canonical_fields.get(...)` was superseded by `resolve_effective_filters` (`c1e889ff`), so the gate must not chase a symbol the tree no longer has.

**D18 — 294 is a real implementation, including its evidence tool.** A `Settings`-level guarded-tier validator beside `validate_production_credentials`: production and staging refuse `upload.data_volume_reserve_bytes <= 0` with an English message naming `UPLOAD__DATA_VOLUME_RESERVE_BYTES`, the plan-06 positive-reserve rule and the `ENV=test` harness escape; `valid_range` becomes tier-dependent. AC4 cannot be produced today: `.ai/tools/verify_deployment_config.py` is red for an unrelated reason (its synthetic `guarded-verify@mkobi.invalid` identity is rejected by `EmailStr`) and cannot inject `UPLOAD__DATA_VOLUME_RESERVE_BYTES`. Add that tool, its tests and the affected deployment docs to 294's scope; fix the synthetic identity to a valid one and add a zero-reserve guarded case for production and staging. Churn to record: `tests/conftest.py` pins the reserve to `0`, so the guarded-tier acceptance tests in `tests/test_config.py` need a positive-reserve fixture, and the existing `-k "reserve or catalog or upload"` selection currently deselects them.

**D19 — 295 bounds at the route class, not the handlers.** FastAPI parses `request.form()` before the handler runs (`fastapi/routing.py`), so the bound lives on a route class (following the existing `AdmissionJsonGuardRoute` pattern) or in the admission middleware — never in the two handler bodies. One process-wide limiter is created by the app factory from `upload.spool_parser_slots` and reachable from both routes; acquire before the multipart body is read, release on every exit. An immediate refusal returns the already-published retryable upload-capacity problem (`UPLOAD_STORAGE_UNAVAILABLE` with `Retry-After`), never `ENOSPC` and never a 500. Goal 2 is stated honestly: this enforces the slot count, not a pre-parse byte ceiling (nginx 512m against the 256 MiB tmpfs). The new test is container-only (libmagic); `.ai/context/config-catalog.json` and the generated doc blocks join `files:` only if the setting metadata changes.

**D20 — Maintainer ruling: DP-205 canonicalisation is authoritative.** Register row **P11-sub is repudiated**; register row **D-05-E** is the surviving rule. `render_dimension_scalar` keeps the integral-float collapse and the zero rule exactly as shipped before `bd4abf60`: integer and integral-float inputs share the stored spelling `"1"` for upserts, filters and charts; literal text spellings (`"1.0"`, `"001"`, `"1e3"`) stay distinct; the `2**53` boundary (`INTEGER_EXACT_LIMIT`) stays as shipped. Writer, reader and chart paths all use that one renderer; there is no SQL change. Task 266, which held the legacy numeric duplicates and guarded rebuilds from authoritative source data, was cancelled by the maintainer on 2026-12-09 as not applicable: there are no legacy or production dashboards, and DP-205 was never observed on stored data. 291 is withdrawn and its commit `bd4abf60` is being reverted; this decision withdraws D3 and D10. `P11-sub-v2` is the superseding register row naming P11-sub as replaced and D-05-E as the surviving rule; D-05-Q records the 266 cancellation.

## 5. Constraints

- Code changes only inside each task's `files:`; `297` lands last in the write-path lane and, per D4, must not change dimension identity. Do not edit `aggregate_for_dashboard` while 297 lands.
- 260 lands before 295 (order 9 vs 11): the limiter rebases on the cleaned `except` chain, and no later edit may narrow or reorder `except AppException` (D16).
- Generated artifacts are regenerated, never hand-edited: `.ai/context/config-catalog.json`, `.ai/context/openapi.json`, `frontend/src/shared/api/generated/api.ts`, the two generated config doc blocks. 273 lands alone.
- No DDL, no new persisted column, no new state or lock, and no widened write mechanism. SPEC 3.45 stays untouched.
- 291 is not dispatched and its `bd4abf60` revert precedes 297 (D20); 265 is the task that matches the surviving DP-205 rule. Do not edit `dimension_identity.py`, `manager.py`'s canonicalisation or `aggregated_data_repo.py` for another task.
- Lane rules: host-safe modules run with `uv run --no-sync pytest`; DB-backed host modules need the running test stack plus `TEST_DB_HOST_PORT=22733`; anything whose import graph reaches `services/file_processing.py` runs via `test-select` (libmagic absent on the host). The dev stack `mkobi` belongs to another checkout — never stop, rebuild or reuse it.
- Worktree cleanliness (D14): `src/mkobi/data/loaders/loader.py` is the running 259 implementor's change and is adopted under 259; the two generated config docs are stat-dirty but byte-identical (`git diff` empty) and must never be staged; `git update-index --refresh` is allowed housekeeping and is recorded.
- Moved files keep their existing task `status` field (D15); the resulting `roadmap-check` WARN lines are accepted (exit 0); only a validator or the maintainer sets `status: done` at an acceptance gate; no one normalizes.

## 6. Per-task verification and required evidence

Lanes: **H** = `uv run --no-sync pytest <paths> -q` · **D** = the running test stack with `$env:TEST_DB_HOST_PORT='22733'`, then H · **C** = `.\Makefile.ps1 test-select <paths> -q` · **F** = `npm --prefix frontend run check` · **M** = `uv run --no-sync mypy <paths>` · **R** = `.\Makefile.ps1 roadmap-check`.

| Task | Verification commands | Required evidence |
| --- | --- | --- |
| 259 | C `tests/test_upload_error_classification.py tests/test_data_worker.py tests/dashboard_packages/test_batch_api.py`; H `tests/test_processing_config_boundary.py tests/test_data_transformations.py::TestApplyFilters` | revision; both lanes green; `CSVLoader.load` docstring no longer names `ValueError`; no behaviour edit |
| 260 | C `tests/test_upload_error_classification.py tests/test_upload_api.py`; D `tests/test_processing_logs.py` | typed arms removed and the docstring restated; route-level proof that one failure class reaches one code with its `detail` and `Retry-After` intact; direct-call tests re-derived, not deleted; the rejected alternative recorded (D16) |
| 261 | H `tests/test_data_transformations.py -k yoy` (one DB case via D) | 17+ pass; `test_two_aggregates_yield_per_entity_change_with_inferred_keys` and the group-less case named; `ae127677` recorded as the ancestor that shipped it |
| 262 | C `tests/test_data_worker.py tests/dashboard_packages/test_batch_api.py`; D `tests/dashboard_packages/test_package_data_boundaries.py tests/test_filter_persistence.py tests/test_filter_values_consistency.py` | preflight raises before rows/options mutate in both modes; the `test_namespaced_grouping_and_option_extraction` target and the `resolve_effective_filters` supersession are recorded (D17); `_empty_selection_detail` still has a caller |
| 263 | D `tests/test_filter_values_consistency.py`; C `tests/test_data_worker.py` | identical option membership APPEND/OVERWRITE at/below/above cap; clear unconditional |
| 264 | C `tests/test_data_worker.py`; D `tests/test_filter_values_consistency.py` | APPEND refusal before mutation; OVERWRITE never runs the probe; mixed-rows case refused |
| 265 | D `tests/test_storage_manager.py`; D `tests/test_filter_values_consistency.py tests/test_aggregation_service.py`; D `tests/test_aggregated_read_path.py` | existing DP-205 suites green at revision with no code change: one renderer shared by writer and reader, integral float collapsing to `"1"`, `INTEGER_EXACT_LIMIT` at `2**53`, literal text spellings distinct (D20) |
| 267 | C `tests/test_task_queue.py tests/test_upload_api.py` | deterministic `legacy_job_id`; `inspect_legacy_delivery` present/absent/unavailable and absent-only defeat; `test_legacy_worker_jobs_keep_no_explicit_timeout` green; cite shipping content `29647822`, never the dead ledger SHAs |
| 268 | C `tests/test_legacy_delivery_acceptance.py tests/test_upload_api.py`; C `tests/test_processing_logs.py -k "status or transition"` | rowcount-1 compensation; timeout-after-accept retains row and file; real lock contention moves nothing; the no-orphan name is stale, the shipped case is `test_upload_submission_failure_is_rfc7807` |
| 269 | C `tests/test_legacy_delivery_claim.py tests/test_data_worker.py tests/test_file_cleanup.py` | claim accepts QUEUED and UPLOADED; lost claim returns before all four unlink sites; missing row never recreated; claim shipped in `39ee8ba9`, so isolate by test selection, not by commit |
| 270 | C `tests/test_legacy_delivery_settlement.py tests/test_health.py`; C `tests/test_data_worker.py -k "sweep or cleanup or loop or tick"`; C `tests/test_config.py -k legacy_delivery` | unset cohort: zero settlement and zero broker access; missing/terminal settled once with counters; surviving and unavailable arms leave the row; counters stay outside `last_swept_count`; the activation runbook is the recorded documentation gap |
| 271 | C `tests/dashboard_packages/test_batch_recovery.py` (PostgreSQL + real Redis/RQ) | end-to-end lifecycle receipt naming revision and fixture |
| 272 | H `tests/test_documented_processing_examples.py`; R | guard tests green; the dead `-k "processing"` selection is not used as a gate |
| 273 | H `tests/test_error_code_vocabulary_guards.py`; F; `.\Makefile.ps1 config-check --offline` | vocabulary guard green; committed OpenAPI and generated client agree; 503 + `Retry-After` on both routes |
| 274 | H `tests/test_staging_capacity.py`; H `tests/test_config.py -k "catalog or upload"`; `config-check --offline` | both D2 gaps landed; catalog + two doc blocks regenerated; no hand-edit |
| 275 | C `tests/test_upload_api.py tests/test_streaming_size_limit.py`; `config-check --offline` | declared-size and streamed refusal; `ENOSPC`→503; no partial; recovery after free space |
| 276 | H `tests/dashboard_packages/test_batch_staging.py tests/dashboard_packages/test_batch_namespace_cleanup.py`; C `tests/dashboard_packages/test_batch_recovery.py` | 64-stripe constants, close-before-release, non-blocking busy; Windows host subset green |
| 277 | H `tests/dashboard_packages/test_batch_staging.py tests/dashboard_packages/test_batch_namespace_cleanup.py`; C `tests/dashboard_packages/test_batch_recovery.py` | retirement after durable COMPLETED; bounded cursored pass; counters on `ReconcilerStatus`; foreign/stripe files untouched |
| 278 | C `tests/dashboard_packages/test_batch_capacity.py tests/dashboard_packages/test_batch_api.py tests/dashboard_packages/test_batch_preparation.py tests/dashboard_packages/test_batch_recovery.py`; C `tests/test_upload_api.py` | managed/worker reserve; partial removed on every failure; previous generation intact; cite `46b50cde`; `_Budget` is the untouched pre-existing bound and the shipped change is `_write_parts`; the post-rename artefact window is an acknowledged advisory |
| 279 | C `tests/test_file_utils.py tests/test_upload_api.py tests/test_file_cleanup.py` | UUID containment under `<temp_dir>/users`; non-creating resolver never creates; no `mkobi.config` module-scope import; verified closed at `3021c96b` against the helper shipped at `ed58b13b` (plan 88 D6), no source change; the flat sweep still does not reach `users/` until `283` lands, which is why `283` `depends_on` `279` |
| 281 | D `tests/test_health.py`; H doc-example checks | component set unchanged; free/required/reserve/refusal counters serialize |
| 284 | H doc-link/lint; R | SPEC version row added without touching 3.45; lifecycle doc agrees with shipped contract |
| 285 | H `tests/test_makefile_worktree_isolation.py -q` | inverted negative case refuses; genuine squash case purges; changed-tip/protected/missing-evidence cases unchanged; disposable-repo repro of the rewrite case |
| 294 | `.\Makefile.ps1 config-check --guarded`; `.\Makefile.ps1 config-check --offline`; H `tests/test_config.py -k "reserve or catalog or upload"` with the positive-reserve fixture, plus the `verify_deployment_config` suite | with `ENV` set to `production` or `staging`, a zero reserve is refused and the variable, the plan-06 rule and the harness escape are named; with `ENV=test` a zero reserve is still accepted; `--guarded` is green with a valid synthetic identity and the new zero-reserve case; `--offline` reports no catalog drift; docs + catalog fresh (D18) |
| 295 | C `tests/test_upload_spool_slots.py tests/test_upload_api.py tests/dashboard_packages/test_batch_api.py`; H `tests/test_config.py -k spool`; M `src/mkobi/app.py src/mkobi/api/routes` | N+1 concurrent admissions: the `(N+1)`th gets `UPLOAD_STORAGE_UNAVAILABLE` with `Retry-After` and leaves no staged file, and the limiter is released on every exit; the bound lives on the route class/middleware, not the handlers; the slot-count-only scope is stated in the docs and the Compose comment is corrected (D19) |
| 297 | C `tests/test_data_worker.py`; D `tests/test_storage_manager.py tests/test_aggregation_service.py tests/test_aggregated_read_path.py`; C `tests/dashboard_packages/test_batch_publication.py tests/dashboard_packages/test_batch_recovery.py`; M `src/mkobi` | one public builder; no cross-boundary private import; CAS edge declared once and referenced by both writers; `GraphRead.model_validate` proven on seeded shapes (else stopped and reported); behaviour suites unchanged; the DP-205 regression (`test_int_and_float_dimension_values_share_one_identity` and the `2**53` boundary) stays green, proving identity untouched (D4/D20) |
| 300 | H `tests/test_streaming_size_limit.py tests/test_layout_service.py tests/test_dependency_scan.py`; D `tests/test_request_body_admission.py tests/test_layouts.py tests/test_registration_flow.py` | plan-07 criterion (corrected under D12) + `client-error-reporting.md` match both arms; deleted mock-only test; real Trivy 0.77.0 capture or E1-08 blocked with the exact pull error (D13); registration narrowed to the documented 200-with-empty-data contract, or a reported contract mismatch (D11); one mutation per changed test |

## 7. Risks

| # | Risk | Mitigation |
| --- | --- | --- |
| R1 | Verify-and-finalize tasks get re-implemented, regressing accepted behaviour | D1 is binding: gates only, one owned mismatch at most |
| R2 | The ledger's commit SHAs are not ancestors of HEAD | Cite content at `3b0a6928`, never the dead SHAs; `git merge-base --is-ancestor` where a commit is claimed |
| R3 | 295's process-wide limiter leaks a slot on a failure path | Release on every exit including validation/capacity refusal; the N+1 test must fail if the limiter is removed |
| R4 | 285's content proof could delete unintegrated work | Tree containment is conservative; object-missing → refuse; recovery ref `refs/mkobi/integrated/<key>` retained |
| R5 | 300's Trivy capture cannot be obtained | Record E1-08 blocked with the exact pull error; never hand-author a fixture or weaken an assertion |
| R6 | `config-check --guarded` runs host Python and reports unavailable when the app cannot be imported (libmagic absent, or outside the repo venv) | Run it through the repo venv as the target does (`uv run --no-sync`); an import/availability failure is an environment error to record, never a pass |
| R7 | The adopted `loader.py` edit or a stat-dirty generated doc lands in the wrong commit | `loader.py` is staged only under 259 (D14); the byte-identical generated docs are never staged; explicit paths only |
| R8 | Moved `done/` files keep their existing task status field, adding roadmap WARN lines | Accepted by D15; warn-only, exit 0; normalization happens only at an acceptance gate |
| R9 | 260 removes the typed arms while 295 later edits the same route chain | 260 lands first (order 9 vs 11) and leaves the chain stable; narrowing or reordering `except AppException` is the regression trap D16 names |
| R10 | `config-check --guarded` stays red for the unrelated `EmailStr` identity and 294 claims AC4 unrun | D18 fixes the synthetic identity in the same task; `--guarded` must show the guarded-tier refusal, and an exit 2 is reported as an environment defect, never a pass |
| R11 | A stale 291 branch, a partial revert of `bd4abf60`, or a copy of the P11-sub rule leaves the tree diverging from DP-205 | Dispatch 297 only after `bd4abf60` is reverted and the DP-205 suite is green; 297's gate proves the canonicalisation unchanged (D4/D20) |

## 8. Definition of done for the batch

1. All 26 delivered tasks have their named gates re-run at one recorded revision, with command and exit status; each verify-and-finalize record says "content present at `<commit>`; no code change" or names the single owned mismatch fixed (`279` was verified closed at `3021c96b` with no source change; see §2).
2. Only `260, 285, 294, 295, 297, 300` change code/tests/docs; nothing shipped is rewritten to look busy; no test is weakened to make a gate pass. The `bd4abf60` revert restores the DP-205 canonicalisation and 297 lands on top of it.
3. `260, 285, 294, 295, 297` and `300` each satisfy their own `acceptance_criteria`; any blocked sub-item (only 300/E1-08, if the pinned Trivy pull fails) is reported with the exact error and its owner.
4. 26 task files are moved unchanged to `done/<stem>_DONE.yaml`, one per commit; each commit subject names the task id and its milestone id; no `git add -A`, no history rewrite. `279` is closed by the same verification (plan 88 D6, `3021c96b`, no source change) and is not a deferred slot blocked by `283`.
5. `.\Makefile.ps1 roadmap-check` exits 0 at the final revision; `config-check --offline` is clean; generated artifacts are regenerated, not hand-edited.
6. No milestone `status` was written by the batch; acceptance remains a validator/maintainer gate, and this plan does not accept either milestone.

### Validation record (ingestion batch, 2026-12-08)

- **F-01 accepted exception (audit trail).** `.ai/tasks/done/297-…_DONE.yaml` was deliberately reconciled by merge `bdd65397` to carry the upstream `4ae624f1` / P11-sub-v2 wording that D20 requires. Its committed blob (`5c66d76e`) exists in neither parent of that merge, so it is a documented post-move reconciliation made by the Tech Lead's merge, not an implementor rewriting a moved file; consequently `check_task_move.py verify` cannot pass at `HEAD` for 297. Recorded here instead of rewriting history. Smaller, same class: `312`'s move (`b97c55eb`, R095) replaced its `no-go` verdict sentence in place rather than adding an `amendments:` block, so the original sentence is not recoverable from the file; `313`'s move (`3ffa6615`, R055) appended an attributed `amendments:` block *with* the move instead of before dispatch. Both are content-preserving in intent and are recorded here, not repaired.
- **F-03 erratum.** `e93d58e4`'s body says "9 vulnerability records: 3 HIGH, 5 MEDIUM, 1 LOW"; the committed `tests/fixtures/dependency_scan/uv-lock-trivy-0.77.0.json` holds **10 records (3 HIGH / 6 MEDIUM / 1 LOW)** across 10 packages. The fixture is a genuine `Trivy 0.77.0` capture and the suite passes; the commit message cannot be amended, so this plan is the correction of record.
- **F-02 follow-up (no code change in this batch).** `src/mkobi/config.py:998-1000` still claims "Plan 07 owns the route-level guard … this setting only states the size", which `295`'s AC5 requires corrected; the next implementor pass fixes that comment.
- **F-04 follow-up.** The `int(deadline - now_mono)` truncation in `IngestionBatchService._deliver` and the flaky `[2400]` assertion are now task `317` under `PA-ING-06`, with the arithmetic and the smallest fix recorded there.

## 9. Theiss wave (tasks 301–316)

**Scope.** Dashboard follow-ups from `.ai/problems/04_theiss_dashboard_followup_problems.md`. No task in the wave carries a `roadmap_milestone`; they are delivered standalone and their research gates decide whether the dependent implementation tasks run at all. Nothing here changes the ingestion batch in §1–§8.

**Dependency graph.**

```
301 ──┬─> 306
312 ──┘
311 ──> 302 ──┬─> 310
313 ──────────┘
307 ──> 308
```

`303` gated `304`/`305`; that edge is dissolved by the withdrawal below. `305` also gated nothing else, so the wave has no orphaned dependent.

**Dispatch order.** `301` → `303` → `307` → `311` → `312` → `313` → `302` → `306` → `308` → `310`. `301` depends on nothing and can start immediately. The four research tasks are now delivered (`307`, `311`, `312` and `313` all `go-with-changes`; `303` `no-go`), so the remaining implementations are `308` (after 307), `302` (after 311 and P14), `306` (after 301 and 312) and `310` (after 302 and 313). Land `302` → `306` → `310` in that order; `308` follows `307` in the read-path lane and is independent of that chain.

**Serializations.** `301` before `306` (shared `ManagedDashboardView.tsx`). `302` before `310` (shared `managedChartV2Figure.ts` and `managedChartConversion.test.ts`). `307` owns the stack exclusively while its timing arms run and must not share the host with 311's browser work or any latency-sensitive measurement. If `308` and the ingestion wave's `297` both end up touching `package_batch.py` or `dashboard_query_repo.py`, order `308` behind `297`. `307` and `311` both scan the 3.42 M-row archive set; one shared `.ai/tmp` scan is permitted but is not a dependency.

**Classification.**

| Order | Task | Tier | Kind | Complexity | Risk |
| --- | --- | --- | --- | --- | --- |
| 1 | 301 | T0 | implementation | trivial | low |
| 2 | 303 | T0 | research (verdict recorded) | medium-high | high |
| 3 | 307 | T0 | research | large | high |
| 4 | 311 | T0 | research | medium | medium |
| 5 | 312 | T0 | research (audited) | medium | medium |
| 6 | 313 | T0 | research (audited) | medium | medium |
| 7 | 302 | T1 | implementation | medium | medium |
| 8 | 306 | T1 | implementation | medium-high | high |
| 9 | 308 | T1 | implementation | large | high |
| 10 | 310 | T2 | implementation | medium | medium |

### Research outcomes (307, 311, 312, 313)

- **307 — `go-with-changes`, read-path only.** No pure coarsening is exact: month-split weekly rows cannot reproduce arbitrary day endpoints, partial weeks, G03's day-level YTD cutoff, G11's partial current week, coverage/`observed_gaps`, the period warning or sub-week APPEND. The carried candidate is one text index on `(dims->>'date')` plus the implied ISO bounds beside each date predicate in `row_conditions` (including the profile-year `[Y-01-01, Y-12-31]` range): measured −76 % to −82 % `EXPLAIN (ANALYZE)` time and zero heap disk reads on period-clipped reads, with full-span plans and block counts identical, and no republish or product ruling. The 87 % storage reduction is a product decision on five named points and is not authorised. Parity rests on structural exactness plus a historical fixture oracle; there is no independent 11-chart value oracle for a grain change, and `max_aggregate_rows = 250 000` refuses the 7-file inventory, so 308 must verify with widened deployment settings.
- **311 — `go-with-changes`, resolved by P14.** The collision is real and deterministic: `TISWELL` and `ЛЕСНОЙ БАЛЬЗАМ` hash to brand slot 8 and read `#477B96` in palette E; `barTrace` writes only `marker.color`, so the pair is pixel-identical. A result-scoped, prefix-stable assignment contradicted the identity mapping until the maintainer recorded register row `P14`, which waives it for managed Theiss V2 charts. 302 implements the P14 shape and 314 verifies it.
- **312 — `go-with-changes`.** The route exists and needs no new mechanism: a scoped `profile_year`-only commit in `useManagedV2DashboardControls` built from `applied` (never `draft`), the market key untouched so exactly one structure read dispatches with the last applied main filters, and four replacement assertions plus six fixture cases handed to 306. V2 G11 is `profile_year ∩ applied interval`, like G05–G10; the fixed current ISO YTD window is V1.
- **313 — `go-with-changes`.** Adopted: wide 1838 px (65 dates) and narrow 390 px (7); `tickangle: -90`; rotated footprint `ceil(1.3 × axisPx)` (16/23); 8 px clearance; a weekly-only 92/127 px bottom band; a pinned `xaxis.range = [-0.5, N−0.5]`; and the realised-stride capacity inequality, because the average formula over-packs (66 labels overlap at a 1610 px plot). Dates come from `week_start` with a UTC-safe ISO fallback; the pinned `tickangle: 0` and the coupled width budget are replaced, not deleted; 316 inherits the pixel proof and the replay contract.
- **308 and 310 are amended for dispatch** (`audit-308`, `audit-310`): 308 is the read-path candidate only — the `…009` index also declared on the model, the `literal_column` date key, the zero-padded-ISO precondition, and structural 1e-6 parity, with the grain, 87 % storage and republish claims withdrawn — and 310 carries the height decision (420 → 458 screen, PDF accepts −73 px), the corrected `files:`/`tests_to_run`, and falsifiable AC-1/AC-3; 310 proceeds after 302 lands.
- **302 and 306 are amended for dispatch** (`audit-302`, `audit-306`): 302 fixes the real identities (`TISWELL` / `ЛЕСНОЙ БАЛЬЗАМ`, palette-E slot 8 `#477B96`), replaces the browser check with figure-config evidence, states the touching-only slot rule and splits the ten-slot/overflow acceptance; 306 records the `restorePending` rejection, the `null` deselect, the record-write and prune guards, the "`applied`, never `draft`" criterion and the corrected pin/model-suite home. Dispatch order: `302 → 306`; `310` after 302; `308` independent.

### Withdrawn: 304 and 305

Both task files were removed from `.ai/tasks/todo/` when this wave was recorded (`7638058e`), and 303's card is in the `done/` queue (`dc285ec3`); this section is the surviving record of the withdrawal.

**Evidence.** `.ai/research/303-theiss-partial-metric-coverage.md` §8 returns `no-go`: the 248 is eligible G01 rows whose source `RtgPerSum` cell is blank, retained as null by the v2 contract and truthfully reported as unobserved. Every other layer conserves both counters (parse, member reduction, merge, persisted coverage, SQL census, API mapping, formatter), and the two tempting "fixes" — counting blanks as zeros, or shrinking the denominator — would fabricate data. The reporter's PDF expectation is a missing product rule, not a capacity defect.

**Reopen conditions** (report §8.1). Reopen 303 → 304 only if one of these is produced:
- **R1** the reported `published_revision` + applied request, and an oracle over the manifest showing those 248 rows carry a **non-blank** `RtgPerSum` (which would prove a parse or ingest loss);
- **R2** an ingest manifest with overlapping uploads whose colliding keys explain a *denominator* loss — a distinct upsert-replacement finding that needs its own per-surviving-key oracle;
- **R3** a product-owner decision that genuine source gaps must be presented differently on the web, or that the series/legend limit must reach the PDF; either becomes a new task, not a defect fix.

Withdrawal releases the conditional `304 ↔ 308` shared-file edge and 306's `docs/07-frontend/pages.md` ordering edge to 304. The task cards that cited 304 — 302, 306, 308 and 312 — now point at this withdrawal and at the 303 report instead; no dependency edge remains.

### Per-task verification and evidence

| Task | Verification | Required evidence |
| --- | --- | --- |
| 301 | `.\Makefile.ps1 fe-test-fast ManagedDashboardFilters.test.tsx ManagedDashboardView.test.tsx managedDashboardActions.test.tsx`; `npm --prefix frontend run build`; `npm --prefix frontend run lint` | DOM-order assertion placing the panel before the first filter at both declared widths (no capture, per the amended criterion); the `width: 100%` wrapper preserved; permission/blocked paths unchanged; V1 branch untouched |
| 303 | `.\Makefile.ps1 test-select tests/dashboard_packages/test_dashboard_query_coverage.py -q` | the delivered report: layer-by-layer counts, the throwaway fixture reproducing the reported sentence, the archive oracle over the 35 files, the verdict, and R1–R3; wider selections (`test_theiss_preprocessing.py`, `test_theiss_numeric_input.py`, `test_batch_preparation.py`, `managedMetricCoverage.test.ts`, `ManagedChartCard.test.tsx`, `managedDashboardPdfPlan.test.ts`) if a parse or formatter claim is made |
| 307 | `.\Makefile.ps1 test-select tests/dashboard_packages/test_theiss_preprocessing.py tests/dashboard_packages/test_dashboard_query_coverage.py -q` | delivered report: G01–G11 field/dimension inventory, the `[10,0]`/`[0,10]` counterexample, the import manifest over the 7 archives used, structural parity (row-for-row at 1e-6) in place of the absent value oracle, the pre-registered then adopted threshold, and `EXPLAIN (ANALYZE, BUFFERS)` for the read candidate; the 7-of-35 scale caveat is stated |
| 311 | `.\Makefile.ps1 fe-test-fast managedChartConversion.test.ts ManagedChartRenderer.test.tsx` | figure-level diff of trace `marker.color`/`name`/order for the real identities (`ЛЕСНОЙ БАЛЬЗАМ` / `TISWELL`, palette E slot 8 `#477B96`, slot 8 holding 10 of 77 brands), all five palettes, full and pooled legend, consumer trace, and a `.ai/tmp` candidate simulation labelled as simulation |
| 312 | `.\Makefile.ps1 fe-test-fast ManagedDashboardView.test.tsx ManagedDashboardFilters.test.tsx`; `.\Makefile.ps1 test-select tests/dashboard_packages/test_dashboard_query_calculations.py::test_g11_profile_year_selects_the_calendar_window -q` | delivered state-transition and request matrix naming the deferred-year pin, the applied-scope path through structure request/response/export/retry, and two-year evidence that V2 G11 is `profile_year ∩ applied interval` (the fixed ISO YTD path is V1 only) |
| 313 | `.\Makefile.ps1 fe-test-fast managedWeeklyDisplayLabels.test.ts managedChartConversion.test.ts` | delivered arithmetic at the fixed surfaces (1838/390 and the export surfaces) with the throwaway host render as the only rendered evidence; visible tick count plus the overlap inequality; true ISO Monday through week 53 and a timezone boundary; named export consumers and the 316 replay contract |
| 302 | `.\Makefile.ps1 fe-test-fast managedChartConversion.test.ts ManagedChartRenderer.test.tsx`; `npm --prefix frontend run build` | distinguishable fills for the reported pair in palette E with full and pooled legend; a second category; the sparse adjacency fixture; all palettes; legend swatch equal to the trace; values, grouping, order, legend interaction and the prior-year line preserved; a rendered figure for the pair |
| 306 | `.\Makefile.ps1 fe-test-fast ManagedDashboardView.test.tsx ManagedDashboardFilters.test.tsx`; `npm --prefix frontend run build` | request-count and request-scope assertions for an immediate year change, dirty main filters, Apply, Discard and a stale late response; exactly one structure read and no market read; all V2 structure charts G05–G11 use `profile_year ∩ applied interval`, so G11 updates with the structure response; export matches the visible accepted selection |
| 308 | `.\Makefile.ps1 test-select tests/dashboard_packages/test_theiss_preprocessing.py tests/dashboard_packages/test_dashboard_query_coverage.py -q`; `.\Makefile.ps1 migration-check` | the read-path candidate only: date-text index plus implied ISO bounds (and the profile-year text range), row-for-row parity at 1e-6, full-span plans and block counts identical, and the adopted threshold (zero disk reads, ≥50 % lower median execution time on a ≤2-month clip, no full-span regression); no grain field, `prepare_batch` or republish change; the widened `max_aggregate_rows` setting is recorded for the import |
| 310 | `.\Makefile.ps1 fe-test-fast managedWeeklyDisplayLabels.test.ts managedChartConversion.test.ts ManagedChartRenderer.test.tsx`; `npm --prefix frontend run build` | rendered figure at 1838 px with ≥65 readable, non-overlapping dates and every week on a ≤65-week range; `tickangle: -90`, footprint and 8 px clearance, weekly 92/127 px band, pinned `xaxis.range`; true ISO Monday incl. midweek starts, week 53 and a negative-offset timezone; bars, hover values and prior-year points aligned; PNG/PDF clip check |

### Recorded limitations (not blockers)

- **307's missing oracle, threshold and manifest were substituted, not blocking.** The only in-repo oracle is the historical fixture oracle (`tests/dashboard_packages/theiss_v2_value_oracle.py`), which refuses current UUID chart ids and the nested `ProfileScatter` payload, so the delivered report met the gate by structural parity — the candidate keeps every existing predicate and adds only implied ones, verified row-for-row at 1e-6 across the seven rewritten statements — and records that a grain change would still lack an independent 11-chart value oracle. It pre-registered a threshold before measuring and then adopted a corrected one (zero disk reads, ≥50 % lower median time on a ≤2-month clip, identical full-span plans). The import manifest is built from the 7 archives actually used with per-file SHA-256; that is 21.4 % of production aggregate rows, and the archives are 100 k-row chunks with overlapping dates and a UTF-8 BOM, so any scanner must use Polars/`processing.encoding`.
- **311 has no screenshot and no served dashboard.** No capture of the reported dashboard exists in the repository and this worktree's dev stack is stopped with no data volume, so "rendered evidence" is the figure/palette output — trace `marker.color`/`name`/order for the real identities and palette — plus at most one render of a static harness; the original capture is dropped from the evidence. The candidate does not exist until 302, so it is simulated in `.ai/tmp` and labelled a simulation. `pattern`/`symbol` are dead for bars (`barTrace` writes only `marker.color`), so proposing them reverses the pinned solid-fill contract; `marketStack` is private and is read through `barTrace`.
- **312 is delivered; its G11 premise was corrected before dispatch.** The maintainer amended its third criterion (and those of 306 and 315) so V2 G11 uses the selected `profile_year` intersected with the applied global date interval, like G05–G10; the fixed current ISO YTD window belongs to V1. 301 has landed, so its gate file is now representative.
- **313 had no rendering engine and no named reference width; the report resolved both.** No Playwright, Puppeteer, Storybook, `@vitest/browser` or canvas dependency exists, jsdom has no layout and `PlotlyChart` is stubbed, so the delivered evidence is arithmetic from the figure config plus one throwaway host `vite` page driven with `agent-browser`; pixel proof on the product route and real-render clipping stay with 316. The report fixes wide 1838 px and narrow 390 px from the documented surfaces, states the per-surface promised counts, replaces the pinned `tickangle: 0`, and adopts a `week_start`-primary, UTC-safe ISO fallback because the existing civil helpers are local-time.

### Codex verifications outside this executor batch

309 (verifies 308), 314 (verifies 302), 315 (verifies 306) and 316 (verifies 310) run under their own owner and are not dispatched here; 305 was withdrawn with 304. No gate in this section depends on them.

### Wave definition of done

1. 301 landed with its pre-dispatch amendment recorded in its task file (V2/`entityScopeV2` scope; jsdom DOM-order test at both widths in place of a capture), original fields preserved.
2. 303's report and verdict are recorded and its card is in the `done/` queue; 304/305 are absent from `.ai/tasks/todo/`; the withdrawal, its evidence link and R1–R3 live in this section, not in 303's file.
3. Each research deliverable is written, names its verdict, and states the recorded limitations above where they apply; a `no-go` withdraws its dependent implementation and verification tasks instead of dispatching them.
4. Each implementation task is dispatched only after its research verdict and its own gate set is re-run at one recorded revision with command and exit status.
5. No task or milestone status is written by this plan's authoring, and no source, test or doc file is edited here.
