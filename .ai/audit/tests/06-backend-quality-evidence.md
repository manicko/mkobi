---
phase: 06-backend-quality-evidence
executed: 2026-11-12
executor: test-engineer
problems-only: true
findings: 7
by-severity:
  CRITICAL: 0
  HIGH: 0
  MEDIUM: 3
  LOW: 4
---

# Phase 06 — Findings

## Summary

The backend quality review examined the identity, dashboard, data and platform zones outside managed dashboard packages. The findings compare assertions and fixtures with the production entry points those tests claim to exercise. The highest-priority gaps are upload mode forwarding, actual use of the database dependency, and durable layout deletion. A separate researcher confirmed the first five test findings. The engineer and auditor independently verified the documentation discrepancy and the deletion gap.

## Findings

### BEQ-001 — Upload tests can pass when both processing modes reach the worker as the same mode

**Severity** — MEDIUM

**Zone** — "BE-DATA · Upload, aggregation, processing, storage and background jobs (22 files)"

**Observation** — The overwrite and append API tests each assert HTTP 201. The queue boundary test asserts task ID, dashboard and staging path but omits mode. The end-to-end upload test supplies overwrite directly when it invokes the worker.

**Evidence** — `test_upload_mode_overwrite`, `test_upload_mode_append` and `test_upload_submits_job_with_correlated_task_id` in [upload API tests](../../../tests/test_upload_api.py:359), the worker invocation in [end-to-end upload](../../../tests/test_e2e_upload.py:136), and mode forwarding in the [upload route](../../../src/mkobi/api/routes/upload.py:278).

**Consequence** — These assertions leave a regression at the HTTP-to-queue boundary undetected even though append and overwrite can produce different persisted results.

**Recommendation** — Parameterize the queue boundary assertion by mode and check the exact submitted mode alongside task, dashboard and file correlation. Retire the two status-only cases after the stronger check passes for both explicit inputs. Cover the default separately if it is part of the public request contract. Retain invalid-mode and real processing coverage. Classification `[TEST-REWRITE]`.

### BEQ-002 — The database dependency's usability test calls an overridden session provider

**Severity** — MEDIUM

**Zone** — "BE-PLATFORM · Application wiring, documentation, schema/migrations, HTTP and infrastructure (39 files)"

**Observation** — The test claiming to verify session usability requests `/auth/me` using `async_client`, whose fixture overrides `get_db_dependency`. The direct dependency test checks the yielded type and exhausts the generator.

**Evidence** — [Dependency tests](../../../tests/test_deps.py:33), [client override](../../../tests/conftest.py:877), [dependency implementation](../../../src/mkobi/api/deps.py:130) and the authenticated request with response assertions in [auth tests](../../../tests/test_auth.py:119).

**Consequence** — The usability assertion can stay green if the production dependency yields an unusable session, while duplicating an HTTP authentication happy path.

**Recommendation** — Exercise the production dependency directly with a real test database query and observable context cleanup. Retire the proxy check when the direct lifecycle test and authenticated HTTP checks pass. Classification `[TEST-REWRITE]`.

### BEQ-007 — A successful layout delete response does not prove the removal was committed

**Severity** — MEDIUM

**Zone** — "BE-DASH · Dashboard configuration, graph/layout and filters (10 files)"

**Observation** — The admin delete API case flushes its seed and checks HTTP 204. The service integration case checks a boolean and the repository case verifies its own session. The production service owns the commit.

**Evidence** — [Layout API test](../../../tests/test_layouts.py:184), [service integration test](../../../tests/test_services_integration.py:573), [repository test](../../../tests/test_repositories.py:582) and [layout deletion service](../../../src/mkobi/services/layout_service.py:173).

**Consequence** — A successful response and session-local deletion can leave the previously committed row visible to subsequent requests if the service commit is lost.

**Recommendation** — Commit an owned seed, verify it is visible through an independent connection, call the delete API, then verify that an independent connection no longer sees that UUID. Clean up the owned row even if the assertion fails. Preserve the authorization and managed-mutation checks. Classification `[TEST-UPDATE]`.

### BEQ-003 — Layout listing can pass without returning the layout created for the test

**Severity** — LOW

**Zone** — "BE-DASH · Dashboard configuration, graph/layout and filters (10 files)"

**Observation** — `test_get_layouts_list` seeds a layout, discards the returned ID and asserts a successful non-empty array.

**Evidence** — [Layout list test](../../../tests/test_layouts.py:60) and [layout routes](../../../src/mkobi/api/routes/layouts.py).

**Consequence** — Any unrelated visible layout satisfies the body assertion if the test's row is missing.

**Recommendation** — Retain the seeded ID and assert the intended row and required response fields in a controlled scope. Respect the collection contract if the row may occur on a later page. Classification `[TEST-UPDATE]`.

### BEQ-004 — Two password tests repeat the same expensive salting and verification checks

**Severity** — LOW

**Zone** — "BE-AUTH · Identity, authorization, password, users and abuse resistance (25 files)"

**Observation** — `test_same_password_same_hash` and `test_password_hash_uniqueness` each hash the same input twice, require unequal results and verify both hashes. The first test's name contradicts its assertion.

**Evidence** — [First test](../../../tests/test_security.py:57), [duplicate test](../../../tests/test_security.py:355) and [password helper](../../../src/mkobi/core/security.py).

**Consequence** — One test repeats two real bcrypt hash operations and two verifications without adding a separate assertion.

**Recommendation** — Keep the accurately named salting regression and retire the duplicate. Retain separate wrong-password and input-boundary checks. Classification `[TEST-DELETE]`.

### BEQ-005 — Two OpenAPI checks enforce the same named response shape on the same operations

**Severity** — LOW

**Zone** — "BE-PLATFORM · Application wiring, documentation, schema/migrations, HTTP and infrastructure (39 files)"

**Observation** — The two tests iterate the same operation table. The stronger test requires a named `$ref` resolving to a declared component. The weaker detector flags only shapes without `$ref`.

**Evidence** — [Named response and anonymous detector tests](../../../tests/test_route_response_shapes.py:79).

**Consequence** — A passing named-component check already precludes the failure detected by the second application assertion.

**Recommendation** — Keep the named-component and credential-field checks. Remove the redundant case and remove the detector controls and helper only if a usage search confirms they have no other consumer. Classification `[TEST-DELETE]`.

### BEQ-006 — The test guide identifies the wrong service as the database recreation lock owner

**Severity** — LOW

**Zone** — "BE-PLATFORM · Application wiring, documentation, schema/migrations, HTTP and infrastructure (39 files)"

**Observation** — The test guide calls the database recreation lock Redis-based. The starter calls a PostgreSQL advisory lock on its admin connection and holds it across the recreation and migration sequence.

**Evidence** — [Test guide](../../../docs/06-backend/testing.md:269), [advisory lock implementation](../../../src/mkobi/db/test_database_lock.py:93) and [starter call](../../../src/mkobi/db/starter.py:389).

**Consequence** — A contributor diagnosing contention or planning fixture parallelism is directed to the wrong service.

**Recommendation** — Update the description to identify the per-database PostgreSQL advisory lock and the admin connection lifetime. Classification `[DOC-UPDATE]`.

## Distribution

Platform contains three findings and dashboard contains two. Identity and data each contain one. The review names the exact affected test seams, with the exhaustive file inventory supplied by the architecture phase.

## Cross-Finding Analysis

BEQ-001, BEQ-002, BEQ-003 and BEQ-007 share a gap between the behavior named by a test and the assertion at the relevant boundary. BEQ-004 and BEQ-005 are independently established duplicates. BEQ-006 is a documentation discrepancy.

## Roadmap

1. Add the mode and dependency assertions for BEQ-001 and BEQ-002. Confirm each check fails for a test-only counterexample before replacing the existing case.
2. Strengthen the layout list assertion for BEQ-003 with its own fixture row and the durable deletion assertion for BEQ-007 with a committed fixture row and independent reads.
3. Consolidate proven duplicates from BEQ-004 and BEQ-005 after checking their surviving contracts and running the focused groups.
4. Correct BEQ-006 alongside the runner prerequisites and verify it against the starter and the lock implementation.

## Rollout Safety

Land stronger assertions before retiring the older tests. Run the focused API or integration groups with PostgreSQL where needed, and retain the relevant user-facing and negative regressions in the full gate. Restore the retired test if review identifies a distinct contract lost during consolidation.

## Appendices

The audit classified issues by existing observable behavior and the project rules. Runtime timing and coverage evidence are tracked in [Phase 02](02-performance.md). The [architecture inventory](01-test-architecture.md) records all four backend blocks. No source, test or runner settings were edited for this analysis.
