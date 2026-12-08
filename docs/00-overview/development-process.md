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
| Work that moves leaves a trace | A status change is always accompanied by the evidence and the file edits that justify it, so the next reader can reconstruct why. The trace is deleted with the work it justified. |
| Only the present is kept | History is not an asset. Acceptance deletes the artifacts that produced a milestone; what remains is one archive row naming the commit that proves acceptance, plus the decision records the retention rule protects (see Retention and hygiene). |

## Artifacts and their single owners

| Artifact | Home | Owns | Must never contain |
| --- | --- | --- | --- |
| Human roadmap entry point | [ROADMAP.md](../ROADMAP.md) | Track list, links to track documents and the archive, the generated `Now` block, the gate diagram | Hand-edited status inside the generated block, acceptance rationale, task statuses, plan prose |
| Track documents | `docs/roadmap/<track>.md` | Per-track order and detail: acceptance conditions, evidence link, plan pointer while the plan exists, and a milestone row mirroring the registry | Task statuses, a milestone status that diverges from `.ai/roadmap.yaml`, behavior detail owned by domain docs, a plan or evidence pointer that outlives the artifact it names |
| Accepted milestone index | `docs/roadmap/archive/` (per-year files, for example [2026.md](../roadmap/archive/2026.md)) | One row per accepted milestone: `id`, title, acceptance date, and the commit or revision that proves acceptance. It is the only record of accepted work that outlives the milestone | Evidence links to plans, research or task files, narrative, live status, reopenings |
| Machine milestone registry | `.ai/roadmap.yaml` — it stays with the work state under `.ai/`, while the roadmap views under `docs/roadmap/` are generated or mirrored from it; the registry is data, not a domain document | The closed milestone vocabulary, `id`, `track`, `title`, `status`, `owner`, `plan`, `review_by`, `blocked_by`, `accepts_when` | Task membership or task statuses (derived from task files), design prose |
| Plans | `.ai/plans/`, excluding the decision records under `.ai/plans/decisions/`, which are not plans; the primary register is [decision-register.md](decision-register.md) | Execution order, decisions, constraints, acceptance criteria, gate definitions for one batch or milestone; working space that ends at acceptance; the contract is [Plan authoring](#plan-authoring) | Task statuses, a roadmap table, milestone state |
| Task queue | `.ai/tasks/todo/`, `.ai/tasks/done/` | One task per file: `status`, `roadmap_milestone`, `depends_on`, acceptance criteria, the evidence the task must produce; a `done/` file stays only until its milestone is accepted | Milestone state, roadmap tables, findings that belong to a validation report |
| Validation reports | `.ai/tasks/validation/` | The consolidated verdict, findings, gates executed, tasks reopened or created; deleted with the milestone it accepted | Source edits, roadmap edits, rewritten task requirements |
| Research | `.ai/research/` | Options, measurements and external evidence used to decide; kept only while the milestone that cites it is live | Status, dispositions, the decision itself (that belongs to a plan, ADR or owner ruling) |
| Audit | `.ai/audit/` | Findings and validated findings captured at a stated revision, retained only while a live milestone or open task still needs them | Edits made to reflect later fixes; dispositions live in tasks and reports |
| Phase refinement runs | `.ai/audit-phases-refinement/{YYYY-MM-DD}-{HHMM}/`, the `RUN` directory defined by [the refinement workflow](../../.agents/skills/audit-phases-refinement/references/workflow.md); an existing run is never reused or extended, so a later run takes a new timestamped directory and adds `-{n}` when that timestamp is taken | Per-run phase analysis (`00-source.md`, `01-conformance.md`), the researcher pass (`02-recommendation.md` and the coverage lenses), and the run's validated set-level report (`coverage/15-set-validation.md`) | Edits to a phase's own `findings.md`, live milestone status, task statuses |
| Scratch | `.ai/tmp/` | Agent lane reports, briefs, throwaway measurements; never outlives the milestone that produced it | The only copy of a durable fact, anything a `docs/` page links to |
| Product documentation | `docs/` | Product behavior, contracts, schemas, runbooks, standards; the hub is [../README.md](../README.md), the specification is [../SPEC.md](../SPEC.md) | Milestone status, task registers, plan ordering |
| Decision records | The ruling register at [decision-register.md](decision-register.md) is the primary home for a ruling; `docs/90-adr/adr-NNN-<title>.md` holds only a decision that needs a full argument, for example [ADR-005](../90-adr/adr-005-session-lifetime-and-withdrawal.md) | One ruling, the alternative it rejected, its status and its consequence, plus context when the record carries a full argument; in the register that is one row under its block, never deleted | Rewriting or deleting a register row instead of superseding it, edits after acceptance to an ADR, several decisions in one row or file, a plan or a status table, milestone status |

Three separation rules follow from the table and override convenience:

- A roadmap never repeats task statuses. Task state is read from `.ai/tasks/todo/*.yaml` through `roadmap_milestone`; the registry does not store membership either.
- The roadmap never asserts product behavior. Behavior belongs to `docs/`; a track document may link to it and must not paraphrase it.

### Current state

Verified in this worktree on 2026-12-08; the items below are migration debt, not permissions to keep two homes.

- Legacy milestone tables still live inside older plans under `.ai/plans/`, for example `.ai/plans/codex/theiss-roadmap.md`; retiring them is the remaining migration step, and until it is done those plans are not roadmap authority.
- `.ai/tasks/validation/` exists; it was created by the first consolidated report, and each report is deleted with the milestone it accepted.
- 2 task files under `.ai/tasks/done/` still carry a `status` other than `done`: `187-verify-ingestion-fast-paths-adoption_DONE.yaml` and `251-add-read-only-dependency-maintenance-workflow_DONE.yaml`, both `pending`. The residue is deliberate, not pending cleanup. `251` serves `M03`, which is `blocked`, and records a `codex_rework` whose proposal-report criterion is still unmet; `187` records a `handoff:` to a fresh verification session and an unexecuted Linux-suite and managed-import gate. Rewriting either file to `done` would misstate the record. Retention does not extend their life past acceptance: the acceptance pass deletes the `done/` files of the milestone it accepts.

## Milestone lifecycle

The closed vocabulary is `planned | in-progress | blocked | accepted | superseded | archived`, and `.ai/roadmap.yaml` is the only file allowed to carry it. Only `accepted`, `superseded` and `archived` are terminal for planning purposes.

| Transition | Who may perform it | Evidence required | File changes |
| --- | --- | --- | --- |
| create → `planned` | A planner proposes | A new `id` (never reused), a track, a title and `accepts_when` criteria | Row added to `.ai/roadmap.yaml`; maintainer accepts the proposal |
| `planned` → `in-progress` | Implementor or tech lead, when first work is dispatched | At least one open task naming the milestone and a `plan` path that exists | `status`, `owner`, `plan`, `review_by` in `.ai/roadmap.yaml` |
| `in-progress` → `blocked` | Whoever discovers the block | `blocked_by` naming the exact missing research or implementation input and its owner | `status` and `blocked_by` |
| `blocked` → `in-progress` | Whoever lands the prerequisite | The named input now exists at a pinned revision | `status`; `blocked_by` removed |
| `in-progress` → `accepted` | A validator or the maintainer, at an acceptance gate | Every `accepts_when` item proven in a validation report at a pinned revision, with the evidence named per item | `status: accepted`; archive row written with the acceptance commit; then, in the same pass, deleted: the plan or plans that produced the milestone, the research they or the milestone cite, its `done/` task files, its validation and lane reports, its audit findings and its `.ai/tmp` scratch; the same pass rechecks the register rows for the milestone and records any new ruling the work produced |
| `accepted` → `archived` | Maintainer or validator | The archive row exists, names the acceptance commit, and no artifact of the milestone remains outside it | `status: archived`; the archive row is the milestone's only record |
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
- A `done/` task carries `status: done`. Moving the file without the field leaves the only state a reader can trust wrong. The existing queue is not uniform: 2 files still declare `pending`, one recording a `handoff:` to another owner and an unexecuted gate, the other an unmet acceptance criterion under a `blocked` milestone, so normalizing them to `done` would misstate the record (see Current state).
- Priority uses its own vocabulary: `critical` maps to `high`, `major` to `high` when it touches a contract or behavior and to `medium` otherwise, `minor` to `normal`. An advisory never becomes a task without an owner decision.
- A commit that completes a task names the task id and its milestone in the subject or the body. When the change encodes a decision, the commit body states it or the rejected alternative — scoped to local rationale, because a decision that constrains future work goes to [the register](decision-register.md) before acceptance, not into the commit alone (see [Decision records](#decision-records)).
- That naming is the trace. The task file is deleted at acceptance, so the commit is the only surviving pointer from the code back to the work that produced it; a commit that names nothing leaves the trace recoverable only by archaeology, and a commit whose message names only files and a verb is a defect a validator may reject.
- The template lacks `executor`, `verification_owner` and `validate_gate`, although current `todo/` files carry them. Either the template gains them or the queue drops them; open decision.

## Plan authoring

This subsection is the contract a plan is held to. Field schemas stay with their artifacts — `.ai/roadmap.yaml` for a milestone, `.ai/tasks/templates/task_template.yaml` for a task — and are not copied here.

1. Content: the plan states the order the work happens in, what depends on what, the choices already fixed, the limits the work must respect and the criteria that end it. It never carries task status, a roadmap table, milestone state or a status column. A table that carries classification, priority or ordering is allowed; what is forbidden is row-level state — a `Status` column, a per-row done state or a milestone status.
2. Milestone: the milestone the plan serves is registered in `.ai/roadmap.yaml` with `accepts_when` and `review_by` by the time the plan is dispatched. A plan that serves no milestone says so in its header.
3. Decisions: a choice that constrains future work gets a row in [the decision register](decision-register.md) before acceptance; a rationale local to that work stays in the commit body.
4. Tasks: every task the plan will produce names the evidence that proves it and the checks that produce that evidence. A task that cannot name its evidence is not ready to dispatch.
5. Home: the plan links this section instead of restating the lifecycle or copying these rules.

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

The procedure is the [validate-implementation skill](../../.agents/skills/validate-implementation/SKILL.md) with [its findings and tasks reference](../../.agents/skills/validate-implementation/references/findings-and-tasks.md), which keeps verdicts and gates and hands rework to [plan-tasks](../../.agents/skills/plan-tasks/SKILL.md) as the task-authoring skill; this section only fixes the vocabulary a maintainer reads.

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

A finding holds only for the revision it was observed at; a moved revision is re-based or re-run. The same claim seen on two axes stays two findings sharing one `root`, never one merged row. A finding that fails rework twice goes to the owner with its evidence. Consolidated reports live in `.ai/tasks/validation/`; lane reports stay in `.ai/tmp/validate-impl/<batch>/` under the session's working tree, never the main checkout when the work happens in a worktree (see [worktree-development.md](../11-guides/worktree-development.md)), and are referenced, not pasted. Both the consolidated report and the lane reports it cites are deleted when the milestone is accepted.

## Retention and hygiene

Development history is not an asset. What matters is current and future work, together with the reasoning that still justifies it. The retention window is therefore the life of the milestone, and validation is the deletion trigger: a milestone artifact lives while its milestone is `planned`, `in-progress` or `blocked`, and is removed when the milestone reaches `accepted`. Decision records have no milestone and no window; the rule for them is in [Decision records](#decision-records).

| Rule | Effect |
| --- | --- |
| Retention window | A milestone artifact lives exactly while its milestone is `planned`, `in-progress` or `blocked`. Reaching `accepted` ends it, and nothing extends it. |
| Deleted at acceptance | The plan or plans that produced the milestone; every research record they or the milestone cite; the milestone's `done/` task files; its validation reports and lane reports; audit findings that exist only to justify it; its scratch under `.ai/tmp`. The pass is performed now, not scheduled for later. |
| What survives | One row per accepted milestone in `docs/roadmap/archive/<year>.md`, holding the `id`, the title, the acceptance date and the commit or revision that proves acceptance — nothing else. Product documentation, the code and the decision records below survive too, because they describe the system that exists rather than the work that produced it. |
| Why deletion is safe | Git history is the only archive. A deleted artifact stays recoverable from the acceptance commit recorded in the archive row, so deletion is not loss of evidence; it moves the evidence into the one place built to keep it. |
| Who deletes, and when | The Tech Lead or the validator who accepted the milestone, at the acceptance gate, as the last step of the same review. A newly accepted milestone with leftover artifacts is a defect, not a follow-up. |
| Never deleted | Open and planned work and the task queue that serves it; decision records — the ruling register at [decision-register.md](decision-register.md) and the ADRs under [`90-adr/`](../90-adr/) that carry a full argument; product documentation; and the toolchain. |
| Lane and gate reports | Kept only while the consolidated report that cites them is live; both go with the milestone. |
| Scratch without a live milestone | A `.ai/tmp` entry older than 14 days that no live plan, milestone or open task needs is purgeable. The earlier inventory proposed 30 days; 14 is the figure recorded here. Scratch is never linked from `docs/`. |
| Orphan rule | An artifact other than a decision record that has no live milestone, which nothing links to and nothing cites, is a deletion candidate outside the acceptance pass as well; it is never the only copy of a durable fact. |
| Staleness | A `review_by` date in the past while the code moved is a finding, not a cosmetic warning. |

Deletion at acceptance is not a judgement call about value. The milestone's own archive row is what a later reader needs, and every other artifact of it was working state that `git log` still holds. Keeping one because it looks useful would create a second record of past work and a second thing to keep true; the policy therefore treats any such leftover as a defect in the review that accepted the milestone.

### Decision records

A decision record answers "why this and not the obvious alternative" for a choice that constrains future work, and no commit can answer that question for such a choice, because the rejected alternative there was never code.

The class is kept, not the individual ruling: an ADR under `docs/90-adr/` or a row in [the register](decision-register.md) stays after acceptance even when its ruling no longer constrains current code, because what it preserves is the choice and the road not taken, not a live dependency. The register lives under `docs/00-overview/` as product documentation rather than as a plan; the acceptance pass deletes the plans of the milestone and leaves the register untouched.

Three rules keep the register usable as evidence. A decision that constrains code or operations gets one row at the moment it is taken, together with the alternative it rejected, because the rejected alternative is lost as soon as the session that weighed it ends. A validation rechecks every row the reviewed work touches and flags any row the code now contradicts, naming its id in the finding instead of rewriting the row. A ruling is changed only by adding a superseding row that names the ruling it replaces, so the register never loses a decision and never hides one that was overtaken.

The boundary that keeps this from becoming a loophole: a decision record holds one ruling with the alternative it rejected and the consequences. It is not a place to file a plan or a status table, and a "decision" that merely restates an implementation step belongs in the commit that implements it, not in the register.

Two homes divide the class by reach, not by importance:

- A decision belongs to the register when it constrains future work: a product rule, a numeric policy such as a volume budget, a published contract, a layering or ownership boundary, a retention window.
- A local rationale stays in the commit body: why this helper, why this ordering, why this test shape.
- Integration preserves the source branch's commits: `worktree-finish` rebases them onto the target and fast-forwards, so the branch's commits and their messages survive as written. Commit history is not the record of decisions — the register is — but it stays the readable sequence of the work, and a squash merge is not used. The acceptance commit still names the task and the milestone, because after the acceptance purge that commit is the only route from the code back to the work.
- The register is not a log of every change and must not grow into one. A row that would describe an implementation step rather than a constraint belongs in the commit.

## Checks

`.\Makefile.ps1 roadmap-check` is the single check over the registry, the task queue, the human roadmap and the Markdown under `.agents/skills/**`, and `.\Makefile.ps1 roadmap-render` regenerates the `Now` block in [ROADMAP.md](../ROADMAP.md). Both targets are thin wrappers over `.ai/tools/roadmap.py`, which implements the `check` and `render` commands. The `ci-config` job of [`.github/workflows/ci.yml`](../../.github/workflows/ci.yml) runs the check in its `Roadmap contract` step, `pwsh -NoProfile -File ./Makefile.ps1 roadmap-check`; measured in this worktree on 2026-12-08 it took about 2.4 seconds, starts no service, and is part of a normal run rather than a manual acceptance-time step. It prints one `[FAIL] <check>: <detail>` or `[WARN] <check>: <detail>` line per finding, then `verdict: <n> fail, <m> warn (exit <code>)`. Exit `0` means no FAIL (warnings are printed and tolerated), `1` means at least one FAIL, `2` a usage or environment error. The module also scans `.ai/tasks/plan/` when it reads open tasks, although the queue is `.ai/tasks/todo/` and `.ai/tasks/done/` only and `plan/` currently holds no task file. Its contract:

| Outcome | Conditions |
| --- | --- |
| Fail (blocking) | Missing, unparsable or structurally unusable `.ai/roadmap.yaml` (not a mapping, no `milestones` list, an entry that is not a mapping or lacks `id`, a non-mapping `tracks`); a milestone `id` that repeats; a `status` outside the closed vocabulary; a `blocked` milestone without `blocked_by`; an `accepted` or `archived` milestone that appears in the `Now` block; a milestone with no `track`, a `track` absent from the registry's `tracks` mapping, or a mapped track document that does not exist; an open task whose `roadmap_milestone` names no registry row; two task files sharing one numeric prefix across `todo/`, `plan/` and `done/`; a `Now` block that differs from what `render` produces, or missing `Now` markers; a relative link in `docs/ROADMAP.md` or `docs/roadmap/**/*.md` that resolves to no file or anchor; a roadmap document linked from neither `docs/ROADMAP.md` nor another roadmap document; a relative link or heading anchor in a Markdown file under `.agents/skills/**` that resolves to no file or heading |
| Warn (non-blocking) | `review_by` elapsed or not an ISO date; a `done/` task whose `status` is not `done`; a `.ai/tmp` entry older than 14 days that no tracked file references |

The table states only what the module implements. A required `title` or `accepts_when`, a `superseded_by` key for a `superseded` milestone, the existence of a `plan` path, an `in-progress` milestone with no open task, and a track-file status row are dropped rather than marked as planned: the check does not verify them, and this section promises nothing it cannot keep. Open decision: where the check's reference page lives (proposed under `docs/99-reference/`); this section links to that page once it exists.

## What a skill must not do

- Do not restate this lifecycle, the artifact table or the status vocabulary in skill text; link here.
- Do not store task or milestone status in a skill, command or session note, including "living roadmap" prose.
- Do not create a second roadmap, in `.ai/plans/`, in `docs/`, or in a chat-owned file.
- Do not mint a plan that acts as a task register: no task status columns or row-level state tables in plans.
- Do not change milestone state by any route other than `.ai/roadmap.yaml` and the views generated from it.
