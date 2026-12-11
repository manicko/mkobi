# Planning workflow review — current state, root causes and a proposed target process

**Audience:** the developer who continues this line of work.
**Status:** proposal awaiting maintainer decisions. **No task, plan or milestone was created from it.**
**Provenance:** all code and document reads, and every count in §4, were taken in worktree
`quiet-wizard` at commit `040dd7f9`, tree clean. Two read-only subagent audits were used: one on
the planning workflow as a whole, one on independent best practice. Nothing under `src/` or `tests/`
was executed by the workflow audit; the one runtime figure quoted is labelled as recorded, not
re-measured.
**Retention:** this file is deliberately unreferenced. It is not bound to a milestone, so the
retention rule that deletes milestone research at acceptance does not apply to it, and the orphan
rule does apply — do not let it rot here. Once the decisions in §11 are taken, either the follow-up
tasks cite this file, or it should be deleted with its reasoning folded into the resulting rulings.

---

## 0. What this document is for

The repository can describe, with unusual precision, *how work moves*: how a finding becomes a task,
how a task is dispatched, what evidence closes it, what consent is needed to accept a milestone.
It cannot answer a different question: **which promises are still open?**

That gap is not a missing document. It is a missing entity. This review establishes it with
evidence, compares the workflow against established practice, and proposes a target process with
the decisions that must be taken before any of it is implemented.

Read §3 and §6 for the finding, §11 for what needs a ruling, §15 if you are picking this up cold.

---

## 1. Scope

In scope:

- `.agents/skills/plan-tasks/` — the planning procedure and its decomposition rules.
- Roadmap generation and the milestone registry: `.ai/roadmap.yaml`, `docs/ROADMAP.md`,
  `docs/roadmap/**`, `.ai/tools/roadmap.py`.
- The task hierarchy, the task schema and the task lifecycle.
- The dependency model between tasks.
- Adjacent skills that consume or produce the queue: `implement-multiple-tasks`,
  `implement-plan-multiagent`, `validate-implementation`, `spec-preparation`, `audit-*`.
- The documents that describe the workflow: `docs/00-overview/development-process.md`,
  `docs/00-overview/decision-register.md`, `AGENTS.md`.

Out of scope: the product code, the test suite, deployment, and any judgement about whether the
*work in the queue* is the right work.

---

## 2. Method and its limits

1. Read the authoritative sources in full: the skill, its reference, the process document, the
   template, the registry, the checker.
2. Read real task files rather than the schema, because the schema has drifted (see §5.5).
3. Parsed all 119 task files (17 in `todo/`, 102 in `done/`) and computed the graph, the status
   distribution, the finding-to-task map and the orphan set. Reproduction in Appendix C.
4. Traced five end-to-end chains from research/purpose to implementation and checked what survives
   each one.
5. Compared against independent, citable practice (Appendix B).

What this review does **not** establish:

- It does not re-run `roadmap-check`. The figure "0 fail, 57 warn" in §4 comes from a recorded
  validation report and is marked as such.
- It does not judge whether any individual historical task was correctly accepted.
- It does not measure how much of the loss has already caused a real product regression. The leak is
  structural; the incidents in §3.4 are the ones that happened to be visible.

---

## 3. The workflow as it actually runs

### 3.1 The pipeline

| Step | Owner | Authority | Output |
| --- | --- | --- | --- |
| Intake | Tech Lead | `plan-tasks/SKILL.md:16` | finding ids from a validation report, a plan, a problem statement, or an audit |
| Milestone before tasks | Tech Lead → maintainer | `SKILL.md:26-32` | a registry row with `accepts_when` |
| Evidence, risk, research gates | Tech Lead | `SKILL.md:44-48`, `decomposition-rules.md:50-60` | research task with `go` / `go-with-changes` / `no-go` semantics |
| Authoring | planner | `SKILL.md:52-58`, `task_template.yaml` | `.ai/tasks/todo/<NNN>-<kebab>.yaml` |
| Set review | validator | `SKILL.md:60-66` | coverage of **the input list** |
| Roadmap sync | Tech Lead | `SKILL.md:68-79` | `Now` block regenerated, `roadmap-check` |
| Dispatch and close | implementor | `implement-multiple-tasks/references/contracts.md:32` | file moved byte-identical into `done/` |
| Acceptance | validator / maintainer | `development-process.md:69` | archive row, then purge |

### 3.2 What "done" means — the single most consequential line

`implement-multiple-tasks/references/contracts.md:32`:

> "When the checks pass and the required evidence is recorded, **the task is implemented: move the
> original unchanged** from `todo/` to `done/` as `*_DONE.yaml` … The move records **implementation
> with evidence**."

So `done/` means "a change landed and its checks passed". For a `type: research` task the "change" is
a report, and the report says what should happen next. The system records *the report exists* under
the same word it uses for *the behaviour changed*.

Note also what the process says about where state lives (`development-process.md:93`): status lives
in the task file, not in the directory name. In practice the opposite is true; §4 quantifies it.

### 3.3 Where the objective is supposed to live

Three candidates, none of which holds an objective:

| Home | Holds | Does not hold |
| --- | --- | --- |
| `done/` task file | description, criteria, evidence pointer | a verdict, open questions, follow-up obligations |
| `.ai/research/<id>-*.md` | the findings, in full | survives only while a citing milestone is live (`development-process.md:39`, `:155`) |
| `decision-register.md` / ADR | rulings only (`register:23`: "not a plan, not a status board and not a task list") | findings, measurements, open questions |
| `.ai/roadmap.yaml` `accepts_when` | milestone exit claims | anything not phrased as an exit claim; and the row is left behind at archive time |

### 3.4 Five chains, and what survives each

**Chain 1 — survived, because it became a ruling.**
`348` research → register row `THF-06` (carries the ruling text inline) → `368` implementation citing
`THF-06` with `depends_on: ["348"]`. The objective lived because it happened to be an owner
decision, and the register is the only permanent home.

**Chain 2 — partially lost.**
`364` research enumerated six owner decisions `O1–O6`. `366` implemented `O1`, `O2`, `O6`, deferred
`O5` to task 338, disposed of `O4` implicitly. **`O3` ("should an exact re-upload be detected and
warned about") survives only as one `out_of_scope` line in a task file that is deleted at
acceptance.** No task, no register row, no gate.

**Chain 3 — invisible work.**
`303` (no `roadmap_milestone`; its own text says "outside the current roadmap milestones") returned
`no-go` → `304`/`305` were **deleted from `todo/`**. The withdrawal record exists only inside plan
87. `307 → 308 → 309` runs the same way, and `309` claims `roadmap_milestone: TRR-02` while its own
description says the work is outside the milestones.

**Chain 4 — the cost of having no mechanism.**
`342` raised capacity finding `OI-3`, which had no task. Plan 95 records the consequence verbatim:
without it, `343`'s capacity criterion and `362`'s ≥10× step were "unsatisfiable by construction". It
was caught by a validator reading a report — human vigilance, not process.

**Chain 5 — the canonical example.**
`303`'s own `no-go` clause says "Withdraw tasks 304 and 305 … Keep the finding and evidence linked."
Today `THEISS-03` appears in exactly one file: `303` itself, which has **zero dependents in the whole
graph**. Two days later the same subject re-entered as `THF-02`. One objective, two ids, no owner.

---

## 4. Measurements

All counts are from parsing the 119 task files at `040dd7f9` (Appendix C). Repository claims are
quoted beside them where they disagree.

| Measurement | Result | Repository's own claim |
| --- | --- | --- |
| Files in `done/` whose `status` is not `done` | **62 of 102** | `development-process.md:57` says **2** |
| Research tasks (`type: research`) | 15, all in `done/` | — |
| Research tasks still `status: pending` inside `done/` | 11 | — |
| Research tasks with no `roadmap_milestone` | 5 (`303, 307, 311, 312, 313`) | — |
| Tasks carrying a verdict/outcome field | **0** | the gate defines three verdicts (`SKILL.md:48`) |
| `in-progress` milestones rendering "Open tasks: 0, Next action: -" | 2 (`PA-ING-05`, `IA-01`) | `development-process.md:198` says the check does not verify this |
| Reports in `.ai/research/` with no owning task | 8 (`197, 207, 214, 216, 247, 249, 253, 254-257`) | — |
| `source_reference` paths that no longer resolve | 5 | — |
| Duplicate plan numeric prefixes | 4 pairs (`86, 91, 94, 95`) | task prefixes are checked, plan prefixes are not |
| `roadmap-check` verdict re-run at `040dd7f9` | `0 fail, **62 warn**, exit 0`, every warn `done-status` | an earlier recorded run reports `57 warn` (`.ai/tasks/validation/354-combined-storage-budget.md`), i.e. the floor grew while nothing failed |

Two further facts matter more than any count:

- **`accepts_when` is never read by any code.** `roadmap.py` never parses it, never validates it, and
  never checks that a milestone's claims are covered by tasks. It is inert prose in a data file.
- **`depends_on` is never read by any code.** No cycle check, no target-existence check, no verdict
  check. The known cycle `279 ↔ 283` and a missing `282 → 318` edge were found by hand in a
  validation report.

---

## 5. Root causes

One architectural cause and five enabling ones. Symptoms are not separately fixable; each proposed
symptom fix is a band-aid until RC-0 is addressed.

### RC-0 (architectural) — There is no objective entity

No field in `task_template.yaml` names a parent objective. `source_findings` is a free-text string
list that nothing indexes. No findings registry exists anywhere in `docs/` or `.ai/`. The only
vertical structures are the milestone and an ad-hoc `depends_on` DAG.

*Mechanism:* when the last task referencing a finding closes, the finding has no live referent, no
owner and no state. Findings are scoped to their **source document**, and the source documents are
exactly what the retention policy deletes.

*Explains:* lost residuals, duplicate objectives, the absence of any coverage view, and the
existence of `338`/`339` — tasks whose deliverable is authoring other tasks.

### RC-1 — `done` is binary "produced", not tri-state "achieved / rejected / deferred"

`cancelled` exists in the terminal vocabulary (`roadmap.py:176-182`) and is **never used**, because
the documented `no-go` procedure is to delete dependents from `todo/` (`SKILL.md:48`). There is no
`deferred` state at all.

### RC-2 — The only home for findings is the artifact scheduled for deletion

`.ai/research/` is short-lived by rule. The only escapes are a register row (rulings only), an
`accepts_when` line (exit claims only), an ADR (full argument only) or a commit message (local
rationale only). A finding that is none of these has no legal home.

Consequences worth naming: the register cites the disposable artifact (`register:145` →
`.ai/research/348-*.md`), so the durable record points at something deleted; and for the five
research tasks with no milestone there is no deletion event at all, so they decay into orphans.

### RC-3 — The roadmap is a work-in-flight snapshot, not an outcome ledger

`roadmap-render` writes only counts and a next action. `accepts_when` is inert (§4). There is no view
in which a dropped objective looks wrong, which is why a milestone can report zero open tasks and
stay `in-progress` indefinitely without tripping anything.

### RC-4 — Flat task list, no epic/parent linkage, one-directional dependency model

Edges are `depends_on`, `blocked_by`, `verifies`. There is no reverse "satisfies" / "covers" edge, so
coverage is uncomputable even if it were declared. `depends_on` is unread (§4).

### RC-5 — Agent instructions reward closing, not achieving

The completion contract is "checks pass → move file"; the session ends at "all gates pass or every
remaining item has a specific blocker"; review ends at "one verdict per unit, no ready gate left".
No instruction anywhere says "before closing this research gate, file every question it raised into
a durable home". The one rule that would prevent it is a prohibition with no detector
(`decomposition-rules.md:60`).

This is why the loss is systematic rather than accidental, and why it does not depend on how careful
a given agent is.

### Causal spine

```
RC-0 no objective entity
  ├─ RC-2 findings live only in deleted artifacts
  ├─ RC-1 binary done, no rejected/deferred
  ├─ RC-4 no reverse edge → coverage uncomputable
  └─ RC-5 agents optimise closing
        ↓
RC-3 nothing renders objective state
        ↓
lost residuals (O3, OI-3, OI-5, THEISS-03) · deleted withdrawals · duplicate objectives
zombie milestones · no coverage view · research re-litigated · 57-warning floor
```

---

## 6. The defect stated plainly

> A completed research task becomes a terminal node because **the task is the only node that
> exists**. Its `done` is defined as "the artifact was produced", the artifact is deleted at
> milestone acceptance, and no object anywhere represents the objective the research was serving.
> The objective is not lost by accident — it was never created.

The correction that follows is not "make research tasks non-terminal". It is: give objectives their
own durable node, and treat research tasks as ordinary tasks that feed it.

---

## 7. Corrections this review makes to existing repository statements

1. `development-process.md:57` ("2 task files under `.ai/tasks/done/` still carry a `status` other
   than `done`") is stale: the figure is **62 of 102**. The paragraph's reasoning about the two named
   files remains valid; its count does not.
2. `development-process.md:100` records the template drift as an open decision. Until it is closed,
   any tool that validates against the template would reject the live queue: real files carry
   `executor`, `verification_owner`, `validate_gate`, `research_gate`, `deliverables`, `unblocked`,
   `amendments`, `evidence_correction`, `g1_addendum`.
3. `development-process.md:191-198` promises only what the checker implements, and explicitly lists
   what it does not verify — including an `in-progress` milestone with no open task. That honesty is
   correct; the gap it documents is what §4 measures.
4. `.ai/problems/` is used as an intake source by two of the five chains but is absent from the
   artifact table and has no retention rule.
5. `.ai/tasks/templates/order_template.yaml` is an orphan of the retired `.kilo` planning command
   (`SKILL.md:12`) with no owner in the current model.

---

## 8. Best-practice comparison

Condensed. Full references in Appendix B.

| Practice | Basis | Our state | Gap |
| --- | --- | --- | --- |
| Living roadmap as a decision ledger, with owner, cadence and update triggers | Cagan, Gilad, PMI | static registry + generated counts; track docs hand-amended | no outcome view, no review trigger |
| Objectives close on measurement, not on shipping | Cagan & Castro 2025; Google re:Work; Doerr | `accepts_when` is an outcome claim but is unread and lost at archive | severe: the record of whether the promise was kept is deleted with the promise |
| Opportunity → solution → test, tree retained | Torres | linear `plan → finding → task` chain | discovered opportunities are converted to tickets and orphaned |
| Named planning horizons, re-plan triggers | PMI, Shore | one-shot batch plans | detail is never revisited; plan graphs go stale |
| Typed traceability: `derived-from`, `satisfies`, `implements`, `verifies` | INCOSE, SysML, ISO 26262-8 §6, DO-178C, OpenFastTrace | `depends_on` only, unread | severe; DO-178C's *derived requirements* is the exact concept we lack |
| Scheduling vs semantic vs associative dependency families | PMI; Jira link types; Linear; GitHub | all edges scheduling-only | coverage uncomputable |
| Research exits through a durable decision, never a research bucket | Nygard/ADR; adr.github.io; GDS | research exits through a report that is deleted | gap at exactly this transition |
| Objective-level DoD: `achieved / rejected / deferred / superseded`, each with decider, date, rationale, re-entry | Scrum Guide 2020 ("fulfil **or abandon**"); Doerr committed vs aspirational; MoSCoW "Won't have *this time*"; MADR | binary `done`; `cancelled` unused; no `deferred` | severe: deferral is invisible and therefore permanent |
| Agent triad with artifacts as the anti-amnesia layer; analysis read-only, convergence append-only | Anthropic; GitHub Spec Kit; Kiro | triad exists; handoff substrate is deleted by design | role split is better than most; artifact substrate is the weakness |
| Anti-patterns: feature factory, build trap, roadmap drift, orphaned objective, success theatre | Cutler, Perri, Scrum Alliance, ProdPad, Utz | exhibits **orphaned objective**, **roadmap drift**, **"done = file moved"** | now named, therefore measurable |

Where the workflow is ahead of the benchmark, and should be preserved: explicit `out_of_scope` per
task, semantically anchored targets, byte-verified file movement, commit-as-trace, and the
append-only amendment discipline on task files (e.g. `308.amendments`, `365.evidence_correction`,
`362.g1_addendum`). That discipline is the strongest property the system has. It is also a
*consequence* of the missing ledger: the task file becomes the only place a correction can live.

### The one genuine philosophical conflict

The Purpose table in `development-process.md` says: *"Only the present is kept. History is not an
asset."* That rule is right for **work artifacts** and fatal for **outcome records**. Every source in
Appendix B treats the outcome record as the durable asset and the work artifacts as disposable. The
policy got the split backwards for exactly one class of artifact. This is decision D3 in §11 and it
is the gate for everything else.

---

## 9. Target process

### 9.1 Five entities, one graph

| Entity | Home | Lifetime | State |
| --- | --- | --- | --- |
| **Objective** | `.ai/objectives.yaml` (new, durable) | **permanent** | `active · achieved · rejected · deferred · superseded` |
| Milestone | `.ai/roadmap.yaml` | until archived | unchanged |
| Task | `.ai/tasks/todo/`, `.ai/tasks/done/` | until milestone acceptance | `pending · blocked · in_progress · achieved · rejected · deferred` |
| Ruling | register / ADR | permanent | unchanged |
| Work record (plan, research, validation, audit, scratch) | as today | until acceptance, deleted | no longer a state holder |

Objectives are **promoted findings, keeping their existing ids** (`THF-02`, `THEISS-03`, `O3`,
`ART-204`). No renumbering, no parallel id space, and every task already carries `source_findings`.

### 9.2 Objective record

```yaml
- id: THF-02                      # namespaced by source, never reused, never recycled
  statement: >                    # COPIED AT ADMISSION, verbatim, then append-only
    Display every available matching chart fact by default and remove the
    user-facing Partial coverage label.
  source: .ai/plans/93-*.md#THF-02 # pointer MAY die; the statement is the copy of record
  milestone: TRR-02
  owner: tech-lead
  state: active
  disposition:                    # required whenever state != active
    decided_by:
    date:
    rationale:
    reentry_when:                 # required for deferred
    revisit_by: 2027-01-31        # required for deferred; expiry is checked
    successor: TRR-02/OBJ-4       # required for superseded
  evidence:                       # required for achieved
    - .ai/tasks/validation/<report>.md @ <sha>
  children: [342, 343, 362, 365]  # derived, not hand-maintained
```

The single load-bearing mechanic is `statement` copied at admission. Without it we have only moved
the pointer; with it the objective survives deletion of the plan, the report, the audit and every
task file.

### 9.3 Five gates, at the five points where intent leaks

| # | Gate | When | Rule | Replaces |
| --- | --- | --- | --- | --- |
| **G1** | Objective admission | `plan-tasks` step 2, before authoring | every finding that will generate work gets an objective row; tasks require `objective:`; a task with none must be a keep-the-lights-on task and say so | the missing link |
| **G2** | Research closure | when a research task leaves `todo/` | `research_verdict: go\|go-with-changes\|no-go` plus one disposition per residual item, each pointing at an objective or a register row; a research task cannot close with an undisposed item | `contracts.md:32` as applied to research |
| **G3** | Withdrawal is a state, not a deletion | on `no-go` | dependents get `status: rejected` with decider, rationale and the verdict that killed them; the file moves, it never disappears | `SKILL.md:48` |
| **G4** | Objective close-out | milestone acceptance, **before** the purge | every objective owned by the milestone is `achieved` (with evidence at a pinned revision), `rejected`, or `deferred` (with re-entry); an undisposed objective refuses acceptance | the current purge, which destroys the evidence of the claim |
| **G5** | Rolling review | `roadmap-check` in CI | flags objective `active`/`deferred` past `revisit_by`; `in-progress` with zero open tasks but active objectives; unresolved `objective:`; dangling or cyclic `depends_on` | the 57-warning floor |

### 9.4 The view

One dataset, rendered into `docs/ROADMAP.md` beside the existing `Now` block, never hand-edited:

| Milestone | Status | Objectives | Active | Achieved | Rejected | Deferred | Unowned |
| --- | --- | --- | --- | --- | --- | --- | --- |
| TRR-02 | in-progress | 13 | 4 | 5 | 2 | 2 | **0** |
| PA-ING-05 | in-progress | 8 | 0 | 8 | 0 | 0 | 0 |

The **Unowned** column is the answer to "which promise is currently nobody's job" — the query that
would have caught `O3`, `OI-3`, `OI-5` and `THEISS-03` on the day each was created.

### 9.5 The research lifecycle, corrected

**Before:** research task done → objective conceptually complete → file deleted → objective gone.
**After:** research task `achieved` (verdict + residuals disposed) → **objective stays `active`**
until its implementation and verification land → objective becomes `achieved` only at G4, with
evidence → **objective remains in the ledger permanently.**

The research task is still allowed to be terminal. It was never the objective.

---

## 10. Decisions

| # | Decision | Options | Recommendation |
| --- | --- | --- | --- |
| **D1** | Adopt a durable objective ledger as a new artifact class | (a) new `.ai/objectives.yaml`; (b) extend `.ai/roadmap.yaml`; (c) new sections in the register; (d) a full ADR per finding | **(a)**. (b) breaks "registry is milestone state only". (c) turns the register into a status board, which it forbids. (d) is a 3-file write-up per finding. |
| **D2** | Objective identity = promoted finding id | (a) reuse finding ids; (b) new `OBJ-NNN` ids with `derived_from` | **(a)**, with `derived_from` available for genuinely new objectives. Reuse keeps ~110 existing findings addressable with no re-authoring. |
| **D3** | Amend the retention philosophy | (a) keep "only the present is kept" verbatim and exempt objectives; (b) restate the Purpose table | **(a)** — a one-clause amendment: *"Only the present is kept, except the outcome ledger: what was promised and how it ended is a present-tense obligation, not history."* **This is the gate decision; nothing else can be implemented before it is answered.** |
| **D4** | Task closure becomes state-bearing | (a) tri-state in the file, directory stays a queue (`development-process.md:93` already says status wins); (b) also rename `done/` → `closed/` | **(a) now**. (b) is churn with no semantic gain; revisit only if `done/` keeps misleading people. |
| **D5** | Withdrawal never deletes | (a) move to `done/` with `status: rejected`; (b) new `cancelled/`; (c) leave in `todo/` as rejected | **(a)**. (b) creates a third queue for a rare event. (c) pollutes dispatch selection. |
| **D6** | Research tasks must record a verdict plus residual dispositions | (a) required fields, gate-enforced; (b) advisory only | **(a)**. Advisory is what exists today, and 0 of 15 research tasks record a verdict. |
| **D7** | Milestone acceptance refuses on undisposed objectives | (a) blocking; (b) warning | **(a)**. This is the only gate that makes the ledger real; a warning would reproduce the 57-warning floor. |
| **D8** | Extend `roadmap-check` rather than build a second tool | (a) extend `.ai/tools/roadmap.py`; (b) new checker | **(a)**. It is already in CI, already reads the registry and the queue, and takes ~2.4 s. |
| **D9** | Consolidate the four planning-runtime trees (`.opencode/agents`, `.codex/agents`, `.kilo/`, `.ai/config.json`) | (a) retire legacy, one authoritative set; (b) leave | **(a)**, but as a **separate** follow-up. Flagged because `.kilo/commands/plan/refine-rejected-tasks.md` still points at a retired command. |

---

## 11. Change inventory

### New artifacts

| Path | Purpose |
| --- | --- |
| `.ai/objectives.yaml` | the durable outcome ledger (D1) |
| `docs/roadmap/objectives.md` (or a section of `ROADMAP.md`) | generated human view plus the rules of the ledger |
| `.ai/objectives/templates/objective_template.yaml` | record schema, matching repo convention |

### Documentation

| File | Change |
| --- | --- |
| `docs/00-overview/development-process.md` | **the main edit.** Add `Objective` to the artifact table with its retention rule; amend Purpose clause 3 (D3); add the five gates; rewrite the task-lifecycle terminal states; correct §7.1 of this review; reconcile the template-drift open decision at `:100`; add objective coverage to the `Checks` contract table |
| `docs/ROADMAP.md` | the generated objectives projection |
| `docs/roadmap/r-0N-*.md` | objective rows per track, mirroring the ledger |
| `docs/00-overview/decision-register.md` | no structural change; stop citing `.ai/research/*` as the durable proof of a ruling — cite the ruling text |

### Task schema

| File | Change |
| --- | --- |
| `.ai/tasks/templates/task_template.yaml` | add `objective:` (required unless keep-the-lights-on), `research_verdict:`, `residual_items:` (id → disposition), `closure: {state, decided_by, date, rationale}`; **reconcile the drift** — `executor`, `verification_owner`, `validate_gate`, `research_gate`, `deliverables` either enter the schema or leave the queue |
| `.ai/tasks/done/*` | migration: resolve the status contradiction (D4); do not leave 62 files wrong |

### Skills and agent instructions

| File | Change |
| --- | --- |
| `plan-tasks/SKILL.md` | new step between 2 and 3 (**objective admission**); step 5 rewrites the `no-go` branch as G3; step 7's review becomes coverage **against the ledger**, not only against the input list |
| `plan-tasks/references/decomposition-rules.md` | research-gate protocol gains G2; the unenforced prohibition at `:60` becomes a checked rule |
| `implement-multiple-tasks/references/contracts.md:32` | the completion ritual gains state-bearing closure, and for `type: research`, verdict plus dispositions before the move |
| `validate-implementation/SKILL.md` + `references/findings-and-tasks.md` | closure ledger becomes **against objectives**, not only against the previous report; the validator owns G4 |
| `implement-plan-multiagent/SKILL.md` | same closure contract |
| `spec-preparation/SKILL.md` | upstream: a problem statement admits objectives, not just findings |
| `.opencode/agents/*.md`, `.codex/agents/*.toml` | Tech Lead owns G1/G4; an implementor cannot self-close a research task; a validator cannot accept a milestone with undisposed objectives |
| `AGENTS.md` | one rule: *an objective is closed by evidence, a rejection, or a bounded deferral — never by a moved file* |

### Validation

| Mechanism | Change |
| --- | --- |
| `.ai/tools/roadmap.py` | G5 checks: objective resolution, state vocabulary, disposition completeness, `revisit_by` expiry, `in-progress` with zero open tasks, `depends_on` dangling/cyclic, research task without a verdict, **done-status contradiction promoted WARN → FAIL** |
| `.github/workflows/ci.yml` | no change; the `Roadmap contract` step already runs the check |
| gate report | G4 must produce a per-objective disposition table in the consolidated validation report |

### Hygiene found during the review (separate, low risk)

8 orphan research reports; 5 unresolved `source_reference` paths; 4 duplicate plan prefixes;
`309`/`339` claiming a milestone while stating they are outside milestones; `.ai/problems/` absent
from the artifact table; `order_template.yaml` orphaned by the retired command.

---

## 12. Sequencing

1. **Ledger, schema and docs** — objective entity, template, the `development-process.md` amendment.
   No behaviour change yet.
2. **Backfill** — objectives for open work in `TRR-01/02`, `PA-ING-05/06`, `IA-01`, `M03`, **plus the
   four known-lost items** (`O3`, `OI-5`, `THEISS-03`, and the five decisions in research `307` §9),
   so the leaks already known are closed rather than only future ones.
3. **Gate enforcement** — G5 in the checker, then G1/G2/G3 in the skills.
4. **G4 blocking at acceptance** — last, because it is the only step that can delay a milestone.
5. **Cleanup batch** — the hygiene list above and D9.

Do not bundle 1–4, and do not start 4 before a milestone has passed G1–G3 once in practice.

---

## 13. Rejected options

- **Making research tasks non-terminal.** Symptom-level; fails identically once a *design* or *audit*
  task raises a residual.
- **A full requirements-management layer** (RTM, suspect links, revision-aware coverage). Justified
  for ISO 26262 / DO-178C programmes; overengineering here, and forbidden by `AGENTS.md` rule 5.
- **Retaining plans and research in full.** The retention policy stays; only dispositions become
  durable.
- **Modelling the whole link taxonomy.** One reverse edge (`objective ← task`) plus dispositions is
  enough. The taxonomy in Appendix B is the ceiling, not the target.
- **Retroactive surgery on amendment blocks in task files.** The append-only discipline is the
  strongest property the workflow has; the ledger reduces the pressure on it, which is the point.

---

## 14. Residual risks

| Risk | Mitigation |
| --- | --- |
| The ledger becomes a second backlog nobody prunes | G5 expiry check; `revisit_by` on every deferral; prune on schedule and record the prune |
| Objective count inflates to restate the plan (Gothelf's "OKRs back-filled to fit the backlog") | admission requires a finding id and an evidence obligation; an objective with no evidence line is not admitted |
| The 62-file migration is churn with low value | migrate only open work plus the known-lost items; historical `done/` files die at acceptance anyway |
| G4 delays a milestone that is genuinely done | `deferred` with a named owner and `revisit_by` is a legal disposition; the gate forbids silence, not deferral |
| New ceremony on small fixes | keep the existing "not milestone work" escape, but require the objective to be recorded as `deferred`/`rejected`, not omitted |

---

## 15. If you are picking this up cold

1. Read §6 — it is the whole finding in five lines.
2. Run the script in Appendix C. It takes seconds and reproduces every number in §4. Confirm the
   counts before trusting any of them; they are point-in-time and will drift.
3. Read `contracts.md:32` and `development-process.md:69` — the two lines that define the defect.
4. **Do not write code.** The gate is D3: whether the outcome ledger is exempt from "history is not
   an asset". Until a maintainer rules on it, every change in §11 is unauthorised.
5. If D3 is answered yes, start at §12 step 1, and open a milestone for it — an agent must not write
   the registry row; propose the row and let the maintainer accept it.
6. Known open questions: (a) D3; (b) whether D9 and the hygiene list belong in the same effort
   (recommendation: separate); (c) whether the four known-lost items should be backfilled before or
   after G1 is enforced (recommendation: before, so the migration exercises the gate).

---

## Appendix A — Evidence inventory

Authoritative (defines behaviour):

- `AGENTS.md` — 18 repository rules.
- `.agents/skills/plan-tasks/SKILL.md`, `references/decomposition-rules.md` — the planning procedure.
- `.agents/skills/implement-multiple-tasks/SKILL.md`, `references/contracts.md` — batch execution and
  the task-move completion ritual.
- `.agents/skills/implement-plan-multiagent/SKILL.md` — plan-file execution variant.
- `.agents/skills/validate-implementation/SKILL.md`, `references/findings-and-tasks.md`,
  `references/review-design.md` — review, verdicts, rework handoff, closure ledger.
- `.agents/skills/spec-preparation/` and the `audit-*` skills — upstream finding production.
- `docs/00-overview/development-process.md` — artifact table, both lifecycles, plan contract, gates,
  validation vocabulary, retention. Single source of truth.
- `docs/00-overview/decision-register.md`; `docs/90-adr/adr-00{4..8}-*.md` — rulings.
- `.ai/roadmap.yaml` — the only milestone state, with its own write-authority header.
- `.ai/tools/roadmap.py` — `check` (10 FAIL / 3 WARN classes) and `render`.
- `.ai/tasks/templates/task_template.yaml` — field schema (stale, see §7.2).
- `.ai/tasks/todo/` (17 files), `.ai/tasks/done/` (102), `.ai/tasks/validation/` (11).
- `.ai/research/` (22 reports plus subdirectories) — the only home of research findings.
- `.ai/plans/` (18 plus subdirectories) — batch plans.
- `.opencode/agents/*.md`, `.codex/agents/*.toml` — two parallel agent-definition trees.

Derived or mirrored:

- `docs/ROADMAP.md` — the `Now` block is generated; the rest is hand-maintained prose.
- `docs/roadmap/r-0{1..4}-*.md` — per-track mirror of the registry.
- `.ai/context/commands.md` — mirrors `.kilo/rules/commands.md` (declared SSOT for commands).

Unowned or legacy:

- `.ai/problems/` (7 files) — absent from the artifact table, no retention rule, yet used as intake.
- `.ai/tasks/templates/order_template.yaml` — legacy `order.yaml` model.
- `.kilo/commands/plan/*` — retired by `SKILL.md:12`, still referenced by
  `refine-rejected-tasks.md`.
- `.ai/config.json` — knobs for an older harness; referenced by no skill.

---

## Appendix B — References

Living roadmaps and outcomes:

1. Cagan, M. (2015). *The Alternative to Roadmaps*. SVPG.
2. Cagan, M. & Castro, F. (2025). *Outcomes Are Hard*. SVPG.
3. Gilad, I. (2022). *Your Roadmap Isn't Really a Road Map*.
4. Utz, J. (2024). *Successful Roadmaps Avoid One Thing: Drift*. Product Coalition.
5. Google re:Work. *Set goals with OKRs*.
6. Doerr, J. (2019). *Google's OKR Playbook* — committed vs aspirational, carry-forward.

Discovery and planning horizons:

7. Torres, T. (2023). *Opportunity Solution Trees*. Product Talk.
8. Torres, T. (2023). *Assumption Testing*. Product Talk.
9. Patton, J. (2017). *Dual Track Development is not Duel Track*.
10. PMI. *Rolling Wave Approach Project Management*.
11. PMI (1998). *Rolling Wave Project Planning*, Seminars & Symposium.
12. Shore, J. *Adaptive Planning*, Art of Agile Development, 2e.

Traceability and dependencies:

13. INCOSE (Wheatcraft). *Traceability*.
14. Lorit Consultancy (2023). *To V or not to V* — DO-178C derived requirements, ISO 26262-8 §6,
    IEC 62304 §5.7.
15. OpenFastTrace. *System Requirements* — link semantics and the orphaned/outdated defect taxonomy.
16. Doorstop. *README* — file-per-requirement, suspect links.
17. PMI (2026). *PMI Lexicon of Project Management Terms* v5.0 — FS/SS/FF/SF, critical path.
18. PMI. *Practice Standard for Scheduling* — critical path vs critical activities; open ends.
19. Atlassian. *Link work items* (Jira Cloud) — nine paired link types.
20. Linear. *Issue properties*; *Concepts* — minimal relations, duplicate as status.
21. GitHub Docs. *Best practices for Projects*; *Managing issue types*.

Decisions and terminal states:

22. Nygard, M. (2011). *Documenting Architecture Decisions*.
23. adr.github.io. *ADRs*; *MADR* — status vocabulary incl. `rejected`, `superseded by`.
24. UK GDS (2026). *Documenting architecture decisions* — "the work isn't done until the decision is
    implemented".
25. Shore, J. (2010). *Spike Solutions*; Scrum.org *Product Backlog Refinement* — spike definition
    and timeboxing.
26. Schwaber, K. & Sutherland, J. (2020). *The Scrum Guide* — "fulfil (or abandon) one objective".
27. Scrum.org. *What is the Definition of Done?*; *Acceptance Criteria Aren't Enough*.
28. Agile Business Consortium. *What is MoSCoW Prioritization?* — "Won't have *this time*".
29. Gothelf, J. (2022). *OKR Anti-pattern: Creating OKRs to "fit" your backlog*.

Anti-patterns:

30. Cutler, J. (2016). *12 Signs You're Working in a Feature Factory*.
31. Perri, M. (2018). *Escaping the Build Trap*.
32. Scrum Alliance (2020). *Scrum Anti-Patterns: Large Product Backlog*.
33. ProdPad (2026). *The Danger of Bottom-Up Roadmaps* — backlog gravity, orphaned objectives.

Agentic workflows:

34. Anthropic (2024). *Building effective agents* — orchestrator-workers, evaluator-optimizer.
35. Anthropic (2025). *How we built our multi-agent research system*.
36. Anthropic (2025). *Effective context engineering for AI agents* — context rot, compaction.
37. Anthropic (2025). *Effective harnesses for long-running agents* — initializer, progress file.
38. GitHub Blog (2025). *Spec-driven development with AI*; Spec Kit docs — read-only `analyze`,
    append-only `converge`.
39. Kiro docs. *Feature Specs* — requirements-first/design-first, task→requirement trace.
40. Böckeler, B. (2025). *Understanding Spec-Driven-Development*. martinfowler.com.
41. DORA (2025). *State of AI-assisted Software Development* — AI as amplifier.

---

## Appendix C — Reproduction

Counts in §4 come from this script. Run it from the repository root with the project's Python
(`uv run python ...` or any environment with PyYAML).

```python
import collections
import pathlib

import yaml

root = pathlib.Path(".ai/tasks")
rows = []
for directory in ("todo", "done"):
    for path in (root / directory).glob("*.yaml"):
        doc = yaml.safe_load(path.read_text(encoding="utf-8", errors="replace"))
        if not isinstance(doc, dict):
            continue
        rows.append(
            dict(
                file=path.name,
                dir=directory,
                id=str(doc.get("id")),
                type=doc.get("type"),
                status=doc.get("status"),
                deps=[str(x) for x in (doc.get("depends_on") or [])],
                verifies=[str(x) for x in (doc.get("verifies") or [])],
                milestone=doc.get("roadmap_milestone"),
                findings=doc.get("source_findings"),
                source=doc.get("source_reference"),
            )
        )

print("tasks:", len(rows))
print("by type:", collections.Counter(r["type"] for r in rows))
print("done/ with status != done:",
      sum(1 for r in rows if r["dir"] == "done" and r["status"] != "done"),
      "of", sum(1 for r in rows if r["dir"] == "done"))

referenced = collections.Counter()
for r in rows:
    for x in r["deps"] + r["verifies"]:
        referenced[x] += 1

research = [r for r in rows if r["type"] == "research"]
print("research:", len(research))
for r in sorted(research, key=lambda r: r["id"]):
    print(f"  {r['id']:>4} dir={r['dir']:<4} status={r['status']!s:<8} "
          f"milestone={r['milestone']!s:<8} dependents={referenced[r['id']]}")

findings = collections.defaultdict(list)
for r in rows:
    fs = r["findings"] or []
    if isinstance(fs, str):
        fs = [fs]
    for f in fs:
        findings[str(f)].append(r["id"])
print("findings with exactly one task:", sorted(k for k, v in findings.items() if len(v) == 1))
print("total distinct finding ids:", len(findings))

missing = sorted({str(r["source"]) for r in rows if r["source"] and not pathlib.Path(str(r["source"])).exists()})
print("unresolved source_reference:", len(missing))
for m in missing:
    print("  ", m)

orphan_reports = sorted(
    p.name for p in pathlib.Path(".ai/research").glob("*.md")
    if p.name.split("-")[0] not in {r["id"] for r in rows}
)
print("research reports with no owning task:", orphan_reports)
```

Two counts in §4 are not produced by this script: the `roadmap-check` verdict (run
`.\Makefile.ps1 roadmap-check` — it reported `0 fail, 62 warn` at `040dd7f9`) and the four duplicate
plan prefixes (check `.ai/plans/*.md` filenames).
