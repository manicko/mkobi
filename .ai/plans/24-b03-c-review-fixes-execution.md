# Execution Plan — B03-C Review Fixes (FIX 1 / FIX 2 / FIX 3)

Status: planning artifact (no code, tests, or acceptance executed)
Owner of execution: one Implementor (single implementor at a time)
Work item: the SAME uncommitted THEISS-B03-C work item. Fix in place; commit the current item.
Source of truth: the three accepted fixes in
`C:\py_dev\mkobi\.ai\plans\_code-context\theiss-b03-c-verification.md` and the original request.
Planner constraints applied: semantic anchors only (no line numbers), isolated atomic
changes, no speculative redesign, minimal scope, proportional verification.

---

## 1. Objective

Satisfy the three required C-review fixes and their regressions without expanding scope:

1. **FIX 1 — Parquet timeout drainage must not hold SQL locks.** A stalled reader must be
   drained only after the publication transaction's SQL locks are rolled back/released.
2. **FIX 2 — Cleanup must recheck/renew its lease between removals** and stop after claim loss.
3. **FIX 3 — Managed freshness checks must not materialize default Dashboard/Graph aggregate
   relationships, including through `_runtime_diff`.** Use narrow queries.

Plus regressions for (a) blocked-reader lock release, (b) cleanup expiry between unlinks,
(c) absence of aggregate-row reads during freshness checks — the last covering the fixed
`_runtime_diff`/`_target` path, not only the heartbeat path.

## 2. Current-state verification results (read-only confirmation)

The Planner read the implementation and the regressions. Findings:

### FIX 1 — CONFIRMED PRESENT AND CORRECT
- `src/mkobi/workers/ingestion_batch_worker.py` `store_prepared` wraps the chunk read in
  `asyncio.timeout(...)` + `asyncio.shield(reader)`; its failure path calls `await db.rollback()`
  **before** the `while not reader.done()` drain loop that drains the stalled reader.
- `publish_prepared` encloses `store_prepared` inside `async with maker() as db:`; the
  `db.rollback()` therefore releases the Batch row lock taken by `enter_publication`
  (`UPDATE ... RETURNING`) and the transaction-scoped advisory lock before draining.
- Regression present: `tests/dashboard_packages/test_batch_publication.py::test_timed_out_reader_releases_database_locks_before_drain`
  (blocked reader + `service.clear()` acquiring the advisory lock with a 2 s bound succeeds,
  proving the locks were released before the drain completed).
- Advisory D2 (non-blocking): `store_prepared`'s drain loop catches only `asyncio.CancelledError`
  while `drain_thread` catches `BaseException`; a non-Cancelled exception from the stalled reader
  could escape without `reader.exception()`. This is a robustness nit, **not** a lock-ordering
  risk and **not** in scope for the three required fixes.

**Decision:** FIX 1 block = confirm + (optional) harden the regression only if the Implementor
judges it weak. Default: no production change to FIX 1. Do NOT rewrite working code.

### FIX 2 — CONFIRMED PRESENT AND CORRECT
- `src/mkobi/services/ingestion_batch_reconciliation.py` `IngestionBatchReconciler.cleanup`:
  claims cleanup (commits the claim), then runs `staging.cleanup_pass(max_entries, max_seconds, check_live)`
  in a worker thread.
- `src/mkobi/utils/batch_staging.py` `cleanup_pass(max_entries, max_seconds, check_live)` calls
  `check_live()` **before each** `file.unlink` and **before each** `dir.rmdir`.
- `check_live` bridges thread → asyncio, calls `repo.renew_cleanup` (conditional
  `UPDATE ... WHERE cleanup_token = claim.token AND cleanup_deadline > clock_timestamp() RETURNING`;
  returns False if expired/replaced), commits in its own session, and on False raises
  `AppException(INVALID_TRANSITION)` that propagates through `cleanup_pass` → caught →
  `_finish(retryable failure)` → `cleanup` returns False.
- Regressions present:
  `test_batch_recovery.py::test_cleanup_expired_token_stops_before_second_unlink`;
  `test_batch_namespace_cleanup.py::test_cleanup_checks_live_token_before_every_remove`;
  `test_batch_repository.py::test_cleanup_renewal_cannot_revive_expired_or_replaced_claim`.
- Advisory D3 (non-blocking): `check_live` timeout = `db_statement_timeout_seconds + 1`; a renewal
  timeout surfaces as a generic (retryable) error, masking lease loss as non-`AppException`.
  This is a diagnostics nit, not a correctness/CAS defect.

**Decision:** FIX 2 block = confirm only. No production change unless a concrete gap is found
during confirmation. Do NOT rewrite working code.

### FIX 3 — PARTIALLY APPLIED (this is the real work)
FIXED (B03-C-owned paths):
- `IngestionBatchService.managed_target(lock=False)` → `select(Dashboard).options(raiseload("*"))`.
- `IngestionBatchService._verify_runtime` uses narrow column selects (`Graph.id/dashboard_id/name/type/dimensions/metrics/config`;
  `Filter`/`Layout`/`ProcessingConfig` columns; `get_filter_dashboards` → `list[UUID]`).
- `managed_target(lock=True)` and `clear()` call `guard.lock_dashboard(..., load_relationships=False)`.
- Regression `test_batch_publication.py::test_heartbeat_and_target_freshness_never_select_retained_aggregate_rows`
  captures SQL via `before_cursor_execute` and asserts no `"from aggregated_data"` — **but it
  exercises ONLY** `managed_target(lock=True)` + `execution_heartbeat`.

UNFIXED (B02-owned callers, **named by the prompt**):
- `src/mkobi/services/dashboard_package_service.py::_runtime_diff` — GRAPH branch calls
  `self.graph_repo.get(...)` → `GraphRepository.get` is a plain `select(Graph)` with **no**
  `raiseload`; `Graph.dashboard` and `Graph.aggregated_data` are `lazy="selectin"`, so this
  materializes aggregate rows directly **and** transitively (Graph → Dashboard → `aggregated_data`).
  LAYOUT branch calls `self.dashboard_repo.get(dashboard_id, db)` →
  `DashboardRepository.get` has no `raiseload` → Dashboard's 9 `lazy="selectin"` relationships
  including `aggregated_data` and `graphs`.
- `src/mkobi/services/dashboard_package_service.py::_target` — non-mutating target reload via
  `guard.lock_dashboard(dashboard_id, db, authorize=False)` with default `load_relationships=True`.
- `src/mkobi/services/dashboard_package_service.py::apply` new-dashboard path (line ~219) —
  `guard.lock_dashboard(dashboard_id, db, authorize=False)` default `load_relationships=True`
  (a write path that then reloads; still incurs the aggregate-selectin cost).
- `locked_relationships=True` defaults retained in:
  `managed_dashboard_guard.py::mutation` (write guard — lower risk, needs `config` which is a column);
  `DashboardService.get_dashboard`/`get_dashboard_by_name`/`delete_dashboard` (general read/write
  service paths, not managed freshness checks).

Models: `Dashboard` has 9 `lazy="selectin"` relationships including `aggregated_data`, `graphs`.
`Graph` has `dashboard` + `aggregated_data` `lazy="selectin"`. `GraphRepository.get` = plain
`select(Graph)`.

## 3. FIX 3 scope resolution (explicit decision)

**Interpretation adopted:** "Managed freshness checks" = the read-only, non-mutating paths that
*re-verify retained runtime objects and target freshness for a managed package* before/while
deciding state — specifically `_target` (target binding reload) and `_runtime_diff` (runtime
diffing invoked by `_preview`/`preview` and by `apply`). These are the paths the prompt names
("including through `_runtime_diff`"). `_runtime_diff` is on the read-only `preview` request path
where the aggregate-materialization cost is pure waste and the strongest correctness concern.

**Minimal correct change set (in scope):**
1. `_runtime_diff` GRAPH branch — replace `self.graph_repo.get(identity, db)` with a narrow read
   that suppresses relationships. Preferred approach consistent with existing patterns: add an
   optional relationship-suppression capability OR use a narrow column/existence read. Because
   `_runtime_diff` needs only `dashboard_id`/`name`/`type`/`dimensions`/`metrics`/`config`
   (the same fields `_verify_runtime` already reads narrowly) and `_verify_owned` needs
   `dashboard_id`, a narrow column select is the cleanest, matching `IngestionBatchService._verify_runtime`.
2. `_runtime_diff` LAYOUT branch — replace `self.dashboard_repo.get(dashboard_id, db)` with a
   narrow read returning only `layout_id` (and existence), avoiding all 9 selectin relationships.
3. `_target` — pass `load_relationships=False` to `guard.lock_dashboard(...)`; the caller only
   reads `dashboard.config` (a column) and `package_binding(dashboard.config)`.
4. `apply` new-dashboard path — pass `load_relationships=False` to the `lock_dashboard` call
   (same rationale: only `config` is read there).

**Explicitly OUT of scope (justified, not a redesign):**
- `managed_dashboard_guard.py::mutation` — a write guard whose job is to reject managed mutations;
  it needs only `config`. Lower risk, not a "freshness check". Leaving `load_relationships=True`
  avoids changing guard semantics for all generic mutation callers at once. **(Optional hardening
  only if the Implementor finds it free and safe; not required.)**
- `DashboardService.get_dashboard`/`get_dashboard_by_name`/`delete_dashboard` — general
  dashboard service reads/writes, not managed package freshness checks; changing them would
  touch many unrelated consumers (unbounded blast radius). Out of scope.
- Do NOT remove eager loads needed elsewhere (e.g. dashboard detail rendering genuinely needs
  layout/graphs). Only the managed freshness paths are narrowed.

**Chosen path (uncertainty low for the mechanism, explicit recommendation):**
- Add a narrow, commit-free, relationship-suppressed read for the two entities on the managed
  freshness path rather than flipping global model `lazy` strategies. Two acceptable mechanisms,
  Implementor picks the one matching local convention:
  - (A) Narrow column selects inside `_runtime_diff` (mirrors `_verify_runtime`), no repository
    signature change; OR
  - (B) Add an optional `load_relationships: bool = True` (or `raiseload`) parameter to
    `GraphRepository.get` / `DashboardRepository.get`, defaulting to today's behavior, and pass
    the suppression flag from `_runtime_diff`.
  Recommendation: **(A) narrow column selects in `_runtime_diff`** — smallest blast radius, no
  interface change, matches the B03-C pattern already accepted in `_verify_runtime`. Keep
  `_verify_owned` satisfied by selecting `dashboard_id`/`name` columns.

Constraint: the change must keep `_runtime_diff` correct for its mutations in `apply`
(`graph_repo.update`, `layout_repo.get/update`, `processing_repo.get/update` are separate calls
and unaffected). Do NOT weaken ownership/fingerprint checks to achieve suppression.

## 4. Execution blocks (dependency-ordered)

```
BLOCK 0  (confirm-only, no dependency)
  → establishes FIX 1 & FIX 2 are intact; produces the evidence baseline for the
    one commit; no production edits by default.

BLOCK 1  (depends: none; parallel-safe with BLOCK 0)
  FIX 3 production change — narrow the managed freshness reads.

BLOCK 2  (depends: BLOCK 1)
  FIX 3 regression — extend/add the no-aggregate-reads test to cover _runtime_diff/_target.

BLOCK 3  (depends: none; parallel-safe with BLOCK 1/2)
  Regression confirmation for FIX 1 & FIX 2 (a) and (b): verify the existing two tests
  are present, targeted, and meaningful; harden ONLY if weak. If already correct: no edit.

BLOCK 4  (depends: BLOCK 1, BLOCK 2, BLOCK 3)
  Quality gates + single commit of the current work item.
```

### BLOCK 0 — Confirm FIX 1 & FIX 2 implementation integrity
- **Agent:** Implementor (read/verify only).
- **Actions:** re-read `store_prepared`/`publish_prepared` in
  `src/mkobi/workers/ingestion_batch_worker.py` and confirm `db.rollback()` precedes the drain
  loop; read `IngestionBatchReconciler.cleanup`, `BatchStaging.cleanup_pass`, and the
  `renew_cleanup` repository predicate and confirm `check_live` runs before every `unlink`/`rmdir`
  and that False propagates to a retryable failure.
- **Exit:** a short confirmation note in the final report. **No code change by default.**

### BLOCK 1 — FIX 3 production change (narrow managed freshness reads)
- **Agent:** Implementor (code).
- **Files / semantic anchors:**
  - `src/mkobi/services/dashboard_package_service.py::_runtime_diff` — GRAPH and LAYOUT branches:
    replace relationship-materializing `repo.get(...)` reads with narrow selects (mechanism (A)),
    suppressing relationships, preserving `_verify_owned` inputs.
  - `src/mkobi/services/dashboard_package_service.py::_target` — pass
    `load_relationships=False` to `guard.lock_dashboard(...)`.
  - `src/mkobi/services/dashboard_package_service.py::apply` (new-dashboard branch) — pass
    `load_relationships=False` to its `lock_dashboard(...)` call.
  - (Only if mechanism (B) chosen) `src/mkobi/db/repositories/graph_repo.py::GraphRepository.get`
    and `src/mkobi/db/repositories/dashboard_repo.py::DashboardRepository.get` gain an optional
    suppression parameter defaulting to current behavior; no callers other than `_runtime_diff`
    change.
- **Do NOT touch:** aggregate/option writes, ownership checks, fingerprints, `_reconcile`
  mutations, `mutation`, `DashboardService`, models' `lazy` strategy.
- **Verification:** `uv run ruff check` + `uv run mypy` on the touched files; BLOCK 2 test passes.
- **Exit:** `_runtime_diff`/`_target` no longer select from `aggregated_data`; existing
  package preview/apply behavior unchanged.

### BLOCK 2 — FIX 3 regression (absence of aggregate-row reads on the fixed path)
- **Agent:** Implementor (test).
- **Test file:** `tests/dashboard_packages/` (extend
  `test_batch_publication.py::test_heartbeat_and_target_freshness_never_select_retained_aggregate_rows`
  OR add a focused test in the package-preview test module). Follow the existing
  `before_cursor_execute` SQL-capture pattern already used in that test.
- **Required coverage:**
  - Assert no `from aggregated_data` appears in statements executed by
    `DashboardPackageService.preview` (or `_target` + `_runtime_diff` directly) on a managed
    dashboard that HAS retained aggregate rows.
  - Also assert no aggregate read on the `apply` `_target`/new-dashboard `lock_dashboard` path
    (narrow check, at minimum `_target`).
  - Keep the existing heartbeat/target assertion intact (do not delete the current test; extend
    or add a sibling).
- **Test data:** seed at least one retained `AggregatedData` row for the dashboard so a
  regression would actually surface a selectin load.
- **Exit:** new/updated test fails against pre-fix `_runtime_diff` and passes after BLOCK 1
  (Implementor confirms by temporarily reverting in-memory reasoning, not by editing then
  reverting in the commit).

### BLOCK 3 — FIX 1 & FIX 2 regression confirmation
- **Agent:** Implementor (test verification only by default).
- **Actions:**
  - Confirm `test_batch_publication.py::test_timed_out_reader_releases_database_locks_before_drain`
    covers the blocked-reader lock-release regression (blocked reader + bounded `service.clear()`).
    Harden ONLY if the Implementor judges it weak (e.g. missing an explicit post-condition that
    the advisory lock is held by the failed execution's session before rollback).
  - Confirm `test_batch_recovery.py::test_cleanup_expired_token_stops_before_second_unlink` and
    `test_batch_namespace_cleanup.py::test_cleanup_checks_live_token_before_every_remove` cover
    cleanup expiry between unlinks (expired token after first unlink stops before the second;
    `check_live` before every remove).
- **Exit:** report which regressions already satisfy the requirement; list any hardened test.

## 5. Agents required per block

| Block | Agent(s) | Notes |
|---|---|---|
| 0 | Implementor | Confirm-only; no edit by default |
| 1 | Implementor | Code; single implementor at a time |
| 2 | Implementor | Test; depends on Block 1 |
| 3 | Implementor | Test confirm/harden; parallel-safe with 1/2 |
| 4 | Implementor (+ independent Validator gate) | Gates + commit; high-risk handoff requires Validator GO |

Max 2 parallel subagents; only 1 implementor. No background agents.

## 6. Risks and mitigations

- **D1 (FIX 3 blast radius):** narrowing `_runtime_diff` could alter preview/apply behavior.
  Mitigation: column-only suppression; keep ownership/fingerprint checks; run existing
  package lifecycle/concurrency regressions.
- **D2 (FIX 1 drain nit):** non-`CancelledError` escape — out of scope; noted, not changed.
- **D3 (FIX 2 renewal timeout masks lease loss):** out of scope; noted, not changed.
- **D4/D5/D6/D7 (FIX 3 gaps):** addressed by Block 1 for `_runtime_diff`/`_target`/`apply`;
  `mutation`/`DashboardService` explicitly deferred with justification (§3).
- **D8 (Graph → Dashboard → aggregated_data double materialization):** mitigated by suppressing
  both `Graph.dashboard` and `Graph.aggregated_data` in the narrow read.
- **D9 (layered selects):** LAYOUT branch's `dashboard_repo.get` must also be narrowed, else a
  single preview still reads aggregates. Covered.
- **D10 (regression too narrow):** Block 2 must target `_runtime_diff`/`_target`, not only
  `execution_heartbeat`. Called out explicitly.
- **D11 (container-only DB tests):** the 4 new/affected test modules transitively import
  `file_processing.py` → must run in the `test-app` container (Windows host lacks libmagic1).
  All test commands use the container path.
- **D12 (scope creep into B02-owned general service):** explicitly excluded; do not edit
  `DashboardService.get_*` or model `lazy` strategies.

## 7. Compatibility & rollout

- Single uncommitted work item: fix in place, one commit.
- No new migration/table; no schema change.
- No route contract change; no enum change; no new error code.
- Rollback = `git revert` of the single commit; changes are local to managed freshness reads
  and tests.

## 8. Verification

- **Quality gates (from repo root):**
  `uv run ruff check` and `uv run mypy` on touched files.
- **Tests (container path; DB-backed):**
  `.\\Makefile.ps1 test-select -k "batch_publication or batch_recovery or batch_namespace_cleanup or batch_repository" -v`
  plus the package preview/lifecycle selection
  (`tests/dashboard_packages/test_package_lifecycle.py`, `test_package_concurrency.py`,
  `test_resource_contracts.py`) to prove no preview/apply drift.
- **Focused evidence required:** (a) blocked-reader lock release; (b) cleanup expiry between
  unlinks; (c) no aggregate-row reads on the fixed `_runtime_diff`/`_target` path.
- **Risk gate:** independent Validator GO before this high-risk handoff is committed.
- Planner ran no tests and makes no acceptance claim.

## 9. Out of scope

- FIX 1/FIX 2 production rewrites (already correct).
- `managed_dashboard_guard.py::mutation` and `DashboardService.get_*`/`delete_dashboard`
  relationship loading (justified in §3).
- Model `lazy` strategy changes; new tables/migrations; new error codes; frontend changes.
- Any change that weakens ownership, fingerprint, or CAS checks.
