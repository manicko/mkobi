**Verdict:** `go` — the blast radius is mapped and every later task has a named slice.
**Dispositions:** the eight model gaps below are each carried by the task named in the table.

# 405 — Execution-batch blast radius across every consumer

| Item | Value |
| --- | --- |
| Task | `.ai/tasks/todo/405-audit-the-execution-batch-blast-radius.yaml` |
| Milestone | `EB-01` |
| Objective | `OBJ-014` |
| Pinned revision | `05d2e26b6798ec67416d3133e2075d35774f3e4e` (`worktree/mkobi-gentle-falcon-2da92fff`, worktree `C:\py_dev\mkobi\.worktrees\gentle-falcon`) |
| Planning write observed during this audit | The planning lane committed `472886e8 plan(EB-01): register execution batches and their task set` while this audit ran; the ten authored task files are now tracked at `HEAD`. The measured baseline below stays pinned to `05d2e26` (155 tracked), and the live corpus (165) is the tree at `472886e8`. |
| Baseline command | `uv run --no-sync python .ai/tools/roadmap.py check` → `0 fail, 29 warn (exit 0)` |
| Deliverable path | `.ai/tmp/pwf-01/eb-405-blast-radius.md` (orchestrator-routed; the task file's own `files:` block names `.ai/research/405-execution-batch-blast-radius.md`) |
| Mode | Read-only. No tool, skill, test, document, registry, ledger or task was edited. |

---

## 1. Pinned baseline and method

### 1.1 Method

1. Read the binding documents first: `.ai/plans/98-execution-batch.md`, the `EB-1` row in
   `docs/00-overview/decision-register.md:177`, the `EB-01` row in `.ai/roadmap.yaml:158-176`
   (`C1`–`C10`), and `OBJ-014` in `.ai/objectives.yaml:897-...`.
2. Read the eight planning modules and the closure helper at the file/symbol level, not by
   directory: `.ai/tools/planning_state.py`, `planning_graph.py`, `planning_acceptance.py`,
   `planning_lifecycle.py`, `planning_retention.py`, `planning_render.py`, `roadmap.py`, and
   `.agents/skills/implement-multiple-tasks/scripts/check_task_move.py`.
3. Read the four skills (`.agents/skills/{plan-tasks,implement-multiple-tasks,validate-implementation,implement-plan-multiagent}/SKILL.md`),
   the two active runtime agent trees (`.codex/agents/*.toml`, `.opencode/agents/*.md`; `.kilo/agents/*.md`
   is the retired legacy tree), and the document surfaces the task names.
4. **Measured** the corpus, not remembered it: `git ls-files .ai/tasks` for the pinned baseline and a
   working-tree walk for the live corpus, with `yaml.safe_load_all`. The measurement script was run
   inline and wrote nothing.
5. **Measured** what a `batch_parent` field does today by exercising the real
   `planning_state._partition_task` and `TaskRecord.model_validate` against an in-memory scratch record
   (never the repository).
6. Confirmed the baseline verdict by running the real `roadmap.py check` (read-only) and inspecting its
   29 warnings by class.

### 1.2 Limits (what this lane could not observe)

| Unobserved thing | Owner | Exact re-run step |
| --- | --- | --- |
| A real multi-agent batch execution and shared-context delivery (C4/C5/C6 semantic half) | `414` (independent qualification), Tech Lead runtime | In a runtime with child sessions, run the fixture batch from `.ai/tmp` and capture each lane's received context and returned state delta. Not observable in a read-only audit session. |
| A real Mermaid render | `410`, maintainer | No offline Mermaid renderer exists in this repo. `validate_mermaid_structure` is a structural check only; the verdict is "structurally valid, render unverified". Re-run a hosted renderer on the emitted fence. |
| The `neon-pixel` worktree records PERF-01/PERF-02 | `413`, `maintainer` | The branch ruling is absent. Re-run `git -C C:\py_dev\mkobi\.worktrees\neon-pixel log --oneline` after the ruling lands, then resolve the twelve PERF-01 ids and the PERF-02 parent/member ids in *this* branch. |
| `docs/ROADMAP.md` after a real batch render | `410`, `411` | Regenerate on a fixture checkout containing one batch; `roadmap.py render` then `check`. The live corpus has no batch, so the live render is unchanged. |
| The task's declared research path | `405` author | The task file names `.ai/research/405-execution-batch-blast-radius.md`; this audit session was routed to `.ai/tmp/pwf-01/eb-405-blast-radius.md`. A later lane can copy the file into `.ai/research/` when the milestone wants it durable. |
| `roadmap.py render` | this lane | Deliberately not run: it writes the generated region. Only `check` (read-only) was run. The task's `tests_to_run` lists `render`; that is a write and was outside this lane's read-only constraint. |

---

## 2. Consumer inventory

**Consumer count: 51 consumer units** — 40 symbol-level units across 8 planning modules (7 under
`.ai/tools` plus the closure helper), 4 skills, 2 active agent-runtime trees, and 5 document/artifact
surfaces. Each row below names the revision, the call site/consumer chain, the current behaviour, the
required change, what must not change, the owning task, and the proving test.

Revision for every row: `05d2e26`. Managed corpus: 165 live records (155 tracked + 10 authored).

### 2.1 `planning_state.py` (6 units)

| # | Symbol (line @05d2e26) | Call site / consumer chain | Current behaviour | Required change | Must NOT change | Owner | Proving test |
| --- | --- | --- | --- | --- | --- | --- | --- |
| S1 | `TaskRecord` (830-921); `type: str \| None` (844); `_Record extra="forbid"` (551-554) | `_read_task` (1234) → `TaskRecord.model_validate`; every graph/render/accept consumer | `type` is **free text, unvalidated**. No `batch_parent`, no `batch_context`. A `batch_parent` key is not a model field. | Add `batch_parent` (one parent id, validated reference) and a typed `batch_context` block (objectives, acceptance criteria, constraints, findings, decisions, expected evidence, `recorded_at`, append-only `updates[]`). Keep `status`/`closure`/`objective` meaning. | `_Record` stays `extra="forbid", strict=True, frozen=True`; `type` stays backward-compatible with all six live values; no new lifecycle status. | 406 | `tests/test_planning_state.py`: positive batch record; `batch_parent` round-trip; `batch_context` append-only. |
| S2 | `_TYPED_TASK_FIELDS` (941-972), `LEGACY_TASK_FIELDS` (985-1037), `TASK_FIELDS` (1040) | `_partition_task` (1292) | `batch_parent` is in neither set. Adding it emits a warning and keeps it in `legacy` (measured, §3.2). | Add `batch_parent` and `batch_context` to `_TYPED_TASK_FIELDS`; do **not** add them to `LEGACY_TASK_FIELDS`. | The 30 typed keys, the 51 legacy keys and the 75-key union stay accepted; a record without the new fields keeps the exact current verdict. | 406 | `test_planning_state.py`: "new field is typed, not unknown"; the existing `test_unknown_field_warns_with_path_and_key` still passes. |
| S3 | `_partition_task` (1292-1311), `_read_task` unknown-field branch (1244-1256) | `load_tasks` → `_read_task` | An undeclared key → `CHECK_UNKNOWN_FIELD` **WARN** and is preserved in `TaskRecord.legacy`; it is never an attribute and never a FAIL. | After S1/S2 the batch fields take the typed path. Keep the unknown-field warning for genuinely unknown keys. | No silent drop; no record-shape FAIL for an undeclared legacy key; the legacy dict stays. | 406 | `test_planning_state.py`: unknown batch field refused by its class; integer `batch_parent` refused; dangling `batch_parent` refused. |
| S4 | `Corpus` (1651-1697), `load_corpus`/`check_corpus` (1700-1730) | `roadmap.run_checks:1470`; `planning_acceptance.milestone_accept_check:1130`; `planning_retention.purge_scope:447`; renderer | Corpus loads records, receipts, registry, ledger; no batch structural pass. `Corpus.members()` derives **objective** membership only. | Add the structural batch pass here (one finding per refusal class): nested batch, second parent, missing parent, non-batch parent, cross-milestone member, hierarchy cycle, subset/coverage. Expose a derived `children_of(parent_id)` query (no store). | No `children` list and no second store; `Corpus.members()` (objective membership) semantics unchanged; a record with no `batch_parent` is not a finding. | 406 / 407 (cycles) | `test_planning_state.py` + `test_planning_graph.py`: one negative fixture per refusal class; no-batch corpus findings identical. |
| S5 | `normalise_objective_refs` (470-501) | `TaskRecord.objective` before-validator | String or list → deduped tuple; each id must match `OBJ-NNN`. | Unchanged. The C2 subset/coverage checks read this normalised tuple; they do not alter it. | Order preservation, dedupe-to-first, `OBJ-NNN` validation, empty-refusal. Changing this is what would perturb live task 365 (the only multi-objective record). | 406 | Existing `test_objective_string_is_normalised_to_a_one_item_list` and `test_one_task_serves_two_objectives_without_a_second_store`; new subset test reads `record.objective`. |
| S6 | `MilestoneRecord` (800-818) vs `_Record` (551-554) | `load_registry` → `Registry.milestones`; `_check_shape`? (no `_check_shape` on this record) | No `amendments` field; `extra="forbid"`. An `amendments:` key on a milestone row is **rejected and the row is dropped**, after which every task naming that milestone becomes an unknown-milestone finding. | No code change. The amendment home remains the objective ledger (`OBJ-001.amendments` with `field: accepts_when`). | Do **not** add `amendments` to `MilestoneRecord`; that would create a second home and is exactly the model gap §5.3 records. | 411 (document) / none (accepted gap) | `test_planning_state.py`: milestone row with `amendments` is refused/dropped (documents the gap); the objective-side amendment is accepted. |

### 2.2 `planning_graph.py` (12 units)

| # | Symbol (line) | Call site / consumer chain | Current behaviour | Required change | Must NOT change | Owner | Proving test |
| --- | --- | --- | --- | --- | --- | --- | --- |
| G1 | `build_graph` (627-721), `TaskGraph` (344-409) | `roadmap.run_checks:1471`, `command_render:1593`, acceptance, retention | Builds `tasks/numbers/milestones/objectives/prerequisites/verifications/problems/edges/depths/cycles`. No membership map. | Derive `batch_parent → children` once in the graph; expose it as a read-only derived mapping. Membership never enters `depends_on` edges. | No `children` persistence; no change to resolution, receipts, depths or the `TaskGraph` public fields for a batch-free corpus. | 407 | `test_planning_graph.py`: membership map derived from `batch_parent`; a no-batch graph is byte-identical to baseline. |
| G2 | `_prerequisite_references` (552-568) | `build_graph` | Returns `depends_on` ∪ task-shaped `blocked_by`. | Unchanged. Membership (`batch_parent`) must **not** be appended here. | Duplicate-first-position collapse; free-text `blocked_by` exclusion. Membership is not scheduling. | 407 | `test_planning_graph.py`: a child with `batch_parent` and no `depends_on` has zero prerequisites. |
| G3 | `_resolve` (509-549) | `build_graph`; `TaskGraph.resolve` | Resolves exact id, derived number, receipt; ambiguity/dangling named. | Global dispatch asks for a child → return the parent. Exact-id resolution for `depends_on` stays exact so the graph still names the member. | Receipt resolution, ambiguity refusal, self-reference, cancelled/superseded refusal, `depth<4` successor chain. | 407 | `test_planning_graph.py`: resolving a child returns its parent as dispatch target; resolving the parent returns internal order. |
| G4 | `_satisfaction` (807-847) | `_readiness` for every prerequisite | A delivered target satisfies; research verdict/findings gate release; cancelled/superseded block. | A dependent on a **member** is satisfied only by the **parent's integrated acceptance**, never by the member's `done`. A member's completion releases nothing. | `_unreleased_verdict`, cancelled/superseded/receipt semantics, research residual disposition. | 409 (consumes 408) | `test_planning_graph.py`: member done → dependent still not ready; parent accepted → dependent ready. |
| G5 | `_readiness` (850-931), `readiness` (934-936) | `ready_tasks`, renderer, continuation | One readiness answer per task. | Split into two implementations sharing one core: **global** readiness (parent is one node; children excluded) and **internal** child readiness (siblings only, while parent executes). | The standalone answer for a record with no `batch_parent` (states `ready/pending/blocked/in_progress/awaiting_acceptance/awaiting_decision/completed`). | 407 | `test_planning_graph.py`: global vs internal answers; no-batch readiness identical; eligibility never mutates state. |
| G6 | `ready_tasks` (939-953) | `milestone_continuation`, `objective_continuation`, renderer, Now block | Returns open tasks whose readiness `is_ready`. | Global only: never returns a child; returns the parent when eligible. | Deterministic ordering key and milestone/objective filters. | 407 | `test_planning_graph.py`: a child is never in `ready_tasks`; parent is. |
| G7 | `milestone_continuation` (1050-1122) | `roadmap.milestone_next_action:800`; `render_summary`; `_milestone_findings` | Returns the first ready task label, or the blocker/decision/acceptance gate. | A batch milestone's next action names the **parent**, not a member. | The no-batch text, blocker/decision/acceptance-gate precedence, owner naming. | 407 / 410 | `test_planning_graph.py` + `test_roadmap_render.py`: batch milestone next action is the parent; no-batch text unchanged. |
| G8 | `objective_continuation` (997-1049) | `_objective_findings` (1225) | A ready task serving the objective is a continuation. | A batch parent serving the objective is the continuation; an internal child is not an independent continuation. | Planned-stage/decision/gate/blocker precedence and due-elapsed checks. | 407 | `test_planning_graph.py`: active objective with a batch parent has a continuation; no batch-continuity regression on the 2 live warnings. |
| G9 | `_dependency_findings` (1130-1179) | `integrity_findings` → `_check_planning_graph` | Reports dangling/ambiguous/cancelled/superseded prerequisites. | Add: parent↔own-child scheduling edge in either direction; child `depends_on` outside its sibling set; external dependency expressed on a child. | Existing finding text, class `dependency`, promotion owner `maintainer`. | 407 | `test_planning_graph.py`: the four negative scheduling cases; the 7 live `dependency` warnings unchanged. |
| G10 | `_cycle_findings` (1181-1199) | `integrity_findings` | One finding per dependency cycle with the path. | Also report a hierarchy cycle (a batch that is its own ancestor) and an internal batch dependency cycle. | Cycle-path format, `dependency` class, dedupe by path. | 407 | `test_planning_graph.py`: two cyclic fixtures; no-batch cycle output identical. |
| G11 | `_objective_findings` (1225-1283) | `integrity_findings` | Active objective with no continuation; stale planned stage; overdue deferral. | Unchanged, consuming G8. | Continuity class and `395` promotion owner; the 0 live continuity warnings. | 407 | `test_planning_graph.py`: continuity still fires for a stranded objective; batch parent prevents a false positive. |
| G12 | `_detect_cycles` (580-603), `_dependency_depth` (606-624) | `build_graph` | DFS over `edges` (scheduling) only. | Unchanged; must operate on scheduling edges only, never membership. | DFS colouring, path construction, longest-chain depth. | 407 | `test_planning_graph.py`: membership alone creates no edge/depth; the existing cycle tests pass. |

### 2.3 `check_task_move.py` (4 units)

| # | Symbol (line) | Call site / consumer chain | Current behaviour | Required change | Must NOT change | Owner | Proving test |
| --- | --- | --- | --- | --- | --- | --- | --- |
| K1 | `LIFECYCLE_FIELDS` (57-63), `protected_text`/`protected_digest` (171-190) | `snapshot` (193), `verify` (501) | Only `status, closure, research_verdict, residual_items, amendments` may change at closure; every other top-level field is protected byte-for-byte. | Unchanged. `batch_parent` and `batch_context` remain **protected** (membership and context cannot be rewritten by a closure). | The five lifecycle fields; the removal-of-spans digest algorithm; `_protected_difference` naming. | 408 (preserve) | `test_check_task_move.py`: a closure that edits `batch_parent`/`batch_context` is refused as `PROTECTED-CONTENT`. |
| K2 | `closure_findings` (340-435) | `verify` (540); `roadmap` closure-state class | Base closure fields; then research/audit verdict/residuals/amendments. `kind = record["type"]`; `RESEARCH_TYPES={"research","audit"}` → `batch` falls through the base branch unchanged. | Add a `kind == "batch"` branch: every mandatory child obligation satisfied; every parent acceptance criterion mapped to pinned evidence; findings/residuals disposed; documentation and architectural constraints verified; an independent Validator recorded acceptance at a pinned revision with `actor != executor`; mandatory scope not weakened/rejected/deferred without an attributed owner amendment. | The research/audit branch (verdict, five-of-six dispositions, no-go→cancelled, go-with-changes amendment); a non-batch record returns exactly today's list. | 408 | `test_check_task_move.py`: open child; missing criterion evidence; undisposed finding; drifted docs; self-acceptance; independent acceptance; no-go; mandatory scope; bypass. |
| K3 | `_check_prerequisites` (438-474) | `verify` (539) | Refuses a move whose `depends_on` names an open/cancelled prerequisite. It reads only `depends_on`, not `blocked_by`, not `batch_parent`. | Unchanged for scheduling. The parent's child obligations are read from the task index in K2, not by treating `batch_parent` as a prerequisite. | The "done/ is finished by location" rule; cancelled refusal; the open-prerequisite refusal text. | 408 | `test_check_task_move.py`: a parent with children in `depends_on` is still refused as a scheduling edge (407), but a normal parent closure does not require child `depends_on`. |
| K4 | `verify` (477-543) | `main` CLI; the one move path | Verifies digests, git tree, terminal status, milestone, prerequisites, then `closure_findings`. | Route the batch branch through this same `closure_findings` call; **no second accept-check**. | The digest/tree/hash-object checks; `MILESTONE-MISMATCH`; the "original still exists" refusal. | 408 | `test_check_task_move.py`: a direct status edit that skips the helper is caught by `check`; the helper's protected digest still matches. |

### 2.4 `planning_acceptance.py` + `planning_lifecycle.py` (4 units)

| # | Symbol (line) | Call site / consumer chain | Current behaviour | Required change | Must NOT change | Owner | Proving test |
| --- | --- | --- | --- | --- | --- | --- | --- |
| A1 | `criterion_evidence_table` (871-920) | `milestone_accept_check:1148`; `388`/`387` | One row per `accepts_when` claim and per mandatory objective criterion, with pinned evidence. | Parent integrated-acceptance criteria are proven through the same table (one row per parent criterion), so acceptance cannot be claimed without evidence. | The six fixed columns; one row per claim/criterion; claim↔criterion id agreement. | 408 | `test_planning_acceptance.py`: a prepared batch row per parent criterion; a missing revision → `BLOCKED`. |
| A2 | `_objective_blockers` (928-965), `milestone_accept_check` (1114-1182) | `roadmap milestone accept` / `accept-apply`; retention | Refuses an active objective, or a deferred/rejected one without an owner amendment. **There is no `acceptance_gate` symbol** — the task files name one that does not exist (see §7.1). | A batch parent's integrated acceptance is a **precondition** of the bound objective's/milestone's acceptance: `_objective_blockers` adds a blocker when the parent has no recorded independent acceptance. No second accept-check is created. | The `MANDATORY_OBJECTIVE` code, the active/deferred/rejected logic, and `milestone_accept_check` as the single gate. | 408 | `test_planning_acceptance.py`: batch parent unaccepted → objective acceptance blocked; parent accepted → passes to the existing evidence gate. |
| A3 | `DISPOSITION_CLASSES` (166-175), `AMENDMENT_SCOPE_FIELDS` (180) | `classify_disposition`, `scope_amendment`, `_finding_blockers` | 8 dispositions; 3 amendment fields (`criteria, scope, accepts_when`). | Either reuse the existing vocabulary for a batch finding/residual, or add one clearly named class; the ruling forbids weakening mandatory scope without an amendment, which `AMENDMENT_SCOPE_FIELDS` already expresses. | The effect mapping (`REQUIRED/ADVISORY/PENDING/GATED/UNDISPOSED`); the three scope fields. | 408 | `test_planning_acceptance.py`: an undisposed batch residual blocks; an owner-authorised bounded deferral passes. |
| A4 | `achieve_objective` (580-640); `ObjectiveRecord._check_result` (`planning_state.py:770-790`) | `roadmap objective achieve`; `planning_lifecycle` | Refuses achievement without one pinned evidence entry per mandatory criterion. The task files place `_check_result` in `planning_lifecycle`; it actually lives on `ObjectiveRecord` in `planning_state` (see §7.1). | Achievement of an objective delivered by a batch is refused while the parent's integrated acceptance is absent. | Evidence pinning; decider roles; idempotent no-op; `TransitionRefusal` codes. | 408 | `test_planning_lifecycle.py`: an objective with all tasks done but no batch acceptance is refused by name. |

### 2.5 `planning_retention.py` (4 units)

| # | Symbol (line) | Call site / consumer chain | Current behaviour | Required change | Must NOT change | Owner | Proving test |
| --- | --- | --- | --- | --- | --- | --- | --- |
| R1 | `purge_scope` (434-466), `_add_plan` (485), `_add_research` (495-515), `_add_done_records` (518-528) | `roadmap milestone accept-apply` → `_plan:1159` | Adds the plan, cited research, `done/` records, validation/lane/audit reports and scratch that name the milestone. | Classify a batch parent and its children like any milestone task; `_add_research` cites the parent's `batch_context` sources; integrated outcome evidence is pinned in the objective record before scope is final. | The `DISPOSABLE_CLASSES` set; `_assert_retained_absent` exact/prefix guards; non-batch scope. | 409 | `test_planning_retention.py`: a batch fixture's scope includes parent+children; a non-batch purge is unchanged. |
| R2 | `_receipt_tasks` (922-943), `_receipt_outcome` (914-919) | `_plan:1170`; archive receipts | One receipt per **terminal task** of the milestone; `replaced_by` from legacy. | Record one receipt per child id whose outcome names the parent's integrated acceptance, so retired child ids resolve after deletion. | No duplicate receipt row; the outcome vocabulary (`done/accepted/superseded/archived/cancelled`); numeric sort. | 409 | `test_planning_retention.py`: one receipt per child; a query naming a deleted child resolves through the receipt; second apply appends nothing. |
| R3 | `cleanup_preflight` (644-672), `_dependent_refusals` (832-866), `_objective_refusals` (794-829) | `roadmap milestone accept-apply` preflight | Refuses shared evidence, live references, decision references, open objectives, sole objective evidence, cross-milestone dependents, only-copy artifacts. | Refuse to delete the **only copy of the integrated outcome** and refuse to delete an artifact a **live dependent resolves through** the batch; a dependent on a member must resolve through the parent's acceptance receipt. | The existing refusal classes and their owner attribution; a non-batch preflight is byte-identical. | 409 | `test_planning_retention.py`: two new refusal cases; the existing seven `preflight_refuses_*` tests still pass. |
| R4 | `accept_apply` (1257-...), `_apply_locked` (1306-...), `_manifest` (1367) | `roadmap milestone accept-apply` | Archive write → journal → deletions → recovery; idempotent. | Unchanged order and journal; the batch only changes the receipt/scope inputs (R1–R3). | Archive-then-delete order; interrupted-recovery; no milestone status write. | 409 | `test_planning_retention.py`: double apply and interrupt-and-retry; non-batch unchanged. |

### 2.6 `planning_render.py` (6 units)

| # | Symbol (line) | Call site / consumer chain | Current behaviour | Required change | Must NOT change | Owner | Proving test |
| --- | --- | --- | --- | --- | --- | --- | --- |
| P1 | `_hierarchy_diagram` (675-739) | `render_milestone_hierarchy` (747) | `Milestone -> Objective -> Task`; each task is placed under every objective in `record.objective`; a parent-like record would appear as a sibling of its children. | Insert the optional batch level: objective → parent → child. A child is routed under its parent, not directly under the objective. | The batch-free diagram is byte-identical. `assigned`/leftover placement and the blocker node attachment. | 410 | `test_roadmap_render.py`: batch hierarchy; batch-free diagram byte-identical. |
| P2 | `render_milestone_hierarchy` (747-788), `MAX_PANEL_TASKS` (164) | `render_hierarchies` (791) | Over 60 task nodes, one panel per objective that owns tasks plus an "unassigned" panel. | Panel assignment must be batch-aware: a parent and its children stay one panel group; a shared child is defined once per diagram and not dropped. | The 60 threshold; "every task appears in at least one panel"; "defined once per diagram". | 410 | `test_roadmap_render.py`: `test_large_milestone_splits_without_dropping_a_node` still passes; a large batch splits without loss. |
| P3 | `render_dependency_graphs` (822-908) | `render_regions` (996) | Scheduling graph only: live prerequisite `-->`, cancelled/superseded `-.->`, receipt/unresolved/external gates `-.->`. No membership edge. | Keep scheduling edges only; add a **per-batch internal graph** built from the same `build_graph`. Draw membership as its own class (or in the hierarchy), and parent→child orchestration as its own class — never as `depends_on`. | The "no membership edge appears here" invariant; the existing gate/blocker nodes; deterministic ordering. | 410 | `test_roadmap_render.py`: `test_dependency_graph_uses_scheduling_edges_only`; internal graph block; no parent/child scheduling edge. |
| P4 | `render_legend` (916-933), `PALETTE` (84-126), `CLASS_MEANING` (128-137) | `render_regions` | 8 palette classes; legend says `-->` live prerequisite, `-.->` non-task gate/external/unresolved. | Add batch membership/orchestration visuals with one legend entry each; the three dependency classes must be distinguishable from the legend alone. | Existing meanings and colours; colour is an entity cue, label normative. | 410 | `test_roadmap_render.py`: legend contains the three classes; `test_composite_hierarchy_node_and_edge_sets` still passes. |
| P5 | `node_id` (222-239), `KIND_PREFIX` (170-176), `_Diagram.node` (257-272) | every diagram | Kinds: `milestone, objective, task, decision, gate`; reserved words suffixed; collision suffix per diagram. | Add a `batch` kind (e.g. `b_<id>`) and a distinct node class for the parent, so a parent and a child never collide after sanitisation. | The `[A-Za-z0-9_]` sanitiser; reserved-word suffix; collision loop. | 410 | `test_roadmap_render.py`: `test_adversarial_titles_do_not_break_or_collide`; parent/child ids stay distinct. |
| P6 | `validate_mermaid_structure` (1033-1127), `render_regions` (979-1004) | `roadmap.command_render:1600`; `_check_tree_block:1093-1114` | Accepts exactly the emitted subset; rejects subgraphs and unknown arrows; `ALLOWED_EDGE_FORMS = ("-->", "-.->")`. | Keep the subset strict. Express the three classes within `-->`/`-.->` plus distinct `classDef` styles (and separate graphs), never `subgraph`. | The subset; `RenderError` before write; "structurally valid, render unverified". | 410 | `test_roadmap_render.py`: `test_validator_accepts_the_emitted_subset`; `test_validator_rejects_each_injected_defect`; a malformed batch diagram is not written. |

### 2.7 `roadmap.py` (4 units)

| # | Symbol (line) | Call site / consumer chain | Current behaviour | Required change | Must NOT change | Owner | Proving test |
| --- | --- | --- | --- | --- | --- | --- | --- |
| D1 | `run_checks` (1460-1493) | `command_check:1513`; CI | Loads corpus once; `_check_planning_graph:1480`; regenerates/compares tree. | New batch classes enter through `_check_planning_graph`; during the window they are `WARN` with a named promotion owner. | Check order; "0 fail, 29 warn" for the live corpus until a member exists. | 407 / 410 | `roadmap.py check` before/after each task; the full-corpus count unchanged. |
| D2 | `_check_planning_graph` (1192-1202) | `run_checks` | Publishes every `integrity_findings` as its declared level; `INTEGRITY_LEVEL = WARN`. | Publish the batch scheduling/hierarchy findings unchanged (no filtering). Promotion to FAIL happens at the cutover the plan names, not mid-window. | No filtering; class names and owners. | 407 | `test_planning_graph.py` + live check: the 7 `dependency` warnings unchanged; new batch findings appear as WARN on a fixture. |
| D3 | `_check_tree_block` (1066-1120), `_check_now_block` (1140-1190) | `run_checks` | Tree/Now must equal `planning_render` output byte-for-byte; Mermaid structurally validated. | Accept the batch level in the regenerated tree; keep the FAIL class for stale/tampered/Mermaid-invalid. | The FAIL level; marker handling; "Now counts todo only". | 410 | `test_roadmap_render.py`: fresh/stale/tampered; `test_live_check_reports_no_tree_failure`. |
| D4 | `command_render` (1563-1653), `command_milestone` (1674), `milestone_next_action` (800-806) | CLI; acceptance | Render writes both regions; milestone verbs include `accept`/`accept-apply`; next action from `milestone_continuation`. | Render the batch level; `milestone accept-apply` consumes the parent's integrated acceptance as a precondition; next action is the parent. | Single generated document; no second roadmap; no milestone status write from render. | 410 / 409 | `test_roadmap_render.py` byte-identical second render; `test_planning_retention.py` acceptance consumes the gate. |

### 2.8 Skills (4 units)

| # | File | Where the batch enters | Required change | Must NOT change | Owner | Proving evidence |
| --- | --- | --- | --- | --- | --- | --- |
| K5 | `.agents/skills/plan-tasks/SKILL.md` | `## Decomposition` (83-87) and `## Intake and admission` (65-73); `## Delegation fallback` caller table (162-168); `## Return contract` (185-191) | Add a **classification** step: a coordinated decision cycle is emitted as `type: batch` + `batch_parent` children, not sibling tasks. Add the **refusal**: a plan that models a decision cycle as sibling tasks or as one monolithic task is refused, and the refusal must say *why* — it hides the decision inside one executor or duplicates membership the schema does not store — and name the correct shape and the owning task. | The five operations, the input/output contract, the research-gate rules, the duplicate/reopen rule, the "never renumber" rule. | 412 | Read-back against `docs/00-overview/development-process.md` (411); the caller table still names all five callers. |
| K6 | `.agents/skills/implement-multiple-tasks/SKILL.md` | `Steps 1, 4, 5` (14-18) and `## Planning handoff` (20-27) | Batch coordination enters at **Select** (a selected folder may contain a batch parent and children; select the parent as the dispatch unit), **Implement** (children run through the parent's shared context; no independent child dispatch), and **Close** (integrated acceptance is the Validator's, not the Implementor's). | One Implementor at a time; no task status writes; the permission barrier (executes, authors no task). | 412 | An actual delegation where a parent is dispatched and a child is never offered as an independent task. |
| K7 | `.agents/skills/validate-implementation/SKILL.md` | `## 5. Walk every gate` (42-48) and `## 7. Report and graph` (63-69) | Integrated acceptance enters at §5: the parent's `done` is a gate whose owner is an independent Validator, and the executing Tech Lead cannot judge it. §7 records the parent acceptance at a pinned revision and the graph shows the batch. | "Read-only Git only"; "never judge a gate you executed yourself"; the four-lane cap; the finding/rework rules. | 412 | A review where the parent acceptance is dispatched to a lane other than the executing Tech Lead. |
| K8 | `.agents/skills/implement-plan-multiagent/SKILL.md` | `## Planning handoff` (22-29) and `## Execute each block` (31-42) | A plan whose block is a batch is dispatched as one parent unit; the shared context is passed to each child session. | One implementor; no task authoring; no plan status. | 412 | A run where the parent is one block and the child sessions receive the same context. |

### 2.9 Agent instructions in both active runtime trees (2 units)

| # | Tree | Symbols | Required change | Must NOT change | Owner |
| --- | --- | --- | --- | --- | --- |
| K9a | `.codex/agents/{tech-lead,validator,planner,implementor}.toml` | `tech-lead.toml:73` "writes no ... milestone status"; `validator.toml:236` planning authority; `implementor.toml:55`; `planner.toml:80` | Add the self-acceptance line: a batch parent's acceptance is recorded by an independent Validator, never by the Tech Lead who executed the batch. | The planning-authority line and the no-status-write line. | 412 |
| K9b | `.opencode/agents/{tech-lead,validator,planner,implementor}.md` | Mirror of K9a (`tech-lead.md:412`, `validator.md:661`, `implementor.md:517`, `planner.md:475`) | Same change in the mirror. | Same invariants. | 412 |
| K9c | `.kilo/agents/*.md` (retired legacy tree) | same lines | Legacy: not part of the active runtime. Document as preserved history; do not edit unless the maintainer revives `.kilo`. | — | 412 (note) |

### 2.10 Document and artifact surfaces (5 units)

| # | File | Sections that state lifecycle/closure/gates/artifacts | Required change | Must NOT change | Owner |
| --- | --- | --- | --- | --- | --- |
| K10 | `docs/00-overview/development-process.md` | `## Artifacts and their single owners` (28-45, Task queue row 38); `## Task lifecycle` (108-139); `### Closure` (141-159); `## Plan authoring` (161-169); `## Gates` (171-183); `## Retention and hygiene` (212-230); `## Checks` (251-276) | Add the batch contract: `type: batch`, `batch_parent`, the optional hierarchy level, membership derivation, integrated acceptance, the parent's closure conditions, and the three dependency classes. State the lineage `Milestone -> Objective -> [Optional Batch Parent] -> Task`. | One home per rule; the existing status vocabulary; the closure lifecycle-field set; the retention trigger (milestone accepted). | 411 |
| K11 | `.ai/tasks/templates/task_template.yaml` | First document (1-161): `type` comment absent; `objective` (12-15); `depends_on` (34); `closure` (126-137); `## Fields in use beyond this template` (147-161) | Add `batch_parent` and `batch_context` with comments; note `type: batch` and the child's one-parent rule. | The two-document fixture shape; the closure comment; the legacy field block. | 406 (owner of the schema-adjacent template) / 411 (contract) |
| K12 | `docs/00-overview/decision-register.md` | `EB-1` row (177) | The row already exists and is the ruling home. No rewrite; 411 cites it. | The row text and its rejected alternatives. | 411 (cite only) |
| K13 | `docs/roadmap/r-07-execution-batch.md` + generated `docs/ROADMAP.md` | `## EB-01` (31-47); generated regions | The track doc already exists and points at the plan/registry/objectives/generated view. `ROADMAP.md` is regenerated by 410; never hand-edited. | Navigation-only track; generated region byte-stability. | 411 / 410 |
| K14 | `docs/00-overview/doc-maintenance-rules.md` | `## Documentation inventory` (143-175) and cadence rows | Add the batch rules to the "Overview, process and documentation governance" category so they are drift-checked. | The inventory's one-row-per-category shape. | 411 |

---

## 3. Membership derivation — the single-join proof

### 3.1 Invariant

> For every task record `c` and batch parent `p`:
> `c ∈ members(p)  ⇔  c.batch_parent == p.id`.
> `batch_parent` is single-valued (a child has at most one parent), and `p` stores **no** member
> list. The parent's `batch_context.objectives` is the parent's **declared objective set**, not a
> member list.

Stated structurally:

```
members(p) = { c ∈ tasks : c.batch_parent == p.id }
```

There is no second equation. A consumer that needs the children of `p` evaluates this comprehension
(or a cached index built from it in `build_graph`) and never reads a list off `p`.

### 3.2 What every current join is

| Join | Where | Derives from | Is it a batch member list? |
| --- | --- | --- | --- |
| Objective membership | `Corpus.members` (`planning_state.py:1683-1689`) | `task.objective` | No — objective membership. |
| Milestone membership | `TaskGraph.milestone_tasks` (`planning_graph.py:371-382`), `open_tasks` (384-409) | `task.roadmap_milestone` | No — milestone membership. |
| Scheduling | `_prerequisite_references` (552-568) | `task.depends_on` ∪ task-shaped `blocked_by` | No — scheduling. |
| Verification | `build_graph` `verified` (681-693) | `task.verifies` | No — verification reference. |
| Receipts | `ReceiptLedger.resolve` (`planning_state.py:1374-1384`) | archive blocks | No — retired-id resolution. |
| Batch | **does not exist yet** | — | The only field to add is `c.batch_parent`. |

No consumer reads `children`, `members`, `batch_members` or any parent-side list. The only prior
proposal for a parent-side list is an illustration in
`.ai/research/planning-workflow-review-2026-12-11.md:343` (`children: [...]  # derived, not
hand-maintained`), which was never implemented; it is exactly the second store `EB-1` refuses.

### 3.3 Measured behaviour today (scratch record, not the repository)

Using the real `planning_state._partition_task` and `TaskRecord.model_validate` on an in-memory record
with `type: batch` and `batch_parent: "400"`:

```
accepted_keys ['acceptance_criteria', 'depends_on', 'id', 'objective', 'priority', 'status', 'title', 'type']
legacy_keys   ['batch_parent']
unknown       ('batch_parent',)
has_batch_parent_attr  False
legacy_value  {'batch_parent': '400'}
type_attr     batch
batch_parent_in_TASK_FIELDS  False
```

So today: `type: batch` is **accepted silently** (free text), `batch_parent` is a single
`schema-unknown-field` **WARN** and is **invisible** as an attribute (reachable only through
`TaskRecord.legacy`). It is neither a FAIL nor a record-shape refusal. This is the "absent field, not a
second store" starting point.

### 3.4 The divergence check

A divergence between the two answers a consumer could give is only possible if a second store exists.
The check that catches it:

1. **Schema negative test** (406): a task record carrying a `children:`, `members:` or
   `batch_members:` key is refused (or at minimum reported as an unknown field, never typed). This
   proves no parent-side store can be authored.
2. **Derivation test** (407): `build_graph`'s derived `children` index equals
   `{id: [c.id for c in tasks if c.batch_parent == id]}` for the fixture corpus; a second brute-force
   computation in the test must match. (One implementation, one truth.)
3. **Render test** (410): every membership edge emitted in the hierarchy corresponds to some
   `child.batch_parent == parent.id`, and every `child.batch_parent` appears exactly once; no edge
   from a parent to a task that is not its child. This is the projection-level divergence check.
4. **Closure test** (408): `closure_findings(index)` derives the child set from `index` by
   `doc["batch_parent"] == parent.id`; it does not read a list off the parent.

No test can compare a parent-side list to the child refs, because the parent-side list must not exist
to compare. The strongest available check is the **schema refusal** plus the **brute-force
recomputation** in (2).

---

## 4. Dependency, cycle and readiness surface

### 4.1 Which function becomes "global readiness", which "internal readiness"

- **Global readiness** = `_readiness`/`readiness` (`planning_graph.py:850-936`) as consumed by
  `ready_tasks` (939), `objective_continuation` (997), `milestone_continuation` (1050) and the
  renderer. It must treat a batch parent as **one dispatchable node** and must **exclude** any task
  with a `batch_parent` from the top-level answer.
- **Internal readiness** = a new sibling-order answer (same core helper) that is asked only while the
  parent is `in-progress`; it answers "which child may start next", never "what may be dispatched".
- **Where a child must be excluded**: `ready_tasks` (G6) is the single choke point. If a child never
  enters `ready_tasks`, it also cannot enter `objective_continuation`/`milestone_continuation`/the
  Now block. Add the exclusion there, not in each consumer.

### 4.2 Scheduling rules and where they are refused

| Contradiction | Refused in | Owner |
| --- | --- | --- |
| Nested batch (a batch is a child) | `Corpus` structural pass (S4) | 406 |
| Second parent | `TaskRecord.batch_parent` single-value + structural pass (S4) | 406 |
| Non-batch parent / missing parent | structural pass (S4) | 406 |
| Cross-milestone member | structural pass (S4) | 406 |
| Child objective outside parent's set / uncovered parent objective | structural pass (S4), reading `normalise_objective_refs` (S5) | 406 |
| Parent↔own-child scheduling edge (either direction) | `_dependency_findings` (G9) | 407 |
| Child `depends_on` outside siblings | `_dependency_findings` (G9) | 407 |
| External dependency expressed on a child | `_dependency_findings` (G9) | 407 |
| Hierarchy cycle | `_cycle_findings` (G10) | 407 |
| Global/internal dependency cycle | `_detect_cycles`/`_cycle_findings` (G12/G10) | 407 |
| Independent child dispatch | `ready_tasks` exclusion (G6) | 407 |
| Dependent released before integrated acceptance | `_satisfaction` (G4) | 409 |

### 4.3 The "two readiness answers, one implementation" seam

`build_graph` must expose one derived membership map and one readiness core. The check, renderer,
dispatch selection and acceptance gates must all consume that build (plan Decision 4). The renderer
must not re-derive membership; it reads `graph` (P3). This is the concrete anti-divergence rule from
plan Risks row 1.

---

## 5. Acceptance, closure and retention surface

### 5.1 Closure path

`check_task_move.verify` (K4) → `_check_prerequisites` (K3) → `closure_findings` (K2). The batch
branch is added in **K2 only**. K4 must not add a second accept-check route. K1 keeps `batch_parent`
and `batch_context` in the protected set so a closure cannot rewrite membership or context.

A batch parent's `done` must additionally require:

1. every mandatory child obligation satisfied;
2. every parent acceptance criterion mapped to pinned evidence;
3. every research finding/residual disposed;
4. documentation and architectural constraints verified;
5. an independent Validator's acceptance at a pinned revision, with `actor != executor`;
6. mandatory scope not weakened/rejected/deferred without an attributed owner amendment.

### 5.2 Objective/milestone acceptance

`milestone_accept_check` (A2) remains the **only** gate. The parent's integrated acceptance becomes an
`AcceptanceBlocker` produced by `_objective_blockers` (or the evidence rows in `criterion_evidence_table`,
A1). There is no new `acceptance_gate` function (the task files name one, see §7.1). Objective
achievement (`achieve_objective`, A4) refuses while the parent acceptance is absent.

`DISPOSITION_CLASSES` (A3) is reused; do not change the 8 existing dispositions or the 3 amendment
scope fields.

### 5.3 Retention

- `purge_scope` classifies the parent and children as milestone tasks (R1).
- `_receipt_tasks` writes one receipt per child id, naming the parent's integrated acceptance (R2), so
  retired ids resolve.
- `cleanup_preflight` must **refuse** deleting (a) the only copy of the integrated outcome (extend
  `_objective_refusals`'s `sole-evidence` rule to the batch's integrated evidence) and (b) an artifact
  a live dependent resolves through (`_dependent_refusals`, R3). The existing `sole-evidence` refusal
  already refuses a path pinned in `objective.result.evidence`, which is where the integrated outcome
  must be recorded.
- `accept_apply` (R4) keeps archive-then-delete and the journal; no second cleanup path.

---

## 6. Renderer and generated-view surface

### 6.1 Where the batch level enters

`_hierarchy_diagram` (P1) is the single hierarchy builder. Today it loops objectives, then tasks whose
`objective` contains the objective id, and places each directly under the objective. A batch parent
declares objectives, and its children name the same objectives, so without a change parent and
children appear as siblings. The optional level enters **inside the objective loop**: after the
objective node, place the parent (if the objective has one), then the parent's children, then any
tasks of that objective with no `batch_parent`.

### 6.2 Panel split

`render_milestone_hierarchy` (P2) splits at `MAX_PANEL_TASKS = 60` per objective. It must group a
parent with its children and must keep "every task appears in at least one panel; defined once per
diagram". A child must not be duplicated across objective panels.

### 6.3 Three dependency classes inside the allowed subset

`ALLOWED_EDGE_FORMS = ("-->", "-.->")`; `validate_mermaid_structure` rejects `subgraph`. Therefore the
three classes must be distinguished by **node class + classDef style + which graph they appear in**,
not by adding a third arrow or a subgraph:

| Class | Data source | Where drawn | Visual device (within the subset) |
| --- | --- | --- | --- |
| Membership | `child.batch_parent == parent.id` | hierarchy | solid `-->` from parent to child in the hierarchy, parent node has its own `batch` class; legend entry "membership" |
| Orchestration | parent executes/coordinates (derived: parent is `in-progress` and has children) | internal batch graph | parent node `batch` class + `-.->` or a distinct classDef; legend entry "orchestration" |
| Scheduling | `depends_on` / task-shaped `blocked_by` | dependency graph | existing `-->` live prerequisite, `-.->` gate; legend already defines this |

**Ambiguity to resolve before 410**: the 410 `code_hint` says `membership: parent -.-> child` and
`orchestration: parent --> child`, which is the reverse of the natural reading and collides with the
existing meaning of `-.->` ("non-task gate") and `-->` ("live prerequisite"). The renderer needs one
unambiguous assignment, or the legend and the check will disagree. This is recorded as a spec
deviation (§7.2). The safe resolution is: hierarchy = membership (parent→child solid, parent class
`batch`); dependency graph = scheduling only (unchanged); internal batch graph = orchestration
(parent→child with a distinct class/line style); and the legend names all three. The structural
validator only needs to keep accepting the two arrow forms; the classDef styles carry the rest.

### 6.4 Node-id sanitisation

`node_id` (P5) uses `KIND_PREFIX`. Add `"batch": "b"`. A parent and a child of the same numeric id are
already distinct kinds (`t_` vs `b_`), and a batch id that sanitises to a reserved Mermaid word gets
`_node`. The per-diagram collision loop handles two same-kind entities. No change to the sanitiser is
allowed; a changed sanitiser would break existing ids in `docs/ROADMAP.md`.

### 6.5 Generated-view parity

`roadmap.command_render` (D4) and `_check_tree_block` (D3) compare the generated region byte-for-byte.
The batch level must be produced by the same `render_regions` (P6) the check consumes; a second
rendering path is forbidden. The batch-free milestone must render byte-identically, or the live
`check` becomes a FAIL (the current 0 FAIL baseline would break).

---

## 7. Caller, skill and agent-instruction surface

### 7.1 Spec deviations found in the task files (must be reconciled by 411/412 or the owning task)

| Deviation | Evidence | Recommendation |
| --- | --- | --- |
| `planning_acceptance.acceptance_gate` is named by 405 and 408 but **does not exist**; the real symbol is `milestone_accept_check` (`planning_acceptance.py:1114`). | `grep '^def acceptance_gate'` → none; `def milestone_accept_check` at 1114. | `[SPEC-DEVIATION]` Update 408/405 to name `milestone_accept_check`; or add a thin alias if the planner intended a new name (not recommended — a second entry point is the "second accept-check" the plan forbids). |
| `planning_lifecycle._check_result` is named by 405 and 408, but `_check_result` is a method of `ObjectiveRecord` in `planning_state.py:770`, not in `planning_lifecycle`. | `planning_lifecycle.py` has no `_check_result`; `planning_state.py:770`. | `[SPEC-DEVIATION]` Point 408 at `ObjectiveRecord._check_result`; the lifecycle change is in `achieve_objective`. |
| 410's three-class `code_hint` assigns `membership: parent -.-> child` and `orchestration: parent --> child`, which contradicts the existing `-.->` = non-task gate and `-->` = live prerequisite. | 410 yaml `changes` block; `planning_render.py:157-158,930-931`. | `[SPEC-DEVIATION]` Resolve the mapping before 410; see §6.3. |
| The task's declared deliverable path is `.ai/research/405-execution-batch-blast-radius.md`, but this audit was routed to `.ai/tmp/pwf-01/eb-405-blast-radius.md`. | 405 yaml `files:` vs orchestrator brief. | Either copy the report to the declared path when the milestone wants it durable, or update the task's `files:` block. |

None of these is a code defect; they are wording/coordinate defects in the task files that would
otherwise send an implementor at a nonexistent symbol.

### 7.2 Skill changes, restated as procedure

- **`plan-tasks`**: add a new section (after `## Decomposition`) named e.g. "Execution-batch
  classification and refusal". It must classify a coordinated decision cycle as a batch and **refuse**
  sibling-task or monolithic-task modelling with a reason: sibling tasks hide the decision boundary
  and duplicate nothing the schema stores; one monolithic task hides the decision inside one executor.
  The refusal must name the correct shape (`type: batch`, one parent, `batch_parent` children) and the
  owning task. The caller table gains the same classification for `PLAN`.
- **`implement-multiple-tasks`**: batch coordination enters at Select (select the parent as the unit),
  Implement (shared context; no independent child dispatch), Close (integrated acceptance by the
  Validator).
- **`validate-implementation`**: integrated acceptance enters at §5 (the parent's `done` is a gate;
  the executing Tech Lead cannot judge it) and §7 (record the pinned parent acceptance; the graph shows
  the batch).
- **`implement-plan-multiagent`**: a batch block is one parent unit; the shared context is passed to
  each child session.

### 7.3 Agent instructions in both active runtime trees

The two active trees are `.codex/agents/*.toml` and `.opencode/agents/*.md`. They mirror each other;
`.kilo/agents/*.md` is the retired legacy tree and is preserved history. Add the self-acceptance line
to the tech-lead and validator instructions (and the planning-authority line already present must not
be weakened). Evidence: `tech-lead.toml:73`, `validator.toml:236`, `implementor.toml:55`,
`planner.toml:80` and their `.opencode` mirrors.

---

## 8. Documentation surface

| Place that states lifecycle / closure / gates / artifacts | What must change | Owner |
| --- | --- | --- |
| `development-process.md` §Artifacts and their single owners, **Task queue** row (38) | State that a task may be a batch parent or a member; the task queue still owns one record per file. | 411 |
| §Task lifecycle field table (112-128) | Add `type: batch`, `batch_parent`, `batch_context`; state that a missing `batch_parent` is not a finding. | 411 |
| §Task lifecycle rules (130-139) | Add: one parent, same milestone, subset/coverage, no parent↔child scheduling edge, membership is not scheduling, no independent child dispatch. | 411 |
| §Closure (141-159) | Add the parent's integrated-acceptance conditions and the independent Validator; the lifecycle-field set stays the same. | 411 |
| §Plan authoring (161-169) | A plan may carry a batch classification, not task status. | 411 |
| §Gates (171-183) | A batch parent's acceptance is a gate whose owner is an independent Validator. | 411 |
| §Validation and rework (185-210) | Integrated acceptance is one verdict for the batch, not per-child. | 411 |
| §Retention and hygiene (212-230) | The integrated outcome survives in the objective record and receipts; retired child ids resolve. | 411 |
| §Checks (251-276) | Add the new batch classes at their level (WARN during the compatibility window) and the promotion owner. | 411 |
| `task_template.yaml` (first document) | Add `batch_parent` and `batch_context` with comments; note `type: batch`; the template is the schema. | 406 / 411 |
| `decision-register.md` `EB-1` (177) | Already the ruling home; cite, do not rewrite. | 411 |
| `doc-maintenance-rules.md` inventory (143-175) | Add the batch rules to the process-governance category so drift is checked. | 411 |
| `docs/roadmap/r-07-execution-batch.md` | Already navigation-only; no rewrite; 410 supplies the generated view. | 411 / 410 |

---

## 9. Compatibility surface for records without `batch_parent`

### 9.1 Measured counts

**Pinned baseline** (`git ls-files .ai/tasks`, `HEAD = 05d2e26`; the ten authored tasks are untracked
and therefore excluded):

| Measure | Value |
| --- | --- |
| Task records | **155** |
| Records with `type` | 153 |
| Records without `type` | 2 — `done/106-isolate-explicit-token-worker-staging_DONE.yaml`, `done/154-apply-approved-b07-query-capacity_DONE.yaml` |
| `type` values | `implementation` 103, `verification` 22, `operational` 2, `research` 17, `documentation` 9 |
| Records with ≥2 objectives | **1** — task `365`, `objective: [OBJ-007, OBJ-011]` (`todo/365-remediate-managed-read-path-capacity.yaml`) |
| Records with `batch_parent` | **0** |
| Records affected by the C2 subset rule | **0** (no child exists; the only record that would be affected if it became a child is 365) |

**Live corpus** (working tree, including the ten authored tasks):

| Measure | Value |
| --- | --- |
| Task records | **165** |
| Records with `type` | 163 |
| Records without `type` | 2 (same two) |
| `type` values | `implementation` 109, `verification` 23, `operational` 2, `research` 17, `documentation` 11, `audit` 1 |
| Records with ≥2 objectives | **1** — task `365` |
| Records with `batch_parent` | **0** |
| Records affected by the C2 subset rule | **0** |
| `roadmap.py check` | **0 fail, 29 warn (exit 0)** |

The warning classes at the pinned revision: 7 `dependency`, 2 `milestone-continuation`, 6
`closure-state`, 2 `done-status`, 8 `frontmatter`, 2 `schema-missing-field` (`type`), 1
`schema-missing-field` (`priority`), 1 `task-status`. Total 29.

### 9.2 Per-consumer compatibility statement

For a record with no `batch_parent`, **every** consumer must behave exactly as at `05d2e26`:

| Consumer | Compatibility statement |
| --- | --- |
| `planning_state` S1–S5 | No new required field; `batch_parent` absent is not a finding; the two `type`-less and one `priority`-less records still warn, not fail. |
| `planning_graph` G1–G12 | Readiness, ordering, depths, cycles, continuation and next actions are identical; the 7 `dependency` and 2 `milestone-continuation` warnings unchanged. |
| `check_task_move` K1–K4 | A non-batch closure returns the exact current `closure_findings`; `LIFECYCLE_FIELDS` unchanged; the protected digest unchanged. |
| `planning_acceptance`/`planning_lifecycle` A1–A4 | The same 8 dispositions; the same evidence table; an ordinary objective acceptance unchanged. |
| `planning_retention` R1–R4 | Purge scope, receipts, preflight and apply are byte-identical for a non-batch milestone. |
| `planning_render` P1–P6 | A batch-free milestone renders byte-identically; a second render is identical; the structural validator accepts the same subset. |
| `roadmap` D1–D4 | The live verdict stays `0 fail, 29 warn`; no new FAIL is introduced by the batch code. |
| Skills/agents/docs | The classification/refusal is additive; an independent task is still independent and is never forced into a batch. |

**Rule (plan "Temporary compatibility policy"):** a finding that appears on a record the task did not
touch is a regression, not a warning.

---

## 10. Blast-radius map with claim coverage (C1–C10)

Each claim maps to at least one consumer row; no claim is unowned.

| Claim | What it asserts | Consumers that implement/prove it | Owning task(s) |
| --- | --- | --- | --- |
| C1 | One parent of the batch type; no registry; nested/second/non-batch/cross-milestone/hierarchy/cycle refusals | S1, S2, S3, S4, G1, G9, G10, G12 | 406, 407, 414 |
| C2 | ≥2 objectives; child subset; non-empty; full coverage; incomplete refused | S4, S5, A1 | 406, 414 |
| C3 | Child request resolves to parent; global vs internal readiness; parent enters `in-progress` at start; no independent child dispatch/premature downstream | G3, G5, G6, G7, D4 | 407, 410, 414 |
| C4 | Every subagent gets the shared context; a real run demonstrates it | S1 (`batch_context`), K5, K6, K9a/b | 406, 412, 414 |
| C5 | Safe parallelism; conflicts reconciled before dependent work | G4, G9, K6 | 407, 412, 414 |
| C6 | Context persisted and progressively updated; interruption resumed from durable state | S1, R1, G8 | 406, 409, 414 |
| C7 | New work/failed verification re-enters via `plan-tasks` REPLAN within the batch | K5, G9 | 412, 414 |
| C8 | Parent `done` refused until child obligations, criterion evidence, finding disposition, docs/architecture, independent Validator at pinned revision; self-acceptance refused; no-go rejects approach | K2, K3, K4, A1, A2, A3, K7 | 408, 414 |
| C9 | Downstream ready only after parent acceptance; member completion never releases; cancelled never satisfies | G4, R2, R3 | 408, 409, 414 |
| C10 | Render hierarchy/internal graph/real next actions with membership/orchestration/scheduling distinct; retention preserves outcome; retired ids resolve; no regression | P1–P6, R1–R4, D1–D4, K6 | 409, 410, 414 |

**Coverage gaps (none fatal):**

- **C4/C5/C6** are only partly implementable in the deterministic tooling: the model can *store* the
  context and the graph can *order* work, but the "actual propagation" and "actual concurrent
  reconciliation" are semantic claims proved only by 414's real run. The tool consumers (S1, R1,
  G4/G9) are necessary but not sufficient; 414 owns the evidence. This is a **semantic coverage gap**,
  not a missing consumer.
- **C5's "reconciled rather than serialised away"** has no deterministic enforcement; only the skill
  (K6) and 414 can evidence it.

---

## 11. Model-gap register

Every invariant the current model cannot express, with evidence. The planning lane's known gap is
confirmed first.

### G1 — `batch_parent` has no field (confirmed, measured)

A child cannot be represented at all today. `TaskRecord` has no `batch_parent`; `_partition_task`
puts it in `legacy` and emits `schema-unknown-field` WARN; `TaskRecord.legacy` carries it with no
attribute. Evidence: measured output in §3.3; `planning_state.py:830-883`, `1292-1311`.
**Home:** 406 types the field. **Status:** gap that 406 closes.

### G2 — `type` has no closed vocabulary

`type: str | None = None` (`planning_state.py:844`). `_check_task_status` (`1272-1289`) validates
`status`, never `type`; `TASK_WINDOW_REQUIRED_FIELDS` (`169`) checks presence only. So `type: batch`
is accepted, but so is `type: Batch`, `type: batchh` or any string. Evidence: 6 live values; a closed
`Literal` would have to include all six plus `batch`. **Recommendation:** `[BEST-PRACTICE]` make
`type` a closed `Literal` (trivial, small effort) **only** if the compat check proves every live
value is in it; otherwise keep free text and document why. **Owner:** 406.

### G3 — A milestone row has no amendment home (confirmed, the planning lane's finding)

`MilestoneRecord` (`800-818`) has no `amendments` field and inherits `_Record`'s
`extra="forbid"` (`551-554`). Adding an `amendments:` key makes the loader reject the row, drop it,
and report every task naming the milestone as unknown-milestone. Evidence: the plan's `R08 amendment`
section (261-267) says the loader refused the key; the live `ROADMAP.yaml` R08 change was applied to
`PWF-01`'s `C8` claim text **and** to `OBJ-001.amendments` (`field: accepts_when`), not to the
milestone row. **Consequence:** an accepted claim can be amended only through the objective ledger.
**Status:** inherited, accepted; 405 records it; 411 documents it. **Recommendation:** `[DOC-UPDATE]`
state this explicitly in the process document's amendment rule.

### G4 — A criterion cannot be replaced

`CriterionRecord` (`planning_state.py:603-610`) is part of an immutable `ObjectiveRecord`; the
amendment path (`AMENDMENT_SCOPE_FIELDS = {criteria, scope, accepts_when}`, `planning_acceptance.py:180`)
is a scope-reduction record, not a replacement of the statement. `scope_amendment` (`449-473`) matches
an attributed rationale; it does not rewrite text. The process document (`157`) says an amendment is
"never substituted for the text it changes". **Consequence:** a wrong criterion cannot be corrected in
place, only appended/amended and read alongside. **Status:** accepted by the model.
**Recommendation:** `[DOC-UPDATE]` make the "append, never replace" rule explicit for criteria.

### G5 — A batch parent and a child cannot be distinguished in `verifies`

`verifies: References` (`853`) is a flat task-id list; `build_graph` resolves it in the same namespace
as `depends_on` (`681-693`). Nothing can express "this verification verifies the integrated batch
parent" vs "verifies child X". The ruling says "existing `verifies` semantics are preserved"
(`EB-1`), so a verifier cannot be told to verify the parent specifically. Evidence: no consumer
inspects `verifications` beyond unresolved-reference reporting; the task 408 acceptance criterion
"a parent verifying its own children produces no acceptance" depends on this gap. **Status:**
accepted, 408 must enforce it explicitly. **Recommendation:** `[DOC-UPDATE]` / `[BEST-PRACTICE]`
document the limitation; do not overload `verifies`.

### G6 — `batch_context` has no field

The shared context cannot be stored today; like G1 it would be an unknown-field WARN in `legacy`.
Evidence: `TaskRecord` fields (`830-883`); 406's `code_hint` defines the block. **Home:** 406.

### G7 — Closure cannot express "independent Validator" as a typed fact

`ClosureRecord` (`571-583`) has `state, closed_by, closed_at, revision, evidence`. There is no typed
`validated_by`/`accepted_by` or an "independent of executor" flag; independence must be encoded in
`closed_by` + `evidence` text. Evidence: `_check_result`/`closure_findings` do not compare
`closed_by` to `executor` today; 408 must add that comparison. **Status:** a rule the gate can enforce
from existing fields, not a new field. **Recommendation:** `[BEST-PRACTICE]` enforce
`closed_by != executor` in `closure_findings` rather than inventing a field.

### G8 — Orchestration is not a stored fact

The model has exactly two task-to-task relations: `batch_parent` (membership, after 406) and
`depends_on`/task-shaped `blocked_by` (scheduling). "Orchestration" (the parent coordinates its
children) is a **rendering convention**, not a stored fact; the renderer must infer it from
`type: batch` + membership + parent status. Evidence: `EB-1` names the three classes; `planning_render`
has no orchestration data source. **Consequence:** 410 must define orchestration precisely or the
legend is decorative. **Recommendation:** `[DOC-UPDATE]` define orchestration as "the parent node and
its membership edges in the internal graph" so a reader can verify it.

### G9 — A batch cannot be modelled as an objective

Deliberately excluded by `EB-1`; recorded only so no later lane attempts it. Not a gap to close.

---

## 12. Risk table — regression in the live corpus (29 warnings) and the negative test each task must ship

The live corpus at the pinned revision is the regression control. A new finding on an untouched
record is a regression. Each row names the concrete regression and the **negative test that must exist
before the change**.

| Task | Concrete regression it could cause | Negative test that must exist |
| --- | --- | --- |
| **406** (schema) | Adding `batch_parent`/`batch_context` to the typed set or a structural pass could (a) turn the 2 `schema-missing-field` `type` warnings and 1 `priority` warning into `FAIL`, (b) change `_partition_task` so a legacy key is no longer preserved, or (c) make the 2 `type`-less records (`106`, `154`) refuse to load. | A no-batch corpus load yields the **exact** 29-warning set and no FAIL; `106`/`154` still load with their current warnings; a record with no `batch_parent` is not a finding; unknown batch field/integer/dangling `batch_parent` each refused by its own class. |
| **407** (readiness/scheduling) | A changed `_readiness`/`ready_tasks` can silently change the Now block, next actions, `objective_continuation` and the 2 `milestone-continuation` warnings; a parent/child edge rule can misfire on a legacy `depends_on`. | Full no-batch fidelity: every record's readiness, ordering key, cycle set, next action and the 2 `milestone-continuation` warnings identical to baseline; parent/child edge in both directions refused on fixtures; membership alone produces no edge. |
| **408** (closure/acceptance) | `closure_findings` is shared by **every** task move; a batch branch that fires on a non-batch record would refuse normal closure (the 6 `closure-state` + 2 `done-status` are already edge cases) or could let a parent close early. | Non-batch `closure_findings` output is identical for all 165 records; the 6 `closure-state` warnings unchanged; a parent with an open child/missing evidence/undisposed finding/self-acceptance is refused; the independent-Validator case passes; a direct status edit that skips the helper is reported by `check`. |
| **409** (release/retention) | `_dependent_refusals`/`_objective_refusals` changes can refuse a currently-clean non-batch purge or admit an unsafe batch purge that deletes the only integrated outcome; `_receipt_tasks` can duplicate rows. | A non-batch purge scope/refusals/receipts is byte-identical; the existing 7 `preflight_refuses_*` tests pass; a deleted child id resolves through a receipt; only-copy and live-dependent refusals fire; double apply appends nothing; interruption recovers. |
| **410** (render) | Any change to `_hierarchy_diagram`/`node_id`/`PALETTE` can change `docs/ROADMAP.md` for batch-free milestones, making `_check_tree_block` FAIL (the current 0 FAIL baseline); a malformed batch diagram can be written. | A batch-free milestone renders byte-identically (digest compare); a second render is byte-identical; `test_live_check_reports_no_tree_failure` passes; a malformed batch diagram raises `RenderError` and is not written; the three classes are distinct in the legend. |
| **411** (docs) | A new section can create a broken link/anchor (`docs-link` FAIL) or a second home for a rule; the inventory row can drift. | `roadmap.py check` remains `0 fail, 29 warn`; every new relative link resolves; the process doc cites rather than restates the register/track/registry. |
| **412** (skills/agents) | A broken relative link in a skill is a `skill-link` FAIL; a restated lifecycle creates a second home. | `roadmap.py check` remains `0 fail, 29 warn`; every skill link resolves; a read-back shows the skills cite the process doc rather than duplicate it. |
| **413** (migration) | Adding `batch_parent` to real PERF-02 records can change readiness/next actions and break the PERF-01 negative control. | PERF-01's twelve records: no `batch_parent`, unchanged readiness and next actions; the migration is idempotent; `check` counts unchanged for every untouched record. |
| **414** (qualification) | Must change nothing; a "pass" without executing the semantic half is a false green. | No repository write; the report labels the real-run claims as observed or `BLOCKED`; the negative-control files are unchanged. |

### 12.1 The three highest risks

1. **406 — turning legacy tolerance into a FAIL.** The loader's deliberate tolerance (2 records without
   `type`, 1 without `priority`, 1 underscore status) is the compatibility window. A schema change that
   routes those through a new `batch` branch, or that stops preserving undeclared fields in `legacy`,
   would drop records and break the "0 fail" baseline. Mitigation: the "no-batch corpus verdict
   identical" test is a hard gate, not a warning.
2. **407 — silently changing global readiness.** `ready_tasks` feeds the Now block, next actions,
   objective/milestone continuation and the renderer. A child that leaks into the global answer would
   appear as an independent next action (violating C3) and change the render for every milestone. The
   exclusion must live in one place (`ready_tasks`) and be proved by a no-batch byte-identical
   comparison plus a child-never-ready test.
3. **408 — regressing the shared closure helper.** `closure_findings` is on the only path every task
   move uses. A batch branch that misfires on a non-batch record blocks normal closure; a branch that
   trusts `closed_by` lets a parent self-accept. The negative tests are the 165-record
   closure-finding comparison (non-batch) and the self-acceptance/independent-acceptance pair.

---

## 13. Recommendation summary (advisory)

| Label | Change | Why | Effort | Priority |
| --- | --- | --- | --- | --- |
| `[SPEC-DEVIATION]` | Rename 408/405's `acceptance_gate` to `milestone_accept_check`; point `_check_result` at `ObjectiveRecord`. | Avoid sending an implementor at a nonexistent symbol; avoid creating a second accept-check. | trivial | recommended |
| `[SPEC-DEVIATION]` | Resolve 410's three-class edge mapping before implementation. | With only `-->`/`-.->` and no `subgraph`, the current hint contradicts existing meanings and cannot be validated. | small | recommended |
| `[BEST-PRACTICE]` | Make `type` a closed `Literal` *after* proving all six live values, including `batch`. | Prevents typo drift (`Batch`, `batchh`) and makes `type: batch` a real invariant. | small | recommended |
| `[BEST-PRACTICE]` | Enforce `closed_by != executor` for a batch parent in `closure_findings` instead of a new field. | Expresses "independent Validator" from existing data; no schema growth. | small | recommended |
| `[BEST-PRACTICE]` | Put orchestration's definition in the process document's three-class paragraph. | Otherwise the third legend class is decorative and unverifiable. | trivial | recommended |
| `[DOC-UPDATE]` | State the milestone-row amendment gap (G3) and the append-never-replace rule (G4) explicitly. | The model cannot express them; documenting the limitation prevents a future lane from trying to add a second home. | trivial | recommended |
| `[DOC-UPDATE]` | Record the measured compatibility numbers (155 tracked / 165 live / 0 `batch_parent`) in the process or plan. | A remembered number drifts; a measured one with a command is the regression control. | trivial | recommended |

No recommendation is mandatory; the ruling (`EB-1`) forbids the alternatives that would otherwise be
tempting (a batch registry, a parent-side member list, a new status).

---

## 14. One-line answers

- **Consumer count:** 51 units (40 symbol-level tool units across 8 modules, 4 skills, 2 active agent
  runtime trees, 5 document/artifact surfaces).
- **Measured compatibility:** pinned baseline 155 task records (153 with `type`; values
  implementation 103 / verification 22 / operational 2 / research 17 / documentation 9), 0 with
  `batch_parent`, 1 multi-objective (`365` = `[OBJ-007, OBJ-011]`), 0 subset-affected; live corpus 165
  records (163 with `type`), 0 with `batch_parent`, 0 subset-affected; `check` = 0 fail, 29 warn.
- **Model gaps:** G1 `batch_parent` absent (measured); G2 `type` open vocabulary; G3 milestone row has
  no amendment home (confirmed, `extra="forbid"`); G4 criteria cannot be replaced; G5 `verifies` cannot
  distinguish parent from child; G6 `batch_context` absent; G7 closure has no typed "independent
  Validator"; G8 orchestration is not a stored fact.
- **Three highest risks:** 406 legacy tolerance → FAIL; 407 global readiness leak; 408 shared closure
  helper regression.
- **Report path:** `.ai/tmp/pwf-01/eb-405-blast-radius.md`.
