# Theiss dashboard roadmap

Codex owns this roadmap and the supporting plans in this folder. Agent batch plans and research live in the parent planning directory.

**62.5% accepted · 10 of 16 milestones · Reviewed 2026-11-14**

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
| `DV2-3-VERIFY` · Live V2 browser acceptance | Blocked | G05, centred G11 and delayed-response logout passed. DeepSeek corrects G11 clipping at the upper plot edge in 116. Codex then retests the browser and PDF (`G-PRESENTATION`). [Evidence](48-theiss-browser-handoff-acceptance.md#task-116-browser-review) | [116](../../tasks/todo/116-keep-v2-long-labels-readable.yaml) |
| `B05` · V1 and shared browser regression | Accepted | Codex verified V1 and unmanaged routing, audience discovery, filters, keyboard selection, paging, Select all, Clear, and recovery from a failed option read on `8120387a` (`G-B05`). [Evidence](48-theiss-browser-handoff-acceptance.md#v1-browser-acceptance-on-2026-11-14) | — |
| `DV2-4` · PNG and full-dashboard PDF | In progress | The new build downloaded the G05 PNG, full A3 PDF and legacy V1 PNG. The clipped G11 PDF page needs 116. Codex verifies exact snapshot equality, remaining artifact edge cases, runtime and authority scenarios (`G-EXPORT`). [Evidence](48-theiss-browser-handoff-acceptance.md#task-116-browser-review) | Codex export checks |
| `B06` · Batch upload and reset | In progress | `G-B05` is satisfied. Live worker failure and a lost finalize response exposed two UI defects. DeepSeek fixes 117 and 118. Codex verifies recovery and stale reads against reset and session changes. Final acceptance also needs `G-PRESENTATION` (`G-BATCH-ACCEPT`). [Evidence](48-theiss-browser-handoff-acceptance.md#task-116-browser-review) | [117](../../tasks/todo/117-preserve-failed-batch-transfer-count.yaml), [118](../../tasks/todo/118-expose-uncertain-batch-status-recovery.yaml) |
| `DV2-5` · Integrated candidate and rollback | Blocked | Codex replayed clean-image rollback at `d6207951` and accepted V1 browser behavior at `8120387a`. Codex still needs the presentation, export and batch verdicts and must reconcile all evidence against one candidate (`G-CANDIDATE`, `G-DV2-5`). [Evidence](50-resolve-live-dashboard-export-timeout.md#codex-acceptance-review) | — |
| `B07` · Installed candidate, sizing and real-data release | Blocked | 095 is complete. 045 awaits Codex candidate approval in 097. 046 uses the 045 wheel report. Accepted 045 and 046 unlock sizing in 047. Codex approves measured bounds in 098 for 028. [Runbook](29-theiss-b07-sizing-gate.md) | [097](../../tasks/todo/097-approve-b07-verification-candidate.yaml), [045](../../tasks/todo/045-verify-candidate-offline-wheel.yaml), [046](../../tasks/todo/046-verify-b07-api-worker-parity.yaml), [047](../../tasks/todo/047-measure-theiss-sizing-inventory.yaml), [098](../../tasks/todo/098-approve-measured-import-bounds.yaml), [028](../../tasks/todo/028-apply-approved-import-bounds.yaml) |
| `D01/V01` · Release documentation and final acceptance | Blocked | 059 passed on `a911e54b`. Update release documentation after `G-REAL-DATA` and perform final review. [059 evidence](../../tasks/done/059-verify-residual-quality-gates_DONE.yaml) | — |

## Release dependencies

Arrows run from prerequisite to dependent. Solid arrows show task dependencies. Dashed arrows show dependencies involving roadmap gates. DeepSeek means DeepSeek V4.1 Flash.

```mermaid
flowchart TD
    T116["116 · Fix G11 plot label clipping<br/>DeepSeek · Reopened and ready"]
    T117["117 · Preserve failed-batch transfer count<br/>DeepSeek · Ready"]
    T118["118 · Expose uncertain-write recovery<br/>DeepSeek · Ready"]
    P["G-PRESENTATION · V2 browser checks<br/>Codex · Blocked"]
    V["G-B05 · V1 browser checks<br/>Codex · Accepted"]
    E["G-EXPORT · PNG and PDF acceptance<br/>Codex · In progress"]
    B["G-BATCH-ACCEPT · Batch acceptance<br/>Codex · In progress"]
    D["DV2-5 · Integrated candidate acceptance<br/>Codex · Blocked"]
    T097["097 · Approve B07 candidate<br/>Codex · Blocked"]
    T045["045 · Verify offline wheel<br/>DeepSeek · Blocked"]
    T046["046 · Verify API and worker parity<br/>DeepSeek · Blocked"]
    T047["047 · Measure 35-file inventory<br/>DeepSeek · Blocked"]
    T098["098 · Approve import bounds<br/>Codex · Blocked"]
    T028["028 · Apply import bounds<br/>DeepSeek · Blocked"]
    R["G-REAL-DATA · Real import acceptance<br/>Codex · Blocked"]
    F["D01/V01 · Release documentation and final acceptance<br/>Docs specialist and Validator support Codex · Blocked"]

    T116 -.-> P
    T117 -.-> B
    T118 -.-> B
    P -.-> E
    P -.-> B
    V -.-> B
    E -.-> D
    B -.-> D
    D -.-> T097
    T097 --> T045
    T045 --> T046
    T045 --> T047
    T046 --> T047
    T047 --> T098
    T098 --> T028
    T028 -.-> R
    R -.-> F
```

## Current work

- **Latest release review** · Codex reopened 116 for G11 clipping and prepared 117 and 118 for batch UI defects. DeepSeek can start the G11 and batch work independently. The two batch tasks share UI files and should be integrated with scoped hunks. [Evidence](48-theiss-browser-handoff-acceptance.md#task-116-browser-review)
- **Release sequence** · Codex runs the outstanding browser checks and integrates their verdict with rollback for 097. DeepSeek executes 045, 046 and 047 in order. Codex checks the outputs at each handoff and owns 098 after 047. The 35-file inventory is already reconciled. [Readiness evidence](49-b07-approval-readiness.md)
- **059 complete** · Two full backend runs passed 3,170 tests each with 13 skips. Three full frontend runs passed 1,182 tests each on `a911e54b`. The new test-improvement work can use this revision as a baseline and record fresh evidence for any changed runner or test scope. [059 evidence](../../tasks/done/059-verify-residual-quality-gates_DONE.yaml)
- **Owners** · DeepSeek V4.1 Flash executes scoped YAML tasks. Codex owns browser checks, gate decisions and roadmap updates. The docs specialist and independent Validator support D01/V01. [Earlier agent work](26-theiss-dashboard-design-v2-execution.md#agent-ownership)
- **Forecast.** The next acceptance checkpoint combines the corrected V2 labels with the remaining presentation checks. A release date depends on installed-candidate approval, the first complete sizing run and the authorized real-data window.

## Repository test workflow

Track repository-wide test improvements here independently of the sixteen Theiss acceptance milestones.

| Milestone | Status | Evidence or next action | Open tasks |
| --- | --- | --- | --- |
| `TQ-01` · Scoped developer commands and covered backend entry point | Accepted | 113 restored the Linux rollback tests. The verified covered run passed 3,226 tests at 84.10% coverage. The host checks cover the PowerShell cases skipped in Linux. [113 evidence](../../tasks/done/113-run-rollback-tests-in-linux-suite_DONE.yaml), [execution plan](../43-test-improvement-execution.md) | — |
| `TQ-02` · Independent test behavior and resource ownership | Accepted | Browser teardown and the two-worker PostgreSQL pair passed. Explicit token checks reject worker aliases and invalid paths before setup. Only the verified worker scope is qualified. [105](../../tasks/done/105-close-test-harness-follow-ups_DONE.yaml), [106](../../tasks/done/106-isolate-explicit-token-worker-staging_DONE.yaml), [110](../../tasks/done/110-reject-ambiguous-test-run-tokens_DONE.yaml) | — |
| `TQ-03` · Measured optimization and focused PR feedback | In progress | Codex accepted two-worker PostgreSQL runs as advisory for the four measured files. Serial remains the complete gate. Codex collects paired shadow evidence. [Frontend evidence](47-tq03-frontend-worker-evidence.md), [PostgreSQL evidence](51-tq03-postgresql-worker-evidence.md) | Codex shadow checks |

## Maintenance

1. Before dispatch, assign each new YAML task a `roadmap_milestone` from the table. Link the task in that row and state in its acceptance criteria what evidence it contributes to the milestone. Add or revise the roadmap first if the scope has no matching milestone.
2. After validating every batch, Codex updates the task records and affected roadmap rows before dispatching more work. Record the validated revision or evidence link, update blockers and next actions, and recalculate accepted milestones when an outcome passes or reopens. Record validation even when the percentage stays the same.
   For each open gate, identify the owner of its next check. Execute ready Codex checks during the review, including staging and consuming browser handoffs in one session. Use **In progress** for partial verification. Use **Blocked** for a missing prerequisite and identify its owner and required evidence.
3. Keep task history in the [archive](../../tasks/done/) and detailed contracts in [Plan 23](23-theiss-dashboard-implementation-execution.md) and [Plan 26](26-theiss-dashboard-design-v2-execution.md). Keep current milestone status in this file.

Completed planning records remain available at Git revision `f66292a9`. Use `git show f66292a9:.ai/plans/<filename>` to open an original plan path cited in historical evidence.
