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

## Integrated acceptance

A batch parent is accepted as one integrated outcome, not as the sum of its members' verdicts. Four checks decide it, each at the pinned revision and each recorded as its own finding row when it fails:

- **Criterion mapping.** Every parent criterion `AC1…ACN` maps to evidence exactly once, by stable position: no criterion silent, none covered twice.
- **Independence.** `closed_by` differs from the batch `executor`; the lane that coordinated or executed the batch never accepts it.
- **Disposition.** Every research or audit member carries a terminal disposition, so a `no-go` is a rejected approach rather than an open member.
- **Authorisation.** A cancelled member is covered by an owner-authorised amendment; cancellation without one leaves the parent unable to close.

A failed check is rework **inside the batch**: it goes to [plan-tasks](../../plan-tasks/SKILL.md) as `REPLAN` against the same parent, which repairs the criterion's evidence, adds a member, or records the amendment. It never becomes a new task beside the batch, and it never becomes a reason to cancel the parent. The process clause is [Execution batches](../../../../docs/00-overview/development-process.md#execution-batches); the closure helper's `BATCH-*` codes report the same conditions at write time.

**Effective requirement.** Every criterion is judged on its effective text, derived once from the ledger's approved amendment history, and never on the admitted text it replaced. When the two differ the report shows both beside the authority that approved the change and the revision it was approved at, so a reader sees what was promised and what the unit is now held to. Evidence recorded before the amendment proves the earlier text and refuses the criterion, however close the two readings are: the gate reports `stale-evidence`, and an approval the authority policy does not permit is `unauthorised-amendment`. Both are blocking findings at the pinned revision, and neither is downgraded because the text change looks small.

## Disposition and handoff

The handoff contract — the operation, its inputs, the output consumed verbatim, the permission barrier and the resume rule — is stated once in [the skill's planning handoff](../SKILL.md#6-planning-handoff). Task authoring, reopen-before-create and every decomposition rule stay with [plan-tasks](../../plan-tasks/SKILL.md) and [its rules](../../plan-tasks/references/decomposition-rules.md); this file keeps only findings, verdicts, gates, the report and the graph spec.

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
- The graph is the one [plan-tasks](../../plan-tasks/SKILL.md) returns with its contract; copy it, never re-derive a node or an edge from the report prose.
- Solid arrows for task dependencies, dashed arrows for roadmap gates or external inputs that are not tasks.
- Arrows always run prerequisite to dependent. Every node appears once.
- Accepted units leave the active view and live in the closure ledger; do not draw them.
- Mark readiness and blockers in the node label, and keep the class names in a legend line under the diagram, so the mandated task/gate contrast is never doubled by a second palette.

```mermaid
flowchart LR
    A["276 · implementor · ready"] --> C["283 · implementor · pending"]
    B["279 · implementor · ready"] --> C
    G["G-CAPACITY · validator · blocked"] -.-> C
    classDef task fill:#cfe8ff,stroke:#2f6f9f,stroke-width:1px,color:#000000
    classDef gate fill:#ffffff,stroke:#2f6f9f,stroke-width:1px,stroke-dasharray:4 3,color:#000000
    class A,B,C task
    class G gate
```

Legend: solid = task dependency, dashed = roadmap gate, filled = task, outlined = gate.

## Advisory-new

An improvement that neither a plan nor a finding asked for is recorded as `ADVISORY-NEW` with a one-line cost and benefit, and it never blocks a verdict; whether it may become work is the user's decision, taken under [plan-tasks](../../plan-tasks/SKILL.md).
