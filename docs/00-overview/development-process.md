---
id: development-process
domain: overview
tags:
  - process
  - roadmap
  - governance
  - task-lifecycle
  - validation
related:
  - doc-maintenance-rules
  - system-overview
  - worktree-development
---

# Development Process

This is the only human-facing description of how planning and delivery move in this repository. Other documents, commands and agent skills link here instead of restating it. Read [doc-maintenance-rules.md](doc-maintenance-rules.md) first when the question is about the `docs/` tree itself.

## Purpose

| Guarantee | What it means |
| --- | --- |
| One home per fact | Every planning fact has exactly one owning artifact. A second copy is a defect, even when it currently agrees. |
| Work that moves leaves a trace | A status change is always accompanied by the evidence and the file edits that justify it, so the next reader can reconstruct why. |
| Accepted history is frozen | Once accepted, a milestone, plan or decision record is historical. It is never re-edited to look current; a later change links forward to its successor. |

## Artifacts and their single owners

| Artifact | Home | Owns | Must never contain |
| --- | --- | --- | --- |
| Human roadmap entry point | [ROADMAP.md](../ROADMAP.md) | Track list, links to track documents and the archive, the generated `Now` block, the gate diagram | Hand-edited status inside the generated block, acceptance rationale, task statuses, plan prose |
| Track documents | `docs/roadmap/<track>.md` | Per-track order and detail: acceptance conditions, evidence link, plan pointer, and a milestone row mirroring the registry | Task statuses, a milestone status that diverges from `.ai/roadmap.yaml`, behavior detail owned by domain docs |
| Accepted history | `docs/roadmap/archive/` (per-year files, for example [2026.md](../roadmap/archive/2026.md)) | Frozen accepted milestones with their evidence, append-only | Edits to accepted rows, live status, reopenings |
| Machine milestone registry | `.ai/roadmap.yaml` — it stays with the work state under `.ai/`, while the roadmap views under `docs/roadmap/` are generated or mirrored from it; the registry is data, not a domain document | The closed milestone vocabulary, `id`, `track`, `title`, `status`, `owner`, `plan`, `review_by`, `blocked_by`, `accepts_when` | Task membership or task statuses (derived from task files), design prose |
| Plans | `.ai/plans/` | Execution order, decisions, constraints, acceptance criteria, gate definitions for one batch or milestone | Task statuses, a roadmap table, milestone state |
| Task queue | `.ai/tasks/todo/`, `.ai/tasks/done/` | One task per file: `status`, `roadmap_milestone`, `depends_on`, acceptance criteria, the evidence the task must produce | Milestone state, roadmap tables, findings that belong to a validation report |
| Validation reports | `.ai/tasks/validation/` | The consolidated verdict, findings, gates executed, tasks reopened or created | Source edits, roadmap edits, rewritten task requirements |
| Research | `.ai/research/` | Options, measurements and external evidence used to decide | Status, dispositions, the decision itself (that belongs to a plan, ADR or owner ruling) |
| Audit | `.ai/audit/` | Findings and validated findings captured at a stated revision | Edits made to reflect later fixes; dispositions live in tasks and reports |
| Phase refinement runs | `.ai/audit-phases-refinement/{YYYY-MM-DD}-{HHMM}/`, the `RUN` directory defined by [the refinement workflow](../../.agents/skills/audit-phases-refinement/references/workflow.md); an existing run is never reused or extended, so a later run takes a new timestamped directory and adds `-{n}` when that timestamp is taken | Per-run phase analysis (`00-source.md`, `01-conformance.md`), the researcher pass (`02-recommendation.md` and the coverage lenses), and the run's validated set-level report (`coverage/15-set-validation.md`) | Edits to a phase's own `findings.md`, live milestone status, task statuses |
| Scratch | `.ai/tmp/` | Agent lane reports, briefs, throwaway measurements | The only copy of a durable fact, anything a `docs/` page links to |
| Product documentation | `docs/` | Product behavior, contracts, schemas, runbooks, standards; the hub is [../README.md](../README.md), the specification is [../SPEC.md](../SPEC.md) | Milestone status, task registers, plan ordering |
| Decision records | `docs/90-adr/adr-NNN-<title>.md` | One decision, its status, context and consequences; for example [ADR-005](../90-adr/adr-005-session-lifetime-and-withdrawal.md) | Edits after acceptance, several decisions in one file, milestone status |

Three separation rules follow from the table and override convenience:

- A plan carries order, decisions and constraints; it never carries task statuses or a roadmap table.
- A roadmap never repeats task statuses. Task state is read from `.ai/tasks/todo/*.yaml` through `roadmap_milestone`; the registry does not store membership either.
- The roadmap never asserts product behavior. Behavior belongs to `docs/`; a track document may link to it and must not paraphrase it.

### Current state

Verified in this worktree on 2026-12-08; the items below are migration debt, not permissions to keep two homes.

- Legacy milestone tables still live inside older plans under `.ai/plans/`, for example `.ai/plans/codex/theiss-roadmap.md`; retiring them is the remaining migration step, and until it is done those plans are not roadmap authority.
- `.ai/tasks/validation/` does not exist yet; the first consolidated report creates it.
- 20 task files under `.ai/tasks/done/` still carry a `status` other than `done`. The residue is deliberate, not pending cleanup: each file records an external gate or prerequisite named in `blocked_by`, a `codex_review` verdict of `reopened`, a `handoff:` to another owner, or an acceptance sentence still unmet, and rewriting the file to `done` would misstate the record.

## Milestone lifecycle

The closed vocabulary is `planned | in-progress | blocked | accepted | superseded | archived`, and `.ai/roadmap.yaml` is the only file allowed to carry it. Only `accepted`, `superseded` and `archived` are terminal for planning purposes.

| Transition | Who may perform it | Evidence required | File changes |
| --- | --- | --- | --- |
| create → `planned` | A planner proposes | A new `id` (never reused), a track, a title and `accepts_when` criteria | Row added to `.ai/roadmap.yaml`; maintainer accepts the proposal |
| `planned` → `in-progress` | Implementor or tech lead, when first work is dispatched | At least one open task naming the milestone and a `plan` path that exists | `status`, `owner`, `plan`, `review_by` in `.ai/roadmap.yaml` |
| `in-progress` → `blocked` | Whoever discovers the block | `blocked_by` naming the exact missing research or implementation input and its owner | `status` and `blocked_by` |
| `blocked` → `in-progress` | Whoever lands the prerequisite | The named input now exists at a pinned revision | `status`; `blocked_by` removed |
| `in-progress` → `accepted` | A validator or the maintainer, at an acceptance gate | Every `accepts_when` item proven in a validation report at a pinned revision, with the evidence named per item | `status: accepted`; archive row appended; plan leaves `.ai/plans/` |
| `accepted` → `archived` | Maintainer or validator | The archive row exists and matches the accepted evidence | `status: archived`; archive file remains frozen |
| any → `superseded` | Maintainer, or a validator with the maintainer's agreement | A successor milestone id and the reason the old one stops | `status: superseded` plus `superseded_by`; old row kept |

Acceptance is never an agent self-accepting. An implementor that finished the work reports evidence; it does not change `status` to `accepted`.

## Task lifecycle

The template is the schema: [task_template.yaml](../../.ai/tasks/templates/task_template.yaml). Fields that change how work moves:

| Field | Why it matters |
| --- | --- |
| `id` | Stable and never reused; the anchor for findings, reports and archive references |
| `status` | The only task state; `pending`, `blocked`, `in_progress` and `done` are the values in use |
| `roadmap_milestone` | The only join to the registry; without it the task contributes to no milestone |
| `depends_on` | Execution order; a dependent task is not dispatched before its prerequisites |
| `source_reference`, `source_section`, `source_findings` | Ties the task to the plan, audit or validation report that asked for it |
| `files` with `targets` | Module, symbol or path targets, never line numbers |
| `acceptance_criteria` | Observable behavior plus the evidence required to accept |
| `tests_to_run` | Commands from `.ai/context/commands.md` |
| `out_of_scope` | The adjacent findings the task deliberately does not fix |

Rules:

- Status lives in the task file, not in the directory name and not in a plan. The directory records where the task is queued; `roadmap_milestone` records which milestone it serves.
- One finding maps to one task. Unrelated findings are never bundled, and a task never carries two findings that a maintainer would accept or reject separately.
- Reopen before create: search `.ai/tasks/todo/` and `.ai/tasks/done/` by path, symbol and title; amend an open task by adding the finding id, evidence and criterion; when a done task covers the gap, create a task that cites the done id and says why the result is insufficient; create a new task only when nothing names the affected path or symbol.
- A `done/` task carries `status: done`. Moving the file without the field leaves the only state a reader can trust wrong. History is not uniform: 20 files still declare `pending` or `blocked`, each recording an external gate or prerequisite, a `codex_review` verdict of `reopened`, a `handoff:` to another owner, or an unmet acceptance sentence, so normalizing them to `done` would misstate the record (see Current state).
- Priority uses its own vocabulary: `critical` maps to `high`, `major` to `high` when it touches a contract or behavior and to `medium` otherwise, `minor` to `normal`. An advisory never becomes a task without an owner decision.
- The template lacks `executor`, `verification_owner` and `validate_gate`, although current `todo/` files carry them. Either the template gains them or the queue drops them; open decision.

## Gates

A gate is a check that must run before a milestone or batch can be accepted. It is `ready` when all three hold: its prerequisites are delivered, its evidence can be produced now, and its owner is named.

| Situation | Verdict |
| --- | --- |
| Blocked by unfinished research or implementation, with a named owner and the exact missing input | Legitimate |
| Blocked by a decision nobody has made, an unnamed owner, a missing roadmap row, or a sibling gate that could run in parallel | Defect |

- Ready gates run in the same session that unblocked them, each as its own lane with its own report. A validation or research gate never waits for a later session.
- After an acceptance, recompute readiness for the whole owning milestone set and dispatch whatever just became ready; repeat until no ready gate remains.
- The lane that executes a gate never judges its own result; verification comes from a separate lane or from the maintainer.
- Every gate that stays blocked is reported with its owner and missing input, never as passed by omission.

## Validation and rework

The procedure is the [validate-implementation skill](../../.agents/skills/validate-implementation/SKILL.md); this section only fixes the vocabulary a maintainer reads. Executor, reviewer and rework rules live in that skill and in [findings and tasks](../../.agents/skills/validate-implementation/references/findings-and-tasks.md).

| Axis | Question it answers |
| --- | --- |
| Delivery | Was every promised item delivered, and was anything delivered that the plan never asked for? |
| Quality | Is the architecture, layering, semantics, naming and user surface sound under repository standards? |
| Evidence | Is the proof real: executed at the pinned revision, actually exercising the promised behavior, with documents and contracts synchronized? |

| Verdict | Meaning |
| --- | --- |
| `ACCEPTED` | Criteria met on every reviewed axis |
| `ACCEPTED WITH ADVISORIES` | Criteria met; non-blocking improvements recorded |
| `REQUIRES REWORK` | A blocking finding needs a reopened or new task |
| `BLOCKED` | A named owner and missing input prevent review |
| `NOT REVIEWED` | The named axis was not reviewed, and is never reported as passed |

| Severity | Disposition |
| --- | --- |
| `critical` | Blocks acceptance and dependents; rework task required before release |
| `major` | Blocks acceptance unless the owner explicitly accepts the bound, which the report records |
| `minor` | A small task or an advisory |
| `advisory` | Advisory text only; needs an owner decision to become work |

A finding holds only for the revision it was observed at; a moved revision is re-based or re-run. The same claim seen on two axes stays two findings sharing one `root`, never one merged row. A finding that fails rework twice goes to the owner with its evidence. Consolidated reports live in `.ai/tasks/validation/`; lane reports stay in `.ai/tmp/validate-impl/<batch>/` under the session's working tree, never the main checkout when the work happens in a worktree (see [worktree-development.md](../11-guides/worktree-development.md)), and are referenced, not pasted.

## Retention and hygiene

| Rule | Effect |
| --- | --- |
| `.ai/tmp` retention | Files older than 14 days are purgeable unless a durable report references them. Scratch is never linked from `docs/`. The earlier inventory proposed 30 days; 14 is the figure recorded here. |
| Lane and gate reports | Kept while the consolidated report that cites them is the current record |
| Archive on accept | An accepted milestone is frozen in `docs/roadmap/archive/`, and a plan is collapsed into the archive or deleted from `.ai/plans/`; a plan is working space, not a permanent record |
| Orphan rule | An artifact that nothing links to and nothing cites is a deletion candidate; review it, never delete it silently |
| Staleness | A `review_by` date in the past while the code moved is a finding, not a cosmetic warning |

## Checks

`.\Makefile.ps1 roadmap-check` is the single check over the registry, the task queue and the human roadmap, and `.\Makefile.ps1 roadmap-render` regenerates the `Now` block in [ROADMAP.md](../ROADMAP.md). Both targets are thin wrappers over `.ai/tools/roadmap.py`, which implements the `check` and `render` commands. The `ci-config` job of [`.github/workflows/ci.yml`](../../.github/workflows/ci.yml) runs the check in its `Roadmap contract` step, `pwsh -NoProfile -File ./Makefile.ps1 roadmap-check`; measured in this worktree on 2026-12-08 it took about 2.4 seconds, starts no service, and is part of a normal run rather than a manual acceptance-time step. It prints one `[FAIL] <check>: <detail>` or `[WARN] <check>: <detail>` line per finding, then `verdict: <n> fail, <m> warn (exit <code>)`. Exit `0` means no FAIL (warnings are printed and tolerated), `1` means at least one FAIL, `2` a usage or environment error. The module also scans `.ai/tasks/plan/` when it reads open tasks, although the queue is `.ai/tasks/todo/` and `.ai/tasks/done/` only and `plan/` currently holds no task file. Its contract:

| Outcome | Conditions |
| --- | --- |
| Fail (blocking) | Missing, unparsable or structurally unusable `.ai/roadmap.yaml` (not a mapping, no `milestones` list, an entry that is not a mapping or lacks `id`, a non-mapping `tracks`); a milestone `id` that repeats; a `status` outside the closed vocabulary; a `blocked` milestone without `blocked_by`; an `accepted` or `archived` milestone that appears in the `Now` block; a milestone with no `track`, a `track` absent from the registry's `tracks` mapping, or a mapped track document that does not exist; an open task whose `roadmap_milestone` names no registry row; two task files sharing one numeric prefix across `todo/`, `plan/` and `done/`; a `Now` block that differs from what `render` produces, or missing `Now` markers; a relative link in `docs/ROADMAP.md` or `docs/roadmap/**/*.md` that resolves to no file or anchor; a roadmap document linked from neither `docs/ROADMAP.md` nor another roadmap document |
| Warn (non-blocking) | `review_by` elapsed or not an ISO date; a `done/` task whose `status` is not `done`; a `.ai/tmp` entry older than 14 days that no tracked file references |

The table states only what the module implements. A required `title` or `accepts_when`, a `superseded_by` key for a `superseded` milestone, the existence of a `plan` path, an `in-progress` milestone with no open task, and a track-file status row are dropped rather than marked as planned: the check does not verify them, and this section promises nothing it cannot keep. Open decision: where the check's reference page lives (proposed under `docs/99-reference/`); this section links to that page once it exists.

## What a skill must not do

- Do not restate this lifecycle, the artifact table or the status vocabulary in skill text; link here.
- Do not store task or milestone status in a skill, command or session note, including "living roadmap" prose.
- Do not create a second roadmap, in `.ai/plans/`, in `docs/`, or in a chat-owned file.
- Do not mint a plan that acts as a task register: no task status columns or row-level state tables in plans.
- Do not change milestone state by any route other than `.ai/roadmap.yaml` and the views generated from it.
