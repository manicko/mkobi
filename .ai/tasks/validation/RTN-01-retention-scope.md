# RTN-01 — retention scope ownership: independent verification of task 427

| Field | Value |
| --- | --- |
| Target task | `427` — *Select only the milestone's own research into the acceptance purge scope* (`implementation`, executor `implementor`, verification owner `validator`) |
| Milestone / objective | `RTN-01` — *Acceptance retention scope ownership* / `OBJ-016` (`kind: maintenance`, `state: active`) |
| Worktree | `C:\py_dev\mkobi\.worktrees\gentle-falcon`, branch `worktree/mkobi-gentle-falcon-2da92fff` |
| HEAD verified | `790529c1` — `feat(AMD-01): accept the requirement-amendment milestone and archive its artifacts` (tree clean) |
| Revisions in the chain | fix `4963f7fd`; closure `4512dea0`; test-pin repair `40eaf034`; acceptance of `AMD-01` `790529c1`; pre-change module baseline `1fb60f2d`; dry-run baseline `2c8eb118` |
| Environment | Windows, PowerShell 7; Python 3.13.14; pytest 9.1.0 (plugins anyio 4.13.0, asyncio 1.4.0, cov 7.1.0, mock 3.15.1, xdist 3.8.0); uv 0.11.28; `uv run --no-sync`. No Docker and no container used. |
| Independent validator | Validator lane of the DeepSeek V4.1 Flash 1017 session (`opencode-go` / `deepseek-v4.1-flash`). It wrote none of the fix, the closure, the test repair or the acceptance, and it wrote exactly one file, this report. |
| Authority of this report | Evidence for the verification decision only. It does **not** accept `RTN-01`, does not transition a status, does not append an archive row and does not edit a task, plan, ledger, registry, module or test. |
| Verdict | **`ACCEPTED` for task `427`** — six of six mandatory items pass, none blocked. Two warnings are recorded for the maintainer; neither is a task `427` rework item. This is not a milestone acceptance. |

## Scope of this verification

The claim under test: the acceptance purge scope selected a research record `AMD-01` does not own —
`.ai/research/405-execution-batch-blast-radius.md`, `EB-01`'s task-`405` deliverable and the origin cited by
decision row `AM-1` — because `_add_research` treated a plan citation as a deletion claim. The fix builds the
research part of the scope from **ownership** and leaves the preflight as the backstop.

The report verifies the fix by reading the code and the diff, by executing the unit fixtures (including an
independent "fails before" reproduction against `1fb60f2d` in a temporary copy outside the worktree), and by
verifying the already-applied acceptance effect of `AMD-01` from git. The acceptance dry run of `AMD-01` was
**not** re-run and is not presented as evidence: the milestone is already applied. The applied effect is the
evidence.

## Verdict summary

**`ACCEPTED` for task `427`.** The research deletion set is now constructed from ownership; the preflight's
refusal codes, owners, per-artifact lines and ordering are unchanged and it still refuses a forced foreign
record; both halves are proven by fixtures that fail before the change; and the applied `AMD-01` effect is
exactly the reading the fix predicted. Six of six items pass. Nothing is blocked.

Two warnings in §7 must reach the maintainer: the `_add_mentioned` deferral's *re-entry trigger* is recorded
only in artifacts `RTN-01` will delete, and the shared claim reader slightly widens the preflight to the legacy
`deliverables` form (strictly more protective). Neither changes the verdict for task `427`.

## 1. Six-item matrix

| # | Item | Command or fixture | Expected | Actual | Evidence | Verdict |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | One predicate, two consumers | Read `.ai/tools/planning_retention.py` at `790529c1`; inspect the `4963f7fd` diff | Construction and preflight both ask "does another owner claim this path" from one function; no second ownership scan of the milestone plan | `_foreign_claims` is defined once (l. 891); called by `_add_research` (l. 625) and `cleanup_preflight` (l. 843). The only read of the accepted milestone's plan is the candidate enumeration at l. 618–620, then filtered by `_foreign_claims`; the preflight never scans that plan. `_shared_refusals` and `_decision_refusals` are gone. | Diff `4963f7fd` (`_add_research`, `cleanup_preflight`, `_foreign_claims`, `_claim_refusals`); grep for `_foreign_claims` / `_RESEARCH_REFERENCE`; code l. 586–628, 821–862, 891–990 | **PASS** |
| 2 | The preflight is unchanged | Forced foreign record fixture + old-vs-new output comparison | Codes `shared-evidence` and `decision-reference`, owner names, per-artifact lines and ordering untouched; guard not weakened, bypassed or reordered | Old and new modules emit **byte-identical** refusal lines for the forced record: `shared-evidence` (plan of `M2` / owner `maintainer`) then `decision-reference` (`D-1` / owner `maintainer`), in that order. `test_the_preflight_still_refuses_a_forced_foreign_research_record` passes. | `tests/test_planning_retention.py::test_the_preflight_still_refuses_a_forced_foreign_research_record` (part of 8 passed); temp comparison of `1fb60f2d` vs `790529c1` preflight (`Compare-Object` empty) | **PASS** (see warning W2 on the legacy `deliverables` widening) |
| 3 | The fixtures prove both halves | 8 new fixtures at `790529c1`; same tests run against `1fb60f2d` in a temp copy | Foreign claimed by a second plan, a second task's `source_reference`, a second task's `files`, and a decision row/ADR are all excluded **with the record present**; own research in mapping and legacy string form and a plan-cited unclaimed record are in scope and deleted by an apply; fail-before count 7 of 8 | All 8 pass at `790529c1` (8 passed, exit 0). Against `1fb60f2d`: **7 failed, 32 passed** — the 7 failing are the 7 new non-control tests; `test_a_plan_cited_research_record_nobody_else_claims_is_deleted` passes there, matching the implementor's "7 of 8". The four exclusion fixtures assert `(root / RESEARCH).is_file()` after the scope call. | Temp copy `…\Temp\opencode\rtn427-pre`; old module from `git show 1fb60f2d:.ai/tools/planning_retention.py`; fixtures at `tests/test_planning_retention.py` l. 932–1150 | **PASS** |
| 4 | The live effect proves the fix | `git show --stat 790529c1`; existence checks; archive read | 15 deletions; `405` still present; plan `99`, research `415`, the twelve `done/415…426` and the `AMD-01` validation report gone; archive row at `40eaf034` + receipts `415`–`426` | 15 artifacts deleted (1 plan + 1 research + 12 done + 1 validation report); `.ai/research/405-…md` present; all fifteen target artifacts absent; archive carries `\| AMD-01 \| ... \| accepted 2026-12-13 \| 40eaf034… \|` and receipts for `415`–`426`. The recorded dry-run reading (`delete (15)`, own research deleted) is corroborated; `keep (13)` is corroborated by count via the idempotent dry run. | `git show --stat 790529c1` (20 files, +53/−4175); `Test-Path` checks; `git ls-tree` for `415`–`426` returns nothing; `docs/roadmap/archive/2026.md` l. 121–165 | **PASS** (dry run not re-run; applied effect used, as instructed) |
| 5 | The sibling conflation is untouched and honestly deferred | Read `_add_mentioned` and the `4963f7fd` diff; live scan of validation reports | `_add_mentioned` behaves as before; the class is recorded with an owner and a re-entry condition | The diff contains no hunk touching `_add_mentioned` (l. 689–708); it still selects validation/lane/audit documents by milestone token. The deferral is recorded in plan 100's sibling table and task `427`'s `out_of_scope` (owner `tech-lead`, re-entry before `PA-ING-05`/`PA-ING-06`/`IA-01`/`M03`), and `OBJ-016.scope` records the class and its owner. The live risk is named in §7/W1. | Diff hunk list; code l. 689–708; plan 100 l. 209; task `427` l. 154–165; `OBJ-016.scope` (`.ai/objectives.yaml` l. 1380–1387); live scan of `.ai/tasks/validation/*.md` | **PASS** (warning W1) |
| 6 | Documentation and gates | Full gate set below | 279; 82; ruff clean; `check` 0 fail/31 warn; `docs-audit --due` current; render twice a no-op; one-line pin; render test green | All matched exactly: 279 passed; 82 passed; ruff "All checks passed!"; `check` `0 fail, 31 warn (exit 0)` with the two `RTN-01`/`OBJ-016` continuity warnings; `docs-audit` `current (exit 0)`; both renders exit 0 with the second a structural no-op and the tree clean; `LIVE_REGION_SHA256` changed by exactly one constant in `790529c1`; render file 41 passed. | §5 checks table; `git show 790529c1 -- tests/test_roadmap_render.py` | **PASS** |

## 2. Task `427` acceptance criteria → evidence

The task record carries seven `acceptance_criteria`. Each is mapped to the evidence I executed or read at
`790529c1`.

| AC | Criterion (abridged) | Evidence | Verdict |
| --- | --- | --- | --- |
| AC1 | A record another owner claims never enters `purge_scope`: second plan, second task `source_reference`, second task `files`, decision row/ADR — each excluded with the record present. | Four exclusion fixtures (`test_a_second_milestones_plan…`, `…task_source_reference…`, `…task_files…`, `test_a_decision_record…`), each asserting `RESEARCH not in scope.paths` **and** the record still on disk; the plan/source/`files` cases also assert an apply does not delete it. All four fail against `1fb60f2d` (they are among the seven reproduced failures). | **PASS** |
| AC2 | Own research still disposable: own task `source_reference`/`files` in mapping and legacy string form, and a plan-cited record nobody else claims, are in scope and removed by an apply. | `test_the_milestones_own_research_in_the_mapping_form_is_deleted`, `…legacy_string_form…`, `test_a_plan_cited_research_record_nobody_else_claims_is_deleted` (each asserts `applied`/`permitted` and the file gone), plus the existing end-to-end `A35` fixture in the 39-test file. | **PASS** |
| AC3 | The preflight is unchanged as the backstop: a forced foreign record is still refused under `shared-evidence` and `decision-reference`, naming artifact and owner; no code added, removed or weakened. | `test_the_preflight_still_refuses_a_forced_foreign_research_record`; byte-identical old/new refusal lines on the forced fixture; diff shows `_claim_refusals` re-emitting the same `_Claim` fields under the same codes. | **PASS** |
| AC4 | The claim test exists once: construction and preflight call the same function; no second text scan of the milestone plan. | `_foreign_claims` single definition (l. 891) with the two call sites (l. 625, l. 843); the preflight path contains no `_RESEARCH_REFERENCE` read; `_shared_refusals`/`_decision_refusals` removed by the diff. | **PASS** |
| AC5 | The blocked acceptance now clears on the live repository: no `refuse [`, one fewer path than at `2c8eb118`, same retained inventory, own research still deleted. | Not re-run (milestone applied). Corroborated by the applied effect: 15 deletions vs the abort's 16; research `405` retained, research `415` deleted; the successful apply itself proves no refusal line (the apply refuses on any preflight refusal); `keep (13)` corroborated by count via the idempotent dry run. The item-by-item identity of the pre-apply 13 is a recorded reading, not independently reconstructed. | **PASS** (applied effect, with the stated limit) |
| AC6 | The conflation is audited where it could recur: the report states which sibling selections share it and which do not; the task changes none. | Task closure evidence AC6; plan 100 sibling table; my independent read of the diff (no change to `_add_plan`, `_add_done_records`, `_add_mentioned`, `_add_scratch`); live scan confirms the `_add_mentioned` class. The plan's "three of four protected" reading counts closure evidence and comments as task naming; in the fields the preflight actually reads, two of the four multi-milestone reports are unprotected (W1). The task does not repeat the count, so AC6's own obligation is met. | **PASS** (warning W1) |
| AC7 | The normative clause and module docstring state ownership; no new `check` failure. | `docs/00-overview/development-process.md` deleted-at-acceptance row rewritten to ownership in `4963f7fd`; module docstring l. 17–27 states the same rule; `roadmap.py check` is `0 fail, 31 warn (exit 0)` with no new failure. | **PASS** |

## 3. `RTN-01` `C1`–`C3` reading

The registry row (`.ai/roadmap.yaml` l. 194–205) names three claims; `OBJ-016` binds them to `C1`–`C3`
(`state: active`, no `result`/`disposition` yet). This report reads them at **task scope**; it does not
achieve the objective or accept the milestone.

| Claim | Statement (abridged) | Reading at task `427` | Evidence |
| --- | --- | --- | --- |
| `C1` | A research record enters the deletion set only when the milestone can claim it; another owner always wins (second plan, second task `source_reference`/`files`/`deliverables`, decision row/ADR are absent from `purge_scope`). | **Proven at task scope.** Construction filters candidates through `_foreign_claims`; all four foreign-claim forms are excluded with the record present, and the live effect retains `405`. | AC1 fixtures + 7/8 fail-before; applied effect. |
| `C2` | The preflight is unchanged as the backstop and ownership still deletes: a forced foreign record is still refused under both codes, and the milestone's own research is still in scope and removed. | **Proven at task scope.** Forced refusal lines are byte-identical to the pre-change module; own-research apply tests pass. The shared reader also widens the preflight to legacy `deliverables` (protective; W2). | AC2/AC3 fixtures; old-vs-new comparison. |
| `C3` | The normative retention text and the module docstring state ownership instead of citation, so a later reader cannot re-derive the conflation. | **Proven at task scope.** Both texts state the ownership rule in `4963f7fd`; `check` adds no failure. | Documentation diff; docstring l. 17–27; `check` exit 0. |

Reading: `C1`–`C3` each have task-level evidence and no contradicting evidence at `790529c1`. `C2`'s
"unchanged" reading is at the level of codes, owners, per-artifact lines and ordering, which is exact; the
legacy-`deliverables` recognition is an additive, protective widening recorded as W2.

## 4. Independent "fails before" reproduction

Method (outside the worktree, no repo write):

1. Copied the current `tests/test_planning_retention.py` and all current `.ai/tools/*.py` into
   `…\Temp\opencode\rtn427-pre`, then overwrote only `planning_retention.py` with
   `git show 1fb60f2d:.ai/tools/planning_retention.py`.
2. Copied `.agents/skills/implement-multiple-tasks/scripts/check_task_move.py` so the batch-acceptance
   helper resolves; without it three `A37` fixtures fail for an environment reason, not a code reason.
3. Ran the file against the old module with pytest.

Result: **7 failed, 32 passed (exit 1)**. The seven failures are the seven new non-control tests:

- `test_a_second_milestones_plan_keeps_a_research_record_out_of_the_scope`
- `test_a_second_milestones_task_source_reference_keeps_the_record_out`
- `test_a_second_milestones_task_files_keeps_the_record_out`
- `test_a_decision_record_keeps_the_research_record_out`
- `test_the_milestones_own_research_in_the_mapping_form_is_deleted`
- `test_the_milestones_own_research_in_the_legacy_string_form_is_deleted`
- `test_the_preflight_still_refuses_a_forced_foreign_research_record`

`test_a_plan_cited_research_record_nobody_else_claims_is_deleted` passes on the old module, as expected for a
control that the old citation-based selection already satisfied. This independently confirms the implementor's
"7 of 8". At `790529c1` the same eight pass (8 passed, exit 0), and the whole file is 39 passed.

## 5. Checks run

| Check | Command | Result | Exit |
| --- | --- | --- | --- |
| Planning suite | `uv run --no-sync pytest tests/test_planning_state.py tests/test_planning_acceptance.py tests/test_planning_lifecycle.py tests/test_planning_retention.py tests/test_roadmap_render.py -q --no-cov` | `279 passed in 59.49s` | 0 |
| Docs and move controls | `uv run --no-sync pytest tests/test_planning_docs.py tests/test_check_task_move.py -q --no-cov` | `82 passed in 75.56s` | 0 |
| Retention file | `uv run --no-sync pytest tests/test_planning_retention.py -q --no-cov` | `39 passed` | 0 |
| New fixtures only | 8 node ids (the RS-1 block) | `8 passed` | 0 |
| Render file | `uv run --no-sync pytest tests/test_roadmap_render.py -q --no-cov` | `41 passed` | 0 |
| Lint | `uv run --no-sync ruff check .ai/tools/planning_retention.py tests/test_planning_retention.py tests/test_roadmap_render.py` | `All checks passed!` | 0 |
| Registry check | `uv run --no-sync python .ai/tools/roadmap.py check` | `verdict: 0 fail, 31 warn (exit 0)`; the pair `continuity: OBJ-016 ...` and `milestone-continuation: RTN-01 is in-progress with no open task` are the honest continuity pair, not regressions | 0 |
| Docs gate | `uv run --no-sync python .ai/tools/roadmap.py docs-audit --due` | `verdict: current (exit 0)`, next due `2027-01-11` | 0 |
| Render first | `uv run --no-sync python .ai/tools/roadmap.py render` | `already current`; `git status --porcelain` empty | 0 |
| Render second | same | `already current`; `git status --porcelain` empty | 0 |
| Idempotent acceptance answer | `uv run --no-sync python .ai/tools/roadmap.py milestone accept-apply AMD-01 --accepted-by maintainer --revision 40eaf034` (no `--apply`) | `archive row: already present`, `receipts: already present`, `keep (13)`, `verdict: dry run` | 0 |
| Fail-before reproduction | old module `1fb60f2d` + current test file in temp copy | `7 failed, 32 passed` | 1 |
| Forced-foreign preflight, old vs new | temp comparison script over the same fixture | refusal lines byte-identical (`shared-evidence`, then `decision-reference`) | — |
| Legacy-deliverables preflight, old vs new | temp comparison script | old `0` refusals; new `shared-evidence` + `live-task-reference` (W2) | — |

Pin verification: `git show 790529c1 -- tests/test_roadmap_render.py` changes exactly one constant,
`LIVE_REGION_SHA256` from `37976192…` to `d5a4bc99…` (one string inside the tuple). The render file is
41 passed at `HEAD`, including `test_live_region_bytes_are_pinned_to_the_baseline`, so the committed region
matches the pin.

## 6. Not run, and why

| Not run | Reason | Owner / input |
| --- | --- | --- |
| `milestone accept-apply AMD-01 --apply` (re-run) | The milestone is already applied at `790529c1`; re-running would not be evidence. The applied effect is verified from git instead. | None; recorded dry run at `4963f7fd` + applied effect. |
| Re-execution of the `AMD-01` dry run to re-read `keep (13)` item by item | The pre-apply tree is not checked out (no repo write allowed); the item list is a recorded reading. The count is corroborated by the idempotent answer. | Tech Lead, if item identity is required: `git archive 2c8eb118` into a sandbox and run `purge_scope`. |
| Docker / container checks | Hard constraint: none used, and the retention change has no container surface. | None. |

## 7. Findings for the maintainer

**W1 — warning: the sibling deferral's re-entry trigger is not durable.** `_add_mentioned` is untouched and
`OBJ-016.scope` (itself retained, owner `tech-lead`) records the class as a bounded deferral, but the specific
trigger — *before the acceptance of `PA-ING-05`, `PA-ING-06`, `IA-01` or `M03`* — lives only in
`.ai/plans/100-acceptance-retention-scope.md` and task `427`'s `out_of_scope`, both deleted when `RTN-01` is
accepted. The live instance is concrete: `.ai/tasks/validation/postaudit-implementation-validation.md` names
`PA-ING-05`, `PA-ING-06`, `IA-01` and `M03`, and no task names it in the fields the preflight reads (only a
comment in task `287`), so whichever of the four accepts first deletes a report the other three still read;
`.ai/tasks/validation/395-migration-report.md` names eight milestones and is named by task `395` only in
`closure.evidence`, so `PWF-01`'s acceptance deletes a report the other seven still name. In the fields the
preflight reads, **two** of the four multi-milestone reports are unprotected, not one; the plan's "three of
four" count includes closure evidence and a comment. *Action at `RTN-01` acceptance:* carry the trigger into
the archive disposal row (the `F41`/`F47`/`F58` pattern at `docs/roadmap/archive/2026.md`), or move it into the
objective scope text now. This is not a task `427` rework item. This verification report is itself under
`.ai/tasks/validation/`, names the same milestones and joins that class, so the durability action should cover
it too.

**W2 — observation: the shared claim reader widens the preflight to legacy `deliverables`.** `_file_targets`
now delegates to `_named_paths`, which reads both the `files` mapping and the legacy `deliverables` list. As a
result the preflight recognizes a foreign task's legacy-deliverable claim that the old code missed (fixture:
old `0` refusals; new `shared-evidence` + `live-task-reference`). Codes, owner names, per-artifact lines and
ordering are byte-identical on the forced `files`/plan/decision fixture, and the direction is strictly more
protective — it matches the plan's ownership table, which names `deliverables` — but the task's out-of-scope
sentence "its refusals are unchanged" is imprecise and should read "no refusal code is added, removed or
weakened; the refusal set may only grow". No live acceptance is blocked by this.

## 8. Role boundary and limits

- The one-line pin `LIVE_REGION_SHA256` in `tests/test_roadmap_render.py` is a `.py` change. The validator
  role could not edit `.py`, so a bounded implementor applied that line in `790529c1`; the diff is exactly one
  constant, and the render test is green at the committed revision. The report author edited no `.py`.
- The report author fixed nothing: no module, test, plan, task, ledger, registry or document was changed.
  Temporary comparison scripts and the old-module copy live under
  `C:\Users\Om\AppData\Local\Temp\opencode\rtn427-pre`, outside the worktree; the worktree was clean before
  and after every command.
- The sibling deferral was verified, not repaired. `C1`–`C3` are read at task scope; milestone acceptance and
  the archive disposal row remain the maintainer's/accepting actor's action.
