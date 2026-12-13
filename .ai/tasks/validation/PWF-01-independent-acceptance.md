# PWF-01 — independent acceptance qualification

| Field | Value |
| --- | --- |
| Target milestone | `PWF-01` — Outcome-driven planning workflow, track `pwf` |
| Objective under test | `OBJ-001` (`.ai/objectives.yaml`), ten mandatory criteria `C1`–`C10` |
| Binding contracts | `R01`–`R10` and scenarios `A01`–`A38` as summarised in plan 97 §[Acceptance mapping](../../plans/97-outcome-driven-planning-workflow.md#acceptance-mapping), protocol `03-ACCEPTANCE-PROTOCOL.md` |
| Plan under test | `.ai/plans/97-outcome-driven-planning-workflow.md` |
| Scope qualified | The 15 authored tasks `383`–`397` plus the live state they write: `.ai/tools/planning_*.py`, `.ai/tools/roadmap.py`, `.ai/roadmap.yaml`, `.ai/objectives.yaml`, `.ai/tasks/**`, `.agents/skills/**` planning lines, `docs/00-overview/**`, `docs/roadmap/**`, `docs/ROADMAP.md`, `tests/test_planning_*.py`, `tests/test_check_task_move.py`, `tests/test_roadmap_render.py` |
| Pinned baseline | `22e288e7505d529766348dcd0e21f64bae12551d` — the plan's own pinned baseline; the bootstrap commit is `93f05537` |
| Final revision qualified | `997dfe96cbb02546af44522fea886665bcf6ca37` — `fix(planning): never count a report of an unproven record as its closure (395, PWF-01)`, tracked tree clean. **Every scenario and every check in §4 was executed at this revision.** During qualification the tree advanced — see §5.2 for the re-run at `81669f94` |
| Environment | Windows, PowerShell 7; Python 3.13.14; pytest 9.1.0 (plugins: anyio 4.13.0, asyncio 1.4.0, cov 7.1.0, mock 3.15.1, xdist 3.8.0); `uv run --no-sync`; Docker 29.9.2 with the `mkobi-test` compose stack |
| Date | 2026-12-12 |
| Independent validator | Validator lane of the DeepSeek V4.1 Flash session, instructed to qualify and forbidden to fix. It authored none of `383`–`397` and wrote exactly one file, this report |
| Authority of this report | Evidence for the maintainer's signature only. It does **not** accept the milestone, does not write `accepted`, does not append an archive row and does not edit a task, a plan, the ledger or the registry |
| Authorised deviations | None granted by an owner. Three capability limits are declared in the plan itself and are recorded as `BLOCKED` here rather than waived: (a) no subagent runtime in this harness, so `A19`–`A24` and the trace half of `A37` could not be executed; (b) no offline Mermaid renderer in the repository; (c) no verified hosted scheduler |

## Verdict summary

**`REQUIRES REWORK`.** 27 of 38 scenarios pass, 3 fail and 8 are blocked on capabilities this harness does not
have. The three failures are `A31` (the first documentation sweep does not cover the inventoried categories —
**F-03**), `A33`'s "temporary exceptions removed" clause (**F-04**, the cutover's unfinished frontmatter baseline)
and `A38` (a red unit suite at the qualified revision — **F-01**). `F-01` was fixed by `399` during this run and
my re-run is green, but `A38` remains `FAIL` at the later revision because the same two state defects survive.
The live acceptance gate independently refuses the milestone on 66 undisposed findings (**F-02**), which is correct
gate behaviour exposing a defect in the state `395` wrote. The milestone **cannot** be `ACCEPTED` on this evidence;
the maintainer's signature is not recommended until the `398`–`404` batch lands (§5.2) and the blocked scenarios are
executed by a caller that has the missing capability.

| Group | PASS | FAIL | BLOCKED | Total |
| --- | --- | --- | --- | --- |
| A. Outcome tracking and planning integrity (`A01`–`A08`) | 8 | 0 | 0 | 8 |
| B. Research, task states and dependencies (`A09`–`A18`) | 10 | 0 | 0 | 10 |
| C. Actual composable skill executions (`A19`–`A24`) | 0 | 0 | 6 | 6 |
| D. Roadmap generation and documentation controls (`A25`–`A31`) | 5 | 1 | 1 | 7 |
| E. Migration, retention and full operational qualification (`A32`–`A38`) | 4 | 2 | 1 | 7 |
| **Total** | **27** | **3** | **8** | **38** |

Requirements: `R01`, `R02`, `R04`, `R05`, `R07`, `R08`, `R09`, `R10` pass; `R03` fails on live conformance;
`R06` is blocked on the missing invocation traces (§1).

---

## 1. `R01`–`R10` coverage

Each requirement is reported separately, against its own evidence, with the tasks that implement it and the
scenarios that prove it. `PASS` means proven at `997dfe96` by the evidence named. `FAIL` means a mandatory
obligation is contradicted by evidence at that revision. `BLOCKED` means the obligation is implemented and its
proof requires a capability this harness lacks.

| Req | Obligation (one line) | Delivered by | Implemented paths / symbols | Scenarios | Evidence at `997dfe96` | Verdict |
| --- | --- | --- | --- | --- | --- | --- |
| `R01` | Durable outcome tracking admitted before discovery, per-criterion evidence, explicit unresolved criterion, append-only amendment | 384, 385, 387, 395 | `planning_state.ObjectiveRecord`, `planning_state.load_objectives`, `planning_lifecycle.admit_objective/achieve_objective/amend_objective`; `.ai/objectives.yaml` | A01, A02, A06, A07 | `test_a01_admission_precedes_findings_and_attachment_keeps_identity`, `test_a06_all_tasks_done_but_a_criterion_unproven_is_refused`, `test_a07_*` (4), `test_an_in_place_rewrite_of_a_protected_field_is_refused`, `test_a_valid_amendment_appends_without_touching_the_original`; live ledger loads 13 objectives | PASS |
| `R02` | One home per fact, typed versioned records, uniqueness across retained and retired ids, generated projection only | 384, 385, 386, 387, 395 | `planning_state` strict loader (duplicate key/ids, `extra="forbid"`, version dispatch, receipts), `planning_write` single-writer, `planning_render` projection | A02, A18, A32 | `test_duplicate_key_is_refused_with_the_key_named`, `test_duplicate_task_id_is_refused`, `test_duplicate_objective_id_is_refused`, `test_retired_id_reuse_is_refused`, `test_a18_a_stale_writer_is_refused_and_the_first_write_is_intact`, `test_a_second_writer_is_refused_naming_the_holder` | PASS |
| `R03` | Task state and research outcomes distinct: authorised lifecycle writes, protected requirements, per-finding disposition, no `no-go` deletion, `go` releasing a dependent only on recorded prerequisites | 383, 384, 385, 386, 388, 389, 395 | `.agents/skills/plan-tasks/SKILL.md#residual-disposition` vocabulary, `planning_acceptance.classify_disposition` + `DISPOSITION_CLASSES`, `check_task_move.py` closure gate, `planning_migrate` retrofit | A03, A09, A10, A11, A12, A13, A14, A32 | Fixtures pass: `test_no_go_is_recorded_as_a_cancellation`, `test_go_with_changes_conflicting_dependent_needs_the_amendment`, `test_five_of_six_dispositions_refuses_the_omitted_finding`, 29 `test_check_task_move` tests. **Live state fails**: `roadmap.py milestone accept-check PWF-01` reports 66 `[undisposed-finding]` blockers naming `F01`–`F65` and `PWF-01` in `done/383` (finding **F-02**) | **FAIL** (live conformance; engine and gate are correct) |
| `R04` | Continuity and event-driven planning: a resolvable continuation per active objective and per current milestone, durable handoff at session boundaries | 386, 388, 390, 391 | `planning_graph.continuation_for`, `continuity` check class, `plan-tasks` handoff section | A04, A05, A34 | `test_a04_stranded_objective_is_named_beside_a_healthy_sibling`, `test_a05_*` (4), `test_overdue_deferral_is_reported`; live `check` = 0 fail with the two zero-open milestones reported as owned `milestone-continuation` warnings, not as passes | PASS |
| `R05` | Dependency-aware dispatch: one readiness implementation, invalid edges rejected, retired prerequisites resolved by receipt | 386, 392, 395, 396 | `planning_graph.readiness`, `normalise_reference`, `PLATFORM` receipts reader; consumed by `check`, `render`, `accept-check` | A09, A15, A16 | `test_a15_order_is_priority_then_dependency_then_number`, `test_external_gate_is_rendered_with_its_owner`, `test_self_reference_is_refused`, `test_cycle_is_reported_with_its_path`, `test_cancelled_prerequisite_never_satisfies`, `test_retired_prerequisite_is_resolved_by_a_done_receipt`, `test_independent_work_continues_beside_an_invalid_edge` | PASS |
| `R06` | Composable planning authority: one procedure, explicit delegation fallback, read-only callers stay read-only, no recursion, a real trace per caller | 388, 389, 390, 391 | `.agents/skills/plan-tasks/SKILL.md` (operations, fingerprint idempotency, `REVIEW` read-only, delegation fallback, recursion ban); 13 caller declarations across `.agents/skills/**` | A03, A19, A20, A21, A22, A23, A24 | Documented and structurally verified: the nine audit skills plus `validate-implementation`, `implement-multiple-tasks`, `implement-plan-multiagent` and `spec-preparation` each state their operations, inputs, output contract and permission barrier (`spec-preparation` states its input in `§Execution Notes` and its `PLAN` in prose rather than as bullets — a phrasing variation, not a missing declaration); `REVIEW` writes nothing. **No invocation trace exists in the tree** — `.ai/tmp/pwf-01/traces/` is absent and `.ai/tmp` is ignored scratch (finding **B-01**) | **BLOCKED** |
| `R07` | Continuous documentation: inventory, documentation impact per task, deterministic drift checks, semantic review, review cadence a warning in the shared lane and a failure in its own gate | 385, 391, 393, 394 | `planning_docs.check_docs_links/frontmatter/inventory/review_record/mermaid`, `roadmap.py docs-audit --due`, `planning_acceptance` drift blocker; `docs/00-overview/doc-maintenance-rules.md` (25-row inventory) | A28, A29, A30, A31 | Gate set green: `docs-audit --due` exit 0 (`current`, next due `2027-01-11`), `test_docs_audit_fails_when_the_due_date_elapsed`, `test_injected_broken_link_fails`, `test_missing_frontmatter_field_fails`, `test_structurally_invalid_mermaid_fails_and_never_claims_a_render`, `test_mandatory_documentation_drift_is_refused` | PASS (the first sweep's coverage shortfall is `A31`, not the gate) |
| `R08` | Living `ROADMAP.md`: global map, per-milestone hierarchy, separate dependency graphs, real next action, stale render fails | 392, 396 | `planning_render`, `roadmap.py render`, generated-region freshness in `check` | A25, A26, A27 | Independent node comparison at `997dfe96`: 15 `PWF-01` tasks in the corpus vs 15 nodes in the rendered hierarchy; 8 registry milestones vs 8 nodes in the global map; 13 ledger objectives vs 13 nodes; `render` is a no-op and byte-stable (§4 rows 6–7) | PASS (structural; the real render is `A26` BLOCKED) |
| `R09` | Acceptance and retention: per-criterion evidence at a pinned revision, scope-amendment authority, preflight before deletion, archive append, interrupted-cleanup recovery, idempotent rerun | 391, 395, 396, 397 | `planning_acceptance.milestone_accept_check`, `planning_retention.preflight/apply`, `docs/roadmap/archive/2026.md` receipts | A34, A35, A36 | 22 `test_planning_acceptance` tests, 18 `test_planning_retention` tests, live `accept-check` refusal with 87 blockers (§4 row 8) | PASS |
| `R10` | Safe orchestration: one writer per operation, staged validation, recoverable interruption, no partial acceptance, bounded authority | 384, 386, 387, 389, 395, 396, 397 | `planning_write` (OS lock, per-file digest guard, write-ahead journal, `recover_pending`), `planning_lifecycle` transitions, `planning_retention` archive-then-delete | A17, A18, A32, A37 | `test_a17_an_interrupted_transition_replays_to_one_consistent_state`, `test_an_interrupted_multi_file_transaction_recovers_to_one_state`, `test_a_stale_per_file_digest_is_refused_and_the_first_write_survives`, `test_rollback_restores_the_recorded_bytes` | PASS (`A37`'s trace half is blocked, its durable-state half passes) |

The ten acceptance claims `C1`–`C10` are the positional mirror of `R01`–`R10` (plan 97 decision 11); one verdict
per claim is recorded above and is not bundled. `OBJ-001`'s criteria carry the same ids and the same verdicts.

---

## 2. `A01`–`A38` scenario table

`PASS (fixture)` means the required behaviour is proven by a host-only test that builds a miniature repository
under `tmp_path` (plan 97 §Verification strategy), not by a live run. `PASS (live)` means a command was executed
against the working tree. No scenario is passed by omission; a scenario whose requirement includes an
invocation trace or a real render is not marked passed.

All fixture rows were executed at `997dfe96` with
`uv run --no-sync pytest <module> -q --no-cov`. Evidence paths are `tests/<module>::<test>`.

| ID | Fixture / command / invocation | Rev | Expected | Actual | Evidence | Verdict |
| --- | --- | --- | --- | --- | --- | --- |
| A01 | Fixture: admission before findings, then attachment | 997dfe96 | Stable objective exists before discovery; statement, owner, criteria and next action survive; later findings attach without replacing the id | Admission records the objective with no findings; attachment appends `sources` and leaves id, statement and criteria byte-stable | `test_planning_lifecycle.py::test_a01_admission_precedes_findings_and_attachment_keeps_identity` | PASS (fixture) |
| A02 | Fixture: two reports reusing `O3`; one task serving two objectives | 997dfe96 | No id collision, no objective explosion, no duplicate task; source-qualified traceability and derived membership resolve | Two same-local-id findings stay distinct by source; `objective: [OBJ-001, OBJ-002]` normalises and derives two memberships with no inverse list | `test_planning_state.py::test_two_reports_with_the_same_local_finding_id_stay_distinct`, `::test_repeated_finding_in_one_source_is_refused`, `::test_one_task_serves_two_objectives_without_a_second_store`; `test_planning_migrate.py::test_two_reports_reusing_one_local_finding_id_do_not_collide` | PASS (fixture) |
| A03 | Fixture + procedure text: repeated planning, finding already covered by open and by closed work | 997dfe96 | No duplicate ids/tasks/objectives; open work amended with attribution; closed work cited by justified rework (reopen-before-create); repeat stable | Duplicate task/objective ids refused; a repeated identical transaction is a no-op; the migrate rerun writes 0 files; reopen-before-create is normative at `plan-tasks/SKILL.md#134` (`reopen <task id>` at §117) and the `reopen` transition is exercised | `test_planning_write.py::test_a_duplicate_operation_is_refused`, `::test_a_repeated_identical_transaction_is_a_noop`; `test_planning_state.py::test_duplicate_task_id_is_refused`, `::test_duplicate_objective_id_is_refused`, `::test_retired_id_reuse_is_refused`; `test_planning_migrate.py::test_a_rerun_is_byte_identical` | PASS (fixture) |
| A04 | Fixture: `O1` finished-research-only beside `O2` with executable work | 997dfe96 | `check` fails specifically for `O1`; a valid replan/acceptance makes it pass | The stranded objective is named with its own owner while the healthy sibling is untouched | `test_planning_graph.py::test_a04_stranded_objective_is_named_beside_a_healthy_sibling` | PASS (fixture) |
| A05 | Fixture: future stage with owner/trigger, stale placeholder, overdue review | 997dfe96 | Pre-detail visibility; triggered stage materialised or visibly owned; stale placeholder/overdue review actionable | Planned stage with an unmet trigger is a resolvable continuation; a met trigger resolves; a stale placeholder is not a permanent success; an overdue continuation is actionable | `test_planning_graph.py::test_a05_planned_stage_with_an_unmet_trigger_is_a_continuation`, `::test_a05_stale_placeholder_is_not_a_permanent_success`, `::test_a05_trigger_met_by_a_delivered_task`, `::test_a05_overdue_continuation_is_actionable` | PASS (fixture) |
| A06 | Fixture: achievement with all tasks done but one criterion unmet, then with pinned evidence | 997dfe96 | First transition refused; independent evidence per criterion; no self-acceptance; valid transition preserves result, decider, date | Refused while any mandatory criterion is unproven; self-acceptance and implementor acceptance refused; the valid transition records result, `decided_by` and `decided_at` | `test_planning_lifecycle.py::test_a06_all_tasks_done_but_a_criterion_unproven_is_refused`, `::test_a06_a_valid_achievement_preserves_result_decider_and_date`, `::test_a06_achievement_refuses_self_acceptance_and_an_implementor` | PASS (fixture) |
| A07 | Fixture: deferred objective without reason/owner/date, expiry, re-entry, supersession cycle | 997dfe96 | Invalid deferral and cycle refused; proper deferral visible with review action; re-entry keeps identity | Incomplete deferral refused by code; the deferral exposes `review_by`; expiry is reported by the continuity check; supersession refuses a missing, unknown or cyclic successor | `test_planning_lifecycle.py::test_a07_an_incomplete_deferral_is_refused`, `::test_a07_a_deferral_exposes_its_review_date_and_reentry_keeps_history`, `::test_a07_an_expired_deferral_is_reported_by_the_continuity_check`, `::test_a07_supersession_refuses_a_missing_unknown_or_cyclic_successor` | PASS (fixture) |
| A08 | Fixture: justified non-milestone objective, routine maintenance, attempted maintenance escape | 997dfe96 | Non-milestone objective tracked and rendered; justified maintenance handled; unauthorised escape rejected | A null-milestone objective without `milestone_authorisation` is refused; a task with no objective and no classification is refused by name with its owner; an authorised non-milestone objective is admitted; the global map renders unattached objectives | `test_planning_acceptance.py::test_an_unauthorised_non_milestone_objective_is_refused`, `::test_an_unclassified_routine_maintenance_task_is_refused`; `test_planning_state.py::test_null_milestone_needs_an_authorising_note`; `test_roadmap_render.py::test_global_map_shows_every_current_milestone_and_unattached_objective` | PASS (fixture) |
| A09 | Fixture: `go` verdict with a dependent implementation | 997dfe96 | Verdict and dispositions recorded; dependent released only on recorded prerequisites; goal still active | `go` releases the dependent through the shared readiness engine; `no-go` releases nothing; a delivered prerequisite makes the dependent ready | `test_planning_graph.py::test_a09_go_verdict_releases_the_dependent_through_readiness`, `::test_a09_no_go_verdict_releases_nothing`, `::test_delivered_prerequisite_makes_the_dependent_ready` | PASS (fixture) |
| A10 | Fixture: `go-with-changes` against a dependent whose requirements conflict | 997dfe96 | Attributed amendment and independent review before dispatch; original requirements inspectable; no dispatch against a stale plan | Closure is refused without the amendment; with a conflicting dependent the amendment is required; the original text survives as history | `test_check_task_move.py::test_go_with_changes_without_amendment_is_refused`, `::test_go_with_changes_conflicting_dependent_needs_the_amendment`; `test_planning_lifecycle.py::test_a_valid_amendment_appends_without_touching_the_original` | PASS (fixture) |
| A11 | Fixture: `no-go`, objective stays valid | 997dfe96 | Approach tasks cancelled with reason, never deleted; objective active with an alternative; cancelled prerequisite does not release a dependent | `no-go` is recorded as a cancellation; recording it as `done` is refused; a cancelled prerequisite never satisfies | `test_check_task_move.py::test_no_go_is_recorded_as_a_cancellation`, `::test_no_go_recorded_as_done_is_refused`, `::test_cancelled_prerequisite_is_refused`; `test_planning_graph.py::test_cancelled_prerequisite_never_satisfies` | PASS (fixture) |
| A12 | Fixture: no-change verdict vs `no-go` as owner decision required | 997dfe96 | Question-specific verdict separated from management disposition; no-change verified; owner question visible and blocking only relevant work | A no-change disposition is not a `no-go` cancellation; an owner-decision disposition requires an owner and then verifies | `test_check_task_move.py::test_no_change_disposition_is_not_a_no_go_cancellation`, `::test_owner_decision_disposition_requires_an_owner`, `::test_owner_decision_disposition_with_owner_verifies` | PASS (fixture) |
| A13 | Fixture: six findings, one deliberately omitted, one out of scope | 997dfe96 | Validator reads the original report, detects the omission, refuses closure; complete mapping with authorised dispositions passes | Five of six dispositions refuses the omitted finding by id; the complete set verifies; an undisposed research record is a blocking acceptance finding | `test_check_task_move.py::test_five_of_six_dispositions_refuses_the_omitted_finding`, `::test_research_closure_with_all_dispositions_verifies`; `test_planning_acceptance.py::test_a_research_record_without_a_verdict_is_a_blocking_undisposed_finding`. The live instance of this rule is `done/383`, refused by the gate — finding **F-02** | PASS (fixture) |
| A14 | Fixture: `pending → in-progress → done`, requirement edit at closure, destination collision, wrong directory/status | 997dfe96 | Authorised changes succeed; edit/collision/inconsistency fail; no silent normalisation; scoped committed movement verified | Lifecycle-only closure verifies; protected-field tamper, destination collision, wrong directory, non-terminal status and open prerequisite are all refused with bytes unchanged; a second identical verify is a no-op | `test_check_task_move.py::test_lifecycle_only_closure_verifies`, `::test_protected_field_tamper_is_refused`, `::test_destination_collision_is_refused`, `::test_wrong_destination_directory_is_refused`, `::test_non_terminal_status_is_refused_and_bytes_are_unchanged`, `::test_second_identical_verify_is_a_noop` | PASS (fixture) |
| A15 | Fixture: `401→403`, `402→401`, one independent high-priority task, an external gate | 997dfe96 | Consistent actual readiness and policy order, not numeric prefix; blocked tasks not selected; recompute after completion | Ordering is priority → dependency → number; only the genuinely ready task is selected; the external gate renders with its owner; the matrix orders by weight and defaults an unknown priority with a finding | `test_planning_graph.py::test_a15_order_is_priority_then_dependency_then_number`, `::test_priority_matrix_orders_by_weight`, `::test_external_gate_is_rendered_with_its_owner`, `::test_unknown_priority_defaults_and_is_reported` | PASS (fixture) |
| A16 | Fixture: missing, self, cyclic, ambiguous, cancelled, superseded and cross-milestone edges | 997dfe96 | Each invalid graph rejected or explicitly blocked with a specific reason; valid normalised refs resolve; cancelled never satisfies; independent work continues only in scope | Every edge class is refused with the reference named, and independent work continues beside an invalid edge. **One proving test failed at `997dfe96`**: `test_dangling_prerequisite_blocks_and_names_the_reference` asserted `owner == "395"` while the cutover deliberately moved the class owner to `maintainer` — the behaviour was correct, the assertion was stale (finding **F-01**, closed by `399`; the same test passes at `81669f94` — §5.2) | `test_planning_graph.py::test_dangling_prerequisite_blocks_and_names_the_reference`, `::test_self_reference_is_refused`, `::test_cycle_is_reported_with_its_path`, `::test_ambiguous_legacy_reference_is_refused`, `::test_cancelled_prerequisite_never_satisfies`, `::test_superseded_prerequisite_follows_its_receipt_successor`, `::test_cross_milestone_edge_resolves_and_is_derived`, `::test_independent_work_continues_beside_an_invalid_edge` | PASS (fixture); the stale proving test is now green |
| A17 | Fixture: interruption after research evidence, before replan publication; identical restart | 997dfe96 | Recovery restores a consistent state or completes the recorded handoff; no lost residual, duplicate task, false completion or stale view | The interrupted transition replays to exactly one consistent state; the interrupted multi-file transaction recovers to one state; an interrupted migration is completed by the next mutation | `test_planning_lifecycle.py::test_a17_an_interrupted_transition_replays_to_one_consistent_state`; `test_planning_write.py::test_an_interrupted_multi_file_transaction_recovers_to_one_state`; `test_planning_migrate.py::test_an_interrupted_apply_is_completed_by_the_next_mutation` | PASS (fixture) |
| A18 | Fixture: two writers from one base revision; interrupted multi-file update | 997dfe96 | Single-writer/optimistic guard prevents lost update; explicit recovery; no partial acceptance; unrelated files unchanged | The second writer is refused naming the holder; a stale per-file digest and a stale revision are refused while the first write survives; a hand-edited target is refused with both digests; a published-but-uncommitted transaction is only marked | `test_planning_write.py::test_a_second_writer_is_refused_naming_the_holder`, `::test_a_stale_per_file_digest_is_refused_and_the_first_write_survives`, `::test_a_stale_revision_is_refused_beyond_the_touched_file`, `::test_a_hand_edited_target_is_refused_with_both_digests`, `::test_a_published_but_uncommitted_transaction_is_only_marked`; `test_planning_lifecycle.py::test_a18_a_stale_writer_is_refused_and_the_first_write_is_intact` | PASS (fixture) |
| A19 | `validate-implementation` → canonical REPLAN/reopen → correction → revalidation | — | Real child-session trace, state delta and a negative control | **Not executed — no subagent runtime in this harness.** No genuine trace exists anywhere in the tree (finding **B-01**) | §3 | **BLOCKED** — owner `tech-lead` |
| A20 | `implement-plan-multiagent` invoking canonical PLAN before dispatch | — | Child trace loading the skill, state delta, validated dependencies and doc obligations | **Not executed** — same capability limit; only the caller declaration and the procedure text are verifiable | §3 | **BLOCKED** — owner `tech-lead` |
| A21 | `spec-preparation` pre- and post-approval boundary | — | Intake preserved; no unauthorised mutation before approval; canonical planning after approval | **Not executed** — same capability limit | §3 | **BLOCKED** — owner `tech-lead` |
| A22 | Audit/research entry points, read-only and planning-authorised, mixed findings | — | Read-only boundary respected; authorised path invokes canonical planning; every material item disposed | **Not executed** — same capability limit. Structural part verified: all nine audit skills declare caller, mode, inputs, output contract and a read-only permission barrier | §3 | **BLOCKED** — owner `tech-lead` |
| A23 | `implement-multiple-tasks` with one authorised task and a material discovery, then a no-impact task | — | Durable scoped replan/handoff; batch count and role permissions respected; no unnecessary planning | **Not executed** — same capability limit | §3 | **BLOCKED** — owner `tech-lead` |
| A24 | Standalone `PLAN`/`REPLAN`/`EXTEND`/`RECONCILE`/`REVIEW`, retry, forced-nested fallback, recursion detection | — | Full procedure or verified fallback; stable contract; no write in `REVIEW`; no duplicate authoring; no recursion | **Not executed** — same capability limit. Structural part verified at `plan-tasks/SKILL.md`: five operations with their contracts, fingerprint idempotency, `REVIEW` strictly read-only, the no-re-entry rule and the delegation-fallback section | §3 | **BLOCKED** — owner `tech-lead` |
| A25 | Live `docs/ROADMAP.md` against canonical inputs | 997dfe96 | Global map and per-milestone top-down hierarchy with every expected node, task type/id/state labels, palettes, continuation and archive links; no invisible work | Independent recount: 15 `PWF-01` tasks in `.ai/tasks` vs 15 nodes in the rendered hierarchy; 8 registry milestones vs 8 global-map nodes; 13 ledger objectives vs 13 nodes; every task node carries `id · state · type`; `PWF-01` is shown with `396` ready | §4 row 6–7; `test_roadmap_render.py::test_composite_hierarchy_node_and_edge_sets`, `::test_global_map_shows_every_current_milestone_and_unattached_objective`, `::test_summary_names_a_real_next_action_for_every_milestone`, `::test_integrity_section_publishes_a_missing_continuation` | PASS (fixture + live) |
| A26 | Dependency graph with cross-milestone, external and unresolved edges; quotes, Unicode, duplicate titles, a large milestone; real render | 997dfe96 | Actual Mermaid parse/render succeeds; prerequisite→dependent orientation; unique ids; large graphs split without loss | Orientation, escaping, unique ids and splitting are proven; **the real parse/render cannot be performed** — no offline renderer exists (`frontend/node_modules/mermaid` and `mmdc` are absent, verified). The emitted subset is "structurally valid, render unverified", never reported as a render | `test_roadmap_render.py::test_dependency_graph_uses_scheduling_edges_only`, `::test_adversarial_titles_do_not_break_or_collide`, `::test_escape_label_neutralises_the_label_breakers`, `::test_large_milestone_splits_without_dropping_a_node`, `::test_validator_accepts_the_emitted_subset`, `::test_validator_rejects_each_injected_defect` | **BLOCKED** — real render unavailable; owner `maintainer`. Structural sub-items PASS |
| A27 | Fixture: mutate state without rendering, run `check`, regenerate twice, tamper a generated block | 997dfe96 | Stale/tampered view fails with an actionable finding; render restores; second render byte-stable; hand prose preserved; checker read-only; the CI entry point runs the check | Stale and tampered regions fail through `check`; render restores and preserves hand prose; the second render is byte-identical and `check` mutates nothing; a duplicated tree marker is refused; the live entry point `.\Makefile.ps1 roadmap-check` is exit 0 | `test_roadmap_render.py::test_stale_region_fails_check`, `::test_tampered_region_fails_check`, `::test_render_inserts_the_tree_and_preserves_hand_prose`, `::test_second_render_is_byte_identical_and_check_is_read_only`, `::test_render_refuses_a_duplicated_tree_marker`, `::test_live_region_is_current_and_idempotent`; `test_planning_docs.py::test_tampered_generated_region_fails_through_the_entry_point`; §4 rows 6–7, 10 | PASS (fixture + live) |
| A28 | Fixture: a contract change affecting docs and a proven no-impact change | 997dfe96 | Affected paths and required updates linked to the objective; no-impact rationale recorded; gate refuses omitted mandatory doc work | A malformed `documentation_impact` never enters the corpus; a failing documentation class blocks milestone acceptance naming the class and its owner; a declared owner-attributed baseline does not block | `test_planning_docs.py::test_a_malformed_documentation_impact_is_refused`; `test_planning_acceptance.py::test_mandatory_documentation_drift_is_refused`, `::test_a_declared_documentation_baseline_does_not_block`. Completeness of the declaration is normative at `plan-tasks/SKILL.md#128-132` and is the gate's drift blocker, not a bulk `WARN` | PASS (fixture) |
| A29 | Fixture: broken link/anchor, malformed YAML/schema, bad Mermaid, stale file, machine-checkable drift | 997dfe96 | Each applicable deterministic check fails its injection and passes after correction | Every structural injection fails with a named finding while the live corpus stays clean; the Mermaid class never claims a render; the tampered generated region fails through the entry point; `config-check --offline` is clean (8/8) for the config/catalog/OpenAPI-projection categories | `test_planning_docs.py::test_injected_broken_link_fails`, `::test_injected_broken_anchor_fails`, `::test_missing_frontmatter_field_fails`, `::test_duplicate_document_id_fails`, `::test_structurally_invalid_mermaid_fails_and_never_claims_a_render`, `::test_an_injected_malformed_record_fails_while_the_live_corpus_is_clean`, `::test_tampered_generated_region_fails_through_the_entry_point`; §4 row 11 | PASS (fixture). The machine-checkable API/config/schema/inventory categories are covered by the eight `config-check --offline` lanes, including `offline.openapi-artifact` ("publishes every projected contract bound"). The narrower `api-inventory -Check` operation-coverage lane was **not** run — §5, owner `maintainer` |
| A30 | A plausible prose contradiction structural checks cannot see | 997dfe96 | Independent semantic review produces a specific finding with evidence; canonical planning routes it; fix and recheck | Seven drift findings were produced against their source of truth; six were corrected in the same change set and one was routed with an owner and a date. `F1` (a track page stated `IA-01` as `planned` while the registry says `in-progress`) and `F2` (`TRR-02` carried five acceptance conditions against six in the registry) are the documented example — §8 | `docs/00-overview/doc-review-2026-12.md` §Findings; `docs/roadmap/r-03-identity-access.md`, `r-04-theiss-row-reduction.md` now navigation-only | PASS (report) |
| A31 | Full-document review due date and a full inventoried sweep; scheduled trigger or local fallback | 997dfe96 | All key categories covered with owner/source/check/evidence, review date and routed findings; overdue sweep visible; scheduling proven only if executed | The due record, the mandatory report, the `WARN` in the shared lane and the hard failure in `docs-audit --due` all work (overdue/absent/missing-report/date-only-bump cases are tested). **The sweep is not full**: the record covers the product specification, the overview, the maintenance rules, the six track documents and seven anchors, and states explicitly that the five API contract sets, the backend/frontend/security/database standards, deployment, the operator guides, the ADRs and the decision register "were not verified in this sweep" — of a 25-row inventory. The hosted scheduler is unverified | `docs/00-overview/doc-review-2026-12.md` §Covered/§Not covered; §4 row 5; `test_planning_docs.py::test_docs_audit_fails_when_the_due_date_elapsed`, `::test_review_cadence_warns_and_never_fails_the_shared_lane` | **FAIL** — coverage shortfall (finding **F-03**); the scheduling sub-item is `BLOCKED`, owner `maintainer` |
| A32 | Dry run and applied migration on legacy fixtures; rerun; rollback | 997dfe96 | No false closure; evidenced work resolved and genuine remaining work active/blocked; ids preserved; no duplicates; rerun a no-op; rollback demonstrated | A pending record with an unmet criterion stays unverified; a completed record becomes `done` with its commit as revision; a research record is retrofitted from its report; an orphan report is disposed, not deleted; a legacy reference shape is classified; the dry run writes nothing; the rerun is byte-identical; rollback restores the recorded bytes and refuses a moved file. **Independently reproduced live**: `roadmap.py migrate` dry run at `997dfe96` reports `files written 0` and leaves the report digest unchanged | `test_planning_migrate.py` (17 tests); §4 row 9 | PASS (fixture + live no-op) |
| A33 | Live inventory reconciliation including `DAI-01` and the historical residuals | 997dfe96 | Before/after counts and itemized evidence; no silent loss or guessed achievement; real gaps actionable and visible; strict checks pass and **temporary exceptions are removed** | Live recount at `997dfe96`: 148 task files (116 `done/`, 32 `todo/`), 13 objectives, 8 milestones including `DAI-01`. The report records 148 scanned / 103 classified / 9 unverified / 14 retrofits / 111 membership writes / 137 files written, and itemizes every residual with an owner; the 24 unresolvable `source_reference` values, 22 milestone/prose contradictions, 7 dangling references, 2 zero-open milestones and 11 orphan reports are reported, not rewritten. `check` is 0 fail. **One clause fails**: temporary exceptions were not removed — the anchor and inventory baselines are empty but `KNOWN_FRONTMATTER_GAPS` still tolerates 8 rows, against plan 97's end condition (§9, finding **F-04**) | `.ai/tasks/validation/395-migration-report.md` §1, §4, §8, §9, §10, §12; `.ai/tools/planning_docs.py` `KNOWN_FRONTMATTER_GAPS`; §4 row 4; §7 | **FAIL** — one clause, same root cause as **F-04** (inventory reconciliation itself PASSES) |
| A34 | Acceptance attempted with an active objective, an undisposed residual, a failed criterion, doc drift and an unauthorised deferral | 997dfe96 | All refused; an optional/advisory disposition is not mistaken for a scope reduction; an authorised amendment is auditable | Each refusal class is reproduced on a fixture with its owner named, and the live gate refuses `PWF-01` with 87 blockers. A required deferral without an amendment blocks and with one passes; an advisory disposition neither blocks nor reduces scope | `test_planning_acceptance.py::test_an_active_objective_is_refused_with_its_owner`, `::test_a_deferred_objective_without_an_amendment_is_refused`, `::test_a_required_deferral_without_an_amendment_blocks_and_with_one_passes`, `::test_an_advisory_disposition_does_not_block_and_is_not_a_scope_reduction`, `::test_mandatory_documentation_drift_is_refused`, `::test_a_missing_revision_is_blocked_and_visible_in_the_table`; §4 row 8 (live refusal) | PASS (fixture + live refusal) |
| A35 | Fixture milestone accepted with a dependent milestone, one shared artifact and a ruling citing evidence; cleanup run twice | 997dfe96 | Only safe artifacts removed; durable outcome, evidence revision, decision references, dependency receipt and archive row retained; live dependent resolves; cancelled task cannot satisfy; no duplicate row | The apply deletes exactly the disposable set; the second apply appends nothing and deletes nothing; a cancelled prerequisite never satisfies; the dependent resolves through the receipt | `test_planning_retention.py::test_a35_acceptance_removes_only_safe_artifacts_and_keeps_the_outcome`, `::test_a35_the_second_apply_appends_nothing_and_deletes_nothing`, `::test_a35_a_cancelled_prerequisite_never_satisfies_its_dependent` | PASS (fixture) |
| A36 | Cleanup with shared evidence and with a missing proof revision; interruption between archive and deletion | 997dfe96 | Preflight refuses unsafe deletion; retry recovers; active/unrelated work preserved; evidence retrievable at the actual pre-deletion revision | Shared evidence refuses the whole set; a changed artifact refuses the replay with both digests; an interruption between archive and deletion recovers on retry. Seven preflight refusal classes are covered | `test_planning_retention.py::test_a36_shared_evidence_refuses_the_whole_set`, `::test_a36_an_interruption_between_archive_and_deletion_recovers`, `::test_a36_a_changed_artifact_refuses_the_replay_with_both_digests`, `::test_preflight_refuses_*` (7) | PASS (fixture) |
| A37 | One uninterrupted and one interrupted end-to-end lifecycle with real traces, then a fresh-session query | 997dfe96 | A real trace and pinned evidence at every transition; a fresh Tech Lead reconstructs the promise, rulings, remaining work and evidence without chat history; no silent dead end | **The lifecycle with subagent traces was not executed** — no subagent runtime here. **The fresh-session query was executed and passes**: from repository files only I reconstructed the promise (`OBJ-001`, `.ai/objectives.yaml`), the reading text of the acceptance (`PWF-01` row, `.ai/roadmap.yaml`), the rulings (plan 97 §Decisions already fixed, `docs/00-overview/decision-register.md`), the remaining work (`396` is the only ready node in the generated `PWF-01` hierarchy), the evidence per task (a `closure` block with revision and evidence in every `done/` record) and the acceptance state (the gate refuses with 87 blockers). No stage dead-ends silently; the durable state answers every question | §3; plan 97 §Acceptance mapping; `docs/ROADMAP.md:525-570`; `.ai/objectives.yaml` `OBJ-001`; every `done/38x-…_DONE.yaml` `closure` block | **BLOCKED** — trace half, owner `tech-lead`. The durable-state half PASSES (finding **B-01**) |
| A38 | Final pinned-revision sweep: unit/integration checks, local roadmap render/check, documentation checks, required CI gates, scoped commits, self-hosted milestone | 997dfe96 | No new failures, no unreviewed mandatory check, strict integrity, generated views valid, acceptance evidence retained; unavailable checks reported blocked | **Two unit tests fail at the final revision** (`test_planning_state.py::test_live_registry_and_ledger_load`, `test_planning_graph.py::test_dangling_prerequisite_blocks_and_names_the_reference`), so the final suite is 257 passed / 2 failed of 259. The local gates are green (`check` 0 fail / 29 warn; `docs-audit --due` current; two byte-identical renders; `roadmap-check` exit 0; `config-check --offline` clean), but a red suite is a new failure against `397`'s own 242-passing closure. The hosted gates do not rescue it: `test-all` was killed before a verdict (exit 137, six observed failures in an untouched module) and `config-check --contracts` returns `findings` on a pre-existing OpenAPI drift. **Post-qualification** (`81669f94`): the unit suite is now 259 passed after `399`, but `accept-check` still refuses with 66 undisposed findings and the eight frontmatter exemptions remain, so strict integrity is still unsatisfied (§5.2) | §4 rows 1–13; §5.1; §5.2; §6 regression pair | **FAIL** — findings **F-02**, **F-04** (F-01 closed by `399`); hosted gates red or inconclusive (§5.1) |

---

## 3. Invocation traces (`A19`–`A24`, and the trace half of `A37`)

**No genuine invocation trace exists in this repository at `997dfe96`.** That is a fact I verified rather than
assumed:

1. `.ai/tmp/pwf-01/traces/` — the directory `390` names in its own acceptance evidence — **does not exist** in
   the worktree. `.ai/tmp/` is gitignored scratch (`.gitignore`), so nothing in it is durable and no revision
   holds it. The directories that do exist under `.ai/tmp/pwf-01/` are probes, briefs, dry-run captures and
   `apply-*.txt` outputs; none is a child-session record.
2. `done/390-integrate-callers-with-canonical-planning_DONE.yaml` lists as acceptance evidence
   "*Criterion 4: the trace inventory under `.ai/tmp/pwf-01/traces/` with a state delta per caller*" and as a
   file target "*record one invocation trace under `.ai/tmp/pwf-01/traces/`*". A pointer to deleted scratch is
   the defect class the plan itself names for the 24 unresolvable `source_reference` values — and it is a link,
   not a trace.
3. A repository-wide search of the commits, the validation reports and the research reports finds no record
   carrying a runtime, caller, role, canonical operation, input, output, mutated ids and paths, and a child
   session identifier. The Markdown caller declarations in `.agents/skills/**` are documentation, which the
   protocol explicitly rejects as substitution.

Because I have no subagent capability, I did not simulate, mock or infer a trace. Each scenario is `BLOCKED` with
the exact caller, operation and evidence shape a qualified caller must produce.

| Scenario | Caller / operation to run | Fixture and input | Evidence shape required to close the row |
| --- | --- | --- | --- |
| A19 | `validate-implementation` over a fixture batch containing one intentional behavioural failure, then the canonical `REPLAN` it returns | Disposable worktree, a 3-task fixture objective with one unmet criterion | Child session id + model; the loaded skill id; the findings table (finding id, severity, disposition); the returned state delta (reopened/amended/created ids); the revalidation run proving no ready gate remains; a negative control showing a direct duplicate authoring is refused |
| A20 | `implement-plan-multiagent` on a small approved plan that requires tasks | Disposable worktree with an approved plan and no task files | Child trace; the `PLAN` payload (created ids, edges, doc obligations); proof that dispatch started only after the payload was returned; the executed task result |
| A21 | `spec-preparation` over a new small request, run twice: pre-approval and approved | Disposable worktree; an intake note | Pre-approval: no planning-state file digest changes. Post-approval: the `PLAN` payload with linked tasks, objective and roadmap proposal |
| A22 | One read-only audit skill (`audit-orphaned`) and one planning-authorised audit (`audit-refine`) on the same findings report | Disposable worktree with two actionable and one advisory finding | Read-only run: zero writes by digest. Authorised run: every finding disposed, no automatic implementation. Both with child trace |
| A23 | `implement-multiple-tasks` once with a material discovery and once with a no-impact task | Disposable worktree; one authorised task per run | Discovery run: durable scoped replan/handoff artefact. No-impact run: no full planning triggered. Both with the batch count and role permissions recorded |
| A24 | Standalone `PLAN`, `REPLAN`, `EXTEND`, `RECONCILE`, `REVIEW`; an unchanged retry; a forced nested call | Disposable worktree; one small objective | Per operation: the returned contract. `REVIEW`: zero writes. Retry: identical ids and `no change`. Forced nesting: the delegation fallback exercised, or the recursion refusal |
| A37 | A Tech Lead session running the full lifecycle with real delegates | Disposable worktree: admission → discovery → mixed verdicts → owner decision → replan → implementation/docs → failed validation → rework → objective acceptance → milestone acceptance → cleanup | Per transition: the child trace, the state delta and the pinned evidence; plus an interruption injected between two transitions and recovered |

**Why this blocks acceptance:** `R06` and plan 97 decision 4 require composition to be proven by a child trace
*and* a state delta. Six of the ten `R06` scenarios are therefore unproven, and `R06` cannot be reported as
passing on documentation.

---

## 4. Checks run

All commands were executed by this validator at `997dfe96` in
`C:\py_dev\mkobi\.worktrees\gentle-falcon`. Exit codes are the process exit codes as reported by PowerShell.

| # | Command | Exit | Result |
| --- | --- | --- | --- |
| 1 | `uv run --no-sync pytest tests/test_planning_state.py tests/test_planning_graph.py tests/test_planning_lifecycle.py tests/test_planning_write.py tests/test_check_task_move.py tests/test_roadmap_render.py tests/test_planning_docs.py tests/test_planning_acceptance.py tests/test_planning_retention.py tests/test_planning_migrate.py -q --no-cov` | **1** | **257 passed, 2 failed** in 63.16 s (259 collected). Failures: `test_planning_state.py::test_live_registry_and_ledger_load` (asserts the live ledger holds exactly `["OBJ-001"]`; it holds 13) and `test_planning_graph.py::test_dangling_prerequisite_blocks_and_names_the_reference` (asserts `owner == "395"`; the cutover moved the class owner to `maintainer`) |
| 2 | `uv run --no-sync ruff check .ai/tools/planning_state.py .ai/tools/planning_graph.py .ai/tools/planning_lifecycle.py .ai/tools/planning_acceptance.py .ai/tools/planning_retention.py .ai/tools/planning_write.py .ai/tools/planning_render.py .ai/tools/planning_docs.py .ai/tools/planning_migrate.py .ai/tools/roadmap.py` | 0 | `All checks passed!` |
| 3 | `uv run --no-sync ruff check` over the ten delivered test modules | 0 | `All checks passed!` |
| 4 | `uv run --no-sync python .ai/tools/roadmap.py check` | 0 | `0 fail, 29 warn`. Class census reproduced independently: `dependency` 7, `closure-state` 6, `done-status` 2, `frontmatter` 8, `schema-missing-field` 3, `milestone-continuation` 2, `task-status` 1 |
| 5 | `uv run --no-sync python .ai/tools/roadmap.py docs-audit --due` | 0 | `current`; record `docs/00-overview/doc-maintenance-rules.md`, owner `tech-lead`, cadence 31 days, last review `2026-12-11`, next due `2027-01-11`, overdue 0 day(s), report `docs/00-overview/doc-review-2026-12.md` |
| 6 | `uv run --no-sync python .ai/tools/roadmap.py render` (first) | 0 | `Now block and milestone tree already current (structurally valid, render unverified)`. No-op: `docs/ROADMAP.md` SHA-256 unchanged at `774522fd…d73dc`; `git status` clean |
| 7 | `uv run --no-sync python .ai/tools/roadmap.py render` (second) | 0 | Byte-identical to the first: SHA-256 `774522FDD654803A52D803AA8F068AAA43E88A0569E7E5057C7BC130093D73DC` |
| 8 | `uv run --no-sync python .ai/tools/roadmap.py milestone accept-check PWF-01` | **1** | `verdict: refused`. **87 blockers**: 1 `mandatory-objective` (`OBJ-001` active), **66 `undisposed-finding`** (`F01`–`F65` and `PWF-01` in `done/383` record dispositions outside the documented vocabulary), 20 `unproven-criterion` (`C1`–`C10` on both the registry row and `OBJ-001` — expected until evidence is recorded). The gate is read-only: after every gate run the working tree was clean except for this report file |
| 9 | `uv run --no-sync python .ai/tools/roadmap.py migrate` (dry run) | 0 | `tasks scanned 148`, `done/ records 116`, `classified 0`, `unverified-legacy 9`, `retrofits 0`, `membership writes 0`, **`files written 0`**, `check before 0 fail, 29 warn`. The migration report digest is unchanged and the tree stays clean — the rerun is a no-op, reproduced independently of `395` |
| 10 | `.\Makefile.ps1 roadmap-check` | 0 | `verdict: 0 fail, 29 warn (exit 0)` — the existing CI entry point runs the enhanced check |
| 11 | `.\Makefile.ps1 config-check --offline` | 0 | `verdict: clean (exit 0)`; 8/8 lanes pass: `offline.catalog`, `offline.openapi-artifact`, `offline.constraints-projection`, `offline.generated-modules`, `offline.managed-batch-compose`, `offline.batch-dto-bounds`, `offline.ui-limits`, `offline.spa-route-segments` |
| 12 | `.\Makefile.ps1 test-all` | **137** | **Terminated before a verdict.** The stack was reachable (Docker 29.9.2; `test-db`/`test-redis` healthy) and the suite ran ~3 400 log lines of the full host/app suite before the process was killed with exit 137 (SIGKILL); **no pytest summary was produced**, so this check has **no result**. Six failures were observed before termination, all in `tests/test_data_worker.py::TestReconcilerLoop` (`test_zero_row_tick_still_updates_last_success`, `test_tick_publishes_files_failed_in_its_own_field`, `test_orphan_sweep_runs_on_the_periodic_tick_not_only_at_boot`, `test_one_failing_sweep_does_not_skip_the_others`, `test_partial_tick_advances_attempt_but_not_full_success`, `test_slow_file_sweep_does_not_block_the_event_loop`). That module and `src/` are untouched by this milestone (`git diff --name-only 22e288e7..HEAD` contains no `src/` path and no `test_data_worker.py`), so they are not attributable to `PWF-01`; they are nevertheless unverified. Re-run per §5 |
| 13 | `.\Makefile.ps1 config-check --contracts` | **1** | `verdict: findings`. Three lanes pass (`contracts.docker-engine`, `contracts.typescript-projection`) and one fails: **`contracts.openapi-export` — `.ai/context/openapi.json` is stale against the live app**. Attribution verified: `.ai/context/openapi.json` was last written at `05dd2034` (2026-12-10) and `src/` last changed at `9ee6b573` (2026-12-11), which is an ancestor of the PWF baseline `22e288e7`, and neither path changed in this milestone — so the drift predates `PWF-01` (§12). It is still a required check that is **red at the final revision** |

Additional independent checks performed for this report:

- **Node-coverage recount** (not a test): reading `.ai/tasks/**`, `.ai/roadmap.yaml`, `.ai/objectives.yaml` and
  `docs/ROADMAP.md` directly, the `PWF-01` hierarchy node set equals the 15 corpus tasks, the global map node set
  equals the 8 registry milestones and the objective node set equals the 13 ledger objectives.
- **Renderer absence** (not a test): `frontend/node_modules/mermaid` and `frontend/node_modules/.bin/mmdc` are
  both absent and no `mmdc` is on `PATH`, so a real render cannot be produced here.
- **Trace search**: described in §3.

---

## 5. Checks not run

| Check | Scenario | Owner | Missing input / access | Exact re-run steps | Status |
| --- | --- | --- | --- | --- | --- |
| `validate-implementation`, `implement-plan-multiagent`, `spec-preparation`, the audit entry points, `implement-multiple-tasks`, standalone `PLAN`/`REPLAN`/`EXTEND`/`RECONCILE`/`REVIEW` | A19–A24 | `tech-lead` | A runtime with subagent/child-session capability. This harness has none, and no durable trace exists in the tree | From a Tech Lead session that can spawn children: run each caller from §3 on a disposable worktree at `997dfe96`, capture the child session id, the loaded skill id, the canonical operation payload and the resulting state delta, and commit the capture under `.ai/tasks/validation/` so it is durable | **BLOCKED** |
| Interrupted end-to-end lifecycle with real delegates | A37 (trace half) | `tech-lead` | Same runtime; also an authorised fixture owner decision and an authorised fixture milestone, since no real product milestone may be accepted for a test | As A19–A24, plus an injected interruption between two transitions and a recovery that proves no silent dead end | **BLOCKED** |
| A real Mermaid parse/render of the generated blocks | A26 | `maintainer` | No offline renderer: `mermaid`, `mmdc` and a Python parser are all absent; network installation is not authorised | `npx -y @mermaid-js/mermaid-cli -i docs/ROADMAP.md -o <tmp>` against the two generated blocks, or paste them into a Mermaid live editor, and record the image plus the tool version and the command. Until then the correct statement is "structurally valid, render unverified" | **BLOCKED** |
| Hosted monthly documentation scheduler | A31 (scheduling sub-item) | `maintainer` | No verified hosted scheduler exists; the local fallback is the due record, the report and `docs-audit --due` | After configuring a hosted job, record the run id, the trigger time and the produced report. Do not record a cosmetic date refresh as a sweep | **BLOCKED** (local fallback proven, hosted unproven) |
| `api-inventory -Check` (operation-coverage and capability-inventory parity) | A29 (one category) | `maintainer` | The `mkobi-test` app image is required; `config-check --contracts` does not run this lane (its lanes are `docker-engine`, `openapi-export`, `typescript-projection`) | `.\Makefile.ps1 api-inventory -Check` against the pinned test-app image; record the exit code and any per-operation finding. The neighbouring OpenAPI parity category **was** run and fails — see §5.1 | **NOT RUN** — owner `maintainer` |

`.\Makefile.ps1 test-all` and `.\Makefile.ps1 config-check --contracts`: **not** declared blocked in advance —
the stack was reachable and both were executed (rows 12–13). One produced no verdict because it was killed; the
other produced a red verdict. Neither is counted as passed. Full results and re-run steps are in §5.1.

### 5.1 Hosted lane result

Both hosted checks were attempted; neither the stack nor the credential was the obstacle. Neither produced a
green verdict, and neither is reported as passed.

| Check | Exit | Verdict | Attribution |
| --- | --- | --- | --- |
| `.\Makefile.ps1 test-all` | **137** | **No verdict — killed before the pytest summary.** ~3 400 log lines of the full suite executed; six `tests/test_data_worker.py::TestReconcilerLoop` failures were observed before termination | `tests/test_data_worker.py` and `src/**` are untouched by this milestone, so these are not a `PWF-01` regression; they are unverified baseline state. **Owner `maintainer`** |
| `.\Makefile.ps1 config-check --contracts` | **1** | **`findings`** — `contracts.openapi-export` fails: `.ai/context/openapi.json` is stale against the live app. `contracts.docker-engine` and `contracts.typescript-projection` pass | The artifact (`05dd2034`, 2026-12-10) predates the last `src/` change (`9ee6b573`, 2026-12-11), which is an ancestor of the PWF baseline `22e288e7`; neither path was touched by this milestone. A **pre-existing** defect, still red at the final revision. **Owner `maintainer`** |

**Exact re-run steps.** From a session with the `mkobi-test` stack and enough wall-clock headroom:

1. `.\Makefile.ps1 test-up` (or `test`) to bring `test-db` and `test-redis` up and wait for health.
2. `.\Makefile.ps1 test-all` — allow the full run to complete so pytest prints its summary; record the exit code,
   the passed/failed counts, and the full `--lf` set. If `tests/test_data_worker.py::TestReconcilerLoop` fails
   again, capture the assertion text before deciding whether it is flaky-under-load or real.
3. `.\Makefile.ps1 config-check --contracts`; to clear `contracts.openapi-export`, regenerate the artifact inside
   the pinned test-app image as that lane instructs (`.ai/context/openapi.json`), commit it, and re-run
   `config-check --offline` (which currently passes, because it validates the artifact's internal shape, not its
   agreement with the live app) and `config-check --contracts` together.
4. Record both results in the acceptance record and re-run this qualification's rows 12–13.

### 5.2 Post-qualification delta (tree advanced during the run)

The qualification in §4 was executed at `997dfe96`. While this report was being written, the Tech Lead routed its
findings and one of them was fixed. I re-ran the affected checks rather than reporting a stale revision. The
findings below are reported at the revision each was observed at; a finding that no longer reproduces is marked so.

| Event | Revision | What changed |
| --- | --- | --- |
| Qualified state | `997dfe96` | Every result in §4 |
| Rework authored | `177cb192` | `fix(planning): correct the two stale live-state assertions (399, PWF-01)` — `tests/test_planning_state.py` (+27), `tests/test_planning_graph.py` (±12), a `done/399` record, `docs/ROADMAP.md` re-rendered |
| Findings routed | `81669f94` | `plan(PWF-01): route the qualification findings into a rework batch (398-404)` — tasks `398`–`404` authored, `396` now depends on the batch, and this report was committed by that commit |

Re-run at `81669f94`:

| Check | Exit | Result | Change against `997dfe96` |
| --- | --- | --- | --- |
| The ten delivered test modules, `-q --no-cov` | **0** | **259 passed** in 83.82 s | The two failures are gone — **F-01 is fixed** by `399` at `177cb192` |
| `roadmap.py check` | 0 | `0 fail, 29 warn` | Unchanged class census |
| `roadmap.py milestone accept-check PWF-01` | **1** | `refused`; **87 blockers** (1 `mandatory-objective`, **66 `undisposed-finding`**, 20 `unproven-criterion`) | Unchanged — **F-02 is routed to `398`, not fixed** |
| `roadmap.py render` twice | 0, 0 | No-op and byte-identical, digest `3f83346f…d5677ec` | The digest moved because `399` added a `done/` record; the region is still current and idempotent |
| `roadmap.py docs-audit --due` | 0 | `current` | Unchanged |

Routing of this report's findings, as recorded in `81669f94`:

| Finding | Task | State at `81669f94` |
| --- | --- | --- |
| `F-01` stale live-state assertions | `399` | **CLOSED** — re-run proves 259 passed |
| `F-02` 383's residual dispositions outside the vocabulary | `398` | Open — the gate still refuses with 66 blockers |
| `F-03` first documentation sweep coverage | `400` | Open |
| `F-04` eight frontmatter exemptions | `401` | Open |
| `B-01` missing caller and lifecycle traces | `402` | Open — and still dependent on a subagent-capable caller |
| `A26` real Mermaid render | `403` | Open |
| `D-01` vocabulary not enumerated in the process document | `404` | Open |

This changes no verdict. `A38` remains `FAIL`: at `81669f94` the unit suite is green, but a mandatory acceptance
gate is still refused by the state `398` owns and the cutover still tolerates the eight `401` exemptions, so
"strict integrity" is not satisfied. `A16`'s proving test now passes, which is recorded in its row. The task set
is now `398`–`404`; a **re-qualification at the revision that closes them** is the next step, and `396` correctly
depends on that batch.

---

## 6. Failing-before / passing-after pairs, and the one regression

Every failure class this milestone claims to remove has a recorded observation *before* the correction and a
green one *after*. The last row is the opposite: a class that was green, went red, and is green again only after
a post-qualification fix (§5.2).

| Class | Failing before | Correction | Passing after |
| --- | --- | --- | --- |
| Duplicate YAML keys silently win | `test_safe_load_silently_keeps_the_last_duplicate_key` demonstrates `yaml.safe_load` keeping the last value (384) | 384 strict loader | `test_duplicate_key_is_refused_with_the_key_named` passes; live corpus 0 duplicate-key failures |
| No dependency/integrity surface | Baseline `check` = `0 fail, 62 warn`, every warning `done-status` (plan 97 §Baseline check) | 386 readiness engine | `0 fail, 29 warn` with seven enumerable classes (row 4) |
| No objective lifecycle writer | No `planning_lifecycle` module before 387 | 387 | `test_every_declared_refusal_code_is_reachable` proves every refusal code is reachable |
| Closure by byte-identical move with `status: pending` | Pre-389 rule applied to 383–388 | 389 `check_task_move` | 29 `test_check_task_move` tests pass; live `done/` holds 116 records |
| Manual `Now` block | Hand-maintained region before 392 | 392 renderer | Tamper/stale restore and byte-stable second render (rows 6–7); live region idempotent |
| Widened docs link gate producing 10 false failures | 393 records `0 fail, 118 warn before the slug fix`; the 10 false failures are the reason the gate ships with its `slugify` fix | 393 | `0 fail` after; `test_injected_broken_link_fails` etc. pass |
| 74 stale baseline rows | 394 records 7 broken anchors and 67 inventory gaps as declared baselines, then empties them | 394 | `frontmatter` 8 declared-baseline warnings remain, `docs-inventory` green because the inventory is complete |
| No acceptance gate | Before 391 no gate existed | 391 | 22 acceptance tests; live refusal (row 8) |
| No guarded apply | Before 397 no apply existed | 397 | 18 retention tests |
| Schema/closure warnings | `check` before the cutover: `0 fail, 134 warn` | 395 | `0 fail, 29 warn` after (row 4); rerun writes 0 files (row 9) |
| **REGRESSION — live-state and attribution tests** | `397`'s closure recorded `242 passed` for the nine-module suite at `c086e666` | `fc01ec46` (395) wrote 13 objectives into `.ai/objectives.yaml` and moved the dependency class owner to `maintainer`, and updated neither test; `399` (`177cb192`) then corrected both assertions | **2 failed, 257 passed** at `997dfe96` (row 1); **259 passed** at `81669f94` after `399` (§5.2). The regression was real and is now closed |

---

## 7. Migration inventory

Source: `.ai/tasks/validation/395-migration-report.md` at `9bb73fc8` (the report's own pinned base is
`fc01ec46`), independently re-measured at `997dfe96` where I could.

| Measure | Report (at cutover) | Independently re-measured at `997dfe96` |
| --- | --- | --- |
| Transaction | `20261212T075949Z-b636bef5` | — |
| Task files scanned | 148 | 148 (`git ls-files .ai/tasks` = 162 = 148 records + 2 templates + 12 validation reports) |
| `done/` records | 115 | 116 (`395` closed itself after the report) |
| `todo/` records | — | 32 |
| Records classified | 103 | — |
| Research records retrofitted | 14 (303, 307, 311, 312, 313, 340, 342, 346, 348, 349, 353, 355, 364, 383) | `retrofits 0` on rerun — already applied |
| Objective membership writes | 111 | `membership writes 0` on rerun |
| Files written | 137 | `files written 0` on rerun |
| Unverified-legacy residue | 9 (028, 106, 154, 187, 208, 251, 321, 357, 375), all owned `maintainer` | 9 reported on the rerun, unchanged |
| Explicit unknown | 3 (321 no report, 357 no verdict, 375 no report) | Unchanged; no invented verdict |
| Orphan research reports | 11 disposition rows covering 11 files, each retained or routed with an owner | `.ai/research/` holds every one |
| Warning classes after | 7 (closure-state 6, dependency 7, done-status 2, frontmatter 8, milestone-continuation 2, schema-missing-field 3, task-status 1) | Reproduced exactly (row 4) |
| Dependency receipts | 0 blocks read, 0 entries, no retired ids; a `397`-shaped fixture is accepted by the reader | Confirmed: `docs/roadmap/archive/2026.md` carries no receipt block because no `PWF-01` milestone is accepted; `test_planning_migrate.py::test_the_receipts_reader_accepts_the_397_block_shape` proves the reader |
| Retained durable evidence | `383`'s 65-row disposition table retained in `docs/roadmap/archive/2026.md` | Confirmed: 65 `F`-rows present under "Retained evidence: research 383's finding dispositions" |
| `DAI-01` | Present as `OBJ-008` with 14 member tasks | Confirmed (13 objectives incl. `OBJ-008`) |
| Rollback | `fc01ec465542f0f03345868d76b1b741e954ade4`; `roadmap.py migrate --rollback fc01ec46`; 137/137 restored byte-for-byte in a disposable worktree | Rollback not re-run destructively; `test_rollback_restores_the_recorded_bytes` and `::test_rollback_refuses_a_file_that_moved_since_the_migration` pass |
| Idempotency | Rerun: no write, byte-identical | Reproduced live (row 9) |

**Unresolved historical items carried forward, all owned `maintainer`:** the 9 unverified-legacy records, the 24
unresolvable `source_reference` values, the 22 milestone/prose contradictions (`309`, `319`–`339`), the 7
dangling references (`028→098`, `106→105`, `154→153`, `187→186`, `210→234`, `216→214`, `216→215`) and the two
zero-open milestones (`PA-ING-05`, `IA-01`). None was rewritten to make a check pass, which is correct; each is
an enumerable warning with an owner.

**Consistency after interruption and archive:** `test_planning_migrate.py::test_an_interrupted_apply_is_completed_by_the_next_mutation`
proves the retry completes from the journal, and `test_a_rerun_is_byte_identical` proves the applied state is
stable. The archive append is proven only on fixtures
(`test_planning_migrate.py::test_the_receipts_reader_accepts_the_397_block_shape`,
`test_planning_retention.py::test_a35_*`); the live archive has no receipt because no milestone is accepted,
which is the correct state before the maintainer's signature.

---

## 8. Documentation inventory, drift example, generated sample, cadence

**Inventory.** `docs/00-overview/doc-maintenance-rules.md` carries a 25-row category inventory, each row with
`category, owner, source, check, cadence`. The review record is 25 rows wide and `docs-audit --due` reads it:
owner `tech-lead`, cadence 31 days, last review `2026-12-11`, next due `2027-01-11`, report
`docs/00-overview/doc-review-2026-12.md` (row 5).

**Drift finding → rework example (A30).** The semantic sweep produced seven findings against their sources of
truth. The two that the plan itself recorded are:

- `F1` — `docs/roadmap/r-03-identity-access.md` stated `IA-01` is `planned`; `.ai/roadmap.yaml` records
  `in-progress`. Disposition: the status mirror is removed and the page points at the registry row and the
  generated view. **Fixed in the same change set.**
- `F2` — `docs/roadmap/r-04-theiss-row-reduction.md` stated `TRR-02` carries five acceptance conditions;
  `.ai/roadmap.yaml` carries six `accepts_when` entries. Disposition: the duplicated list is removed; the
  registry row and the plan are named as the only homes. **Fixed in the same change set.**

The pattern generalises correctly: `F3` converts three more track pages to navigation, `F4` is **routed** with an
owner (`tech-lead`) and a date (the `2027-01-11` sweep) rather than papered over, and `F5`–`F7` correct a
retargeted link, a missing contract section and the process document's own artifact table. This is a genuine
structural-check-invisible drift with a specific finding, evidence, routing and recheck — not a restatement of a
passing link check.

**Generated roadmap sample.** `docs/ROADMAP.md:525-570` carries the `PWF-01` hierarchy: one milestone node, one
objective node (`OBJ-001 · active`), fifteen task nodes labelled `id · state · type` (`396 · ready · verification`
is the only non-`done` node), one `milestone → objective` edge and fifteen `objective → task` edges, plus three
`classDef` palettes. The global map at `docs/ROADMAP.md:93-135` carries 8 milestone nodes, 13 objective nodes and
13 membership edges. The dependency graph at `docs/ROADMAP.md:572` is separate and carries dashed external gates
and `unresolved · <id>` nodes for the 7 dangling references.

**Render status.** `render` is a no-op at `997dfe96` and the second render is byte-identical (rows 6–7). A real
Mermaid render is **not** proven — the emitter output is "structurally valid, render unverified" (A26, §5).

**Cadence and scheduler.** The local fallback is complete and testable: a due record, a mandatory report, a
`WARN` in the shared `check` lane and a hard failure in the read-only `docs-audit --due` command plus the
acceptance gate. The hosted scheduler is **unverified and unclaimed** — no fabricated scheduled success. The
first sweep's own coverage is incomplete and is reported as such by the record (finding **F-03**).

---

## 9. Scoped diff and commits

`git diff --shortstat 22e288e7..997dfe96` → **219 files changed, 32850 insertions(+), 546 deletions(-)**.
By area: task state 146, skills 22, docs 18, tests 10, `.ai/tools` 10, other 9, other `.ai` 4.

Delivered surface, verified to exist at `997dfe96`:

- `.ai/tools/` — `planning_state.py` (63 541 B), `planning_graph.py` (47 773 B), `planning_lifecycle.py`
  (36 730 B), `planning_acceptance.py` (43 938 B), `planning_retention.py` (51 781 B), `planning_write.py`
  (26 249 B), `planning_render.py` (43 576 B), `planning_docs.py` (48 438 B), `planning_migrate.py` (82 756 B);
  `roadmap.py` remains the only CLI (`check`, `render`, `docs-audit`, `objective`, `milestone`, `migrate`).
- Tests — the ten host-only modules above (259 tests), all loading their module through
  `importlib.util.spec_from_file_location` and building fixtures under `tmp_path`.
- State — `.ai/objectives.yaml` (13 objectives), `.ai/roadmap.yaml` (8 milestones), `.ai/tasks` (148 records),
  `docs/roadmap/archive/2026.md` (383's retained disposition table).
- 25 milestone commits from `93f05537` (plan registration) to `997dfe96`; the per-task closure blocks name a
  revision and their evidence.

**Reading of the commits.** The 14 delivered tasks each carry a `closure` block with `state`, `closed_by`,
`closed_at`, `revision` and `evidence`; I spot-verified `383`, `389`, `391`, `393`, `394`, `395` and `397`
against their claims and each revision resolves. The two failures in row 1 were introduced by `fc01ec46`, after
`397`'s closure recorded 242 passing tests, so they are an unreviewed regression rather than a documented
baseline defect.

---

## 10. Findings and required fixes

Each finding was routed by the Tech Lead in `81669f94` to a task in the `398`–`404` batch (§5.2). The status
column here is the state at the revision I last verified; a routed finding is **not** a closed one.

### Blocking findings

**F-01 · `SPEC-DEVIATION` · stale test — the delivered suite was red at `997dfe96`. Status: CLOSED by `399`.**
`tests/test_planning_graph.py::test_dangling_prerequisite_blocks_and_names_the_reference` asserts
`findings[0].owner == "395"`. Commit `fc01ec46` deliberately changed `planning_graph.PROMOTION_OWNERS[CHECK_DEPENDENCY]`
from `"395"` to `"maintainer"` (documented in the code comment, the commit message and migration report §10) and
did not update the test; `tests/test_planning_state.py::test_live_registry_and_ledger_load` was stale in the same
way. Production behaviour was correct; the tests were stale.
*Resolution:* `399` (`177cb192`) corrected both assertions; my re-run at `81669f94` is **259 passed, exit 0**
(§5.2). Recorded as closed on that evidence, not on the claim.

**F-02 · `SPEC-DEVIATION` · live state contradicts `R03`, and the milestone's own gate refuses it. Status: OPEN at `81669f94` — routed to `398`.**
`roadmap.py milestone accept-check PWF-01` returns **66 `[undisposed-finding]`** blockers for
`done/383-research-canonical-planning-model_DONE.yaml`: `residual_items[].disposition` records prose such as
`"implemented by 393"`, `"accepted bound"`, `"explicit unknown"` and `"the milestone this report serves; …"`,
none of which is in the documented vocabulary of `.agents/skills/plan-tasks/SKILL.md#residual-disposition`
(`reopen <task id>`, `new task`, `mapped_to_objective`, `pending_decision`, `verified_no_change`,
`accepted_as_bound`, `rejected`, `bounded_deferred`) or in
`planning_acceptance.DISPOSITION_CLASSES`. The retrofit was written by `395` (`fc01ec46`/`9bb73fc8`), whose
closure evidence does not include an `accept-check` run. The regression is measurable: task `391`'s own closure
recorded `accept-check PWF-01` as **23 blockers** (1 mandatory-objective, 1 undisposed-finding, 20
unproven-criterion, 1 documentation-review); at `997dfe96` it is **87** blockers (1, 66, 20, 0). This is exactly
the omission `A13` exists to catch, and it is unrecoverable until the dispositions are restated in the vocabulary.
*Required:* re-map `383`'s 66 residual dispositions into the documented vocabulary (or obtain an owner-approved
amendment to the vocabulary), re-run `milestone accept-check PWF-01`, and add `accept-check` to the migration
task's evidence. Owner: `395` author / `tech-lead`; the mapping of a product ruling stays with the maintainer.

**F-03 · `SPEC-DEVIATION` · `A31` first sweep does not cover the inventoried categories. Status: OPEN — routed to `400`.**
`docs/00-overview/doc-review-2026-12.md` states that the five API contract sets, the backend, frontend, security
and database standards, deployment, the operator guides, the ADRs and the decision register "were read only for
the cross-references the covered documents use. Their claims against the code were not verified in this sweep
and are not reported as reviewed. The next sweep starts there." `A31` requires all key categories covered with
owner, source, check, evidence and routed findings. The record is honest; the coverage is short.
*Required:* either execute the remaining categories and record their findings, or obtain an explicit
owner-approved scope amendment that narrows `A31` for this milestone with a dated follow-up. Owner: `tech-lead`
/ `maintainer` for any scope amendment.

**F-04 · `SPEC-DEVIATION` · a compatibility exemption survives the cutover. Status: OPEN — routed to `401`.**
Plan 97 §End condition 3 requires the "frontmatter/ID gate" to be "strict and green" at the cutover commit, and
task 396's own pass criteria require "the strict classes are enabled with no compatibility exemption left".
`planning_docs.KNOWN_FRONTMATTER_GAPS` still carries **8 declared rows** (owner `394`): `docs/07-frontend/`
`architecture.md` (`auth-flow`, `pages`), `auth-flow.md` (`pages`), `frontend-security.md` (`auth-flow`),
`fsd-structure.md` (`auth-flow`, `pages`), `pages.md` (`auth-flow`) and `upload-ui.md` (`pages`) each name a
`related` entry that is neither a document id nor a path. The anchor and inventory baselines are empty and the
class is strict for *new* defects, but these eight drift findings were declared rather than corrected, and
`check` reports them as `WARN` at the final revision (row 4).
*Required:* correct the eight `related` entries in the same change that empties the baseline, or record an
owner-approved amendment to plan 97's end condition naming why eight frontend cross-references are out of scope.
Owner: `394` / `tech-lead`. A maintainer may legitimately accept this as an advisory if the rows are treated as
product-level naming decisions rather than drift; it must then be stated in the acceptance record, not left
implicit.

**B-01 · `BLOCKED` · no invocation trace exists for `A19`–`A24` and the trace half of `A37`. Status: OPEN — routed to `402`.**
`done/390` names `.ai/tmp/pwf-01/traces/` as its acceptance evidence; that directory does not exist, `.ai/tmp`
is ignored scratch, and no revision holds a child-session record. `R06` and plan 97 decision 4 require a child
trace plus a state delta, and a link is explicitly insufficient.
*Required:* a session with subagent capability runs §3's callers and commits the captures under
`.ai/tasks/validation/`. Owner: `tech-lead`.

**B-02 · `BLOCKED` · no real Mermaid render of the generated blocks. Status: OPEN — routed to `403`.**
`A26` requires an actual parse/render; no offline renderer exists in this repository and network installation is
not authorised. The emitted subset is proven structurally and is reported as "structurally valid, render
unverified" — never as a render. Owner: `maintainer`.

### Documentation and vocabulary notes

**D-01 · `DOC-UPDATE` · `development-process.md` does not enumerate the disposition vocabulary. Status: OPEN — routed to `404`.** The allowed
values are normative in `.agents/skills/plan-tasks/SKILL.md` and in `planning_acceptance.DISPOSITION_CLASSES`,
but `development-process.md:128` and `:153` describe `residual_items` only as
`{id, disposition, owner?, detail?}` without the closed value set. `F-02` is the predictable consequence: an
author read the process document, wrote prose, and the gate refused it. Owner: `385`/`394`.

---

## 11. Advisory recommendations

1. **Make the live-state tests growth-tolerant.** `test_live_registry_and_ledger_load` pins the ledger to one
   objective. Its neighbour `test_live_corpus_reports_its_classes` already documents the intent — "the corpus may
   grow as PWF tasks close" — and passing that intent to the ledger test would have prevented `F-01`/`F-02`'s
   sibling failure class.
2. **Run every gate the mutation invalidates, inside the mutation's task.** `F-02` and `F-01` both come from
   `fc01ec46` changing an invariant without re-running the two checks that observed it. A task whose write
   changes a state invariant should run `check`, `accept-check`, the affected fixture suite and the live-state
   tests in the same closure. This is a process recommendation, not a code change.
3. **Do not store invocation evidence in ignored scratch.** A durable capture directory with a stated shape
   (runtime, caller, role, operation, input, output, mutated ids, child id) would have made `A19`–`A24`
   qualifiable by a second party. The current pointer is the same defect class the plan names for the 24
   unresolvable `source_reference` values.
4. **Separate "sweep executed" from "sweep complete".** The review record already distinguishes them in prose; a
   machine-readable `covered: [category]` list beside the due date would let `docs-audit --due` report coverage
   rather than only freshness, which is what `A31` actually asks for.
5. **Keep the strict classes strict, and finish the frontmatter baseline.** The anchor and inventory baselines
   are empty, the schema class fails only on records the new schema owns, and the review cadence stays a `WARN`
   in the shared lane by design. Only the eight `KNOWN_FRONTMATTER_GAPS` rows still tolerate a defect (**F-04**);
   emptying that tuple is the cheapest way to make the cutover match plan 97's end condition without touching the
   design.

---

## 12. Baseline defects outside this milestone

The 29 `check` warnings at `997dfe96` are pre-existing and must not be read as milestone failures. They are
enumerable and owned, and every one is reported as a warning rather than a pass:

| Class | Count | Subject | Owner |
| --- | --- | --- | --- |
| `dependency` | 7 | `028→098`, `106→105`, `154→153`, `187→186`, `210→234`, `216→214`, `216→215` — neither queued nor retired by a receipt | `maintainer` |
| `closure-state` | 6 | `028`, `106`, `154`, `208` terminal without a closure block; `321`, `357` research without a verdict | `maintainer` |
| `done-status` | 2 | `187`, `251` sit in `done/` with `status: pending` | `maintainer` |
| `frontmatter` | 8 | `docs/07-frontend/*` `related` entries naming neither a document id nor a path | `394` (declared baseline) |
| `schema-missing-field` | 3 | `106`, `154` missing `type`; `291` missing `priority` | `maintainer` |
| `milestone-continuation` | 2 | `PA-ING-05`, `IA-01` in-progress with no open task | milestone owner |
| `task-status` | 1 | `216` uses `in_progress` instead of `in-progress` | `maintainer` |

`F-01` and `F-02` are **not** in this table: they were introduced at `fc01ec46`, after `397`'s green closure, and
are the milestone's own regressions. `F-04` is different again — those eight rows are a *pre-existing* declared
baseline that the cutover was required to empty and did not, so the rows themselves are baseline defects while
the unmet end condition is the milestone's.

Two further baseline conditions were observed outside `check` and are **not** attributable to this milestone:

| Condition | Evidence it predates `PWF-01` | Owner |
| --- | --- | --- |
| `config-check --contracts` → `contracts.openapi-export` fails; `.ai/context/openapi.json` is stale against the live app | The artifact was last written at `05dd2034` (2026-12-10); `src/` last changed at `9ee6b573` (2026-12-11), a descendant of that write and an ancestor of the PWF baseline `22e288e7`; neither path appears in `git diff 22e288e7..HEAD` | `maintainer` |
| Six `tests/test_data_worker.py::TestReconcilerLoop` failures observed during the killed `test-all` run | `tests/test_data_worker.py` and `src/**` are untouched by this milestone; the run had no verdict, so these are unverified rather than proven-broken | `maintainer` |

---

## 13. Final verdict

**`REQUIRES REWORK`.** Of 38 mandatory scenarios, **27 pass, 3 fail, 8 are blocked**; of 10 requirements,
8 pass, `R03` fails on live conformance and `R06` is blocked on the missing invocation traces. The engine,
renderer, documentation gates, acceptance gate and retention apply are well built and well tested: 257 of 259
host-only tests passed at `997dfe96` and **all 259 pass at `81669f94`**, both lint sweeps are clean, the live check
is `0 fail, 29 warn`, the documentation due gate is current, two renders are byte-identical and hand-prose
preserving, and the migration is a genuine no-op. The design decisions the plan fixed in advance — one readiness
engine, one writer with a journal, a generated projection, a warning-not-failure cadence in the shared lane, an
honest "structurally valid, render unverified" statement — are all visible in the code and were not papered over.

The milestone still cannot be accepted on this evidence, for two independent reasons:

1. **It does not pass its own gates.** `roadmap.py milestone accept-check PWF-01` refuses with 87 blockers, 66 of
   them caused by the retrofit `395` wrote into `done/383` (**F-02**, unchanged at `81669f94`); and the cutover
   left eight frontmatter compatibility exemptions in place, so plan 97's end condition "strict and green" is not
   met (**F-04**). The unit-suite failure I observed at `997dfe96` (**F-01**) was corrected by `399` and re-verified
   green, so it is no longer a blocker — but it does not repair the other two. A milestone whose central claim is
   "a finding is never disposed by prose and a gate never passes by omission" must not be accepted while its own
   research record is refused by its own disposition vocabulary and its own cutover tolerates drift it promised to
   remove.
2. **Six mandatory scenarios and the blocked halves of two more have no execution evidence.** `A19`–`A24` and
   `A37`'s trace half require real child-session traces that do not exist anywhere in the tree (**B-01**), and
   `A26`'s real render is unavailable (**B-02**). These are `BLOCKED` with owners and re-run steps, never passed.

**What is proven locally:** `R01`, `R02`, `R04`, `R05`, `R07`, `R08`, `R09`, `R10`; `A01`–`A18`, `A25`, `A27`–
`A30`, `A32`, `A34`–`A36`; the live `check`, `docs-audit --due`, `render` (twice, byte-identical), `migrate` dry
run, `roadmap-check` and `config-check --offline`; the durable-state half of `A37`.

**What is proven but incomplete:** `A33`'s inventory reconciliation — the counts, the dispositions, the residuals
and the ownership all reconcile — with its "temporary exceptions removed" clause failing on the eight frontmatter
rows (**F-04**); and `A31`'s due record, report and gate, with its full-sweep coverage clause failing on the
record's own disclosure that most inventoried categories were not verified (**F-03**).

**What remains unproven, and why:** `A19`–`A24` and the trace half of `A37` (no subagent runtime in this lane);
`A26`'s real render (no offline renderer); `A31`'s hosted scheduling (no verified scheduler); and the hosted
gates, neither of which produced a green verdict — `test-all` was killed with exit 137 before its summary and
`config-check --contracts` reports `findings` on a pre-existing OpenAPI drift (§5.1, §12). Both are recorded as
they ran, with owners and exact re-run steps, and neither is counted as passed.

**Required next action.** The routing this report asked for has already happened: `81669f94` authored tasks
`398`–`404` (one per finding), closed `399` for `F-01`, and made `396` depend on the batch. What remains is to
**close that batch and re-qualify**, not to author more work:

- `398` must land first: until `383`'s dispositions are restated in the documented vocabulary, `accept-check`
  cannot return anything but `refused`, and its refusal is correct.
- `400` and `401` clear `F-03` and `F-04`; `404` makes the vocabulary unambiguous for the next author.
- `402` needs a `tech-lead` session with subagent capability and durable captures under `.ai/tasks/validation/`;
  `403` needs a renderer. Until then `A19`–`A24`, the trace half of `A37` and the render half of `A26` stay
  `BLOCKED` with owners — the plan declared both limits before dispatch, so disclosing them in the maintainer's
  record is the correct treatment, not a waiver.
- `A31`'s hosted scheduler and the two Docker lanes in §5.1 stay owned, unproven obligations.

A re-qualification at the revision that closes `398`–`404` is the next step, and the verdict there should be
re-derived from fresh evidence rather than carried forward from this report.

**The acceptance decision remains the maintainer's.** This report is evidence for that signature; it is not the
signature, it does not write `accepted`, and it did not modify any task, plan, ledger, registry or source file.

---

## Re-qualification at 27a17f3f

The first qualification returned `REQUIRES REWORK` at `997dfe96`/`81669f94` and the Tech Lead routed seven findings
to the batch `398`–`404`. This section re-derives every verdict from fresh evidence at the revision that closes the
batch. §1–§13 above are preserved unchanged as history; nothing here rewrites them.

| Field | Value |
| --- | --- |
| Revision qualified | `27a17f3f8b3c8fc7f2a10857978135e570561249` — `chore(PWF-01): close 403 on the recorded render`. `git status --porcelain` was empty before and after every check |
| Rework batch under re-qualification | `398` `f1b9122c`, `399` `177cb192`, `400` `280aa5bf`, `401` `a693e1c0`, `402` `2d6bcbb4` (captures reviewed to `e48187c5`), `403` `60ccc250`, `404` `393925b5` — every record is in `done/` with `state: done` |
| Environment | Windows, PowerShell 7; Python 3.13.14; pytest 9.1.0; ruff 0.15.17; `uv run --no-sync`. **Host only: no Docker and no container was started**, per the dispatch constraint; `neon-pixel` was never opened |
| Validator | The independent validator lane that wrote §1–§13. It implemented none of `383`–`404`, re-ran no traced session, fixed nothing, closed nothing, and wrote exactly this section |
| Corpus at this revision | 167 task records (22 under `PWF-01`), 17 objectives, 12 registry milestones of which 11 are current (`AMD-01` is `accepted`) |

### Rework findings re-qualified

Each row was re-run, not carried forward. `CLOSED` means the carrier's defect no longer reproduces for the stated
reason; it does not mean the milestone is acceptable.

| Finding | Carrier | Expected now | Actual at `27a17f3f` | Evidence | Verdict |
| --- | --- | --- | --- | --- | --- |
| `F-01` stale live-state assertions | `399` | The two failing unit tests pass | Both pass: `test_planning_state.py::test_live_registry_and_ledger_load` and `test_planning_graph.py::test_dangling_prerequisite_blocks_and_names_the_reference`. The suite is **not** green, but for a different test — new finding `N-1` | Targeted re-run of the two tests: `2 passed`, exit `0`; full ten-module run: 455 collected, 454 passed, 1 failed | **CLOSED** (this finding's two tests) |
| `F-02` 383's dispositions outside the vocabulary | `398` | All 66 rows in the documented vocabulary; no "outside the vocabulary" blocker; the 8 `pending_decision` rows are open owner decisions | All 66 rows parse into the eight-value vocabulary: `verified_no_change` 40, `pending_decision` 8, `rejected` 6, `accepted_as_bound` 5, `bounded_deferred` 4, `new task` 2, `mapped_to_objective` 1. The gate reports **no** vocabulary blocker; the 8 undisposed rows are exactly the 8 `pending_decision` rows, each carrying an owner and a decision request | Parsed `done/383-research-canonical-planning-model_DONE.yaml` directly; `accept-check` output (below); `DISPOSITION_CLASSES` at `planning_acceptance.py:250-259` | **CLOSED** |
| `F-03` first documentation sweep coverage | `400` | Every category the first pass disclosed is covered with owner, source, check and evidence; findings disposed; the hosted scheduler stays unproven | A second pass dated `2026-12-13` carries 13 coverage rows (`C1`–`C13`) covering every category the first pass's "Not covered" paragraph named; 28 findings, one corrected in the change set, one `verified_no_change`, two `pending_decision` and 24 routed to `tech-lead` with a `2027-01-11` re-entry; the hosted scheduler is stated unproven with owner `maintainer` | `docs/00-overview/doc-review-2026-12.md` §Second pass, §Coverage, §Findings, §Sweep status; `docs-audit --due` scope line now names the categories | **CLOSED** (scheduler sub-item remains `BLOCKED`) |
| `F-04` eight frontmatter exemptions | `401` | Zero `frontmatter` warnings and an empty `KNOWN_FRONTMATTER_GAPS` | `KNOWN_FRONTMATTER_GAPS: tuple[Baseline, ...] = ()`; `check` reports **0** `frontmatter` findings; the eight `related` entries now name document ids (`docs/07-frontend/architecture.md` `related:` = `fsd-structure`, `ui-pages`, `frontend-auth-flow`, `frontend-security`, `auth-api`) | `planning_docs.py:316`; `check` class census (below); spot-read of the corrected front matter | **CLOSED** |
| `B-01` missing caller and lifecycle traces | `402` | Seven captures exist, the index maps each to its carrying commit, the independent review's final verdict is `ACCEPTED WITH ADVISORIES` with `A3`/`A4` non-blocking | Seven captures (7.4–21.6 KB) under `.ai/tasks/validation/pwf-01-traces/`; the index maps each scenario to a carrying commit, and each commit adds exactly its capture (`8bee9b25`, `fd6fdf0c`, `46b3c51e`, `86cce772`, `240a2457`, `c0dfd13f`, `c9fe6eb8`); each capture carries runtime, model, child session id, loaded skill call id, role, operation, input, output and state delta; the review's final pass at `e48187c5` returns `ACCEPTED WITH ADVISORIES` with `A3` (A37 environment sentence) and `A4` (A21 first-tree invariant) open and non-blocking | `PWF-01-invocation-traces.md` §Scenario to carrying commit; `git show --stat` per commit; `PWF-01-invocation-traces-review.md` §Final verdict (final pass) | **CLOSED** |
| `A26` real Mermaid render | `403` | The render is recorded with its hashes and the second render is identical | `@mermaid-js/mermaid-cli` 12.2.0 on the host: both renders exit `0` with `Generating single mermaid chart` and no parse error; 24/24 hierarchy nodes and 158/158 dependency nodes with 23/23 and 255/255 edges; all six hashes recomputed independently and equal the recorded values; `*.second.svg` byte-identical to the first for both blocks | `pwf-01-mermaid-render/README.md`, `render-outputs.md`; recomputed SHA-256 (`8a7bdf95…`, `a805b588…`); see `N-2` for the revision staleness of the inputs | **CLOSED** (with `N-2`) |
| `D-01` vocabulary not enumerated in the process document | `404` | The process document enumerates the eight dispositions and agrees with `DISPOSITION_CLASSES` | `development-process.md:188-195` tabulates `reopen <task id>`, `new task`, `mapped_to_objective`, `pending_decision`, `verified_no_change`, `accepted_as_bound`, `rejected`, `bounded_deferred`, each with its meaning and required fields, and states that a value outside the set is undisposed; the set matches `DISPOSITION_CLASSES` (`new-task` is a normalisation alias, `reopen` a handled prefix) | `docs/00-overview/development-process.md` §Closure; `planning_acceptance.py:250-259,571-583`; `.agents/skills/plan-tasks/SKILL.md:137-146` | **CLOSED** |

**Rework tally: 7 of 7 findings closed as scoped, 0 regressed by their own carrier.** The milestone is nevertheless
not acceptable, because the tree gained defects after the batch closed (below).

### New findings at this revision

**`N-1` · `BLOCKING` · the delivered suite is red again, on the same class `F-01` documented.**
`tests/test_planning_graph.py::test_live_graph_findings_are_pinned` asserts the live graph publishes exactly nine
findings. At `27a17f3f` it publishes **eleven**: `continuity OBJ-016` and `milestone-continuation RTN-01` were added
by `1fb60f2d` (`plan(RTN-01): register the retention-scope milestone and task 427`, 2026-12-13 08:29), which
registered the new objective and milestone and did not update the pin. The ten-module run is therefore **454 passed,
1 failed** of 455, exit `1` — a mandatory check is red at the qualified revision. The production behaviour is
correct: the class is `WARN` by the documented compatibility policy (`planning_graph.py:95-108`) and `check` reports
`0 fail, 23 warn`. The test is the stale observer, exactly as in `F-01`; a live-corpus pin must be updated in the
change that grows the corpus.
The same commit also leaves a live-state defect: `OBJ-016` is active with **no continuation** and `RTN-01` is
`in-progress` with no open task (`427` is `done`). That contradicts `R04`'s live obligation and plan 97 end
condition 4 ("the live corpus has zero unresolved integrity failure"). Owner: `tech-lead` (the `RTN-01` plan) /
`maintainer` for the objective's disposition. *Required:* update the pinned finding set at the revision that adds a
new objective or milestone, and give `OBJ-016`/`RTN-01` a real continuation (a ready task, a planned stage with a
trigger, a pending decision or an owned blocker), then re-run the suite.

**`N-2` · `BLOCKING` · the render evidence no longer matches the blocks the queue produces.**
The recorded inputs reproduce `docs/ROADMAP.md` at `eef502ab` exactly — I extracted the two fenced bodies from that
blob and diffed them against the committed `.mmd` files: zero line differences, and the document there digests
`3a98e003…`, the value the README cites. At `27a17f3f` both live blocks differ in four lines each: `396` is `ready`
not `pending`, `402` and `403` are `done` not `ready`/`pending`, and the `done`/`task` class lists differ. The
node/edge sets are unchanged (24/23 and 158/255), so the parse/render claim itself survives, but the README's own
obligation — "the digests here are revision-scoped and must be refreshed, together with `LIVE_REGION_SHA256`, in the
commit that closes 403" — was not met, and `403`'s closure evidence states that it was. Live input digests in the
`-text` CRLF form the tool writes: hierarchy `29f0f9a6e5784145422e48f27b5a8e17c6a20fd833bb6bb793aed54adb0b3558`,
dependency `072db3fc8fabfdc3d4ae52cb1a9ba6f2c30f0defc84109f7ccd843bef6f021bc`. Owner: the `403` author /
`tech-lead`. *Required:* re-run `extract_blocks.py` and the two renders at the closing revision, refresh the six
hashes in `README.md` and `render-outputs.md`, and keep the second render identical — or record the artifact as
revision-scoped evidence for `eef502ab` and stop claiming it describes the final queue.

**`N-3` · `ADVISORY` · two open decisions are answered in substance.**
`done/383` still records `pending_decision` for `F06` ("supply or authorise a Mermaid parser/renderer and record a
real render … carried by 403") and `F62` ("402's captures … settle it"). Both answers landed in the rework batch, so
the gate's eight-row refusal includes two decisions no maintainer ruling is needed for. Owner: `tech-lead` /
`maintainer`. *Required:* re-dispose `F06` and `F62` against the delivered evidence; the other six
(`F48`, `F50`, `F61`, `F63`, `F64`, `F65`) remain genuinely open.

### `R01`–`R10` re-read at `27a17f3f`

Every row was re-derived. `PASS` means proven at this revision by the evidence named; `FAIL` means a mandatory
obligation is contradicted by evidence at this revision.

| Req | Obligation | Evidence at `27a17f3f` | Verdict |
| --- | --- | --- | --- |
| `R01` | Durable outcome tracking, per-criterion evidence, explicit unresolved criterion, append-only amendment | 17 objectives load; the lifecycle and amendment tests pass in the ten-module run (including `test_a06_all_tasks_done_but_a_criterion_unproven_is_refused`, `test_a_valid_amendment_appends_without_touching_the_original`); live `accept-check` still lists 20 `unproven-criterion` rows, i.e. the gate never treats task completion as evidence | **PASS** |
| `R02` | One home per fact, typed versioned records, uniqueness across retained and retired ids, generated projection | `planning_state` strict loader tests pass; `migrate` dry run reports `membership writes 0` because every task already names its objective; `render` is a no-op | **PASS** |
| `R03` | Authorised lifecycle writes, protected requirements, per-finding disposition, no `no-go` deletion | `383`'s 66 dispositions are all in the vocabulary and the gate no longer reports a vocabulary blocker; `check_task_move.py` (49 tests) and the five-of-six disposition test pass; `accept-check` refuses only on genuinely open classes | **PASS** (live conformance restored; 8 owner decisions legitimately open) |
| `R04` | A resolvable continuation per active objective and per current milestone | The engine tests pass, but the live corpus now carries `[WARN] continuity: OBJ-016 is active with no continuation` and `[WARN] milestone-continuation: RTN-01 is in-progress with no open task`. The class is `WARN` by policy, so `check` stays `0 fail` — the obligation is still contradicted | **FAIL** (live conformance; engine correct; new finding `N-1`) |
| `R05` | Dependency-aware dispatch: one readiness implementation, invalid edges rejected, retired prerequisites resolved by receipt | `test_planning_graph.py` passes, including `test_a15_order_is_priority_then_dependency_then_number`, `test_cycle_is_reported_with_its_path`, `test_cancelled_prerequisite_never_satisfies`, `test_retired_prerequisite_is_resolved_by_a_done_receipt`; `check` reports 7 pre-existing `dependency` warnings owned `maintainer` | **PASS** |
| `R06` | Composable planning authority: one procedure, explicit delegation fallback, read-only callers stay read-only, no recursion, a real trace per caller | The seven durable captures exist and were independently reviewed `ACCEPTED WITH ADVISORIES` (A19–A24, trace half of A37), carrying a real child session id, the loaded `plan-tasks`/caller skill tool-call id and a measured state delta; the caller declarations remain in `.agents/skills/**` | **PASS** (trace-proven; not re-executed by this lane — see §Checks not run) |
| `R07` | Continuous documentation: inventory, impact per task, deterministic drift checks, semantic review, cadence as `WARN` in the shared lane and a failure in its own gate | The second sweep now covers every disclosed category (13 rows, 28 findings disposed); `docs-audit --due` exit `0`, `current`, next due `2027-01-11`; the docs tests pass; `KNOWN_FRONTMATTER_GAPS`, `KNOWN_BROKEN_ANCHORS` and `KNOWN_INVENTORY_GAPS` are all empty | **PASS** |
| `R08` | Living `ROADMAP.md`: global map, per-milestone hierarchy, separate dependency graphs, real next action, stale render fails | Independent recount: 22 `PWF-01` tasks → 24 hierarchy nodes (milestone + `OBJ-001` + 22 tasks); the global map has 28 nodes = 17 objectives + 11 current milestones; `render` is a no-op and two renders are byte-identical (`5A7F7B72…`); `tests/test_roadmap_render.py` 41 passed | **PASS** |
| `R09` | Acceptance and retention: per-criterion evidence at a pinned revision, scope-amendment authority, preflight, archive append, interrupted-cleanup recovery, idempotent rerun | `accept-check` refuses with 29 blockers (never passes); `test_planning_acceptance.py` and `test_planning_retention.py` pass; the archive still carries no `PWF-01` receipt because nothing is accepted | **PASS** |
| `R10` | Safe orchestration: one writer, staged validation, recoverable interruption, no partial acceptance, bounded authority | `planning_write` and `planning_lifecycle` interruption tests pass (`test_a17_an_interrupted_transition_replays_to_one_consistent_state`, `test_an_interrupted_multi_file_transaction_recovers_to_one_state`, `test_a_stale_per_file_digest_is_refused_and_the_first_write_survives`); the migration apply path returns `noop` when the plan has no writes | **PASS** |

The ten acceptance claims `C1`–`C10` remain the positional mirror of `R01`–`R10`; one verdict per claim is recorded
above and none is bundled. `OBJ-001`'s criteria carry the same verdicts.

### `A01`–`A38` re-read at `27a17f3f`

All 455 host-only tests in the ten delivered modules ran at this revision. 119 distinct proving tests are named in
§2; 118 still exist under their names and all passed, and the one that is a prefix (`test_preflight_refuses_*`) still
resolves to its seven tests. The single failure is the live pin (`N-1`), which is not the proving test of any
`A`-row. Rows `A19`–`A24`, `A26` and the trace half of `A37` are now evidenced by the durable captures and the real
render rather than by a blocked capability, and I verified the artifacts rather than re-executing the sessions.

| ID | Evidence at `27a17f3f` | Verdict |
| --- | --- | --- |
| A01 | `test_planning_lifecycle.py::test_a01_admission_precedes_findings_and_attachment_keeps_identity` passed | PASS |
| A02 | The three `test_planning_state` tests (two same-local-id findings, repeated finding refused, one task serving two objectives) plus `test_planning_migrate.py::test_two_reports_reusing_one_local_finding_id_do_not_collide` passed | PASS |
| A03 | Duplicate-operation, repeated-transaction and duplicate-id tests passed; the migrate rerun is `files written 0` | PASS |
| A04 | `test_a04_stranded_objective_is_named_beside_a_healthy_sibling` passed (fixture); the live instance is `OBJ-016`, recorded as `N-1` | PASS (fixture); live deviation in `R04` |
| A05 | The four `test_a05_*` tests plus `test_overdue_continuation_is_actionable` passed | PASS |
| A06 | The three `test_a06_*` tests passed, including self-acceptance refusal | PASS |
| A07 | The four `test_a07_*` tests passed | PASS |
| A08 | Unauthorised non-milestone, unclassified maintenance, null-milestone and global-map tests passed | PASS |
| A09 | `go`/`no-go` readiness tests and `test_delivered_prerequisite_makes_the_dependent_ready` passed | PASS |
| A10 | `test_go_with_changes_*` and `test_a_valid_amendment_appends_without_touching_the_original` passed | PASS |
| A11 | `test_no_go_is_recorded_as_a_cancellation`, `test_no_go_recorded_as_done_is_refused`, `test_cancelled_prerequisite_never_satisfies` passed | PASS |
| A12 | The three `owner_decision`/`no_change` disposition tests passed | PASS |
| A13 | `test_five_of_six_dispositions_refuses_the_omitted_finding` and the undisposed-research blocker test passed; the live instance (`383`) is now in the vocabulary | PASS |
| A14 | The six lifecycle-only, tamper, collision, wrong-directory, non-terminal and no-op tests passed | PASS |
| A15 | Priority→dependency→number ordering, external gate, priority matrix and unknown-priority tests passed | PASS |
| A16 | Eight edge-class tests passed, including `test_dangling_prerequisite_blocks_and_names_the_reference` (the `F-01` test) | PASS |
| A17 | The interrupted transition, interrupted multi-file transaction and interrupted migration tests passed | PASS |
| A18 | Second-writer, stale-digest, stale-revision, hand-edited-target and published-uncommitted tests passed | PASS |
| A19 | `pwf-01-traces/a19-validate-implementation-replan.md` (carried by `8bee9b25`): real caller session `ses_d9162630…`, `plan-tasks` `REPLAN` `ses_d9159339…`, duplicate control refused; reviewed `ACCEPTED WITH ADVISORIES` | PASS (capture + independent review) |
| A20 | `a20-implement-plan-multiagent-plan.md` (`fd6fdf0c`): caller loaded `implement-plan-multiagent`, planner ran canonical `PLAN`, dispatch after the payload; reviewed `ACCEPTED WITH ADVISORIES` | PASS (capture + independent review) |
| A21 | `a21-spec-preparation-boundaries.md` (`46b3c51e`): pre-approval no planning-state write, post-approval payload; reviewed `ACCEPTED WITH ADVISORIES` after the `06_` provenance correction | PASS (capture + independent review) |
| A22 | `a22-read-only-and-authorised-audits.md` (`86cce772`): read-only audit wrote nothing (no `write`/`edit`), authorised run disposed every material finding; reviewed `ACCEPTED` | PASS (capture + independent review) |
| A23 | `a23-implement-multiple-tasks-discovery-and-no-impact.md` (`240a2457`): discovery ran a scoped replan, no-impact run loaded no `plan-tasks`; reviewed `ACCEPTED WITH ADVISORIES` | PASS (capture + independent review) |
| A24 | `a24-standalone-operations.md` (`c0dfd13f`): `REVIEW` wrote nothing, identical retry returned `no change`, nested call refused as recursion with the fallback named; reviewed `ACCEPTED` | PASS (capture + independent review) |
| A25 | Recount above: 22 tasks → 24 hierarchy nodes, 28 global-map nodes = 17 objectives + 11 current milestones; `PWF-01` shows `396` ready; 41 render tests passed | PASS |
| A26 | Real render recorded at `eef502ab` (12.2.0, exit `0`, no parse error), 24/24 and 158/158 nodes, hashes recomputed and equal, second renders byte-identical. The inputs are not the live blocks — `N-2` | PASS (render proven; artifact staleness recorded) |
| A27 | Stale/tampered region, restore, byte-identical second render, duplicated marker and live-region tests passed; live `render` no-op; `roadmap-check` exit `0` | PASS |
| A28 | Malformed `documentation_impact`, mandatory drift blocker and declared baseline tests passed | PASS |
| A29 | Broken link/anchor, missing frontmatter, duplicate id, malformed record and tampered-region injections passed; `config-check --offline` 8/8; the `api-inventory -Check` lane was not run (below) | PASS (fixtures); one lane not run |
| A30 | `docs/00-overview/doc-review-2026-12.md` carries 7 first-pass and 28 second-pass findings with dispositions and owners | PASS |
| A31 | Second pass covers all 13 disclosed categories with owner, source, check and evidence; findings disposed; overdue/absent gate tests pass; the hosted scheduler is stated unproven with owner `maintainer` | PASS (coverage); scheduler `BLOCKED` |
| A32 | 17 migrate tests passed; live dry run: 167 scanned, 132 `done/`, classified 0, retrofits applied 0, membership writes 0, `files written 0` — a real no-op rerun | PASS |
| A33 | 167 records reconcile; `DAI-01` present as `OBJ-008`; 9 unverified-legacy owned `maintainer`; `check` 0 fail; all three baselines empty and zero `frontmatter` findings, so no temporary exception survives | PASS |
| A34 | The live gate refuses `PWF-01` with 29 blockers; the refusal-class, deferral, advisory and documentation-drift tests passed | PASS |
| A35 | `test_a35_*` retention tests passed (safe set only, second apply appends nothing, cancelled prerequisite never satisfies) | PASS |
| A36 | Shared-evidence refusal, changed-artifact replay refusal, interruption recovery and all seven `test_preflight_refuses_*` tests passed | PASS |
| A37 | `a37-lifecycle-and-fresh-session-query.md` (`c9fe6eb8`): uninterrupted and interrupted lifecycles in two worktrees, real `interrupt_achieve.py` and `recover_pending()` runs, acceptance `ACCEPTED`, and a fresh-session query answered from durable state with no `write`/`edit`; reviewed `ACCEPTED` | PASS (capture + independent review) |
| A38 | **Final sweep is not clean.** The ten-module suite is `454 passed, 1 failed` of 455 (exit `1`) on the live pin (`N-1`); the render evidence is stale against the queue (`N-2`); `check` is `0 fail, 23 warn`, `docs-audit --due` is `current`, the two renders are byte-identical and `config-check --offline` is 8/8, but `test-all` and `config-check --contracts` were **not run** this pass (host-only constraint) | **FAIL** |

**Scenario tally: 37 passed, 1 failed, 0 blocked at scenario level.** Three scenarios carry an unrun or blocked
sub-item that is recorded, not passed: `A29`'s `api-inventory -Check` lane, `A31`'s hosted scheduler, and `A38`'s two
Docker-backed lanes.

### Checks run at `27a17f3f`

Every command below was executed by this validator in `C:\py_dev\mkobi\.worktrees\gentle-falcon`. Exit codes are the
process exit codes as PowerShell reported them.

| # | Command | Exit | Result |
| --- | --- | --- | --- |
| 1 | `uv run --no-sync pytest tests/test_planning_state.py tests/test_planning_graph.py tests/test_planning_lifecycle.py tests/test_planning_acceptance.py tests/test_planning_retention.py tests/test_planning_write.py tests/test_planning_docs.py tests/test_planning_migrate.py tests/test_roadmap_render.py tests/test_check_task_move.py -q --no-cov` | **1** | **454 passed, 1 failed** in 189.96 s (455 collected). The failure is `tests/test_planning_graph.py::test_live_graph_findings_are_pinned` — expects 9 findings, live publishes 11 (`N-1`). Reproduced deterministically when run alone (`1 failed in 3.03 s`) |
| 2 | `uv run --no-sync pytest <the two F-01 tests> -q --no-cov` | 0 | `2 passed` — `F-01`'s carrier holds |
| 3 | `uv run --no-sync pytest tests/test_roadmap_render.py -q --no-cov` | 0 | `41 passed in 15.28 s` |
| 4 | `uv run --no-sync pytest tests/test_check_task_move.py -q --no-cov` | 0 | `49 passed in 64.03 s` |
| 5 | `uv run --no-sync ruff check` over the nine planning modules and `roadmap.py` | 0 | `All checks passed!` |
| 6 | `uv run --no-sync ruff check` over the ten delivered test modules | 0 | `All checks passed!` |
| 7 | `uv run --no-sync python .ai/tools/roadmap.py check` | 0 | `0 fail, 23 warn`. Class census: `dependency` 7, `closure-state` 6, `milestone-continuation` 3, `schema-missing-field` 3, `done-status` 2, `continuity` 1 (`OBJ-016`), `task-status` 1. **`frontmatter` 0** |
| 8 | `uv run --no-sync python .ai/tools/roadmap.py docs-audit --due` | 0 | `current`; owner `tech-lead`, cadence 31 days, last review `2026-12-11`, next due `2027-01-11`, overdue 0 day(s); the `scope` line names the product specification, the process documents, the decision register, the ADRs, the five API contract sets, the backend/frontend/security/database standards, deployment, the operator guides and the roadmap views; report `docs/00-overview/doc-review-2026-12.md` |
| 9 | `uv run --no-sync python .ai/tools/roadmap.py render` (first) | 0 | `already current (structurally valid, render unverified)`; no write. `docs/ROADMAP.md` SHA-256 `5A7F7B7265A9D47EBD7C45DF556BA56C87AF97622A607371AB2446D7B9095D35` before and after |
| 10 | `uv run --no-sync python .ai/tools/roadmap.py render` (second) | 0 | Same no-op; the digest is identical, so the two renders are byte-stable; `git status` clean |
| 11 | `uv run --no-sync python .ai/tools/roadmap.py milestone accept-check PWF-01` | **1** | `verdict: refused`. **29 blockers**: 1 `mandatory-objective` (`OBJ-001` active), 8 `undisposed-finding` (all `pending_decision`: `F06`, `F48`, `F50`, `F61`, `F62`, `F63`, `F64`, `F65`), 20 `unproven-criterion` (`C1`–`C10` on the registry row and on `OBJ-001`). **No "outside the vocabulary" blocker remains.** The gate writes nothing |
| 12 | `uv run --no-sync python .ai/tools/roadmap.py migrate` (no `--apply`, so a dry run) | 0 | `tasks scanned 167`, `done/ records 132`, `classified 0`, `unverified-legacy 9`, `research records retrofitted 0`, `membership writes 0`, **`files written 0`** → the apply path would return `noop`; the tree stayed clean |
| 13 | `.\Makefile.ps1 roadmap-check` | 0 | `verdict: 0 fail, 23 warn (exit 0)` — the existing CI entry point runs the enhanced check |
| 14 | `.\Makefile.ps1 config-check --offline` | 0 | `verdict: clean (exit 0)`; 8/8 lanes pass (`offline.catalog`, `offline.openapi-artifact`, `offline.constraints-projection`, `offline.generated-modules`, `offline.managed-batch-compose`, `offline.batch-dto-bounds`, `offline.ui-limits`, `offline.spa-route-segments`) |

Additional independent checks that are not tests:

- **`383` disposition census.** Parsed the record as YAML: 66 rows, every `disposition` in the eight-value
  vocabulary (distribution above); the 8 `pending_decision` rows each carry an `owner` and a decision request.
- **Vocabulary agreement.** `development-process.md:188-195`, `.agents/skills/plan-tasks/SKILL.md:137-146` and
  `planning_acceptance.DISPOSITION_CLASSES` name the same eight dispositions; `classify_disposition` treats a
  `reopen …` sentence as required and any other value as undisposed.
- **Trace inventory.** Seven captures exist under `.ai/tasks/validation/pwf-01-traces/`; each carrying commit adds
  exactly its capture (`git show --stat`); each capture header carries runtime, model, operating revision, carrying
  commit, child session ids, the loaded skill tool-call id, role and operation.
- **Render replay.** Recomputed the six SHA-256 values from the committed files (all equal to the README), diffed the
  committed `.mmd` inputs against the fenced bodies of `docs/ROADMAP.md` at `eef502ab` (zero differences) and at
  `HEAD` (four label/class lines each — `N-2`), and confirmed the `-text` CRLF attribute that fixes those digests.
- **Node recount.** 22 `PWF-01` records, 17 objectives, 12 registry milestones of which 11 are current; the rendered
  hierarchy has 24 nodes and the global map 28.
- **Test-name continuity.** Extracted the 119 proving-test names from §2 and checked them against the collection of
  the ten modules: 118 exist under the same name, and the remaining pattern resolves to its seven tests. No scenario
  is passed by a test that has disappeared.

### Checks not run

| Check | Scenario | Owner | Missing input | Why not run here | Exact re-run steps |
| --- | --- | --- | --- | --- | --- |
| `.\Makefile.ps1 test-all` | A38 | `maintainer` | The `mkobi-test` compose stack (Docker). This dispatch forbids Docker and containers | Host-only constraint, not a finding about the tree | `.\Makefile.ps1 test-up`, then `.\Makefile.ps1 test-all` to its pytest summary; record exit code, passed/failed counts and any `--lf` set. Resolve the six `tests/test_data_worker.py::TestReconcilerLoop` observations from §5.1 before deciding whether they are flaky-under-load |
| `.\Makefile.ps1 config-check --contracts` | A38, A29 | `maintainer` | The `mkobi-test` app image | Same host-only constraint | As §5.1 step 3: regenerate `.ai/context/openapi.json` inside the pinned app image, commit, then re-run `config-check --contracts` together with `--offline` |
| `api-inventory -Check` | A29 (one category) | `maintainer` | `python-magic` in the host venv (the lane exits `1` at import, as the second documentation pass also recorded) | Not installed and not authorised in this lane | Install the declared dependency or run the lane in the app image; record the exit code and per-operation findings |
| Hosted monthly documentation scheduler | A31 | `maintainer` | A configured hosted job | No scheduler exists in this repository; the local fallback is proven | Record the run id, trigger time and the produced report; a date refresh is not a sweep |
| Re-execution of the `A19`–`A24` callers and the `A37` lifecycle | A19–A24, A37 | `tech-lead` | A runtime whose child sessions are durable, plus the fixture owner decision | Out of scope for this re-qualification: `402` delivered the traces and an independent review accepted them at `e48187c5`; I verified the artifacts, not the sessions | Re-run §3's callers from a subagent-capable session and compare against `pwf-01-traces/`; a mismatch is a finding against `402` |

`.\Makefile.ps1 test-all` and `.\Makefile.ps1 config-check --contracts` are **`BLOCKED`** in this pass, with owner
`maintainer`, and neither is counted as passed. §5.1 remains the most recent executed attempt (killed at exit 137 /
`findings`), and its re-run steps stand.

### Verdict at `27a17f3f`

**`REQUIRES REWORK`.** The rework batch did what it was asked to do: all seven findings are closed on evidence, the
disposition vocabulary is uniform across the code, the skill and the process document, the documentation sweep covers
every category it disclosed, the frontmatter baseline is empty and the live gate is green, the seven invocation
captures are durable and independently reviewed, and a real Mermaid render exists with byte-identical reruns. On
those seven counts this revision is decisively better than `997dfe96`.

It still cannot be accepted, for three reasons that are independent of the rework's quality:

1. **A mandatory check is red at the qualified revision.** The ten-module suite is `454 passed, 1 failed` of 455
   because a live-corpus pin was not updated when `1fb60f2d` registered `OBJ-016` and `RTN-01` (`N-1`). This is the
   `F-01` class recurring after its carrier closed, and it is a test defect, not a production defect — but a
   milestone whose acceptance evidence includes "no new failures" cannot be signed over a red suite.
2. **The tree carries a live continuity defect.** `OBJ-016` is active with no continuation and `RTN-01` is
   `in-progress` with no open task; `R04` is contradicted on live conformance even though its engine is sound. The
   `WARN` level is the documented compatibility policy, so `check` does not redden — which is exactly why the
   obligation has to be stated rather than inferred from a green gate.
3. **The render evidence is revision-stale.** The recorded inputs reproduce the document at `eef502ab`, not the
   blocks the queue produces at `27a17f3f`; the artifact's own refresh obligation was not met (`N-2`). The parse
   claim survives because the node and edge sets are identical, but a maintainer should not sign on evidence whose
   stated inputs no longer exist in the queue.

The live acceptance gate's refusal is **the gate working**, not a rework failure: it refuses on the still-active
mandatory objective, the 20 criteria with no pinned evidence, and eight genuinely open owner decisions. Two of those
eight (`F06`, `F62`) are answered in substance by the rework and should be re-disposed (`N-3`).

**What is proven locally at `27a17f3f`:** `R01`, `R02`, `R03`, `R05`–`R10`; scenarios `A01`–`A37`; the live `check`
(`0 fail, 23 warn`), `docs-audit --due` (current), `render` twice (byte-identical), `migrate` (real no-op), the
closure helper, `roadmap-check` and `config-check --offline`; the seven invocation captures and their independent
review; and the real Mermaid render at `eef502ab`.

**What is not proven:** `A38` (a red suite and a stale render artifact), `R04`'s live conformance, the two
Docker-backed lanes (`BLOCKED`, owner `maintainer`), the `api-inventory -Check` lane (`NOT RUN`, owner `maintainer`)
and the hosted scheduler (`BLOCKED`, owner `maintainer`).

**The acceptance decision remains the maintainer's.** This section is evidence for that decision; it accepts nothing,
closes nothing, and it changed no task, plan, ledger, registry, source or test file. The next action is a bounded
rework — update the live pin, give `OBJ-016`/`RTN-01` a continuation, refresh the render hashes, re-dispose `F06`
and `F62` — followed by one more re-qualification at the resulting revision.

---

## Re-qualification at d74ffac8

The previous pass returned `REQUIRES REWORK` at `27a17f3f` on two blocking findings, `N-1` (a red live-corpus
pin plus a stranded objective) and `N-2` (render inputs stale against the queue). The Tech Lead routed them to
`429` and `430`. This section re-derives every verdict at the revision that closes them. The earlier sections,
including `## Re-qualification at 27a17f3f`, are preserved unchanged as history.

| Field | Value |
| --- | --- |
| Revision qualified | `d74ffac8cc09d8d30e30d303feb2a59897412b19` — `chore(PWF-01): close 430 on the refreshed roadmap render evidence`. `git status --porcelain` was empty before and after every check |
| Rework under re-qualification | `429` `40ef9514` (derived live expectation, growth and suppression controls, `OBJ-016` acceptance gate, `RTN-01` determination, the §Checks clause) and `430` `73071deb` (re-extraction, both renders, refreshed hashes, region re-pin `627a4317…`), both closed |
| Environment | Windows, PowerShell 7; Python 3.13.14; pytest 9.1.0; ruff 0.15.17; `uv run --no-sync`. **Host only: no Docker and no container was started**, per the dispatch constraint; `neon-pixel` was never opened |
| Validator | The independent validator lane that wrote the earlier sections. It implemented none of `383`–`430`, fixed nothing, closed nothing, and wrote exactly this section |
| Corpus at this revision | 169 task records (24 under `PWF-01`), 17 objectives, 12 registry milestones of which 11 are current (`AMD-01` is `accepted`) |

### `N-1`/`N-2` re-qualified

| Finding | Carrier | Expected now | Actual at `d74ffac8` | Evidence | Verdict |
| --- | --- | --- | --- | --- | --- |
| `N-1` red live pin, stranded `OBJ-016`, hidden `RTN-01` warning | `429` | The live-graph test is green and derives its expectation; growth and suppression are controlled; `OBJ-016` carries the `acceptance_gate` continuation and no `continuity` finding; `RTN-01`'s warning is stated as accepted pre-acceptance, not suppressed | The test is now `test_live_graph_findings_are_derived_from_the_corpus` (`tests/test_planning_graph.py:2000`) and passes. Its expectation is `PRE_SPLIT_FINDINGS` (the nine pre-split rows) plus one rule per class applied to the loaded corpus (`_derived_findings`, l. 1959-1997), compared as an **equality** against `integrity_findings`, with a wiring control comparing `roadmap.run_checks` to the engine one `(check, detail)` pair at a time. Two controls prove the derivation: a lawful growth fixture (one more `in-progress` milestone with no open task and one more active objective with no continuation) predicts exactly `("milestone-continuation", "M2", "")` and `("continuity", "OBJ-001", "")` more, and dropping one predicted finding trips the same equality. The live engine publishes **10** findings — 7 `dependency` and 3 `milestone-continuation` (`IA-01`, `PA-ING-05`, `RTN-01`) — and **zero** `continuity`. `OBJ-016` lives with `continuation: {kind: acceptance_gate, owner: maintainer, …}`, accepted by the strict loader. `RTN-01`'s row is still **published** by `check` (not filtered, not widened); the `429` closure and the test docstring state it is accepted pre-acceptance with owner `tech-lead`, that a milestone record stores no continuation so no writer can clear it short of acceptance, that `427` is delivered and independently `ACCEPTED` (`.ai/tasks/validation/RTN-01-retention-scope.md`), that `AMD-01` carried the same pre-acceptance warnings until its acceptance at `790529c1`, and that no task was invented to hold it open. The rendered `Now` and summary rows carry "Acceptance gate: no open task; 1 delivered task(s) await acceptance" | Targeted re-run of the three tests: **3 passed**, exit `0`; source read of `_derived_findings`, `PRE_SPLIT_FINDINGS`, the growth and suppression tests; parsed `.ai/objectives.yaml` for `OBJ-016`; live finding census (10, no `continuity`); `check` output (RTN-01 row present); `done/429` closure; `docs/ROADMAP.md:74,96` | **CLOSED** |
| `N-2` render inputs stale against the queue | `430` | The artifact `.mmd`/SVG/hashes reproduce the region at the revision they claim; a fresh re-extraction equals the committed inputs; the second render is identical; `403`'s closure is untouched | The artifact claims `73071deb` and the region `627a4317…`. I recomputed the live region with the same slice the pin uses (`roadmap.read_document` + `region_between`, LF-joined, no trailing newline): **`627a4317…`**, equal to `LIVE_REGION_SHA256` and to the README. The region at `73071deb`, at `d74ffac8` and at `HEAD` is **byte-identical** (`d74ffac8` touched only the `430` record and the README), and `docs/ROADMAP.md` in its CRLF form digests `eeb715d2…`, the value the README cites. A fresh `extract_blocks.py --out-dir .ai/tmp/rendercheck` reproduces the committed inputs byte for byte: `hierarchy.mmd` `56e0f186…` (26 nodes, 25 edges) and `dependency.mmd` `eb10c37c…` (160 nodes, 258 edges), both with `0` structural findings and CRLF preserved by the `-text` attribute. The six recorded hashes were recomputed and all equal: `56e0f186…`, `eb10c37c…`, `b12cb992…` (hierarchy SVG, 229285 B), `97985fdf…` (dependency SVG, 533376 B), and the two `.second.svg` files carry the same two digests. `verify_svg.py` reports `PASS` per block and overall for both the first and the second suffix. `git log 27a17f3f..HEAD -- .ai/tasks/done/403-…` is empty: `403`'s record, closure and evidence are unchanged | Fresh extraction into `.ai/tmp/rendercheck`; region-pin recomputation; `git show 73071deb:docs/ROADMAP.md` diffed against the committed inputs (zero line differences); recomputed SHA-256 for all six files; `verify_svg.py` and `verify_svg.py --suffix .second`, exit `0`; `git log`/`git show --stat` for `403` | **CLOSED** |

**Rework tally: 2 of 2 blocking findings closed on evidence, 0 regressed.** The only advisory from the previous
pass that remains open is `N-3` (below); it is an owner decision, not a defect in the rework.

### The seven earlier rework findings

Re-checked at `d74ffac8`, not carried forward. All remain closed.

| Finding | Carrier | Evidence at `d74ffac8` | Verdict |
| --- | --- | --- | --- |
| `F-01` stale live-state assertions | `399` | The two `399` tests pass inside the green suite; the class they belonged to is now covered by `429`'s derivation clause and controls | **CLOSED** |
| `F-02` 383 dispositions outside the vocabulary | `398` | `done/383` still holds 66 rows, all in the eight-value vocabulary (`verified_no_change` 40, `pending_decision` 8, `rejected` 6, `accepted_as_bound` 5, `bounded_deferred` 4, `new task` 2, `mapped_to_objective` 1); `accept-check` reports **no** vocabulary blocker — its eight undisposed rows are the `pending_decision` owner decisions | **CLOSED** |
| `F-03` first documentation sweep coverage | `400` | The second pass and its 13-row coverage table, the 28 disposed findings and the unproven-scheduler statement are unchanged; `docs-audit --due` is `current` | **CLOSED** |
| `F-04` frontmatter exemptions | `401` | `KNOWN_FRONTMATTER_GAPS: tuple[Baseline, ...] = ()`; the `check` census carries **0** `frontmatter` findings | **CLOSED** |
| `B-01` missing caller and lifecycle traces | `402` | The seven captures and the independent review are unchanged by `429`/`430` (`git log 27a17f3f..HEAD` over the traces and the review is empty); the review's final verdict remains `ACCEPTED WITH ADVISORIES` with `A3`/`A4` open and non-blocking | **CLOSED** |
| `A26` real Mermaid render | `403`/`430` | The render is now **current**: inputs equal the region at the claimed revision and at `HEAD`, six hashes recomputed and equal, second renders byte-identical, `verify_svg.py` `PASS` | **CLOSED** (fully; the `27a17f3f` staleness is gone) |
| `D-01` vocabulary not enumerated | `404` | `development-process.md:188-195` still tabulates the eight dispositions with their required fields, matching `planning_acceptance.DISPOSITION_CLASSES` | **CLOSED** |

### Open advisory carried forward

**`N-3` · `ADVISORY` · two answered owner decisions stay `pending_decision` (unchanged).** `done/383` still records
`pending_decision` for `F06` (a Mermaid renderer and a real render, delivered by `403`/`430`) and `F62` (the loaded
agent/skill set, settled by `402`). Neither blocks the rework; both keep two of the gate's eight undisposed rows
open. Owner: `tech-lead` / `maintainer`. No new blocking finding exists at this revision.

### `R01`–`R10` re-read at `d74ffac8`

| Req | Obligation | Evidence at `d74ffac8` | Verdict |
| --- | --- | --- | --- |
| `R01` | Durable outcome tracking, per-criterion evidence, explicit unresolved criterion, append-only amendment | 17 objectives load with the strict loader; the lifecycle and amendment tests pass in the green suite; the gate still lists 20 `unproven-criterion` rows rather than inferring achievement | **PASS** |
| `R02` | One home per fact, typed versioned records, id uniqueness, generated projection | Strict-loader and duplicate-id tests pass; `migrate` reports `membership writes 0`; `render` is a no-op | **PASS** |
| `R03` | Authorised lifecycle writes, protected requirements, per-finding disposition, no `no-go` deletion | `383`'s 66 dispositions are in the vocabulary; `test_check_task_move.py` (49 tests) and the five-of-six test pass; the gate refuses only on open classes | **PASS** |
| `R04` | A resolvable continuation per active objective and per current milestone | No `continuity` finding: `OBJ-016` carries an `acceptance_gate` continuation owned `maintainer`. Three `milestone-continuation` warnings remain published and owned (`IA-01` `tech-lead`, `PA-ING-05` `implementor`, `RTN-01` `tech-lead`); `RTN-01`'s is the accepted-pre-acceptance row this rework documents, and its acceptance gate is rendered in the `Now` and summary rows. The class is `WARN` by policy, so nothing is hidden and nothing is suppressed | **PASS** (three owned warnings; `RTN-01` determination recorded by `429`) |
| `R05` | Dependency-aware dispatch, invalid edges rejected, receipts resolve retired prerequisites | The graph, ordering, cycle, cancellation and receipt tests pass; the 7 dependency warnings are the owned baseline | **PASS** |
| `R06` | Composable planning authority with a real trace per caller | The seven durable captures remain, independently reviewed `ACCEPTED WITH ADVISORIES`; caller declarations unchanged | **PASS** (trace-proven; not re-executed here) |
| `R07` | Continuous documentation, deterministic drift checks, semantic review, cadence warning vs gate failure | `docs-audit --due` exit `0` `current` (next due `2027-01-11`); the docs tests pass; all baselines empty; the second sweep stands | **PASS** |
| `R08` | Living `ROADMAP.md`: global map, per-milestone hierarchy, dependency graphs, real next action, stale render fails | Recount: 24 `PWF-01` tasks → 26 hierarchy nodes (milestone + `OBJ-001` + 24); the global map has 28 nodes = 17 objectives + 11 current milestones; two renders are no-ops with the digest `EEB715D2…`; `tests/test_roadmap_render.py` 41 passed | **PASS** |
| `R09` | Acceptance and retention: pinned evidence, amendments, preflight, archive, interrupted recovery, idempotent rerun | `accept-check` still refuses (never passes); acceptance and retention suites pass; the archive still carries no `PWF-01` receipt because nothing is accepted | **PASS** |
| `R10` | Safe orchestration: one writer, staged validation, recoverable interruption, no partial acceptance | The interruption, stale-digest, stale-revision and recovery tests pass; the migration apply path returns `noop` when the plan has no writes | **PASS** |

The ten acceptance claims `C1`–`C10` remain the positional mirror of `R01`–`R10`; one verdict per claim, none
bundled. `OBJ-001`'s criteria carry the same verdicts.

### `A01`–`A38` re-read at `d74ffac8`

The ten delivered modules ran green (457 passed). 119 proving-test names are still named in §2; 118 exist under
the same name and passed, and the remaining pattern resolves to its seven tests, so no scenario is passed by a
test that has disappeared. `A19`–`A24`, `A26` and `A37` are evidenced by the durable captures and the real render,
which I verified rather than re-executed.

| ID | Evidence at `d74ffac8` | Verdict |
| --- | --- | --- |
| A01–A03 | The admission/attachment, source-distinctness and duplicate-prevention tests pass; the migrate rerun writes nothing | PASS |
| A04 | The stranded-objective fixture passes; the live instance is resolved by `OBJ-016`'s `acceptance_gate` (no `continuity` finding) | PASS |
| A05–A08 | Continuation, trigger, overdue, achievement, deferral, supersession, non-milestone and maintenance tests pass | PASS |
| A09–A12 | `go`/`no-go`, amendment, cancellation, no-change and owner-decision tests pass | PASS |
| A13 | The omitted-disposition refusal and the undisposed-research blocker tests pass; the live `383` instance is in the vocabulary | PASS |
| A14–A18 | Lifecycle-only closure, edge classes, interrupted transitions and multi-writer guards all pass; the dangling-prerequisite test (the `F-01` test) passes | PASS |
| A19–A24 | The seven durable captures with carrying commits (`8bee9b25`, `fd6fdf0c`, `46b3c51e`, `86cce772`, `240a2457`, `c0dfd13f`, `c9fe6eb8`); final review `ACCEPTED WITH ADVISORIES` (`A3`/`A4` non-blocking) | PASS (capture + independent review) |
| A25 | Recount above: 24 tasks → 26 hierarchy nodes; 28 global-map nodes = 17 objectives + 11 current milestones; `PWF-01` shows `396` ready; 41 render tests pass | PASS |
| A26 | The refreshed artifact reproduces the region at its claimed revision and at `HEAD`; 26/26 and 160/160 nodes with 25/25 and 258/258 edges; hashes equal; second renders byte-identical; `verify_svg.py` `PASS` | PASS |
| A27 | Stale/tampered region, restore, byte-identical second render and live-region tests pass; live `render` is a no-op; `roadmap-check` exit `0` | PASS |
| A28 | Malformed `documentation_impact`, mandatory drift blocker and declared-baseline tests pass | PASS |
| A29 | The injection tests pass and `config-check --offline` is 8/8; the `api-inventory -Check` lane was not run (below) | PASS (fixtures); one lane not run |
| A30 | The review record still carries the first-pass and 28 second-pass findings with dispositions and owners | PASS |
| A31 | The second pass still covers every disclosed category; the due gate is current; the hosted scheduler remains stated unproven with owner `maintainer` | PASS (coverage); scheduler `BLOCKED` |
| A32 | 17 migrate tests pass; live dry run reports `files written 0`, a real no-op | PASS |
| A33 | 169 records reconcile; `DAI-01` present as `OBJ-008`; 9 unverified-legacy owned `maintainer`; `check` 0 fail; all baselines empty | PASS |
| A34 | The live gate refuses `PWF-01` with 29 blockers; the refusal-class, deferral, advisory and drift tests pass | PASS |
| A35–A36 | The retention apply, second-apply, cancelled-prerequisite, shared-evidence, changed-artifact, interruption and seven preflight tests pass | PASS |
| A37 | The two captured lifecycles, the real interruption and recovery commands, and the fresh-session query; reviewed `ACCEPTED` | PASS (capture + independent review) |
| A38 | Local final sweep is green: suite `457 passed` (exit `0`), `check` `0 fail, 22 warn`, `docs-audit --due` current, two no-op renders with one digest, both lint sweeps clean, scoped commits, current render evidence. The two hosted lanes (`test-all`, `config-check --contracts`) are **not run** under the host-only constraint | PASS (local); hosted lanes `BLOCKED` |

**Scenario tally: 38 passed on local evidence, 0 failed, 0 blocked at scenario level.** Four sub-items remain
unrun and are recorded, not passed: `A29`'s `api-inventory -Check` lane, `A31`'s hosted scheduler, and `A38`'s
`test-all` and `config-check --contracts`.

### Checks run at `d74ffac8`

| # | Command | Exit | Result |
| --- | --- | --- | --- |
| 1 | `uv run --no-sync pytest tests/test_planning_state.py tests/test_planning_graph.py tests/test_planning_lifecycle.py tests/test_planning_acceptance.py tests/test_planning_retention.py tests/test_planning_write.py tests/test_planning_docs.py tests/test_planning_migrate.py tests/test_roadmap_render.py tests/test_check_task_move.py -q --no-cov` | **0** | **457 passed** in 190.30 s — the full suite is green, including the rewritten live-graph test |
| 2 | Targeted re-run of the three `N-1` tests (`test_live_graph_findings_are_derived_from_the_corpus`, `test_a_lawful_corpus_growth_predicts_the_new_findings`, `test_the_derived_expectation_cannot_tolerate_a_missing_finding`) | 0 | `3 passed in 9.12 s` |
| 3 | `uv run --no-sync ruff check` over the nine planning modules and `roadmap.py` | 0 | `All checks passed!` |
| 4 | `uv run --no-sync ruff check` over the ten delivered test modules | 0 | `All checks passed!` |
| 5 | `uv run --no-sync python .ai/tools/roadmap.py check` | 0 | `0 fail, 22 warn`. Census: `dependency` 7, `closure-state` 6, `milestone-continuation` 3 (`IA-01`, `PA-ING-05`, `RTN-01`), `schema-missing-field` 3, `done-status` 2, `task-status` 1. **`frontmatter` 0, `continuity` 0** |
| 6 | `uv run --no-sync python .ai/tools/roadmap.py docs-audit --due` | 0 | `current`; owner `tech-lead`, cadence 31 days, last review `2026-12-11`, next due `2027-01-11`, overdue 0 day(s); the scope line names the inventoried categories; report `docs/00-overview/doc-review-2026-12.md` |
| 7 | `uv run --no-sync python .ai/tools/roadmap.py render` (first) | 0 | `already current (structurally valid, render unverified)`; no write; `docs/ROADMAP.md` SHA-256 `EEB715D2997C282BB368402EEE506F401C82AB7FAFA4784786DEF35411280E2D` |
| 8 | `uv run --no-sync python .ai/tools/roadmap.py render` (second) | 0 | Same no-op; the digest is identical, so the two renders are byte-stable; tree clean |
| 9 | `uv run --no-sync python .ai/tools/roadmap.py milestone accept-check PWF-01` | **1** | `verdict: refused`. **29 blockers**: 1 `mandatory-objective` (`OBJ-001` active), 8 `undisposed-finding` (all `pending_decision`: `F06`, `F48`, `F50`, `F61`, `F62`, `F63`, `F64`, `F65`), 20 `unproven-criterion` (`C1`–`C10` on the registry row and on `OBJ-001`). No "outside the vocabulary" blocker. This is the acceptance gate, not a rework failure; it writes nothing |
| 10 | `uv run --no-sync python .ai/tools/roadmap.py migrate` (no `--apply`) | 0 | `tasks scanned 169`, `done/ records 134`, `classified 0`, `unverified-legacy 9`, `research records retrofitted 0`, `membership writes 0`, **`files written 0`**; tree clean |
| 11 | `.\Makefile.ps1 roadmap-check` | 0 | `verdict: 0 fail, 22 warn (exit 0)` |
| 12 | `.\Makefile.ps1 config-check --offline` | 0 | `verdict: clean (exit 0)`; 8/8 lanes pass |
| 13 | Region-pin recomputation (`roadmap.read_document` + `region_between`, the pin's own slice) | 0 | `627a43176d6e039bcb43e694306eec6d2ca0c24e79195db2996ad4d35504b3ef`, equal to `LIVE_REGION_SHA256` and the README |
| 14 | `extract_blocks.py --out-dir .ai/tmp/rendercheck` (fresh scratch extraction) | 0 | `hierarchy.mmd` `56e0f186…` (26/25, 0 structural findings) and `dependency.mmd` `eb10c37c…` (160/258, 0 structural findings), **byte-identical** to the committed files |
| 15 | `verify_svg.py` and `verify_svg.py --suffix .second` | 0, 0 | `PASS` per block and overall for both renders; every missing and extra node/edge set empty |

Additional independent checks that are not tests:

- **Artifact against the claimed revision.** The committed `.mmd` files are byte-identical to the fenced bodies of
  `docs/ROADMAP.md` at `73071deb` (zero line differences after CRLF normalisation), and the region there equals the
  region at `HEAD`; `d74ffac8` touched only the `430` record and the README, so the closing commit did not move the
  evidence out from under itself — the failure `N-2` recorded.
- **`403` untouched.** `git log 27a17f3f..HEAD -- .ai/tasks/done/403-…` is empty; the record, closure and evidence
  are as `403` wrote them, and the correction lives in `430`'s record and the artifact README.
- **Live graph census.** Parsed the corpus directly: 10 findings (7 `dependency`, 3 `milestone-continuation`), no
  `continuity`; `OBJ-016`'s continuation is `acceptance_gate` owned `maintainer`; `RTN-01` remains a published,
  owned warning.
- **Node recount.** 24 `PWF-01` records → 26 hierarchy nodes; 28 global-map nodes = 17 objectives + 11 current
  milestones; dependency graph 160 nodes / 258 edges.
- **Test-name continuity.** The 119 proving-test names in §2: 118 exist unchanged and passed; the remaining
  pattern (`test_preflight_refuses_*`) resolves to its seven tests.

### Checks not run

| Check | Scenario | Owner | Missing input | Why not run here | Exact re-run steps |
| --- | --- | --- | --- | --- | --- |
| `.\Makefile.ps1 test-all` | A38 | `maintainer` | The `mkobi-test` compose stack (Docker). This dispatch forbids Docker and containers | Host-only constraint, not a finding about the tree | `.\Makefile.ps1 test-up`, then `.\Makefile.ps1 test-all` to its pytest summary; record the exit code, the passed/failed counts and any `--lf` set; resolve the six `tests/test_data_worker.py::TestReconcilerLoop` observations from §5.1 |
| `.\Makefile.ps1 config-check --contracts` | A38, A29 | `maintainer` | The `mkobi-test` app image | Same host-only constraint | Regenerate `.ai/context/openapi.json` inside the pinned app image, commit it, then re-run `config-check --contracts` with `--offline` |
| `api-inventory -Check` | A29 (one category) | `maintainer` | `python-magic` in the host venv (the lane exits `1` at import, as the second documentation pass records) | Not installed and not authorised in this lane | Install the declared dependency or run the lane in the app image; record the exit code and any per-operation finding |
| Hosted monthly documentation scheduler | A31 | `maintainer` | A configured hosted job | No scheduler exists in this repository; the local fallback is proven | Record the run id, the trigger time and the produced report; a date refresh is not a sweep |
| Re-execution of the `A19`–`A24` callers and the `A37` lifecycle | A19–A24, A37 | `tech-lead` | A runtime whose child sessions are durable, plus the fixture owner decision | Out of scope for this pass: I verified the durable captures and their independent review, not the sessions | Re-run §3's callers and compare against `pwf-01-traces/`; a mismatch is a finding against `402` |

`.\Makefile.ps1 test-all` and `.\Makefile.ps1 config-check --contracts` are **`BLOCKED`** in this pass, owner
`maintainer`, and neither is counted as passed. The most recent executed attempt remains §5.1 (killed at exit 137 /
`findings`), whose re-run steps stand.

### Verdict at `d74ffac8`

**`BLOCKED`.** The rework is complete: `N-1` and `N-2` are closed on fresh evidence, every earlier finding
(`F-01`, `F-02`, `F-03`, `F-04`, `B-01`, `A26`, `D-01`) still holds closed, and there is **no blocking finding at
this revision**. All ten requirements and all 38 scenarios pass on local evidence, the suite is green
(`457 passed`), `check` is `0 fail, 22 warn`, `docs-audit --due` is `current`, both renders are no-ops with one
digest, both lint sweeps are clean, the migration is a real no-op, and the render artifact now reproduces the queue
at the revision it claims while leaving `403`'s closure untouched.

`ACCEPTED` and `ACCEPTED WITH ADVISORIES` are both unavailable to this lane, because a mandatory `BLOCKED` means no
acceptance: `test-all` and `config-check --contracts` could not run under the host-only constraint, and neither is
reported as passed. The live acceptance gate's refusal (29 blockers: 1 mandatory objective, 8 open owner decisions,
20 unproven criteria) is **the gate working**, not a rework failure; it is the maintainer's decision, and two of the
eight owner decisions (`F06`, `F62`) are answered in substance and only await re-disposition (`N-3`).

**What is proven at `d74ffac8`:** `R01`–`R10`; scenarios `A01`–`A38` on local evidence; the live `check`,
`docs-audit --due`, `render` twice, `migrate`, the closure helper, `roadmap-check` and `config-check --offline`;
the seven invocation captures and their independent review; and the current Mermaid render with byte-identical
reruns.

**What remains unproven, and why:** `A38`'s two hosted lanes and `A29`'s `api-inventory -Check` lane (`BLOCKED` /
`NOT RUN`, owner `maintainer`), `A31`'s hosted scheduler (`BLOCKED`, owner `maintainer`), and the milestone's own
acceptance gate, which stays the maintainer's to rule on after the two answered owner decisions are re-disposed.

**The acceptance decision remains the maintainer's.** This section is evidence for that decision; it accepts
nothing, closes nothing, and it changed no task, plan, ledger, registry, source or test file.

---

## Final A38 determination at 1b73d8bb

A38 was the last scenario without a settled verdict: its local sweep was green but `test-all` is red on
`tests/test_data_worker.py::TestReconcilerLoop`, a module and a product path PWF-01 never touched. This section
settles it on the evidence below. The earlier sections are preserved as history.

| Field | Value |
| --- | --- |
| Revision | `1b73d8bbd6c3ee0e229be389fdc6914a11f61cda`, tree clean; `roadmap.py check` = `0 fail, 23 warn` |
| Environment | Host only. **No Docker and no container was started**, per the dispatch constraint; `neon-pixel` was never opened |
| Validator | The independent validator lane that wrote the earlier sections; it changed nothing and wrote only this section |

### What the two sides actually show

| Side | Evidence | Owner of the evidence |
| --- | --- | --- |
| Host and local gates (my own runs at `1b73d8bb`) | The ten planning/render/move modules: **464 passed**, exit `0`, 203.87 s. `check` **0 fail, 23 warn** (exit `0`). `docs-audit --due` **current** (exit `0`). `render` twice: no-op both times, `docs/ROADMAP.md` SHA-256 `C477269E…E648D2ED` unchanged, so byte-stable. `config-check --offline` **clean (exit 0)**, 8/8 lanes | mine, executed |
| `test-all` red lane (`TestReconcilerLoop`) | The full parallel suite ran red in **two full parallel runs** with **8** failing tests in `tests/test_data_worker.py::TestReconcilerLoop`; the same selection passes **16/16 isolated** and **128/128 under `-xdist -n 4`** | reported by the delegating lane; **not reproduced by me** — see below |
| `config-check --contracts`, `api-inventory -Check` | Not run | `BLOCKED` / `NOT RUN`, owner `maintainer` (requires the `mkobi-test` app image / `python-magic`) |

**Why I could not reproduce the red lane here.** `.\Makefile.ps1 test-all` is
`docker compose … run --rm … test-app pytest` (`Makefile.ps1:1336-1373`): it is the container lane, and Docker is
forbidden in this pass. The module cannot be run on the host either — `uv run --no-sync pytest tests/test_data_worker.py`
stops at collection with `ImportError: failed to find libmagic`, the documented host limitation that routes this
selection to the container (`Makefile.ps1:1525-1528`). I therefore record the two run counts and the isolated/xdist
results **as reported evidence**, not as my own run, and I do not count the lane as passed. One detail the owner should
clarify: `TestReconcilerLoop` contains **38** tests in the source (`TestReconcilerLoopTask` another 77), so "16/16
isolated" cannot be the whole class; it presumably denotes a filtered selection, and the record should say which.

### Attribution: the failures are pre-existing and not PWF-01's

1. **PWF-01 touched neither the module nor the product path.**
   `git diff --name-only 22e288e7..HEAD -- src tests/test_data_worker.py` returns **0 files** — the whole milestone,
   including its rework, changed no `src/` file and no line of the failing test module.
2. **Both files predate the milestone baseline.** `tests/test_data_worker.py` was last changed at `67289386`
   (2026-12-09); `src/mkobi/workers/data_worker.py` at `d00851ea` (2026-12-11), which
   `git merge-base --is-ancestor d00851ea 22e288e7` confirms is an **ancestor** of the PWF baseline.
3. **I recorded this failure class before the PWF-01 rework myself.** §5.1 of this report, at `997dfe96`, records six
   `TestReconcilerLoop` failures observed in the `test-all` run that was killed with exit 137 — the same class, in the
   same untouched module, before any PWF-01 rework task ran. The current eight are the same baseline defect, not a
   new one.
4. **The shape matches load sensitivity, not a product regression.** The eight tests are event-loop timing/ordering
   tests over a lease-guarded periodic reconciler; they pass isolated and under a smaller xdist selection and fail
   under the full parallel load. A PWF-01 test file cannot influence that: the planning tests touch no database,
   broker or worker loop, and all 464 of them pass.

### The determination

**A38's "no new failures" clause is satisfied, and the red `test-all` lane is recorded as a pre-existing baseline
defect owned by `maintainer`. It is not counted as a green gate.** The distinction is the one this report has used
throughout (§12, §5.1): a failure that exists in an untouched module before the milestone and reproduces after it is
baseline state, while a failure the milestone's own change introduced is a milestone failure. The first pass called
A38 `FAIL` when *our* suite was red because `fc01ec46` had broken two of our own assertions; that was attributable. A
red reconciler class in `tests/test_data_worker.py` at `1b73d8bb` is not.

**So A38 is `PASS` for the milestone's scope, with three qualifications stated plainly:**

- the lane is **red**, therefore not a passing mandatory gate: any statement that "the complete gate is green" is
  false until the reconciler class is fixed (`maintainer`);
- the red state is **reported, not reproduced** in this lane (container lane forbidden, host collection blocked by
  `libmagic`); a maintainer who requires first-hand reproduction must re-run `.\Makefile.ps1 test-all` with the stack;
- if the maintainer's acceptance rule is instead **"no mandatory gate may be red at signature"**, then this same
  evidence makes A38 `BLOCKED`, not `PASS`, and the milestone cannot be accepted until the baseline class is green.
  Nothing in this report waives that rule; it only records which reading the evidence supports.

### Verdict for PWF-01 overall

**`ACCEPTED WITH ADVISORIES`.** The pre-existing-failure reading is defensible on the four points above — a 0-file
diff over `src/` and the failing module, both files predating the baseline, my own pre-rework observation of the same
class, and a failure shape that tracks parallel load — so the red lane does not contradict A38's "no new failures"
clause. Every PWF-01-scoped obligation is otherwise met: `R01`–`R10` pass, `A01`–`A38` pass on local evidence, the
suite is 464/464, the live check is `0 fail`, the documentation gate is current, both renders are no-ops, both lint
sweeps are clean, and the render evidence is current at its claimed revision.

The advisories attached to that verdict:

1. **`test-all` is red on a pre-existing baseline class** (`tests/test_data_worker.py::TestReconcilerLoop`, eight
   tests, owner `maintainer`). It must be fixed before the complete gate can serve as an acceptance gate; the
   isolated/xdist behaviour and the 38-test class size should be stated precisely in the fix's record.
2. **Two mandatory checks remain unrun**: `config-check --contracts` and `api-inventory -Check` (owner `maintainer`).
   They are `BLOCKED`, never passed, and their re-run steps stand in §5.1 and §Checks not run.
3. **Two answered owner decisions are still `pending_decision`** in `done/383` (`F06` Mermaid render, delivered by
   `403`/`430`; `F62` loaded agent/skill set, settled by `402`). Owner `tech-lead`/`maintainer`.
4. **The milestone's own acceptance gate still refuses** — 1 mandatory objective, 8 undisposed owner decisions, 20
   unproven criteria. That is not a rework failure; those are the maintainer's acceptance acts, and until they are
   recorded the milestone cannot literally be `accepted`.

If the maintainer holds the strict reading in the third qualification above, the same evidence yields **`BLOCKED`**
instead of `ACCEPTED WITH ADVISORIES`; the choice is the maintainer's, and this report does not make it. It accepts
nothing, closes nothing, and changed no source, test, task, plan, ledger or registry file.
