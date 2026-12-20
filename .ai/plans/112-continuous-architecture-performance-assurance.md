# Continuous Architecture & Performance Assurance

**Milestone:** PERF-04. **Objective:** OBJ-033. **Execution batch:** 512.
[Plan authoring](../../docs/00-overview/development-process.md#plan-authoring) and
[execution batches](../../docs/00-overview/development-process.md#execution-batches).

## Approved admission

PO, 2026-12-19: Continuous Architecture & Performance Assurance. Make changes that degrade the architecture or
performance quickly detectable. Register this separate milestone and one DeepSeek-coordinated batch, with Codex
independent acceptance. Reuse the qualified PERF-03 baseline rather than inventing a parallel benchmark framework.
The objective's source and criteria are in the ledger; PERF-R, DIA, ADR-009 and existing error/semantic rules remain.

## PO clarification / REPLAN — 2026-12-20

PERF-03 establishes a reproducible protected baseline of the current corrected revision; PERF-04 is where future
changes are compared with that reference (and matched base/candidate when needed for regression detection and
calibration). The goal is to detect deterioration early, not to require continuous speedups. Keep the approved baseline
fixed until an independently reviewed, explicitly authorized reseed; do not let successive small changes hide drift.
Fast deterministic architecture and code-quality guards run on every PR. Runtime tests run only for potentially
performance-impacting changes, with conservative coverage for shared/unknown changes and a recorded non-impact skip
policy. Select minimal representative workloads, reuse the 510 runner/manifest and justify heavier periodic/release
qualification within a separately approved cost and resource envelope; the rejected four-hour matrix is not a default.
Distinguish regression detection from absolute product SLO attainment: recording a baseline miss does not pass or
amend its owning requirement. Actual regression, missing required evidence, bad correctness or unauthorized reference
changes remain failures. 513/515/516/522 specify this routing and comparison contract; 518 independently demonstrates
both failure detection and economical selection. Preserve the existing dependencies, objective and independent gate.

## Tools and gate design

513 inventories and pilots current checks before comparing off-the-shelf tools. Evaluate actual coverage, runtime,
false positives, deployment/CI coupling, cost, maintenance, integration, and whether a tool adds anything beyond
existing lint, tests, Template Compliance, options benchmark and load_profile. Select only justified capabilities.
No new dependency/service, runner expense or unapproved policy threshold by assumption.

## Architecture and quality gates

514 turns enforceable architecture rules into fast deterministic fitness functions and quality checks from existing
tools, including cross-template compliance, layering, single-pass, query count, draft zero read/render, declared
dependencies, parity, resource bounds, dead/duplicate new code and owned exceptions. Every new regression finding
should gain a permanent guard whenever feasible. Prove negative controls, not merely test presence.

## Performance regression gate

515 uses the protected approved reference and matched base/candidate comparisons for regression detection and
calibration. Report absolute existing target violations independently, and reject real performance/resource
regressions or missing required evidence. Existing reference and measurements are used, not rewritten to make a gate green. Separate
structural counters, bounded API-first PR cases, heavier scale/capacity campaigns only within a
separately PO-authorized envelope, and rendered evidence where needed.

## CI integration

516 integrates checks in existing required PR CI using the same callable runner. 522 owns separate
scheduled/release qualification within a separately PO-authorized envelope. All PRs get
fast deterministic checks; conservative affected-workload routing defaults to all bounded scenarios for unknown
or shared changes. Preserve existing required check names, no broad permissions, explicit resource cleanup and
bounded artifacts; actual CI positive and negative controls are part of acceptance. A PO push on an existing PR can
trigger pull_request; a push without a PR should not be assumed to run the current workflow. If another event is
needed, choose only a narrow explicit approved trigger. Agents read evidence with 521, never write or dispatch.

## Scheduled and release qualification workflow

522 extends the approved 520 performance workflow and 515 runner for justified, separately authorized scheduled
and release scale/concurrency qualification.
Use PO-approved schedule, permitted refs, manual workflow_dispatch and runner/time/storage/cost limits. Separate
heavy qualification from bounded PR checks; reuse the same runner and reference. No deploy side effect. Capture
exact Actions revision, run and attempt via 521; require operator action on missed/failed required runs. Hosted
runner accessibility or trigger approval is a blocker, not a local proxy for success.

## Operational monitoring

517 reuses existing runtime instrument sources and adds only justified bounded gaps, with actionable stage/route
latency, errors/refusals, queues, throughput, CPU/memory, storage, resource headroom and tested alerts. No
high-cardinality private data or parallel monitoring stack. Distinguish real production deployment from staged
validation.

## Delivery order and split rationale

| Task | Lane | Prerequisite | Rationale |
|---|---|---|---|
| 512 | DeepSeek Tech Lead | 505 | Coordinated decision cycle and integrated acceptance; reference is an external prerequisite. |
| 513 | DeepSeek research | - | Risk containment: ready-made tools versus reuse, approve thresholds and CI/env policy first. |
| 514 | DeepSeek implementor | 513 | Deterministic guard oracle separate from noisy timing evidence. |
| 515 | DeepSeek implementor | 513, 514 | Independent benchmark/comparison oracle; serialize shared fixture and testing documentation edits. |
| 516 | DeepSeek implementor | 514, 515 | Bounded required PR checks after callable guards. |
| 522 | DeepSeek implementor | 515, 516 | Separate heavy scheduled/release trigger and evidence, serialize shared CI/docs. |
| 517 | DeepSeek implementor | 513 | Independent telemetry/alert oracle with no overlap in CI wiring. |
| 518 | Codex validator | 516, 517, 522 | Independent integrated verification of actual enforcement and operational alert. |

## Integrated acceptance

Map AC1-AC5 to OBJ-033/C1-C5 at a pinned integrated revision. Codex exercises the required PR lanes,
clean and deliberate negative controls, incremental slowdown vs fixed reference, invalid or missing metrics,
noise rejection, separately PO-authorized scheduled/release cases and staged alert/recovery. Failures are assigned to the owning slice;
not accepted if a mandatory gate can be bypassed. Hosted runner access and branch protection are not assumed.

Objective documentation obligations: backend testing, development process required gates and authority,
new-dashboard authoring guidance, health and deployment operational runbook; document decisions constraining
future work in the existing register before acceptance. No extra state store or duplicate workflow.

## Graph

```mermaid
flowchart LR
    P["505 · DeepSeek · blocked"]
    B["512 · DeepSeek · blocked"]
    R["513 · DeepSeek · pending"]
    A["514 · DeepSeek · pending"]
    C["515 · DeepSeek · pending"]
    I["516 · DeepSeek · pending"]
    M["517 · DeepSeek · pending"]
    S["522 · DeepSeek · pending"]
    V["518 · Codex · pending"]
    P --> B
    R --> A
    R --> C
    A --> C
    A --> I
    C --> I
    R --> M
    I --> V
    C --> S
    I --> S
    S --> V
    M --> V
```

The Tech Lead releases 512 after 505 integrated acceptance. Membership comes from batch_parent, not scheduling edges. Graph labels describe the authoring snapshot only.

## Finding dispositions and handoff

- No consolidated permanent cross-revision gate found: 513 tool comparison, 515 matched comparison, 516 required CI.
- 365 structural guard pending: 514 maps and protects it; reuse current checks and avoid duplicating 378/493/504.
- Ongoing load and real-world degradation: 515 shared profile, 522 scheduled/release workflow, 517 telemetry and alerting.
- PO-CI-20261219: 516 required PR checks and 522 recurring/release qualification use read-only evidence protocol 521. No additional independent framework.
- Baseline reseed, new tool/service and CI runner cost or threshold changes requiring a product decision: owner PO,
  decision before implementation. Missing or declined authorization stays visible, not a green check.
