# 109 — DeepSeek task batch execution (the selected fifteen-record set)

This batch plan serves the selected DeepSeek batch — the fifteen task records `252`, `365`, `413`, `443`, `444`, `446`, `447`, `448`, `449`, `450`, `451`, `452`, `453`, `454` and `478` queued under [`.ai/tasks/todo/`](../tasks/todo/). It states the order, the dependencies, the choices already fixed, the limits the work must respect and the criteria that end the batch. The lifecycle, retention, closure and task-schema rules are owned by [Development Process → Plan authoring](../../docs/00-overview/development-process.md#plan-authoring) and are linked, never restated; this document carries no task state and no milestone state, and readiness is read from the planning graph rather than authored here.

- **Milestones served (every one registered in [`.ai/roadmap.yaml`](../roadmap.yaml)):** `PERF-02` (`446`, `447`, `449`), `MAINT-01` (`443`, `444`, `450`), `TRR-01` (`448`), `TRR-02` (`365`, `478`), `EB-01` (`413`) and `M03` (`252`). The join is each record's `roadmap_milestone`; no milestone row is quoted or changed here.
- **Milestone-less on purpose:** `454` (planning-corpus maintenance, classification and justification in its own record), `453` (backlog assessment entry of `PERF-R10`) and `451`, `452` (backlog assessment entries of `.ai/research/390-publication-reference-profile.md`). All four carry an empty `roadmap_milestone` and claim no milestone.
- **Objectives served:** `OBJ-005` (`252`), `OBJ-007` (`365`, `478`), `OBJ-011` (`365`), `OBJ-014` (`413`). Records `443`–`450` and `454` carry no `objective:` at this revision; authoring those references for `PERF-01`, `PERF-02` and `MAINT-01`, with their three objective rows, is task `454`'s own deliverable and no part of this plan.
- **Owner plan for the publication and test-environment work:** `443`–`450` are already described by [97-publication-capacity-and-test-environment.md](97-publication-capacity-and-test-environment.md) — its goal, decisions `D1`–`D4`, gates `G-MAINT-A`–`G-MAINT-F` and `G-PERF-A`–`G-PERF-D`, evidence homes and exit criteria are linked, not copied. This plan adds only the batch order, the reconciliation of the records still in the queue and the work plan 97 does not carry.
- **Source and evidence base:** the signed batch audit [`.ai/tmp/audit-batch-deepseek-15.md`](../tmp/audit-batch-deepseek-15.md) and its fifteen per-task reports `.ai/tmp/audit-<id>.md`, all observed at `3bd0457ce87c66e4e59e57b23ccee48c3d790c21` on 2026-12-17 (branch `worktree/mkobi-misty-tiger-cce09cab`). Every commit hash below was re-checked for ancestry at that revision.
- **Date and revision:** 2026-12-17 at `3bd0457ce87c66e4e59e57b23ccee48c3d790c21`.
- **Write scope of this plan:** this file, plus the two attributed record amendments reconciliation made in the same run (recorded in §7). `.ai/tasks/todo/` beyond those two records, `.ai/tasks/done/`, `.ai/roadmap.yaml`, `.ai/objectives.yaml`, `src/`, `tests/` and `docs/` are outside this planning write.

## 1. Order and dependencies

### 1.1 Work owed and dispatchable

| Order | Task | What the batch orders | Why this position |
| --- | --- | --- | --- |
| 1 | **`454`** | Dispatch: retrofit `PERF-01`, `PERF-02` and `MAINT-01` into the objective model | It writes `objective:` into the open `.ai/tasks/todo/` records it names — `443`–`450` among them, including `444`'s and `450`'s — and its own text requires it to read the live queue at execution. No record is closed or moved before it lands. |
| 2 | **`444`** | Dispatch: verify and correct the command reference in the SSOT and the mirror | Independent record with no prerequisite; edits `.kilo/rules/commands.md` and `.ai/context/commands.md` only, file-disjoint from `454` and `478`. It is listed after `454` solely because `454` writes its record. |
| 3 | **`478`** | Dispatch: reset the managed weekly zoom when the accepted week domain changes | Independent record whose only prerequisite (`356`) is terminal with closure; edits the renderer and its tests only; runs on host Node and may run in parallel with `454` and `444`. |
| 4 | **`443`, `450`, `446`, `448`, `449`, `447`, `453`** | Record-closure pass by the actor [Closure](../../docs/00-overview/development-process.md#closure) names | Sequenced strictly by the records' own `depends_on` edges and **only after `454` lands**. No implementor is dispatched to replay any of them: the work exists in the tree and the pass is evidence reconciliation, not implementation. |

Order inside the record-closure pass, one sentence: `443` then `450`; `446`; `448` then `449` then `447`; and `453` on its own, each closure citing the durable evidence in §6 and the revisions there mapped — never the purged `.ai/tmp` captures.

### 1.2 Held, not dispatched

| Task | Owner | What holds it | What removes the hold |
| --- | --- | --- | --- |
| **`252`** | Maintainer | Registry row `M03` and the record's own external blocker `release_registry_and_rollback` (registry namespace with enforced immutable tags, approved publish/pull identity, isolated qualified digest baseline); prerequisite `210` is held by the same maintainer inputs and its executor is `Codex`. | Maintainer supplies those release inputs; `210` is then executed by its own executor. |
| **`413`** | Maintainer | External blocker recorded in the task (`EB-3`): confirmation of admissible `PERF-01` negative-control evidence at the integrated revision, or approval of the reconciliation, and the integration at a recorded revision. | Maintainer clears `EB-3`; the record's internal text now agrees with its amended criterion (§7). |
| **`365`** | Product owner / maintainer | `OBJ-011`'s recorded `pending_decision` (does `10x` within the `30 s` budget remain the supported requirement at the measured `70.36 s` best / `90.76 s` median?) and the missing `research_verdict` on terminal record `375` that holds it in the planning graph. | Owner records the `OBJ-011` decision; the record owner named in §8 repairs `375` (see §8). No implementation is dispatchable under the record's forbidden substitutes. |
| **`451`, `452`** | Product owner | Product-owner decision of 2026-12-17: both are deferred this session and handled separately, and their `out_of_scope` forbids implementation. | The separate handling records the acceptance/decision. This batch touches neither file. |

### 1.3 Dependencies

- **Task edges inside the batch (from `depends_on`):** `443` → `450`; `443` → `447`; `446` → `447`; `448` → `447`; `449` → `447`; `450` → `447`; `448` → `449`.
- **Prerequisite outside the selected set:** `210` → `252` (`210` is a live record outside this batch, executor `Codex`). `252`'s other prerequisite `208` and `478`'s prerequisite `356` are terminal with closure and are not drawn.
- **Prerequisites that are not tasks (dashed):** `M03`'s maintainer inputs → `252` and `210`; `EB-3` → `413`; `375`'s missing verdict and the `OBJ-011` decision → `365`; the missing validation verdicts `.ai/tasks/validation/perf-02-verification.md` → `446`, `447`, `449` and `.ai/tasks/validation/maint-01-verification.md` → `443`, `444`, `450`.
- **Sequencing that is not an edge:** `454` has `depends_on: []` and is drawn without schedule arrows; its primacy over the record-closure pass is fixed in §2 (`F2`), because an edge would misstate the dependency both records declare.

```mermaid
flowchart LR
    T454["454 · DeepSeek · ready"]
    T444["444 · DeepSeek · ready"]
    T478["478 · DeepSeek · ready"]
    T443["443 · DeepSeek · ready"]
    T446["446 · DeepSeek · blocked"]
    T448["448 · DeepSeek · ready"]
    T449["449 · DeepSeek · blocked"]
    T450["450 · DeepSeek · waits on 443"]
    T447["447 · DeepSeek · blocked"]
    T453["453 · DeepSeek · ready"]
    T365["365 · DeepSeek · blocked"]
    T413["413 · DeepSeek · blocked"]
    T252["252 · DeepSeek · blocked"]
    T451["451 · DeepSeek · deferred by PO"]
    T452["452 · DeepSeek · deferred by PO"]
    T210["210 · Codex · blocked"]
    G_M03["M03 maintainer inputs · maintainer · open"]
    G_EB3["EB-3 integration and evidence · maintainer · open"]
    G_375["375 verdict · maintainer · missing"]
    G_OBJ011["OBJ-011 decision · maintainer · pending"]
    G_PERF02["perf-02-verification verdict · validator · missing"]
    G_MAINT01["maint-01-verification verdict · validator · missing"]

    T443 --> T450
    T443 --> T447
    T446 --> T447
    T448 --> T447
    T449 --> T447
    T450 --> T447
    T448 --> T449
    T210 --> T252
    G_M03 -.-> T252
    G_M03 -.-> T210
    G_EB3 -.-> T413
    G_375 -.-> T365
    G_OBJ011 -.-> T365
    G_PERF02 -.-> T446
    G_PERF02 -.-> T447
    G_PERF02 -.-> T449
    G_MAINT01 -.-> T443
    G_MAINT01 -.-> T444
    G_MAINT01 -.-> T450

    classDef task fill:#cfe8ff,stroke:#2f6f9f,stroke-width:1px,color:#000000
    classDef gate fill:#ffffff,stroke:#2f6f9f,stroke-width:1px,stroke-dasharray:4 3,color:#000000

    class T454,T444,T478,T443,T446,T448,T449,T450,T447,T453,T365,T413,T252,T451,T452,T210 task
    class G_M03,G_EB3,G_375,G_OBJ011,G_PERF02,G_MAINT01 gate
```

Legend: solid = task dependency (`depends_on`), dashed = prerequisite or gate that is not a task in this batch, filled = task, outlined = gate. Node labels carry `id · executor · readiness`: readiness is the planning graph's derived value at `3bd0457c`, not a task state, and the task record remains the only home of state. `T454` and `T444`, and `T454` and `T478`, can run at the same time; `T444` and `T478` can run at the same time as each other.

## 2. Fixed decisions

Settled by the signed audit, the register and the caller; they are conditions on the work and are not reopened by it.

| ID | Decision | Where it binds |
| --- | --- | --- |
| **F1** | **No replay.** The work of `443`, `446`, `447`, `448`, `449`, `450` and `453` is already in the tree under the revisions in §6; each is finished by an evidence-backed closure by the actor [Closure](../../docs/00-overview/development-process.md#closure) names, never by a new implementor run, a re-measurement or a replay. Queue reviews at `c8a18c73` say the same for `446`, `448` and `449`. | §1.1, §6, §8 |
| **F2** | **`454` first, then record moves.** `454` writes `objective:` into the open `.ai/tasks/todo/` records it names (`443`–`450`); it is dispatched and its commit is landed before any record of that set is closed or moved. | `454`'s record and `extra_context`; §1.1 |
| **F3** | **The product-owner decision of 2026-12-17 is taken as given.** `365`, `451` and `452` are deferred this session and handled separately. No requirement, record, edge or file of those three is changed by this batch, and no verification is attempted under a superseded or pending product requirement. | §1.2; `365`'s `OBJ-011` continuation |
| **F4** | **`252` and `413` stay held with their owners.** They are reported with owner and exact missing input; no workaround, substitute or status change is authored for them. `252` additionally waits on `210`, whose executor is `Codex`, not this batch. | §1.2 |
| **F5** | **The `PERF-02` registry row and the open records under it are reconciled by the actors who own that state, not by this plan.** Plan 97 §7 fixes the rule: `PERF-02` exits when `446`'s outcome is recorded and `448`, `449` and `447` have landed, and no earlier. The row is state a validator or the maintainer writes; the closures are written by the closure owner. This plan neither states nor edits the row. | plan 97 §5, §7; §4 exit criterion `E4` |
| **F6** | **A research closure carries its verdict.** `449` is `type: research`; its closure must record `research_verdict` and `residual_items`, otherwise the planning graph keeps `447` unreleased. No research or audit record is closed without both. | §4 `E2`; `.ai/tools/planning_graph.py` release rule |
| **F7** | **Terminal-record repair belongs to the lifecycle owner.** Record `375` is terminal in `.ai/tasks/done/` and carries no `research_verdict` and no closure block; repairing it is a lifecycle mutation, so it is requested from the owner the check names (§8) and is not written by this run. Until it is written, `365` stays held in the graph. | §8 pending decisions |
| **F8** | **Purged scratch is never cited as present.** `.ai/tmp/{365,390,446,447,448,449}` do not exist at this revision; every closure cites durable commits, research records or documents, and states the purge where the record names scratch. Pre-rebase hashes are mapped, never silently replaced in durable history. | §6 |
| **F9** | **Register rulings stay as recorded.** `PERF-R10`, `PERF-R11`, `PERF-R5`, `TRR-R9`, `TRR-R12`, `TRR-R13`, `EB-3` and the maintainer rulings on `446` and `448` are cited, not rewritten. `453`'s acceptance rests on `PERF-R10`; no index change was licensed by `PERF-R11`; `450`'s harness value is the fenced exception of `PERF-R5`/plan 97 `D2`. | §6, §8 |
| **F10** | **One writer at a time in `.ai/tasks/`, and no new task or batch parent is authored by this batch.** The set needs no decision cycle: each of `454`, `444`, `478` is independently executable, and the record-closure pass is reconciliation. No task is split, merged, renumbered or created; `451`–`453`'s retired upstream ids stay retired. | §8 split rationale |

## 3. Constraints

1. **`454` edits the planning corpus only.** It derives the three objective rows and their criteria, converts the three `accepts_when` lists to reference-only claims without weakening wording, adds `objective:` references and evidence-pinned closure blocks across the open records, keeps accepted history byte-identical and regenerates the generated roadmap view re-pinned in the same commit (see [Closure](../../docs/00-overview/development-process.md#closure)). It accepts nothing, marks no objective achieved and changes no milestone state.
2. **`444` corrects both command-reference files and nothing else.** A mirror-only edit is acceptable only with the SSOT recorded unavailable — and `.kilo/rules/commands.md` is tracked and editable in this worktree, so that fallback does not apply. No `Makefile.ps1` target changes, no file under `docs/roadmap/`, and the adjacent mirror/SSOT drift is recorded with examples and left unfixed. Both documented targets are executed at the delivered revision; `roadmap-check` runs on host Python, `migration-check` needs this worktree's `mkobi-test` test stack, whose images are not built at the audit revision — the implementor builds/starts it or records the environmental cause verbatim, never a workaround.
3. **`478` restores existing viewport behaviour.** It keeps the applied-only chart inputs, the same-range guard, retained zoom on resize or unrelated rerender with unchanged ordered week keys, and the full-range export figure; its regression must fail before and pass after using the same mounted chart ID, and query shaping, refetch, label-density policy and browser automation stay out of scope.
4. **No limit, cap, budget or timeout is raised anywhere in this batch.** `450`'s `test-app` harness ceiling is the single recorded exception, approved and fenced by `PERF-R5` and plan 97 `D2`, and is not a precedent.
5. **No record is edited by two writers, and a closure write changes only what [Closure](../../docs/00-overview/development-process.md#closure) allows.** Missing `documentation_impact` declarations (§5) are recorded as obligations here and, where a closing actor must add one to a record, as a separate attributed amendment before the closure write — never inside it.
6. **Environment honesty.** `454` and `478` need no Docker (host `.venv`, host Node); `444`'s `migration-check` needs the worktree's test stack. No timed measurement is taken while other host load runs, and no run is reported as passed when it was not executed.
7. **Delivery trace.** Each delivery commit names its task id and its milestone where the task names one; `454` names its maintenance classification. The commit is the pointer [Task lifecycle](../../docs/00-overview/development-process.md#task-lifecycle) describes.

## 4. Exit criteria

The batch ends when all seven hold at one pinned revision, and no earlier.

- **E1 — the three owed implementations are closed on evidence.** `454`, `444` and `478` each carry a delivery commit naming the task with the evidence its own `acceptance_evidence` names, or a recorded failure attributed to a named external cause (only `444`'s `migration-check` can qualify, for want of the test-stack images). `414` is not dispatched: its own record follows `413`'s unblock.
- **E2 — the record-closure pass is written by the closure owner.** `443`, `450`, `446`, `448`, `449`, `447` and `453` are closed in the order of §1.1, each citing the durable evidence in §6 and the revision it was observed at, each noting the purged scratch instead of implying it exists; `449` adds `research_verdict` and `residual_items`; `453` cites `PERF-R10`.
- **E3 — the planning checks are clean at the closing revision.** `uv run --no-sync python .ai/tools/roadmap.py check` reports `0 fail`; `render` is current; where a queue move changes the generated view, the render and the `LIVE_REGION_SHA256` re-pin land in the same commit as [Closure](../../docs/00-overview/development-process.md#closure) requires. The two record amendments from this run pass `check` (§7).
- **E4 — the two verdicts exist and the milestone state is the owner's.** An independent validator files `.ai/tasks/validation/perf-02-verification.md` and `.ai/tasks/validation/maint-01-verification.md` at the tested revision, as plan 97 §5 requires; the `PERF-02` registry row and the record closures under it agree with plan 97 §7 before any milestone acceptance is attempted. Neither is written by this batch's implementors.
- **E5 — every blocker is reported with an owner.** `252` and `413` stay held with owner `maintainer` and the exact missing input; `365` is held on the owner's `OBJ-011` decision and on `375`'s lifecycle repair (§8); `451` and `452` are deferred by the product-owner decision of 2026-12-17. None is reported as passed by omission.
- **E6 — no objective changes state.** The batch admits no `achieved`, `rejected`, `deferred` or `superseded` disposition on any objective; `454` explicitly marks nothing achieved, and the objectives for `PERF-01`, `PERF-02` and `MAINT-01` it authors stay `active` until a validator or the maintainer writes a gate.
- **E7 — no documentation obligation (§5) is left without an owner.** Every obligation is recorded in the plan or the record's own declaration; none becomes a later untracked task.

## 5. Documentation obligations

### 5.1 Objective-level obligations

Each objective this batch serves carries its documentation obligation once here, because the ledger stores no documentation field of its own.

- **`OBJ-005`** (`252`): affected — `docs/10-deployment/dependency-maintenance.md` (update: the qualification workflow and isolated rollback runbook; `.github/workflows/release-qualification.yml` is the delivery's new file at `252`'s blockers clear). Obligation stays with the milestone and is not discharged in this batch because `252` is held.
- **`OBJ-007`** (`478`, `365`): no impact reason — the batch's only implementation change (`478`) restores existing accepted-data and weekly-viewport behaviour and declares `no_impact_reason` in its own record; `365`'s measured envelope is already recorded in `docs/02-dashboards/dashboards-managed-query-api.md` §"Measured read envelope" (updated in `c4a8a918`) and any move of it follows `OBJ-011`'s product decision, not this batch.
- **`OBJ-011`** (`365`): no impact reason for this batch — its recorded continuation is the maintainer's pending decision; a change to the requirement would arrive as an approved criterion amendment with its own documentation obligation, and nothing is dispatched against the objective here.
- **`OBJ-014`** (`413`): no impact reason — `413`'s own record already declares `no_impact_reason` (the migration report is working evidence under `.ai/tmp` and the normative shape is stated by `411` and implemented by `406`–`410`); register rows `EB-1`–`EB-3` already exist and no documentation changes while `413` is held.

### 5.2 Task-level obligations

| Task | Obligation | Declaration in the record |
| --- | --- | --- |
| `454` | `no_impact_reason` recorded in its own record (planning corpus only; generated view regenerated and re-pinned). | Declared in the record. |
| `444` | Affected: `.kilo/rules/commands.md` (update — add `roadmap-check` and `migration-check` with their behaviour), `.ai/context/commands.md` (update — the mirror row for the same two targets). | **The record carries no `documentation_impact` field**; the obligation is carried here and must be declared by an attributed amendment before `444`'s closure write. |
| `478` | `no_impact_reason` recorded in its own record (restores existing accepted-data and weekly-viewport behaviour). | Declared in the record. |
| `443` | Affected: `docs/06-backend/testing.md` (`#isolation-and-migrations` — pairing-cache invariant, reproducer and the exit `137` / `OOMKilled` fact), landed in `b401ea0b`. | **No `documentation_impact` field**; obligation recorded here for the closure owner. |
| `446` | No impact: Phase E is governance-only; the Phase D documents were owned by `446`'s licence and no `docs/` statement changes from the remaining record work. | **No `documentation_impact` field**; obligation recorded here. |
| `447` | Affected: `docs/09-database/indexes.md` and `docs/09-database/schema-processing.md` (`b3832edc`) and `src/mkobi/db/repositories/aggregated_data_repo.py` docstrings (`3f6b1684`). | **No `documentation_impact` field**; obligation recorded here. |
| `448` | Affected: `docs/03-processing/processing-api.md` (`c9f29f69`). | **No `documentation_impact` field**; obligation recorded here. |
| `449` | No impact: the reference profile is the durable research record `.ai/research/390-publication-reference-profile.md`; it licenses nothing and no `docs/` statement is owed. | **No `documentation_impact` field**; obligation recorded here. |
| `450` | Affected: `docs/11-guides/docker.md#testing` (single home of the `1536 MiB` harness value, `931 MiB` peak and the not-a-`PERF-R3`-precedent statement, `af3f8da1`/`aaf6f2b6`). | **No `documentation_impact` field**; obligation recorded here. |
| `453` | No impact: the entry records the measured cost already documented by `PERF-R10` and `docs/09-database/indexes.md`; no document changes. | **No `documentation_impact` field**; obligation recorded here. |
| `252`, `365`, `413` | Recorded in §5.1 or already declared in the record (`413`, `478`); no new obligation from this batch. | `413` declares `no_impact_reason`. |
| `451`, `452` | Not touched this session (product-owner deferral); their own records carry no `documentation_impact` field and the separate handling owns it. | Flagged only. |

## 6. Evidence and revision mapping

Durable evidence to cite at closure, at this revision. Nothing in `.ai/tmp/{365,390,446,447,448,449}` exists; scratch is never the only copy of a durable fact and is never cited as present.

| Task | Durable evidence at this revision | Mapping and note |
| --- | --- | --- |
| `443` | `b401ea0b` — `tests/conftest.py`, `tests/dashboard_packages/conftest.py`, `docs/06-backend/testing.md` (+33); the pre-fix reproducer and `assert 0 == 1` closure in its commit message; `tests/test_config.py` and `tests/test_data_worker.py` isolation fixes. | The record's `960a629c`, `362bfa2b` and `ee0b35da` are pre-rebase history and not ancestors of this line; they stay as provenance, not as this line's delivery pointer. |
| `446` | `.ai/research/386-publication-architecture.md`, `.ai/research/386-publication-research/lane-{1,2,3}.md`, `.ai/research/386-publication-validation.md`, `.ai/research/386-publication-optimisation.md` (Phase E at lines 469–606, added by `80cac602`). | The record's baseline `6e29a202…` and digest citations `20f5ad31…` / `f70c8aa3…` are the Phase A–D provenance recorded with the ruling; `perf-02-verification.md` is absent. |
| `447` | `ae86428e`, `479155bf` (Phase A gate `tests/test_aggregated_dims_index_gate.py` and the `tests/test_filter_values_consistency.py` extension); `54527dfd` (`PERF-R10`, `PERF-R11`); `3f6b1684` (repo docstring); `b3832edc` (`docs/09-database/indexes.md`, `docs/09-database/schema-processing.md`). | `b1c892e6` is not an ancestor of this line; the rebased commits are `ae86428e` (tightened in `479155bf`) and are now cited in the record (§7). `PERF-R11` licensed no index change, so no migration or operator section is owed. |
| `448` | `c9f29f69` — lease renewal in the append-overlap pass, regression tests in `tests/dashboard_packages/test_batch_publication.py` and `tests/dashboard_packages/test_batch_stage_timing.py`, `docs/03-processing/processing-api.md`; the recorded corpus acceptance run and digest in its message. | Corroborated independently by `390-publication-reference-profile.md` arm B. |
| `449` | `.ai/research/390-publication-reference-profile.md` — `7607bdcf`, `933cc0e5`; P1–P8 at §§2–9. | The record's `source_reference: 76d4d62c` and the profile's `dc99c423` / revision `081309ed` are pre-rebase; the mapping is `76d4d62c` → `7607bdcf`/`933cc0e5`. Closure must record `research_verdict` and `residual_items` (`F6`). |
| `450` | `af3f8da1`, `aaf6f2b6`; `docker/docker-compose.test.yml` (`test-app` `1536M` limit, `512M` reservation; sibling limits unchanged); `docs/11-guides/docker.md#testing` (`605`–`635`); `PERF-R5`. | Recorded run: `5050 passed / 139 skipped / 1 deselected`, `32 min 23 s`, exit `0`, `87.75 %` coverage against the `65 %` floor, peak `931 MiB`. Re-running the 32-minute gate is not owed for closure. |
| `453` | `PERF-R10` in `docs/00-overview/decision-register.md` (measured whole-table scan `777,350` tuples, `3.6`–`4.2 s`, kept because a live answer uses the GIN); reachability at `src/mkobi/services/effective_filters.py`, `docs/09-database/indexes.md` (`94`–`113`) and the `aggregated_data_repo.py` docstring; queue review at `c8a18c73`. | The record has no `type` field (`schema-missing-field`, promotion owner `maintainer`); the field is not invented here (§8). |
| `365` | `.ai/research/365-managed-read-path-capacity.md`; the shipped change set rebased to `c4a8a918` (`alembic/versions/000000000013_add_aggregate_audience_date_index.py`, `dashboard_query_repo.py::scope_census_with_missing`); `docs/02-dashboards/dashboards-managed-query-api.md` §"Measured read envelope"; `TRR-R9`. | The report cites `773cfa77` / `3438a6a8`, not ancestors of this line; the mapping is `c4a8a918`. `AC1` is explicitly unmet at `70.36 s` best / `90.76 s` median and `503` in `3/3`; this batch does not touch the record. |
| `252` | `todo/210-…` (executor `Codex`, its own maintainer-input blocker), registry row `M03`, absence of `.github/workflows/release-qualification.yml`. | No evidence is owed by this batch; it stays held. |
| `413` | Register rows `EB-1`–`EB-3`; queue review at `c8a18c73`; the record's own amendments. | Text reconciled this run (§7). |
| `454`, `444`, `478` | Owed: delivery commits not yet present. | Dispatched in the order of §1.1. |

## 7. Reconciliation carried by this run

The RECONCILE operation over this batch applied the minimum attributed repair two unstarted records needed, and nothing else. Both amendments are appended `amendments` entries naming actor, date, field and the superseded wording kept verbatim; neither record's status, criteria, edges, milestone, objective, executor or verification owner changed, and `roadmap.py check` stays at `0 fail`.

- **`413` — `acceptance_evidence` and `out_of_scope` brought in line with the record's own amended criterion (audit `D7`).** The `acceptance_evidence` item demanding *"The twelve-record PERF-01 assertion and the before/after next actions"* now asks for the record-set assertion over the records actually present (the absence of live `PERF-01` task files), matching criterion 4; the `out_of_scope` item forbidding *"Merging the `neon-pixel` worktree, renumbering its records…"* now forbids re-merging, rebasing or renumbering the already-integrated `feat/react` line (`EB-3`, visible at `c8a18c73`) or authoring a parallel copy of its records. `blocked_by` and `unblocked` are unchanged and read together as the blocker statement and the re-entry condition: the `blocked_by` sentence is rendered verbatim into the generated `Now` block, so moving it would drag `docs/ROADMAP.md` and the `LIVE_REGION_SHA256` pin into a planner write.
- **`447` — stale pre-rebase Phase A commit (audit `D4`).** The two statements naming `b1c892e6` as the commit that delivered Phase A — a commit that is not an ancestor of this line — now name `ae86428e`, tightened in `479155bf`, with the superseded sentence kept in the amendment. No criterion, `depends_on` edge, milestone or ruling moved.

Every other defect the audit records stays with its owner (§8): closures and `research_verdict` are lifecycle mutations, the `PERF-02` row and the validation verdicts belong to the validator or the maintainer, the `type` field belongs to the promotion owner, the `375` record belongs to the closure owner, and `365`, `451`, `452` are deferred by the product owner.

## 8. Handoff: pending decisions, blockers and refusals

| Item | Pending question | Owner | What the answer unblocks | Trigger / due |
| --- | --- | --- | --- | --- |
| `OBJ-011` (for `365`) | Does a full-dashboard managed read at `10x` the representative baseline completing inside the existing `30 s` budget remain the supported product requirement, given `70.36 s` best / `90.76 s` median measured with the deadline lifted and `503` in `3/3` runs at the budget? | Product owner / maintainer | Any further `365` work; if the requirement stays, a new improvement hypothesis is its own task, and `365`'s record cannot be closed before the decision. | Before any `365` action; recorded in `.ai/objectives.yaml` `OBJ-011.continuation`. |
| Record `375` | Record `research_verdict` (and its closure block) on the terminal research record `.ai/tasks/done/375-audit-dashboard-template-compliance_DONE.yaml`, which is `type: research` and carries neither; the check names the maintainer. | Maintainer (closure owner) | `planning_graph` releases `365`; the reported block reason disappears. | Before `365` is re-assessed; the repair is a lifecycle write, not a planner edit. |
| `413` | Confirm admissible `PERF-01` negative-control evidence or approve the reconciliation, and record the `feat/react` integration at a recorded revision (`EB-3`). | Maintainer | `413` is unblocked and its migration can be dispatched; `414` follows it. | When the maintainer clears `EB-3`. |
| `252` | Supply the release inputs of blocker `release_registry_and_rollback` (registry namespace with enforced immutable tags, approved publish/pull identity, isolated qualified digest baseline) and let `210`'s executor land `210`. | Maintainer (inputs) and `Codex` (executor of `210`) | `252` can be dispatched. | When the inputs exist and `210` is delivered. |
| `451`, `452` | Product-owner rulings on the duplicated APPEND overlap pass and on the APPEND per-row cost under `TRR-R12`/`TRR-R13`. | Product owner | Their separate handling; no implementation before the ruling (`out_of_scope`). | Deferred 2026-12-17; handled separately. |
| Record-closure pass (`443`, `446`, `447`, `448`, `449`, `450`, `453`) | Write the closures, after `454` lands, citing §6; `449` records `research_verdict` and `residual_items`; the closure writer adds missing `documentation_impact` by a separate attributed amendment where §5.2 flags one. | Closure owner named by [Closure](../../docs/00-overview/development-process.md#closure) (implementor for `done`; validator or maintainer for acceptance) | The `MAINT-01` and `PERF-02` gates in plan 97 §5 become provable, and `447` is released once `446`, `448`, `449` and the gate restoration are settled. | Immediately after `454`'s delivery commit. |
| Validation verdicts | File `.ai/tasks/validation/perf-02-verification.md` (gate `G-PERF-D`) and `.ai/tasks/validation/maint-01-verification.md` (gate `G-MAINT-F`) at the tested revision. | Independent validator lane | Milestone acceptance for `PERF-02` and `MAINT-01`; neither file exists at this revision. | At the gates, once the closure pass is recorded. |
| `PERF-02` registry row | Reconcile the row with plan 97 §7 (it exits when `446`'s outcome is recorded and `448`, `449`, `447` have landed). | Maintainer or validator, whoever owns the transition | Any acceptance of `PERF-02`; the graph's `blocked` reading of `446`, `447` and `449`. | With the record closures. |
| `451`, `452`, `453` `type` field | The three milestone-less records lack the required `type` field (`schema-missing-field`, promotion owner `maintainer`); the value is the promotion owner's to name. | Maintainer | Clean schema warnings for the three records; `453`'s closure needs its type before the research/audit closure fields can be applied. | Before `453`'s closure. |

**Refusals in this run.**

- **`365`, `451`, `452` were not touched** — product-owner deferral of 2026-12-17; no amendment, edge or record change is authorised.
- **No closure, `research_verdict`, `residual_items`, `status` transition, objective disposition or `type` field was written** — each is a lifecycle or schema-promotion mutation owned by the actor §8 names.
- **`375`'s record was not amended** — a terminal record's verdict is the closure owner's write.
- **`.ai/roadmap.yaml`, `.ai/objectives.yaml`, `docs/`, `src/`, `tests/` were not touched** — no milestone state, objective state, product document, code or test is this run's write.
- **No new task was authored and no `type: batch` parent was created** — the set is three independent implementation units plus a reconciliation pass; a batch parent would introduce orchestration without a decision cycle.
- **`413`'s `blocked_by` sentence was not reworded** — its wording is rendered into the generated `Now` block, so moving it is a render-and-re-pin write the closure contract owns.

## 9. Split rationale

- **Three independently executable units (`454`, `444`, `478`)** — each has its own oracle and reviewer (planning-corpus checks vs command-reference execution vs renderer regression), disjoint file sets and no shared decision, so no `depends_on` edge separates them; `478` is separable by dependency isolation and parallel execution.
- **`454` is sequenced first, not joined by an edge** — it writes the same `.ai/tasks/todo/` records the closure pass moves; the edge would misstate the dependency the records declare (`depends_on: []`), so the order lives in §1.1 and `F2`.
- **The closure pass is one reconciliation unit per record** — ordered by the records' `depends_on` edges (`443`→`450`; `446`; `448`→`449`→`447`; `453`); each is accepted on its own evidence and no implementor is dispatched (risk containment: a closure write cannot drag code).
- **Nothing merged** — `443` and `450` are different oracles (isolation vs harness ceiling), `446`/`447`/`449` different oracles (outcome record, index decision, reference profile), and `453` rests on `PERF-R10` alone; a reviewer would accept or reject each separately.
- **Nothing split further** — one task per record; `454`'s phases are the record's own, `444`'s two-file edit is one diff and one proof, and `478`'s fix and regression are one rollback-safe change.
