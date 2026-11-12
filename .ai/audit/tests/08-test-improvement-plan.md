---
phase: 08-test-improvement-plan
executed: 2026-11-12
executor: planner
problems-only: true
findings: 3
by-severity:
  CRITICAL: 0
  HIGH: 2
  MEDIUM: 1
  LOW: 0
---

# Phase 08 — Findings

## Summary

This plan covers developer feedback, test quality, infrastructure isolation, and complete validation for the FastAPI, PostgreSQL, Redis, and React stack. The audit ran 132 selected Windows backend tests in 15.61 seconds with unreachable database and Redis endpoints. The current covered backend suite passed in 32:59 from launch using a writable coverage path, while historical successful no-coverage runs took 17:29–18:24 inside pytest. The first change should give developers a reviewed feature-level test command while assigning the complete gate to a specific owner for the exact revision under consideration. The plan treats timing targets as proposals until verified on representative changes. [Current runtime profile](02-performance.md), [historical timings](03-historical-gate-evidence.md).

## Findings

### PLAN-001 — Ordinary feature feedback repeatedly pays the complete test cost

**Severity** — HIGH

**Zone** — “Local development and candidate validation”

**Observation** — The backend exposes a full default target and a raw selector. The named frontend test command requests full-tree coverage. Developers have to choose their own focused test scope.

**Evidence** — Repository commands, the successful service-free proof, and complete-run timing history. [Architecture](01-test-architecture.md), [runtime profile](02-performance.md), [historical timings](03-historical-gate-evidence.md).

**Consequence** — A developer running both complete suites after ordinary changes can spend roughly 20 minutes per feedback cycle. A manual selection can omit a dependent contract.

**Recommendation** — Use explicit scope immediately, then add a named fast entry point and reviewed feature selections. Assign ownership of the complete gate before rolling out the new local default.

### PLAN-002 — Independent selection can skip or weaken the intended test proof

**Severity** — HIGH

**Zone** — “Test behavior and execution isolation”

**Observation** — Six managed browser handoff checks depend on another test to create shared state. One selected by itself exited successfully with its only test skipped. Several further tests assert incidental outcomes or rely on timing in place of the intended boundary.

**Evidence** — Isolated handoff reproduction and independently reviewed test-to-implementation traces. [Managed and frontend findings](05-managed-frontend-quality.md), [backend findings](06-backend-quality-evidence.md).

**Consequence** — Focused or reordered execution can report success without evidence for a required handoff or concurrency contract.

**Recommendation** — Remove the producer dependency and prove each affected node independently. Replace weak assertions at the intended boundary and reconcile skips by test ID before relying on new scheduling.

### PLAN-003 — Worker tuning and fixture changes lack a qualified baseline

**Severity** — MEDIUM

**Zone** — “Runner scheduling and measurements”

**Observation** — The backend runs serially by default. A shared explicit run token aliases worker staging, real queue tests share a queue name, and frontend runs have previously timed out under contention. Historical coverage modes, runners, and revisions differ.

**Evidence** — Staging and queue ownership traces, prior frontend timeout runs, and the separate covered backend profile. [Architecture](01-test-architecture.md), [historical timings](03-historical-gate-evidence.md), [current runtime profile](02-performance.md).

**Consequence** — More workers can interfere with each other or compete for the same constrained database service. Current observations cannot establish a reliable full-suite speedup from extra workers, fixture changes, or a different coverage mode.

**Recommendation** — Prove resource ownership, compare bounded worker counts on matched runs, and optimize only phases shown to consume material wall time.

## Distribution

The local workflow bears the repeated wait. Backend fixtures and managed dashboard tests carry most of the isolation and test-proof work. Frontend execution needs a separate worker and coverage comparison because its host resource and reporting model differ.

## Cross-Finding Analysis

PLAN-002 and PLAN-003 share a dependency on implicit ownership and ordering. Fixing the known order-dependent assertions and proving worker resource ownership are prerequisites for parallel promotion. PLAN-001 can improve immediately through explicit, reviewed scope with an accountable complete run.

## Roadmap

### Phase 0 — Start using scoped feedback and establish the baseline

- **0A · P0 · Developer and reviewer.** Use the existing commands below and the risk matrix in Phase 07. Share the actual test files or node IDs, commands, results, and skips at handoff. Run dependent API or frontend checks when a contract crosses layers. Recheck shared authentication, schema, and runner changes with the complete applicable gate. Keep the managed handoff consumers outside a fast set until 2A passes. This starts addressing PLAN-001 immediately. [Risk matrix](07-execution-strategy.md).
- **0B · P0 · Test engineer.** Record the revision and dirty inputs, dependency versions, Docker image and CPU limits, service health, runner OS, coverage mode, worker count, counts, skip reasons, and exit. Measure command-to-exit plus collection, execution, and report phases where observable. Preserve raw JUnit, duration and coverage data in audit scratch storage. Obtain a matched coverage-on/off comparison when deciding coverage overhead. Take cold and warm samples for backend, frontend and common feature scopes.
- **Exit.** Developers have a scoped recipe, a reviewer for the complete run, and recorded baseline evidence. One service-free timing under concurrent host load establishes feasibility for the five-file slice. Collect representative samples before forecasting general feature speed.

### Phase 1 — Publish named local commands and own the complete gate

- **1A · P0 · Test-tooling maintainer.** Add a small named PowerShell fast entry point in `Makefile.ps1` and a frontend focused entry point through `frontend/package.json` or the same wrapper. Start from an explicit file manifest and existing runner flags. Make scope, service prerequisites and coverage mode visible at invocation. Add strict pytest markers only if a maintained manifest no longer suffices. Document the fast default and host/Compose prerequisites in `README.md`, `docs/06-backend/testing.md`, and `.ai/context/commands.md`. This addresses ARCH-001, ARCH-003, HIST-001 and STRAT-001.
- **1B · P0 · Repository maintainer.** Assign the complete gate to a named reviewer or confirmed CI runner and record the result against the exact merge or candidate revision. Repair the coverage data path in the Linux covered entry point before relying on `test-all`. Pass a writable path inside each one-shot container, or use the [direct Compose command](07-execution-strategy.md#commands-available-today) while the wrapper is being repaired. Verify that the covered wrapper exits correctly on a successful run and propagates a deliberate below-floor result. Start the remaining complete checks with `fe-test` and existing lint, typecheck, frontend build and migration drift commands. Track the platform complement and expected skip reasons. Keep installed-artifact and live-browser paths explicit. Preserve backend 65% and frontend statement, branch, function and line floors of 42%, 47%, 31% and 42%. Preserve Theiss 059 and 045 as separately defined evidence. This addresses PERF-003, STRAT-001, STRAT-002 and PRACTICE-004.
- **Exit.** The named fast route collects a reviewed nonempty set and passes with PostgreSQL and Redis endpoints unavailable. An unexpectedly empty required selection fails. The complete gate reports coverage and identifies applicable platform or release evidence. Publish the new local default after the full gate has an owner and the fast route passes its pilot checks.

### Phase 2 — Make selected and concurrent execution trustworthy

- **2A · P0 · Theiss test maintainer.** Remove the `_STAGED` producer dependency from six browser handoff cases. Test `project_networks` through a substituted subprocess boundary. Replace sleep-based batch contention with observable bounded readiness and deterministic task cleanup. Verify six direct handoff node runs, the serial module, reordered execution and fixture-owned teardown. Keep live-origin and independent-session evidence. This closes QUALITY-MF-001 through QUALITY-MF-003.
- **2B · P1 · Backend test-infrastructure maintainer.** Prove worker-specific database, staging, Redis/RQ, Compose, filesystem and port ownership before using xdist for service-backed tests. Scope staging to a run and worker, or enforce unshared tokens at the runner. Exercise an interrupted worker and a neighboring run. Route Redis and RQ tests to isolated per-worker resources or keep affected tests in an explicit serial lane with a test-ID ledger. `tests/test_task_queue.py` assumes exclusive access to its queue and can remove jobs above the original length. Verify worker settings and queue routing. Cleanup must remove owned resources and preserve neighboring resources. This addresses ARCH-002, ARCH-004 and PRACTICE-002.
- **2C · P1 · Relevant test owners.** Land the API, frontend and low-value test repairs listed below as scoped changes. Close BEQ-001 through BEQ-007 and QUALITY-MF-004 through QUALITY-MF-005. Check documentation against the real lock implementation. Shared fixture changes and affected tests need serial validation in their integration scope before the changes are combined.
- **2D · P0 · Frontend test owner · Complete for the 059 candidate.** The archived 059 record shows three complete covered frontend passes on `a911e54b`, with 1,182 tests per run. Use these runs as the recovery baseline. If the paged candidate or action cases time out again, time mount, options rendering, user-event queries and chart/request settlement. Preserve the candidate set above 200 and existing paging, request-order and selection assertions. Phase 3B owns worker benchmarking. [059 evidence](../../tasks/done/059-verify-residual-quality-gates_DONE.yaml).
- **2E · P1 · Installed-release test owner.** Change the command fixture of `test_bootstrap_shell_run_returns_a_typed_timeout_verdict` to make `sleep` the shell process using `exec`. Preserve the real `run_bootstrap_shell` path, one-second timeout and typed timeout verdict with exit 124. The current-image probe measured 30.014 seconds with `sh -c 'sleep 30'` and 1.007 seconds with `sh -c 'exec sleep 30'`. Verify the exact test and the installed-release check module on the same Linux image before crediting any suite-level improvement. This addresses PERF-002.
- **Exit.** Every affected test reaches its assertion through the intended entry point. Reconcile skips by ID and reason. Parallel backend promotion depends on 2A and 2B. Independent test repairs can proceed after baseline capture.

### Phase 3 — Benchmark bounded execution and high-cost setup

- **3A · P1 · Test engineer.** In disposable Linux test infrastructure, compare serial, two and four xdist workers with `--dist loadfile`, first on reviewed independent files. Use the same revision, inventory, coverage mode and service image. Compare setup, call, teardown, wall time, worker CPU and peak memory, database CPU and connections, and skip/failure parity. The Compose database is capped at one CPU. Try a different scheduler only when a measured long-tail file leaves workers idle and the suite proves independence. If a parallel-safe set has a serial remainder, verify that their union covers the expected test IDs exactly once.
- **3B · P1 · Frontend test owner.** Compare current Vitest scheduling with bounded `--maxWorkers` values such as two, four and eight on the same host and revision. Compare coverage modes in separate matched runs. Treat transform, setup, import, environment and test times as per-worker aggregates and command wall time as the main metric. Consider Node environment only for verified non-DOM tests after measuring jsdom setup. Hold timeout constant during comparison and include heavy dashboard and Poppler cases with their prerequisites.
- **3C · P1 · Backend test engineer and validator.** Start with `tests/dashboard_packages/test_theiss_v2_managed_batch_rehearsal.py`, where seven setup phases took 229.10 seconds in the current covered profile. Time each internal operation and distinguish immutable outputs from cases that require new mutations. Prototype an owned fixture for reusable observations or one complete journey plus separate behavioral checks. Compare standalone node outcomes, mutation visibility and owned cleanup. Then profile high-cost query, publication and recovery modules using their own phase breakdown. Measure database creation, migrations, connections, seed work and fixture call counts before changing root config or constant-password user fixtures. Current scoped probes report median bcrypt hash and verify costs of 238 ms and 241 ms, and config reload of 15 ms. Consider immutable precomputed test hashes only where the test uses an identity without exercising password validation. Keep real hashing, login and authorization checks. Pilot SQLAlchemy external-transaction rollback only on single-connection cases. Keep real commits, migrations, roles, workers, independent sessions and advisory locks on real infrastructure. Evaluate a migrated template only if repeated migrations dominate and its image, grants and migration tree are verified. This addresses PERF-004.
- **Exit.** Promote an option only if repeated comparisons show a material improvement with matching outcomes, skips, coverage scope and cleanup. Start with at least three matched runs per contender and report variance. Retain the serial implementation for configurations without a measured win. This addresses PERF-001, HIST-002, HIST-003 and PRACTICE-002 through PRACTICE-004.

### Phase 4 — Shadow and adopt focused PR feedback

- **4A · P1 · CI or repository maintainer.** Run the early feedback job alongside 1B's complete run. Start with a reviewed smoke set plus the Phase 07 path-to-zone matrix. Use the target merge base and both paths for renames. Include removals when deriving scope. Expand unknown paths, missing bases, cross-cutting changes and ambiguous dependencies to the complete applicable gate and report the reason. Treat an unexpectedly empty required run as a failure. Publish one unconditional complete verdict if the provider uses required checks. Use serial scheduling unless a pilot is accepted.
- **4B · P1 · Validator and release owner.** Shadow both routes on the same revision. Review selected IDs, full-gate results, skips, representative regression replays and elapsed times. Include pure, cross-layer, database/auth and unknown/rename cases. A missed meaningful full-gate failure blocks promotion of its mapping until the original change is replayed with a corrected rule. Keep full integration validation and existing platform, nightly and release evidence. Introduce a nightly job once a runner and failure owner are established.
- **Exit.** At least 20 ordinary feature samples inform initial p95, with cross-cutting samples reported separately. Keep the focused lane advisory until the validator accepts its selection and escalation behavior. Require traceable candidate identity, ownership and applicable skip reasons on scheduled and release evidence. This addresses STRAT-001, STRAT-002, PRACTICE-001 and PRACTICE-004.

## Rollout Safety

Keep serial complete commands as the reproducible fallback. Expand to the complete applicable selection after an unexpected empty collection, unrecognized path, missed regression or unexpected skip. Revert a worker or fixture change if it changes verdicts, coverage scope, committed-state behavior or resource ownership. For independent shards, merge raw data from every required shard of the same revision, normalize source paths, verify expected test IDs and apply thresholds once over the full source scope.

Before future dispatch, align repository-wide scope with an applicable roadmap milestone. Link each task under that milestone with `roadmap_milestone` and its acceptance evidence. Theiss D01/V01 owns the completed 059 verification. Establish a milestone for the wider workflow if no current milestone owns it. After each accepted batch, update milestone status, blockers and evidence before dispatching the next batch. [Current roadmap](../../plans/codex/theiss-roadmap.md), [task 059 evidence](../../tasks/done/059-verify-residual-quality-gates_DONE.yaml).

## Appendices

### Commands for the first developer iteration

Run from the repository root with dependencies available. Use the native slice for the reviewed files. Use Compose for imports requiring Linux dependencies and for service-backed integration. Start the test services before a Compose integration selection.

```powershell
uv run --no-sync pytest -q --no-cov tests/test_time_utils.py tests/test_validators.py tests/test_pydantic_models.py tests/test_graph_service.py tests/test_layout_service.py
.\Makefile.ps1 test-up
.\Makefile.ps1 test-select tests/test_dashboards_api.py -q
npm --prefix frontend run test -- src/shared/types/__tests__/enums.test.ts --coverage.enabled=false
.\Makefile.ps1 fe-test
```

Use `test-select` to pass pytest options to an explicit selection. Until the coverage wiring repair, use the runnable Compose example in Phase 07 with a writable `COVERAGE_FILE` inside the container and exclusive test Redis access. For concurrent jobs, use separate test projects, ports and Redis resources. Host environment variables do not automatically pass through the wrapper. The current `check` aggregate runs its documented checks and omits backend pytest. [Command definitions](../../../Makefile.ps1), [execution strategy](07-execution-strategy.md).

### Dependencies and decision points

| Work | Requires | Expected effect | Confidence | Effort |
| --- | --- | --- | --- | --- |
| 0A manual scope | Reviewed selection matrix | Removes repeated full-run wait for suitable edits | High for demonstrated slice | Small |
| 0B comparable baseline | Test environment and reproducible revision | Establishes an attributable reference | High for collected measurements | Small to medium |
| 1A named commands | 0A and initial 0B evidence | Reduces selection effort and exposes scope | High | Small to medium |
| 1B complete gate ownership | Existing complete entry points | Keeps complete evidence available before adoption | High technically, runner ownership to confirm | Medium |
| 2A independent handoff/race tests | 0B inventory | Restores intended assertions and removes order dependence | High | Medium |
| 2B worker resource ownership | 0B inventory | Permits an isolation-qualified backend pilot | High for known collisions | Medium |
| 2C targeted test repairs | 0B inventory | Strengthens contracts and removes proven duplication | High | Medium |
| 2E timeout fixture | PERF-002 runtime proof | Removes about 29 seconds from the isolated real-helper probe | High for the scoped comparison | Small |
| 2D frontend reliability | 059 passed on `a911e54b` | Provides a covered baseline for scheduling comparisons | Verified for that revision | Complete for 059 |
| 3A backend worker pilot | 0B, 2A, 2B | Tests complete gate throughput | Medium pending results | Medium |
| 3B frontend worker pilot | 0B and the verified 2D baseline | Tests contention and import/environment cost | Medium pending results | Small to medium |
| 3C fixture experiment | 0B profile, relevant 2A/2C evidence | Reduces confirmed setup cost with equivalent DB semantics | Medium to low until attributed | Medium |
| 4A PR shadow | 1A, 1B, 2A for managed handoff selection | Provides earlier review feedback alongside complete validation | High for implementation, selection effectiveness pending | Medium |
| 4B promotion | 4A, relevant 2C, verified 2D recovery, accepted pilots for scheduling changes | Makes focused feedback routine with an auditable complete verdict | Depends on shadow evidence | Medium |

### Test repair and verification work

Run the named backend files via `test-select` with their required services and the named frontend file via the existing test script and filter. Before and after each change, capture collected IDs, skip reasons and regression evidence. A retired case needs a surviving equivalent or stronger assertion.

| Finding | Action and semantic target | Acceptance evidence |
| --- | --- | --- |
| QUALITY-MF-001 | Rewrite six `_STAGED` consumers in `tests/dashboard_packages/test_theiss_v2_browser_stage.py` using owned fixtures. | All six pass alone with their assertions reached. The full module preserves route, binding, teardown, served ID, refusal and synthetic-only evidence. |
| QUALITY-MF-002 | Rewrite `test_network_absence_never_reports_the_repository_stacks` in the same module to exercise `stage.project_networks` through a substituted subprocess. | Exact scope for the owned network, an unrelated project and a similar prefix. Existing absence/refusal behavior passes. |
| QUALITY-MF-003 | Rewrite `test_two_sessions_claim_exactly_once` and `test_renewal_defeats_stale_revoke_then_revocation_defeats_late_renewal` in `tests/dashboard_packages/test_batch_repository.py`. | Bounded PostgreSQL observation or equivalent proves contention. Exact-once, stale-owner and delivery outcomes pass with independent sessions and clean teardown. |
| QUALITY-MF-004 | Rewrite `test_missing_audience_is_422` and `test_unknown_field_is_422` in `tests/dashboard_packages/test_dashboard_query_api.py`. Narrow the module-wide database fixture. | Real router yields `application/problem+json`, `VALIDATION_ERROR` and safe field location, and the query stays unawaited. Run the two cases without services and recheck live query, conflict, authorization and timeout. |
| QUALITY-MF-005 | Rewrite fallback cases in `frontend/src/shared/api/__tests__/errorMessages.test.ts`. Remove the overlapping known-key case after the replacement. | Unknown status wire code exercises supplied detail and default. Known-key, feature precedence and RFC normalization checks pass. |
| BEQ-001 | Rewrite the enqueue-boundary test in `tests/test_upload_api.py` for append and overwrite. Retire the two status-only cases after replacement. | Assert forwarded mode, task, dashboard and file correlation. Cover the default where part of the contract. Recheck invalid mode and `tests/test_e2e_upload.py`. |
| BEQ-002 | Rewrite database dependency usability in `tests/test_deps.py` to query through the production provider and prove cleanup. | Direct query and lifecycle pass on PostgreSQL. Authenticated HTTP checks in `tests/test_auth.py` still assert response fields. |
| BEQ-003 | Update `test_get_layouts_list` in `tests/test_layouts.py` to find the test-owned row and assert shape. | The assertion fails when only unrelated rows appear. Paging and layout behavior still pass. |
| BEQ-004 | Delete the duplicated salting case in `tests/test_security.py` after confirming the named uniqueness case survives. | Same-password hashes differ and both verify. Wrong-password and input-boundary checks pass. |
| BEQ-005 | Delete the anonymous-object sweep in `tests/test_route_response_shapes.py`, plus its helper and controls if orphaned. | The same operations still require declared named references. The credential-field check remains. |
| BEQ-006 | Correct the recreation-lock description in `docs/06-backend/testing.md` against `src/mkobi/db/test_database_lock.py` and the starter's call path. | The guide accurately describes the PostgreSQL advisory lock and its ownership. The documented command agrees with the lock checks. |
| BEQ-007 | Strengthen the successful DELETE case in `tests/test_layouts.py` to prove durable removal. | Commit the test-owned seed and confirm it is visible from an independent session. After the API request, confirm absence from a fresh session. Clean up the owned seed on failure. |
| PERF-002 | Update the timeout command fixture in `tests/dashboard_packages/test_theiss_installed_release_check.py`. | Real timeout verdict and exit 124 survive and the process exits promptly on the test image. |

### Measurement and adoption ledger

- **Observed.** The Windows service-free slice passed 132 cases in 6.22 seconds of pytest time and 15.61 seconds from invocation. Historical successful no-coverage backend runs took 1,048.75 and 1,103.99 seconds inside pytest, with 3,170 passes, 13 skips and one deselection each. Three later full frontend coverage logs record 121.94–129.40 seconds and 73 passing files. Combined historical timings use separate logs. [Runtime profile](02-performance.md), [historical gate evidence](03-historical-gate-evidence.md).
- **Current serial backend coverage baseline.** Exit 0 with a writable-path workaround. 3,184 collected, 3,170 passed, 13 skipped and one release deselected. Launcher 1,978.570 seconds, pytest 1,965.05 seconds, 84.08% coverage against the 65% floor. Managed package cases consumed 63.7% of summed case time. Seven managed rehearsal setups accounted for 229.10 seconds. The full profile lists exact commands, ranked durations and raw artifact paths. [Runtime profile](02-performance.md).
- **Frontend baselines.** At `c2868c85` the full frontend run exited 1 after 191.538 seconds. It passed 1,180 cases and timed out on two at 30 seconds. Both passed a two-case recheck with one worker and coverage off. At `a911e54b` the covered suite, lint and production build passed. The full covered recheck took 130.325 seconds, and the two formerly failing cases passed under the 80-second test budgets. This is one fresh covered pass on the changed candidate. [Runtime profile](02-performance.md), [frontend gate recheck](10-frontend-gate-recheck.md).
- **Proposed budgets.** Warm edit-loop p50 at most 30 seconds, ordinary local feature p50 at most 90 seconds and p95 at most three minutes, and early PR feedback p95 at most five minutes. Target a 25% reduction in complete gate wall time only after an isolation-qualified pilot establishes equivalent evidence. Report cold starts, heavy integration and cross-cutting changes separately. [Execution lanes](07-execution-strategy.md).
- **Per-run evidence.** Record the revision, workload, selected IDs, environment, workers, launcher and test durations, exit, coverage mode and result, skip reasons, and traceable logs. Review p50, p95, sample counts, missed regressions, skip changes and resource collisions together.
