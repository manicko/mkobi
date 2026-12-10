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
that proves them, and the pointers to the documents that own the behaviour.

The rulings are the rows `TRR-R1` to `TRR-R6` of [the decision register](../00-overview/decision-register.md).
The measurements, the rejected alternatives and the consequences are [ADR-008](../90-adr/adr-008-theiss-row-reduction-grain-and-collapse.md);
[ADR-006](../90-adr/adr-006-graph-identity-and-shared-host-graphs.md) owns the shared-graph identity
and [ADR-007](../90-adr/adr-007-mergeable-generic-aggregate-states.md) the generic mergeable state.

What the shipped product does is owned by the domain documents and is not restated here:
[processing API](../03-processing/processing-api.md), [data flow](../00-overview/data-flow.md),
[processing schema](../09-database/schema-processing.md), [database enums](../09-database/enums.md)
and the [managed package-query API](../02-dashboards/dashboards-managed-query-api.md).

## TRR-01

| ID | Milestone | Status | Owner | Accepts when | Evidence | Reviewed |
| --- | --- | --- | --- | --- | --- | --- |
| TRR-01 | Theiss row reduction and additive APPEND | in-progress | tech-lead | 8 conditions, listed below | [Plan 91 - exit criteria](../../.ai/plans/91-theiss-row-reduction-and-additive-append.md#5-exit-criteria-for-the-batch) | 2026-12-24 |

**Accepts when** all of the following hold:

- The retained-grain specification, the decision register and every contract, operator, schema,
  index, data-flow, frontend and reference document state APPEND adds and RESET + LOAD replaces,
  with three overlap levels and no channel-completeness rule.
- The shipped Theiss definition stores no `source_channel` and publishes one base graph for G01-G04
  after its apply, with no additional re-upload for the collapse and every chart returning the same
  values as before at the documented tolerance.
- Managed APPEND merges additively with per-component proof; legacy and generic APPEND still replace
  and a test pins the asymmetry.
- Overlap detection is set-based at the segment-graph grain, its plan is recorded, and its wall-clock
  meets the pre-registered bound or the batch reports that it does not.
- Level 3 stops in `AWAITING_CONFIRMATION`, requires the digest, and re-confirms when the revision
  moved; a stale digest returns the refreshed report as `problem+json`; Level 2 auto-proceed exists
  only after the merge.
- Idempotency, atomicity, freshness and reset/overwrite are proved by tests, not asserted in prose.
- `test-all`, `check`, `migration-check`, `config-check --offline`, `api-inventory -Check` and the
  frontend build are clean at the pinned revision.
- The APPEND path is verified end to end: every level loads, duplication never permanently blocks,
  `Append anyway` completes an additive load, and the appended totals equal a single full load.

### Plan

[Plan 91 - Theiss row reduction and additive APPEND](../../.ai/plans/91-theiss-row-reduction-and-additive-append.md)
carries the dispatch order and dependency edges, the rulings it is bound by, the batch artefact
register and the exit criteria this milestone is accepted against. It decomposes into nineteen
tasks; the task queue is the only record of their state, joined through `roadmap_milestone`.

### Evidence

The repository gates were clean at the delivery revision:

- `.\Makefile.ps1 test-all` - 4877 passed, 0 failed.
- `.\Makefile.ps1 check`.
- `.\Makefile.ps1 migration-check`.
- `.\Makefile.ps1 config-check --offline` and `.\Makefile.ps1 config-check --contracts`.
- `.\Makefile.ps1 api-inventory -Check`.
- `npm --prefix frontend run check` and `npm --prefix frontend run build`.

Live environment evidence - the reset and re-import of the development dashboard, the reduced graph
set with its chart parity, and the end-to-end APPEND walk across the three overlap levels - is
retained with the batch under `.ai/tmp/theiss-row-reduction/` and is deleted with it. This page
therefore names the shape of that evidence and defers the artefact register to
[Plan 91 §4](../../.ai/plans/91-theiss-row-reduction-and-additive-append.md#4-evidence-the-batch-must-produce)
rather than linking captures that do not outlive the milestone.

### Status

The status above mirrors `.ai/roadmap.yaml`, which wins on any disagreement. Registration is not
acceptance: acceptance needs the consolidated validation report, the row in
[the 2026 archive](archive/2026.md) and the purge of the batch's artefacts, and remains the
maintainer's gate.
