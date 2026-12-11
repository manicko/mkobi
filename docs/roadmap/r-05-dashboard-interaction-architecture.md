---
id: roadmap-dashboard-interaction-architecture
domain: overview
tags:
  - roadmap
  - dashboards
  - interaction
  - render-isolation
  - performance
related:
  - roadmap
  - decision-register
  - frontend-architecture
  - dashboards-managed-query-api
---

# Dashboard interaction architecture and filter performance (DAI)

## Purpose

The DAI track carries the platform-wide standard for dashboard interaction: the
split between a draft filter selection and the applied selection, the render
isolation that keeps a draft edit out of the chart pipeline, the option-dependency
contract that decides what an edit revalidates, the evidence rule that decides when
Apply is available, and the computation boundary of an options-only read.

The rulings are [`DIA-1`](../00-overview/decision-register.md#dashboard-interaction-and-rendering),
[`DIA-2`](../00-overview/decision-register.md#dashboard-interaction-and-rendering),
[`DIA-3`](../00-overview/decision-register.md#dashboard-interaction-and-rendering) and
[`DIA-4`](../00-overview/decision-register.md#dashboard-interaction-and-rendering) in
[the decision register](../00-overview/decision-register.md), under
[Dashboard interaction and rendering](../00-overview/decision-register.md#dashboard-interaction-and-rendering).

What the standard requires is owned by two documents and is not restated here:
[Frontend Architecture → Dashboard interaction standard](../07-frontend/architecture.md#dashboard-interaction-standard-normative)
for the client-side boundary, render isolation and Apply evidence, and
[Managed Dashboard Query API → Interaction and computation contract](../02-dashboards/dashboards-managed-query-api.md#interaction-and-computation-contract)
for the options-only computation boundary, the explicit uncomputed coverage state
and the `context_slots` declaration. Each of those sections separates the approved
requirement from today's behaviour; this page tracks the milestone that closes the
gap.

## DAI-01

| ID | Milestone | Status | Owner | Accepts when | Evidence | Reviewed |
| --- | --- | --- | --- | --- | --- | --- |
| DAI-01 | Dashboard interaction architecture and filter performance | planned | tech-lead | 8 conditions, listed below | Plan 96 — `.ai/plans/96-dashboard-interaction-and-render-isolation.md` | 2027-01-15 |

**Accepts when** all of the following hold:

- A draft filter edit dispatches no chart data read, reconstructs no chart figure
  and produces no Plotly render while the applied selection and every legitimate
  chart input are unchanged; a local control responds within 100 ms and no
  draft-attributable main-thread long task exceeds 150 ms.
- Options-only reads perform no chart calculation and no full-relation coverage
  calculation; observed bounds are served from index-supportable predicates, and an
  uncomputed coverage value is explicitly distinguishable from a computed one and
  never reported as zero.
- Filter dependencies are declared by the backend on the option control contract
  and consumed by the client without inferring semantics locally; an edit
  revalidates only the controls whose declared context changed, and established
  validity evidence is reused while its authoritative context and data generation
  are unchanged.
- Apply availability follows established selection validity rather than the
  existence of a pending request: an invalid or not-yet-established potentially
  affected selection still blocks Apply, while a pending revalidation of an
  unaffected control does not.
- Generation fencing, complete-relation validity and applied-only chart reads are
  preserved, and a stale or out-of-order response can never overwrite newer filter
  state or validity evidence.
- The rules are normative in the decision register, the frontend architecture, the
  managed query contract and the dashboard template guidance, each distinguishing
  approved requirement, current behaviour, known gap and planned remediation.
- Automated regression protection fails when a later change reintroduces a
  draft-driven chart read, a draft-driven chart render, a whole-store option
  invalidation or a pending-request Apply block, on every dashboard template rather
  than on Theiss alone.
- Integrated verification on the documented harness and representative datasets
  reports before/after evidence for every criterion and evaluates the 200 ms p95
  options-only latency target reproducibly.

### Plan

The registry names the plan pointer
`.ai/plans/96-dashboard-interaction-and-render-isolation.md`. The plan carries the
dispatch order and dependency edges, the rulings it is bound by and the exit
criteria this milestone is accepted against; the task queue is the only record of
the task state, joined through `roadmap_milestone`.

### Status

The status above mirrors `.ai/roadmap.yaml`, which wins on any disagreement.
Registration is not acceptance: acceptance needs one consolidated validation report
proving each condition at a pinned revision, the row in
[the 2026 archive](archive/2026.md), and the purge of the batch's artefacts, and
remains the maintainer's gate.
