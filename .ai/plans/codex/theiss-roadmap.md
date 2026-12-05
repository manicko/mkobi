# Theiss dashboard roadmap

This chat owns the Theiss dashboard's functional roadmap and acceptance records, plus the explicitly approved C01 project-wide configuration/contract planning extension. DeepSeek owns C01 audits and implementation; Codex specifies tasks, validates returned evidence and maintains architecture/roadmap. Other architecture and import-performance development belong to the parallel agent; their plans and task statuses are reference material, not work to execute or plan here. Historical shared records remain linked below.

**Theiss functional MVP: 16 of 16 milestones accepted (100%) · B07 capacity and recovery corrections accepted · Reviewed 2026-12-03**

**Admin setup: A01 accepted · 1 of 1 (100%). Acceptance applies to the recorded baselines; newer backend performance changes require the parallel owner's qualification.**

**Project-wide configuration extension C01 · 0/1 accepted.** On 2026-12-04, Codex accepted 16 implementation tasks at 72ba1e3f. A 500-member declaration was accepted and the upload stopped at file 101. Tasks 220 and 238 are ready to fix the snapshot and quota. Hosted qualification awaits task 210. [Evidence](79-configurable-limits-and-api-contracts.md#merged-candidate-validation)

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
| `B06` · Batch upload and reset | Accepted | 181 independently accepted at `dfd9e67a`: two live imports on the same mounted dashboard, explicit overlap Load, revisions 1→2, Hide/reopen without replay and confirmed Reset. [Review](72-managed-import-performance.md#batch-180181-independent-acceptance) | — |
| `DV2-5` · Integrated candidate and rollback | Accepted | Codex reconciled the accepted browser and batch evidence with the export retest and a rollback replay on the pinned `d28dc1a3` production image. [Evidence](48-theiss-browser-handoff-acceptance.md#task-119-acceptance-and-integrated-candidate) | — |
| `B07` · Installed candidate, sizing and real-data release | Accepted | 204–206 independently accepted at `be7bb111`; 35-file recovery at `af1691ae`: 7,112,420 stored rows and eleven charts. Env/resources, safe refusal, corrected guide and startup guard pass. [Closing review](76-theiss-development-import-limits.md#final-review-of-204-and-206) | — |
| `D01/V01` · Release documentation and final acceptance | Accepted | V2 API/scatter docs, geometry and verification recipe synchronized; specification trace and dependency review complete. `G-DOCS` / `G-FINAL`. [Review 70](70-theiss-final-acceptance.md) | — |

## Release dependencies

Arrows run from prerequisite to dependent. The graph shows open C01 and Theiss filter dependencies. See the [exact task dependencies](79-configurable-limits-and-api-contracts.md#implementation-tasks). The separate TQ-03 hosted verification still requires its runner and mapped PR.

```mermaid
flowchart LR
    V["233 · 500-file verification<br/>Codex · Waiting for Docker"]
    G["248 · Draft PR workflow<br/>DeepSeek · Ready"]
    I["Publish and run hosted pilot<br/>Repository maintainer"]
    H["210 · Verify hosted pilot<br/>Codex · Blocked"]
    C["234 · Add configuration checks<br/>DeepSeek · After 248"]
    R["252 · Release qualification<br/>DeepSeek · After 210 and registry inputs"]
    G --> C
    C --> H
    I -.-> H
    H --> R
    M["251 · Dependency reports<br/>DeepSeek · Ready"]
    U["216 · Filter verification<br/>Codex · Waiting for owned PG19 runtime"]
```

## Current work

- **Hosted CI · 248 and 251 ready** · DeepSeek prepares the PR workflow and independent dependency reports locally. Add 234 to the PR workflow before the maintainer publishes it. Codex verifies the hosted pilot in 210 with read-only evidence. Release qualification 252 follows the pilot and registry setup. [Rollout and ownership](78-dependency-upgrade-roadmap.md#hosted-ci-prerequisites-and-rollout)

- **C01 · 220 and 238 accepted** · Codex needs an owned release-shaped Compose project for the 233 worker qualification. 234 awaits the local PR workflow from 248. [Evidence](../83-deepseek-batch-238-220-215-237.md#14-codex-review-and-next-actions-2026-12-05)
- **215 accepted, 216 open** · The focused dashboard-view rerun passed 112 tests. Codex needs an owned PostgreSQL 19 environment to rebuild the populated fixture and compare both timing arms. [Verification](../../research/216-theiss-dashboard-read-and-filter-verification.md)
- **Theiss incident recovery accepted** · **16/16 (100%)** historical MVP. Tasks 204–206 pass independent review; the 35-file recovery, safe limit refusal and eleven charts pass. This does not qualify the newly requested >64-member extension. The user's running dev configuration/images were not changed by acceptance. [Closing review](76-theiss-development-import-limits.md#final-review-of-204-and-206)
- **182/183 remain accepted** · Sequential reads, retained labels and error recovery pass on their recorded baselines. This incident does not reopen those tasks. [Review 73](73-theiss-dashboard-read-acceptance.md)
- **B06 accepted** · 181 retired settled attempt state safely; two browser publications and Reset pass. No pending B06 implementation.
- **M01 complete** · 169 independently accepted at `87cb3dcd`: clean install/lock verification, 1683 tests, lint/build, production audit and ten PNG/two PDF replay checks pass. [Acceptance](70-theiss-final-acceptance.md#task-169-acceptance)
- **A01 accepted** · 170–174 and `G-ADMIN-CREATE` accepted at `4cfcd3cc`: Blank stays in Admin; Package creates/navigates with keyboard selection, 390px form, retained selection after a no-match search, single apply and enabled empty Upload dialog. [Plan 71](71-admin-package-creation.md#batch-62-acceptance-at-4cfcd3cc)
- **P01 accepted** · JSON-writer candidate publishes all 35 files in 34m57s; the matched old-writer control exhausts the same 2,400s execution budget and rolls back to zero rows. Source sums/counts/warnings match independently. No finished-run speedup percentage or SLA is claimed. [Acceptance](72-managed-import-performance.md#whole-flow-control-acceptance)
- **184 evidence reviewed** · Eleven existing research records reconcile; reproduction, Git-delivery and lint/logging findings are recorded for the parallel owner. No new performance task or experiment. [Review 73](73-theiss-dashboard-read-acceptance.md#task-184-research-review-and-owner-handoff)
- **Outside this chat** · Architecture/performance execution and qualification continue with the parallel agent. TQ-03's CI-maintainer runner/PR inputs remain independent of Theiss acceptance. No ETA is asserted for either branch here.
- **199/201 accepted; integrated at `0a995c93`, 2026-12-02** · [201](../../tasks/done/201-isolate-audience-migration-revision-and-qualify-current-gate_DONE.yaml) qualifies source `97ddbede`: 3,650 backend passes, zero failures, 85.45% coverage; Codex independently reran 23 PostgreSQL checks. Delivery `3bbe1f75` contains the accepted 199 fixes and task 198's newer source. Two documentation conflicts against the advanced target `3982a275` were resolved by keeping the reconciled target content. [Final review](75-clean-checkout-gate-merge-review.md#codex-acceptance-of-task-201-and-final-merge-verdict), [integration record](75-clean-checkout-gate-merge-review.md#integration-record-task-202)
- **Qualified branch merged** · [202](../../tasks/done/202-merge-qualified-test-gate-into-feat-react_DONE.yaml) completed the local merge of `codex/201-qualified-gate` into `feat/react` as `0a995c93`. The merged verification inputs equal `97ddbede`, so the qualified gate carries over; focused merged-tree checks report 34 passed and 4 declared skips, and the API inventory check is current. Nothing was pushed or deleted and no history was rewritten.

## Configuration extension

Separate from the sixteen historical milestones. Progress: **0/1 accepted**. No production refactoring is authorized by the audit tasks.

| Milestone | Status | Evidence or next action | Open tasks |
| --- | --- | --- | --- |
| `C01` · Project-wide configuration management and contract synchronization | In progress | 220 and 238 accepted. 233 awaits an owned runtime. 234 follows 248 and joins the hosted pilot in 210. | [Active tasks and full history](79-configurable-limits-and-api-contracts.md#task-register) |

## Independent maintenance

These outcomes are outside the sixteen MVP milestones; they do not change its acceptance percentage.

| Milestone | Status | Next action / evidence | Open tasks |
| --- | --- | --- | --- |
| `M01` · Compatible client dependency maintenance | Accepted | 169 verified at `87cb3dcd`: reproducible lock, scoped audit reduction, 1683 tests and current production/development exports pass. [Acceptance](70-theiss-final-acceptance.md#task-169-acceptance) | — |

## Admin setup extension

This outcome is separate from the sixteen historical MVP milestones. Progress: **1/1 accepted (100%)**.

| Milestone | Status | Next action / evidence | Open tasks |
| --- | --- | --- | --- |
| `A01` · Create configured dashboards through the admin form | Accepted | Mode-aware completion, live configured creation, narrow/desktop controls and independent API/client/picker/form tests pass. Large-catalog, paging and failure/authority races are covered by maintained integration tests; the live catalog contains one package. [Acceptance](71-admin-package-creation.md#batch-62-acceptance-at-4cfcd3cc) | — |

## Parallel architecture and performance work

The parallel agent owns current plans, implementation and verification for this work, including tasks 185–188. This roadmap does not duplicate their live statuses or assign their checks to this chat. [Shared historical/performance record](72-managed-import-performance.md). P01's previously accepted evidence remains historical; task 184's bounded findings and artifact review are recorded in [Review 73](73-theiss-dashboard-read-acceptance.md#task-184-research-review-and-owner-handoff).

## Repository test workflow

Track repository-wide test improvements here independently of the sixteen Theiss acceptance milestones.

| Milestone | Status | Evidence or next action | Open tasks |
| --- | --- | --- | --- |
| `TQ-01` · Scoped developer commands and covered backend entry point | Integrated | Integrated at merge `0a995c93` into `feat/react`: source `3bbe1f75` on qualified inputs `97ddbede` — 3,650 passed, 41 declared skips, 1 deselected, zero failed, 85.45%, exit 0; full head/drift green and 23 independent PostgreSQL checks passed. Merged inputs equal `97ddbede`, focused merged-tree checks report 34 passed / 4 declared skips, and the API inventory is current. [Integration record](75-clean-checkout-gate-merge-review.md#integration-record-task-202), [final review](75-clean-checkout-gate-merge-review.md#codex-acceptance-of-task-201-and-final-merge-verdict), [execution plan](../43-test-improvement-execution.md) | [202](../../tasks/done/202-merge-qualified-test-gate-into-feat-react_DONE.yaml) · Codex |
| `TQ-02` · Independent test behavior and resource ownership | Accepted | Browser teardown and the two-worker PostgreSQL pair passed. Explicit token checks reject worker aliases and invalid paths before setup. Only the verified worker scope is qualified. [105](../../tasks/done/105-close-test-harness-follow-ups_DONE.yaml), [106](../../tasks/done/106-isolate-explicit-token-worker-staging_DONE.yaml), [110](../../tasks/done/110-reject-ambiguous-test-run-tokens_DONE.yaml) | — |
| `TQ-03` · Measured optimization and focused PR feedback | Blocked · external input | Scoped checks remain accepted. A confirmed hosted runner and mapped PR are missing; CI maintainer owns both inputs. Independent of MVP. [Frontend evidence](47-tq03-frontend-worker-evidence.md), [PostgreSQL evidence](51-tq03-postgresql-worker-evidence.md) | Codex after CI inputs |

## Maintenance

1. Before dispatch, assign each new YAML task a `roadmap_milestone` from the table. Link the task in that row and state in its acceptance criteria what evidence it contributes to the milestone. Add or revise the roadmap first if the scope has no matching milestone.
2. After validating every batch, Codex updates the task records and affected roadmap rows before dispatching more work. Record the validated revision or evidence link, update blockers and next actions, and recalculate accepted milestones when an outcome passes or reopens. Record validation even when the percentage stays the same.
   For each open gate, identify the owner of its next check. Execute ready Codex checks during the review, including staging and consuming browser handoffs in one session. Use **In progress** for partial verification. Use **Blocked** for a missing prerequisite and identify its owner and required evidence.
3. Keep task history in the [archive](../../tasks/done/) and detailed contracts in [Plan 23](23-theiss-dashboard-implementation-execution.md) and [Plan 26](26-theiss-dashboard-design-v2-execution.md). Keep current milestone status in this file.

Completed planning records remain available at Git revision `f66292a9`. Use `git show f66292a9:.ai/plans/<filename>` to open an original plan path cited in historical evidence.
