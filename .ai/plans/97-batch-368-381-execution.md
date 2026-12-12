# Plan 97 — Batch 368–381 execution

| Field | Value |
| --- | --- |
| Plan | `97` — `.ai/plans/97-batch-368-381-execution.md` |
| Serving milestones | `TRR-02` — *Theiss dashboard follow-ups*, registered in `.ai/roadmap.yaml` with `plan: .ai/plans/92-theiss-dashboard-followups-acceptance.md`; `DAI-01` — *Dashboard interaction architecture and filter performance*, registered with `plan: .ai/plans/96-dashboard-interaction-and-render-isolation.md` |
| Rulings | `DIA-1`, `DIA-2`, `DIA-3`, `DIA-4` ([decision register → Dashboard interaction and rendering](../../docs/00-overview/decision-register.md#dashboard-interaction-and-rendering), maintainer ruling 2026-12-11) for the thirteen `DAI-01` tasks; `THF-06` ([decision register](../../docs/00-overview/decision-register.md), maintainer ruling 2026-12-10, research 348 §7 APPROVED) for task `368` |
| Inputs (read, not restated) | [Audit 17](../../.ai/audit/17-filter-interaction-latency.md) · batch audit `.ai/tmp/audit-batch-368-381.md` (signed, HEAD `80eb658c`, advisory `F1`, blocker `B1`) · [plan 93](93-theiss-dashboard-rework-and-ingestion-observability.md) (`THF-06`) · [plan 96](96-dashboard-interaction-and-render-isolation.md) (§2–§5) · task files `368`–`381` under `.ai/tasks/todo/` |
| Batch | 14 tasks, ids `368`–`381`; the assigned set, no id reused, renumbered or split further |
| Authoring contract | [development-process.md → Plan authoring](../../docs/00-overview/development-process.md#plan-authoring) |

This plan owns **dispatch only**. It adds no design decision, no boundary, no measurement and no rejected
alternative. Every design question this batch contains is answered elsewhere: `368` by plan 93's `THF-06`
row and research 348 §7, `369`–`381` by plan 96 §4 (order and shared-file serialisation) and §5
(boundaries A–F). Where a task file and this plan disagree on what must be proven, the task file wins; where
this plan and the registry disagree on what the milestones accept, the registry wins. This plan carries no
task status, no status column, no roadmap table and no milestone state; task state is read from the task
files and milestone state from `.ai/roadmap.yaml`.

`382` exists in `.ai/tasks/todo/` and depends on `376`–`381`. It is the milestone gate, not a member of
this batch, and nothing here dispatches it.

## 1. Authority map

One design authority per task. A dispatched Implementor reads the authority named for its task and does not
re-derive it; this plan resolves nothing on the task's behalf.

| Task | Design authority |
| --- | --- |
| `368` | Plan 93, row `THF-06`, plus research 348 §7 (approved 2026-12-10) — the accepted rule R1–R8 |
| `369` | Plan 96 §5.A (render isolation boundary) on the §4 wave-1 slot |
| `370` | Plan 96 §5.B (server read shape boundary) on the §4 wave-1 slot |
| `371` | Plan 96 §5.B, row-predicate identity of the option context, on the §4 wave-2 slot |
| `372` | Plan 96 §5.B (computation boundary and explicit uncomputed coverage) on the §4 wave-3 slot |
| `373` | Plan 96 §5.C (per-control authority) on the §4 wave-4 slot |
| `374` | Plan 96 §5.C (declaration and the evidence-based gate) on the §4 wave-5 slot |
| `375` | Plan 96 §5.D (cross-template reach), read-only enumeration |
| `376` | Plan 96 §5.D, remediation scoped by `375`'s matrix |
| `377` | Plan 96 §5.E (protection of the interaction contract) |
| `378` | Plan 96 §5.E (option-read contract and the latency benchmark) |
| `379` | Plan 96 §5.F (normative standard) |
| `380` | Plan 96 §5.F (managed query interaction contract) |
| `381` | Plan 96 §5.F (template authoring guidance) |

Nothing in this plan is a design authority. A finding that a boundary in §5 cannot be met is returned to
the task's named authority and the maintainer, not settled at dispatch.

Three cards carry an attributed amendment dated 2026-12-11: `368` and `374` from the batch audit, `369` from
the Validator. Each is a dispatch precondition already discharged in the card itself: `368`'s acceptance
evidence scope already existed in its focused suite and in the shipped V2 action row; the card's earlier
wording claiming otherwise is withdrawn (Validator R-4, `.ai/tmp/validate-plan-97.md`), and the audit's
advisory `F1` is withdrawn with it; `369`'s plot counter is split into the test-only mock counter and the
`import.meta.env.DEV` probe (Validator R-2 / `F3`); `374`'s documentation change named a document sentence
that does not exist (audit blocker `B1`). No other card is amended by this plan.

## 2. Dispatch slots

Serial execution: these are slots in a queue, not parallel lanes. An Implementor takes one slot, finishes
its task and hands over. Braces mean "eligible as a set, in any order within the slot", never "run
concurrently". The order below reproduces the tasks' `depends_on` edges exactly.

| Slot | Tasks | Edge that creates the slot |
| --- | --- | --- |
| W1 | `{368, 369, 370, 375}` | `369`, `370`, `375` declare no task dependency; `368`'s only predecessor is the research task `348` whose approved ruling it implements, so `368` is independent of every `DAI-01` task and may be taken first |
| W2 | `371` | `371` ← `370` (same option read path in `dashboard_query_repo.py`) |
| W3 | `372` | `372` ← `369`, `370`, `371` |
| W4 | `373` | `373` ← `369`, `371`, `372` |
| W5 | `374` | `374` ← `372`, `373` |
| W6 | `{376, 377, 378, 379, 380}` | `376` ← `375`, `369`, `373`, `374`; `377` ← `369`, `373`, `374`; `378` ← `370`, `371`, `372`, `374`; `379` ← `369`, `373`, `374`; `380` ← `372`, `374`, `371` |
| W7 | `381` | `381` ← `379`, `380` |

W1 is the only slot with genuinely disjoint surfaces across its four tasks (`368` upload and dashboard
actions, `369` render path, `370` repository date bounds, `375` read-only). Every later slot is serialised
because the task that follows writes a module its predecessor wrote, exactly as plan 96 §4 records.

## 3. Constraints

1. **One Implementor at a time.** A slot is opened to one Implementor and closed when that task's evidence
   exists. No two tasks in flight from different slots.
2. **Never two writers in one module.** The serialisation plan 96 §4 names is binding: the shared host
   `ManagedDashboardView.tsx` is written by `369`, then `373`, then `374`, then `376`, and by no other task;
   `ManagedChartCard.tsx` by `369` then `372`; `managedDashboardState.ts` by `372`, then `373`, then `374`
   and `376`; `dashboard_query_service.py` by `371`, then `372`, then `374`;
   `dashboard_query_repo.py` by `370`, then `372`; `docs/07-frontend/architecture.md` by `374`, then `379`.
   `368` writes `ManagedDashboardActions.tsx` (including the new exit-prop wiring) and
   `ManagedBatchUploadModal.tsx` itself, but not `ManagedDashboardView.tsx`; no other task writes either of
   the two files `368` owns.
   A task that finds a third writer inside its own slot stops and reports rather than merging the writes.
3. **Shared-module ownership against open tasks `365` and `339`.** For the duration of this batch the batch
   owns `src/mkobi/services/dashboard_query_service.py`,
   `src/mkobi/db/repositories/dashboard_query_repo.py`,
   `docs/02-dashboards/dashboards-managed-query-api.md` and
   `tests/dashboard_packages/test_dashboard_query_coverage.py`. `370`, `371`, `372`, `374`, `378` and `380`
   write those surfaces here. Neither `365` nor `339` runs in a slot of this batch, and whichever of them
   dispatches later re-reads the surface before its first commit, as both of their `coordination:` blocks
   state. `368` shares nothing with either.
4. **The `372` guard survives.** The `chart_ids`-empty coverage guard `372` introduces is a permanent
   invariant of the option read, not a local guard for one task: `374`, `378` and `380` must leave it
   intact, and no later task may relax it to make a read easier to classify.
5. **Evidence homes.** Per-task evidence lands under `.ai/tmp/dai-01/` (backend logs, request logs, diff
   extracts) and under `.ai/tmp/` for the tasks that name another path there; `375` writes its matrix to
   `.ai/audit/18-dashboard-template-compliance.md` and `378` writes its benchmark record to
   `.ai/research/dai-01-option-read-benchmark.md`. A task whose `acceptance_evidence` names an artefact
   ships that artefact; a criterion proven only in prose is not dispatched as complete.
6. **Documentation tasks.** `379`, `380` and `381` are written by the `docs-specialist` and moved and
   committed by the Implementor holding the slot; the Implementor verifies the named sections exist and
   that the quoted text is in the page, and does not rewrite the documentation content. `375` is the
   read-only research task, and its matrix is the executable scope of `376`.
7. **Contract regeneration.** `372` and `374` each regenerate `.ai/context/openapi.json` and
   `frontend/src/shared/api/generated/api.ts` from the backend. Generated artefacts are never hand-edited;
   a human edit found in either file fails the slot.
8. **No task status here.** This plan does not say where any task stands, and no slot description may be
   read as a claim about state. The task files hold it.

## 4. Exit criteria

The batch is done when all of the following hold; none of them accepts a milestone.

1. The 14 moves are delivered: each of `368`–`381` has its acceptance evidence produced, at the paths its
   own card names, and each card's own criteria are the only acceptance test applied to it.
2. Both contract regenerations are clean: the document and the TypeScript projection regenerated by `372`
   and by `374` pass the drift check (`config-check --contracts`) with no hand edit in either artefact.
3. The batch Validator has issued a verdict over the delivered set, and every blocking finding it raised is
   either closed or returned to the owning card's authority as rework.
4. The documentation tasks `379`, `380` and `381` are committed separately from the implementation tasks,
   while `374`'s architecture-rule rewrite stays in its own implementation commit, as that task requires;
   code commits name their task id and milestone as the task lifecycle requires.
5. No milestone is transitioned. `TRR-02` and `DAI-01` acceptance, and the gate task `382` that proves the
   `DAI-01` conditions, stay with the validator and the maintainer after this batch closes.
