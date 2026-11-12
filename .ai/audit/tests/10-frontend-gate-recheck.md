---
phase: 10-frontend-gate-recheck
executed: 2026-11-12
executor: test-engineer
problems-only: true
findings: 1
by-severity:
  CRITICAL: 0
  HIGH: 0
  MEDIUM: 1
  LOW: 0
---

# Phase 10 — Findings

## Summary

The full Vitest coverage suite, ESLint, and production build passed on `a911e54b126df8d767d8b6bda6b4d35a1195eb1a` with a clean frontend worktree. This candidate includes test and timeout changes after the previous audit revision `c2868c85`. Vitest passed all 1,182 tests across 73 files and met all four coverage floors. Both previously failing cases passed with their 80-second budgets. The beyond-200 candidate test still took 31.928 seconds, and its file was the slowest reported in the run.

## Findings

### FE-RECHECK-001 — A managed dashboard interaction still exceeds its previous 30-second budget

**Severity** — MEDIUM

**Zone** — “Managed dashboard interaction performance”

**Observation** — The test that loads and selects candidates beyond 200 passed in 31.928 seconds under the candidate's 80-second timeout. The sorted union test passed in 8.784 seconds. The `ManagedDashboardView` file took 109.915 seconds as reported by Vitest.

**Evidence** — The test report records the individual durations. The earlier full run on `c2868c85` timed out on these two cases at their previous 30-second deadlines. Frontend test files and runner timeout configuration changed between the two revisions. [Test results](../../tmp/frontend-gate-recheck/coverage-results.json), [previous profile](02-performance.md#current-full-frontend-profile), [current interaction tests](../../../frontend/src/features/dashboards/__tests__/ManagedDashboardView.test.tsx).

**Consequence** — The full gate passed on this candidate. The case still has substantial runtime, and the elapsed time difference between the two revisions cannot isolate the effect of worker contention or interaction setup.

**Recommendation** — Keep the covered run and the behavioral assertions. Use same-revision comparisons when testing worker counts or reducing render and interaction setup cost. Record repeat runs before drawing a conclusion about stability.

## Distribution

The only performance finding concerns a managed dashboard interaction in the full frontend suite. Coverage, lint and build all returned exit 0.

## Cross-Finding Analysis

The finding is independent of lint and build.

## Roadmap

1. Use this successful covered run as a reference for `a911e54b`.
2. Compare bounded worker settings and instrument the managed interaction on a matched candidate. Preserve pagination, late selection, idempotence, deselection and clearing assertions. [Implementation plan](08-test-improvement-plan.md).

## Rollout Safety

Keep the existing coverage floors and configured case budgets during the first comparison. Preserve the exact covered test inventory. Gate repeatability on repeated full runs tied to the same candidate. This recheck records one execution of each frontend gate.

## Appendices

| Gate | Exit | Launcher time | Result |
| --- | ---: | ---: | --- |
| Full Vitest coverage | 0 | 130.325 s | 73 files and 1,182 tests passed. Vitest reported 128.08 s. |
| ESLint | 0 | 31.228 s | No ESLint diagnostics. |
| Production build | 0 | 19.703 s | TypeScript build and Vite bundle completed. Vite reported 7.37 s and warned about chunks above 500 kB. |

| Coverage metric | Observed | Required |
| --- | ---: | ---: |
| Statements | 85.84% | 42% |
| Branches | 79.62% | 47% |
| Functions | 85.56% | 31% |
| Lines | 88.60% | 42% |

Commands ran serially on Windows using Node 24.15.0, npm 11.12.1 and Vitest 4.1.7. PDF inspection tools were available. Coverage and production build outputs went under audit scratch storage. The existing `frontend/dist` and the tracked frontend tree were preserved.

```powershell
npm --prefix frontend run test -- --coverage.reportsDirectory=C:/py_dev/mkobi/.ai/tmp/frontend-gate-recheck/coverage --reporter=default --reporter=json --outputFile.json=C:/py_dev/mkobi/.ai/tmp/frontend-gate-recheck/coverage-results.json
npm --prefix frontend run lint
npm --prefix frontend run build -- --outDir C:/py_dev/mkobi/.ai/tmp/frontend-gate-recheck/build
```

Raw logs and process verdicts are in [frontend gate recheck scratch output](../../tmp/frontend-gate-recheck/).
