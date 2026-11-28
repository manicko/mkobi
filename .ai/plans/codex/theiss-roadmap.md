# Theiss dashboard roadmap

Codex owns this roadmap and the supporting plans in this folder. Agent batch plans and research live in the parent planning directory.

**MVP: 15 of 16 milestones accepted (94%) · B06 reopened for active-import control access · Reviewed 2026-11-27**

**New admin setup feature: A01 pending · 0 of 1 accepted.** The prior MVP acceptance does not establish UI support for packaged dashboard creation.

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
| `DV2-3C` · Trusted layout and context | Accepted | 156 independently accepted at `798d7dc9`; selected category/audience labels survive real option-page replacement in production/development replay. [Review 69](69-dashboard-weekly-budget-validation.md) | — |
| `DV2-3D` · Figures and palettes | Accepted | 168 repaired at `2950637b`, independently accepted at `3a70097c`: ordinary, wide and missing-total geometry passes without data changes. [Final review 70](70-theiss-final-acceptance.md) | — |
| `DV2-3-VERIFY` · Live V2 browser acceptance | Accepted | Current production/development response replay at 1920/1366/390/return passes; prior live 35-file public-flow proof retained. `G-PRESENTATION`. [Review 70](70-theiss-final-acceptance.md) | — |
| `B05` · V1 and shared browser regression | Accepted | Codex verified V1 and unmanaged routing, audience discovery, filters, keyboard selection, paging, Select all, Clear, and recovery from a failed option read on `8120387a` (`G-B05`). [Evidence](48-theiss-browser-handoff-acceptance.md#v1-browser-acceptance-on-2026-11-14) | — |
| `DV2-4` · PNG and full-dashboard PDF | Accepted | 164: ordinary and wide/missing boundary PNGs/full PDFs pass independent exact checks and raster review in both typography profiles. `G-EXPORT`. [Review 70](70-theiss-final-acceptance.md) | — |
| `B06` · Batch upload and reset | Reopened · fix ready | 175's lifecycle fix remains intact. 177 separates reopening progress/recovery from write admission; the current observing-phase gate can strand a hidden import dialog. Preserve unsafe-reset guards and explain refusals. Codex verifies `G-BATCH-CONTROLS` after delivery; historical batch/reset evidence remains valid in its tested scope. [175 review](../../tasks/done/175-preserve-upload-lane-through-strict-mode_DONE.yaml), [historical evidence](48-theiss-browser-handoff-acceptance.md#rail-acceptance-on-76f07579) | [177](../../tasks/todo/177-restore-managed-import-controls-and-progress-access.yaml) |
| `DV2-5` · Integrated candidate and rollback | Accepted | Codex reconciled the accepted browser and batch evidence with the export retest and a rollback replay on the pinned `d28dc1a3` production image. [Evidence](48-theiss-browser-handoff-acceptance.md#task-119-acceptance-and-integrated-candidate) | — |
| `B07` · Installed candidate, sizing and real-data release | Accepted | Historical installed/sizing/full-data/publication acceptance retained in dated reviews. [Approved bounds](29-theiss-b07-approved-bounds.json), 047 r2, 098, 028 (`6268c023`); later deadline/query capacity amendments retained. Recovery is bookkeeping, not a new run. | — |
| `D01/V01` · Release documentation and final acceptance | Accepted | V2 API/scatter docs, geometry and verification recipe synchronized; specification trace and dependency review complete. `G-DOCS` / `G-FINAL`. [Review 70](70-theiss-final-acceptance.md) | — |

## Release dependencies

Arrows run from prerequisite to dependent. Solid arrows show task dependencies. Dashed arrows show dependencies involving roadmap gates. DeepSeek means DeepSeek V4.1 Flash.

Accepted tasks/gates are omitted from this active view; their history remains above and in the task archive. Package creation and import performance are separate scoped outcomes; the CI-input branch remains independent.

```mermaid
flowchart TD
    C["170 · Package catalog<br/>DeepSeek · Delivered"]
    M["171 · Creation metadata/conflicts<br/>DeepSeek · Delivered"]
    F["172 · Clients and form rules<br/>DeepSeek · Delivered"]
    P["173 · Searchable paged picker<br/>DeepSeek · Ready"]
    U["174 · Form integration/docs<br/>DeepSeek · Pending dependencies"]
    G["G-ADMIN-CREATE · A01 acceptance<br/>Codex · Pending implementation"]
    C --> F
    M --> F
    F --> P
    M --> U
    F --> U
    P --> U
    U -.-> G
    R["176 · Import performance investigation<br/>DeepSeek · Ready"]
    D["Select measured optimization and issue tasks<br/>Codex · After 176"]
    V["G-IMPORT-PERF · P01 acceptance<br/>Codex · After optimization implementation"]
    R -.-> D
    D -.-> V
    B["177 · Restore import progress access<br/>DeepSeek · Ready"]
    BC["G-BATCH-CONTROLS · B06 reacceptance<br/>Codex · After 177"]
    B -.-> BC
    I["Confirmed runner and mapped PR<br/>CI maintainer · Missing input"]
    Q["TQ-03 · Independent of MVP<br/>Codex · Waits on CI inputs"]
    I -.-> Q
```

## Current work

- **MVP follow-up open** · **15/16 (94%)** accepted after reopening B06 for active-import control reachability; historical acceptance remains in [Final review 70](70-theiss-final-acceptance.md).
- **B06 control fix ready** · [177](../../tasks/todo/177-restore-managed-import-controls-and-progress-access.yaml) restores safe progress/recovery access while a batch runs or is unresolved, with explicit explanations for unavailable writes. Task 175's source hash is unchanged; no rollback is demonstrated. Codex owns `G-BATCH-CONTROLS` immediately after delivery. Independent of A01 and 176; the active user import must not be changed to unlock buttons.
- **M01 complete** · 169 independently accepted at `87cb3dcd`: clean install/lock verification, 1683 tests, lint/build, production audit and ten PNG/two PDF replay checks pass. [Acceptance](70-theiss-final-acceptance.md#task-169-acceptance)
- **A01 implementation in progress** · [Plan 71](71-admin-package-creation.md): 170–172 are delivered; 173–174 remain in the implementation queue. Delivery is not independent Codex acceptance. Codex runs `G-ADMIN-CREATE` after the complete flow is delivered. No external input blocks A01.
- **P01 performance investigation ready** · [176](../../tasks/todo/176-investigate-managed-import-performance.yaml) measures the slow 99% publication plateau, resource use, query/render costs and candidate remedies. Independent of A01. Codex selects measured changes and creates the implementation batch immediately after research review. Functional MVP acceptance is not a performance SLA. [Plan 72](72-managed-import-performance.md)
- **External blocker / owner** · TQ-03 awaits CI-maintainer confirmation of a hosted runner and mapped PR. Codex runs the existing CI verification after those inputs arrive. No calendar ETA is supported by evidence. The three scoped Plotly-chain audit entries remain recorded separately.

## Independent maintenance

These outcomes are outside the sixteen MVP milestones; they do not change its acceptance percentage.

| Milestone | Status | Next action / evidence | Open tasks |
| --- | --- | --- | --- |
| `M01` · Compatible client dependency maintenance | Accepted | 169 verified at `87cb3dcd`: reproducible lock, scoped audit reduction, 1683 tests and current production/development exports pass. [Acceptance](70-theiss-final-acceptance.md#task-169-acceptance) | — |

## Admin setup extension

This new user-requested outcome is separate from the sixteen accepted MVP milestones. Progress: **0/1 accepted (0%)**.

| Milestone | Status | Next action / evidence | Open tasks |
| --- | --- | --- | --- |
| `A01` · Create configured dashboards through the admin form | Implementation in progress | 170–172 delivered; complete 173–174, then Codex verifies the complete flow at `G-ADMIN-CREATE`. [Plan 71](71-admin-package-creation.md) | [173](../../tasks/todo/173-add-paged-dashboard-package-picker.yaml), [174](../../tasks/todo/174-integrate-package-dashboard-creation.yaml) |

## Import performance

User-requested optimization is separate from historical functional acceptance. Progress: **0/1 accepted (0%)**. No measured completion ETA or SLA is available yet.

| Milestone | Status | Next action / evidence | Open tasks |
| --- | --- | --- | --- |
| `P01` · Measured managed import optimization and truthful progress | Pending · research ready | DeepSeek profiles the exact 99% plateau and resources; Codex verifies findings, selects the smallest effective remedies and issues implementation tasks. Codex owns `G-IMPORT-PERF` after implementation, comparing identical workload/environment and checking data integrity and progress truthfulness. No dependency on A01 or external CI inputs. [Plan 72](72-managed-import-performance.md) | [176](../../tasks/todo/176-investigate-managed-import-performance.yaml) |

## Repository test workflow

Track repository-wide test improvements here independently of the sixteen Theiss acceptance milestones.

| Milestone | Status | Evidence or next action | Open tasks |
| --- | --- | --- | --- |
| `TQ-01` · Scoped developer commands and covered backend entry point | Accepted | 113 restored the Linux rollback tests. The verified covered run passed 3,226 tests at 84.10% coverage. The host checks cover the PowerShell cases skipped in Linux. [113 evidence](../../tasks/done/113-run-rollback-tests-in-linux-suite_DONE.yaml), [execution plan](../43-test-improvement-execution.md) | — |
| `TQ-02` · Independent test behavior and resource ownership | Accepted | Browser teardown and the two-worker PostgreSQL pair passed. Explicit token checks reject worker aliases and invalid paths before setup. Only the verified worker scope is qualified. [105](../../tasks/done/105-close-test-harness-follow-ups_DONE.yaml), [106](../../tasks/done/106-isolate-explicit-token-worker-staging_DONE.yaml), [110](../../tasks/done/110-reject-ambiguous-test-run-tokens_DONE.yaml) | — |
| `TQ-03` · Measured optimization and focused PR feedback | Blocked · external input | Scoped checks remain accepted. A confirmed hosted runner and mapped PR are missing; CI maintainer owns both inputs. Independent of MVP. [Frontend evidence](47-tq03-frontend-worker-evidence.md), [PostgreSQL evidence](51-tq03-postgresql-worker-evidence.md) | Codex after CI inputs |

## Maintenance

1. Before dispatch, assign each new YAML task a `roadmap_milestone` from the table. Link the task in that row and state in its acceptance criteria what evidence it contributes to the milestone. Add or revise the roadmap first if the scope has no matching milestone.
2. After validating every batch, Codex updates the task records and affected roadmap rows before dispatching more work. Record the validated revision or evidence link, update blockers and next actions, and recalculate accepted milestones when an outcome passes or reopens. Record validation even when the percentage stays the same.
   For each open gate, identify the owner of its next check. Execute ready Codex checks during the review, including staging and consuming browser handoffs in one session. Use **In progress** for partial verification. Use **Blocked** for a missing prerequisite and identify its owner and required evidence.
3. Keep task history in the [archive](../../tasks/done/) and detailed contracts in [Plan 23](23-theiss-dashboard-implementation-execution.md) and [Plan 26](26-theiss-dashboard-design-v2-execution.md). Keep current milestone status in this file.

Completed planning records remain available at Git revision `f66292a9`. Use `git show f66292a9:.ai/plans/<filename>` to open an original plan path cited in historical evidence.
