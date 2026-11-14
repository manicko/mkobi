# Theiss batch 2 acceptance and next work

Historical batch record. The [batch 3 review](44-theiss-batch-3-acceptance.md) records the subsequent acceptance of 093–095 and 059 and the revised 096 contract.

Reviewed `fca8ce11` on 2026-11-11 against the original and corrective criteria. [Batch 2 delivery record](../40-theiss-batch-2-remediation-081-092.md).

| Tasks | Decision and evidence |
| --- | --- |
| 081 | Accepted. Fresh two-origin evidence records 39 market, 42 structure and 57 combined rows under the effective 61 total and 15 per graph. The combined request reports its limit. The earlier 079 capture describes a different build and cap. |
| 082 | Reopened for handoff. The corrected stage demonstrates real V1 binding, V2 publication and socket queries. The record says it was unconsumed and removed at 21:37Z, before its own stated 23:01:57Z expiry. The recorded mounted tree was dirty. A fresh, attributable handoff is needed for the browser checks. |
| 083, 084, 087 | Earlier preparation acceptance stands. The worker-order repair, corrected PNG command and inventory round trip are recorded. |
| 085, 090–092 | Accepted as inspector preparation. Independent rerun passed 119 focused frontend tests. The saved PDF passed real Poppler inspection with four A3 pages and nine checks. Browser downloads and rendered typography remain separate acceptance criteria. |
| 086 | The derived-image bootstrap, offline preflight and deadline implementation are delivered. Review found that the wrapper removes a container by a reusable name after any run result, including name conflict, and suppresses cleanup failure. Task 095 is required before 045. |
| 088 | Accepted for the same-dashboard application rehearsal. The definition advanced 1→2→3 with preserved identities and both stale-generation and prepared-batch fences. Task 096 covers the ordinary HTTP deployment path through a trusted resource switch. |
| 089 | Accepted. Startup resets only on explicit request, with existing safety guards retained and admin seeding after reset. |

The implementor's broad backend run recorded 3,152 passed, 13 skipped and one graph-access test failure. Frontend selection, lint, build and declared source typecheck results are recorded in the delivery report. The graph endpoint defaults to 100 results and the admin test inspects only its first page. The ordering failure warrants a scoped test fix. Verify the source of accumulated rows before changing fixture teardown. Use a fresh per-run database for the quality gate.

Independent Linux checks passed 214 tests with one Docker-dependent skip across live-query checks, browser staging, rollback, database startup and access filters. The graph-access test passed in this selection. The reported failure remains tied to the larger suite order. The browser-stage container was absent at recheck. A separate bootstrap and deadline selection passed all 15 tests. That selection does not cover the name-conflict cleanup defect assigned to 095.

## Gate decisions

081 clears the row-budget evidence requirement for presentation. DV2-3-VERIFY and B05 still need a usable handoff and actual browser checks. Export and batch acceptance then need their respective browser evidence. Candidate acceptance needs same-build integration and rollback evidence. B07 candidate approval remains pending, 045 also needs 095, and 046 follows the accepted 045 wheel report. G-INSTALLED requires both reports. G-SIZING and 028 remain blocked on the bounded measurement and approved bounds. Task 059 awaits the test fixes and fresh repeatable suites. No additional roadmap milestone passes acceptance.

## Ready tasks

| Task | Outcome |
| --- | --- |
| [082](../../tasks/done/082-stage-owned-browser-acceptance-fixture_DONE.yaml) | Recreate and verify the populated target for a coordinated Codex browser session. |
| [093](../../tasks/done/093-fix-graph-access-test-isolation_DONE.yaml) | Preserve the admin access assertion across paginated results and suite ordering. |
| [094](../../tasks/done/094-stabilize-parity-deadline-regression_DONE.yaml) | Make the existing late-writer regression independent of thread startup timing. |
| [095](../../tasks/done/095-protect-offline-bootstrap-container-ownership_DONE.yaml) | Settle and verify only the offline container created by the current run. |
| [096](../../tasks/done/096-rehearse-live-same-dashboard-rollback_DONE.yaml) | Exercise the trusted resource switch over live HTTP on isolated synthetic data. |

093–095 have no pending prerequisites. 094 and 095 touch the same test file. 082 and 096 need separate owned Docker projects or separate run windows. The live browser checks remain Codex-owned.
