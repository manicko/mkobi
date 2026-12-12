---
id: roadmap-execution-batch
domain: overview
tags:
  - roadmap
  - execution-batch
  - planning
  - acceptance
  - objectives
related:
  - roadmap
  - development-process
  - decision-register
---

# Execution batches for coordinated decision cycles (EB)

## Purpose

The EB track carries the architecture that makes a decision cycle one coordinated execution and one
integrated acceptance unit, implemented inside the existing task schema rather than as a new entity,
registry or lifecycle status. It owns the planning model, the tooling, the documentation and the live
migration that together let a batch be authored, dispatched, resumed and accepted from durable state.

This page is navigation only. It owns no state and restates no condition: milestone identity, status,
owner, review date and acceptance conditions are read from [`.ai/roadmap.yaml`](../../.ai/roadmap.yaml);
objective statements and criteria from [`.ai/objectives.yaml`](../../.ai/objectives.yaml); task state
from `.ai/tasks/`; the dispatch order and acceptance design from the milestone plan; and the human view
is generated into [ROADMAP.md](../ROADMAP.md).

## EB-01

An execution batch is a coordinated execution **and acceptance** boundary inside the existing task
schema, not a new objective, registry or lifecycle status. The binding decision, its rejected
alternatives and its consequences are owned by ruling
[`EB-1`](../00-overview/decision-register.md#process-and-toolchain) in
[the decision register](../00-overview/decision-register.md) and are not restated here.

The contract itself — what a batch is, who may write each fact, what acceptance requires and what
retention keeps — is stated in
[the development process § Execution batches](../00-overview/development-process.md#execution-batches).
This page navigates to it and never becomes a second home for it.

The authoritative records are read at their source:

- [`.ai/roadmap.yaml`](../../.ai/roadmap.yaml) — the `EB-01` row: identity, state, owner, review date
  and acceptance conditions.
- [`.ai/plans/98-execution-batch.md`](../../.ai/plans/98-execution-batch.md) — the plan: scope,
  decisions, dispatch order, the claims and their proving tasks, and the task graph.
- [`.ai/objectives.yaml`](../../.ai/objectives.yaml) — `OBJ-014`, its scope and criteria.
- [The generated roadmap](../ROADMAP.md) — the batch hierarchy and the internal batch graph derived
  from that state.

## Navigation

- [Roadmap entry point](../ROADMAP.md) — the generated view for every current milestone.
- [Development process](../00-overview/development-process.md) — artifacts, lifecycle, retention and
  the checks contract.
- [Decision register](../00-overview/decision-register.md) — the rulings this track is bound by,
  including `EB-1`.
