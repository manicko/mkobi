---
phase: 05-managed-frontend-quality
executed: 2026-11-12
executor: researcher
problems-only: true
findings: 5
by-severity:
  CRITICAL: 0
  HIGH: 1
  MEDIUM: 4
  LOW: 0
---

# Phase 05 — Findings

## Summary

This phase inventoried 43 managed-dashboard Python modules and 73 frontend test files across eight blocks, then traced candidates to production or operator-harness behavior. An isolated pytest invocation reproduced a successful exit with the browser handoff assertion skipped. The remaining findings have static proof and independent review. The most consequential issue is that six browser handoff cases can disappear from focused testing depending on what ran first.

## Findings

### QUALITY-MF-001 — Six browser handoff cases silently skip when selected individually

**Severity** — HIGH

**Zone** — "PK-HARNESS · Theiss operator tooling, data oracle, rehearsals, browser adapters and release checks (16 files)"

**Observation** — Six consumer tests read `_STAGED` written by `test_the_staged_routes_open_on_the_origin` and call `pytest.skip` when it is missing. Coverage affected includes reproducible teardown, V1/V2 binding and centres, refusing stale or nonresponding targets, exact served IDs, and the synthetic-only release authorization boundary.

**Evidence** — `tests/dashboard_packages/test_theiss_v2_browser_stage.py`, producer at line 385 and skip branches at lines 574, 619, 644, 902, 929 and 1013. A Windows host run with Python 3.14.0 and pytest 9.1.0 selected `test_the_handoff_publishes_a_reproducible_start_and_teardown` alone. It collected one case, skipped with “the handoff is produced by the route test,” and exited 0 in 5.49 seconds of pytest time. The test engineer separately traced the same producer and six consumers.

**Consequence** — The current fast selector can report success without exercising the requested handoff behavior. A scheduler or shard that does not keep the producer and consumer ordered within the same process can lose the same assertions.

**Recommendation** — [TEST-REWRITE] Replace the shared dictionary with fixtures that explicitly create and own target data. Use deterministic synthetic targets for pure artifact checks and a live-origin fixture for route ownership checks. Preserve all six assertions and keep lifecycle cleanup under fixture ownership. Validate every consumer alone, the module in serial order, and independent worker execution.

### QUALITY-MF-002 — A network-scope test cannot detect incorrect project filtering

**Severity** — MEDIUM

**Zone** — "PK-HARNESS · Theiss operator tooling, data oracle, rehearsals, browser adapters and release checks (16 files)"

**Observation** — `test_network_absence_never_reports_the_repository_stacks` filters a literal listing in test code and never calls the operator implementation. The implementation invokes Docker and filters returned names before proving project absence.

**Evidence** — `tests/dashboard_packages/test_theiss_v2_browser_stage.py:675` and `tests/dashboard_packages/theiss_v2_browser_stage.py:554` (`project_networks`). The adjacent test at line 654 substitutes the entire `project_networks` function and checks refusal, leaving this function's filtering unexercised by either case. The test engineer independently confirmed the predicate copy.

**Consequence** — The named scope test still passes if the operator function starts reporting another project's network or querying the wrong project.

**Recommendation** — [TEST-REWRITE] Substitute only the subprocess boundary. Pass a realistic successful Docker listing containing the disposable network plus development, test and same-prefix lookalikes, invoke `stage.project_networks`, and assert its exact names and project filter. Retain the adjacent absence/refusal check.

### QUALITY-MF-003 — Scheduling delays do not prove batch operations overlapped

**Severity** — MEDIUM

**Zone** — "PK-BATCH · Batch ingestion API, orchestration, repositories and recovery (10 files)"

**Observation** — The two-session claim and renewal/revocation tests wait 30 milliseconds after starting a contender. The claim case checks only that its task has not finished. The renewal cases commit after sleeping without checking that the contender reached PostgreSQL.

**Evidence** — `tests/dashboard_packages/test_batch_repository.py:156` and the renewal/revocation case beginning at line 268. The code already verifies the winning claim, attempts count, persisted status and delivery behavior. The test engineer independently confirmed that scheduling delays do not prove readiness.

**Consequence** — A slow or contended runner can perform the contender after the commit. The final result can still match the expected race outcome even though the lock interleaving was never exercised.

**Recommendation** — [TEST-REWRITE] Establish the contender's actual blocked state through a bounded PostgreSQL observation using a separate connection and identified backend, or an equivalent deterministic synchronization that proves the contested operation reached the database. Keep real sessions, the exact-once and stale-owner assertions, and explicit timeout and task cleanup.

### QUALITY-MF-004 — Two request validation tests reseed a dashboard without asserting the error contract

**Severity** — MEDIUM

**Zone** — "PK-QUERY · Managed query contracts and client parity (9 files)"

**Observation** — `test_missing_audience_is_422` and `test_unknown_field_is_422` use `api_env`, which commits an actor, activates a package, seeds base data and later deletes these rows. They assert only the HTTP status.

**Evidence** — `tests/dashboard_packages/test_dashboard_query_api.py:33` has a module-wide DB fixture requirement, `api_env` starts at line 37, and cases begin at lines 86 and 93. The live route in `src/mkobi/api/routes/dashboard_queries.py` accepts `DashboardPackageQueryRequest` and delegates to `service.query`. The registered `RequestValidationError` handler in `src/mkobi/utils/exceptions.py` creates the problem response. The test engineer independently verified both fixture layers.

**Consequence** — The tests incur real database setup to exercise schema rejection and would still pass if an unrelated 422 or the wrong problem media type were returned.

**Recommendation** — [TEST-REWRITE] Narrow the module-wide DB fixture to the cases that need it. Exercise these two inputs using the real router and exception handlers with inert authentication and service providers. Assert `application/problem+json`, `VALIDATION_ERROR`, a relevant safe field location and an unawaited query spy. Preserve the existing DB-backed query, generation conflict, authorization and timeout scenarios.

### QUALITY-MF-005 — Frontend error fallback tests do not exercise either fallback branch

**Severity** — MEDIUM

**Zone** — "FE-SHARED · Application provider, shared HTTP, auth, components, schemas and layering (16 files)"

**Observation** — The test named “detail takes priority over default when no message found” passes a shared `DASHBOARD_NOT_FOUND` key and asserts the shared message. “Returns default message for unhandled error” compares the constant without calling the function. “Returns shared message when nothing else matches” passes a known key and repeats the shared lookup.

**Evidence** — `frontend/src/shared/api/__tests__/errorMessages.test.ts`, `frontend/src/shared/api/errorMessages.ts` (`getErrorMessage`), and `frontend/src/features/upload/ui/UploadModal.tsx:87` where the typed but unvalidated upload status response supplies the code and message directly. The RFC error extractor separately normalizes unknown codes to `INTERNAL_ERROR`. The test engineer independently verified this distinction and traced the legacy status read via `frontend/src/features/upload/api/uploadApi.ts:45`.

**Consequence** — The suite can remain green if the detail or default fallback breaks for an unknown upload status error.

**Recommendation** — [TEST-REWRITE] Keep a known shared-key test and feature override test. Use an unknown wire-code fixture to assert detail and default through `getErrorMessage` or a representative upload status consumer. Preserve the separately tested RFC normalization path. Drop the overlapping known-key example once the precedence matrix covers it.

## Distribution

Four findings affect managed dashboard tests and one affects frontend shared error handling. Theiss handoff tests contain two findings and create the strongest blocker for relying on focused execution.

## Cross-Finding Analysis

QUALITY-MF-001 and QUALITY-MF-003 both rely on implicit timing or ordering to reach assertions. QUALITY-MF-002, QUALITY-MF-004 and QUALITY-MF-005 each expose a different way for a named behavior to pass without exercising its intended contract.

## Roadmap

1. Make handoff checks independent and fix the test that copies project filtering. Require direct execution of all six handoff nodes before accepting targeted scheduling. This closes QUALITY-MF-001 and QUALITY-MF-002.
2. Preserve PostgreSQL and add deterministic contention observation before moving batch race tests into parallel gates. This closes QUALITY-MF-003.
3. Replace the two full-fixture validation cases with a service-free ASGI contract while preserving live query behavior. Verify that the small validation lane works with PostgreSQL and Redis stopped. This closes QUALITY-MF-004.
4. Replace the fallback assertions using one status-consumer fixture or helper-level unknown wire code and the existing known-code precedence examples. This closes QUALITY-MF-005.

## Rollout Safety

Keep the current full gate until the equivalent behavioral assertions pass through their new entry points. Compare skip reasons before and after the browser handoff changes. Run the network check with a mocked subprocess and preserve the existing operator Compose verification. Revert a test refactor that loses real query, authentication, cross-connection, or error-response behavior.

## Appendices

### Action index

| File path | Test name or contract | Type | Problem | Recommendation |
| --- | --- | --- | --- | --- |
| `tests/dashboard_packages/test_theiss_v2_browser_stage.py` | Six `_STAGED` consumers | TEST-REWRITE | Test-order dependency | Explicit owned fixtures |
| `tests/dashboard_packages/test_theiss_v2_browser_stage.py` | `test_network_absence_never_reports_the_repository_stacks` | TEST-REWRITE | Predicate copied in the test | Test actual function with subprocess output |
| `tests/dashboard_packages/test_batch_repository.py` | `test_two_sessions_claim_exactly_once`, `test_renewal_defeats_stale_revoke_then_revocation_defeats_late_renewal` | TEST-REWRITE | Sleep does not prove lock wait | Bounded readiness and real DB |
| `tests/dashboard_packages/test_dashboard_query_api.py` | `test_missing_audience_is_422`, `test_unknown_field_is_422` | TEST-REWRITE | Full seed and status-only assertion | Small ASGI problem contract |
| `frontend/src/shared/api/__tests__/errorMessages.test.ts` | Detail/default and overlapping known-key cases | TEST-REWRITE | Expected fallback branch is unexercised | Known and unknown wire-code precedence |

### Block disposition and limits

File membership is in [the architecture inventory](01-test-architecture.md). Review used test-name and assertion searches across the managed and frontend trees, followed by test-to-implementation tracing for the reported candidates and representative contracts. This phase did not execute every case or prove complete coverage.

| Block | Representative contracts examined | Disposition |
| --- | --- | --- |
| PK-BATCH | Admission auth/limits, cross-session claims, stale tokens, recovery and publication rollback | Preserve real durable state and concurrency evidence. Rewrite timing proof only. |
| PK-QUERY | Chart calculations, options-only requests, generation conflict and real timeout/checkout cleanup | Keep DB-backed semantics and isolate malformed request checks. |
| PK-PACKAGE | Package concurrency, lifecycle, provisioning and managed guards | Real package binding and lifecycle transitions protect distinct outcomes. No independently validated removal or rewrite proposed. |
| PK-HARNESS | Browser stage handoff, operator tooling and installed release | Fix producer coupling and network filtering proof. Keep explicit installed-wheel and operator-run infrastructure checks. |
| FE-DASH | Chart export, artifact inspection, managed data fences and accessible filter interactions | Distinct contracts justify model, component and artifact layers. No independently validated removal proposed. |
| FE-UPLOAD | Ordered transfer, duplicate names, lost acknowledgements, reload/observation, keyboard interaction | UI byte-100 and controller/server-backed byte-100 checks exercise different seams. No independently validated removal proposed. |
| FE-ACCOUNT | Role updates, admin log filters and password change behavior | Preserve user actions and side effects. No independently validated removal proposed. |
| FE-SHARED | RFC problem extraction, error maps, route/auth controls and provider/cache behavior | Rewrite the helper fallback cases. Keep typed public error extraction and auth regression checks. |

### Reproduction

```powershell
.\.venv\Scripts\python.exe -m pytest tests/dashboard_packages/test_theiss_v2_browser_stage.py::test_the_handoff_publishes_a_reproducible_start_and_teardown -o 'cache_dir=.ai/tmp/audit-research-pytest-cache' --color=no -q -rs
```
