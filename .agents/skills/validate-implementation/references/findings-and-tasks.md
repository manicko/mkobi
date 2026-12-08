# Findings, verdicts, tasks and the report

## Finding schema

One finding per table row, stable id, no prose blobs.

| Field | Content |
| --- | --- |
| `id` | `VI-<batch>-<lane>-<nn>`, for example `VI-087-Q2-03`; `<nn>` numbers rows inside that lane |
| `root` | `VI-<batch>-R<seq>` from one review-wide sequence assigned at aggregation; two rows for one claim on two axes share it, so neither row is merged away |
| `axis` | exactly one of `delivery` / `quality` / `evidence` |
| `unit` | block id, task id or plan section |
| `severity` | `critical` / `major` / `minor` / `advisory` |
| `claim` | one sentence stating what is wrong |
| `evidence` | `path:symbol`, the command and its output, the revision, and the label `static` / `runtime` / `reproduced` |
| `impact` | `architecture` / `behavior` / `operability` / `docs`; selects the owning specialist of the rework task |
| `correction` | the smallest change that resolves it |
| `disposition` | `reopen <task id>` / `new task` / `advisory` / `accept as bound` |
| `confidence` | `high` / `medium` / `low`; `low` must be reproduced by a second lane before it can block acceptance |

An identical claim seen on two axes produces two rows with one `root` and both citations. Disagreement between those rows is a conflict for the validator; it is never resolved by merging the rows.

## Severity and disposition

- **critical** — a broken contract, a data or state risk, a security or authority gap, a layering inversion with live consumers, or promised behavior that is absent. Blocks acceptance and every dependent unit; needs a rework task before any release.
- **major** — promised behavior partially delivered, no meaningful test for a critical flow, document or contract drift, a fragile seam. Blocks acceptance unless the user explicitly accepts the bound, which is then recorded in the report.
- **minor** — local quality, naming, duplication, missing explanation of non-trivial logic. Becomes a small task or an advisory.
- **advisory** — taste, future improvement, no current risk. Advisory text only.

## Unit verdicts

`ACCEPTED` · `ACCEPTED WITH ADVISORIES` · `REQUIRES REWORK` · `BLOCKED` (owner and missing input named) · `NOT REVIEWED` (axis named). Exactly one verdict per unit; a unit with a critical finding cannot be accepted.

## Rules that outrank a finding

- Production behavior outranks a test that pins superseded behavior (`AGENTS.md` rule 2). When the implementation is correct and the assertion is stale, the finding is a test correction with its one-line reason, never a recommendation to distort production code.
- Accepted units stay accepted. Reopen one only with a finding observed at the current revision that names what changed.
- With no plan or task to judge against, the delivery axis reports "no spec available" and the review continues on quality and evidence; the missing spec is itself a finding, not a reason to invent criteria.
- A repository standard, `.ai/context/*-standards.md` or `AGENTS.md` overrides general taste and every smell baseline.

## Gate readiness and cascade

A gate is `ready` when all three hold: prerequisites delivered, evidence available, owner named. Else it is `blocked` behind a named research or implementation task.

The owning milestone is the `.ai/roadmap.yaml` entry named by the task's `roadmap_milestone`, whose human view is [ROADMAP.md](../../../../docs/ROADMAP.md); when the entry is missing, report it instead of inventing a milestone.

After every acceptance, recompute readiness for the whole owning milestone set and dispatch the gates that just became ready in this session, each as a lane with its own report. A validation or research gate never waits for a later session and never waits for a sibling gate to finish; it waits only for the research or implementation work that is its real prerequisite. Keep the loop until no gate is ready, then list every remaining gate with its owner and the exact missing input.

## Reopen first

1. Search `.ai/tasks/todo/` and `.ai/tasks/done/` by path, symbol and title keyword.
2. If an open task covers the finding, amend it: add the finding id, the evidence, and the extra acceptance criterion. Keep its id and dependencies.
3. If a done task covers it, create a task that cites the done id and states why the delivered result is insufficient.
4. Create a new task only when no task names the affected path or symbol.
5. Never create two tasks for one finding, and never bundle unrelated findings in one task.

## Task authoring

Author from `.ai/tasks/templates/task_template.yaml` under `.ai/tasks/todo/`, with these fields always filled:

- `id`, `title`, `status: pending`, and `priority` from the severity mapping below.
- `roadmap_milestone` and the acceptance evidence the task contributes.
- `source_reference` and `source_section` pointing at the validation report and the finding id.
- `depends_on` from the rework graph, prerequisites included ahead of dependents.
- `files` with symbol or module targets, never line numbers.
- `acceptance_criteria` that state observable behavior and the evidence required to accept.
- `tests_to_run` using the commands from `.ai/context/commands.md`.
- `out_of_scope`, including the adjacent findings this task deliberately does not fix.
- The documentation impact, named explicitly, whenever behavior, a contract or an operating step changes; the docs-specialist owns that part of the work.

`source_reference` and `tests_to_run` already appear in almost every task in `.ai/tasks/todo/`; `out_of_scope` is a deliberate extension of the template, and the planner keeps it because it is what stops a rework task from absorbing the neighbouring findings. Do not add any other field the template does not have.

Priority uses the repository vocabulary, not the severity words: `critical` → `high`, `major` → `high` when it touches a contract or behavior and `medium` otherwise, `minor` → `normal`. An `advisory` never becomes a task unless the user asks for it.

A task whose acceptance cannot name its evidence is not ready to dispatch.

## Design boundary check

Run this before splitting design work into rework tasks.

Trace one real path from its entry point across every boundary it crosses. Classify each assumption: product rule, fact owned by the source or adapter, or implementation choice. Test the proposed boundary against one plausible change: a new field, a new consumer, a second implementation. When the current pattern forces unnecessary coupling, compare it with the smallest viable alternative and state why the chosen one wins.

Record the recommended design, its trade-off, the compatibility impact, and one acceptance check that proves the boundary holds. Add an interface only where it protects a real boundary or removes duplicated policy. Line numbers and file positions are never targets; use modules, services, functions, routes, protocols, settings keys, error codes and storage keys.

## Consolidated report

Path `.ai/tasks/validation/<batch>-implementation-validation.md`. Lane reports stay in `.ai/tmp/validate-impl/<batch>/` and are referenced, not pasted.

1. Target, pinned revision before and after, date, scope and what was deliberately excluded.
2. Verdict table: unit, verdict, finding ids, evidence.
3. Findings grouped by severity, ids in ascending order.
4. Axes or units not reviewed, with the reason.
5. Checks run with commands and results; checks not run with the owner who could run them.
6. Gates executed here and gates still blocked, each with owner and missing input.
7. Tasks reopened, amended, created or closed, each with its id and the finding it resolves.
8. Closure ledger against the previous validation report: proved closed, still open, newly opened.
9. Bounds the user accepted, with the exact wording they accepted.
10. The task graph.

## Task graph

One Mermaid `flowchart LR` in the report and in the final response.

- One node per remaining task in scope, label `id · owner · status`. Keep labels short.
- Solid arrows for task dependencies, dashed arrows for roadmap gates or external inputs that are not tasks.
- Arrows always run prerequisite to dependent. Every node appears once.
- Accepted units leave the active view and live in the closure ledger; do not draw them.
- Highlight ready and blocked nodes with `classDef`, and keep the class names in a legend line under the diagram.

```mermaid
flowchart LR
    A["276 · implementor · ready"] --> C["283 · implementor · pending"]
    B["279 · implementor · ready"] --> C
    G["G-CAPACITY · validator · blocked"] -.-> C
    classDef ready fill:#dff5e1,stroke:#2e7d32
    classDef blocked fill:#fde7e7,stroke:#b71c1c
    class A,B ready
    class G blocked
```

## Advisory-new

An improvement that neither a plan nor a finding asked for is recorded as `ADVISORY-NEW` with a one-line cost and benefit. It never becomes a task without the user's decision, and it never blocks a verdict.
