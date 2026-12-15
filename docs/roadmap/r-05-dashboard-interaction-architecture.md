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

Carries the milestone that closes the gap between the approved interaction standard and today's
behaviour. This page carries no state and restates no condition:

- [`roadmap.yaml`](../../.ai/roadmap.yaml) — the `DAI-01` row: status, owner, `review_by` and every
  `accepts_when` condition.
- [The generated roadmap](../ROADMAP.md) — the milestone's open tasks and its dependency edges.

### Plan

The registry names the plan pointer
`.ai/plans/96-dashboard-interaction-and-render-isolation.md`. The plan carries the
dispatch order and dependency edges, the rulings it is bound by and the exit
criteria this milestone is accepted against; the task queue is the only record of
the task state, joined through `roadmap_milestone`.

## DAI-02

See the [milestone registry](../../.ai/roadmap.yaml) for shared dashboard presentation
and upload feedback. The [generated roadmap](../ROADMAP.md) shows the task order.
