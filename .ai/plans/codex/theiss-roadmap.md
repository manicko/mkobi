# Theiss dashboard roadmap

Codex owns this roadmap and the supporting plans in this folder. Agent batch plans and research live in the parent planning directory.

**100% accepted · 16 of 16 MVP milestones · Reviewed 2026-11-26**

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
| `B06` · Batch upload and reset | Accepted | 117 and 118 passed. Historical batch/reset acceptance retained; live reset suppressed a delayed chart response (`G-BATCH-ACCEPT`). Current presentation redesign is separately open. [Evidence](48-theiss-browser-handoff-acceptance.md#rail-acceptance-on-76f07579) | — |
| `DV2-5` · Integrated candidate and rollback | Accepted | Codex reconciled the accepted browser and batch evidence with the export retest and a rollback replay on the pinned `d28dc1a3` production image. [Evidence](48-theiss-browser-handoff-acceptance.md#task-119-acceptance-and-integrated-candidate) | — |
| `B07` · Installed candidate, sizing and real-data release | Accepted | Historical installed/sizing/full-data/publication acceptance retained in dated reviews. [Approved bounds](29-theiss-b07-approved-bounds.json), 047 r2, 098, 028 (`6268c023`); later deadline/query capacity amendments retained. Recovery is bookkeeping, not a new run. | — |
| `D01/V01` · Release documentation and final acceptance | Accepted | V2 API/scatter docs, geometry and verification recipe synchronized; specification trace and dependency review complete. `G-DOCS` / `G-FINAL`. [Review 70](70-theiss-final-acceptance.md) | — |

## Release dependencies

Arrows run from prerequisite to dependent. Solid arrows show task dependencies. Dashed arrows show dependencies involving roadmap gates. DeepSeek means DeepSeek V4.1 Flash.

Accepted tasks/gates are omitted from this active view; their history remains above and in the task archive. All accepted MVP tasks/gates are omitted. The graph below contains independent maintenance only; completed dependency history remains in the milestone table, dated reviews and archived YAML records.

```mermaid
flowchart TD
    M["169 · Compatible dependency refresh<br/>DeepSeek · Ready · M01"]
    V["M01 · Dependency verification<br/>Codex · After 169"]
    I["Confirmed runner and mapped PR<br/>CI maintainer · Missing input"]
    Q["TQ-03 · Independent of MVP<br/>Codex · Waits on CI inputs"]
    M -.-> V
    I -.-> Q
```

## Current work

- **MVP complete** · **16/16 (100%)** accepted at `3a70097c`. 168/164 and the presentation/export/documentation/final gates passed. [Final review 70](70-theiss-final-acceptance.md)
- **Verified** · 1683 frontend tests, lint/build; current production/development response replay; twelve ordinary/boundary PNGs and four primary full PDFs pass independent checks and raster review. Prior public import, calculations, installed/sizing and rollback acceptances remain separately scoped.
- **Next implementation** · DeepSeek may start independent **169 / M01**, the bounded compatible Axios/router/Zod dependency refresh identified by the final dependency review. No further MVP coding or repeated source import.
- **Actual blocker / forecast** · TQ-03 awaits CI-maintainer confirmation of a hosted runner and mapped PR. No Codex-owned MVP action remains. No measured calendar ETA is available for independent maintenance/CI inputs.

## Independent maintenance

These outcomes are outside the sixteen MVP milestones; they do not change its acceptance percentage.

| Milestone | Status | Next action / evidence | Open tasks |
| --- | --- | --- | --- |
| `M01` · Compatible client dependency maintenance | Pending · ready | DeepSeek updates the approved compatible HTTP/router/validation packages and lock; Codex verifies regression/audit results. Current-path risk review and separately retained Plotly-chain findings are in [Review 70](70-theiss-final-acceptance.md). | 169 · DeepSeek |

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
