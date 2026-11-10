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
| `DV2-3-VERIFY` · Live V2 browser acceptance | Blocked | After 082 hands off the isolated target, run the Plotly matrix. 079 proved the headless handoff. `G-PRESENTATION` also requires 081 to reconcile the row cap. | [081](../../tasks/todo/081-verify-effective-presentation-row-budget.yaml), [082](../../tasks/todo/082-stage-owned-browser-acceptance-fixture.yaml) |
| `B05` · V1 and shared browser regression | Blocked | Use the same 082 target to check retained V1 interactions and managed/unmanaged routing (`G-B05`). | Shares 082 |
| `DV2-4` · PNG and full-dashboard PDF | Blocked | Implementation delivered. Prepare artifact checks now and verify browser downloads after `G-PRESENTATION` (`G-EXPORT`). | [084](../../tasks/todo/084-inspect-dashboard-png-acceptance-artifacts.yaml), [085](../../tasks/todo/085-inspect-dashboard-pdf-acceptance-artifacts.yaml) |
| `B06` · Batch upload and reset | Blocked | Implementation delivered. Rehearse the public API now. Accept real upload/reset, overlap and authority after `G-PRESENTATION` and `G-B05` (`G-BATCH`, `G-BATCH-ACCEPT`). | [083](../../tasks/todo/083-rehearse-managed-batch-api-acceptance.yaml) |
| `DV2-5` · Integrated candidate and rollback | Blocked | Rehearse on synthetic data now. Accept same-build integration, package compatibility and rollback after `G-EXPORT` and `G-BATCH-ACCEPT` (`G-CANDIDATE`, `G-DV2-5`). | [088](../../tasks/todo/088-rehearse-compatible-package-rollback.yaml) |
| `B07` · Installed candidate, sizing and real-data release | Blocked | After DV2-5 and B05/B06, approve the pinned candidate and environment (`G-B07`). Then prove wheel and role parity (`G-INSTALLED`), measure 35 inputs and approve bounds (`G-SIZING`), apply them and verify real UI imports (`G-REAL-DATA`). [Sizing runbook](29-theiss-b07-sizing-gate.md) | [086](../../tasks/todo/086-make-offline-wheel-verification-bootstrap-runnable.yaml), [087](../../tasks/todo/087-generate-private-sizing-inventory-manifest.yaml), [045](../../tasks/todo/045-verify-candidate-offline-wheel.yaml), [046](../../tasks/todo/046-verify-b07-api-worker-parity.yaml), [047](../../tasks/todo/047-measure-theiss-sizing-inventory.yaml), [028](../../tasks/todo/028-apply-approved-import-bounds.yaml) |
| `D01/V01` · Release documentation and final acceptance | Blocked | Update documentation after `G-REAL-DATA` (`G-DOCS`). Final review requires that documentation and accepted quality evidence from 059 (`G-FINAL`). | [059](../../tasks/todo/059-verify-residual-quality-gates.yaml) |

## Current work

- **Latest validated batch** · 075–080 through `3204e0d5`. `G-PRESENTATION` is **in progress** with the 079 headless evidence. [Batch review](37-theiss-parallel-acceptance-preparation.md)
- **Ready queue** · 081–088 have satisfied task dependencies. Follow the [execution order](../38-theiss-acceptance-preparation-batch-081-088.md) for shared files and Docker capacity.
- **059 is in progress.** Both backend runs passed on `37994b84`. The two required frontend results are still outstanding in the recorded evidence. [Run record](37-theiss-parallel-acceptance-preparation.md#059-execution-record)
- **Owners** · DeepSeek V4.1 Flash executes scoped YAML tasks. Codex owns browser checks, gate decisions and roadmap updates. The docs specialist and independent Validator support D01/V01. [Earlier agent work](26-theiss-dashboard-design-v2-execution.md#agent-ownership)
- **Forecast.** The next acceptance checkpoint is the shared browser run after 082. A release date depends on installed-candidate approval, the first complete sizing run and the authorized real-data window.

## Maintenance

1. Before dispatch, assign each new YAML task a `roadmap_milestone` from the table. Link the task in that row and state in its acceptance criteria what evidence it contributes to the milestone. Add or revise the roadmap first if the scope has no matching milestone.
2. After validating every batch, Codex updates the task records and affected roadmap rows before dispatching more work. Record the validated revision or evidence link, update blockers and next actions, and recalculate accepted milestones when an outcome passes or reopens. Record validation even when the percentage stays the same.
3. Keep task history in the [archive](../../tasks/done/) and detailed contracts in [Plan 23](23-theiss-dashboard-implementation-execution.md) and [Plan 26](26-theiss-dashboard-design-v2-execution.md). Keep current milestone status in this file.

Completed planning records remain available at Git revision `f66292a9`. Use `git show f66292a9:.ai/plans/<filename>` to open an original plan path cited in historical evidence.
