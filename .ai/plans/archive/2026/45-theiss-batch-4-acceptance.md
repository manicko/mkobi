# Theiss batch 4 acceptance

Reviewed delivery through `5731fbac` on 2026-11-12. The [implementation record](../44-theiss-batch-4-verification-and-test-isolation.md) contains the full regression results. The live rollback artifact records application revision `9afa8a1e`.

| Task | Codex decision | Evidence |
| --- | --- | --- |
| [096](../../tasks/done/096-rehearse-live-same-dashboard-rollback_DONE.yaml) | Accepted as synthetic HTTP rollback evidence. Rebuild the image pair before using it for candidate acceptance. | The captured run advances the same binding 1→2→3 through public preview/apply, preserves graph and layout IDs, rows, publication revision and reset epoch, and records two definition-only 409 refusals and teardown. Codex verified the retained image IDs and loaded package versions in network-disabled containers. The prepared-batch fence has separate in-process evidence in 088. |
| [101](../../tasks/done/101-isolate-handoff-and-batch-tests_DONE.yaml) | Accepted | Standalone handoff plus 43 passed and 1 skip in each module order. The fixture removes order-dependent skips and lock tests observe the real PostgreSQL blocker. `f4a44139` and `fe2b9c39` form one rollback unit. Session teardown is covered by 105. |
| [102](../../tasks/done/102-qualify-worker-test-resources_DONE.yaml) | Accepted for per-run Redis queue ownership | Codex reran all 12 tests in Linux on an isolated Redis network and found zero finished-registry keys afterward. The suite checks neighboring jobs and the killed-consumer path. It does not qualify the full xdist workload. |
| [103](../../tasks/done/103-implement-local-test-shadow_DONE.yaml) | Accepted for local advisory routing on the current checkout | Codex reran 10 host contracts, including rename and full-required routing. Candidate provenance and PowerShell replay need 107 before paired shadow evidence. |
| [104](../../tasks/done/104-measure-managed-rehearsal-reuse_DONE.yaml) | Accepted for the measured module | Independent validation covered 11 cases and the isolated mutation path. The record preserves all seven previous test IDs, adds four, and records one 124 s → 96 s comparison with detached snapshots. Treat the measurement as scoped to that comparison. |

Codex also reran 22 rollback driver contract tests. The broader package selection (1,269 passed, 3 skipped), lint and typecheck come from batch evidence. This review did not repeat the full covered suites or live HTTP rehearsal.

## Findings and next work

- [109](../../tasks/done/109-scope-rollback-variant-build_DONE.yaml) corrected the image build after this review found 1,979 files in the V2 resource anchor. The clean-image rollback replay is archived with the task.
- [107](../../tasks/done/107-bind-test-shadow-to-checkout_DONE.yaml) corrected the checkout provenance and PowerShell replay gaps found at this review.
- [108](../../tasks/done/108-benchmark-frontend-test-workers_DONE.yaml) collected the frontend worker comparison from the test audit. Test defaults were preserved.
- The concurrent test workflow delivered [105](../../tasks/done/105-close-test-harness-follow-ups_DONE.yaml) at `fcf03b75` and `52ae77df`. The review confirmed teardown uses the creating starter. The `src/` change is a docstring update. Its recorded Linux run reports 36 passed and one Docker CLI skip, owned database removal with the neighbor preserved, and 21 settle checks. This let [106](../../tasks/done/106-isolate-explicit-token-worker-staging_DONE.yaml) proceed with explicit-token worker isolation.
- Run the complete covered candidate gate before TQ-01 acceptance. Collect paired shadow evidence after 107 and the complete gate. Hosted integration awaits a confirmed runner and owner.

## Gates

- **Presentation and V1 (`G-PRESENTATION`, `G-B05`)** were waiting on the coordinated live handoff at this review. Codex later accepted [082](../../tasks/done/082-stage-owned-browser-acceptance-fixture_DONE.yaml) and started browser verification. [Current browser evidence](48-theiss-browser-handoff-acceptance.md).
- **Integrated candidate (`G-CANDIDATE`, `G-DV2-5`)** retains 096 as the deployed rollback proof. Release-candidate acceptance still requires the clean replay, the browser and export gates, and accepted managed-batch evidence on the same candidate.
- **B07 and release** remain on the [approved candidate and sizing chain](29-theiss-b07-sizing-gate.md). No synthetic evidence authorizes real data or production activation.

Theiss milestone progress remains **9 of 16 (56.25%)**. The [roadmap](theiss-roadmap.md) records current ownership and dispatch.
