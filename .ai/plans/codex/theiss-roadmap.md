# Theiss dashboard roadmap

Codex owns this roadmap and the supporting plans in this folder. Agent batch plans and research live in the parent planning directory.

**56.25% accepted · 9 of 16 milestones · Reviewed 2026-11-11**

Count each milestone once Codex accepts its outcome. **In progress** means verification has started. **Pending** means the next action is ready. **Blocked** identifies the prerequisite holding up acceptance. The [active YAML queue](../../tasks/todo/) owns individual task status and dependencies.

| Milestone | Status | Evidence or next action | Open tasks |
| --- | --- | --- | --- |
| `B01–B04` · Resource, provisioning, ingestion and V1 queries | Accepted | Independent producer and query acceptance. [Plan 23](23-theiss-dashboard-implementation-execution.md) | — |
| `DV2-0` · Design decisions | Accepted | [Confirmed design](../../problems/02_theiss_dashboard_design_v2_spec.md) | — |
| `DV2-1` · Entity scope and ranking | Accepted | `d0f63624`, `22ec1aef` | — |
| `DV2-2` · Eleven V2 calculators | Accepted | 498 package checks. [Calculator acceptance](26-theiss-dashboard-design-v2-execution.md#dv2-2-verify--calculator-acceptance) | — |
| `DV2-3A` · Callable frontend commands | Accepted | `5f0d3b65` | — |
| `B06-A0` · Shared session safety | Accepted | `83ba630e` and [browser evidence](../_code-context/theiss-b06-a0-browser-verification-2026-11-06.md) | — |
| `DV2-3B` · Scoped host and controls | Accepted | `a7fafc50` | — |
| `DV2-3C` · Trusted layout and context | Accepted | `8ca501ea` | — |
| `DV2-3D` · Figures and palettes | Accepted | `7096e46f`, `3de7bac1`, typography repair 038 | — |
| `DV2-3-VERIFY` · Live V2 browser acceptance | Blocked | 081's live row-budget proof is accepted. Recreate the 082 target for the Plotly matrix (`G-PRESENTATION`). | [082](../../tasks/todo/082-stage-owned-browser-acceptance-fixture.yaml) |
| `B05` · V1 and shared browser regression | Blocked | Use the same 082 target to check retained V1 interactions and managed/unmanaged routing (`G-B05`). | Shares 082 |
| `DV2-4` · PNG and full-dashboard PDF | Blocked | Inspector preparation passed, including real Poppler output. Accept actual browser downloads, geometry, and typography after `G-PRESENTATION` (`G-EXPORT`). | — |
| `B06` · Batch upload and reset | Blocked | The 083 API preparation and worker-ordering repair in `e76ae9a2` passed independent regression checks. Browser upload/reset, overlap, cache and authority acceptance still require `G-PRESENTATION` and `G-B05` (`G-BATCH`, `G-BATCH-ACCEPT`). | — |
| `DV2-5` · Integrated candidate and rollback | Blocked | 088 proves same-binding reversal in the application rehearsal. Verify the deployed HTTP path with 096. Integrated acceptance follows `G-EXPORT` and `G-BATCH-ACCEPT` (`G-CANDIDATE`, `G-DV2-5`). | [096](../../tasks/todo/096-rehearse-live-same-dashboard-rollback.yaml) |
| `B07` · Installed candidate, sizing and real-data release | Blocked | 086 and 089 delivered the bootstrap and startup corrections. Repair bootstrap cleanup ownership with 095. After candidate approval, 045 supplies the wheel report for 046. Installed parity precedes measurement and approved bounds. [Runbook](29-theiss-b07-sizing-gate.md) | [095](../../tasks/todo/095-protect-offline-bootstrap-container-ownership.yaml), [045](../../tasks/todo/045-verify-candidate-offline-wheel.yaml), [046](../../tasks/todo/046-verify-b07-api-worker-parity.yaml), [047](../../tasks/todo/047-measure-theiss-sizing-inventory.yaml), [028](../../tasks/todo/028-apply-approved-import-bounds.yaml) |
| `D01/V01` · Release documentation and final acceptance | Blocked | Resolve the graph-ordering failure and stabilize the deadline regression. Complete 059 on the corrected candidate after 095, then update release documentation after `G-REAL-DATA` and perform final review. | [093](../../tasks/todo/093-fix-graph-access-test-isolation.yaml), [094](../../tasks/todo/094-stabilize-parity-deadline-regression.yaml), [059](../../tasks/todo/059-verify-residual-quality-gates.yaml) |

## Current work

- **Latest review** · Batch 2 through `fca8ce11`. The independent frontend check passed 119 tests. The reported full backend run had one graph-ordering failure. [Evidence and gate decisions](41-theiss-batch-2-acceptance.md)
- **Ready queue** · 082 and 093–096. Use distinct Docker projects for 082 and 096, and coordinate the shared test file for 094 and 095.
- **059 awaits 093–095.** Quality acceptance requires two successful frontend and backend runs on the corrected candidate. [Earlier run record](37-theiss-parallel-acceptance-preparation.md#059-execution-record)
- **Owners** · DeepSeek V4.1 Flash executes scoped YAML tasks. Codex owns browser checks, gate decisions and roadmap updates. The docs specialist and independent Validator support D01/V01. [Earlier agent work](26-theiss-dashboard-design-v2-execution.md#agent-ownership)
- **Forecast.** The next acceptance checkpoint is the shared browser run after 082. A release date depends on installed-candidate approval, the first complete sizing run and the authorized real-data window.

## Maintenance

1. Before dispatch, assign each new YAML task a `roadmap_milestone` from the table. Link the task in that row and state in its acceptance criteria what evidence it contributes to the milestone. Add or revise the roadmap first if the scope has no matching milestone.
2. After validating every batch, Codex updates the task records and affected roadmap rows before dispatching more work. Record the validated revision or evidence link, update blockers and next actions, and recalculate accepted milestones when an outcome passes or reopens. Record validation even when the percentage stays the same.
3. Keep task history in the [archive](../../tasks/done/) and detailed contracts in [Plan 23](23-theiss-dashboard-implementation-execution.md) and [Plan 26](26-theiss-dashboard-design-v2-execution.md). Keep current milestone status in this file.

Completed planning records remain available at Git revision `f66292a9`. Use `git show f66292a9:.ai/plans/<filename>` to open an original plan path cited in historical evidence.
