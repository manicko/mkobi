# Test improvement execution

This ledger tracks implementation of the [phased test improvement plan](../audit/tests/08-test-improvement-plan.md). Existing Theiss candidate evidence remains attributable to its recorded revision. Repository-wide workflow milestones have independent acceptance. [Roadmap](codex/theiss-roadmap.md).

**Current review, 2026-12-02:** 199 and
[201](../tasks/done/201-isolate-audience-migration-revision-and-qualify-current-gate_DONE.yaml)
are accepted. The qualified source `97ddbede` passes the complete covered backend
gate: 3,650 passed, 41 declared skips, 1 deselected, zero failures, 85.45%, exit 0.
Codex independently reran 23 PostgreSQL migration/policy/retention checks. The
earlier red `5ce132aa` result remains historical. Merge is approved against
`a441e6a1`, with reconciled documentation, but no shared-branch merge occurred:
the operation was rejected by approval policy. TQ-03's external CI inputs remain
missing. See [final review](codex/75-clean-checkout-gate-merge-review.md#codex-acceptance-of-task-201-and-final-merge-verdict).

| Block | Prerequisite | Status and evidence |
| --- | --- | --- |
| 0 · Baseline and scoped recipes | Existing audit | Backend and frontend baselines are recorded. The initial fast slices establish feasibility. Representative workload sampling remains part of rollout. |
| 1 · Local commands and full gate | Baseline | Accepted. [099](../tasks/done/099-publish-focused-test-commands_DONE.yaml) verified the scoped entry points and coverage exit behavior. Codex checked [113](../tasks/done/113-run-rollback-tests-in-linux-suite_DONE.yaml) against the Linux coverage log and ran the PowerShell complement on the host. |
| 2 · Test quality and isolation | Relevant baseline and task contracts | [100](../tasks/done/100-strengthen-test-contracts_DONE.yaml) passed 395 backend checks and 28 frontend checks. [101](../tasks/done/101-isolate-handoff-and-batch-tests_DONE.yaml) landed as `f4a44139` and `fe2b9c39`, which form one rollback unit. [113](../tasks/done/113-run-rollback-tests-in-linux-suite_DONE.yaml) restored the `git` prerequisite in the `test` stage and the optional `docker` seam, so the rollback suite now reports 28 passed and 0 skipped in the Linux image; the full covered gate on the current HEAD reports 3226 passed, 37 skipped, 1 deselected, 84.10%. [102](../tasks/done/102-qualify-worker-test-resources_DONE.yaml) isolated broker jobs and cleaned the owned finished registry. [105](../tasks/done/105-close-test-harness-follow-ups_DONE.yaml) verified database teardown and settle documentation. [106](../tasks/done/106-isolate-explicit-token-worker-staging_DONE.yaml) passed 125 tests with two workers. [110](../tasks/done/110-reject-ambiguous-test-run-tokens_DONE.yaml) closed the cross-token collision and aligned database fixtures and settle documentation with their tested behavior. |
| 3 · Benchmarks and fixture optimization | Relevant isolation and test repairs | [104](../tasks/done/104-measure-managed-rehearsal-reuse_DONE.yaml) recorded 124 s to 96 s on the scoped rehearsal module with detached snapshots. [108](../tasks/done/108-benchmark-frontend-test-workers_DONE.yaml) measured frontend worker counts; `--maxWorkers 4` was fastest (113.47 s mean, 1.2% spread) but not significant at n=3, so no default changed. [111](../tasks/done/111-benchmark-postgresql-test-workers_DONE.yaml) measured `-n 2` at 1.47× serial and `-n 4` regressing because the test DB is capped at 1 CPU; serial stays the default and Codex owns the opt-in decision. |
| 4 · Shadow and adopt PR feedback | Fast commands and authoritative complete gate | [103](../tasks/done/103-implement-local-test-shadow_DONE.yaml) delivered advisory routing. [107](../tasks/done/107-bind-test-shadow-to-checkout_DONE.yaml) binds execution to the `Makefile.ps1` checkout, refuses a mismatched candidate or dirty tree with exit 3, and publishes a PowerShell-replayable host command; paired results still await the full covered gate. Hosted integration awaits a confirmed runner. |

## Candidate verification

- Frontend `52ae77df` passed all 1,181 tests across 73 files in 137.58 seconds from launch. Coverage was 85.88% statements, 79.67% branches, 85.56% functions and 88.64% lines. ESLint and production build exited 0. The frontend source and test inputs are unchanged in the covered backend candidate.
- Backend `cd1f6059` is pinned in a detached worktree and runs serially through the repaired coverage invocation on a dedicated Compose project. Ruff, mypy and migration drift passed on that checkout. The full covered result is pending.
- [113](../tasks/done/113-run-rollback-tests-in-linux-suite_DONE.yaml) added Git to the test stage and restored the Docker seam. The audited `85657b30` Linux log records 3,226 passed, 37 skipped, one deselected and 84.10% coverage. At `c94db53b`, Codex verified that the later commits did not change source, test or runner inputs and reran 28 rollback and 34 PowerShell cases on the host. This accepts the local covered entry point on the newer candidate.

## Findings

- Codex accepts `-n 2 --dist loadfile` as an advisory option for the four files measured by 111. The nine samples each passed 170 tests. Two workers reduced mean elapsed time from about 78 s to 53 s. Serial remains the complete gate.
- Worker database naming is parallel-safe: per-worker databases were dropped cleanly and no `rq:*` keys were left behind across the nine samples.
- The Docker-CLI seam regression introduced by `b1b785e3` (DV2-5 task 109) was invisible to that validator because it only inspected the production call path; 113 exposed it as a second prerequisite behind 113's Linux-image `git` gap.
- The shadow target is single-participant and assumes a clean checkout, and hosted adoption still lacks evidence, so adoption depends on a confirmed hosted runner.
- The frontend worker benchmark found no significant winner at three samples, so the frontend default stays unchanged — unlike the backend, where the 1-CPU test DB produced a clear `-n 2` win.
