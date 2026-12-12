---
id: planning-process-findings
domain: overview
tags:
  - process
  - planning
  - task-decomposition
  - tooling
  - roadmap
related:
  - development-process
  - roadmap
  - decision-register
---

# Planning-process findings

Status: **findings and proposals, not rulings.** Every item names the artifact that must change and
the evidence that produced it. A ruling lives in [the decision register](decision-register.md); this
page is the input to that ruling, and it is kept because the defects recur on every batch.

The findings come from one delivery cycle: planning and executing milestone `PERF-01` (twelve tasks,
`369`–`380`), then planning `PERF-02` and `MAINT-01` (six tasks, `381`–`386`). The batch was accepted
with advisories at `df0d98c9`; the process around it did not survive as cleanly, and that is what this
page records.

Severity is `blocking` when it produced a wrong record during this cycle, `major` when it will
produce one on the next, and `minor` when it costs time only.

---

## 1. Tooling and contract defects

### R1 — `roadmap-check` does not validate the registry's `plan` and `review_by` (blocking)

**What happened.** `PERF-01` was accepted and its plan, research, validation report and twelve done
tasks were purged in `444394bf`. The registry row kept

```
plan: .ai/plans/96-dashboard-performance-and-single-pass-architecture.md
review_by: 2026-12-24
```

both pointing at work that no longer exists. `roadmap-check` reported `0 fail, 2 warn` before and
after; it validates track-document links but not the registry's own `plan` path, and it does not
notice a `review_by` on a closed milestone. The defect was found by reading the row, not by the gate,
and fixed by hand in `d990c2f3`.

**Why it matters.** The registry is declared the only machine-readable milestone state. A field in it
that no check reads is a field that drifts silently, and the drift points into nothing.

**Proposal.** In `.ai/tools/roadmap.py::check`:

- a `plan` path must exist for `planned` and `in-progress` rows, and must be absent for `accepted`
  and `archived` rows;
- a `review_by` must be absent from `accepted` and `archived` rows, and required from
  `in-progress` rows once work is dispatched;
- a row that violates either is a **fail**, not a warning.

**Acceptance.** A test seeds a registry with a dead plan pointer and a stale `review_by`, and the
check exits `1` naming both.

### R2 — the done-queue status contract contradicts itself (major, "A5")

**What happened.** The implementor handoff contract says *"move the original unchanged from `todo/`
to `done/`"*; the development process says *"a `done/` task carries `status: done`"*. Both are
normative. The contract won in practice: after `PERF-01`, twelve delivered tasks sat in `done/` with
`status: pending`, alongside three older ones. `roadmap-check` emitted one `done-status` warning per
file — **62 warnings**, of which only two were the deliberate residues the process documents. A real
warning in that stream is invisible. Normalising them required a separate 60-file commit
(`192c0456`), and one file (`343`) had to be judged `blocked` → `done` on its own recorded evidence.

**Why it matters.** The warning channel is the only signal the queue has. Sixty-two entries of
expected noise is the same as no channel at all, and the contradiction guarantees the noise returns
with the next batch.

**Proposal.** Resolve the contradiction in favour of the process, in both places:

- the handoff contract becomes *"move the task, changing only its `status` field to `done`; every
  requirement, criterion and anchor stays byte-identical"*;
- `.ai/tasks/templates/task_template.yaml` names `status: done` as part of the move;
- `check_task_move.py` accepts a digest computed over the file with `status` normalised, so the
  byte-identity check survives the one legal difference.

**Acceptance.** A task moved by the corrected contract produces **no** `done-status` warning, and the
move digest still proves content identity.

### R3 — the command reference drifts from the queue and from its own source of truth (major, "A6")

**What happened.** `.ai/context/commands.md` declares itself a mirror of
`.kilo/rules/commands.md`, and the SSOT wins on disagreement. Tasks cite `roadmap-check` and
`migration-check` in `tests_to_run`; **neither command is documented in either file**. Two tasks had
to drop `roadmap-check` from `tests_to_run` and carry it as evidence instead; task `365` still
carries the undocumented `migration-check`.

**Why it matters.** `tests_to_run` is supposed to be drawn from a reviewed list. When the list is
incomplete, the field stops being checkable and becomes prose, and a task can cite a command that
does not exist with nothing detecting it.

**Proposal.**

- add the missing commands to **both** files, and name in the commit which was which;
- add a drift check between the mirror and the SSOT (the same shape `config-check` already has for
  other generated projections);
- make `tests_to_run` validation mechanical: every entry's first token must appear in the reference,
  or the task is rejected at authoring.

**Acceptance.** A task citing an undocumented command fails a check, and the reference has one home
per command.

### R4 — the task-graph label rule contradicts the plan contract (minor)

The `plan-tasks` skill says a task-graph node is labelled `id · owner · status`. The development
process forbids task status in a plan. Every plan in this repo has had to choose, and both choices
look like a defect to one of the two documents. **Proposal:** the skill says `id · owner ·
classification`, matching the process; the plan records the choice in a caption.

### R5 — there is no task type for a measurement that changes no code (major)

`370` and `386`'s Phase A measure a system without editing it. The queue has `implementation`,
`research` and `verification`; a measurement fits none. It was authored as `type: research` with an
empty `tests_to_run`, and the exception had to be justified by citing the precedent of `377`. An
empty `tests_to_run` on a `research` task is indistinguishable from an author who forgot one.
**Proposal:** add `measurement` to the type vocabulary, with the rule that its evidence is a harness
artefact plus a reproducibility command, and make `research` require a verdict.

### R6 — `verifies ⊆ depends_on` is an unwritten convention (major)

Task `378` was authored with `verifies: [369…377]` and `depends_on: [377]`. The invariant held in
every other verification task by habit, not by rule; a reviewer caught the mismatch, not a tool.
**Proposal:** state it in the task template and check it in `roadmap.py::check`.

### R7 — `blocked_by` and `depends_on` can disagree (minor)

The template says a blocked implementation task names its research prerequisite in `blocked_by` *and*
depends on it. Task `387` carried both, which is consistent; task `378` carried neither relation until
a review. There is no check that a `blocked_by` id is also a `depends_on` id, or that a `blocked`
task with no `blocked_by` is intentional. **Proposal:** one check, one rule.

### R8 — "a second failed review returns the set to the requester" is undefined (minor)

When the Tech Lead is both the requester and the author of the brief, "the requester" is the same
seat. In this cycle the set failed review twice and was repaired in place, which worked but was a
judgement call. **Proposal:** name the fallback explicitly — the second failure returns to the
milestone owner, who either repairs or records a decision, and the third pass is a fresh reviewer.

### R9 — a milestone row cannot be written by the role that needs it (major)

`plan-tasks` requires the milestone row to exist before tasks are authored, and the registry's write
authority gives `id`, `title`, `track` and `accepts_when` to the maintainer. A planner therefore
cannot create the milestone it plans against, and an autonomous session stalls at the first step of
every new milestone. In this cycle the maintainer approved two rows in conversation and the Tech Lead
recorded them; the record does not say so, and a later reader cannot tell an approved row from an
invented one. **Proposal:** add an `approved_by` field (or a comment) recording who accepted the row
and when, so the role boundary is visible in the data rather than in a chat log.

### R10 — planning artefacts must be committed before a task is handed off (major)

The planner writes `.ai/tasks/` after the last commit. Task `370` was handed off with the task file
modified but uncommitted; `git mv` staged the rename of the *committed* blob, the working-tree text
stayed behind, and the move necessarily became two commits. `check_task_move.py` cannot detect this
because it hashes the working tree, not the index. **Proposal:** the handoff contract gains one
precondition — *the task file's content is committed; `git status` shows the task path clean* — and
`check_task_move.py::snapshot` records the blob hash, not only the file digest, so the split is
detected rather than explained after the fact.

---

## 2. Decomposition: the class of work that must not be split

### What happened

`PERF-02` was first planned as two tasks: `386` measured the publication phase, `387` applied what
the measurement selected. The independent review rejected that shape on a specific ground: the
milestone could be satisfied **without improving anything**, because a rigorous "nothing can be
safely accelerated" measurement plus a residual report meets every criterion.

The response was to insert the missing thinking as more tasks: an architecture audit, three
independent researchers, a validation-and-decision task, and then the implementation. Five tasks, each
defensible on its own.

The maintainer rejected that shape outright and asked for **one task carrying the whole process**. The
reason is the finding:

> Each agent received a slice. None of them held the whole. The auditor measured; the researchers
> never saw the audit's constraints as their own; the validator saw only reports; the implementor saw
> only "apply what was licensed". At every handoff the *why* was dropped and only the *what*
> survived. A measurement task can be completed perfectly while the phase it measures is untouched,
> and no single acceptance covers the decision that connects them.

This is not a failure of any individual agent. It is what a task boundary does when the boundary is
drawn through a **decision**, rather than through independently verifiable work.

### The class

One **decision cycle**: audit → research → decision → implementation. Its parts share one objective,
one context and one acceptance. Splitting it produces tasks whose completion is individually provable
and collectively meaningless.

The distinction from work that *should* be split is visible in the same batch. `PERF-01`'s twelve
tasks were correctly separate because each carried **its own oracle and its own rejection**:

| Task | Independent oracle | A reviewer can reject it alone |
| --- | --- | --- |
| `369` budget accounting | exact-ceiling / over-ceiling / reported-rows identity | yes |
| `373` probe skip | populated-graph negative control | yes |
| `375` annual census derivation | integer identity on the G01 witness | yes |
| `376` segment derivation | partition identity on G07, including the null row | yes |

The criterion is therefore not size and not file count:

> **Split only where a reviewer can reject one part and accept its neighbour on that part's own
> evidence. Never split a decision cycle, because its parts have no acceptance of their own.**

### The architecture this needs

The workaround used here — one task with four internal phases — works, but it is a special case: it
assumes one implementor executes all four phases. That is wrong as soon as the phases must go to
different agents, which is exactly what made the split attractive in the first place.

What is missing is a **first-class task group**: a batch that is planned and accepted as a unit and
executed as sub-tasks by different agents, with the Tech Lead holding the group.

A group carries:

1. **One objective and one acceptance.** Not the sum of the sub-tasks' criteria — the outcome the
   whole cycle exists to produce, e.g. "the publication phase's dominant term is known and the
   licensed change is applied, or a measured `no-go` is recorded with its residual". A group whose
   sub-tasks are all `done` but whose outcome is unproven is **not** done.
2. **Shared context.** The "why" lives on the group and every sub-task cites it by id. An agent
   receives its sub-task *and* the group context; it can see how its slice fits, which is precisely
   what was lost here.
3. **An internal graph with internal gates.** The sub-tasks declare order and hand-off artefacts
   (audit report → research reports → decision row → implementation). The gates are internal: they
   are not milestones and not separate acceptances.
4. **One owner.** The Tech Lead takes the group, authors or approves the sub-tasks, dispatches them
   one at a time with the group context attached, and is the only role that can say the group is
   done.
5. **A dispatch rule.** A sub-task of a group is never dispatched alone: it is dispatched *with* the
   group and cannot be moved to `done/` while the group is open. A sub-task that finishes while its
   group is open is `complete`, not `done`.

### What must change, and where

| Artifact | Change |
| --- | --- |
| `plan-tasks` skill | a step that classifies the selected findings into *separable* and *one decision cycle*; the second becomes a group, not a list of tasks; the skill must refuse to emit a decision cycle as independent tasks |
| task queue | a `group:` field (group id, objective, acceptance) or a sibling `group` artifact under `.ai/tasks/`; the template gains the field |
| task template | `status` vocabulary gains `complete` (sub-task finished, group open) next to `done` |
| `roadmap.py::check` | every grouped task names an existing group; a group has exactly one acceptance; a grouped task may not be `done` while its group is open; a group is not `done` while a sub-task is open |
| development process | the task/group distinction enters the artifact table, so "one task per finding" is stated as "one task per independently acceptable unit, one group per decision cycle" |

### Acceptance for this proposal

A future batch is planned from a decision-cycle finding and produces:

- one group with one acceptance, and at least two sub-tasks;
- every sub-task citing the group and carrying the group's context;
- a check that fails when a sub-task is moved to `done/` while the group is open;
- a group whose acceptance cannot be satisfied by sub-task completion alone.

---

## 3. Summary

| Id | Defect | Severity | Target |
| --- | --- | --- | --- |
| R1 | `roadmap-check` ignores the registry's `plan` / `review_by` | blocking | `.ai/tools/roadmap.py` |
| R2 | done-queue status contract contradicts itself | major | handoff contract, template, `check_task_move.py` |
| R3 | command reference drifts from the queue and its own SSOT | major | both command references, a drift check |
| R4 | task-graph label rule contradicts the plan contract | minor | `plan-tasks` skill |
| R5 | no task type for a measurement that changes no code | major | type vocabulary, template |
| R6 | `verifies ⊆ depends_on` is unwritten | major | template, `roadmap.py::check` |
| R7 | `blocked_by` and `depends_on` may disagree | minor | `roadmap.py::check` |
| R8 | "second failed review" has no named fallback | minor | `plan-tasks` skill |
| R9 | a milestone row cannot be written by the role that needs it | major | registry field / comment |
| R10 | planning artefacts must be committed before handoff | major | handoff contract, `check_task_move.py` |
| D1 | a decision cycle must be planned as a **group**, not as tasks | blocking | `plan-tasks`, task queue, template, `roadmap.py::check`, development process |

`D1` subsumes the practical lesson of this cycle: `PERF-02` is now one task with four phases because
the maintainer intervened; the process should have produced that shape on its own.
