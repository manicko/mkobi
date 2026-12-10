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
  index, data-flow, frontend and reference document state **one upload operation, APPEND** with
  three overlap levels: Level 2 — dates overlap, no matching key — publishes with an
  informational notice and no confirmation; Level 3 — at least one aggregated key matches at the
  segment-graph level — warns of possible double counting with exactly **Append anyway** or
  **Cancel**. The level is decided by keys, metric values are diagnostics only, and no correction
  or rewrite is classified or routed; `Reset data` is a separate operation. (Amended by
  maintainer ruling, 2026-12-10.)
- The shipped Theiss definition stores no `source_channel` and publishes one base graph for G01-G04
  after its apply, with no additional re-upload for the collapse and every chart returning the same
  values as before at the documented tolerance.
- Managed APPEND merges additively with per-component proof; legacy and generic APPEND still replace
  and a test pins the asymmetry.
- Overlap detection is set-based on the segment-graph key — the most detailed suitable aggregation
  level; the base graph and G11 are coarser and serve the date step — its plan is recorded, and its
  wall-clock meets the pre-registered bound or the batch reports that it does not.
- Level 3 (`key_overlap`, at least one aggregated key matches) stops in `AWAITING_CONFIRMATION`,
  requires the digest echo, and re-confirms when the revision moved and a key still matches
  (the product-wide refinement recorded in `TRR-R8`); a stale digest returns the
  refreshed report as `problem+json`; Level 2 (`date_overlap`) publishes with an informational
  notice and needs no confirmation.
- Idempotency, atomicity, freshness and reset/overwrite are proved by tests, not asserted in prose.
- `test-all`, `check`, `migration-check`, `config-check --offline`, `api-inventory -Check` and the
  frontend build are clean at the pinned revision.
- The APPEND path is verified end to end: every level publishes, a Level 3 match never permanently
  blocks, `Append anyway` completes an additive load, `Cancel` writes no row, and the appended
  totals equal a single full load.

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
set with its chart parity, and the end-to-end APPEND walk across Levels 1-3 (no overlap, date
overlap, key match) - is
retained with the batch under `.ai/tmp/theiss-row-reduction/` and is deleted with it. This page
therefore names the shape of that evidence and defers the artefact register to
[Plan 91 §4](../../.ai/plans/91-theiss-row-reduction-and-additive-append.md#4-evidence-the-batch-must-produce)
rather than linking captures that do not outlive the milestone.

### Status

The status above mirrors `.ai/roadmap.yaml`, which wins on any disagreement. Registration is not
acceptance: acceptance needs the consolidated validation report, the row in
[the 2026 archive](archive/2026.md) and the purge of the batch's artefacts, and remains the
maintainer's gate.

## TRR-02

| ID | Milestone | Status | Owner | Accepts when | Evidence | Reviewed |
| --- | --- | --- | --- | --- | --- | --- |
| TRR-02 | Theiss dashboard follow-ups | in-progress | tech-lead | 5 conditions, listed below | [Plan 92 - exit criteria](../../.ai/plans/92-theiss-dashboard-followups-acceptance.md#5-exit-criteria) | 2026-12-24 |

**Accepts when** all of the following hold:

- The Theiss read and filter path is verified on a populated fixture: request counts per interaction,
  multi-select controls, saved and empty audience states, and a matched timing campaign, with every blocked
  scenario reported rather than assumed.
- Neighboring chart series are distinguishable on the rendered and exported surfaces, with deterministic
  styles for identical ordered data.
- A profile-year switch applies immediately inside the last applied main filter scope, leaves unrelated draft
  edits on Apply, and V2 G11 follows the selected `profile_year` intersected with the applied date interval.
- The weekly axis labels the start date of each week at the accepted density and geometry, with exact ISO
  alignment across the long and the short range.
- The verified aggregate path changes no chart value at the documented tolerance and its measured cost is
  recorded, or the gate reports that it does not.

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
collapsed graphs, the managed additive APPEND and the generic mergeable state proposed by
[ADR-007](../90-adr/adr-007-mergeable-generic-aggregate-states.md) belong to `TRR-01`.

### Status

The status above mirrors `.ai/roadmap.yaml`, which wins on any disagreement. Registration is not acceptance:
acceptance needs one consolidated validation report proving each condition at a pinned revision, the row in
[the 2026 archive](archive/2026.md) and the purge of the batch's artefacts, and remains the maintainer's gate.
