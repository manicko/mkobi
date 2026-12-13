# AMD-01 - independent acceptance qualification

**Task:** `424` (`verification`, executor `validator`) · **Milestone:** `AMD-01` ·
**Objective:** `OBJ-015` · **Plan:** [99 - requirement amendment semantics](../plans/99-requirement-amendments.md)

| Item | Value |
| --- | --- |
| Target | The requirement-amendment mechanism delivered by tasks `415`-`423` and `425` |
| Scope | The eight `AMD-01` claims in `.ai/roadmap.yaml`, `OBJ-015`'s `C1`-`C8`, and the Product Owner's eight acceptance items, proven on fixtures, invocations and the live corpus |
| Baseline revision | `253edc92` (the pinned baseline plan 99 records) |
| Revision validated | `1a43bffdf3aa1fba4c1f767d33d402b406cc715c` (`docs(AMD-01): state the criterion-amendment contract once (423)`) |
| Branch / worktree | `worktree/mkobi-gentle-falcon-2da92fff` / `C:\py_dev\mkobi\.worktrees\gentle-falcon` |
| Tree state at dispatch and at hand-off | clean (`git status --porcelain` empty) |
| Environment | Windows (`win32`), Python 3.13.14, pytest 9.1.0, `uv run --no-sync`; **no container was started** |
| Container-only gates | not run by constraint, and no scenario below depends on one (see §5) |
| Validator identity | Independent validator subagent for task `424`; authored none of the mechanism, accepts nothing, writes only this report |
| Output of record | this report; one verdict |

The eight items below are the Product Owner's acceptance list, one row each. Every row names its
fixture or invocation and the delivered tests that prove it, and none is reported passed by prose. The
`OBJ-015` matrix in §3 is the same evidence read against the ledger's admitted criteria, so one verdict
per claim cannot disagree with the ledger.

## Verdict summary

**`ACCEPTED` at `86f06b1c`** (re-qualified; see §10). The first-revision verdict `REQUIRES REWORK` at
`1a43bffd` is kept as history in §1, §7 and §9. After the rework, all eight Product Owner acceptance
items pass on executed evidence at the re-qualified revision: the live-roadmap pin equals the
rendered region and the closure helper refuses a stale pin naming both digests (`F-01` closed); the
amendment `authority` is the instrument and `approved_by` is the role in the loader, the CLI and the
gate, over one role matrix in the leaf `planning_authority` (`F-02` closed). The seven items that
passed at the first revision were re-run at the new revision and still pass. The two consistency
advisories (`F-03`, `F-04`) and observation `F-05` remain non-blocking (§10.7). No scenario is
`BLOCKED`; the container-dependent gates excluded by the task's constraint are recorded in §10.6 with
owner `maintainer`. Nothing here is accepted by the validator: the acceptance decision remains the
maintainer's.

## 1. The eight Product Owner acceptance items

| # | Item | Fixture or invocation | Expected | Actual | Evidence | Verdict |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Unauthorised weakening refused at load **and** at the gate; a validator's `clarifies` accepted | `roadmap objective amend -Root <tmp fixture>` (propose/approve) plus the load and gate fixtures | A `weakens` whose approval is anything but the maintainer is refused at both layers; a `clarifies`/`strengthens` approved by a validator is accepted | Proposing a `weakens` with `--authority AM-1` → `refused [invalid-amendment] … only 'maintainer' may approve a weakening`, exit 1. Approve with no persisted proposal → `refused [missing-proposal]`, exit 1. Propose + approve with `--authority maintainer --approved-by maintainer` → `applied`, effective text moves while the admitted text stays. Load and gate tests below prove the validator-`clarifies` acceptance | §2.1; tests `test_weakening_approved_by_a_validator_is_refused`, `test_weakening_approved_by_the_maintainer_validates`, `test_a_weakening_approved_by_a_validator_is_refused_at_the_gate`, `test_a_clarification_and_a_strengthening_are_approved_by_the_validator`, `test_a_validator_approves_a_clarification_and_is_refused_a_weakening` | **PASS** |
| 2 | Stale evidence after an amendment | Gate fixtures; live corpus | Evidence fingerprinted to the admitted text does not satisfy the effective criterion; the row names the invalidating amendment; revalidation with a new fingerprint proves it | The admitted-text fingerprint is `BLOCKED`/`stale-evidence` naming the amendment (actor, date, classification, authority); a fingerprint-less row on an amended criterion is staled; a revalidated row proves beside the stale one; at load the row warns without failing; the live corpus reports no stale row | §2.2; `test_a_fingerprint_of_the_admitted_text_is_stale_after_a_strengthening`, `test_a_fingerprint_less_row_is_stale_once_the_criterion_is_amended`, `test_stale_evidence_names_the_amendment_that_invalidated_it`, `test_a_revalidated_row_proves_beside_a_stale_one`, `test_a_stale_evidence_row_loads_and_warns_without_failing`, `test_the_live_corpus_reports_no_stale_evidence` | **PASS** |
| 3 | Multiple sequential amendments | State and lifecycle fixtures | Two replacements on one criterion: effective is the last in ledger order, the admitted text is untouched, evidence must match the final effective text; two amendments sharing a date are not ordered by date | Two approved replacements yield the second as effective with the first kept in `replacements`; the admitted `statement` is unchanged; two entries with equal `date` resolve to the later list position; a proposal alone does not move the text; an ambiguous same-criterion/same-date/same-actor/same-rationale pair with different text is refused | §2.3; `test_the_last_replacement_is_effective_and_the_admitted_text_is_unchanged`, `test_replacements_sharing_a_date_are_ordered_by_the_ledger`, `test_a_proposed_replacement_does_not_move_the_effective_text`, `test_duplicate_replacements_of_one_criterion_are_refused`, `test_two_replacements_stay_ordered_and_the_second_is_effective` | **PASS** |
| 4 | Broken criterion references | `roadmap milestone accept-check -Root <tmp fixture> M1`; `roadmap check -Root <tmp fixture>`; gate/loader fixtures | A claim naming a missing objective or criterion is `BLOCKED` with `claim-reference`; a non-text claim is `claim-shape` | `[claim-reference] M1 blocked by C9 (accepts_when): the claim at position 1 of M1 references OBJ-001/C9, which no objective bound to M1 declares; next: …`, `verdict: refused (exit 1)`. A mapping claim yields `[FAIL] claim-shape: .ai/roadmap.yaml: milestone 'M1', claim 2: an acceptance claim must be one text string, and this is a dict - next: …`; the dict content is never echoed | §2.4; `test_a_broken_claim_reference_blocks_and_names_the_target`, `test_a_claim_referencing_an_undeclared_criterion_is_blocked_not_passed`, `test_a_mapping_claim_is_refused_without_printing_its_content`, `test_a_non_text_claim_is_refused_with_the_milestone_and_position`, `test_the_offending_value_is_never_echoed` | **PASS** |
| 5 | Duplicate claim elimination | Live corpus (`.ai/roadmap.yaml`) | All 75 live claims are references whose handle is not a prefix, suffix, substring or five-word run of the criterion; the anti-duplication test passes with no exemption | A read-only corpus probe counts **75** claims, all strings, all resolving to `OBJ-NNN/Cn` inside their own milestone; the anti-duplication test checks every handle against the effective statement for substring identity and a contiguous five-word run and asserts `checked == 75` with no skip/xfail/exemption | §2.5; `test_every_live_claim_is_a_reference_to_a_criterion_of_its_own_milestone`, `test_no_live_claim_duplicates_the_criterion_it_references`, `test_the_live_registry_reports_no_claim_shape_finding` | **PASS** |
| 6 | Roadmap replanning | `docs/ROADMAP.md` generated region; `roadmap render`; the documented `plan-tasks` contract; the superseded-acceptance fixture | An approved amendment appears in the generated amended-criteria section with admitted and effective text; a plan-changing amendment triggers the `plan-tasks` rule in the documented contract; acceptance against a superseded requirement is refused | `## Amended criteria` is present with `### OBJ-001/C8`, `Classification: clarifies`, `Authority: EB-1`, `Approved by: product-owner on 2026-12-12`, `Admitted: …`, `Effective: …`; two renders are byte-identical; the rule is stated at `docs/00-overview/development-process.md` §*Criterion amendments* and `.agents/skills/plan-tasks/SKILL.md` §*An approved amendment is an event*; a superseded requirement is refused as `stale-evidence` naming the amendment. **The module that governs this document is red** (`F-01`) | §2.6; `test_amended_criteria_section_shows_admitted_effective_and_authority`, `test_live_roadmap_renders_the_effective_criterion`, `test_amended_criteria_are_ordered_by_objective_then_criterion`, `test_stale_evidence_names_the_amendment_that_invalidated_it`; failing: `test_live_region_bytes_are_pinned_to_the_baseline` | **FAIL** (regression control, not the feature - `F-01`) |
| 7 | Backward compatibility | Live corpus vs `253edc92`; `roadmap check` | 15 objectives, the two legacy `scope` amendments and 176 task records validate unchanged; no admitted criterion text migrated; `check` is `0 fail, 29 warn` | 14 → 15 objectives, only `OBJ-015` added; **0** admitted-field differences on all 14 pre-existing objectives; 2 → 3 amendments (only the `R08` replacement appended, both legacy entries intact); 165 → 176 task files with **0** modifications or deletions of baseline records; `verdict: 0 fail, 29 warn (exit 0)` | §2.7 and §6; `test_live_corpus_loads_without_a_failure`, `test_live_task_count_matches_the_tree`, `test_the_live_ledger_keeps_its_two_legacy_amendments`, `test_live_corpus_finding_classes_are_the_declared_ones` | **PASS** |
| 8 | Retention safety | `planning_retention` fixtures | A milestone whose objective carries a replacement survives `accept_apply` with the amendment readable and both texts present; a disposal set containing the ledger or an unpinned evidence path is refused | `accept_apply` keeps `.ai/objectives.yaml` as both `objective-record` and `objective-amendment`, the ledger digest is unchanged, the amendment reloads, and the admitted/effective pair is readable; `cleanup_preflight` refuses a scope that deletes the ledger (`amendment-history`) and a replacement-cited path with no pinned evidence row (`amendment-evidence-unpinned`); an interrupted apply recovers; an unamended objective is retained as before | §2.8; `test_the_amendment_history_survives_an_accept_apply`, `test_a_claim_reference_still_resolves_after_cleanup`, `test_the_preflight_refuses_a_scope_that_deletes_the_amendment_ledger`, `test_the_preflight_refuses_an_unpinned_evidence_source_an_amendment_cites`, `test_the_amendment_history_recovers_after_an_interrupted_apply`, `test_an_objective_without_an_amendment_is_retained_as_before` | **PASS** |

**Tally: 7 PASS · 1 FAIL · 0 BLOCKED.**

> First-revision record at `1a43bffd`. §10.4 re-runs these items at `86f06b1c`; item 6 now passes.

## 2. Test map, by name (the delivered suites)

The mapping below is the one the brief asks for: each scenario against the tests that prove it. Every
test named here ran in the 265-test suite of §4 unless the row says otherwise.

### 2.1 Unauthorised weakening

- `tests/test_planning_state.py::test_weakening_approved_by_a_validator_is_refused` - load refusal.
- `tests/test_planning_state.py::test_weakening_approved_by_the_maintainer_validates` - maintainer accepted.
- `tests/test_planning_state.py::test_a_replacement_with_every_fact_validates` - the default fixture is a
  validator-approved `clarifies`, so the accepted case is the one the rest of the module builds on.
- `tests/test_planning_acceptance.py::test_a_weakening_approved_by_a_validator_is_refused_at_the_gate`
- `tests/test_planning_acceptance.py::test_a_replacement_recording_no_authority_is_refused_at_the_gate`
- `tests/test_planning_acceptance.py::test_a_clarification_and_a_strengthening_are_approved_by_the_validator`
- `tests/test_planning_acceptance.py::test_a_generic_scope_authorisation_clears_nothing`,
  `::test_a_criterion_named_scope_authorisation_clears_that_criterion_only` - the scope authorisation
  names its criterion.
- `tests/test_planning_lifecycle.py::test_a_validator_approves_a_clarification_and_is_refused_a_weakening`,
  `::test_the_maintainer_approves_a_weakening`, `::test_a_planner_cannot_approve_and_a_proposer_cannot_self_approve`,
  `::test_an_approval_without_a_proposal_is_refused`, `::test_the_approval_asks_the_one_authority_policy`.
- `tests/test_planning_acceptance.py::test_the_authority_policy_is_the_one_export_task_420_consumes` - one
  matrix, consumed by the gate and the CLI.

### 2.2 Stale evidence

- `tests/test_planning_acceptance.py::test_a_fingerprint_of_the_admitted_text_is_stale_after_a_strengthening`
- `::test_a_fingerprint_less_row_proves_an_unamended_criterion` (negative control)
- `::test_a_fingerprint_less_row_is_stale_once_the_criterion_is_amended`
- `::test_a_revalidated_row_proves_beside_a_stale_one`
- `::test_stale_evidence_names_the_amendment_that_invalidated_it` - also the superseded-requirement refusal.
- `tests/test_planning_state.py::test_a_stale_evidence_row_loads_and_warns_without_failing`,
  `::test_a_fingerprint_less_row_on_an_amended_criterion_warns_stale`,
  `::test_a_matching_fingerprint_on_an_amended_criterion_does_not_warn`,
  `::test_only_the_stale_row_warns_when_a_revalidation_sits_beside_it`,
  `::test_the_live_corpus_reports_no_stale_evidence`.

### 2.3 Sequential amendments

- `tests/test_planning_state.py::test_the_last_replacement_is_effective_and_the_admitted_text_is_unchanged`
- `::test_replacements_sharing_a_date_are_ordered_by_the_ledger`
- `::test_a_proposed_replacement_does_not_move_the_effective_text`
- `::test_duplicate_replacements_of_one_criterion_are_refused`
- `::test_the_fingerprint_survives_a_re_serialised_ledger` - a re-serialised ledger derives the same fingerprint.
- `tests/test_planning_lifecycle.py::test_two_replacements_stay_ordered_and_the_second_is_effective`,
  `::test_a_proposal_is_pending_and_moves_the_text_only_once_approved`,
  `::test_a_repeated_proposal_and_approval_append_nothing`.

### 2.4 Broken criterion references and claim shape

- `tests/test_planning_acceptance.py::test_a_broken_claim_reference_blocks_and_names_the_target` - four
  broken forms (legacy text, mislabelled, unknown criterion, unbound objective).
- `::test_a_claim_referencing_an_undeclared_criterion_is_blocked_not_passed`
- `::test_a_claim_naming_no_qualified_criterion_is_refused_across_objectives`
- `::test_a_mapping_claim_is_refused_without_printing_its_content`
- `::test_a_claim_reference_resolves_to_the_referenced_criterion_text` (positive control)
- `tests/test_planning_state.py::test_a_non_text_claim_is_refused_with_the_milestone_and_position`
  (parametrised: `dict`, `list`, `int`, `None`), `::test_the_offending_value_is_never_echoed`,
  `::test_a_refused_claim_leaves_the_milestone_row_loaded`, `::test_a_quoted_string_claim_passes`,
  `::test_the_strict_claim_type_refuses_a_non_text_item_directly`,
  `::test_live_corpus_reports_no_claim_shape_finding`.

### 2.5 Duplicate claim elimination

- `tests/test_planning_acceptance.py::test_every_live_claim_is_a_reference_to_a_criterion_of_its_own_milestone`
  (`seen == 75`).
- `::test_no_live_claim_duplicates_the_criterion_it_references` (`checked == 75`; substring test plus
  `_shares_five_words`, no exemption).
- `tests/test_planning_state.py::test_the_live_registry_reports_no_claim_shape_finding`.

### 2.6 Roadmap replanning

- `tests/test_roadmap_render.py::test_amended_criteria_section_shows_admitted_effective_and_authority`
- `::test_live_roadmap_renders_the_effective_criterion`
- `::test_amended_criteria_are_ordered_by_objective_then_criterion`
- `::test_amended_criteria_section_is_absent_without_an_amendment` (negative control)
- `::test_an_amendment_changes_only_the_section_and_the_objective_label`
- `::test_second_render_is_byte_identical_and_check_is_read_only`,
  `::test_live_region_is_current_and_idempotent`, `::test_live_check_reports_no_tree_failure`.
- `tests/test_planning_acceptance.py::test_stale_evidence_names_the_amendment_that_invalidated_it`.
- **Red:** `tests/test_roadmap_render.py::test_live_region_bytes_are_pinned_to_the_baseline` (`F-01`).

### 2.7 Backward compatibility

- `tests/test_planning_state.py::test_live_corpus_loads_without_a_failure`
- `::test_live_task_count_matches_the_tree`
- `::test_live_corpus_finding_classes_are_the_declared_ones`
- `::test_the_live_ledger_keeps_its_two_legacy_amendments`
- `::test_live_registry_and_ledger_load`, `::test_live_objective_ledger_has_ten_mandatory_criteria`,
  `::test_live_task_365_keeps_its_two_objectives`,
  `::test_live_corpus_holds_no_batch_and_keeps_its_tolerated_warnings`.
- `tests/test_planning_acceptance.py::test_the_r08_pair_is_the_admitted_text_plus_the_recovered_insertion`.

### 2.8 Retention safety

- `tests/test_planning_retention.py::test_the_amendment_history_survives_an_accept_apply`
- `::test_a_claim_reference_still_resolves_after_cleanup`
- `::test_the_preflight_refuses_a_scope_that_deletes_the_amendment_ledger`
- `::test_the_preflight_refuses_an_unpinned_evidence_source_an_amendment_cites`
- `::test_the_amendment_history_recovers_after_an_interrupted_apply`
- `::test_an_objective_without_an_amendment_is_retained_as_before` (negative control)

## 3. `OBJ-015` `C1`-`C8` matrix

| Criterion | What it promises | Evidence executed | Verdict |
| --- | --- | --- | --- |
| `C1` | Admitted text and stable id survive; an authorised replacement is an append-only amendment; the effective text is derived | `admitted` is `CriterionRecord.statement` and `effective_criterion` never writes it (`planning_state.py:1176-1216`); the derivation iterates the approved replacements in ledger order (`:1194-1209`); 0 admitted-field differences on the 14 pre-existing objectives; two renders and the live corpus agree | **PASS** |
| `C2` | Replacement is its own kind; `field` keeps one meaning; the record carries criterion, text, actor, date, rationale, classification and authority | `_amendment_refusals` refuses `field` beside a replacement (`planning_state.py:910-917`), refuses a replacement stored as a scope reduction (`:904-909`, `:991-997`), and requires state, classification, authority and the approval facts (`:918-961`); 8 dedicated schema tests | **PASS** |
| `C3` | Planner proposes; validator approves a clarification or stronger verification in scope; maintainer mandatory for a weakening, product-intent change, mandatory-scope expansion and obligation removal; a scope authorisation names its criterion | One matrix at `planning_acceptance.py:291-304`; the gate asks `may_approve` (`:1563`); the CLI asks the same function (`planning_lifecycle.py:1228-1239`); self-approval and absent authority refused; generic scope authorisation clears nothing | **PASS, with advisory `F-03`**: only `weakens` is reachable from recorded data, because no amendment field selects a change class and both call sites hard-wire `INSIDE_SCOPE` |
| `C4` | Evidence binds to the criterion revision or a deterministic fingerprint; prior evidence never satisfies an amended criterion | `criterion_fingerprint` is a pure whitespace-collapsed sha256 (`planning_state.py:1001-1011`); staleness is a gate `BLOCKED` and a `check` `WARN` (`:2235-2286`, `planning_acceptance.py:1294-1394`); the live corpus reports no stale row | **PASS** |
| `C5` | A claim references `OBJ-NNN/Cn` instead of copying it; milestone-wide criteria get stable ids; generated views resolve the effective text | 75/75 live claims are references that resolve inside their own milestone; the anti-duplication rule holds with no exemption; the renderer consumes `effective_criterion` and re-derives nothing (`planning_render.py:1055-1071`) | **PASS** |
| `C6` | An approved amendment triggers impact analysis and `plan-tasks` REPLAN where needed; acceptance against a superseded requirement is refused | The rule is written once at `docs/00-overview/development-process.md` §*Criterion amendments* and `.agents/skills/plan-tasks/SKILL.md` §*An approved amendment is an event* (impact across objectives, tasks, batches, dependencies, documentation, verification); the superseded requirement is refused as `stale-evidence`; this milestone's own REPLAN trace is recorded in the `424`/`417`/`418`/`419`/`420`/`421`/`423` amendments from audit `415` | **PASS** (the REPLAN itself is a documented procedure, not machine-enforced) |
| `C7` | The acceptance report shows the admitted and the effective text when they differ, with authority, revision and matching evidence; the history survives cleanup | `amendment_line` prints the qualified id, both texts, classification and authority (`planning_acceptance.py:478-487`); the report carries it under the row and once per claim (`:598-609`); the evidence row supplies the pinned revision and fingerprint; retention keeps the ledger and its amendments | **PASS, with advisory `F-04`**: the replacement's approval date/revision is not printed on a `PROVEN` row |
| `C8` | Existing records stay compatible; affected claims are migrated; `R08` is recovered from Git history and its amendment reconstructed without fabricated evidence | 15 objectives / 176 tasks with 0 modifications to the 165 baseline records and 0 admitted-text diffs; `test_the_r08_pair_is_the_admitted_text_plus_the_recovered_insertion` pins the 97-character insertion, `clarifies`, `EB-1`, `product-owner`, `2026-12-12` and the `415` rationale; the live section renders the pair; `check` `0 fail, 29 warn` | **PASS** |

## 4. Checks run

| Command | Exit | Count / result |
| --- | --- | --- |
| `uv run --no-sync pytest tests/test_planning_state.py tests/test_planning_acceptance.py tests/test_planning_lifecycle.py tests/test_planning_retention.py tests/test_roadmap_render.py -q --no-cov` | **1** | 265 collected: **264 passed, 1 failed** (75.27 s). Per module: state 107 passed, acceptance 49 passed, lifecycle 37 passed, retention 31 passed, render 40 passed / 1 failed |
| `uv run --no-sync pytest tests/test_roadmap_render.py -q --no-cov` (isolation re-run) | **1** | 40 passed, 1 failed (15.90 s) - the failure is deterministic, not an ordering artefact |
| `uv run --no-sync pytest tests/test_planning_docs.py tests/test_check_task_move.py -q --no-cov` (controls) | 0 | 76 passed (33 + 43; 87.32 s) |
| `uv run --no-sync ruff check .ai/tools/planning_state.py .ai/tools/planning_acceptance.py .ai/tools/planning_lifecycle.py .ai/tools/planning_retention.py .ai/tools/planning_render.py .ai/tools/roadmap.py` | 0 | `All checks passed!` |
| `uv run --no-sync python .ai/tools/roadmap.py check` | 0 | `verdict: 0 fail, 29 warn (exit 0)` |
| `uv run --no-sync python .ai/tools/roadmap.py docs-audit --due` | 0 | `verdict: current (exit 0)`; next due 2027-01-11, overdue 0 day(s) |
| `uv run --no-sync python .ai/tools/roadmap.py render` (run 1 and run 2) | 0 / 0 | both exit 0; `docs/ROADMAP.md` digest unchanged (§6) |
| `uv run --no-sync python .ai/tools/roadmap.py milestone accept-check AMD-01` | **1** | `verdict: refused (exit 1)` - correct at this revision: `[mandatory-objective] AMD-01 blocked by OBJ-015: the associated mandatory objective is still active`, plus 16 `[unproven-criterion]` rows (eight `accepts_when` and eight `criterion`) and `BLOCKED` evidence rows for the eight `AMD-01` references and the eight `OBJ-015` criteria. The gate resolves each `AMD-01 Cn` claim to `OBJ-015/Cn`; a refusal is the expected verdict, not a failure of the mechanism |
| Read-only corpus probe (module load + `load_corpus`) | 0 | 15 objectives, 88 criteria, 3 amendments (2 legacy + 1 replacement), 176 tasks, 75 claims, 1 amended criterion (`OBJ-001/C8`), 4 warnings, 0 failures |
| Fixture invocations (§1 rows 1 and 4) | 1 as expected | `invalid-amendment`, `missing-proposal`, `claim-reference`, `claim-shape` - see §1 |

## 5. Checks not run

No scenario in §1 requires a container, so nothing here is `BLOCKED`. The container-only gates were
excluded by the task's environment constraint; recording them keeps the omission visible:

| Check | Owner | Command | Why not needed for `AMD-01` |
| --- | --- | --- | --- |
| Stack acceptance | `maintainer` | `make test-up` / `docker compose up` | The amendment mechanism is repository planning tooling; no runtime surface is touched |
| Full suite | `maintainer` | `make test-all` | The delivered scenario set is host-only; §4 covers the five planning modules and two controls |
| Config contract gate | `maintainer` | `python .ai/tools/config_check.py --contracts` | No configuration schema is involved |
| API inventory | `maintainer` | `python .ai/tools/generate_api_inventory.py -Check` | No API surface is involved |
| Real Mermaid render | `maintainer` | — (no offline renderer) | Out of scope by the task: the verdict is **structurally valid, render unverified**; the structural validator passes inside `roadmap check` (`0 fail`) and in `test_validator_accepts_the_emitted_subset` |

## 6. Byte-identity proof for the live corpus

**Generated document (`docs/ROADMAP.md`).**

- Full-file SHA-256 before render 1, after render 1 and after render 2:
  `B1E21A71AB0E72A9D11028B91B09D4624A169C530C5A236BE73D88CF43C8D9B2` (identical three times).
- `roadmap-tree` region SHA-256 in the document: `a2377420ca6a8577f3c1da5e7411a09d69fa34bd9da93baede7fe77c38e94057`,
  equal to `planning_render.render_regions(load_corpus(root), build_graph(corpus))` computed in memory
  (1 113 lines, `difflib` diff empty).
- `git status --porcelain` empty after both renders: the renderer rewrote nothing.
- The pin `tests/test_roadmap_render.py:897-899` still expects
  `fef12552b3c342fbea4df1f048a4bba58637345824899a12942dd08b7b8e3595` - the stale value of `F-01`.

**Planning corpus vs the `253edc92` baseline.**

| Measure | Baseline `253edc92` | Validated `1a43bffd` | Difference |
| --- | --- | --- | --- |
| Objectives | 14 | 15 | `OBJ-015` added; no id removed |
| Admitted-field differences on the 14 pre-existing objectives (`statement`, `owner`, `milestone`, `kind`, `scope`, `criteria`, `sources`, `continuation`, `state`, `result`, `disposition`) | — | — | **0** |
| Amendments | 2 | 3 | the `R08` replacement appended; both legacy entries unchanged (`git diff --numstat` for `.ai/objectives.yaml` is `135 0`) |
| Task record files | 165 | 176 | 11 added; `git diff --name-status 253edc92 HEAD -- .ai/tasks` contains **no** `M` or `D` row |
| Registry claims | 75, of which the plan measured 40 duplicating a criterion verbatim | 75, all references | `git diff` for `.ai/roadmap.yaml` is `84 67` and every removed line is an `accepts_when` item; no milestone status, owner, plan or track line moved |
| `roadmap check` | `0 fail, 29 warn` | `0 fail, 29 warn` | unchanged |

## 7. Findings and required fixes

> First-revision record at `1a43bffd`. `F-01` and `F-02` are closed at `86f06b1c`; §10.1-10.2 carry
> the closure evidence. The text below is kept as history.

### Blocking findings

**`F-01` - the live-roadmap regression pin is stale, so a delivered suite is red at the validated
revision.** `SPEC-DEVIATION` of the task's own deterministic evidence (the task runs
`tests/test_roadmap_render.py`), and a `BEST-PRACTICE` test-maintenance defect. Owner: `tech-lead`
(route through `plan-tasks` as a `REPLAN`/rework task).

- Reproduction: `uv run --no-sync pytest tests/test_roadmap_render.py -q --no-cov` → 1 failed,
  40 passed. The failure is
  `tests/test_roadmap_render.py::test_live_region_bytes_are_pinned_to_the_baseline`:
  `assert 'a2377420…' == 'fef12552…'` at line 1282.
- Root cause: the pin's own docstring (`tests/test_roadmap_render.py:890-896`) states that any commit
  moving a task between queues must re-pin the region. Commit `8f58f0d3` (task `422`) set the pin to
  `fef12552…`; commit `1a43bffd` (task `423`) moved `423` from `todo/` to `done/` and regenerated
  `docs/ROADMAP.md` (20 lines changed) but did not re-pin. `git log -S 'a2377420…' -- tests/test_roadmap_render.py`
  returns no commit, so the current region has never been pinned, and `423`'s `tests_to_run` lists only
  `roadmap.py check`, so the render module was not run when the region moved.
- Impact: the production surface is correct (`check` is `0 fail`; render is idempotent; the document
  equals the renderer byte for byte). The control is broken in the safe direction - it fails on correct
  state, which would mask a real future drift until someone re-pins. It also means the milestone cannot
  cite a green deterministic suite.
- Required fix: re-pin `LIVE_REGION_SHA256` to `a2377420ca6a8577f3c1da5e7411a09d69fa34bd9da93baede7fe77c38e94057`
  in the same commit that regenerates the region, and add `tests/test_roadmap_render.py` to the
  `tests_to_run` of any task that moves a task or regenerates the document.

### Consistency findings (non-blocking, fail-closed)

**`F-02` - the load rule reads `authority` as the approving role while the gate and the documents read
it as the instrument.** `BEST-PRACTICE`.

- `planning_state.py:938-947` refuses a `weakens` unless `amendment.authority` is the literal
  `WEAKENING_AUTHORITY = "maintainer"` (`:823`).
- `planning_acceptance.py:1541-1563` instead decides on `approved_by or authority` against the role
  matrix, and its docstring states the intended separation: `authority` names the instrument (a
  decision-register row such as `EB-1`) and `approved_by` names the role. The process document says a
  replacement names "the `authority` it rests on" (`docs/00-overview/development-process.md:111`).
- Live demonstration: `roadmap objective amend --classification weakens --authority AM-1 --approved-by maintainer`
  is refused `[invalid-amendment] … a 'weakens' replacement is approved by 'AM-1'; only 'maintainer'
  may approve a weakening`, even though the maintainer is the recorded approver and `AM-1` is the
  ruling that authorises it. A maintainer-approved weakening therefore cannot cite its instrument.
- Direction of risk: fail-closed. The unsafe direction - a validator approving a weakening - is refused
  at load, at the gate and on the write path (§1 row 1), so no acceptance can rest on it.
- Suggested correction: apply the role rule to `approved_by` (falling back to `authority` when no role is
  recorded), or state in `AmendmentRecord` that for a `weakens` the `authority` value is the approving
  role. One of the two readings must stop being written down.

## 8. Advisory recommendations

**`F-03` - three of the four change classes in the authority policy are unreachable from recorded
data.** The matrix names `product-intent`, `mandatory-scope-expansion` and `obligation-removal`
(`planning_acceptance.py:300-302`), and `AM-1` reserves each of them to the maintainer, but no
amendment field selects a change class: both the CLI (`planning_lifecycle.py:1237-1239`) and the gate
(`planning_acceptance.py:1563`) hard-wire `INSIDE_SCOPE`. The three rows are exercised only by the direct
matrix test (`tests/test_planning_acceptance.py:1729-1740`), so a `clarifies` replacement that in truth
removes an obligation is approved by a validator without a gate refusal. Recommended: either add an
explicit change-class field to the replacement amendment (with a refusal when it is absent) or state in
the contract that the mechanism can only distinguish `weakens` and that the remaining classes are a
reviewer obligation. This is a completeness gap against `C3`, not a defect in what `C3` declares as its
evidence.

**`F-04` - the acceptance report shows the approving authority but not the revision the amendment was
approved at.** `.agents/skills/validate-implementation/references/findings-and-tasks.md:60` states the
report shows the admitted/effective pair "beside the authority that approved the change and the revision
it was approved at". `amendment_line` (`planning_acceptance.py:478-487`) prints classification and
authority only; the approval date appears only in the stale-evidence detail (`:1539-1567` of the test),
and `scope_amendment` deliberately skips replacements (`:686-711`), so no `amendment:` line carries it.
`C7` is satisfied on the reading where "revision" is the evidence row's pinned revision, which the table
does show; the skill's sentence should be narrowed to that, or the sub-line should carry `approved_at`.
`DOC-UPDATE`.

**`F-05` - two registry warnings the amendment lane could close cheaply.** `roadmap check` still reports
`done-status` for `187` and `251` and `schema-missing-field` for `291`; none is caused by `AMD-01`, and
`29` warnings are the declared baseline, so this is an observation, not a finding against this
milestone.

## 9. Final verdict at the first revision (history)

> This section records the verdict at `1a43bffd`. It is superseded by §10; the report's current
> verdict is `ACCEPTED` at `86f06b1c`.

**`REQUIRES REWORK` (at `1a43bffd`).**

- Eight acceptance items: **7 PASS, 1 FAIL, 0 BLOCKED**. The one failure is `F-01`, a stale test pin
  whose fix is a single constant and a test-list line; the feature it guards is correct in the
  reproduced state.
- `OBJ-015`: `C1`, `C2`, `C4`, `C5`, `C6`, `C7`, `C8` pass; `C3` passes on its declared evidence with
  `F-03` recorded against its completeness. Both recorded advisories (`F-03`, `F-04`) are non-blocking.
- The mechanism itself holds: an unauthorised weakening is refused at load, on the write path and at the
  gate; an amendment invalidates admitted-text evidence and a revalidated fingerprint proves it; two
  sequential amendments resolve to the last in ledger order without touching the admitted text; every
  light claim resolves and none copies its criterion; retention keeps the history and refuses a disposal
  set that would delete it; the 165 baseline task records and 14 baseline objectives are unchanged.
- Required next action: route `F-01` through `plan-tasks` as rework (owner `tech-lead`), and settle `F-02`
  in the same pass because it is the one place the code and its documents disagree about what `authority`
  means. `F-03` and `F-04` may be accepted as advisories by the maintainer's decision.
- Nothing here is accepted. The acceptance decision for `AMD-01` and `OBJ-015` remains the
  **maintainer's**, and `milestone accept-check AMD-01` correctly still refuses at this revision because
  `OBJ-015` is active and no pinned evidence entry exists for `C1`-`C8`.

## Re-qualification at 86f06b1c

**Revision re-qualified:** `86f06b1c` (`feat(AMD-01): re-pin the roadmap region and split the authority
instrument from the role (426)`), with the docstring-only follow-up `70ff5810` (`docs(AMD-01): point the
amend CLI at the policy's one home (426)`). The first report assessed `1a43bffd`; §1-§9 above are kept
unchanged as that revision's history. The tree carried only the tracked modification to the `424`
record and this untracked report before and after the two renders.

**Environment:** unchanged - Windows `win32`, Python 3.13.14, pytest 9.1.0, `uv run --no-sync`; no
container was started.

### 10.1 `F-01` - CLOSED

| Claim | Evidence at the re-qualified revision | Result |
| --- | --- | --- |
| The pin equals the live region at the validated revision | Region digest of `docs/ROADMAP.md` at `86f06b1c` and `70ff5810` = `005c5da53a74240a5b14ead205444a02c344f3f6126e4b1d4594f0477ce488b8`; `LIVE_REGION_SHA256` at both revisions is the same value. At `1a43bffd` they were `a2377420…` (region) vs `fef12552…` (pin), the original defect | **PASS** |
| The guard refuses a stale pin | `render_pin_findings("1a43bffd")` returns `RENDER-PIN-STALE: … digests a2377420… at 1a43bffd, but LIVE_REGION_SHA256 … pins fef12552…`. The disposable fixtures `test_a_stale_render_pin_refuses_the_move` (exit 1, code, both digests, next action) pass | **PASS** |
| The guard is inert when the constant is absent | `test_the_render_guard_is_inert_without_the_pin_constant` and `test_the_render_guard_is_inert_without_the_document` pass; a region that already matches the pin and a render-plus-re-pin in the closing commit also pass | **PASS** |
| The guard uses the renderer's markers and the control's pin | `test_the_guard_uses_the_renderers_markers_and_the_controls_pin` asserts `check_task_move`'s marker pair, document path and digest convention equal `planning_render`'s and the pin on the live document | **PASS** |
| 426's own closing move passed it | The committed blobs are the evidence, not the record's prose: `render_pin_findings("86f06b1c")` returns `[]`, so the guard accepts that commit's region/pin pair. `render_pin_findings("70ff5810")` also returns `[]` | **PASS** |
| The render module is green | `tests/test_roadmap_render.py`: 41 passed, including `test_live_region_bytes_are_pinned_to_the_baseline` | **PASS** |

Verdict: **`F-01` is closed.** The rule now lives in the `Closure` clause of
`docs/00-overview/development-process.md:188` and is enforced at the closing commit by
`check_task_move.verify`; the constant comment points at it instead of carrying the only statement.

### 10.2 `F-02` - CLOSED

| Claim | Evidence at the re-qualified revision | Result |
| --- | --- | --- |
| `authority` is the instrument, `approved_by` is the role | Loader `planning_state.py:951-967` asks `may_approve(classification, INSIDE_SCOPE, approved_by)`; `WEAKENING_AUTHORITY` is deleted. CLI `planning_lifecycle.py:1133,1152` decides on `approved_by or actor` and carries the instrument separately into the proposal (`:1122`). Gate `planning_acceptance.py:1491-1493` asks the policy with `approved_by` only and rejects an empty `authority` before asking | **PASS** |
| One role matrix, one home | `_AUTHORITY_POLICY`, `may_approve`, `authority_policy` and the classification/role vocabulary exist only in `.ai/tools/planning_authority.py` (a leaf: it imports only `collections.abc` and `types`). `planning_acceptance.py:273-276` re-exports the leaf's own objects; `planning_state.py` imports the leaf; `planning_lifecycle.py:1239-1241` asks the re-export. A scoped grep finds no second matrix and no role literal in `planning_state.py` | **PASS** |
| Both consumers follow the swapped answer | Replacing `planning_authority.may_approve` with a refusing lambda in a fixture: a `clarifies` / `approved_by: validator` record changes from accepted to refused by the **loader** (`Value error … SWAPPED refusal`) and by the **gate** (`('OBJ-001/C1: SWAPPED refusal',)`). The delivered swap tests `test_the_loader_follows_the_one_authority_policy` and `test_the_approval_asks_the_one_authority_policy` pass; `test_the_authority_policy_is_the_one_export_task_420_consumes` asserts object identity with the leaf and the six matrix rows | **PASS** |
| Four cases, including negative control | Load: `test_weakening_approved_by_a_validator_is_refused`, `test_weakening_approved_by_the_maintainer_validates` (`authority: AM-1`, `approved_by: maintainer`), `test_a_role_written_in_the_instrument_authorises_nothing`. CLI: `test_the_amend_cli_decides_a_weakening_on_the_role_not_the_instrument` (validator → exit 1 `unauthorised-approver`; maintainer applies). Gate: `test_a_weakening_approved_by_a_validator_is_refused_at_the_gate`, `test_a_maintainer_approved_weakening_clears_the_gate`, `test_a_role_recorded_as_the_instrument_clears_nothing_at_the_gate`, `test_a_clarification_and_a_strengthening_are_approved_by_the_validator` | **PASS** |
| Live `C8` still loads and renders | `test_the_live_c8_amendment_keeps_the_instrument_apart_from_the_role` passes; the live ledger holds `authority: EB-1`, `approved_by: product-owner`, `state: approved`; `docs/ROADMAP.md:686-692` renders `Classification: clarifies`, `Authority: EB-1`, `Approved by: product-owner on 2026-12-12`, plus both texts | **PASS** |

Verdict: **`F-02` is closed.** `authority` no longer decides an approval anywhere; a role written in
`authority` authorises nothing, and an instrument cited beside the approving role is accepted.

### 10.3 The seven previously passing items at the new revision

The first revision's five-module suite plus the two controls were re-run at `86f06b1c`; no pass was
carried forward from `1a43bffd`.

| Command | Exit | Count / result |
| --- | --- | --- |
| `uv run --no-sync pytest tests/test_planning_state.py tests/test_planning_acceptance.py tests/test_planning_lifecycle.py tests/test_planning_retention.py tests/test_roadmap_render.py tests/test_check_task_move.py tests/test_planning_docs.py -q --no-cov` | **0** | **353 passed** (107.37 s). Per module: state 110, acceptance 51, lifecycle 38, retention 31, render 41, check_task_move 49, docs 33 |
| Targeted `F-01` guard + render pin selection (7 tests) | 0 | 7 passed |
| Targeted `F-02` load/CLI/gate accepted-pair selection (12 tests) | 0 | 12 passed |
| `uv run --no-sync ruff check` (the ten changed modules and test files) | 0 | `All checks passed!` |
| `uv run --no-sync python .ai/tools/roadmap.py check` | 0 | `verdict: 0 fail, 29 warn (exit 0)` |
| `uv run --no-sync python .ai/tools/roadmap.py docs-audit --due` | 0 | `verdict: current (exit 0)`; next due 2027-01-11, overdue 0 day(s) |
| `uv run --no-sync python .ai/tools/roadmap.py render` (run 1 and run 2) | 0 / 0 | both exit 0; `git status --porcelain` unchanged (only the modified `424` record and this report) |
| `uv run --no-sync python .ai/tools/roadmap.py milestone accept-check AMD-01` | **1** | `verdict: refused (exit 1)`: 1 `[mandatory-objective]` (OBJ-015 active) and 16 `[unproven-criterion]` rows. Expected: the maintainer's gate, not a mechanism failure |
| Read-only corpus probe (`load_corpus`) | 0 | 15 objectives, 177 tasks, 3 amendments (2 legacy scope + 1 replacement `OBJ-001/C8`), 75 claims in 10 milestones, 4 findings, 0 failures |

### 10.4 The eight acceptance items at `86f06b1c`

| # | Item | Verdict at `1a43bffd` | Evidence at the new revision | Verdict now |
| --- | --- | --- | --- | --- |
| 1 | Unauthorised weakening refused at load and gate; validator `clarifies` accepted | PASS | Suite green; load/CLI/gate fixtures and the negative control pass | **PASS** |
| 2 | Stale evidence after an amendment | PASS | Suite green; the stale-evidence fixtures and the live no-stale-row check pass | **PASS** |
| 3 | Multiple sequential amendments | PASS | Suite green; ledger-order and duplicate fixtures pass | **PASS** |
| 4 | Broken criterion references | PASS | Suite green; `claim-reference` / `claim-shape` fixtures pass | **PASS** |
| 5 | Duplicate claim elimination | PASS | 75/75 live claims are reference-shaped and resolve inside their milestone; the anti-duplication test asserts `checked == 75` with no exemption | **PASS** |
| 6 | Roadmap replanning | **FAIL** (`F-01`) | Render module 41/41 green; pin = live region; `F-01` closed; amendment section shows both texts and authority | **PASS** |
| 7 | Backward compatibility | PASS | 15 objectives, 3 amendments, **177** task records (165 baseline + additions; `git diff --name-status 253edc92 HEAD -- .ai/tasks` has **0** `M`/`D` rows); objectives diff `135 0`; `check` 0/29 | **PASS** |
| 8 | Retention safety | PASS | Suite green; the retain/refuse/recover fixtures pass | **PASS** |

**Tally at `86f06b1c`: 8 PASS · 0 FAIL · 0 BLOCKED.** Item 7's literal "176" in the first report is a
snapshot of `1a43bffd`; the compatibility claim (165 baseline records unchanged) is what still holds at
177 records. The rework added `426` as a new record and changed no baseline record.

### 10.5 `OBJ-015` `C1`-`C8` re-read at `86f06b1c`

| Criterion | Evidence re-read at the new revision | Verdict |
| --- | --- | --- |
| `C1` | `admitted` is still `CriterionRecord.statement`; `effective_criterion` (`planning_state.py:1189-1224`) iterates approved replacements in ledger order and never writes `criteria`. Baseline objectives have 0 deleted/modified admitted lines | **PASS** |
| `C2` | `_amendment_refusals` (`planning_state.py:878-1011`) still refuses `field` beside a replacement (`:923-930`), a scope reduction carrying replacement fields (`:991-1010`), and requires state, classification and authority (`:931-945`); an approved entry needs `approved_by`/`approved_at` and a role the policy allows (`:951-967`). The schema tests pass | **PASS** |
| `C3` | One matrix in the leaf (`planning_authority.py:56-72`); loader (`:957-962`), gate (`:1491`) and CLI (`:1152,1239-1241`) ask it. Self-approval and absent authority are refused; the four-case matrix and negative control pass. **Advisory `F-03` remains**: the CLI, gate and loader hard-wire `INSIDE_SCOPE`, so `product-intent`, `mandatory-scope-expansion` and `obligation-removal` are still unreachable from recorded data | **PASS**, advisory `F-03` |
| `C4` | `criterion_fingerprint` (`planning_state.py:1014-1024`) is a pure NFC/whitespace-collapsed sha256; staleness is a gate `BLOCKED` and a `check` `WARN`; the live corpus reports no stale row | **PASS** |
| `C5` | 75/75 live claims are references that resolve inside their own milestone; the anti-duplication rule holds with no exemption; the renderer consumes `effective_criterion` (`planning_render.py:1055-1071`) | **PASS** |
| `C6` | The rule is stated at `docs/00-overview/development-process.md:109` §*Criterion amendments* and `.agents/skills/plan-tasks/SKILL.md:83` §*An approved amendment is an event*; the superseded requirement is refused as `stale-evidence` | **PASS** |
| `C7` | `amendment_line` (`planning_acceptance.py:406-415`) prints the qualified id, both texts, classification and authority; the report carries it; retention keeps the ledger. **Advisory `F-04` remains**: the approval date/revision is still not printed on a `PROVEN` row | **PASS**, advisory `F-04` |
| `C8` | 15 objectives / 177 tasks with 0 baseline modifications; `test_the_r08_pair_is_the_admitted_text_plus_the_recovered_insertion` pins the 97-character insertion; the live `C8` replacement cites `EB-1` / `product-owner`; the rendered section prints both texts; `check` 0/29 | **PASS** |

### 10.6 Container-dependent checks

No `AMD-01` scenario needs a container, so none of these gates blocks the verdict; they are recorded
`BLOCKED` with owner `maintainer` because the task forbids containers. They are not `mandatory` to the
eight items, so none forces a non-`ACCEPTED` verdict.

| Check | Owner | Status | Why it is not required here |
| --- | --- | --- | --- |
| Stack acceptance (`make test-up` / `docker compose up`) | `maintainer` | **BLOCKED** | Repository planning tooling; no runtime surface is touched |
| Full suite (`make test-all`) | `maintainer` | **BLOCKED** | The delivered scenario set is host-only; 353 host tests cover the five planning modules and both controls |
| Config contract gate (`config_check.py --contracts`) | `maintainer` | **BLOCKED** | No configuration schema is involved |
| API inventory (`generate_api_inventory.py -Check`) | `maintainer` | **BLOCKED** | No API surface is involved |
| Real Mermaid render | `maintainer` | **BLOCKED** (no offline renderer) | Out of scope: the verdict is structurally valid, render unverified; the structural validator passes in `roadmap check` (`0 fail`) |

### 10.7 Residual risks and advisories

- **`F-03` is the one substantive residual correctness risk.** The rework fixed the instrument/role
  confusion, but the mechanism still cannot distinguish a `clarifies` that is really a
  `product-intent`, `mandatory-scope-expansion` or `obligation-removal` change: the loader, the CLI
  and the gate all hard-wire `INSIDE_SCOPE`, so a validator can approve an in-scope `clarifies` that
  in substance removes an obligation. This is a completeness gap against `C3`, not a regression, and
  it is unchanged by `426`.
- **The render/pin guard is only as strong as the closure helper.** `RENDER-PIN-STALE` runs only in
  `.agents/skills/implement-multiple-tasks/scripts/check_task_move.py verify`; a closure written
  outside that helper (a manual `git mv` plus status edit, or another tool) bypasses it, leaving the
  render test as the only backstop. The process says the helper is the only writer-side gate, but no
  repository-wide hook enforces that claim.
- Minor, non-blocking: `F-04` (approved revision/date not printed on a `PROVEN` row) and `F-05` (the
  three unrelated registry warnings; the 29-warning baseline is unchanged).

### 10.8 Re-qualification verdict

**`ACCEPTED`.** All eight Product Owner acceptance items pass at `86f06b1c`; `F-01` and `F-02` are
closed on executed evidence, and the seven items that passed at `1a43bffd` were re-run rather than
carried forward. `OBJ-015` `C1`-`C8` all pass, with `F-03` and `F-04` recorded as non-blocking
advisories. The container-only gates are `BLOCKED` by the task's constraint and are not mandatory to
these claims. This is the validator's qualification only: the acceptance decision for `AMD-01` and
`OBJ-015` remains the **maintainer's**, and `milestone accept-check AMD-01` still refuses because
`OBJ-015` is active and no pinned evidence entry exists for `C1`-`C8`.
