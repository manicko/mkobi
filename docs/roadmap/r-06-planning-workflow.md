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

`PWF-01` — Outcome-driven planning workflow. Owner `tech-lead`. The authoritative record is the
registry row, which names the plan pointer `.ai/plans/97-outcome-driven-planning-workflow.md`, the
objective `OBJ-001`, the ten acceptance claims `C1`–`C10`, and `review_by`. Read them there:

- [`.ai/roadmap.yaml`](../../.ai/roadmap.yaml) — the `PWF-01` row: status, owner, claims, plan, review date.
- [`.ai/plans/97-outcome-driven-planning-workflow.md`](../../.ai/plans/97-outcome-driven-planning-workflow.md)
  — scope, decisions, compatibility policy, dispatch order, the ten claims with their proving tasks,
  the requirement and scenario mappings, the split rationale and the task graph.
- [`.ai/objectives.yaml`](../../.ai/objectives.yaml) — `OBJ-001` and its criteria.

### How this milestone is accepted

It is not accepted by delivery. Acceptance needs one independent report proving each claim at a pinned
revision — produced by task 396 at `.ai/tasks/validation/PWF-01-independent-acceptance.md` — and the
maintainer's signature. The transition, the archive row and the artifact purge are fixed by
[the development process](../00-overview/development-process.md#milestone-lifecycle) and
[retention rules](../00-overview/development-process.md#retention-and-hygiene); this page does not
restate them.

Two limits are matters of public record and are stated where they are owned, not here: no offline
Mermaid renderer exists in this repository, and no hosted scheduler is verified. Both are recorded in
the plan's risks and in the acceptance report.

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
- [`.ai/plans/99-requirement-amendments.md`](../../.ai/plans/99-requirement-amendments.md)
  — scope, non-goals, the fixed decisions, the compatibility policy, the dispatch order, the claims,
  the R08 repair input, the task graph and the documentation obligations.
- [`.ai/objectives.yaml`](../../.ai/objectives.yaml) — `OBJ-015` and its criteria.

The contract those mechanisms implement — the amendment, the effective text and the binding of evidence to it — is stated once in the process document, under [Criterion amendments](../00-overview/development-process.md#criterion-amendments) and [Validation and rework](../00-overview/development-process.md#validation-and-rework).

## RTN-01

`RTN-01` — Acceptance retention scope ownership. The milestone owns one question about the deletion pass
that ends a milestone: what makes a research record **the milestone's** artifact rather than another
owner's evidence a plan happens to mention. The answer is ownership, stated once in the process
document and implemented once in the scope construction, with the preflight left as the backstop that
refuses any deletion set which would still take another owner's evidence. The facts are read where they
are owned:

- [`.ai/roadmap.yaml`](../../.ai/roadmap.yaml) — the `RTN-01` row: identity, status, claims, plan and review date.
- [`.ai/plans/100-acceptance-retention-scope.md`](../../.ai/plans/100-acceptance-retention-scope.md)
  — the finding, the home decision, the ownership rule, the split rationale, the task, the documentation
  obligations and the proof commands.
- [`.ai/objectives.yaml`](../../.ai/objectives.yaml) — `OBJ-016` and its criteria.

The defect it repairs was found at the acceptance gate of the previous milestone, not by an audit: the
`AMD-01` dry run refused a deletion set that named a research record `EB-01` owns. That trace and the
reason this is a maintenance objective rather than a reopened `OBJ-015` are recorded in the plan, not
here.

## Navigation

- [Roadmap entry point](../ROADMAP.md) — the generated view for every current milestone.
- [Development process](../00-overview/development-process.md) — artifacts, lifecycle, retention and
  the checks contract.
- [Documentation rules](../00-overview/doc-maintenance-rules.md) — the documentation inventory,
  ownership and review cadence.
- [Decision register](../00-overview/decision-register.md) — the rulings this workflow is bound by.
- [Accepted milestones](archive/2026.md) — the archive row and the dependency receipts of every
  accepted milestone.
