---
phase: 07-execution-strategy
executed: 2026-11-12
executor: auditor
problems-only: true
findings: 2
by-severity:
  CRITICAL: 0
  HIGH: 1
  MEDIUM: 1
  LOW: 0
---

# Phase 07 — Findings

## Summary

The developer workflow needs a repeatable feature-level check and a complete gate with clear ownership. Repository entry points already support explicit Python and Vitest selection, while backend coverage and release evidence have separate conditions. The strategy below starts with explicit selections and keeps complete merge or release validation available during the transition.

## Findings

### STRAT-001 — The current commands leave contributors to decide how much evidence a feature needs

**Severity** — HIGH

**Zone** — “Local development and candidate validation”

**Observation** — The backend selector accepts raw pytest arguments, and the default frontend test script enables full-tree coverage. There is no versioned fast suite preset or changed-path dependency map in those entry points.

**Evidence** — `Invoke-TestSelect` and `Invoke-FeTest` in the root PowerShell entry points, the scripts in `frontend/package.json`, and the current suite inventory. [Architecture](01-test-architecture.md), [historical runtime](03-historical-gate-evidence.md).

**Consequence** — Contributors have a choice between assembling selections individually and rerunning the complete gates. A selection formed only from similarly named files can miss shared authorization, database or cross-language contracts.

**Recommendation** — Provide named, reviewed local selections with companion risk tests and a documented full-run fallback. Give the complete gate an explicit owner before making focused checks the default developer workflow.

### STRAT-002 — Platform and release exclusions require their own accountable verification paths

**Severity** — MEDIUM

**Zone** — “Full validation and release”

**Observation** — The default backend expression deselects `release`, and the Linux pytest run records platform and tool skips. Browser acceptance, installed-wheel evidence and artifact inspection have separate project prerequisites.

**Evidence** — Backend pytest configuration, the default run's skip/deselection ledger, the offline installed test, and the existing Theiss roadmap's browser and installation gates. [Architecture](01-test-architecture.md), [Theiss roadmap](../../plans/codex/theiss-roadmap.md), [deployment guide](../../../docs/10-deployment/deployment.md).

**Consequence** — A successful general gate cannot stand in for Windows-only checks or installed, live-browser and artifact evidence. Changes to runner layout can change the set of effective skips even when all selected checks pass.

**Recommendation** — Track expected skip reasons and release evidence separately by platform, candidate and owner. Require an explicit result for each applicable prerequisite and preserve the existing opt-in semantics.

## Distribution

One finding concerns developer feedback and selection coverage. One concerns complete validation across runner platforms and release boundaries.

## Cross-Finding Analysis

Both findings arise at the boundary between execution scope and the evidence expected from a result. Explicit lane contracts make selection and platform exclusions visible to developers and reviewers.

## Roadmap

1. Pilot explicit local selections and add a reproducible risk matrix. Validate that service-free candidates run without starting PostgreSQL or Redis, and that feature-level API selections use the correct test infrastructure.
2. Establish an authoritative complete run on the exact merge or candidate revision and preserve coverage and skip evidence. Apply STRAT-001 and STRAT-002 before changing the default developer instructions.
3. Shadow proposed change-based selection against the complete run, and validate any parallel mode separately. Preserve a serial entry point throughout.

## Rollout Safety

Before changing the default instructions, run the fast route and complete gates on the same change and archive both selections, exits and skipped checks. Use independent disposable resources for any concurrency pilot. If a representative regression is missed, a job selects zero tests unexpectedly, or an infrastructure check skips unexpectedly, revert that routing rule to the complete applicable gate. Keep coverage enforcement at the complete gate until any successor produces equivalent coverage over the same source scope.

## Appendices

### Execution lanes

| Lane | Trigger | Evidence and scope | Proposed service-level target |
| --- | --- | --- | --- |
| Edit loop | While editing a module or component | Explicit test file or node ID, plus a companion service or UI test when the contract crosses a boundary. Keep watch mode for iterative frontend work. | Warm representative check p50 at most 30 seconds. |
| Local feature check | Before a feature is handed off or pushed | Named service-free checks and the applicable feature contract set. Use Linux Compose when native dependencies or integration fixtures require it. Log selected scope. | p50 at most 90 seconds and p95 at most 3 minutes for ordinary feature changes. |
| PR early feedback | Every proposed merge or equivalent candidate update | Run the fast baseline and reviewed change-specific regression checks. Run the full gate in parallel or immediately after the early lane, according to available runner capacity. | Early feedback p95 at most 5 minutes. |
| Complete merge or candidate validation | Before accepting the exact revision | Default Python suite with live 65% coverage via a verified writable coverage path, full frontend coverage at existing floors, lint, type checks, frontend build, migration drift where applicable and the platform-specific complement. Record required counts and coverage artifacts. | Initially match the measured serial baseline. After an isolation-qualified pilot, target at least 25% less wall time with equivalent outcomes. |
| Nightly | Scheduled once an owned runner exists | Reconcile skip reasons and full results. Run order-variation and isolation checks in dedicated resources, with integration checks that require extra services when applicable. | Review any failure or unexplained skip the next workday. |
| Release | Candidate-specific, under existing prerequisites | Installed offline wheel and real role checks, live browser journeys, PNG/PDF artifact inspection and any applicable rollout or migration rehearsal. Attribute results to the approved candidate. | Preserve the existing candidate acceptance policy. |

The targets are proposed engineering budgets. Measure from invocation to result, and report sample size, workload mix, runner, warm/cold state and coverage mode. Collect at least 20 ordinary change samples before treating a p95 estimate as rollout evidence. Keep expensive or cross-cutting changes visible as a separate workload.

### Initial selection rules

| Change surface | Minimum focused checks | Escalation |
| --- | --- | --- |
| Pure transformation, DTO validation, calculations | Explicit changed-area Python tests and one boundary contract if inputs or outputs change. | Shared DTO, serialization or generated contract changes run both affected layers and the complete applicable gate. |
| Auth, permissions, dependency injection, resource visibility | Auth and resource scope tests with allow and deny cases, API response contracts, and real integration where Redis/DB semantics are involved. | Changes to shared auth, app wiring, schemas or error handling trigger the complete applicable gate. |
| PostgreSQL repositories, migrations or connection lifecycle | Repository and real PostgreSQL integration tests, relevant API behavior, migration drift and role checks for role changes. | Migration, global session and fixture changes trigger complete Linux validation. |
| Upload, RQ, batch publication or Theiss queries | Select applicable data/worker and managed dashboard checks. Include atomic commit or rollback, retry, authority, generation fences and public parity where touched. | Shared staging, queue topology, security or publication contracts trigger complete validation. |
| React component or UI logic | Explicit Vitest file selection without coverage for the edit loop. Include the nearest page-level behavior when user-visible data flow changes. | Shared setup, router, auth, API adapter, enum/API shape or Vite config changes run the broader frontend set and backend contract tests where applicable. |
| Unknown paths, renames, missing comparison base, runner config or locks | Report the reason and expand to the complete applicable lane. | Include both layers when ownership or reverse dependencies are ambiguous. |

Use exact node IDs and files for the first rollout. An eventual mapping should account for staged, unstaged and untracked local files when requested, compare PRs against the target merge base, handle rename/delete pairs, deduplicate inputs, and fail on unresolved paths or unexpectedly empty required selections. Treat Git's failed-test cache and Vitest related mode as iteration helpers. Keep the serial complete command available when the mapping cannot establish the affected scope.

### Commands available today

Run from the repository root after starting test services for DB/Redis selections:

```powershell
.\Makefile.ps1 test-select tests/test_time_utils.py tests/test_pydantic_models.py -q
.\Makefile.ps1 test-select tests/test_dashboards_api.py -q
npm --prefix frontend run test -- src/shared/types/__tests__/enums.test.ts --coverage.enabled=false
.\Makefile.ps1 fe-test
```

These are scope examples. The native audit proof ran 132 tests across time utilities, validators, Pydantic models, graph service and layout service with unusable PostgreSQL and Redis endpoints. It completed in 15.61 seconds from invocation, including 6.22 seconds reported by pytest. This establishes one service-free slice. The named local wrapper still needs representative timing and isolation checks for its final inventory.

For a covered backend run on the prepared test stack, use the direct Compose form below while PERF-003 is open. Give it exclusive use of the configured test Redis queue. For concurrent jobs, provision separate test projects, ports and Redis resources. With no explicit token, the harness generates its own run identifier. The documented `test-all` target's default coverage path failed in the Linux image diagnostic. Both complete suites run separately from the existing `check` aggregate. [Current runtime evidence](02-performance.md).

```powershell
docker compose -p mkobi-test -f docker/docker-compose.test.yml run --rm -T --no-deps `
  -e COVERAGE_FILE=/tmp/.coverage test-app pytest `
  -o cache_dir=/tmp/pytest_cache --cov=src/mkobi --cov-report=term-missing
```
