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

## MNT-02

Hosted CI is a gate on the integrated revision, and it is not the local gate. `MNT-02` carries the
obligation that remains after local acceptance: the first hosted CI run at the integrated `feat/react`
revision, with its run id, trigger time, revision and verdict recorded. It stays open until that run
exists; a workflow file, a local lane or an earlier revision is not the evidence.

The rule is the same one `MNT-01` serves, stated once in
[the development process § Gates](../00-overview/development-process.md#gates). The authoritative records
are read at their source:

- [`.ai/roadmap.yaml`](../../.ai/roadmap.yaml) — the `MNT-02` row.
- [`.ai/plans/104-hosted-ci-verification-on-the-integrated-branch.md`](../../.ai/plans/104-hosted-ci-verification-on-the-integrated-branch.md)
  — the plan: the F61 re-entry, the home decision and the verification task.
- [`.ai/objectives.yaml`](../../.ai/objectives.yaml) — `OBJ-020`, its scope, criteria and continuation.
- [The generated roadmap](../ROADMAP.md) — the milestone hierarchy and the blocked task.

## MNT-03

The planning transitions and the acceptance purge honour the rules the repository already states. `MNT-03`
carries the four mechanisms that were red at PWF-01's acceptance attempt `6c308a0d`: the evidence writer
cannot bind a criterion fingerprint, an achieved objective cannot be reopened, the purge refuses an
artifact a live consumer cites instead of retaining it, and an owned render directory is only half-purged.

The rules are already normative and are linked, not restated: evidence binds to the effective criterion
through `criterion_fingerprint` in [Validation and rework](../00-overview/development-process.md#validation-and-rework);
an achieved objective is reopened and the affected criterion revalidated in
[Objective lifecycle](../00-overview/development-process.md#objective-lifecycle) and
[Criterion amendments](../00-overview/development-process.md#criterion-amendments); and a milestone
artifact is deleted at acceptance, with the live-consumer exception and the owned-directory rule, in
[Retention and hygiene](../00-overview/development-process.md#retention-and-hygiene).

The authoritative records are read at their source:

- [`.ai/roadmap.yaml`](../../.ai/roadmap.yaml) — the `MNT-03` row: identity, state, owner, review date and
  acceptance conditions.
- [`.ai/objectives.yaml`](../../.ai/objectives.yaml) — `OBJ-021` and `OBJ-022`, their scope and criteria.

`MNT-03` is accepted: its plan, its done records (`437`, `438`, `439`) and the audit `441` that disposed the eight mechanism findings are purged, and the archive row at `docs/roadmap/archive/2026.md` plus the dependency receipts keep every retired id and the pre-deletion revision `e54f5ecb` resolvable. Its outcome is recorded once in `OBJ-021` and in the `OBJ-022` repair measured at `4fe87ce4`, where the receipts' retired-id rule was made to agree with the live-cited retention rule.

## Navigation


- [Roadmap entry point](../ROADMAP.md) — the generated view for every current milestone.
- [Development process](../00-overview/development-process.md) — artifacts, lifecycle, retention and the
  checks contract.
- [Backend testing](../06-backend/testing.md) — the per-run test database and staging-root model the
  suite relies on.
