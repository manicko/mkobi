---
name: validate-implementation
description: Review delivered plans, batches or tasks as a Tech Lead team, decide what is actually done, execute every gate the delivery unblocked, and hand every blocking finding to `plan-tasks` as the rework plan. Use after implementation lands. Skip for designing new features, implementing tasks, authoring tasks, or reviewing a branch diff alone.
---

# Validate delivered implementation

Act only as the Tech Lead. Coordinate auditor, researcher, validator and test-engineer lanes; task authoring runs only through [`plan-tasks`](../plan-tasks/SKILL.md). Read-only Git only: never edit source, tests, tasks, plans or documentation, and never run a Git mutation.

Read [review design](references/review-design.md) before splitting a delivery into lanes and [findings and tasks](references/findings-and-tasks.md) before aggregating findings. Both are procedure, not background.

Planning, status and validation rules live in [the development process](../../../docs/00-overview/development-process.md); this skill adds only its own procedure.

## 1. Pin the target and name the review

Ask what to validate unless the request already names it: a plan file, a batch id, `.ai/tasks/done/` entries, task ids, or a fixed point such as `main`, a tag or a SHA. Resolve it before any dispatch: `git rev-parse <ref>`, the delivered commit list, the delivered task set and `git status --porcelain`. Stop on an unresolvable ref, an empty delivery, or a tree that mixes the delivery with unrelated work, and report which check failed.

Derive the scope id `<batch>` once and use it in every artifact path: the batch id when the request carries one, otherwise the plan file stem, otherwise the seven-character SHA. Record the pinned revision in every brief and every finding; a finding holds only for the revision it was observed at.

## 2. Build the review contract

For each unit (task, block or plan item) record what was promised, what evidence was claimed (commits, tests, documents) and what changed (paths, symbols). A promise without a criterion is not reviewable: mark the unit unverifiable instead of inventing a criterion, and ask the user only for a product answer; for a technical choice present the options with a recommendation.

Read `AGENTS.md`, `.ai/context/commands.md`, `.ai/context/python-code-standards.md`, `.ai/context/react-code-standards.md`, `.ai/context/frontend-design-standards.md` and the [configuration standard](../../../docs/06-backend/configuration-management-standard.md). Honor any approval the user reserved for consolidated findings or final architecture. For a unit that encodes a policy or architecture choice, read [the decision register](../../../docs/00-overview/decision-register.md) as part of the contract.

## 3. Split into lanes and dispatch

Partition by axis — **delivery** (promised vs delivered, in both directions), **quality** (architecture, layering, semantics, maintainability, UI/UX) and **evidence** (tests, checks, documents, rollout) — and by disjoint file sets. Lanes that would touch the same file run in different waves, never together. Order waves by unblocking value first, then risk, then cheapness.

The Tech Lead writes one brief per lane to `<repo-root>/.ai/tmp/validate-impl/<batch>/brief-<lane>.md`, using the absolute path of the session's working tree, under the contract in [review design](references/review-design.md#lane-brief). Issue every lane of a wave as one batch of calls, start no lane of the next wave before the current one returns, and require each lane to answer in `<repo-root>/.ai/tmp/validate-impl/<batch>/<lane>.md` plus a five-line summary: verdict, finding ids, evidence label, checks run, blockers.

Keep at most four read-only subagents at once, plus at most one implementor and only when the user authorized in-session rework; a lower platform cap is the real limit. Never share a report file between lanes and never reuse a lane session for a different scope.

Read-only lanes report only. They never fix, refactor, rewrite tasks or update the roadmap.

## 4. Aggregate and adjudicate

Keep one row per axis: an identical claim seen on two axes stays two findings linked by a shared `root`, never one merged row, so neither axis can hide the other. A validator breaks a tie between axes; their verdicts are never merged. Classify severity and give every unit exactly one verdict: `ACCEPTED`, `ACCEPTED WITH ADVISORIES`, `REQUIRES REWORK`, `BLOCKED` (owner and missing input named) or `NOT REVIEWED` (axis named). An axis that was not reviewed is never reported as passed.

Re-resolve the pinned revision before publishing. A finding observed on a stale revision is re-based or re-run, never carried forward.

### Integrated acceptance

A batch parent is one unit with one verdict, judged on its integrated set and never on the sum of its members' verdicts. Beyond the three axes, its acceptance checks four things at the pinned revision: every parent criterion mapped to evidence exactly once by position (`AC1…ACN`), `closed_by` independent of the batch `executor`, every research or audit member disposed, and every cancelled member covered by an owner-authorised amendment ([Execution batches](../../../docs/00-overview/development-process.md#execution-batches); the checks are spelled out in [findings and tasks](references/findings-and-tasks.md#integrated-acceptance)). The closure helper's `BATCH-*` refusals encode those conditions at write time, so a parent that closed without them was never accepted. A member's `done` is evidence toward the parent's acceptance and never a substitute for it.

Every acceptance also reads the **effective** criterion, not the admitted text: when an approved amendment moved it, the criterion and every claim that references it are judged on the effective text, and evidence recorded against the text it replaced is refused rather than carried forward ([Criterion amendments](../../../docs/00-overview/development-process.md#criterion-amendments)). The check, its refusal codes and the admitted/effective report obligation are stated in [findings and tasks](references/findings-and-tasks.md#integrated-acceptance). A change to what is required is not an acceptance question: it leaves under [Planning handoff](#6-planning-handoff), because a review that restated the new requirement would be judging a rule it did not receive.

## 5. Walk every gate

Before closing the review, read the gate registry: select milestones by each task's `roadmap_milestone` from `.ai/roadmap.yaml`, whose human view is [ROADMAP.md](../../../docs/ROADMAP.md) with the track files under `docs/roadmap/`; a legacy roadmap inside a plan is not authority. Scan every open gate, including gates outside the delivered batch. A gate is ready when its prerequisites hold, its evidence exists and its owner is named.

Dispatch every ready gate as a lane with its own report path, `gate-<id>.md`; never judge a gate you executed yourself. A gate lane obeys the same file-disjointness rule and the same four-lane cap as a delivery lane, so a gate that would overlap a running lane waits one wave. The Tech Lead only re-runs the command needed to verify a returned result, and records it.

A gate may stay blocked only behind unfinished research or implementation, with a named owner and the exact missing input. After each acceptance, walk downstream dependencies and dispatch whatever just became ready. Repeat until no ready gate remains.

## 6. Planning handoff

- **Operations.** `REPLAN` when a blocking finding must become rework; `REVIEW` when the caller needs only a judgement. This skill writes no task file.
- **Requirement change.** A change to what is required leaves as `REPLAN` carrying the amendment, its classification and the revision it was approved at; the review never absorbs it by restating the new requirement as a finding correction.
- **Inputs.** `caller: validate-implementation` with the findings table — finding ids, `root`, severity, unit, disposition, evidence and the pinned revision — plus the reviewed scope and the decisions the rework may not reopen.
- **Output.** Embed the returned `changed_ids`, `dependency_edges`, `dispositions` and `graph` verbatim; never re-derive an id, an edge or a disposition from prose.
- **Permission barrier.** This review is read-only. A planning write runs only when the caller authorised rework in this session; otherwise the report and a durable handoff are the result, and no planning state changes.
- **Batch rework.** A failed integrated acceptance returns as `REPLAN` **inside the batch** — the parent's criterion mapping, a member's evidence or a missing authorisation — and never as a new task beside it.
- **Resume.** A stopped review records the pending operation, its target and its trigger in the batch plan or the objective's `continuation`; a successor reads that record, never this conversation.
- A link to the procedure is not evidence that it ran: the child trace that loaded it and the returned state delta are.

A finding about a contradicted or missing ruling is reworked into a row or a superseding row in [the decision register](../../../docs/00-overview/decision-register.md), not only into a code change. An `ADVISORY-NEW` improvement needs the user's decision before it becomes work, and it never blocks a verdict.

Each finding gets at most two rework rounds, where a round is dispatch, fix, revalidate, and only when the user authorized an implementor. A finding that fails twice goes to the user with its evidence and a recommendation.

## 7. Report and graph

Write the consolidated report to `.ai/tasks/validation/<batch>-implementation-validation.md`. New reviews use this naming; the legacy `.kilo` validation command keeps its own `implementation_audit_<n>` scheme in its preserved original, and the two are reconciled when that command is retired. Record milestone `status` only in `.ai/roadmap.yaml` and task status only in the task file, for the acceptances you verified; never write a status table into a plan, a report or a lane note. A milestone is accepted only if its acceptance commit names the task and milestone ids and any policy or architecture choice it encodes has a decision record in [the register](../../../docs/00-overview/decision-register.md) or, when it needs a full argument, in `docs/90-adr/`, because once the acceptance pass deletes the plan and task files that commit is the only trace ([the development process](../../../docs/00-overview/development-process.md)). On acceptance, append the archive row under `docs/roadmap/archive/` and collapse or delete the plan from `.ai/plans/`, then embed the graph [plan-tasks](../plan-tasks/SKILL.md) produced and re-render it after acceptance, because accepted units leave the active view: one node per remaining task, solid arrows for task dependencies, dashed arrows for roadmap gates, and the accepted units preserved only in the report's closure ledger.

Return per-unit verdicts, findings by severity with evidence, gates executed and gates still blocked with owners, tasks reopened and created, the graph, and every check that was not run.

The review ends when every unit has one verdict, no ready gate remains, every blocked gate names its owner and missing input, and every critical or major finding maps to a reopened or new task, or to a bound the user accepted and the report records.

## Boundaries

- The Tech Lead edits no source, test, task, plan or document content; it writes its own report and, for the acceptances it verified, milestone `status` in `.ai/roadmap.yaml`.
- Read-only lanes write only their own `.ai/tmp` report. The planner writes only under `.ai/tasks` and `.ai/plans`. One implementor is allowed only when the user explicitly asks for in-session rework; it runs serially and the affected gates are revalidated afterwards.
- Preserve original plans, tasks and prompts: add findings and context, never weaken or silently replace requirements.
- Static evidence is admissible when labeled as static; never claim a runtime observation that was not made.
