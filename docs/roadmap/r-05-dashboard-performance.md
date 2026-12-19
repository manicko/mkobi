---
id: roadmap-dashboard-performance
domain: overview
tags:
  - roadmap
  - performance
  - single-pass
  - dashboard
related:
  - roadmap
  - roadmap-theiss-row-reduction
  - decision-register
  - backend-architecture
  - create-dashboard
---

# Dashboard performance and single-pass architecture (PERF)

## Purpose

The PERF track carries the rule that a dashboard's work is proportional to the data it holds,
not to the number of charts it draws: a member's canonical transformation executes once, and a
chart's completeness is derived from the reduction that produced it. The rule binds **every
dashboard template, existing and future**, across both stages it touches - **T1** (ingestion and
publication) and **T2** (dashboard retrieval) - and this page carries the two milestones that
prove it.

The rulings are the rows `PERF-R1` to `PERF-R11` of
[the decision register](../00-overview/decision-register.md#performance-and-single-pass-processing).
The normative architecture statement, with the memory escape hatch and the exactness gate, is
[Backend Architecture - Single-pass transformation and derived completeness](../06-backend/architecture.md#single-pass-transformation-and-derived-completeness-perf-r1-perf-r2);
the checklist a new dashboard, template or package must satisfy is
[Create Dashboard - Plan the processing path](../11-guides/create-dashboard.md#plan-the-processing-path).

What the shipped product does is owned by the domain documents and is not restated here:
[processing API](../03-processing/processing-api.md#aggregation-architecture),
[data flow](../00-overview/data-flow.md#aggregation-architecture),
[managed package-query API](../02-dashboards/dashboards-managed-query-api.md) and
[processing schema](../09-database/schema-processing.md).

**Theiss is the reference implementation and the benchmark, not the boundary of the rule.** The
Theiss pipeline executed its canonical transformation once per aggregate graph instead of once
per member, and its read path recomputed a population it already held; both were measured as
material shares of their stage. That is why the rule exists and what a future template must not
repeat - not a licence for other templates to behave differently. What the code does now, and the
history of what it replaced, are owned by
[Backend Architecture - Single-pass transformation and derived completeness](../06-backend/architecture.md#single-pass-transformation-and-derived-completeness-perf-r1-perf-r2).

This page is navigation only. It owns no state and restates no condition: milestone identity,
status, owner, review date and acceptance conditions are read from [`.ai/roadmap.yaml`](../../.ai/roadmap.yaml);
objective statements and criteria from [`.ai/objectives.yaml`](../../.ai/objectives.yaml); task
state from `.ai/tasks/`; the execution order and acceptance design from the milestone plan; and
the human view is generated into [ROADMAP.md](../ROADMAP.md).

## Milestones

### PERF-01

`PERF-01` carries the single canonical transformation and derived completeness rule for every
dashboard template, existing and future, across T1 and T2. Its state, owner and acceptance
conditions are read at their source:

- [`.ai/roadmap.yaml`](../../.ai/roadmap.yaml) - the `PERF-01` row: identity, state, owner and its
  `accepts_when` acceptance claims, each naming a criterion of `OBJ-028`.
- [`.ai/objectives.yaml`](../../.ai/objectives.yaml) - `OBJ-028`, its scope and criteria; the
  criteria the `PERF-01` claims reference.
- [The generated roadmap](../ROADMAP.md) - the milestone hierarchy, open tasks and dependency edges.
- [Decision register - Performance and single-pass processing](../00-overview/decision-register.md#performance-and-single-pass-processing)
  - rulings `PERF-R1`, `PERF-R2`, `PERF-R3`, `PERF-R6`, `PERF-R8`, `PERF-R9`, `PERF-R10` and
  `PERF-R11`.
- [Backend Architecture - Single-pass transformation and derived completeness](../06-backend/architecture.md#single-pass-transformation-and-derived-completeness-perf-r1-perf-r2)
  - the normative statement, the memory escape hatch and the exactness gate.
- [Create Dashboard - Plan the processing path](../11-guides/create-dashboard.md#plan-the-processing-path)
  - the checklist a new dashboard, template or package must satisfy.
- [The 2026 archive](archive/2026.md) - the accepted row and the durable record; the plan, the
  T1/T2 baseline record and the independent verification report were purged at acceptance and are
  recoverable from git history at `df0d98c9`.

**Scope.** T1 covers ingestion and publication - the upload member's canonical transformation, the
aggregate reductions that follow it, and the single publication transaction. T2 covers dashboard
retrieval - the read path that reduces stored rows for the requested charts and reports their
completeness. The rules bind **every existing and future dashboard template**, managed package or
ordinary, and the generic path as well as the shipped Theiss package. A template's own definition
may choose a different overlap grain, a different chart set or a different reduction shape - those
choices are the template's, and none of them removes the single-transformation or
derived-completeness obligation.

### PERF-02

`PERF-02` carries the publication phase's capacity: the internal split of
`publication_committed.store_ms` into document assembly, the upsert itself and index maintenance,
the measurement-driven decision on what to change, and the reuse of `PERF-01`'s measurement
environment. Its state, owner, review date and acceptance conditions are read at their source:

- [`.ai/roadmap.yaml`](../../.ai/roadmap.yaml) - the `PERF-02` row: identity, state, owner,
  `review_by` and its `accepts_when` acceptance claims, each naming a criterion of `OBJ-029`.
- [`.ai/objectives.yaml`](../../.ai/objectives.yaml) - `OBJ-029`, its scope and criteria; the
  criteria the `PERF-02` claims reference.
- [Plan 97 - Publication capacity and test environment](../../.ai/plans/97-publication-capacity-and-test-environment.md)
  - the live plan: lane order, dependency edges, fixed decisions, gates and exit criteria.
- [The generated roadmap](../ROADMAP.md) - the milestone hierarchy, open tasks and dependency edges.
- [Decision register - Performance and single-pass processing](../00-overview/decision-register.md#performance-and-single-pass-processing)
  and [Capacity and admission](../00-overview/decision-register.md#capacity-and-admission) - rulings
  including `PERF-R4`, `PERF-R6`, `PERF-R7`, `PERF-R8`, `PERF-R9`, `PERF-R10` and `PERF-R11`.
- [Processing API - Managed batch stage and timing](../03-processing/processing-api.md#managed-batch-stage-and-timing)
  - the stage contract around the publication transaction, owned there and not redefined here.

**Scope.** `PERF-02` owns the **publication phase** `PERF-01` measured: the finalization transaction
that writes a batch's stored rows, taken apart into its internal split - document assembly, the
upsert itself and index maintenance. The stage contract around that transaction, the marker written
before it and the atomicity of the single commit are owned by
[Processing API - Managed batch stage and timing](../03-processing/processing-api.md#managed-batch-stage-and-timing)
and are not redefined here. It inherits `PERF-01`'s environment rule verbatim from
[that milestone](#perf-01): one recorded execution policy, resource limits and comparison rule
govern every before/after, and a re-pin records why it moved. Nothing here redefines what a published
row means - the row set, its completeness and its additive semantics are product contracts owned
outside this track.

### PERF-03

Architecture & Production Readiness qualifies the shared Managed platform and every registered template after the
cutover. The scope and evidence obligations are in [OBJ-032](../../.ai/objectives.yaml); the registry owns its
acceptance claims and state. [Plan 111](../../.ai/plans/111-architecture-production-readiness.md) describes the
coordinated audit, matched capacity campaign, evidence-selected corrections and independent qualification.
The existing TRR-02 completeness and capacity obligations remain in their owning objectives and task 362.

### PERF-04

Continuous Architecture & Performance Assurance establishes persistent architecture, code quality, performance
regression, capacity and operational controls. The scope and criteria are in [OBJ-033](../../.ai/objectives.yaml);
the registry owns acceptance and state. [Plan 112](../../.ai/plans/112-continuous-architecture-performance-assurance.md)
coordinates delivery using the qualified PERF-03 reference and the existing shared template and interaction standards.
