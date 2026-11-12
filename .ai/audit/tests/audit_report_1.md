---
phase: 09-test-audit-summary
executed: 2026-11-12
executor: auditor
problems-only: true
findings: 5
by-severity:
  CRITICAL: 0
  HIGH: 4
  MEDIUM: 1
  LOW: 0
---

# Phase 09 — Findings

## Summary

The audit mapped 139 Python test modules and 73 frontend test files across FastAPI, PostgreSQL, Redis/RQ, the managed-dashboard operator harness and React/Vitest. The current covered backend run passed 3,170 tests with 84.08% coverage in 32:59 from launch using a writable-path workaround. The current full frontend run took 3:12 and hit two 30-second managed dashboard timeouts. A service-free Windows slice passed 132 cases in 15.61 seconds and a focused frontend contract passed 33 in 4.09 seconds. The quality review produced twelve actions, including a reproduced successful exit where a selected browser handoff case skipped all assertions. Use the [phased improvement plan](08-test-improvement-plan.md) for sequencing and acceptance evidence.

## Findings

### AUDIT-001 — The default feature feedback loop repeatedly incurs full-suite cost

**Severity** — HIGH

**Zone** — “Local development and candidate validation”

**Observation** — The repository has an arbitrary Python selector and a frontend watch command. There is no named backend service-free or feature risk preset, and the primary frontend non-watch command enables coverage.

**Evidence** — [Architecture and complete inventory](01-test-architecture.md), [current runtime profile and service-free proof](02-performance.md), [historical timing](03-historical-gate-evidence.md) and [current practices for this stack](04-modern-testing-practices.md).

**Consequence** — Developers following the complete workflow after an ordinary feature repeat regression work unrelated to that edit. A focused command can return quickly when it uses service-free cases, and cross-boundary changes still require their integration evidence.

**Recommendation** — Start with an explicit feature-selection matrix and a measured fast command. Keep the full covered gate on the exact merge or candidate revision and keep release checks at their existing boundaries. Shadow any automated change mapping against the full outcome before relying on it. [Execution strategy](07-execution-strategy.md).

### AUDIT-002 — Some focused successes overstate the behavior exercised

**Severity** — HIGH

**Zone** — “Behavioral test quality”

**Observation** — Six handoff consumers depend on another test to set their shared data. The audit reproduced a selected consumer exiting successfully with one skip. Other independently verified cases assert a status, an overridden dependency, or a copied predicate without exercising the named contract.

**Evidence** — [Managed and frontend findings](05-managed-frontend-quality.md) and [backend findings](06-backend-quality-evidence.md). The action index below records the test-level dispositions.

**Consequence** — Developers can request a check and receive a successful exit with no assertion of the target behavior. Sharding and narrower selection make hidden test dependencies more visible.

**Recommendation** — Fix test order coupling first. Strengthen public API, persistence, queue and UI fallback assertions before consolidating duplicate tests. Keep true commit, concurrency, migration and release evidence at its real boundary.

### AUDIT-004 — The documented backend coverage command needs a writable data path

**Severity** — HIGH

**Zone** — “Backend coverage entry point”

**Observation** — The non-root Linux test user cannot write coverage data to the command's default path under `/app`. A covered one-case run passed its assertion then exited with a data-file error. The same command exited successfully with a writable path.

**Evidence** — [Paired command diagnostic](02-performance.md#covered-command-diagnostic).

**Consequence** — The documented command can fail after execution for an infrastructure reason and leave the candidate without a backend coverage verdict.

**Recommendation** — Wire a writable coverage location into the one-shot runner. Use the explicit workaround in the runtime profile while verifying the wrapper and preserve the 65% threshold.

### AUDIT-005 — The current full frontend gate times out on two dashboard interactions

**Severity** — HIGH

**Zone** — “Frontend complete coverage gate”

**Observation** — The current Windows full run passed 1,180 cases. Two paged candidate and action cases timed out after 30 seconds each and the runner emitted no coverage verdict. Both cases passed a focused recheck with one worker and coverage off, at 26.827 and 24.358 seconds.

**Evidence** — [Current full frontend profile and exact failing cases](02-performance.md#current-full-frontend-profile).

**Consequence** — The original run provided no successful verdict for `c2868c85`. The later `a911e54b` candidate passed the full covered suite, lint and build in one fresh recheck. [Frontend gate recheck](10-frontend-gate-recheck.md).

**Recommendation** — Profile the two interaction paths and trial a matched bounded-worker run. Preserve paging, request, union and clearing assertions and obtain repeatable complete coverage before accepting recovery.

### AUDIT-003 — Worker count alone cannot make the full gate safely faster

**Severity** — MEDIUM

**Zone** — “Full gate scheduling and test resources”

**Observation** — PostgreSQL database names are worker-aware. Upload staging can be shared under an explicit common run token, and live RQ tests share a queue when pointed at the same Redis configuration. The frontend already runs file workers and has recorded contention.

**Evidence** — [Worker ownership and suite architecture](01-test-architecture.md), [full-run history and historical fixture costs](03-historical-gate-evidence.md) and [parallel scheduling research](04-modern-testing-practices.md).

**Consequence** — A parallel run can interfere with staging and queued jobs or change verdicts. Database bootstrap per worker and contention can also limit throughput.

**Recommendation** — Prove resource ownership and test independence first. Compare bounded worker counts against the serial baseline and target the seven managed rehearsal setups that took 229.10 seconds. Roll back any change that alters coverage, required skips, cleanup, or behavior.

## Distribution

Workflow and runtime findings affect developers and the complete candidate gate. The coverage path issue is isolated to the Linux covered command. Twelve quality actions span backend core, managed packages and frontend shared code. The highest-priority test refactor concerns the managed handoff harness.

## Cross-Finding Analysis

AUDIT-001 and AUDIT-002 intersect when a developer or a scheduler selects a smaller set. Its time is useful only if the requested assertions ran. AUDIT-002 and AUDIT-003 share test independence and mutable resource ownership as rollout prerequisites.

## Roadmap

1. Measure and publish the local selection workflow. Repair and verify the covered backend command and diagnose the frontend timeouts before relying on the complete verdict. This addresses AUDIT-001, AUDIT-004 and AUDIT-005.
2. Fix handoff ordering, misleading assertions and selected behavior gaps before promoting those groups to default focused or parallel execution. This addresses AUDIT-002.
3. Establish isolated full-gate experiments and compare timing, outcomes, coverage and cleanup before changing scheduling. This addresses AUDIT-003.
4. Shadow change-based execution, then adopt it only after the applicable acceptance gates in the [implementation plan](08-test-improvement-plan.md).

## Rollout Safety

Keep a serial reproduction route and the full coverage thresholds. Compare required outcomes and skip reasons on the same revision and platform. Preserve existing release acceptance, real infrastructure and role proofs. If the focused lane misses a representative regression or a worker interferes with another worker's state, restore the previous applicable route and revise the selection or isolation design.

## Appendices

### Test quality action index

| File path | Test name or contract | Type | Problem | Recommendation |
| --- | --- | --- | --- | --- |
| `tests/dashboard_packages/test_theiss_v2_browser_stage.py` | Six `_STAGED` consumers | TEST-REWRITE | Producer dependency can silently skip selected assertions. | Replace test-to-test state with owned fixtures. |
| `tests/dashboard_packages/test_theiss_v2_browser_stage.py` | `test_network_absence_never_reports_the_repository_stacks` | TEST-REWRITE | The test reproduces the filtering predicate. | Call the real scope filter with controlled subprocess output. |
| `tests/dashboard_packages/test_batch_repository.py` | Exact-once claim and renewal/revocation | TEST-REWRITE | Sleeps do not establish an overlapping database operation. | Observe bounded lock readiness and keep the final-state assertions. |
| `tests/dashboard_packages/test_dashboard_query_api.py` | Missing audience and unknown field | TEST-REWRITE | Real database setup for status-only assertions. | Use the real router and exception handler to assert the problem response and zero service queries. |
| `frontend/src/shared/api/__tests__/errorMessages.test.ts` | Detail and default fallback | TEST-REWRITE | Known codes or constants bypass the asserted fallback. | Exercise unknown upload status codes and preserve separate RFC normalization coverage. |
| `tests/test_upload_api.py` | Overwrite, append and correlated enqueue | TEST-REWRITE | Status checks do not prove forwarded mode. | Parameterize the enqueue contract and preserve actual processing coverage. |
| `tests/test_deps.py` | `test_get_db_session_usable` | TEST-REWRITE | The client overrides the dependency under test. | Query through the real dependency and verify cleanup. |
| `tests/test_layouts.py` | `test_delete_layout_admin_success` | TEST-UPDATE | HTTP 204 alone leaves durable removal untested. | Prove the committed row exists before deletion and is absent after it using independent reads. |
| `tests/test_layouts.py` | `test_get_layouts_list` | TEST-UPDATE | Any unrelated row satisfies the assertion. | Check the exact seeded ID and shape in a controlled collection. |
| `tests/test_security.py` | `test_same_password_same_hash` | TEST-DELETE | Repeats salted hash and verification behavior. | Keep the equivalent accurately named regression. |
| `tests/test_route_response_shapes.py` | Anonymous-object sweep and detector-only controls | TEST-DELETE | The same operations already require named component references. | Preserve the stronger and credential-field checks. Remove the private detector if it has no remaining caller. |
| `docs/06-backend/testing.md` | Database recreation lock | DOC-UPDATE | The guide attributes a PostgreSQL lock to Redis. | Document the per-database advisory lock and admin connection. |

### Audit scope

The inventory is exhaustive at the file level. The quality review used block-level source and test inspection, production contract tracing, independent review and selected reproductions. It does not establish complete behavioral coverage for every case. Historical logs and current measurements are identified separately in their phase reports. No code, tests, runner configuration, acceptance status or task dispatch changed during this audit.
