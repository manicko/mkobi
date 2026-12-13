---
id: roadmap-maintenance
domain: overview
tags:
  - roadmap
  - maintenance
  - gates
  - acceptance
related:
  - roadmap
  - development-process
  - testing
---

# Mandatory gate closure (MNT)

## Purpose

The MNT track carries work that restores a mandatory check the repository already requires and that is
red for reasons nobody owns. It is maintenance by construction: no capability is added, no product
intent changes, and the outcome is the gate's own output at a pinned revision.

This page is navigation only. It owns no state and restates no condition: milestone identity, status,
owner, review date and acceptance conditions are read from [`.ai/roadmap.yaml`](../../.ai/roadmap.yaml);
objective statements and criteria from [`.ai/objectives.yaml`](../../.ai/objectives.yaml); task state
from `.ai/tasks/`; the dispatch order and the evidence design from the milestone plan; and the human
view is generated into [ROADMAP.md](../ROADMAP.md).

## MNT-01

A branch does not close while a mandatory check fails, whether the failure predates the branch's work or
not. `MNT-01` carries the two gates that were measured red at `8e8727ae` and were owned by no milestone:
the full `test-all` suite and the `config-check --contracts` lane.

The rule those gates serve is stated once in
[the development process § Gates](../00-overview/development-process.md#gates): a gate is never reported
as passed by omission, and an acceptance is refused while a mandatory condition is unproven. The gates
themselves are named in [the command reference](../../.ai/context/commands.md).

The authoritative records are read at their source:

- [`.ai/roadmap.yaml`](../../.ai/roadmap.yaml) — the `MNT-01` row: identity, state, owner, review date
  and acceptance conditions.
- [`.ai/plans/103-mandatory-gate-closure.md`](../../.ai/plans/103-mandatory-gate-closure.md) — the plan:
  the measured findings, the home decision, the two tasks, their evidence and the execution order.
- [`.ai/objectives.yaml`](../../.ai/objectives.yaml) — `OBJ-019`, its scope and criteria.
- [The generated roadmap](../ROADMAP.md) — the milestone hierarchy, the open tasks and their dependency
  edges.

## Navigation

- [Roadmap entry point](../ROADMAP.md) — the generated view for every current milestone.
- [Development process](../00-overview/development-process.md) — artifacts, lifecycle, retention and the
  checks contract.
- [Backend testing](../06-backend/testing.md) — the per-run test database and staging-root model the
  suite relies on.
