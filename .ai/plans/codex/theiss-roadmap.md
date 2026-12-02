# Theiss dashboard roadmap

Codex owns this roadmap and the supporting plans in this folder. Agent batch plans and research live in the parent planning directory.

**MVP: 15 of 16 milestones accepted (94%) · B06 awaits the repeated-admission fix 181 · Reviewed 2026-11-28**

**Admin setup: A01 accepted · 1 of 1 (100%). Import optimization: P01 in progress · 0 of 1 accepted.**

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
| `B06` · Batch upload and reset | In progress · 181 ready | 175/177 accepted; live Hide/reopen and first synthetic publication pass. A second import retains the old batch ID and stalls after create: 181 fixes the attempt-lifetime transition. Codex completes the sequential/overlap flow after delivery. [Review](72-managed-import-performance.md#review-of-batch-62-and-task-180-authorization) | [181](../../tasks/todo/181-reset-settled-state-before-a-new-managed-admission.yaml) |
| `DV2-5` · Integrated candidate and rollback | Accepted | Codex reconciled the accepted browser and batch evidence with the export retest and a rollback replay on the pinned `d28dc1a3` production image. [Evidence](48-theiss-browser-handoff-acceptance.md#task-119-acceptance-and-integrated-candidate) | — |
| `B07` · Installed candidate, sizing and real-data release | Accepted | Historical installed/sizing/full-data/publication acceptance retained in dated reviews. [Approved bounds](29-theiss-b07-approved-bounds.json), 047 r2, 098, 028 (`6268c023`); later deadline/query capacity amendments retained. Recovery is bookkeeping, not a new run. | — |
| `D01/V01` · Release documentation and final acceptance | Accepted | V2 API/scatter docs, geometry and verification recipe synchronized; specification trace and dependency review complete. `G-DOCS` / `G-FINAL`. [Review 70](70-theiss-final-acceptance.md) | — |

## Release dependencies

Arrows run from prerequisite to dependent. Solid arrows show task dependencies. Dashed arrows show dependencies involving roadmap gates. DeepSeek means DeepSeek V4.1 Flash.

Accepted tasks/gates are omitted from this active view; their history remains above and in the task archive. Package creation and import performance are separate scoped outcomes; the CI-input branch remains independent.

```mermaid
flowchart TD
    W["180 · Single-JSON publication bind<br/>DeepSeek · Ready"]
    V["G-IMPORT-PERF · Actual-driver + 35-file proof<br/>Codex · After 180"]
    W -.-> V
    B["181 · Fresh state for repeated admission<br/>DeepSeek · Ready"]
    BC["G-BATCH-CONTROLS · Sequential and overlap flow<br/>Codex · After 181"]
    B -.-> BC
    I["Confirmed runner and mapped PR<br/>CI maintainer · Missing input"]
    Q["TQ-03 · Independent of MVP<br/>Codex · Waits on CI inputs"]
    I -.-> Q
```

## Current work

- **MVP follow-up open** · **15/16 (94%)** accepted; historical scope remains in [Final review 70](70-theiss-final-acceptance.md). B06 now awaits a newly reproduced second-admission fix, not the already accepted 177 correction.
- **B06 next step ready** · [181](../../tasks/todo/181-reset-settled-state-before-a-new-managed-admission.yaml) fixes stale attempt identity/budget/view after a terminal batch. Live first import and Hide/reopen pass with exactly one create/PUT/finalize. Codex resumes sequential/overlap acceptance immediately after delivery. No dependency on 180.
- **M01 complete** · 169 independently accepted at `87cb3dcd`: clean install/lock verification, 1683 tests, lint/build, production audit and ten PNG/two PDF replay checks pass. [Acceptance](70-theiss-final-acceptance.md#task-169-acceptance)
- **A01 accepted** · 170–174 and `G-ADMIN-CREATE` accepted at `4cfcd3cc`: Blank stays in Admin; Package creates/navigates with keyboard selection, 390px form, retained selection after a no-match search, single apply and enabled empty Upload dialog. [Plan 71](71-admin-package-creation.md#batch-62-acceptance-at-4cfcd3cc)
- **P01 implementation ready** · 176 accepted as research; 178/179 accepted. Independent bounded reproduction shows approximately 37% lower prototype write median with a single JSON bind; this is not yet a production/full-import gain. [180](../../tasks/todo/180-use-single-json-bind-for-aggregate-publication.yaml) implements and checks the actual writer. Codex then measures the full 35-member public flow under existing bounds. [Review and plan](72-managed-import-performance.md#review-of-batch-62-and-task-180-authorization)
- **External blocker / owner** · TQ-03 awaits CI-maintainer confirmation of a hosted runner and mapped PR. Codex runs the existing CI verification after those inputs arrive. No calendar ETA is supported by evidence. The three scoped Plotly-chain audit entries remain recorded separately.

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

## Import performance

User-requested optimization is separate from historical functional acceptance. Progress: **0/1 accepted (0%)**. No measured completion ETA or SLA is available yet.

| Milestone | Status | Next action / evidence | Open tasks |
| --- | --- | --- | --- |
| `P01` · Measured managed import optimization and truthful progress | In progress · 180 ready | Corrected research and 178/179 accepted. Implement the typed JSON-document bind without relaxing guards, prove gain on the actual driver, then Codex runs the attributable full-size import. No external blocker or measured completion ETA. [Plan 72](72-managed-import-performance.md) | [180](../../tasks/todo/180-use-single-json-bind-for-aggregate-publication.yaml) |

## Repository test workflow

Track repository-wide test improvements here independently of the sixteen Theiss acceptance milestones.

| Milestone | Status | Evidence or next action | Open tasks |
| --- | --- | --- | --- |
| `TQ-01` · Scoped developer commands and covered backend entry point | Accepted | Refreshed clean-checkout baseline at `0aa17c69` (backend measured at `56385857`, carried unchanged because the backend image does not include `frontend/`): 3,592 passed, 41 skipped, 1 deselected, 0 failed, 85.33% coverage, pytest 1616.34 s. Frontend at `0aa17c69`: 94 files, 1,840 tests, 0 failed; coverage 88.23 / 82.17 / 88.79 / 90.74 against 42 / 47 / 31 / 42. The repair added a tracked API inventory generator with `api-inventory` / `-Check`, split the two nginx CSP negative controls into invariants plus provenance skips, and normalized the only mixed-line-ending blob. The archived `85657b30` figures remain as history. [74 evidence](74-test-baseline-refresh.md), [113 evidence](../../tasks/done/113-run-rollback-tests-in-linux-suite_DONE.yaml), [execution plan](../43-test-improvement-execution.md) | — |
| `TQ-02` · Independent test behavior and resource ownership | Accepted | Browser teardown and the two-worker PostgreSQL pair passed. Explicit token checks reject worker aliases and invalid paths before setup. Only the verified worker scope is qualified. [105](../../tasks/done/105-close-test-harness-follow-ups_DONE.yaml), [106](../../tasks/done/106-isolate-explicit-token-worker-staging_DONE.yaml), [110](../../tasks/done/110-reject-ambiguous-test-run-tokens_DONE.yaml) | — |
| `TQ-03` · Measured optimization and focused PR feedback | Blocked · external input | Scoped checks remain accepted. Three inputs are missing: (1) a confirmed hosted runner identity with an owner for the nightly/failure path; (2) a PR mapped to the routing rules; (3) paired shadow/full samples on one revision (at least 20 ordinary feature samples) once (1) exists. The CI maintainer owns (1) and (2); Codex runs the existing CI verification after they arrive. Independent of MVP. [Frontend evidence](47-tq03-frontend-worker-evidence.md), [PostgreSQL evidence](51-tq03-postgresql-worker-evidence.md) | Codex after CI inputs |

## Maintenance

1. Before dispatch, assign each new YAML task a `roadmap_milestone` from the table. Link the task in that row and state in its acceptance criteria what evidence it contributes to the milestone. Add or revise the roadmap first if the scope has no matching milestone.
2. After validating every batch, Codex updates the task records and affected roadmap rows before dispatching more work. Record the validated revision or evidence link, update blockers and next actions, and recalculate accepted milestones when an outcome passes or reopens. Record validation even when the percentage stays the same.
   For each open gate, identify the owner of its next check. Execute ready Codex checks during the review, including staging and consuming browser handoffs in one session. Use **In progress** for partial verification. Use **Blocked** for a missing prerequisite and identify its owner and required evidence.
3. Keep task history in the [archive](../../tasks/done/) and detailed contracts in [Plan 23](23-theiss-dashboard-implementation-execution.md) and [Plan 26](26-theiss-dashboard-design-v2-execution.md). Keep current milestone status in this file.

Completed planning records remain available at Git revision `f66292a9`. Use `git show f66292a9:.ai/plans/<filename>` to open an original plan path cited in historical evidence.
