---
name: plan-tasks
description: The only task-authoring procedure in this repository. Runs PLAN, REPLAN, EXTEND, RECONCILE and a strictly read-only REVIEW over an objective, a milestone or an admission request, and returns a complete contract of changed ids, edges, dispositions, documentation obligations and blockers. Use when approved work or a finding set must become dispatchable objectives and tasks, or when planning state must be repaired against evidence. Skip for implementation, for accepting a milestone, or for editing the roadmap registry alone.
---

# Plan tasks

This is the canonical planning procedure and the only route to a task file. It owns the planning procedure and the decomposition heuristics. It restates no lifecycle, retention, artifact ownership or check rule: those are held by the [development process](../../../docs/00-overview/development-process.md) and linked where they apply.

Read before running: [Objective lifecycle](../../../docs/00-overview/development-process.md#objective-lifecycle) and [Task lifecycle](../../../docs/00-overview/development-process.md#task-lifecycle) for state authority; [Plan authoring](../../../docs/00-overview/development-process.md#plan-authoring) for the plan contract; the [task template](../../../.ai/tasks/templates/task_template.yaml) for the record schema; [`.ai/roadmap.yaml`](../../../.ai/roadmap.yaml) as the only milestone state. The [decomposition rules](references/decomposition-rules.md) hold the heuristics this procedure applies. The retired `.kilo/commands/plan/plan-tasks.md` stays readable history and is not canonical.

The Tech Lead runs this procedure and writes no file itself: the planner authors under `.ai/tasks/` and in the plan, the maintainer records the milestone row, and every status transition stays with the actor the process document names.

## Invocation contract

Naming an operation is not an invocation. A request that omits an input below is refused, and the missing input is named; no default is substituted.

| Input | What it carries | Required when |
| --- | --- | --- |
| `caller` | The skill or lane invoking this procedure and the report it carries. | Always. |
| `operation` | Exactly one of `PLAN`, `REPLAN`, `EXTEND`, `RECONCILE`, `REVIEW`. | Always. |
| `target` | An objective id, a milestone id, or an explicit admission request carrying the verbatim statement, owner, scope, criteria and sources. | Always. |
| `requirements` / `findings` | Source-qualified ids (`source`, `section`, finding id) and the approved requirement text. Not required for an admission request, which exists before findings do. | `PLAN`, `REPLAN`, `EXTEND`, `RECONCILE`. |
| `evidence` | Current behavior, the seam, and the revision it was observed at. | Every operation except an admission request, whose sources stand in for evidence. |
| `decisions` | The approved decisions the plan may not reopen. | Whenever a ruling constrains the work; a plan that would have to choose a ruling itself is refused with `approved decisions`. |
| `scope` | What the work may not absorb, and why. | Always. |
| `session_limits` | The permission, budget, evidence or decision boundary the caller sets for this run. | When the caller bounds the run. |

The output is always returned, even when the run is refused part-way:

| Output | Shape |
| --- | --- |
| `changed_ids` | Objectives and tasks, grouped as created, reopened, amended, cancelled, unchanged. |
| `dependency_edges` | Prerequisite → dependent, each naming a live task or an external gate. |
| `documentation_obligations` | `affected: [{path, action}]` or an evidenced `no_impact_reason`, per task and once per objective in its plan. |
| `dispositions` | One row per material finding: finding id → disposition, owner, and the evidence or target id. |
| `pending_decisions` | The question, its owner, and what the answer unblocks. |
| `blockers` | The exact missing input, its owner and the action that removes it. |
| `validation` | The `render` and `check` verdicts, with any new failure named. |
| `next_actions` | Ordered, each with an owner; empty only when nothing remains. |
| `graph` | The Mermaid `flowchart LR` for the batch, in the payload. |
| `split_rationale` | One row per split, naming the reason from the decomposition rules. |
| `refusals` | Each refused candidate with its reason. |

A caller passes this output verbatim. A caller never re-derives an id, an edge or a disposition from plan text, and never reports a change the output does not list.

## Operations

These are logical operations over one shared contract, not necessarily separate commands. Each selects the inputs it needs and may write only what the table allows.

| Operation | Applies when | May write | Idempotent |
| --- | --- | --- | --- |
| `PLAN` | An approved requirement or an admission request must become an objective and a dependency-ordered task set. | A new `OBJ-NNN`, admitted before discovery; task files under `.ai/tasks/todo/`; the batch plan; the objective `continuation`; a milestone-row proposal for the maintainer to record. | Yes. A repeat on identical input writes nothing and returns the same ids. |
| `REPLAN` | An unstarted or invalidated batch must change because a research verdict, a validation finding or a corrected requirement contradicted the authored set. | Attributed amendments to unstarted tasks; new or removed edges; the plan; the cancellation request for the actor who owns that closure. It never renumbers a task and never edits a dispatched task's requirements. | Yes. The rebuilt set is stable and a repeat reports `no change`. |
| `EXTEND` | Work must be added to an existing objective or milestone without disturbing authored work. | New task files with the next free ids; new edges; an appended `sources` or `amendments` entry for the authorised ledger writer, never a rewritten statement. | Yes. A task already present is reported, not duplicated. |
| `RECONCILE` | State and evidence disagree: a stale plan, an edge the graph contradicts, a finding already covered, a task naming a milestone that does not exist. | The minimum repair each defect needs: reopen, amend, correct an edge, and the closure or cancellation request for the authorised actor. | Yes. A second pass on repaired state finds nothing to change. |
| `REVIEW` | A set must be judged before hand-off, or a caller needs findings without a write. | Nothing. It returns findings only: no plan, task, objective, roadmap row or status. | Yes. The same state yields the same findings. |

Unchanged input is recognised by a fingerprint, not by memory: the target ids, the requirement and finding ids with their dispositions, the revision each source was read at, the approved decisions, the scope, and the digest of every file the operation would touch. When the fingerprint matches the previous run, the operation returns the recorded output and writes nothing. Without a recorded fingerprint it takes the diff against current state first; an empty diff is the idempotent answer and is reported as `no change` only after that diff was actually taken. `REVIEW` stores no fingerprint because it writes nothing.

`REVIEW` is strictly read-only: it changes no file and writes no state anywhere.

No operation may invoke a caller listed under [Delegation fallback and composition](#delegation-fallback-and-composition); that would re-enter this procedure.

## Intake and admission

An objective is admitted before discovery. Admission takes the verbatim statement, owner, scope, criteria and sources, issues a fresh `OBJ-NNN` from the global sequence, and writes the record as `active` in [the objective ledger](../../../.ai/objectives.yaml). The states, their writers and their invariants belong to the [process document](../../../docs/00-overview/development-process.md#objective-lifecycle); this procedure performs the admission write and nothing more.

- A finding that arrives later attaches through the objective's `sources` and the task's `source_findings`. It never replaces the objective, its id or its statement.
- A criterion that cannot be proven yet is admitted with `requires_discovery: true` and the `resolution_action` that will settle it, so the gap is visible rather than omitted.
- A problem statement is not plannable by itself. It becomes plannable when an auditor reduces it to numbered findings, or when the objective carries a criterion whose resolution action is that discovery. A research or audit deliverable follows the same rule: the objective is registered before the report exists.
- A null `milestone` requires `milestone_authorisation`. `kind: maintenance` requires `maintenance_justification`; a routine-maintenance task that serves no objective states its classification and justification in its own record.
- The statement, owner, milestone, kind, scope, criteria and sources are never rewritten. A change is an appended, attributed `amendment`; a finding that contradicts an admitted criterion becomes a new criterion through an amendment, not an edit of the old text.

## Milestone and objective before tasks

A task may not name a milestone the registry does not hold, and may not name an objective the ledger does not hold, so both are resolved before authoring starts.

If the milestone exists, confirm the id and continue. If not, the planner proposes the row content — `id`, `track`, `title`, `accepts_when` — and stops; the maintainer records the row, and `review_by` is set by whoever performs the first dispatch transition. A new `track` needs an entry in `tracks:` and a track document under `docs/roadmap/` whose heading slug equals the lower-cased milestone id, because the generated link points at it and the check fails otherwise. If the proposal is refused, planning stops and the candidates return with that reason; no task is authored against a row that does not exist. This procedure writes no milestone status ([Milestone lifecycle](../../../docs/00-overview/development-process.md#milestone-lifecycle)).

Every task carries `objective:` as a string or a list of `OBJ-NNN` ids, because membership is derived from that field and the ledger stores no task list. The one exception is the routine-maintenance task that serves no objective: it states its classification and justification in its own record.

### An approved amendment is an event

An approved amendment is an event, not an edit. The ledger's authorised writer records it under [Criterion amendments](../../../docs/00-overview/development-process.md#criterion-amendments); this procedure reads the change and runs an impact analysis across the objectives, tasks, batches, dependencies, documentation and verification that read the superseded text. Where the authored set is invalidated, run `REPLAN` and keep the original requirements inspectable above the amendment. An amendment never arrives as a correction inside a running review: an acceptance resting on a superseded requirement is refused at [the gate](../../../docs/00-overview/development-process.md#validation-and-rework), so the affected work returns here as a `REPLAN`.

## Decomposition

Classify every selected finding or plan line before splitting it. An **independently executable unit** has its own oracle and a reviewer can accept or reject it alone. A **decision cycle** is audit, research, decision and implementation that share one decision and one consequence, so no part of it is acceptable without the others. The classification, and the reason for it, is recorded in `split_rationale` — one row per unit or cycle.

Split only where the split improves dependency isolation, risk containment, parallel execution or independent review. Never split to make a batch look smaller, never merge findings a reviewer would accept or reject separately, and never mix infrastructure with feature work whose rollback would strand the other half.

The heuristics and their anchors: [when to split](references/decomposition-rules.md#when-to-split), [semantic targets](references/decomposition-rules.md#semantic-targets), [the duplicate test](references/decomposition-rules.md#the-duplicate-test), [shared files and serialization](references/decomposition-rules.md#shared-files-and-serialization), [risk signals](references/decomposition-rules.md#risk-signals), [the research gate protocol](references/decomposition-rules.md#research-gate-protocol), [precedence](references/decomposition-rules.md#precedence-when-heuristics-disagree), [the design boundary check](references/decomposition-rules.md#design-boundary-check) and the [verification threshold](references/decomposition-rules.md#verification-threshold).

### Decision cycles are batches

**Refusal.** This procedure refuses to emit a decision cycle as sibling tasks: each part would be acceptable while the decision connecting them is nobody's acceptance, so the named finding set is refused as a split and is authored as one `type: batch` parent with one member per slice.

The parent and its members are authored and repaired through the operations this procedure already owns: `PLAN` authors the parent and its members, `EXTEND` adds a member, `REPLAN` absorbs a finding or a failed verification, and `RECONCILE` repairs a membership or an edge. A batch is authored only against a registered parent, and the decision cycle it carries serves one or more objectives, with every member's set a subset of the parent's and the members together covering all of them. [Execution batches](../../../docs/00-overview/development-process.md#execution-batches) owns membership, dispatch and acceptance; this procedure keeps only the authoring rules:

- the parent's `acceptance_criteria` state the integrated outcome, not the sum of the slices;
- the parent's `batch_context` carries the six facts it exists for, plus an append-only `updates[]`;
- a member is a slice with its own oracle, never a copy of a parent criterion;
- the order inside the batch is `depends_on` between members, and an external prerequisite attaches to the parent;
- every member names a subset of the parent's objectives, and the members together cover all of them;
- the member that verifies another member has an executor different from it;
- a batch is never the default: independent work stays a set of independent tasks.

## Research gates

A research or audit task answers one question and closes with a `research_verdict` and one `residual_items` entry per material finding; [Closure](../../../docs/00-overview/development-process.md#closure) owns those fields. A verdict releases nothing on its own:

- `go` releases a dependent only when the verdict and a disposition for every material finding are recorded. A research or audit closure with any material finding undisposed is refused.
- `go-with-changes` writes the named adjustments into the dependent's requirements as an attributed amendment before that task is dispatched, keeps the original requirements inspectable, and requires independent review of the amended requirements. The dependent is released only after that review.
- `no-go` cancels the approach: every dependent is closed `cancelled` — by the actor who owns that transition — with its authority, reason, date and the id of the source verdict, never deleted and never left silently blocked. The objective is never cancelled: it stays `active` with the rejected approach named in an attributed amendment, and a cancelled prerequisite releases no dependent.
- A favourable verdict — including a `no-change` answer — is a verdict, not an implementation authorisation. `no-change` means the criteria are met at the recorded revision and is disposed `verified_no_change`; it never reads as `no-go` and never authorises new code.
- One question's `no-go` can mean "the owner must decide" rather than "the approach is impossible". When no alternative was assessed, the finding is recorded as `pending_decision` with its owner and what the answer unblocks, and only the refused approach's dependents are cancelled.

Inside an execution batch, `no-go` cancels the approach and leaves the objective active; the parent cannot close on its remaining members, because integrated acceptance requires the cancelled member to be covered by an owner-authorised amendment ([Execution batches](../../../docs/00-overview/development-process.md#execution-batches)).

A `go-with-changes` adjustment is an append, so the requirements it changes stay inspectable:

```yaml
amendments:
  - actor: tech-lead
    date: 2026-12-12
    field: acceptance_criteria
    rationale: "904 go-with-changes: add the retry bound; the original criteria stay above"
```

A dependent declares the research id in `depends_on`; a `blocked_by` entry naming the task is the same gate. A research task is never a place to park an unmade product ruling: that goes to the [decision register](../../../docs/00-overview/decision-register.md) with an owner, and nothing is dispatched against it.

## Residual disposition

Every material finding carries exactly one disposition:

| Disposition | What it means | Required fields |
| --- | --- | --- |
| `reopen <task id>` | An open task is amended; a closed task is cited by a new task that says why the result is insufficient. | Task id, finding id. |
| `new task` | The finding becomes work authored by this procedure. | Finding id, target id. |
| `mapped_to_objective` | The finding changes what an objective promises rather than what a task does. | Objective id, amended criterion. |
| `pending_decision` | The owner must rule; nothing is authored against it. | Decision request, owner, what it unblocks. |
| `verified_no_change` | The criteria are already met and the evidence proves it. | Evidence, revision. |
| `accepted_as_bound` | A severity bound is accepted. | Owner, the exact wording accepted, the report. |
| `rejected` | The finding is refused. | Authority, rationale, date. |
| `bounded_deferred` | The finding is held with a visible route back. | Owner, re-entry condition, review date. |

A report link, a sentence in a chat or a task created without naming its finding is not a disposition. An undisposed material item refuses a research or audit closure and blocks the objective or milestone gate; severity changes whether it blocks, not whether it is disposed ([Validation and rework](../../../docs/00-overview/development-process.md#validation-and-rework)).

## Documentation obligations

Every task declares `documentation_impact` as `affected: [{path, action}]` or an evidenced `no_impact_reason`; a task with neither is incomplete and is refused. The objective carries the same obligation once for the work it promises: because the ledger's shape is fixed by its loader, the objective-level entry is declared in the plan that serves it, and a plan that omits a mandatory documentation obligation is refused.

The obligation is a planning input, not a follow-up note. A normative drift left unaddressed blocks the objective or milestone gate ([Gates](../../../docs/00-overview/development-process.md#gates)) instead of becoming a later task with no owner; the classes that decide drift are [the check contract's](../../../docs/00-overview/development-process.md#checks).

## Duplicate, reopen and idempotency

Reopen before create, in this order: by path, then by primary symbol, then by title, across both `.ai/tasks/todo/` and `.ai/tasks/done/` ([Task lifecycle](../../../docs/00-overview/development-process.md#task-lifecycle)).

- An open task that covers the finding is amended: append the finding id, the evidence and the criterion, leaving the original text in place.
- A closed task that covers the gap is cited by the new task, which names its id and states why the result is insufficient. No duplicate is created beside a record that already covers the item.
- Two candidates are duplicates when all three clauses of [the duplicate test](references/decomposition-rules.md#the-duplicate-test) hold; then merge them. When one or two hold, keep both and state the difference in each description.
- An identical repeated invocation changes nothing: it returns the previous output and writes no file, under the fingerprint rule above. Changed input produces a delta, never a second identical task.

## Bounded continuation and handoff

Stop at the first boundary where the procedure cannot proceed: a permission it lacks, a budget or session limit, evidence that cannot be produced now, or a decision nobody has made.

Persist the handoff before stopping — in the objective's `continuation` ([shape](../../../docs/00-overview/development-process.md#objective-lifecycle)) or, when no objective exists, in the batch plan:

- the pending operation and its target;
- the pending decision or the pending replan, with the question or the exact revision that invalidated the set;
- the exact next action, its owner and what unblocks it;
- the date or trigger that makes it due.

A pending replan is a `planned_stage` continuation with its trigger and owner, never an untracked chat note. A resumed session reads the recorded handoff and never reconstructs intent from conversation or git history; a handoff missing a field is a defect of this procedure. Unless a runtime scheduler actually exists and is named, this procedure does not claim that work will run later: an owner and a trigger are the handoff, "will be picked up" is not.

## Delegation fallback and composition

No configured runtime provides a native skill-to-skill call. A Markdown link, a skill name in prose or a spawned planner that was not given this procedure is not composition.

Composition is an explicit Tech Lead delegation that instructs the child to load this skill by id and execute the named operation with the full input. It is evidenced by two things together: the child-session trace showing the procedure loaded and executed, and the resulting state delta — ids, edges, dispositions — returned by that child. A delegation missing either piece has not composed, whatever its report says.

| Caller | Operation | Contract it passes |
| --- | --- | --- |
| [validate-implementation](../validate-implementation/SKILL.md) | `REPLAN` for confirmed in-scope rework as part of validation, or `REVIEW` when the caller explicitly requests a read-only judgement. | Its findings table: finding ids, severities, dispositions, unit ids and the pinned revision. It never writes a task file itself. |
| [implement-multiple-tasks](../implement-multiple-tasks/SKILL.md) | `PLAN` for a selected batch with no task files, `EXTEND` when it needs more. | The folder, the selected task ids, the batch plan and the accepted decisions. |
| [implement-plan-multiagent](../implement-plan-multiagent/SKILL.md) | `PLAN` before dispatching a plan's blocks, `REPLAN` when a block is invalidated. | The plan path, its block ids, the execution limits and the accepted decisions. |
| [spec-preparation](../spec-preparation/SKILL.md) | `PLAN` after approval; an admission request before approval. | Before approval, only the statement, owner, scope, criteria and sources; no task is authored against an unapproved specification. |
| [audit-bad-tests](../audit-bad-tests/SKILL.md), [audit-worktrees](../audit-worktrees/SKILL.md), [audit-multi-phase](../audit-multi-phase/SKILL.md), [audit-orphaned](../audit-orphaned/SKILL.md), [audit-phases-refinement](../audit-phases-refinement/SKILL.md), [audit-refine](../audit-refine/SKILL.md), [audit-test-performance](../audit-test-performance/SKILL.md), [audit-tests-failures](../audit-tests-failures/SKILL.md), [audit-tests-full](../audit-tests-full/SKILL.md) | `RECONCILE` or `REPLAN` with their findings; `REVIEW` when the run must stay read-only. | Findings with source-qualified ids, the observed revision, and the dispositions the audit may not decide itself. A read-only audit authorises reports only; a planning write needs a writing operation its caller is authorised to request. |

This procedure never invokes a caller from this table, directly or through the planner. A caller that needs a re-check re-enters as a fresh invocation from the Tech Lead; a delegation that returns here has recursed and is refused. A `REVIEW` requested by a read-only caller writes nothing on its behalf.

## Validation and handoff

Run in this order and treat a new failure as a defect of this procedure:

```text
uv run --no-sync python .ai/tools/roadmap.py render
uv run --no-sync python .ai/tools/roadmap.py check
```

`render` regenerates the `Now` block from the registry and the open queue; the block is never hand-edited. `check` enforces the registry, queue, roadmap and skill-link classes in [the check contract](../../../docs/00-overview/development-process.md#checks). A failure that existed before the run is reported separately and is not attributed to the plan; a failure the run introduced stops the handoff until it is fixed.

The planner reports the graph, the created, reopened, amended and cancelled ids, the refusals with reasons, the documentation obligations, and exactly what still blocks dispatch, each with an owner. It writes no milestone status and accepts nothing: `accepted` belongs to a validator or the maintainer at a gate.

## Commit completed work

For any writing operation that changes files, require a local commit after `render` and `check` pass. The standalone workflow's coordinator stages only the run's owned changes and reports the SHA. In a composed run, return the exact changed paths to the outer workflow for its required final commit, so planning and its calling operation share one commit. A read-only `REVIEW` or an idempotent no-change run needs no commit. Preserve unrelated work. If the commit fails, diagnose and retry within scope, then report any genuine blocker.

## Return contract

Return one payload, in this order, so a caller embeds it without re-interpreting it: operation and target; changed ids by group; dependency edges; the graph; per-finding dispositions; documentation obligations; pending decisions and blockers with owners; validation verdicts and any new failure; next actions in dispatch order; refusals with reasons.

For a writing operation, include the exact changed paths and the standalone commit SHA, or identify the outer workflow as the commit owner.

The graph is one Mermaid `flowchart LR`, one node per task labelled `id · owner · status`, solid arrows for `depends_on` and dashed arrows only for prerequisites that are not tasks. Its palette and validator are [the validation reference's](../validate-implementation/references/findings-and-tasks.md#task-graph), so the two cannot disagree.

A run with no plan still returns the split rationale and the graph in the payload and the requester embeds them; the graph is never left only in a chat message. The caller copies the payload into its report rather than summarising it into prose that loses an id, and does not re-derive a disposition the payload already states.

## Boundaries

- The Tech Lead writes no task, plan, code or status; the planner authors under `.ai/tasks/` and the plan it owns.
- One writer at a time in `.ai/tasks/`; never two planners, never a task edited by a validation lane.
- A task is never deleted to remove work: cancellation needs authority, reason and date, and the id stays resolvable.
- A queue move is not a closure: this procedure neither performs nor implies one, and a record's terminal state and evidence are written under [Closure](../../../docs/00-overview/development-process.md#closure).
- No status column, order file, second roadmap or milestone table inside a plan.
- Original requirements, findings and sources are preserved; context is added, never weakened or silently replaced.
- Lifecycle, retention, ownership and the checks contract stay in the [process document](../../../docs/00-overview/development-process.md); this skill links them and owns only the planning procedure.
- Scratch and intermediate reports stay in `.ai/tmp`.
