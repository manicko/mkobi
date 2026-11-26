# Theiss dashboard roadmap

Codex owns this roadmap and the supporting plans in this folder. Agent batch plans and research live in the parent planning directory.

**75% accepted · 12 of 16 milestones · Reviewed 2026-11-26**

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
| `DV2-3D` · Figures and palettes | Reopened | 168 normal capture passes; wider numeric/missing total labels still overlap because capacity reads ticks only. [Review 69](69-dashboard-weekly-budget-validation.md) | 168 · DeepSeek ready |
| `DV2-3-VERIFY` · Live V2 browser acceptance | Blocked | Current production/development replay completes; 168 total-label boundary fails. Prior live public-flow evidence retained. | Codex after 168 |
| `B05` · V1 and shared browser regression | Accepted | Codex verified V1 and unmanaged routing, audience discovery, filters, keyboard selection, paging, Select all, Clear, and recovery from a failed option read on `8120387a` (`G-B05`). [Evidence](48-theiss-browser-handoff-acceptance.md#v1-browser-acceptance-on-2026-11-14) | — |
| `DV2-4` · PNG and full-dashboard PDF | Blocked | Ten actual PNGs and two seven-page PDFs pass independent checks; normal weekly page fits. Wider/missing total labels still fail rendered inspection. | 164 · Codex after 168 |
| `B06` · Batch upload and reset | Accepted | 117 and 118 passed. Historical batch/reset acceptance retained; live reset suppressed a delayed chart response (`G-BATCH-ACCEPT`). Current presentation redesign is separately open. [Evidence](48-theiss-browser-handoff-acceptance.md#rail-acceptance-on-76f07579) | — |
| `DV2-5` · Integrated candidate and rollback | Accepted | Codex reconciled the accepted browser and batch evidence with the export retest and a rollback replay on the pinned `d28dc1a3` production image. [Evidence](48-theiss-browser-handoff-acceptance.md#task-119-acceptance-and-integrated-candidate) | — |
| `B07` · Installed candidate, sizing and real-data release | Accepted | Historical installed/sizing/full-data/publication acceptance retained in dated reviews. [Approved bounds](29-theiss-b07-approved-bounds.json), 047 r2, 098, 028 (`6268c023`); later deadline/query capacity amendments retained. Recovery is bookkeeping, not a new run. | — |
| `D01/V01` · Release documentation and final acceptance | Blocked | Current docs synchronized. Codex runs G-FINAL after the verified presentation/export failures are repaired and retested. | Codex after G-PRESENTATION + G-EXPORT |

## Release dependencies

Arrows run from prerequisite to dependent. Solid arrows show task dependencies. Dashed arrows show dependencies involving roadmap gates. DeepSeek means DeepSeek V4.1 Flash.

Accepted tasks/gates are omitted from this active view; their history remains above and in the task archive. Accepted 156/160/165 and completed source-target restoration/replay checks are omitted. Reopened 168 retains its implementation and review history in the current YAML.

```mermaid
flowchart TD
    W["168 · Budget weekly total labels<br/>DeepSeek · Ready"]
    E["164 · Boundary artifact retest<br/>Codex · Waits on 168"]
    GP["G-PRESENTATION<br/>Codex · Waits on 168"]
    GE["G-EXPORT<br/>Codex · After 164"]
    F["G-FINAL<br/>Codex · After visual gates"]
    I["Confirmed runner and mapped PR<br/>CI maintainer · Missing input"]
    Q["TQ-03 · Independent of MVP<br/>Codex · Waits on CI inputs"]
    W -.-> GP
    W --> E
    E -.-> GE
    GP -.-> F
    GE -.-> F
    I -.-> Q
```

## Current work

- **Accepted** · 156/DV2-3C at `798d7dc9`; 160/165 remain accepted. Frontend 88 files/1674 tests, lint/build pass independently. MVP is **12/16 (75%)**. [Review 69](69-dashboard-weekly-budget-validation.md)
- **Completed Codex checks** · Current production/development response replay at 1920/1366/390/return preserves both selected labels and 130 weeks, with zero normal tick/total overlaps. Ten genuine PNGs and two full seven-page PDFs pass independent checks; normal weekly page raster fits. Prior 35-member public publication remains separately accepted. No repeat import.
- **Single ready correction** · DeepSeek completes 168's existing requirement to budget formatted total widths, not just ticks. Wider numeric totals and mixed missing weeks produce actual rendered overlaps. Preserve ordinary captured improvements; no new task or encoder/backend rewrite.
- **Codex after delivery** · Render ordinary and boundary cases, finish 164/G-EXPORT and G-PRESENTATION, then execute G-FINAL. Current executable checks are complete; failed implementation criteria hold the remaining gates.
- **Independent blocker / forecast** · TQ-03 needs CI-maintainer runner/PR inputs. No evidence supports a coding ETA; 168 is ready now.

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
