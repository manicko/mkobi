---
id: roadmap-planning-workflow
domain: overview
tags:
  - roadmap
  - planning
  - workflow
  - objectives
  - acceptance
related:
  - roadmap
  - development-process
  - doc-maintenance-rules
---

# Outcome-driven planning workflow (PWF)

## Purpose

The PWF track carries the change that makes planning, dispatch and acceptance answerable from the
repository's own state: an objective that exists before discovery and keeps its own evidence, one
typed canonical record per fact, one shared readiness and integrity engine, one composable planning
procedure, documentation drift that blocks acceptance, a generated living roadmap, evidence-gated
acceptance and a guarded retention apply.

This page is navigation only. It owns no state, no claim and no mapping:

- milestone identity, `status`, owner, `review_by` and the accepted claim text are owned by
  [`.ai/roadmap.yaml`](../../.ai/roadmap.yaml) and are read there, never restated here;
- objective statements, criteria and disposition are owned by `.ai/objectives.yaml`;
- task state is owned by `.ai/tasks/` and joined through `roadmap_milestone`;
- the claim-to-task mapping, the requirement and scenario mappings, the dispatch order and the
  acceptance conditions live in the milestone plan and nowhere else;
- the human view, including the hierarchy and the dependency graphs, is **generated** into
  [ROADMAP.md](../ROADMAP.md).

A page that repeated any of those facts would be a second copy that can drift, which is the defect
this milestone removes.

## PWF-01

`PWF-01` — Outcome-driven planning workflow. Owner `tech-lead`. It is accepted: its plan, done
records, validation and lane reports, and scratch were purged at the pinned pre-deletion revision
`4fe87ce4`, and the archive row at [`docs/roadmap/archive/2026.md`](archive/2026.md) plus the
dependency receipts keep every retired id and the pre-deletion revision resolvable. The durable facts
are read where they are owned:

- [`.ai/roadmap.yaml`](../../.ai/roadmap.yaml) — the `PWF-01` row: status, owner, claims and review date.
- [`.ai/objectives.yaml`](../../.ai/objectives.yaml) — `OBJ-001` and its criteria, including the approved C8 amendment.

### How this milestone was accepted

It was not accepted by delivery. Acceptance required one independent report proving each claim at a
pinned revision (task 396) and the maintainer's signature. The transition, the archive row and the
artifact purge are fixed by
[the development process](../00-overview/development-process.md#milestone-lifecycle) and
[retention rules](../00-overview/development-process.md#retention-and-hygiene); this page does not
restate them.

Two limits are matters of public record and are stated where they are owned, not here: no offline
Mermaid renderer exists in this repository, and no hosted scheduler is verified. The hosted-CI
obligation is carried by task `435` under `MNT-02` and named in the archive row; the rest was recorded
in the acceptance report and the plan before they were purged.

### Generated views

`docs/ROADMAP.md` is regenerated, never hand-edited:

```text
uv run --no-sync python .ai/tools/roadmap.py render
uv run --no-sync python .ai/tools/roadmap.py check
```

`render` rewrites every generated region from the registry, the objective ledger and the task queue;
`check` fails when a region is stale or hand-edited.

## AMD-01

`AMD-01` — Requirement amendment semantics. The milestone owns how an accepted requirement may change
without losing what was admitted: an objective criterion keeps its admitted text and stable id, an
authorised replacement is recorded append-only as an amendment rather than an edit, the effective
criterion is derived from its approved amendment history, and evidence collected against a superseded
revision is revalidated instead of carried over. The facts are read where they are owned:

- [`.ai/roadmap.yaml`](../../.ai/roadmap.yaml) — the `AMD-01` row: identity, status, claims, plan and review date.
- [`.ai/objectives.yaml`](../../.ai/objectives.yaml) — `OBJ-015` and its criteria.

`AMD-01` is accepted: its plan, research, done records and validation report are purged, and the archive row at `docs/roadmap/archive/2026.md` plus the dependency receipts keep every retired id and the pre-deletion revision resolvable.

The contract those mechanisms implement — the amendment, the effective text and the binding of evidence to it — is stated once in the process document, under [Criterion amendments](../00-overview/development-process.md#criterion-amendments) and [Validation and rework](../00-overview/development-process.md#validation-and-rework).

## RTN-01

`RTN-01` — Acceptance retention scope ownership. The milestone owns one question about the deletion pass
that ends a milestone: what makes a research record **the milestone's** artifact rather than another
owner's evidence a plan happens to mention. The answer is ownership, stated once in the process
document and implemented once in the scope construction, with the preflight left as the backstop that
refuses any deletion set which would still take another owner's evidence. The facts are read where they
are owned:

- [`.ai/roadmap.yaml`](../../.ai/roadmap.yaml) — the `RTN-01` row: identity, status, claims, plan and review date.
- [`.ai/objectives.yaml`](../../.ai/objectives.yaml) — `OBJ-016` and its criteria.

The defect it repairs was found at the acceptance gate of the previous milestone, not by an audit: the
`AMD-01` dry run refused a deletion set that named a research record `EB-01` owns. That trace and the
reason this is a maintenance objective rather than a reopened `OBJ-015` are recorded in the plan, not
here.

`RTN-01` is accepted: its plan, done record and verification report are purged, and the archive row at `docs/roadmap/archive/2026.md` plus the dependency receipts keep the retired id and the pre-deletion revision resolvable. The `_add_mentioned` deferral is satisfied by `RTN-02`/`431` and recorded in the retained `OBJ-018`.

## AMC-01

`AMC-01` - Amendment authority completeness. The milestone owns one question about the amendment
mechanism the planning workflow adopted: whether the change class an amendment belongs to is a recorded
fact or a value each consumer supplies. The authority policy declares four classes and one matrix for
them, and until the recorded class exists only the unchanged-scope class can be asked - so a change that
removes an obligation can be approved as a clarification. The milestone makes the class recorded, makes
the loader, the `amend` CLI and the acceptance gate read it, and proves the negative case. The facts are
read where they are owned:

- [`.ai/roadmap.yaml`](../../.ai/roadmap.yaml) - the `AMC-01` row: identity, status, claims, plan and review date.
- [`.ai/objectives.yaml`](../../.ai/objectives.yaml) - `OBJ-017` and its criteria.

The gap it closes is a bounded one the maintainer accepted at the previous acceptance, not a defect an
audit found: the ruling, the interim consequence and the one-task authorisation live in the decision
register and are read there, not restated here.

`AMC-01` is accepted: its plan, its done records (`428`, `440`) and the audit it carried are purged, and the archive row at `docs/roadmap/archive/2026.md` plus the dependency receipts keep every retired id and the pre-deletion revision `6679183e` resolvable. Its outcome is recorded once in `OBJ-017`, and the ruling it rests on is superseded by the appended `AM-2-v2` row.

## RTN-02

`RTN-02` - Acceptance report ownership. The milestone owns the sibling question to `RTN-01` about the
deletion pass: what makes a validation, lane or audit report **the milestone's** artifact rather than
another milestone's evidence whose text happens to name it. The answer is ownership again - a report is
named for a milestone, or claimed by exactly one - stated once in the process document and implemented
once in the scope construction, with the preflight left as the backstop. The facts are read where they
are owned:

- [`.ai/roadmap.yaml`](../../.ai/roadmap.yaml) - the `RTN-02` row: identity, status, claims, plan and review date.
- [`.ai/objectives.yaml`](../../.ai/objectives.yaml) - `OBJ-018` and its criteria.

The class was deferred by the retention work that repaired the research half, with an owner and a
re-entry condition. The milestone is that re-entry, taken earlier than the deferral's named triggers
because the two acceptances it endangers come first and because the trigger itself lived only in
artifacts those acceptances would delete. The measured evidence and the reason this is a second
milestone rather than a reopened `OBJ-016` are recorded in `OBJ-018`'s scope, sources and result, not
restated here.

`RTN-02` is accepted: its plan, its done records (`431`, `442`) and the verification report it was named for are purged, and the archive row at `docs/roadmap/archive/2026.md` plus the dependency receipts keep every retired id and the pre-deletion revision `01e713a8` resolvable. Its outcome is recorded once in `OBJ-018`.

## Navigation

- [Roadmap entry point](../ROADMAP.md) — the generated view for every current milestone.
- [Development process](../00-overview/development-process.md) — artifacts, lifecycle, retention and
  the checks contract.
- [Documentation rules](../00-overview/doc-maintenance-rules.md) — the documentation inventory,
  ownership and review cadence.
- [Decision register](../00-overview/decision-register.md) — the rulings this workflow is bound by.
- [Accepted milestones](archive/2026.md) — the archive row and the dependency receipts of every
  accepted milestone.
