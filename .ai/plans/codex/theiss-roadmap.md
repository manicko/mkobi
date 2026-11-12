# Theiss dashboard roadmap

Codex owns this roadmap and the supporting plans in this folder. Agent batch plans and research live in the parent planning directory.

**56.25% accepted · 9 of 16 milestones · Reviewed 2026-11-12**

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
| `DV2-5` · Integrated candidate and rollback | Blocked | 088 proves same-binding reversal in the application rehearsal. 096 is ready to verify the deployed HTTP path using two resource image variants built from one revision. Integrated acceptance follows `G-EXPORT` and `G-BATCH-ACCEPT` (`G-CANDIDATE`, `G-DV2-5`). | [096](../../tasks/todo/096-rehearse-live-same-dashboard-rollback.yaml) |
| `B07` · Installed candidate, sizing and real-data release | Blocked | 095 is complete. 045 awaits Codex candidate approval in 097. 046 uses the 045 wheel report. Accepted 045 and 046 unlock sizing in 047. Codex approves measured bounds in 098 for 028. [Runbook](29-theiss-b07-sizing-gate.md) | [097](../../tasks/todo/097-approve-b07-verification-candidate.yaml), [045](../../tasks/todo/045-verify-candidate-offline-wheel.yaml), [046](../../tasks/todo/046-verify-b07-api-worker-parity.yaml), [047](../../tasks/todo/047-measure-theiss-sizing-inventory.yaml), [098](../../tasks/todo/098-approve-measured-import-bounds.yaml), [028](../../tasks/todo/028-apply-approved-import-bounds.yaml) |
| `D01/V01` · Release documentation and final acceptance | Blocked | 059 passed on `a911e54b`. Update release documentation after `G-REAL-DATA` and perform final review. [059 evidence](../../tasks/done/059-verify-residual-quality-gates_DONE.yaml) | — |

## Current work

- **Latest review** · Batch 3 through `35a2518d`. Accepted 093–095 and 059. The independent production build and 41 focused frontend tests passed. [Evidence and gate decisions](44-theiss-batch-3-acceptance.md)
- **Theiss dispatch** · 096 is ready. Stage 082 in the coordinated Codex browser window. Use distinct Docker projects for the two tasks.
- **059 complete** · Two full backend runs passed 3,170 tests each with 13 skips. Three full frontend runs passed 1,182 tests each on `a911e54b`. The new test-improvement work can use this revision as a baseline and record fresh evidence for any changed runner or test scope. [059 evidence](../../tasks/done/059-verify-residual-quality-gates_DONE.yaml)
- **Owners** · DeepSeek V4.1 Flash executes scoped YAML tasks. Codex owns browser checks, gate decisions and roadmap updates. The docs specialist and independent Validator support D01/V01. [Earlier agent work](26-theiss-dashboard-design-v2-execution.md#agent-ownership)
- **Forecast.** The next acceptance checkpoint is the shared browser run after 082. A release date depends on installed-candidate approval, the first complete sizing run and the authorized real-data window.

## Repository test workflow

Track repository-wide test improvements here independently of the sixteen Theiss acceptance milestones.

| Milestone | Status | Evidence or next action | Open tasks |
| --- | --- | --- | --- |
| `TQ-01` · Scoped developer commands and covered backend entry point | In progress | Focused and coverage exit probes passed at `c824e822` and `8bc6a5ad`. Codex owns the complete local gate. Run the full covered entry point on the implementation candidate. [099 evidence](../../tasks/done/099-publish-focused-test-commands_DONE.yaml), [execution plan](../43-test-improvement-execution.md) | — |
| `TQ-02` · Independent test behavior and resource ownership | In progress | 395 backend and 28 focused frontend checks passed for boundary repairs. Next, verify independently selectable handoffs, real lock overlap, and worker ownership. [100 evidence](../../tasks/done/100-strengthen-test-contracts_DONE.yaml) | [101](../../tasks/todo/101-isolate-handoff-and-batch-tests.yaml), [102](../../tasks/todo/102-qualify-worker-test-resources.yaml) |
| `TQ-03` · Measured optimization and focused PR feedback | Pending | Benchmark candidates, preserve the serial gate, and shadow selection before promotion. | [103](../../tasks/todo/103-implement-local-test-shadow.yaml), [104](../../tasks/todo/104-measure-managed-rehearsal-reuse.yaml) |

## Maintenance

1. Before dispatch, assign each new YAML task a `roadmap_milestone` from the table. Link the task in that row and state in its acceptance criteria what evidence it contributes to the milestone. Add or revise the roadmap first if the scope has no matching milestone.
2. After validating every batch, Codex updates the task records and affected roadmap rows before dispatching more work. Record the validated revision or evidence link, update blockers and next actions, and recalculate accepted milestones when an outcome passes or reopens. Record validation even when the percentage stays the same.
3. Keep task history in the [archive](../../tasks/done/) and detailed contracts in [Plan 23](23-theiss-dashboard-implementation-execution.md) and [Plan 26](26-theiss-dashboard-design-v2-execution.md). Keep current milestone status in this file.

Completed planning records remain available at Git revision `f66292a9`. Use `git show f66292a9:.ai/plans/<filename>` to open an original plan path cited in historical evidence.
