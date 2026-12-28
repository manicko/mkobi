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
| Only the present is kept | History is not an asset. Acceptance deletes the artifacts that produced a milestone; what remains is one archive row naming the commit that proves acceptance, plus the decision records the retention rule protects (see Retention and hygiene). The objective ledger is the one exemption beyond those: what was promised and how it ended is a present-tense obligation — a live commitment while it is active, and the record a later decision cites once it has closed — so an objective record and its evidence are never deleted with the milestone that delivered them. |

## Artifacts and their single owners

| Artifact | Home | Owns | Must never contain |
| --- | --- | --- | --- |
| Human roadmap entry point | [ROADMAP.md](../ROADMAP.md) | Track list, links to track documents and the archive, the generated `Now` block, the gate diagram | Hand-edited status inside the generated block, acceptance rationale, task statuses, plan prose |
| Track documents | `docs/roadmap/<track>.md` | Per-track purpose and scope, a pointer to the track's registry row, the plan pointer while the plan exists, and the generated roadmap view. Navigation only: what the milestone is, and where its state and its conditions are read | A milestone-status, owner, acceptance-condition or task-status mirror, a second roadmap or status table, behavior detail owned by domain docs, a plan pointer that outlives the artifact it names |
| Accepted milestone index | `docs/roadmap/archive/` (per-year files, for example [2026.md](../roadmap/archive/2026.md)) | One row per accepted milestone: `id`, title, acceptance date, and the commit or revision that proves acceptance. It is the only record of accepted work that outlives the milestone | Evidence links to plans, research or task files, narrative, live status, reopenings |
| Machine milestone registry | `.ai/roadmap.yaml` — it stays with the work state under `.ai/`, while the roadmap views under `docs/roadmap/` are generated or mirrored from it; the registry is data, not a domain document | The closed milestone vocabulary, `id`, `track`, `title`, `status`, `owner`, `plan`, `review_by`, `blocked_by`, `accepts_when` | Task membership or task statuses (derived from task files), design prose |
| Plans | `.ai/plans/`, excluding the decision records under `.ai/plans/decisions/`, which are not plans; the primary register is [decision-register.md](decision-register.md) | Execution order, decisions, constraints, acceptance criteria, gate definitions for one batch or milestone; working space that ends at acceptance; the contract is [Plan authoring](#plan-authoring) | Task statuses, a roadmap table, milestone state |
| Objective ledger | `.ai/objectives.yaml` — the only objective home; the schema is the typed loader at [`.ai/tools/planning_state.py`](../../.ai/tools/planning_state.py) and the lifecycle contract is [Objective lifecycle](#objective-lifecycle) | The original statement, the owner, the scope, the criteria and their per-criterion evidence, the `product`/`maintenance` classification and its justification, the continuation facts that cannot be derived, the outcome state and the closure disposition | Task membership, which is derived from each task's `objective:` field; a roadmap table; a status board; milestone state; a plan or a report |
| Task queue | `.ai/tasks/todo/`, `.ai/tasks/done/` | One task per file: `status`, `roadmap_milestone`, `objective`, `depends_on`, acceptance criteria, the evidence the task must produce, and the `closure` block once it ends; a `done/` file stays only until its milestone is accepted. A task is also the unit of an execution batch: `type: batch` marks the parent, `batch_parent` marks a member, membership is derived from that child reference and never stored as a `children` list, and `batch_context` on the parent is the only home of the shared context (see [Execution batches](#execution-batches)) | Milestone state, roadmap tables, findings that belong to a validation report, a member list on a batch parent, a second membership store |
| Validation reports | `.ai/tasks/validation/` | The consolidated verdict, findings, gates executed, tasks reopened or created; deleted with the milestone it accepted | Source edits, roadmap edits, rewritten task requirements |
| Research | `.ai/research/` | Options, measurements and external evidence used to decide; kept only while the milestone that cites it is live, because acceptance deletes the report. The durable disposition of a research finding is the objective record or the task record, never the report | Status, dispositions, the decision itself (that belongs to a plan, ADR or owner ruling), the only surviving copy of a finding's disposition |
| Audit | `.ai/audit/` | Findings and validated findings captured at a stated revision, retained only while a live milestone or open task still needs them | Edits made to reflect later fixes; dispositions live in tasks and reports |
| Phase refinement runs | `.ai/audit-phases-refinement/{YYYY-MM-DD}-{HHMM}/`, the `RUN` directory defined by [the refinement workflow](../../.agents/skills/audit-phases-refinement/references/workflow.md); an existing run is never reused or extended, so a later run takes a new timestamped directory and adds `-{n}` when that timestamp is taken | Per-run phase analysis (`00-source.md`, `01-conformance.md`), the researcher pass (`02-recommendation.md` and the coverage lenses), and the run's validated set-level report (`coverage/15-set-validation.md`) | Edits to a phase's own `findings.md`, live milestone status, task statuses |
| Scratch | `.ai/tmp/` | Agent lane reports, briefs, throwaway measurements; never outlives the milestone that produced it | The only copy of a durable fact, anything a `docs/` page links to |
| Product documentation | `docs/` | Product behavior, contracts, schemas, runbooks, standards; the hub is [../README.md](../README.md), the specification is [../SPEC.md](../SPEC.md) | Milestone status, task registers, plan ordering |
| Decision records | The ruling register at [decision-register.md](decision-register.md) is the primary home for a ruling; `docs/90-adr/adr-NNN-<title>.md` holds only a decision that needs a full argument, for example [ADR-005](../90-adr/adr-005-session-lifetime-and-withdrawal.md) | One ruling, the alternative it rejected, its status and its consequence, plus context when the record carries a full argument; in the register that is one row under its block, never deleted | Rewriting or deleting a register row instead of superseding it, edits after acceptance to an ADR, several decisions in one row or file, a plan or a status table, milestone status |

Three separation rules follow from the table and override convenience:

- A roadmap never repeats task statuses. Task state is read from `.ai/tasks/todo/*.yaml` through `roadmap_milestone`; the registry does not store membership either.
- The roadmap never asserts product behavior. Behavior belongs to `docs/`; a track document may link to it and must not paraphrase it.
- A milestone acceptance claim never restates an objective criterion. A claim that represents one is the reference `Cn · OBJ-NNN/Cn - <handle>` — the claim's label, the qualified identity of the criterion it obliges, and a short stable handle — and never a copy of the criterion's text, which stays in the ledger. A genuine milestone-wide obligation would carry a stable id of its own, never a positional `item-N`; no such claim exists today, so every live claim is a reference.

### Current state

Verified in this worktree on 2026-12-08, except the `done/` count, which is measured and dated in its own entry; the items below are migration debt, not permissions to keep two homes.

- Legacy milestone tables still live inside older plans under `.ai/plans/`, for example `.ai/plans/codex/theiss-roadmap.md`; retiring them is the remaining migration step, and until it is done those plans are not roadmap authority.
- `.ai/tasks/validation/` exists; it was created by the first consolidated report, and each report is deleted with the milestone it accepted.
- The `done/` queue is not uniform, and the number of exceptions is not stable. At revision `dce5d07d` on 2026-12-12, `uv run --no-sync python .ai/tools/roadmap.py check` reports `0 fail, 64 warn`, every warning of class `done-status`: 64 of the 104 records in `.ai/tasks/done/` declare a status other than `done`. The figure is quoted with the command and the revision that measured it because it moves: the bootstrap baseline was 62, and every task closed under the legacy byte-identical move adds one. These records are a defect of the old closure rule rather than residue worth preserving — the rule made the move and the `status` field two statements of one fact, so a reader could not tell which one was true — and [Closure](#closure) replaces it. Task 389 makes closure state-bearing and task 395 classifies every legacy closure from git evidence; until then a file whose terminal state cannot be proven keeps a visible non-terminal marker instead of an invented `done`.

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

## Objective lifecycle

`.ai/objectives.yaml` is the only objective state, and the typed loader refuses a record that is off the canonical shape. An objective is admitted before discovery and outlives the milestone that delivers it, so this section fixes the five states, who may write each, and what ending one requires.

| State | What the record must carry | Who may write it |
| --- | --- | --- |
| `active` | No `result` and no `disposition`; `statement`, `owner`, `milestone`, `kind`, `scope`, `criteria` and `sources` stand as admitted | The planning procedure, at admission only |
| `achieved` | A `result` with a `summary` and one `evidence` entry per mandatory criterion, each naming `criterion`, `path`, `revision` and `observed`; a `disposition` with `decided_by`, `decided_at` and `rationale` | An independent validator or the maintainer, at a gate |
| `deferred` | A `disposition` with `reentry_when` and `review_by` beside `decided_by`, `decided_at` and `rationale` | An independent validator or the maintainer, at a gate |
| `rejected` | A `disposition` with `decided_by`, `decided_at` and a `rationale` stating what was refused and why | An independent validator or the maintainer, at a gate |
| `superseded` | A `disposition` with `successor` naming an objective the ledger holds, and a successor chain that forms no cycle | An independent validator or the maintainer, at a gate |

Four invariants hold across the table:

- No terminal state follows from task completion. A finished task, a delivered milestone or a green check never implies `achieved`; the ledger changes only by an authorised write, at a gate.
- No self-acceptance. The actor that implemented the work reports evidence and does not write `achieved`, exactly as it does not accept its own milestone.
- A deferral is bounded. A `deferred` objective carries `reentry_when` and `review_by`, so it keeps an owner, a condition that reopens it and a date a reader can hold it to; the loader refuses one without both.
- A supersession is acyclic. A `superseded` objective carries a `successor` that exists in the ledger, and the chain must not loop; the loader fails both a missing successor and a cycle.

Admission follows four rules:

- The id is a global `OBJ-NNN` sequence, never reused and independent of finding ids, and the `statement` is copied verbatim from the source that asked for it. Neither is paraphrased later.
- A null `milestone` is admissible only when `milestone_authorisation` records the authorisation; the loader refuses a null milestone without that note and refuses the note on a milestone-bound objective.
- `kind` is `product` or `maintenance`. `maintenance` requires `maintenance_justification` and `product` must not carry one, so a routine-maintenance objective cannot be admitted as an unexplained catch-all. A routine-maintenance task that serves no objective states that classification and its justification in its own record.
- Membership is derived. A task's `objective` names one or more `OBJ-NNN` ids; the field accepts a string or a list and normalises to a tuple, so one task may serve two objectives and the ledger stores no task list.

Amendments are attributed and append-only. An entry in `amendments` names its `actor`, `date` and `rationale`, and it never rewrites `statement`, `owner`, `milestone`, `kind`, `scope`, `criteria` or `sources`; a legacy entry names the `field` it authorises, while a criterion replacement has the shape [Criterion amendments](#criterion-amendments) fixes. A weakened criterion stays visible as an amendment instead of becoming indistinguishable from the criterion originally admitted.

Continuation is the only stored work state. Ready work is derived from the task graph, so `continuation` holds only what cannot be derived: `kind` (`planned_stage`, `pending_decision`, `blocker` or `acceptance_gate`), `title`, `owner`, the field its kind requires (`trigger`, `decision_request` or `missing_input`) and an optional `due`. The loader refuses a continuation that lacks what its kind requires.

Retention follows from the exemption in [Purpose](#purpose): an objective record, its `result` and its `disposition` survive the milestone that delivered it, a `deferred` objective stays visible for review after its milestone is archived, and the archive's receipts block keeps its retired task ids resolvable (see [Retention and hygiene](#retention-and-hygiene)).

### Criterion amendments

An admitted criterion keeps its `Cn` id and its admitted text for the life of the objective; nothing edits `criteria`. A change is an append-only entry in the objective's `amendments`, and [`AM-1`](decision-register.md#process-and-toolchain) is the ruling every rule in this subsection applies. A replacement names the `criterion` it targets, the complete `replacement` text, the `actor`, the `date`, the `rationale`, a `classification` of `clarifies`, `strengthens` or `weakens`, the **`change_class`** it belongs to, and the `authority` it rests on. The change class is one of the four the authority policy declares — `inside-approved-scope`, `product-intent`, `mandatory-scope-expansion` or `obligation-removal` — and it is a field of its own: `field` keeps its one existing meaning, authorisation to reduce or defer mandatory scope, so a replacement carries no `field`, and recording a class never turns a criterion replacement into a scope reduction. A replacement written before the field existed carries none and keeps the unchanged-scope class, the only value the mechanism has ever supplied; a value outside the four is refused with a finding naming the field and the permitted values.

The `authority` is the **instrument**, never the approving role: a decision-register row such as `AM-1` or `EB-1`, an architecture decision record, or an explicit owner authorisation. `approved_by` is the **role** that approved the change, and only that role is put to the authority policy, so a role written in `authority` authorises nothing and an instrument in place of one is refused.

The **effective** text is derived from the approved history in ledger order, never by date: only an entry in state `approved` moves the text, and the last approved replacement for that criterion wins. A proposal is not an approval. A proposal records `state: proposed`; an approval names its `approved_by` and `approved_at`, needs the proposal it approves, and the proposer never supplies the approval as well.

Authority follows the classification and the recorded change class: a planner proposes; a validator may approve a clarification or a stronger verification inside the approved scope; **maintainer approval is mandatory** for a weakening and for every change whose recorded class is `product-intent`, `mandatory-scope-expansion` or `obligation-removal`, and a scope authorisation names the criterion it covers. Because the requirement follows the recorded class rather than the label, a change labelled `clarifies` that records an obligation removal cannot be approved by a validator. A proposal or approval is refused on an `achieved` objective until it is reopened and the affected criterion revalidated, because its recorded evidence proves the text that was admitted rather than the text a replacement would put in force. The matrix is held once, in the leaf [`planning_authority.py`](../../.ai/tools/planning_authority.py), keyed `(classification, change_class)`; [`planning_acceptance.py`](../../.ai/tools/planning_acceptance.py) re-exports it as the gate's seam, and the loader, the acceptance gate and the `amend` CLI all ask that one policy with the class the amendment records — never with one the caller supplies. The entry's shape is enforced by [`planning_state.py`](../../.ai/tools/planning_state.py). This subsection names the policy and copies neither.

## Task lifecycle

The template is the schema: [task_template.yaml](../../.ai/tasks/templates/task_template.yaml). Fields that change how work moves:

| Field | Why it matters |
| --- | --- |
| `id` | Stable and never reused; the anchor for findings, reports and archive references |
| `type` | The declared kind of work: `implementation`, `verification`, `operational`, `research`, `documentation`, `audit`, `bugfix` or `batch`. A `batch` value makes the record a batch parent (see [Execution batches](#execution-batches)); an absent or unrecognised value is a warning during the compatibility window rather than a refused record |
| `status` | The only task state. Open: `pending`, `in-progress`, `blocked`. Terminal: `done`, `accepted`, `superseded`, `archived`, `cancelled`. One live file still spells `in_progress` with an underscore, which the loader reports as a spelling warning in favour of the hyphenated form |
| `roadmap_milestone` | The only join to the registry; without it the task contributes to no milestone |
| `objective` | The `OBJ-NNN` objective or objectives the task serves, as a string or a list normalised to a tuple; membership is derived from it, so the ledger keeps no task list |
| `risk` | The declared risk level, which sets the review depth and whether a research gate must precede dispatch |
| `depends_on` | Execution order; a dependent task is not dispatched before its prerequisites |
| `batch_parent` | The one batch parent a member belongs to, and the only join between them; absent on an independent task and on a parent, where its absence is the ordinary case and not a finding (see [Execution batches](#execution-batches)) |
| `source_reference`, `source_section`, `source_findings` | Ties the task to the plan, audit or validation report that asked for it |
| `files` with `targets` | Module, symbol or path targets, never line numbers |
| `acceptance_criteria` | Observable behavior plus the evidence required to accept |
| `tests_to_run` | Commands from `.ai/context/commands.md` |
| `out_of_scope` | The adjacent findings the task deliberately does not fix |
| `documentation_impact` | `affected` — one `{path, action}` per document the task changes — or a `no_impact_reason`; a task with neither is incomplete |
| `closure` | How the task ended and what proves it (see [Closure](#closure)) |
| `research_verdict` | For research and audit work, the verdict the finding supports: `go`, `go-with-changes` or `no-go` |
| `residual_items` | For research and audit work, one `{id, disposition, owner?, detail?}` per material finding, so ending the task relocates a finding instead of dropping it |

Rules:

- Status lives in the task file, not in the directory name and not in a plan. The directory records where the task is queued; `roadmap_milestone` records which milestone it serves.
- One finding maps to one task. Unrelated findings are never bundled, and a task never carries two findings that a maintainer would accept or reject separately.
- Reopen before create: search `.ai/tasks/todo/` and `.ai/tasks/done/` by path, symbol and title; amend an open task by adding the finding id, evidence and criterion; when a done task covers the gap, create a task that cites the done id and says why the result is insufficient; create a new task only when nothing names the affected path or symbol.
- A `done/` record carries a terminal `status` and a `closure` block. A record moved without its state is a `done-status` warning until the compatibility window closes and a blocking invariant after it (see [Closure](#closure) and [Checks](#checks)).
- Priority uses its own vocabulary: `critical` maps to `high`, `major` to `high` when it touches a contract or behavior and to `medium` otherwise, `minor` to `normal`. An advisory never becomes a task without an owner decision.
- A commit that completes a task names the task id and its milestone in the subject or the body. When the change encodes a decision, the commit body states it or the rejected alternative — scoped to local rationale, because a decision that constrains future work goes to [the register](decision-register.md) before acceptance, not into the commit alone (see [Decision records](#decision-records)).
- That naming is the trace. The task file is deleted at acceptance, so the commit is the only surviving pointer from the code back to the work that produced it; a commit that names nothing leaves the trace recoverable only by archaeology, and a commit whose message names only files and a verb is a defect a validator may reject.
- The template declares the keys the live queue already carries in its "fields in use beyond this template" block: `executor`, `verification_owner`, `validate_gate`, `ownership`, `amendments`, `research_gate`, `deliverables`, `unblocked`, and `blocked_by` as a string or a list. Accepting them by name is not admitting them to the schema; which of them become typed fields stays an open decision.

### Execution batches

A batch is a coordinated execution **and acceptance** boundary expressed inside the task schema. It is not an objective, a registry, a plan or a status: `type: batch` marks the parent, `batch_parent` marks each member, and `status`, `closure`, `executor` and `objective` keep their ordinary meaning and their ordinary writers. Children may close `done` independently; the parent's `done` is the integrated acceptance of the whole set. The ruling, the alternatives it rejected and its consequences are [`EB-1`](decision-register.md#process-and-toolchain); nothing below restates them.

**Membership.** Membership is derived from `batch_parent` and stored nowhere else: one parent per member, no list of members on the parent, and no second store that could disagree. A member names at least one objective, its objective set is a subset of its parent's, and the members together cover every objective the parent declares. Nesting is refused, so a record that is a member is never itself a batch. A batch is never the default: a decision cycle — work that must be decided together and accepted as one outcome — is a batch, while independent work stays a set of independent tasks, and no existing record acquires the fields.

**Three boundaries, three edge classes.** Decomposition (objective → task) says who may author the work and is unchanged. Execution (parent → member) is orchestration: one entry point, one shared context and one coordinator, and it is not a dependency. Acceptance (the parent's closure) is the integrated verdict on the whole set. Membership therefore adds no scheduling edge. Scheduling lives only in `depends_on`; an external prerequisite attaches to the parent, never to a member; a member's prerequisites are its siblings; and a parent and its own member may not depend on each other in either direction, because either edge would turn orchestration into a scheduling loop.

**Dispatch.** The parent is the sole external entry point. A request that names a member resolves to its parent, no member is ever offered as an independent next action, and the parent enters `in-progress` when execution starts rather than when it becomes eligible. Global readiness treats the parent as one dispatchable node; internal readiness answers the sibling order inside an executing batch. The two answers are separate, so a parent may be externally blocked while its members are internally ready, and a `pending` parent — not yet dispatched — has no internally ready work at all.

**Integrated acceptance.** The parent closes `done` only when every member is terminal, every parent acceptance criterion is mapped to evidence by stable position (`AC1`…`ACN`), an independent Validator — `closed_by`, never the batch `executor` — accepts at a pinned revision, a durable validation report under `.ai/tasks/validation/` is cited, every research or audit member is disposed, and a cancelled member is covered by an `AMENDMENT:` authorisation. A research `no-go` rejects the approach, not the objective.

**Release and retention.** A dependent is released only by the parent's accepted closure, never by a member's completion, and a cancelled member satisfies none. At acceptance the archive records a receipt for the parent **and for each member**, so a retired member id still resolves for its dependents, and the purge is refused unless the objective record already carries the integrated evidence at a pinned revision (see [Retention and hygiene](#retention-and-hygiene)).

**Roadmap.** The hierarchy is `Milestone → Objective → [Optional Batch Parent] → Task`, the R08 amendment of 2026-12-12 recorded as ruling [`EB-1`](decision-register.md#process-and-toolchain). The generated views distinguish membership, orchestration and scheduling, and the dependency graph carries no membership edge.

### Closure

A task that leaves the open queue records how it ended in a `closure` block. The move and the block do different jobs: **the move records implementation; the closure block records the terminal state and its evidence.** `todo/` and `done/` are queue locations rather than competing sources of truth, and a record whose status and location disagree is a defect the check reports as `done-status` now and refuses once the migration has run.

| Field | Meaning |
| --- | --- |
| `state` | The terminal state: `done`, `accepted`, `superseded`, `archived` or `cancelled` |
| `closed_by` | The actor that closed the record, named by role |
| `closed_at` | The date of the closure, ISO `YYYY-MM-DD` |
| `revision` | The commit or revision the evidence was observed at |
| `evidence` | One entry per proof: the command, report, path or commit that demonstrates the terminal state |

Research and audit tasks add two fields, because their outcome is a decision rather than a diff: `research_verdict` is `go`, `go-with-changes` or `no-go`, and `residual_items` lists one `{id, disposition, owner?, detail?}` per material finding, with `disposition` naming what happens to the finding rather than restating it.

That `disposition` value is a closed set, and each value obliges the entry to name the fields that make it checkable:

| `disposition` | What it means | What the entry must name |
| --- | --- | --- |
| `reopen <task id>` | The finding reopens a named task: amended in place when that task is open, cited by a new task that says why a closed task's result is insufficient | The task id |
| `new task` | The work is carried forward by a task | The target task id |
| `mapped_to_objective` | The finding is carried by an objective rather than a task | `OBJ-NNN` and the criterion it changes |
| `pending_decision` | An owner decision is open and nothing is authored against it | The decision request, the owner and what the answer unblocks |
| `verified_no_change` | The finding is verified and no further change is needed | The evidence and the revision it was observed at |
| `accepted_as_bound` | The finding is accepted as a bounded limit | The owner, the exact accepted wording and the report |
| `rejected` | The finding is refused | The authority, the rationale and the date |
| `bounded_deferred` | The finding is deferred with a route back | The owner, the re-entry condition and the review date |

A value outside this set is undisposed, and an undisposed material finding refuses a research or audit closure and blocks the objective or milestone gate. A link to a report, a sentence in chat or a task created without naming its finding is not a disposition. Authoring one is the [Residual disposition](../../.agents/skills/plan-tasks/SKILL.md#residual-disposition) procedure; the vocabulary is fixed here and its steps stay there.

Who writes it: the actor that owns the transition. An implementor closes `done` with the evidence that proves the work; an independent validator or the maintainer closes `accepted`; a maintainer or validator closes `cancelled` with the reason. No task writes `accepted` for itself, and a closure never follows from the file having moved.

A batch parent's `done` is not one task's verdict but the integrated acceptance of its whole set, and the closure helper every task move already runs refuses it until eight conditions hold: every member is terminal (`BATCH-MEMBER-OPEN`), every acceptance criterion is mapped to evidence exactly once (`BATCH-CRITERION-UNMAPPED`), the acceptor is not the batch `executor` (`BATCH-SELF-ACCEPTANCE`), a durable validation report is cited (`BATCH-VALIDATION-ARTEFACT-MISSING`), every research or audit member is disposed (`BATCH-MEMBER-UNDISPOSED`), no member verifies another member of the same executor (`BATCH-VERIFIER-NOT-INDEPENDENT`), each cancelled member is covered by an owner-authorised amendment (`BATCH-CANCELLED-UNAMENDED`), and no member is open after the parent recorded `done` (`BATCH-MEMBER-REOPENED`). The conditions themselves are stated once in [Execution batches](#execution-batches). The helper is the only writer-side gate, so no alternate route records a parent's `done`, and the same helper re-runs over the settled queue as `closure-state` (see [Checks](#checks)).

A closure that moves a task between queues also moves the generated roadmap: the `roadmap-tree` region of [`ROADMAP.md`](../ROADMAP.md) renders task state labels and counts. The re-render and the re-pin are one commit — regenerate the region and set `LIVE_REGION_SHA256` in [`tests/test_roadmap_render.py`](../../tests/test_roadmap_render.py) to the digest the renderer produces there, so the pin equals the region at the closing revision. The helper every task move already runs decides this at the verified commit and refuses a region whose digest differs from the pin with `RENDER-PIN-STALE`, naming both digests; a forgotten render, a render without its re-pin and a re-pin without its render all fail the move instead of a later suite.

Closure is an authorised lifecycle-only mutation. Only `status`, `closure`, `research_verdict`, `residual_items` and an appended `amendments` entry may change, and the writer verifies that the rest of the record is byte-identical: a criterion, a target, an acceptance-evidence line or an out-of-scope note cannot be edited in the same write that closes the task. An amendment is appended with its actor, date, rationale and the field it touches, never substituted for the text it changes.

`cancelled` is a terminal state like any other. It needs an authority, a reason and a date, and the source verdict when the closure answers a report. Deletion is never a cancellation mechanism: a removed task leaves no state, no reason and no id for a dependent to resolve, so an abandoned task is cancelled in place. A cancelled prerequisite never satisfies a dependent, and the archive receipts record the outcome so the id is retired with it.

## Plan authoring

This subsection is the contract a plan is held to. Field schemas stay with their artifacts — `.ai/roadmap.yaml` for a milestone, `.ai/tasks/templates/task_template.yaml` for a task — and are not copied here.

1. Content: the plan states the order the work happens in, what depends on what, the choices already fixed, the limits the work must respect and the criteria that end it. It never carries task status, a roadmap table, milestone state or a status column. A table that carries classification, priority or ordering is allowed; what is forbidden is row-level state — a `Status` column, a per-row done state or a milestone status.
2. Milestone: the milestone the plan serves is registered in `.ai/roadmap.yaml` with `accepts_when` and `review_by` by the time the plan is dispatched. A plan that serves no milestone says so in its header.
3. Decisions: a choice that constrains future work gets a row in [the decision register](decision-register.md) before acceptance; a rationale local to that work stays in the commit body.
4. Tasks: every task the plan will produce names the evidence that proves it and the checks that produce that evidence. A task that cannot name its evidence is not ready to dispatch.
5. Home: the plan links this section instead of restating the lifecycle or copying these rules.

### Working-environment lifecycle rule (future projects)

A plan, implementation or project that provisions development environments — branches, worktrees, agent sessions, Docker resources and temporary artifacts — MUST apply the lifecycle rulings recorded in [the decision register](decision-register.md): rows `DRL-1`–`DRL-5` under [Data retention and storage](decision-register.md#data-retention-and-storage) and `DRL-6`–`DRL-13` under [Process and toolchain](decision-register.md#process-and-toolchain). This rule creates no second copy of those rulings; they are cited by id and changed only by a superseding register row.

For a future project the mandatory engineering choice is the reusable generic mechanism at [`.ai/tools/docker_resource_lifecycle.ps1`](../../.ai/tools/docker_resource_lifecycle.ps1) with that project's own declarative resource, retention and budget configuration modelled on MKOBI's [docker/resource-lifecycle.json](../../docker/resource-lifecycle.json); MKOBI literals do not enter common logic, and native Docker Compose, BuildKit, Git, Worktrunk and OpenCode mechanisms are coordinated rather than reimplemented. The operational contracts, declarative schema and verification commands live in [worktree-development.md](../11-guides/worktree-development.md), [docker.md](../11-guides/docker.md), [docker-capacity.md](../11-guides/docker-capacity.md) and the read-only [audit-worktrees](../../.agents/skills/audit-worktrees/SKILL.md) skill; a plan states only its project-specific declarations and links these homes.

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

A finding holds only for the revision it was observed at; a moved revision is re-based or re-run. The same claim seen on two axes stays two findings sharing one `root`, never one merged row. A finding that fails rework twice goes to the owner with its evidence. Consolidated reports live in `.ai/tasks/validation/`; lane reports stay in `.ai/tmp/validate-impl/<batch>/` under the session's working tree, never the main checkout when the work happens in a worktree (see [worktree-development.md](../11-guides/worktree-development.md)), and are referenced, not pasted. Both the consolidated report and the lane reports it cites are deleted when the milestone owns them — a report is named for the milestone, or its path names no milestone and exactly one milestone claims it through its plan, a task's evidence source, a produced deliverable or the verification evidence a task closed on — while a report whose text merely names the milestone is retained and one another milestone is named for or claims is never disposed of.

**Evidence binds to the criterion, not to its wording.** A criterion is identified as `OBJ-NNN/Cn`, and an evidence row records that identity with `criterion_fingerprint`, the fingerprint of the effective text it proves; the rows are the objective's `result.evidence`, written at a gate, and no task status stands in for them. An amended criterion is never satisfied by evidence recorded before the amendment, however close the two texts read: a row whose fingerprint differs from the current effective text — or one that carries no fingerprint for an amended criterion — is stale. Staleness is a gate finding and a `WARN` in `check`, never a load refusal, because a recorded fact does not become unreadable when the requirement moves. Revalidation appends a row carrying the current fingerprint; it never rewrites the row that proved the earlier text, so both remain readable in the report.

## Retention and hygiene

Development history is not an asset. What matters is current and future work, together with the reasoning that still justifies it. The retention window is therefore the life of the milestone, and validation is the deletion trigger: a milestone artifact lives while its milestone is `planned`, `in-progress` or `blocked`, and is removed when the milestone reaches `accepted`. Decision records have no milestone and no window; the rule for them is in [Decision records](#decision-records).

| Rule | Effect |
| --- | --- |
| Retention window | A milestone artifact lives exactly while its milestone is `planned`, `in-progress` or `blocked`. Reaching `accepted` ends it, and nothing extends it. |
| Deleted at acceptance | The plan or plans that produced the milestone; the research records the milestone owns — one of its tasks names the record as its evidence source or produced deliverable, or its plan cites it and no other owner claims it — while another milestone's plan or task, a decision-register row or an ADR makes that owner the claimant and leaves the citation as provenance, never disposal; the milestone's `done/` task files; its validation, lane and audit reports it owns — a report is owned when its own path names the milestone as a whole token, or when its path names no milestone and exactly one milestone claims it through its plan, a task's evidence source, a produced deliverable or the verification evidence a task closed on, while a report whose text merely names the milestone is retained, a citation never transfers it, and one another milestone is named for or claims is never disposable by this one; an artifact a live consumer still cites is retained while the pass proceeds without it - an active or deferred objective, a task that is not terminal, or the plan of a milestone still inside the retention window - and its citation is never moved to make it disposable; a `done/` task file that clause retains keeps its file, and the receipts block still names its id, because a receipt describes the record it names: retirement keeps the id resolvable and never authorises reuse, and a reuse is refused unless the record is terminal with the receipt's own outcome (see the Record schema row); a file below a directory whose name carries the milestone's token as a whole token is disposable whatever its suffix, so an owned directory leaves in full rather than in part; its scratch under `.ai/tmp`. The pass is performed now, not scheduled for later. |
| What survives | One row per accepted milestone in `docs/roadmap/archive/<year>.md`, holding the `id`, the title, the acceptance date and the commit or revision that proves acceptance — nothing else, apart from the objective records and the receipts the next row protects. Product documentation, the code and the decision records below survive too, because they describe the system that exists rather than the work that produced it. |
| Objective exemption | An objective record in `.ai/objectives.yaml` — statement, owner, scope, criteria, per-criterion evidence, `result` and `disposition` — survives the milestone that delivered it, together with the archive's receipts block, which keeps its retired task ids resolvable. The exemption covers the record and the receipts and nothing else: not a plan, not a research report, not a `done/` task file. A `done/` record that a live consumer still cites is admitted by the retention rule in the row above, which keeps the file, and this exemption is never claimed for it: the receipt that names its id describes that retained record, which is why retention and reuse are different questions. A `deferred` objective stays visible with its owner, re-entry condition and review date after its milestone is archived. |
| Amendment history | An objective's `amendments` are retained outcome evidence with the record, not a milestone artifact: the history has no file of its own, it stays with the objective that carries it, and a cleanup that would delete it is refused. A replacement whose rationale cites an artifact as its evidence source keeps that artifact until the objective records the same evidence at a pinned revision. |
| Batch receipts and integrated evidence | An accepted batch is one deletion unit: the parent, every member and the reports they cite leave together, so a member never outlives its parent. The receipts block records the parent and every member id with its own terminal outcome, so a dependent on a retired member still resolves. The purge is refused when the parent's cited validation report has no evidence entry at a pinned revision in the objective record: the integrated outcome is never deleted with the batch that produced it (see [Execution batches](#execution-batches)). |
| Why deletion is safe | Git history is the only archive. A deleted artifact stays recoverable from the acceptance commit recorded in the archive row, so deletion is not loss of evidence; it moves the evidence into the one place built to keep it. |
| Who deletes, and when | The Tech Lead or the validator who accepted the milestone, at the acceptance gate, as the last step of the same review. A newly accepted milestone with leftover artifacts is a defect, not a follow-up. |
| Never deleted | Open and planned work and the task queue that serves it; decision records — the ruling register at [decision-register.md](decision-register.md) and the ADRs under [`90-adr/`](../90-adr/) that carry a full argument; product documentation; and the toolchain. |
| Lane and gate reports | Kept only while the consolidated report that cites them is live; both go with the milestone when it owns them. |
| Scratch without a live milestone | A `.ai/tmp` entry older than 14 days that no live plan, milestone or open task needs is purgeable. The earlier inventory proposed 30 days; 14 is the figure recorded here. Scratch is never linked from `docs/`. |
| Orphan rule | An artifact other than a decision record that has no live milestone, which nothing links to and nothing cites, is a deletion candidate outside the acceptance pass as well; it is never the only copy of a durable fact. |
| Staleness | A `review_by` date in the past while the code moved is a finding, not a cosmetic warning. |

Deletion at acceptance is not a judgement call about value. The milestone's own archive row is what a later reader needs, and every other artifact of it was working state that `git log` still holds. Keeping one because it looks useful would create a second record of past work and a second thing to keep true; the policy therefore treats any such leftover as a defect in the review that accepted the milestone.

### Decision records

A decision record answers "why this and not the obvious alternative" for a choice that constrains future work, and no commit can answer that question for such a choice, because the rejected alternative there was never code.

The class is kept, not the individual ruling: an ADR under `docs/90-adr/` or a row in [the register](decision-register.md) stays after acceptance even when its ruling no longer constrains current code, because what it preserves is the choice and the road not taken, not a live dependency. The register lives under `docs/00-overview/` as product documentation rather than as a plan; the acceptance pass deletes the plans of the milestone and leaves the register untouched.

Three rules keep the register usable as evidence. A decision that constrains code or operations gets one row at the moment it is taken, together with the alternative it rejected, because the rejected alternative is lost as soon as the session that weighed it ends. A validation rechecks every row the reviewed work touches and flags any row the code now contradicts, naming its id in the finding instead of rewriting the row. A ruling is changed only by adding a superseding row that names the ruling it replaces, so the register never loses a decision and never hides one that was overtaken.

A ruling is cited by its own text, never by a research report that acceptance deletes: a register row or an ADR stands alone, and a decision whose only surviving argument is a deleted report has no argument left.

The boundary that keeps this from becoming a loophole: a decision record holds one ruling with the alternative it rejected and the consequences. It is not a place to file a plan or a status table, and a "decision" that merely restates an implementation step belongs in the commit that implements it, not in the register.

Two homes divide the class by reach, not by importance:

- A decision belongs to the register when it constrains future work: a product rule, a numeric policy such as a volume budget, a published contract, a layering or ownership boundary, a retention window.
- A local rationale stays in the commit body: why this helper, why this ordering, why this test shape.
- Integration preserves the source branch's commits: a change reaches the default branch only through a pull request merged on GitHub as a merge commit, and `worktree-finish` rebases the source onto the fetched remote default branch before the Product Owner pushes it, so the branch's commits and their messages survive as written. On the local-target path `worktree-finish` rebases them onto the local target and fast-forwards it; no path creates a squash merge. Commit history is not the record of decisions — the register is — but it stays the readable sequence of the work. The acceptance commit still names the task and the milestone, because after the acceptance purge that commit is the only route from the code back to the work.
- The register is not a log of every change and must not grow into one. A row that would describe an implementation step rather than a constraint belongs in the commit.

## Checks

`.\Makefile.ps1 roadmap-check` is the single check over the registry, the task queue, the human roadmap and the Markdown under `.agents/skills/**`, and `.\Makefile.ps1 roadmap-render` regenerates the `Now` block in [ROADMAP.md](../ROADMAP.md). Both targets are thin wrappers over `.ai/tools/roadmap.py`, which implements the `check` and `render` commands. The `ci-config` job of [`.github/workflows/ci.yml`](../../.github/workflows/ci.yml) runs the check in its `Roadmap contract` step, `pwsh -NoProfile -File ./Makefile.ps1 roadmap-check`; measured in this worktree on 2026-12-08 it took about 2.4 seconds, starts no service, and is part of a normal run rather than a manual acceptance-time step. It prints one `[FAIL] <check>: <detail>` or `[WARN] <check>: <detail>` line per finding, then `verdict: <n> fail, <m> warn (exit <code>)`. Exit `0` means no FAIL (warnings are printed and tolerated), `1` means at least one FAIL, `2` a usage or environment error. An open task is read from `.ai/tasks/todo/` and a finished one from `.ai/tasks/done/`; `.ai/tasks/templates/` and `.ai/tasks/validation/` hold the schema and the consolidated reports and are skipped. Any other directory introduced under `.ai/tasks/` is scanned rather than ignored, so a duplicate prefix inside it fails instead of disappearing; no such directory exists today. Its contract:

| Outcome | Conditions |
| --- | --- |
| Fail (blocking) | Missing, unparsable or structurally unusable `.ai/roadmap.yaml` (not a mapping, no `milestones` list, an entry that is not a mapping or lacks `id`, a non-mapping `tracks`); a milestone `id` that repeats; a `status` outside the closed vocabulary; a `blocked` milestone without `blocked_by`; an `accepted` or `archived` milestone that appears in the `Now` block; a milestone with no `track`, a `track` absent from the registry's `tracks` mapping, or a mapped track document that does not exist; an open task whose `roadmap_milestone` names no registry row; two task files sharing one numeric prefix under `.ai/tasks/` (`templates/` and `validation/` excluded); a `Now` block that differs from what `render` produces, or missing `Now` markers; a relative link in `docs/ROADMAP.md` or `docs/roadmap/**/*.md` that resolves to no file or anchor; a roadmap document linked from neither `docs/ROADMAP.md` nor another roadmap document; a relative link or heading anchor in a Markdown file under `.agents/skills/**` that resolves to no file or heading |
| Warn (non-blocking) | `review_by` elapsed or not an ISO date; a `done/` task whose `status` is not `done` — the implemented rule, which the closure contract narrows to a non-terminal status once the closure block reaches the check; a `.ai/tmp` entry older than 14 days that no tracked file references |

The batch adds two outcomes to the same contract:

| Outcome | Conditions |
| --- | --- |
| Fail (blocking), the batch shape | A `batch_parent` that names no task; a parent whose `type` is not `batch`; a member whose parent is itself a member; a `type: batch` record that carries `batch_parent`; a member on a milestone other than its parent's; a batch that no record names; a member naming no objective, or one its parent does not declare; a declared parent objective no member serves; a batch declaring no acceptance criteria; a `batch_context` on a record that is not `type: batch`. The compatibility window covers records that predate the field, not the shape a batch claims, so these refuse from the first batch; a corpus with no batch produces none, and a record without `batch_parent` is not a member and is never refused for it |
| Warn (non-blocking), the batch closure | A `done` batch parent whose integrated acceptance no longer holds — a member open or reopened, a criterion not mapped exactly once, an acceptor that is not the independent Validator, no durable validation report, a research or audit member left undisposed, a verifier of another member of the same `executor`, or a cancelled member without an `AMENDMENT:` authorisation. One `closure-state` finding per parent, owner `maintainer`, until the class is promoted by the commit that empties it (see [Closure](#closure)) |

The batch's scheduling refusals form no class of their own: a parent↔member edge in either direction, a member prerequisite outside its own batch, a `batch_parent` chain longer than one or a hierarchy cycle, a dependency cycle (classified internal when every member of its path belongs to one batch), and an `in-progress` parent with no startable member are all published under `dependency` as warnings, owner `maintainer`, and promoted in the commit that removes the last of them. A sibling order inside a batch is never a violation; only an edge that leaves the batch, or that doubles orchestration as scheduling, is refused.

Both tables state only what the modules implement. A required `title` or `accepts_when`, a `superseded_by` key for a `superseded` milestone, the existence of a `plan` path, an `in-progress` milestone with no open task, and a track-file status row are dropped rather than marked as planned: the check does not verify them, and this section promises nothing it cannot keep. Open decision: where the check's reference page lives (proposed under `docs/99-reference/`); this section links to that page once it exists.

### Classes assigned to this lane

The classes below complete the lane's contract. The typed record loader at [`.ai/tools/planning_state.py`](../../.ai/tools/planning_state.py) decides the record-schema, `claim-shape` and `stale-evidence` classes; the acceptance gate owns the two refusals `check` does not reproduce; the documentation classes are stated with the verdict they carry. A class is named with its verdict rather than folded into the table above, so a verdict that is not yet enforced is never implied by a green `check`.

| Class | What it decides | Verdict |
| --- | --- | --- |
| Record schema | A duplicate mapping key, a multi-document record, an unknown `version`, a duplicate id, a retired id a non-terminal record reuses or a terminal record reuses with a disagreeing outcome — a terminal task record whose outcome equals the receipt's is the record that receipt describes, not a reuse —, an objective off its canonical shape, a malformed receipts block | `FAIL` |
| Record schema, legacy tolerance | An unknown field, a required field that is absent, a record its own model refuses, a status outside the vocabulary | `WARN` for the life of the compatibility window |
| Docs-wide links and anchors | Every relative link and heading anchor under `docs/` and `.agents/skills/`, resolved under the GitHub slug rule | `FAIL` |
| Frontmatter and id integrity | Presence of `id`, `domain`, `tags` and `related`, uniqueness of a document id, resolvability of every `related` entry | `FAIL` |
| Generated-region freshness | A generated block that differs from what its renderer produces | `FAIL` |
| Mermaid structure | The subset the renderer emits, judged structurally: a pass means "structurally valid, render unverified" and is never reported as a render | `FAIL` |
| Documentation inventory and review cadence | A missing inventory entry, a missing review record, an elapsed review due date | `WARN` in `check`; a hard failure in the read-only `roadmap.py docs-audit --due` command and blocking at acceptance |
| `claim-shape` | A milestone `accepts_when` item that is not text: a mapping, a list, a number or null. The row stays loaded with the textual claims it declares, and no non-text item is ever coerced into requirement text | `FAIL` |
| Amended-criteria projection | The generated section that lists each criterion an approved replacement moved, with the admitted text beside the effective one; a projection that differs from what `render` produces is stale | `FAIL` through generated-region freshness |
| `stale-evidence` | An objective's evidence row whose fingerprint no longer matches the effective text of the criterion it names | `WARN` in `check`; blocking at the acceptance gate |
| `claim-reference` | A claim that is not a `Cn · OBJ-NNN/Cn - <handle>` reference to one criterion of an objective bound to the same milestone, or one whose label and target disagree | Blocking at the acceptance gate only |
| `unauthorised-amendment` | A criterion whose effective text comes from an approved replacement that the authority policy does not let its recorded approver make | Blocking at the acceptance gate only |

One compatibility rule governs the first two rows while the window is open: a legacy record reports `WARN` and a record the new schema owns reports `FAIL`. A class is promoted to `FAIL` in the same commit that removes its findings and never later, so the published verdict never hides a defect and never reddens the build for one the milestone has already scheduled. The amendment classes divide the same way: `claim-shape` and the amended-criteria projection fail `check`; `stale-evidence` warns there and blocks at the gate; `claim-reference` and `unauthorised-amendment` are gate refusals that `check` does not reproduce, so a green `check` never implies either.

A test that observes the live corpus derives its expectation from that corpus, or names each finding it expects with the finding's owner; it never pins a count, a total or a member list that a lawful admission invalidates. A live test reddened by state the registry legitimately records is a defect of the test, not of the corpus, and it is repaired by deriving the expectation - as `399` did for two stale live assertions at `177cb192` and the sibling repair at `40eaf034` did for the live claim count - never by widening the class, filtering the finding or suppressing the assertion. This is the test-side complement of the re-render and re-pin rule in [Closure](#closure), not a restatement of it.

## Merge gate

Every change reaches `main` through a pull request; direct pushes to `main` are
rejected by the live `in-required-ci` ruleset (`30135882`, observed read-only on
2026-12-27), which is active, targets `conditions.ref_name.include`
`~DEFAULT_BRANCH` with no bypass actors (`bypass_actors: []`), and carries
`deletion` and `non_fast_forward`.

- The live ruleset requires nine status checks on a pull request's head SHA
  under the strict up-to-date policy (`strict_required_status_checks_policy:
  true`), so when the base moves the pull request must be updated and its
  required checks must pass again before it can merge. Eight contexts are
  pinned to GitHub Actions (`integration_id` 15368):
  `ci-static-and-frontend`, `ci-backend-tests`, `ci-postgresql18-parity`,
  `ci-config`, `ci-deployable-images`, `ci-host-contracts`,
  `ci-assurance-static` and `ci-assurance-performance`. The ninth,
  `agent-review`, is pinned to GitHub App (`integration_id` 6375994).
- The independent reviewer verdict is the `agent-review` check run, never a
  GitHub approval review. The live `pull_request` rule requires zero approving
  reviews and no code-owner review (`required_approving_review_count: 0`,
  `require_code_owner_review: false`), sets `dismiss_stale_reviews_on_push`,
  `require_last_push_approval` and `required_review_thread_resolution` false,
  requires `require_extra_approval_for_unattributed_changes: true` and allows
  merge commits only (`allowed_merge_methods: ["merge"]`). `.github/CODEOWNERS`
  on `main` is still `* @mkobot`; it is present, but the ruleset requires no
  code-owner approval.
- The reviewer verifies the eight other required status checks are `success` on
  the exact pull request head SHA and the strict up-to-date condition holds,
  re-reads the head immediately before publishing, and publishes the required
  `agent-review` check run pinned to that exact head SHA through the GitHub
  Checks API only for the reviewed head SHA (passed as the mandatory
  `--head-sha`); a pull request head that differs from the reviewed head SHA
  fails closed and publishes nothing. The procedure is the
  [PR review lane reference](../../.agents/skills/validate-implementation/references/pr-review-lane.md)
  and
  [agent verification playbook Recipe 18](../99-reference/agent-verification-playbook.md#recipe-18--revision-pinned-pr-review-with-the-process-local-gh_review_token).
  The lane fails closed, publishes nothing when an input is missing, and never
  pushes, merges, dispatches, reruns, cancels, changes settings or prints a
  credential.
- A plain `Review PR #N` request reaches one shared review action from an
  already-open normal local Windows Codex Desktop chat and from a session
  started from the normal installed OpenCode entry point: the trusted local
  review command `.ai/tools/review_command.py` in the verified `main` checkout,
  run from that checkout outside the pull-request checkout. No
  `Start-Review.ps1` invocation, relaunch, launcher flag, environment edit or
  per-review secret prompt is required. The command resolves its trusted path
  and pins or verifies the `main` revision before acquiring credentials,
  executes no pull-request code and accepts no arbitrary command, repository,
  host or endpoint. It reuses the existing verified GitHub App `6375994`
  issuer in the one current-user Windows DPAPI store
  (`%USERPROFILE%\.mkobot\review-app-key.dpapi` and `review-app.json`) or runs
  one-time owner enrollment (`review_command.py enroll` from standard input);
  signing material stays outside the repository, configuration and shell
  environment. It mints a fresh installation token on demand for
  `manicko/mkobi` only with `checks: write`, `contents: read` and
  `pull_requests: read`, verifies App attribution and effective scope at the
  issuer boundary, and restricts writes to the bounded `agent-review` check run.
  `preflight --pr N` is read-only and reports sanitized readiness and identity
  from authenticated `installation/repositories` and selected pull-request
  reads (a `/user` login probe is not proof); `publish --pr N --head-sha
  <reviewed 40-hex SHA> --conclusion success|failure --summary <text>` requires
  the reviewed head SHA, compares it with the pull request head and fails closed
  without publishing when the head differs from it, preserves the SHA-pinned
  checks above and verifies App `6375994`, check name and SHA in the created
  check run.
  `GH_REVIEW_TOKEN` exists only inside the authorized operation while it runs,
  `GH_TOKEN` is provided only to the approved `gh` child, and both are absent
  afterwards and kept out of argv, output, transcripts, history, logs,
  artifacts, disk token caches and parent, User or Machine environment. The
  lane fails closed without publishing or using a fallback credential for
  missing input, unsuccessful issuance, a wrong App, repository or permission,
  an invalid or expired token, an unsafe checkout, a failed cleanup, a missing
  or malformed `--head-sha`, a pull request head that differs from the reviewed
  head SHA, a moved head, a failed or missing required check or an unauthorized
  target; no
  `mkobot` PAT, ambient GitHub identity, manual hourly renewal or new service
  substitutes. The write path defaults to mocked GitHub responses; a live
  check run requires the Product Owner's explicit designation and authorization
  of an open pull request. The old `Start-Review.ps1` launcher (`-Mode CLI` or
  `Desktop`) remains optional legacy compatibility only. The command contract,
  one-time enrollment, proof boundaries and verification criteria are in
  [agent verification playbook Recipe 18](../99-reference/agent-verification-playbook.md#recipe-18--revision-pinned-pr-review-with-the-process-local-gh_review_token).
- This section records the gate as observed read-only; the `in-required-ci`
  ruleset and `.github/CODEOWNERS` are repository settings owned by the Product
  Owner and were not changed by this documentation.
- The Product Owner merges directly, or GitHub merges through auto-merge on a
  pull request where the Product Owner enabled it. The Product Owner policy is:
  auto-merge only on pull requests the Product Owner opened themselves that do
  not change the gate surface, never on pull requests from forks; gate-surface
  pull requests are merged by the Product Owner after reading the reviewer's
  summary. The gate surface is workflows, `.ai/tools/`, `Makefile.ps1`,
  exception manifests and the protected reference, agent definitions under
  `.codex/`, `.opencode/`, `.kilo/`, `.agents/`, and `AGENTS.md`.
- Required checks are pinned to their source GitHub Actions (`integration_id`
  15368), except `agent-review`, pinned to GitHub App (`integration_id`
  6375994); see [PR assurance gates](../06-backend/testing.md#pr-assurance-gates-task-516).

## Required PR assurance gates

`.github/workflows/ci.yml` runs on every `pull_request` and `workflow_dispatch`
with `permissions: contents: read`. The six preserved job handles are
`ci-static-and-frontend`, `ci-backend-tests`, `ci-postgresql18-parity`,
`ci-config`, `ci-deployable-images` and `ci-host-contracts`. Two new
always-reporting handles were added for the continuous assurance gates:
`ci-assurance-static` (deterministic architecture and static-quality checks) and
`ci-assurance-performance` (bounded runtime comparison). The live
`in-required-ci` ruleset (`30135882`, observed read-only on 2026-12-27),
configured outside the repository file, requires nine contexts with the strict
up-to-date policy: these eight contexts pinned to GitHub Actions
(`integration_id` 15368) plus `agent-review` pinned to GitHub App
(`integration_id` 6375994). The `pull_request` rule requires zero approving
reviews and no code-owner review, allows merge commits only
(`allowed_merge_methods: ["merge"]`), requires
`require_extra_approval_for_unattributed_changes: true` and sets
`dismiss_stale_reviews_on_push`, `require_last_push_approval` and
`required_review_thread_resolution` false; `.github/CODEOWNERS` on `main` is
still `* @mkobot` but is not a required approval. Under strict up-to-date a pull
request whose base moved must be updated and its required checks must pass again
before it can merge. The independent reviewer verdict is the SHA-pinned
`agent-review` check run published through the GitHub Checks API, never a GitHub
approval review; the procedure is in
[agent verification playbook Recipe 18](../99-reference/agent-verification-playbook.md#recipe-18--revision-pinned-pr-review-with-the-process-local-gh_review_token).
The ruleset, `.github/CODEOWNERS` and every GitHub setting are unchanged by this
documentation. A push without an open pull request is not assumed to run the
workflow, and agents never push or dispatch; hosted evidence is read only
through the 521 protocol.

Every PR runs the deterministic gates with no skip, each through one canonical
callable entry point: the 514 pure-AST guards (`tests/test_api_layering.py`,
`tests/test_architecture_hygiene.py`; included in `test-fast` and
`static-quality`), `.\Makefile.ps1 static-quality` for knip and jscpd against
the single reviewed exception manifest `tests/fixtures/static_quality_exceptions.json`,
`.\Makefile.ps1 template-compliance`, frontend lint/tests (`fe-lint`,
`fe-test`) and the full backend suite (`test-all`) in the preserved jobs. There
is no workflow `paths:` filter and no job-level `if` skip for a required gate.

The bounded performance lane is `.\Makefile.ps1 performance-gate`, which reuses
515's typed selector and event-neutral `qualification_runner.py` with the
approved PR envelope (maximum 15-minute job, bounded read/options matched
base/candidate arms, at most 1 confirmation rerun, scratch <= 3 GiB, sanitized
artifacts retained 7 days). Runtime comparison runs only for performance-relevant
changes; shared, cross-cutting, unknown, empty or missing scope defaults to the
complete bounded relevant suite. Only an explicitly reviewed proven non-impact
allowlist (for example documentation-only or planning metadata) records a typed
runtime skip with a reason, and it never skips deterministic checks. See
[PR assurance gates](../06-backend/testing.md#pr-assurance-gates-task-516).

**Independent baseline approval and bounded exceptions.** The protected
performance reference is immutable and authoritative by its committed identity
and digest (`PERF-R12`). Reseeding the reference, adding a new scale reference,
changing a threshold or granting a bounded exception requires an attributed
Product Owner or maintainer decision, independent review and a recorded new
identity or entry. Every manifest exception carries a named owner, rationale
and re-entry condition/expiry, and the checked-in baseline may only shrink; a
new unlisted violation, stale entry, missing metadata or expired re-entry fails
the gate. No agent may change the reference, a threshold or the manifest merely
to obtain a green check; unauthorized reference changes fail closed as
`invalid_reference`. Threshold authority is recorded in `PERF-R17`.

**No-pass policy.** A required gate fails non-zero on a detected regression
(greater than +10 % slowdown on a noise-stable comparison, with the approved 5 %
noise rule unchanged), bad correctness, missing/inconclusive/unavailable required
evidence, an invalid or unauthorized reference, invalid routing, an unauthorized
skip, or a resource/cleanup failure. Noise drift above 5 % or insufficient
samples is inconclusive and may run at most one bounded confirmation rerun
within the budget, after which it is no-pass; unavailable or blocked is never a
pass. Recording a pre-existing absolute target miss stays visible in its owning
requirement and is not converted into a regression pass (`PERF-R13`). Required
artifacts are verified present and bounded before upload; a skipped, cancelled,
absent, stale or wrong-SHA hosted run is never a pass.

## What a skill must not do

- Do not restate this lifecycle, the artifact table or the status vocabulary in skill text; link here.
- Do not store task or milestone status in a skill, command or session note, including "living roadmap" prose.
- Do not create a second roadmap, in `.ai/plans/`, in `docs/`, or in a chat-owned file.
- Do not mint a plan that acts as a task register: no task status columns or row-level state tables in plans.
- Do not change milestone state by any route other than `.ai/roadmap.yaml` and the views generated from it.
