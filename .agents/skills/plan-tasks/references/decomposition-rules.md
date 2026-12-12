# Decomposition rules

These are the planning heuristics the [plan-tasks procedure](../SKILL.md) applies. The [development process](../../../../docs/00-overview/development-process.md) holds the rules that apply to every artifact; this file holds the split reasons, the duplicate test, the anchor taxonomy, the design boundary check, the risk signals, the research-gate protocol, the precedence order and the verification threshold.

## When to split

Classify first, and record the classification with its reason in the plan. An **independently executable unit** has its own oracle and a reviewer can reject it alone. A **decision cycle** — audit, research, decision and implementation sharing one decision and one consequence — is not a split candidate: the [procedure refuses to emit it as sibling tasks](../SKILL.md#decomposition) and states it as one execution batch, whose authoring rules are the process contract's rather than these heuristics.

Split only for one of four reasons, and name the reason in the plan:

1. **Dependency isolation** — one part can be dispatched before another without a fake dependency.
2. **Risk containment** — the risky part can be reviewed, reverted or reworked without dragging the safe part with it.
3. **Parallel execution** — two implementors can work without touching the same file.
4. **Independent reviewability** — a reviewer can accept or reject the part on its own evidence.

Never split because a batch looks large, because two changes touch the same file, or because a task "feels big". Never merge two findings that a reviewer would accept or reject separately, and never mix infrastructure and feature work in one task: a rollback of one half would strand the other.

## Semantic targets

A task points at a module, class, function, method, route, protocol, setting key, enum member, error code, storage key or configuration key. It never points at a line number, a file offset or "around the call to X".

Where a change sits between two symbols, name the boundary rather than a position: after `validate_file` succeeds and before `create_log(STARTED)`; inside the transaction that publishes rows; at the route decorator's `responses` entry. A boundary survives reformatting; a line number does not.

## The duplicate test

Two candidate tasks are duplicates when all three hold:

1. the objective is the same in one sentence;
2. the primary symbol targets overlap;
3. the intended change is semantically equivalent.

If all three hold, one task is wrong — merge them. If only one or two hold, keep both and state the difference in each task's `description`. When the third holds but the first two do not, the duplicate is in the finding, not in the task: return it to the requester.

## Shared files and serialization

Two tasks that edit the same file are serialized by `depends_on`, even when their logic is independent. One implementor works at a time on a shared module; parallel implementors are allowed only across disjoint file sets. State the shared file in both tasks so the ordering survives a later re-plan.

One block of execution is one implementor session and one commit. A task that cannot land atomically is reported back for a further split rather than committed in halves.

## Risk signals

Score every candidate against these seven; a single hit makes the task risky, and a risky implementation task waits behind research.

1. The change crosses a layer boundary or a published contract.
2. It alters an error vocabulary, a status code or a wire shape a client already consumes.
3. It touches concurrency, locking, a transaction boundary or a lifecycle.
4. It changes storage, a migration or a persisted format.
5. Existing tests pin the behavior being changed.
6. The blast radius is uncertain — you cannot confidently name every downstream consumer.
7. The change is observable to an operator without a code read: a metric, a log contract, a health signal, a runbook step.

## Research gate protocol

A research or audit task answers one question and closes with one `research_verdict` plus one `residual_items` entry per material finding. The closure fields and the actor who may write them are in [Closure](../../../../docs/00-overview/development-process.md#closure); this section governs only what each verdict releases.

| Verdict | What it authorises | What the planner must do |
| --- | --- | --- |
| `go` | The dependent proceeds as specified — but only once the verdict and every material finding's disposition are recorded. | Release the dependent. A research or audit closure with any material finding undisposed is refused. |
| `go-with-changes` | The dependent proceeds only with the named adjustments. | Amend the dependent's requirements with an attributed amendment before dispatch, keep the original requirements inspectable, require independent review of the amendment, then release. |
| `no-go` | Nothing: the approach is refused. | Cancel every dependent with authority, reason, date and the source verdict id; name the rejected approach in an objective amendment; leave the objective active; release nothing. |

Four rules keep the gate honest:

- **`no-go` cancels, it never deletes.** A dependent is closed `cancelled`, so its record and id stay resolvable for a retry and for the archive receipts. The objective is not cancelled; it stays `active` with the rejected approach named and the alternative recorded. A cancelled prerequisite releases no dependent.
- **A verdict is not an implementation authorisation.** A favourable verdict, including `no-change`, says what the evidence proved, not that new code may be written. `no-change` is disposed `verified_no_change` against the criteria at the recorded revision and never reads like `no-go`.
- **One question's `no-go` can mean "owner decision required".** When the refused approach was the only one assessed and the real question is a product ruling, the finding is a `pending_decision` with its owner and what the answer unblocks; only the refused approach's dependents are cancelled.
- **Dispositions survive the report.** Every material finding's disposition lives in the task record, because the report that carried it is deleted with its milestone.

The research task carries the exact question, the alternatives compared, the evidence that settles it, and the acceptance criteria stating what a `go` must prove. An implementing task declares the research id in `depends_on`; a `blocked_by` entry naming the task is the same gate.

A research task is not a place to park an unmade product ruling: a decision that only the owner can make goes to the [decision register](../../../../docs/00-overview/decision-register.md), and the dependent waits for that row rather than for the research task.

## Precedence when heuristics disagree

Resolve in this order, and record the choice when it changes the shape of the plan:

1. safety — a safe decomposition beats a faster one;
2. the existing architecture — a split that respects current boundaries beats a cleaner one that moves them;
3. higher-confidence evidence — a measured fact beats a plausible assumption;
4. incremental delivery — the smaller reversible step beats the complete rewrite.

## Design boundary check

Run this before splitting a change that moves a boundary — a new field, a new consumer, a new adapter, a new publication seam.

Trace one real path from its entry point across every boundary it crosses, and classify each assumption it rests on: a product rule, a fact owned by the source or the adapter, or an implementation choice. Test the proposed boundary against one plausible change: a second consumer, a new field, a second implementation of the same interface. When the current pattern forces coupling that the change does not need, compare it with the smallest viable alternative and state why the chosen shape wins.

Record four things in the task or plan: the recommended design, its trade-off, the compatibility impact, and one acceptance check that proves the boundary holds. Add an interface only where it protects a real boundary or removes duplicated policy; an interface that exists to make the diagram tidy is a cost, not a contribution.

A boundary that cannot be named in one sentence — "the aggregate writer owns dimension identity", "publication resolves the effective filters once, inside the transaction" — is not yet a boundary, and splitting work along it will produce two tasks that cannot be reviewed separately.

## Verification threshold

Verification lives inside the implementing task when the behavior is observable through an existing test surface and the risk signals are absent. It becomes a separate verification task when the work crosses modules, needs a live environment, or produces an artifact nobody else checks. A verification task names what it verifies, the commands it runs, and the pass criteria; it never restates the implementation.
