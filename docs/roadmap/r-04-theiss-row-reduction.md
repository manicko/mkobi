---
id: roadmap-theiss-row-reduction
domain: overview
tags:
  - roadmap
  - theiss
  - row-reduction
  - append
related:
  - roadmap
  - roadmap-pa-ingestion
  - decision-register
  - adr-006-graph-identity-and-shared-host-graphs
  - adr-007-mergeable-generic-aggregate-states
  - adr-008-theiss-row-reduction-grain-and-collapse
---

# Theiss row reduction and additive APPEND (TRR)

## Purpose

The TRR track carries the reduction of the Theiss dashboard's stored aggregate grain and the
additive APPEND contract for managed dashboards: the rulings that made each change, the milestone
that proves them, and the pointers to the documents that own the behaviour. `TRR-02` carries the
dashboard follow-ups the reduction did not cover: the independent verification of the presentation,
read-scope and aggregate-parity fixes reported against the Theiss dashboard, plus the follow-up
rework, ingestion observability and performance investigation triggered by the December 10 report.

The rulings are the `TRR` rows of [the decision register](../00-overview/decision-register.md).
The measurements, the rejected alternatives and the consequences are [ADR-008](../90-adr/adr-008-theiss-row-reduction-grain-and-collapse.md);
[ADR-006](../90-adr/adr-006-graph-identity-and-shared-host-graphs.md) owns the shared-graph identity
and [ADR-007](../90-adr/adr-007-mergeable-generic-aggregate-states.md) owns the APPEND policy. [ADR-009](../90-adr/adr-009-dashboard-template-package.md) owns the direct Managed-only cutover.

What the shipped product does is owned by the domain documents and is not restated here:
[processing API](../03-processing/processing-api.md), [data flow](../00-overview/data-flow.md),
[processing schema](../09-database/schema-processing.md), [database enums](../09-database/enums.md)
and the [managed package-query API](../02-dashboards/dashboards-managed-query-api.md).

## TRR-01

Carries the reduction of the Theiss stored-grain and the additive APPEND contract for managed
dashboards, including period bounds, template-specific identity checks and reset. This page carries no
state and restates no condition:

- [`roadmap.yaml`](../../.ai/roadmap.yaml) — the `TRR-01` row: status, owner, `review_by` and every
  `accepts_when` condition.
- [The generated roadmap](../ROADMAP.md) — the milestone's open tasks and its dependency edges.
- [The 2026 archive](archive/2026.md) — the row that records acceptance, once it happens.

What the shipped product does is owned by the domain documents: [processing API](../03-processing/processing-api.md)
carries the pipeline and the APPEND contract, [processing schema](../09-database/schema-processing.md)
the stored grain, and the [managed package-query API](../02-dashboards/dashboards-managed-query-api.md)
the batch surface.

### Plan

[Plan 91 - Theiss row reduction and additive APPEND](../../.ai/plans/91-theiss-row-reduction-and-additive-append.md)
carries the dispatch order and dependency edges, the rulings it is bound by, the batch artefact
register and the exit criteria this milestone is accepted against. It decomposes into nineteen
tasks; the task queue is the only record of their state, joined through `roadmap_milestone`.

## MD-01

The Product Owner approved direct Managed-only creation on 2026-12-17. Every dashboard must be bound to a validated registered template. The disposable development dashboard is replaced by a minimal managed Demo with seeded synthetic data. Theiss is the reference package and uses date-only APPEND.

The release sequence is contract and registry, scaffold and package fixtures, enforced creation and Generic retirement, then integrated CI acceptance. Tasks 365, 451 and 452 are independent audits. [ADR-009](../90-adr/adr-009-dashboard-template-package.md), [delivery plan](../../.ai/plans/109-managed-dashboard-template-cutover.md).

## TRR-02

Carries the follow-ups the reduction did not cover: the independent verification of the presentation,
read-scope and aggregate-parity fixes reported against the Theiss dashboard, plus the follow-up
rework, ingestion observability and performance investigation.

- [`roadmap.yaml`](../../.ai/roadmap.yaml) — the `TRR-02` row: status, owner, `review_by` and every
  `accepts_when` condition.
- [The generated roadmap](../ROADMAP.md) — the milestone's open tasks and their dependency edges.

### Plan

[Plan 92 - Theiss dashboard follow-ups: acceptance batch](../../.ai/plans/92-theiss-dashboard-followups-acceptance.md)
carries the original gates, their delivered prerequisites, the shared-stack serialization constraint and
the exit criteria this milestone is accepted against.
[Plan 93 - Theiss dashboard rework and ingestion observability](../../.ai/plans/93-theiss-dashboard-rework-and-ingestion-observability.md)
covers the December 10 findings and expanded gates. The task queue owns milestone membership through
`roadmap_milestone`.

### Scope

Codex independently verifies the delivered behavior. A failing gate returns the applicable work to its owner for
rework. DeepSeek owns the research and implementation in the addendum. The stored-grain reduction, the
collapsed graphs and the managed additive APPEND belong to `TRR-01`. The Product Owner
rejected the generic merge proposal underlying task 338. Task 338 is cancelled. [ADR-007](../90-adr/adr-007-mergeable-generic-aggregate-states.md) and [ADR-009](../90-adr/adr-009-dashboard-template-package.md) record the approved scope.
