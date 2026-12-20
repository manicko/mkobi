# Architecture & Production Readiness

**Milestone:** PERF-03. **Objective:** OBJ-032. **Execution batch:** 505.
Baseline for planning: `8833b5e85095782f5641ab140033f18d6271e5d8` (current source plus separately owned in-flight planning changes).
[Plan authoring](../../docs/00-overview/development-process.md#plan-authoring) and [execution batches](../../docs/00-overview/development-process.md#execution-batches).

## Approved admission

PO, 2026-12-19: Architecture & Production Readiness. Audit the current architecture and identify weak points, fix
them and repeat load testing to learn what numbers are achievable. Prefer evaluation of GitHub Actions for independence
from local-host load, if feasible. The choice of environment and qualification scope requires a PO decision.
Keep task 362 blocked; Codex must ask the PO after the architecture audit and corrections. PO approved PERF-03
and PERF-04 as two separate milestones, each with a DeepSeek Tech Lead and independent Codex validation.

PO also confirmed that agents have GH_READ_TOKEN in the system environment and can read Actions evidence after PO push/dispatch. This is read-only access, not authority to write or trigger CI. Add the separate 520 and 521 members; no workflow is created during planning.

The admitted objective is in the ledger. Do not renegotiate PERF-R1–PERF-R11, DIA-1–DIA-4,
TRR-R7, TRR-R10, TRR-R13–TRR-R15, ADR-009 or the existing 10x/30 s requirement. Source evidence:
[365 read audit](../research/365-managed-read-architecture-audit.md), [451 overlap](../research/451-append-overlap-stages.md),
[452 APPEND probe/merge](../research/452-append-probe-and-merge-audit.md), [390 publication reference](../research/390-publication-reference-profile.md),
and [template cutover](109-managed-dashboard-template-cutover.md). Historical timing is not a current benchmark.
Existing task 504 and gate 382 own options performance; 486 owns the Managed cutover. Do not duplicate these.

## PO clarification / REPLAN — 2026-12-20

This amendment governs remaining work and interpretation of integrated AC2-AC4; the original admission, audit and
completed members remain historical evidence. PO clarification: audit architecture, remove evidenced unnecessary
operations, dead/duplicate or inefficient code, then establish the actual baseline of the corrected system.
**No aggregate speedup claim, whole-system old/new comparison, or minimum improvement is required in PERF-03.**
Focused before/after measurements remain useful for a specific correction when justified; do not rerun completed work.

519 was closed in tidy-circuit at `6057cdde`, with the PO authorizing a limited first stage (60–90 minutes,
representative 1x, 3x read, FRESH, APPEND, one concurrent-load case), standard hosted Actions after suitability smoke,
measured usable disk bounds, PO manual dispatch and read-only agent evidence. The four-hour matrix, 10x qualification,
20 GiB free disk/10 GiB temporary proposal and broader axes are **not authorized**. No Cartesian matrix or compulsory
old-revision run. Use the existing decision report on integration; do not redo 519 or rewrite its closure. The earlier proposal for matched qualification and a full campaign is superseded for the initial reference.
Corrected-revision repeatability and valid statistics within budget suffice.

520: smoke and minimal single-revision hosted callable runner; 521: read-only actual run evidence; 510: measure
only authorized cells on the corrected revision via live Managed endpoints, pin fixture/configuration/runner, exact
output, stage metrics, sample counts/variability and limits, and publish the versioned protected reference;
511: independently verify audit dispositions, corrections, exactness and representative reproducibility within scope.
Re-use already closed 506–509/523/524 and the 519 decision. No new tasks or dependencies. Codex reports independently
whether the baseline is reproducible and which absolute targets are met, missed or unmeasured. Initial baseline
acceptance is distinct from certification of full production capacity; preserve all controlling product gates including
DAI-01 and OBJ-011 10x/30 s, and keep 362 blocked until explicit PO continuation. 512/515 own future cross-revision
comparisons to detect material and cumulative regressions. None of these clarifications authorizes relaxing existing
product constraints or running extra cells. Further scope/runner expansion needs PO approval.

**Handoff:** Tech Lead integrates this planning commit before starting remaining slices and has Codex independently
review the amended pending task requirements against the closed 519 evidence. If a slice has since been dispatched,
stop it at the safe boundary, preserve its evidence and replan the unstarted remainder with the owner; never rewrite
a dispatched or closed record in place. Owner: DeepSeek Tech Lead; trigger: integration of this commit; next action:
520 bounded smoke, then 521, 510 and 511. Approved objective text and dependencies remain unchanged, as the admitted
criteria already require measured scope, remediation and a reproducible reference, not a speedup.

## Architecture census

506 traces the current shared pipeline across all registered templates and every principal user workflow; concrete
findings have a reachable symbol, callers, proof, disposition and proposed correction. Inspect layer dependency
direction, duplicate semantics, dead paths, single pass, data grain, SQL scans/N+1, locks, memory, cache,
state/render, payload size, export, storage and queue behavior. Classify intentional distinct predicates separately.

## Capacity and reference protocol

507 designs reproducible independent measurements and takes only bounded diagnostics needed to select corrections.
Compare existing harnesses and possible Actions environments (hosted and dedicated) to an exclusive local run.
Use pinned fixtures and hashes, actual production configuration and fixed resource/admission envelope, repeat and
measure drift. Do not confuse constant-cardinality scaling with realistic dimension growth. Diagnose before
changing anything. No full scale campaign yet.

## Evidence-selected read correction

508 evaluates G03/G05 census duplication and dead helpers from 365 under current source and actual data. Preserve
G04/G11 distinct semantics, correctness, exact refusal counters and unchanged capacity/admission limits. Only
reviewed evidence releases a bounded change. Preserve before/after evidence and deterministic regressions.

## Evidence-selected platform cleanup

509 resolves other confirmed waste that is not already owned, including relevant 451/452 residuals. The Tech Lead
must EXTEND or REPLAN through plan-tasks for distinct remediation slices, with semantic anchors and tests. No
blanket refactoring authorization. Serialize shared-file edits; the validator remains independent. Audit findings
must be closed by evidence or named owner disposition, never by merely moving a task.

## Post-audit PO decision

519 is a separate Codex decision-preparation gate after corrections. Ask the PO about actual measured potential,
targets/limits, workload, GitHub Actions runner choice vs exclusive local/dedicated runner, cost and authorization;
also ask how to continue 362 and whether the historical proof-reference wording of OBJ-007/C6 needs an attributed
amendment. Without explicit approval, 519 retains an owned decision continuation and 510 does not run. No
automatic approval, no 10x claim, and no removal of 362's existing blocker. A refusal of a proposed method
requires an alternative/replan or bounded deferral, not an accepted capacity claim.

## Hosted benchmark qualification workflow

520 prepares the smallest approved Actions workflow after PO decision 519 for single-revision baseline measurement. Reuse
existing pinned actions, Compose, workload and manifest; use the 519-approved manual PO dispatch, never an expensive broad push trigger. If PO opts for a different runner, REPLAN rather than
building an unused workflow. Bounded smoke only; 510 owns the approved limited first-stage measurement.

## Agent Actions evidence

521 validates the provided GH_READ_TOKEN with read-only requests without exposing it. Use existing gh CLI first,
process-local GH_TOKEN mapping to the intended repository, exact commit SHA, workflow, run ID, attempt/job,
conclusion and sanitized log/artifact hash. No push, dispatch, rerun or mutation. If PO pushed but no matching run
exists, identify the missing trigger and owner. No evidence is a blocker, not green.

## Final reference and operating envelope

510 runs only the approved first stage on the corrected integrated revision. Establish the measured reference with a
durable, small manifest, synthetic dataset recipe, versioned expected outputs, exact environment/configuration,
resource limits, sampling and noise policy. Measure the five authorized workloads; other axes remain unmeasured
unless separately authorized. No old-revision comparison or speedup condition.
The 30 s 10x product requirement stays in OBJ-011 unless the PO formally amends it. An unmet target is visibly
unmet even when an approved smaller operating envelope is characterized; 362 remains independently blocked until
its PO disposition. Never lower caps or truncate output to make a run green.

## Delivery order and split rationale

| Task | Lane | Prerequisite | Rationale |
|---|---|---|---|
| 505 | DeepSeek Tech Lead | 486 | One coordinated decision cycle and single acceptance boundary. |
| 506 | DeepSeek audit | - | Independent evidence (architecture and call-site census). |
| 507 | DeepSeek research | 506 | Risk containment: diagnostic cost and environment selection before edits. |
| 508 | DeepSeek implementor | 506, 507 | Risk containment: managed read correction with separate exactness oracle. |
| 523 | DeepSeek implementor | 506 | Independent reviewability and risk containment: dead segment-probe removal has its own call-site/absence oracle and is disjoint from the live merge write path. |
| 524 | DeepSeek implementor | 506, 507 | Independent reviewability and risk containment: local Python dedup of the live additive merge path with parity/negative-control and matched before/after evidence. |
| 509 | DeepSeek implementor | 506, 507, 508, 523, 524 | Bounded handoff/disposition record after focused slices 523 and 524; serialize overlapping targets and close on named residual dispositions. |
| 519 | Codex research | 508, 509 | Independent PO decision preparation after remedies; no full run without PO approval. |
| 520 | DeepSeek implementor | 519 | Risk containment: approved Actions qualification workflow; bounded smoke only. |
| 521 | DeepSeek operational | 520 | Independent read-only evidence/credential oracle and playbook. |
| 510 | DeepSeek implementor | 520, 521 | Reproducible, approved reference and measured envelope. |
| 511 | Codex validator | 510 | Independent integrated qualification, not acceptance by the implementor. |

## Integrated acceptance

The parent acceptance criteria map AC1-AC4 to OBJ-032/C1-C4. 511 must verify them on one pinned integrated revision,
report each observed and unmeasured axis, reject invalid/missing evidence and attach a durable validation report.
Only the measured, approved operating envelope qualifies. 362 retains its own original product pass criteria;
its completion is not implied by 511. The parent is the only external entry point. The Tech Lead releases 505 after 486 integrated acceptance; 512 follows only after 505 integrated acceptance.

Objective documentation obligations: backend/frontend architecture (confirmed boundaries), processing API (retired APPEND
key-probe surface), backend testing (reference and protocol), deployment (qualified operating envelope and explicit limitations), agent verification playbook (read-only Actions evidence and PO trigger). New normative
decisions require a decision-register row before acceptance. Evidence and reports remain under the existing
retention mechanism; durable reference fixture is not a transient .ai/tmp artifact.

## Graph

```mermaid
flowchart LR
    M["486 · tech-lead · in-progress"]
    B["505 · DeepSeek · blocked"]
    A["506 · DeepSeek · pending"]
    R["507 · DeepSeek · pending"]
    I["508 · DeepSeek · pending"]
    X["523 · DeepSeek · pending"]
    Y["524 · DeepSeek · pending"]
    J["509 · DeepSeek · pending"]
    P["519 · Codex · pending"]
    PO["PO approval · pending decision"]
    W["520 · DeepSeek · pending"]
    E["521 · DeepSeek · pending"]
    F["510 · DeepSeek · pending"]
    V["511 · Codex · pending"]
    T["362 · Codex · blocked"]
    G["512 · DeepSeek · blocked"]
    M --> B
    A --> R
    A --> I
    R --> I
    A --> X
    A --> Y
    R --> Y
    A --> J
    R --> J
    I --> J
    X --> J
    Y --> J
    I --> P
    J --> P
    PO -.-> P
    P --> W
    W --> E
    W --> F
    E --> F
    F --> V
    B --> T
    B --> G
```

Batch membership is derived from each member's batch_parent, not scheduling edges.
The graph labels were generated at planning time, not live status authority.

## Finding dispositions and planning handoff

- 365 G03/G05 census and dead helpers: 506 completed the census (verdict go, closure e800e260); 508 closed the
  evidence-selected correction (commit e607fafd, closure 4d143fc4); details below.
- 365 structural guard: 514 remains pending in blocked batch 512, reusing verified current witnesses; not throughput evidence.
- 365 10x/OI-3/V-9: 507 completed the diagnostic protocol (verdict go, closure ce798106); 519 PO decision
  recorded and closed 2026-12-20 (go: limited 60-90 minute first stage on standard GitHub-hosted Actions
  after suitability smoke, measured disk bounds, manual PO dispatch, read-only evidence; 200 ms p95 and
  10x/30 s retained, full matrix and dedicated runner unapproved); 510 pending for approved first-stage
  qualification only; 362 substantive criteria unchanged, blocked pending independent integrated 505
  acceptance and a separate PO continuation decision after first-stage results.
- 451/452 repeat work: 506/507 rechecked; 509 closed the bounded residual dispositions (closure e09996c0) and scoped slices 523/524 completed; no blanket SQL/Polars rewrite.
- 506 A-506-SEGMENT-PROBE-DEAD: 523 closed the dead segment-key probe removal with call-site/absence proof (closure 35f2533f); live date-only stages and fences stay.
- 506 P5 / A-506-MERGE-REPEAT: 524 closed bounded local Python dedup in the merge write path with parity, negative controls and matched before/after measurement (closure e5d2d2a9); no blanket SQL/Polars rewrite.
- 506 A-506-OVERLAP-REPEAT / TRR-R15: accepted_as_bound by the 519 PO decision 2026-12-20 (Q6 exact wording
  "Accept current bounded repeat"; reconsider only if evidence shows material performance impact while preserving
  confirmation correctness, Q2 item 6); no implementation is authored against it.
- 506 A-506-REBUILD-OPTIONS: Tech Lead disposition (2026-12-20) retains rebuild_options and its dashboard_filter_values write as a bounded compatibility contract because the mandatory max_filter_dim_values cardinality refusal and retained legacy effective-filter readers still bind; bounded deferral owner tech-lead, re-entry when the legacy effective-filter read path retires, review by 2027-01-15; no removal slice.
- 506 A-506-LEGACY-RETENTION: verified_no_change per ADR-009 and guard tests at e800e260 (relevant source unchanged at 4d143fc4); no work authored.
- 508 closed A-365-G03-CENSUS, A-365-G05-CENSUS and A-365-DEAD-HELPERS (commit e607fafd, closure 4d143fc4); not duplicated. Options access path remains 382/504 DAI-01.
- PO-CI-20261219: 520 and 521 separate workflow execution and evidence retrieval; 510 references actual runs.
  520 implementation and fixes from `1e603f56` through `5abd43f1` (including `4899f258`) are locally complete
  and preserved with their recorded checks; merge `732cb9b7` integrated the PO clarification `c75f56a2` after
  that dispatch and the implementation follows the corrected single-revision scope. Independent review of the
  repaired continuation and amended requirements was satisfied at Codex review-2
  (`.ai/tmp/codex-505-reqlan-review-2.md`, observed HEAD `3532349c`); the later hardening was rechecked by the
  independent Validator lane (reviews 16-18; latest `.ai/tmp/validate-impl/520/review18.md`, ACCEPTED WITH
  ADVISORIES non-blocking, observed HEAD `5abd43f1`) because the Codex CLI hit its usage limit. No hosted
  smoke proof exists yet; agents cannot push or dispatch. The only remaining blockers are Product Owner write
  actions: (a) integrate the workflow on the default branch (`origin/main`; merge, push or PR as the Product
  Owner chooses); (b) branch-protection approval if any protection rule blocks merge or push; (c) push the
  intended ref/candidate commit; (d) manually dispatch `performance-qualification` via `workflow_dispatch`
  with `mode=smoke` and `revision_sha` equal to the exact `GITHUB_SHA` of the dispatched ref; then (e) agents
  collect read-only evidence (521) and preserve run ID, attempt, actor and hashes. 520 stays pending and open;
  521, 510 and 511 remain pending in dependency order until hosted evidence exists.
- Existing 504 and 382: retain current owners; no duplicate task. 486 is an external prerequisite.
- Before dispatch the Tech Lead addresses shared-file conflicts, records the approved decision and every material
  finding's disposition, and follows the existing research verdict/independent gate contract.
- 512 stays blocked and undispatched until independent integrated acceptance of 505; completing an individual
  member does not release it. The repair names that exact missing input and owner in 512's `blocked_by` so the
  generated next action exposes 505 integrated acceptance; the underlying `planning_graph._readiness` generic
  blocked wording for a blocked task with a pending prerequisite is reported to the Tech Lead for tool repair.

**Live planning handoff (reconciled 2026-12-20, observed HEAD 5abd43f1).** Pending operation: none open.
Attributed continuation and hosted blocker are recorded on task 520 and batch 505's append-only context.
520 is locally complete and independently rechecked (review18, ACCEPTED WITH ADVISORIES non-blocking); its
independent continuation review was satisfied at Codex review-2 and the later hardening was rechecked by the
independent Validator lane because the Codex CLI hit its usage limit. Pending blocker: only Product Owner
write actions remain — (a) integrate the workflow on the default branch (`origin/main`; merge, push or PR as
the Product Owner chooses); (b) branch-protection approval if any protection rule blocks merge or push; (c)
push the intended ref/candidate commit; and (d) manually dispatch `performance-qualification` via
`workflow_dispatch` with `mode=smoke` and `revision_sha` equal to the exact `GITHUB_SHA` of the dispatched ref
(owner Product Owner; trigger: PO default-branch integration, push and dispatch). Next actions: (e) 521
read-only evidence collection preserving run ID, attempt, actor and hashes, then 510 approved first-stage
reference, then 511 independent validation and 505 integrated acceptance; 512 follows only after 505
accepted. 362 stays blocked pending independent integrated 505 acceptance plus a separate PO continuation
decision after first-stage results. Retained deferrals: A-506-REBUILD-OPTIONS (owner tech-lead, review by
2027-01-15) and A-365-10X-CAPACITY / A-507-UNMEASURED-AXES (owner Product Owner, review by 2027-01-15);
A-507-OPTIONS-P95-MISS remains pending tech-lead through 382/504 DAI-01. No new tasks, edges, statuses or
acceptance.

### Planning handoff — EXTEND 2026-12-20 (observed HEAD 4d143fc4)

> Historical record retained as attribution and superseded by the live handoff above: 523 and 524 closed
> (35f2533f, e5d2d2a9), 509 closed (e09996c0), and the pending A-506-OVERLAP-REPEAT / TRR-R15 decision routed
> through 519 was resolved by the 519 go decision (Q6 "Accept current bounded repeat", accepted_as_bound;
> 519 closed 2026-12-20). No action remains from this dated block.

- Pending operation/target: none open; EXTEND authored focused batch-505 members 523 and 524, and 509 remains the bounded handoff/disposition record depending on both.
- Pending decision: A-506-OVERLAP-REPEAT / TRR-R15 — owner Product Owner, routed through existing task 519 (Codex prepares the brief); question is whether to authorize a confirmed-attempt date-statement reuse/skip only under the advisory lock with a proven binding/definition/prepared-input identity fence and unchanged revision/digest fences, or accept the current two bounded statements; it unblocks an optional follow-up optimization task and the 451/452 residual wording, and nothing is dispatched against it until answered.
- Bounded deferral: A-506-REBUILD-OPTIONS — owner tech-lead; rebuild_options and its dashboard_filter_values write stay as a compatibility contract; re-entry when the legacy effective-filter read path retires; review by 2027-01-15.
- Exact next actions: dispatch 523 and 524 (disjoint production/test file sets; 524 uses the 507 protocol for matched before/after measurement); then 509 closes the handoff/disposition record citing 523/524 evidence; then 519 obtains the PO decision. 510 and 362 stay blocked pending 519; 512 stays blocked pending independent 505 acceptance. No 10x/30 s claim, no cap/timeout/envelope change and no change to 362's criteria.
