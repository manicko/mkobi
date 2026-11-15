# Theiss dashboard roadmap

Codex owns this roadmap and the supporting plans in this folder. Agent batch plans and research live in the parent planning directory.

**87.5% accepted · 14 of 16 milestones · Reviewed 2026-11-15**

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
| `DV2-3-VERIFY` · Live V2 browser acceptance | Accepted | 116 passed live browser geometry, native hover and the actual G11 PDF page. This closes `G-PRESENTATION`. [Evidence](48-theiss-browser-handoff-acceptance.md#rail-acceptance-on-76f07579) | — |
| `B05` · V1 and shared browser regression | Accepted | Codex verified V1 and unmanaged routing, audience discovery, filters, keyboard selection, paging, Select all, Clear, and recovery from a failed option read on `8120387a` (`G-B05`). [Evidence](48-theiss-browser-handoff-acceptance.md#v1-browser-acceptance-on-2026-11-14) | — |
| `DV2-4` · PNG and full-dashboard PDF | Accepted | Task 119 and `G-EXPORT` passed on `d28dc1a3`. [Evidence](48-theiss-browser-handoff-acceptance.md#task-119-acceptance-and-integrated-candidate) | — |
| `B06` · Batch upload and reset | Accepted | 117 and 118 passed. Live reset suppressed a delayed chart response and `G-PRESENTATION` is satisfied (`G-BATCH-ACCEPT`). [Evidence](48-theiss-browser-handoff-acceptance.md#rail-acceptance-on-76f07579) | — |
| `DV2-5` · Integrated candidate and rollback | Accepted | Codex reconciled the accepted browser and batch evidence with the export retest and a rollback replay on the pinned `d28dc1a3` production image. [Evidence](48-theiss-browser-handoff-acceptance.md#task-119-acceptance-and-integrated-candidate) | — |
| `B07` · Installed candidate, sizing and real-data release | In progress | Declared numeric blanks become null with a warning. DeepSeek can start 123 and 126. Codex requalifies the revised candidate in 129 before 047 reruns. [Plan](55-managed-import-blank-cells.md) | [123](../../tasks/todo/123-normalize-managed-csv-blanks.yaml), [124](../../tasks/todo/124-preserve-null-aggregate-coverage.yaml), [125](../../tasks/todo/125-expose-managed-blank-diagnostics.yaml), [126](../../tasks/todo/126-show-managed-blank-cell-notice.yaml), [127](../../tasks/todo/127-query-null-aware-market-metrics.yaml), [128](../../tasks/todo/128-present-metric-coverage-in-charts-and-export.yaml), [129](../../tasks/todo/129-requalify-null-aware-b07-candidate.yaml), [047](../../tasks/todo/047-measure-theiss-sizing-inventory.yaml), [098](../../tasks/todo/098-approve-measured-import-bounds.yaml), [028](../../tasks/todo/028-apply-approved-import-bounds.yaml) |
| `D01/V01` · Release documentation and final acceptance | Blocked | 059 passed on `a911e54b`. Update release documentation after `G-REAL-DATA` and perform final review. [059 evidence](../../tasks/done/059-verify-residual-quality-gates_DONE.yaml) | — |

## Release dependencies

Arrows run from prerequisite to dependent. Solid arrows show task dependencies. Dashed arrows show dependencies involving roadmap gates. DeepSeek means DeepSeek V4.1 Flash.

Tasks 045 and 046 closed `G-INSTALLED` for the earlier candidate. Task 129 obtains new evidence for the revised import behavior.

```mermaid
flowchart TD
    T123["123 · Numeric blank parser<br/>DeepSeek · Ready"]
    T124["124 · Aggregate coverage<br/>DeepSeek · Blocked"]
    T125["125 · Warning API<br/>DeepSeek · Blocked"]
    T126["126 · Upload warning<br/>DeepSeek · Ready"]
    T127["127 · Query coverage<br/>DeepSeek · Blocked"]
    T128["128 · Charts and exports<br/>DeepSeek · Blocked"]
    T129["129 · Requalify candidate<br/>Codex · Blocked"]
    T047["047 · Measure 35-file inventory<br/>DeepSeek · Blocked"]
    T098["098 · Approve import bounds<br/>Codex · Blocked"]
    T028["028 · Apply import bounds<br/>DeepSeek · Blocked"]
    R["G-REAL-DATA · Real import acceptance<br/>Codex · Blocked"]
    F["D01/V01 · Release documentation and final acceptance<br/>Docs specialist and Validator support Codex · Blocked"]

    T123 --> T124
    T124 --> T125
    T124 --> T127 --> T128
    T125 --> T129
    T126 --> T129
    T128 --> T129
    T129 --> T047
    T047 --> T098
    T098 --> T028
    T028 -.-> R
    R -.-> F
```

## Current work

- **Latest release review** · The approved rule accepts blank cells in declared numeric columns independent of header names and row values. The 35 input files are still the sizing target. [Plan](55-managed-import-blank-cells.md)
- **Release sequence** · DeepSeek implements the numeric policy. Codex qualifies the revised candidate and authorizes 047. Codex reviews the complete sizing report in 098 before releasing 028.
- **059 complete** · Two full backend runs passed 3,170 tests each with 13 skips. Three full frontend runs passed 1,182 tests each on `a911e54b`. The new test-improvement work can use this revision as a baseline and record fresh evidence for any changed runner or test scope. [059 evidence](../../tasks/done/059-verify-residual-quality-gates_DONE.yaml)
- **Owners** · DeepSeek V4.1 Flash executes scoped YAML tasks. Codex owns browser checks, gate decisions and roadmap updates. The docs specialist and independent Validator support D01/V01. [Earlier agent work](26-theiss-dashboard-design-v2-execution.md#agent-ownership)
- **Forecast.** The next checkpoint is the parser and upload notice. Release timing depends on candidate verification and the first complete sizing and real-data runs.

## Repository test workflow

Track repository-wide test improvements here independently of the sixteen Theiss acceptance milestones.

| Milestone | Status | Evidence or next action | Open tasks |
| --- | --- | --- | --- |
| `TQ-01` · Scoped developer commands and covered backend entry point | Accepted | 113 restored the Linux rollback tests. The verified covered run passed 3,226 tests at 84.10% coverage. The host checks cover the PowerShell cases skipped in Linux. [113 evidence](../../tasks/done/113-run-rollback-tests-in-linux-suite_DONE.yaml), [execution plan](../43-test-improvement-execution.md) | — |
| `TQ-02` · Independent test behavior and resource ownership | Accepted | Browser teardown and the two-worker PostgreSQL pair passed. Explicit token checks reject worker aliases and invalid paths before setup. Only the verified worker scope is qualified. [105](../../tasks/done/105-close-test-harness-follow-ups_DONE.yaml), [106](../../tasks/done/106-isolate-explicit-token-worker-staging_DONE.yaml), [110](../../tasks/done/110-reject-ambiguous-test-run-tokens_DONE.yaml) | — |
| `TQ-03` · Measured optimization and focused PR feedback | In progress | The 116 diff routed to the complete gate. A clean `76f07579` checkout ran the explicit host scope (58 passed). A real mapped diff paired with the complete gate and a confirmed hosted runner remain open. [Frontend evidence](47-tq03-frontend-worker-evidence.md), [PostgreSQL evidence](51-tq03-postgresql-worker-evidence.md) | Codex shadow checks |

## Maintenance

1. Before dispatch, assign each new YAML task a `roadmap_milestone` from the table. Link the task in that row and state in its acceptance criteria what evidence it contributes to the milestone. Add or revise the roadmap first if the scope has no matching milestone.
2. After validating every batch, Codex updates the task records and affected roadmap rows before dispatching more work. Record the validated revision or evidence link, update blockers and next actions, and recalculate accepted milestones when an outcome passes or reopens. Record validation even when the percentage stays the same.
   For each open gate, identify the owner of its next check. Execute ready Codex checks during the review, including staging and consuming browser handoffs in one session. Use **In progress** for partial verification. Use **Blocked** for a missing prerequisite and identify its owner and required evidence.
3. Keep task history in the [archive](../../tasks/done/) and detailed contracts in [Plan 23](23-theiss-dashboard-implementation-execution.md) and [Plan 26](26-theiss-dashboard-design-v2-execution.md). Keep current milestone status in this file.

Completed planning records remain available at Git revision `f66292a9`. Use `git show f66292a9:.ai/plans/<filename>` to open an original plan path cited in historical evidence.
