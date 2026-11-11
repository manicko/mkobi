# Theiss dashboard roadmap

Codex owns this roadmap and the supporting plans in this folder. Agent batch plans and research live in the parent planning directory.

**56.25% accepted · 9 of 16 milestones · Reviewed 2026-11-10**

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
| `DV2-3-VERIFY` · Live V2 browser acceptance | Blocked | Reopened 081 for its missing live row-cap proof and 082 for a populated V2 and genuinely retained V1 target. Run the Plotly matrix after the live handoff (`G-PRESENTATION`). | [081](../../tasks/todo/081-verify-effective-presentation-row-budget.yaml), [082](../../tasks/todo/082-stage-owned-browser-acceptance-fixture.yaml) |
| `B05` · V1 and shared browser regression | Blocked | Use the same 082 target to check retained V1 interactions and managed/unmanaged routing (`G-B05`). | Shares 082 |
| `DV2-4` · PNG and full-dashboard PDF | Blocked | PNG inspection preparation is delivered. Reopened 085 needs actual Poppler proof. Fix bounds, output aliases and the reproduced partial-toolchain test failure, then accept browser downloads after `G-PRESENTATION` (`G-EXPORT`). | [085](../../tasks/todo/085-inspect-dashboard-pdf-acceptance-artifacts.yaml), [090](../../tasks/todo/090-bound-png-inspection-inputs.yaml), [091](../../tasks/todo/091-protect-inspector-inputs-from-evidence-writes.yaml), [092](../../tasks/todo/092-make-pdf-tool-availability-tests-deterministic.yaml) |
| `B06` · Batch upload and reset | Blocked | The 083 API preparation and worker-ordering repair in `e76ae9a2` passed independent regression checks. Browser upload/reset, overlap, cache and authority acceptance still require `G-PRESENTATION` and `G-B05` (`G-BATCH`, `G-BATCH-ACCEPT`). | — |
| `DV2-5` · Integrated candidate and rollback | Blocked | Reopened 088 must reverse the definition on the upgraded dashboard. Final same-build acceptance follows `G-EXPORT` and `G-BATCH-ACCEPT` (`G-CANDIDATE`, `G-DV2-5`). | [088](../../tasks/todo/088-rehearse-compatible-package-rollback.yaml) |
| `B07` · Installed candidate, sizing and real-data release | Blocked | Repair 086's image/interpreter pairing and test startup. After DV2-5 and B05/B06, approve the candidate (`G-B07`), prove wheel/role parity (`G-INSTALLED`), measure 35 inputs and approve bounds (`G-SIZING`), then verify real imports (`G-REAL-DATA`). The 087 inventory helper is delivered. [Runbook](29-theiss-b07-sizing-gate.md) | [086](../../tasks/todo/086-make-offline-wheel-verification-bootstrap-runnable.yaml), [089](../../tasks/todo/089-make-test-startup-reset-explicit.yaml), [045](../../tasks/todo/045-verify-candidate-offline-wheel.yaml), [046](../../tasks/todo/046-verify-b07-api-worker-parity.yaml), [047](../../tasks/todo/047-measure-theiss-sizing-inventory.yaml), [028](../../tasks/todo/028-apply-approved-import-bounds.yaml) |
| `D01/V01` · Release documentation and final acceptance | Blocked | Complete 059 on the corrected candidate, then update release documentation after `G-REAL-DATA` and perform independent final review (`G-DOCS`, `G-FINAL`). | [059](../../tasks/todo/059-verify-residual-quality-gates.yaml) |

## Current work

- **Latest review** · 081–088 through `e76ae9a2`. Backend checks passed 625 tests. Focused frontend checks passed 74 and failed 1. Five tasks are reopened, including rechecked 081 and 082. This review closes no additional product gate. [Findings and next batch](39-theiss-batch-081-088-review.md)
- **Ready queue** · 081, 082, 085, 086, 088 and 089–092. Follow the review's shared-file serialization. Each task contributes to the milestone shown above.
- **059 is blocked on the corrective batch.** Earlier backend repetitions on `37994b84` remain historical evidence. Full quality acceptance needs the corrected candidate and two successful frontend and backend runs. [Earlier run record](37-theiss-parallel-acceptance-preparation.md#059-execution-record)
- **Owners** · DeepSeek V4.1 Flash executes scoped YAML tasks. Codex owns browser checks, gate decisions and roadmap updates. The docs specialist and independent Validator support D01/V01. [Earlier agent work](26-theiss-dashboard-design-v2-execution.md#agent-ownership)
- **Forecast.** The next acceptance checkpoint is the shared browser run after 082. A release date depends on installed-candidate approval, the first complete sizing run and the authorized real-data window.

## Maintenance

1. Before dispatch, assign each new YAML task a `roadmap_milestone` from the table. Link the task in that row and state in its acceptance criteria what evidence it contributes to the milestone. Add or revise the roadmap first if the scope has no matching milestone.
2. After validating every batch, Codex updates the task records and affected roadmap rows before dispatching more work. Record the validated revision or evidence link, update blockers and next actions, and recalculate accepted milestones when an outcome passes or reopens. Record validation even when the percentage stays the same.
3. Keep task history in the [archive](../../tasks/done/) and detailed contracts in [Plan 23](23-theiss-dashboard-implementation-execution.md) and [Plan 26](26-theiss-dashboard-design-v2-execution.md). Keep current milestone status in this file.

Completed planning records remain available at Git revision `f66292a9`. Use `git show f66292a9:.ai/plans/<filename>` to open an original plan path cited in historical evidence.
