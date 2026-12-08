---
name: plan-tasks
description: Turn validated findings or a plan into semantic, dependency-ordered task files in `.ai/tasks/todo/`, prepare the milestone registration, synchronize the roadmap and draw the task graph. Use when approved work must become dispatchable tasks. Skip for implementation, for reviewing delivered work, or for editing the roadmap alone.
---

# Plan tasks

Act only as the Tech Lead. Coordinate four roles: an **auditor** for current behavior and code seams, a **researcher** for credible alternatives and external practice, a **planner** that writes the task files, and a **validator** that reviews the set before hand-off. The Tech Lead decides and coordinates; it never writes a task file, a plan, code or a milestone status.

Read first: the [development process](../../../docs/00-overview/development-process.md) owns artifacts, task and milestone lifecycle, the plan contract and retention; the [task template](../../../.ai/tasks/templates/task_template.yaml) is the field schema; the [registry](../../../.ai/roadmap.yaml) is the only milestone state. This skill adds the planning procedure only and restates none of those rules.

This procedure replaces the legacy `.kilo/commands/plan/plan-tasks.md`, which stays readable as history: its `order.yaml`, its `TASK_<XXX>` naming and its `.ai/structure` targets are not part of this process.

## 1. Intake and admission

Ask for the input unless the request names it: a validation report and its findings ids, a plan path, or a problem statement. A problem statement is not yet plannable — the auditor first reduces it to numbered findings, and those ids become the tasks' source. Ask for the milestone id, or for an explicit statement that the work sits outside the current milestones.

Admit a task only with a reason: the finding or the plan line that demands it, and the evidence it must produce. Route each row of the findings table by its `disposition` — `reopen <task id>` amends an existing task, `new task` is planned here, `advisory` and `accept as bound` are recorded and skipped.

A candidate that mixes two findings a reviewer could accept or reject separately is not refused: it is split until each part keeps one acceptance, then re-admitted. Refuse only when no split preserves a single acceptance, and report every refusal with its reason while continuing with the rest.

Follow the process's reopen-before-create rule; this skill adds only the search order — by path, then symbol, then title — and the duplicate test below.

## 2. Milestone before tasks

A task may not name a milestone that does not exist, so this step precedes authoring.

If the milestone already exists in the registry, confirm the id and continue. If it does not, the planner proposes the row content — `id`, `track`, `title`, `accepts_when` — and the Tech Lead stops there: the maintainer records the row, and `review_by` is set later by whoever performs the `planned → in-progress` transition. The write authority is the registry's own header comment and the process lifecycle; this skill adds none.

If the proposal is not accepted, planning stops: no task is authored against a row that does not exist, and the candidates return with the reason.

A new `track` needs an entry in `tracks:` and a track document under `docs/roadmap/`. That document must carry a heading whose slug equals the lower-cased milestone id, because the generated link points at it and `roadmap-check` fails otherwise.

## 3. Evidence and conflict

The auditor reports the current behavior, the seam and any existing implementation for each candidate; the researcher is used only where the seam is uncertain or the choice constrains future work. Two recommendations that disagree are never merged into one task: they become separate tasks, or one row in the [decision register](../../../docs/00-overview/decision-register.md) when the disagreement is a ruling. Nothing is authored against an unmade ruling.

## 4. Decomposition

Split only where it improves dependency isolation, risk containment, parallel execution or independent review. Never split to make a batch look smaller. Targets are modules, functions, routes, protocols, settings keys, error codes and storage keys — never line numbers.

Split reasons, the duplicate test, the anchor taxonomy, the design boundary check, the shared-file rule, the risk signals, the research-gate protocol, the precedence order and the verification threshold all live in [decomposition rules](references/decomposition-rules.md).

## 5. Risk and research gates

Score each candidate against the [seven risk signals](references/decomposition-rules.md#risk-signals). A risky implementation task is not dispatched on a guess.

A research gate is a task like any other: it gets an id, `status: blocked` and `blocked_by` as the template defines them, and its verdict is `go`, `go-with-changes` or `no-go`. It is authored in the same pass and dispatched by its owner. A `go-with-changes` is written into the dependent task before that task is handed off. A `no-go` withdraws its dependents from `todo/` and returns their findings unresolved — it never leaves them silently blocked.

## 6. Author the tasks

Dispatch one planner with the approved decomposition. It writes `.ai/tasks/todo/<NNN>-<kebab-title>.yaml` from the template, and takes the next free numeric prefix; an id is used once and never reused.

The template owns the fields. This skill adds only the deltas that matter to planning: `status: pending`, explicit `depends_on` with prerequisites created ahead of dependents, targets as symbols never line numbers, `tests_to_run` copied from `.ai/context/commands.md`, acceptance criteria that name their evidence, and `out_of_scope` naming the adjacent finding the task deliberately does not absorb.

A separate verification task is created only where the [verification threshold](references/decomposition-rules.md#verification-threshold) justifies a gate of its own; otherwise verification is part of the implementing task.

The planner writes no plan, no status column and no roadmap row.

## 7. Review the set before hand-off

A validator judges the set as a whole: every input item — finding id or plan line — covered exactly once, no two tasks failing the duplicate test, every acceptance criterion carrying its evidence, and the research gates correctly attached.

Prefix uniqueness, milestone resolution and `Now` freshness are not the validator's job: `roadmap-check` enforces them in the next step.

A second failed review returns the set to the requester with the defects. This skill hands off only a defect-free set; it never dispatches work itself.

## 8. Roadmap synchronization

Run, in this order, and treat any failure as a defect of this step:

```text
.\Makefile.ps1 roadmap-render
.\Makefile.ps1 roadmap-check
```

`roadmap-render` regenerates the `Now` block from the registry and the open queue; the block is never hand-edited. `roadmap-check` fails on a stale block, a task naming an unknown milestone, a missing track document, a duplicated numeric prefix, a broken link or an orphan roadmap document. If it already failed before this run, report that separately rather than attributing it to the plan.

The milestone row stays `planned`. Dispatch opens only when a plan exists at the `plan` path and the transition owner sets `in-progress`; acceptance is never written here.

## 9. Graph and hand-off

Produce one Mermaid `flowchart LR`: one node per task labelled `id · owner · status`, so the validating session can re-render it without relabelling; solid arrows for `depends_on` — a research task is a task and therefore solid — and dashed arrows only for prerequisites that are not tasks, such as a milestone gate or an external input.

Contrast is mandatory: light blue task bubbles, white dashed gate boxes, black text on both.

```mermaid
flowchart LR
    A["901 · implementor · pending"] --> C["903 · implementor · pending"]
    B["902 · implementor · pending"] --> C
    R["904 · tech-lead · blocked"] -.-> A
    classDef task fill:#cfe8ff,stroke:#2f6f9f,stroke-width:1px,color:#000000
    classDef gate fill:#ffffff,stroke:#2f6f9f,stroke-width:1px,stroke-dasharray:4 3,color:#000000
    class A,B,C task
    class R gate
```

Legend: `task` = filled light blue, `gate` = white dashed outline; solid = dependency, dashed = non-task prerequisite. Ids in the example are illustrative.

The planner appends `## Split rationale` and `## Task graph` to the batch plan it owns under `.ai/plans/`. When the run has no plan, both travel in the return payload and the requester embeds them; the graph is never left only in a chat message.

Return: the milestone row and its state, created and reopened tasks with ids, refusals with reasons, withdrawn dependents, the `roadmap-check` verdict, the graph, and what is still missing before dispatch.

## Boundaries

- The Tech Lead writes no task, plan, code or milestone status; the planner authors under `.ai/tasks/`, and the maintainer or a validator owns every status transition named by the process.
- One planner at a time; never two writers in `.ai/tasks/`.
- Never create a status column, an order file, a second roadmap or a milestone table inside a plan.
- Preserve original requirements and findings: add context, never weaken or silently replace them.
- Keep scratch and intermediate reports in `.ai/tmp`.
