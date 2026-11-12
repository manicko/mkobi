---
phase: 03-historical-gate-evidence
executed: 2026-11-12
executor: auditor
problems-only: true
findings: 3
by-severity:
  CRITICAL: 0
  HIGH: 1
  MEDIUM: 2
  LOW: 0
---

# Phase 03 — Findings

## Summary

This phase reviewed the recorded Linux Compose backend and Windows frontend gate history, earlier focused profiles, and the latest test-related commits. Two recent successful backend runs lasted 17:29 and 18:24 inside pytest, before frontend tests, Compose startup or other checks. Serial backend and frontend test elapsed times from the recovered gate evidence are consistent with a developer wait exceeding 20 minutes. The historical runs were performed before this audit. See [current runtime evidence](02-performance.md) for measurements from this audit.

## Findings

### HIST-001 — Running the complete backend and frontend gates sequentially can consume over 20 minutes

**Severity** — HIGH

**Zone** — “Developer feedback and full-gate history”

**Observation** — The repository has separate full backend and frontend targets. Recent backend and frontend successful timings add up to 19:31–20:33 across the observed ranges, before launcher or other quality-gate overhead. The backend and frontend sample totals are derived bounds across separate logs.

**Evidence** — `059c-full-run1.log` and `059c-full-run2.log` report 1,048.75 and 1,103.99 seconds with 3,170 passed, 13 skipped and one deselected in each default backend run. `impl-059-systemic-gate{1,2,3}.log` record 121.94, 123.60 and 129.40 seconds across 73 passing frontend files. For the older, explicitly attributed pair, task 059 recorded 1,105.15 and 1,139.17 seconds at `8d747543`. An earlier broad backend attempt in `val-gate-full-rerun.log` took 1,371.27 seconds with one graph access assertion failure, subsequently addressed by the 093 follow-up. The backend `test` target used in task 059 omits coverage instrumentation. [059 record](../../tasks/todo/059-verify-residual-quality-gates.yaml), [entry points](../../../Makefile.ps1).

**Consequence** — Developers who run both complete test targets after each feature pay the serial execution cost repeatedly. Running `test-all` also requests backend coverage, with its extra time to be measured on matched inputs.

**Recommendation** — Standardize a scoped local check first and retain a complete, separately owned coverage gate. Measure developer wall time from command launch through exit.

### HIST-002 — Repeated setup accounts for more than two minutes in a focused backend profile

**Severity** — MEDIUM

**Zone** — “Backend timing history”

**Observation** — Seven of the ten slowest entries in an earlier dashboard-packages prefix probe were function setup for the managed batch rehearsal module.

**Evidence** — `.ai/tmp/059-prefix-probe-run.log` lists those seven setup phases at 18.54–21.00 seconds each, 137.40 seconds in total, within a 674.00-second probe. That run selected dashboard packages plus an access-filter tail. A separate 30.01-second entry belongs to `test_bootstrap_shell_run_returns_a_typed_timeout_verdict`. Task 094 repaired a different deadline test. [Rehearsal tests](../../../tests/dashboard_packages/test_theiss_v2_managed_batch_rehearsal.py), [bootstrap timeout test](../../../tests/dashboard_packages/test_theiss_installed_release_check.py:4235), [094 repair record](../../tasks/done/094-stabilize-parity-deadline-regression_DONE.yaml).

**Consequence** — The historical profile identifies repeated setup as a concrete optimization candidate, including when a developer targets the dashboard package. The current audit must confirm which setup steps still dominate and where independent state is required.

**Recommendation** — Time setup substeps and preserve fresh state for publication, cancellation, reset and reconciliation. Reuse immutable inputs only after an isolation check. Verify current timings and the child-process mechanism before changing the bootstrap timeout test.

### HIST-003 — Contended frontend runs previously failed on test budgets after imports became faster

**Severity** — MEDIUM

**Zone** — “Frontend timing and failure history”

**Observation** — At `8d747543`, all three recorded frontend coverage attempts failed at a five-second per-test timeout, with different cases affected. HEAD `c2868c85` adds a 30-second general test budget and updates one explicit test budget.

**Evidence** — Task 059 records a 383.72-second pre-fix run and 99.50–145.00-second post-deep-import runs, with both source changes and timeout changes between candidates. Three later local `impl-059-systemic-gate*.log` runs passed. Vitest reports import, setup and environment as summed worker timings. [059 record](../../tasks/todo/059-verify-residual-quality-gates.yaml), [Vitest configuration](../../../frontend/vite.config.ts).

**Consequence** — The old five-second timeout caused false negatives even after the substantial improvement in overall suite time. The current timeout gives the slow cases room while making worker and environment cost worth measuring independently.

**Recommendation** — Benchmark bounded workers and coverage modes on the current revision. Evaluate import and environment costs per file, and treat the existing timeout as the acceptance baseline during comparison.

## Distribution

Two findings concern the local full-gate workflow and Linux backend profiling. One concerns the frontend runner and its host resources.

## Cross-Finding Analysis

HIST-001 reflects repeated use of full-suite costs that HIST-002 and HIST-003 help explain. The historical timings combine different candidate states and runner modes. Compare changes with a paired baseline before estimating savings.

## Roadmap

1. Capture current cold and warm scoped and full timings with a stated coverage mode. This establishes the comparison for HIST-001.
2. Profile representative managed rehearsal setup and frontend files under measured worker limits. Carry the confirmed candidates from HIST-002 and HIST-003 into the optimization backlog.
3. Measure both developer and complete gates before making a faster route the default.

## Rollout Safety

Retain the full targets and their coverage thresholds while evaluating selections and concurrency. Restore the previous serial commands if coverage, expected selections, reliability or resource isolation regresses.

## Appendices

The earlier pair at `37994b84` recorded 1,000.27 and 1,003.09 seconds and 2,886 selected cases. Sample sizes, revisions and modes differ from the recent runs. The exact revision of the `059c` and `impl-059-systemic` scratch logs is not attested by the logs themselves. The tracked 059 evidence remains the source for candidate acceptance status. [Earlier record](../../plans/codex/37-theiss-parallel-acceptance-preparation.md).

The 674.00-second prefix probe selected 1,249 cases. Summing its rounded visible durations gives about 295.45 seconds in setup, 332.02 in test calls and 33.05 in teardown. The log omits 380 calls shorter than 0.005 seconds. These aggregates cannot establish exact collection time. Module totals were 137.76 seconds for managed batch rehearsal, 79.14 for batch publication, 53.63 for installed-release harness checks, 51.56 for query calculations and 46.58 for source measurement. The installed-release harness checks in this probe are ordinary tests of its helper code. The actual offline installed-artifact test remained deselected.
