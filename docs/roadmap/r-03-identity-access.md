---
id: roadmap-identity-access
domain: overview
tags:
  - roadmap
  - identity
  - access
  - security
related:
  - roadmap
  - roadmap-pa-ingestion
  - roadmap-m03-release
---

# Identity and access remediation (IA)

## Purpose

The identity-and-access track converts four already validated remediation plans — database concurrency, authentication, authorization and the security baseline — into a block-ordered execution sequence, and carries the one milestone that sequence serves. The block order, the per-block scope and the deferred items are in [Plan 86](../../.ai/plans/86-identity-access-remediation-execution.md).

## IA-01

Carries the one milestone the sequence serves — database concurrency, authentication, authorization
and the security baseline. This page carries no state and restates no condition:

- [`roadmap.yaml`](../../.ai/roadmap.yaml) — the `IA-01` row: status, owner, `review_by` and every
  `accepts_when` condition.
- [Plan 86](../../.ai/plans/86-identity-access-remediation-execution.md) — the block order, the
  per-block scope and the deferred items.
- [The generated roadmap](../ROADMAP.md) — the milestone's open tasks and its dependency edges.
- [The decision register](../00-overview/decision-register.md) — the rulings the remediation is bound
  by, including the security baseline.

The registry wins on any disagreement with this page, and task state lives in the task queue, never
here. A milestone's acceptance conditions exist only in its registry row and its plan, so a reader who
needs them reads one of those two and never a summary.
