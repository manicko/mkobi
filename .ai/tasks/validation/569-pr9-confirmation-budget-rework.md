# Validation report — execution batch 512 rework member 569: PR #9 confirmation wall-budget finding `F-PR9-CI-CONFIRMATION-WALL-BUDGET-01` (PERF-04, OBJ-033)

- **Agent:** `validator` (independent batch Validator, subagent lane of an `implement-multiple-tasks` session)
- **Date:** 2026-12-29
- **Pinned validation revision:** `65ac1ac213a0968a9cc58e754a268c6e5764d3b5` (HEAD; `git rev-parse HEAD`), branch `worktree/mkobi-misty-pixel-73a051f6`, `git status --porcelain` empty before and after every check (final check: only this untracked report file)
- **Observed worktree:** `C:\py_dev\mkobi\.worktrees\misty-pixel` (linked worktree)
- **Revision pins reviewed:** base `3ca4f403459cacd3917c4c30fdb9bb12f2d385bd`; Phase A planning `6474c8aa354d3ebb7cec5aa23b5b944d86e6eb47`; implementation `bafa0dceb9d4a5fded1750b80ec6def03fc37247`; closure `65ac1ac213a0968a9cc58e754a268c6e5764d3b5`
- **Observed remote state (read-only `git ls-remote origin refs/heads/worktree/mkobi-misty-pixel-73a051f6 refs/pull/9/head`):** both `3ca4f403459cacd3917c4c30fdb9bb12f2d385bd`; local branch `[ahead 3]` — the three reviewed commits are **not pushed**. (The handoff brief said the remote head was `81d5b496…`; that SHA is an *ancestor* of `3ca4f403` — the PR #9 head observed at member `568` validation — and the remote has since advanced to `3ca4f403`. Either way, no remote write occurred from this worktree; see A-569-4.)
- **Validated unit:** batch-512 member `569` (dispatched through parent `512`, never as an independent task). Parent `512` stays `in-progress`; sibling `518` stays `pending` with the EXTEND amendments; closed `539`, `542`, `543` and every other closed record are untouched. Held/excluded tasks (`210, 252, 316, 362, 382, 414, 435, 551`) are untouched.
- **Read-only statement:** this report is **read-only evidence**. No source, test, task record, plan, doc, roadmap, milestone, objective or Git state was modified; no commit, push, merge, dispatch, rule-set/settings change, remote write, or secret / operator `.mkobot` file read or decryption was performed. The only durable file written is this report. Scratch under `.ai/tmp/` (the base-code RED reproduction copy and diff extracts) was removed; `git status --porcelain` is empty. The only network operation was the read-only `git ls-remote` above.
- **Acceptance authority:** milestone/objective acceptance remains the maintainer's (and the Product Owner's for any hosted PR #9 re-run, live publication or merge). This validator accepts or rejects the reviewed rework member only; it never accepts or closes milestone `PERF-04`, objective `OBJ-033`, parent batch `512` or member `518`.

---

## 1. Overall verdict

| Axis | Verdict | Basis |
| --- | --- | --- |
| **Delivery** | **ACCEPTED** | `F-PR9-CI-CONFIRMATION-WALL-BUDGET-01` is repaired. At the reproduced attempt-1 timings (`457.294 s` / `451.715 s`, remaining `442.706 s` / `448.285 s`) the unchanged full-attempt guard still refuses (`required 487.294` / `481.715`), and the delivered narrowed guard now admits the exceeded-cell-only attempt 2 (`required 258.647` / `255.858` ≤ remaining; `sufficient_for_attempt_2 true`), which the deterministic reproduction runs in `[candidate, base]` order on fresh stacks and completes at `637.294 s` / `631.715 s` (attempt 2 modelled at `180 s`, conservative against the observed `271.987 s` full attempt 2 = ~136 s/cell) inside the unchanged 900 s envelope (`tests/test_performance_regression.py:2654-2794`). Attempt 1 is unchanged (full `read_options` suite, `base → candidate`, group `read_options`). Narrowing applies only when the full attempt 2 is refused **and** `0 < len(exceeded) < attempt_1_cells` **and** a bounded single-cell group exists (`.ai/tools/performance_regression.py:7530-7571`); both cells are measured when attempt 1 exceeded in both (no narrowing); refusal remains `confirmation_wall_budget_insufficient`, `inconclusive`, exit 2, never a pass, never a third attempt (`:7621-7650`, `REGRESSION_CONFIRMATION_MAX_ATTEMPTS = 2` unchanged). Adjudication is unchanged in exact `Decimal` (`_combine_confirmation_ratios`, `:4606-4626`), counters stay both-attempt, and all 12 unchanged invariants hold (see §2.4). Diff limited to the 10 declared paths. |
| **Quality** | **ACCEPTED** | The narrowed adjudication is fail-closed by construction: a non-re-measured cell that carried an attempt-1 exceedance yields `attempt_cell_not_remeasured`, an unexpected attempt-2 cell yields `attempt_cell_unexpected`, a missing attempt-2 cell yields `attempt_cell_missing` (`.ai/tools/performance_regression.py:4672-4702`, `:4820-4842`) → typed no-pass, never a pass. The budget guard is conservative (ceiling-rounded per-cell scaling, `Decimal` comparison, full-attempt estimate retained, 30 s reserve kept, ratio clamped to ≤ 1, `:4518-4574`), and an optimistic estimate cannot produce a false pass because each arm's timeout is bounded by the remaining envelope wall and exhaustion is a typed no-pass/failure (`:7274-7345`, `:7364`). `build_runner_argv` validates the group against `SCENARIO_GROUPS` and the envelope cells (`:6872-6886`); `SCENARIO_GROUPS` gained only two subsets of the approved cells (`qualification_runner.py:153-165`); manifest, mode budgets, scenario/fixture modules, thresholds, noise rules, floors, reference, Makefile/workflow unchanged. Tests are additive only (21 + 3 new cases, no existing test modified, none skipped/xfailed/marked). Two minor observations (doc precision `F-569-DOC-01`; untested defensive guards `A-569-1`) and four advisories; none structural. |
| **Evidence** | **ACCEPTED** | Every claim independently re-run at HEAD: 698 focused tests passed; `ruff check`/`format --check` clean; `roadmap-check` 0 fail / 63 warn (pre-existing); container Python 3.12.15 `test-select` **619 passed, 5 skipped**, exit 0; closure helper `verify` accepted `65ac1ac2` (exit 0). Pre-fix RED independently reproduced in a scratch copy of the **base** production code (`3ca4f403`) against the **new** tests: `21 failed, 321 deselected` (performance) and `3 failed, 253 deselected` (runner) — exactly as recorded. Time-decomposition evidence re-derived from the reproduction artifacts: attempt-1 report has no `image_build_ms`/`stack_ready_ms`/`migrate_ms`/`duration_ms`/`raw_ms` fields (only wall clocks), and the published measurement walls `32.998` / `34.721` / `21.012 s` recompute exactly from shape `median_ms × 33`; the residual is truthfully labelled as residual. Hosted PR #9 re-run evidence is **not** claimed (left to Tech Lead / Product Owner). |

### **Overall verdict: `ACCEPTED WITH ADVISORIES`**

Blocking findings: **none** (`critical`: 0; `major`: 0). Minor wording finding **F-569-DOC-01** requires no rework of `569`. Advisories **A-569-1 … A-569-5** are optional. The residual outer gate (hosted PR #9 re-run of `ci-assurance-performance` at a pushed head) is a Tech Lead / Product Owner action, not a member defect.

---

## 2. Finding resolution validation (`F-PR9-CI-CONFIRMATION-WALL-BUDGET-01`) — independent of the implementor's summary

### 2.1 Reproduction baseline (artifacts at `.ai/tmp/pr9-perf/attempt-{1,2,3}/report.json`)

| Attempt | `regression_verdict.status` / `reason_code` | `exit_code` | `budget.attempt_1_elapsed` | remaining | required (pre-fix) | sufficient | outcome |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | (inconclusive) `confirmation_wall_budget_insufficient` | 2 | 457.294 | 442.706 | 487.294 | false | `no_pass` |
| 2 | (inconclusive) `confirmation_wall_budget_insufficient` | 2 | 451.715 | 448.285 | 481.715 | false | `no_pass` |
| 3 | `regression` `regression_boundary_exceeded` | 1 | 342.659 | 557.341 | 372.659 | true | `confirmed_regression`, attempt-2 `271.987 s`, 2 shapes + 6 counters confirmed |

Grep of `attempt-1/report.json` for `image_build_ms|stack_ready_ms|migrate_ms|duration_ms|raw_ms` returns **no match**; only `elapsed_wall_seconds` (`457.294`) occurs — the closure's statement that the `4f403` report did not retain arm-result timing fields is true. Recomputed measurement wall from `comparisons.matched_base.cells.*.shapes[].{base,candidate}.median_ms × 33` (`30 samples + 3 warmups`): **32.998 / 34.721 / 21.012 s** — matches the recorded figures exactly; residual `424.296 / 416.994 / 321.647 s` and job overhead `20.706 / 21.285 / 23.354 s` follow by subtraction (478 − 457.294 = 20.706).

### 2.2 Delivered mechanism (code read at `65ac1ac2`)

| Requirement (Tech Lead PERF-R22 re-entry ruling → PERF-R27) | Implementation | Verified |
| --- | --- | --- |
| Attempt 1 unchanged: full bounded suite, `base → candidate`, fresh stacks, `read_options` group | `execute_comparison` `:7236-7246` (non-confirmation arm order, `attempt_measured_cells = selected`, `attempt_scenario_group = None`); test `:2654-2794` asserts calls `[base, candidate]` with group `read_options` | yes |
| Narrowing only when a full attempt 2 cannot fit | `full_decision` first; `if not full_decision["sufficient"]` then narrow (`:7531-7558`) | yes |
| Narrow only to cells that exceeded in attempt 1; never both-exceeded; never wider | `_confirmation_exceeded_cells` (`:4242-4270`, shapes `median_regression is True` + required gated counters `regression_boundary_exceeded is True`); condition `0 < len(exceeded) < attempt_1_cell_count` (`:7544`); `_bounded_confirmation_scenario_group` matches an existing `SCENARIO_GROUPS` tuple exactly and inside `BOUNDED_PR_SCENARIOS` (`:4273-4290`) | yes; tests `:2946-3016` (both cells → no narrowing, full group) and `:3019-3080` (both exceeded + short budget → refuses, narrowed false) |
| Attempt 2 `[candidate, base]`, fresh isolated stacks, same comparators/thresholds/samples/warmups | arm order `:7237`; distinct run keys `-r2-` (`:7251-7259`); runner group only changes the cell selection (`qualification_runner.py:4528-4584`), scenario semantics untouched | yes; tests assert `[candidate, base]` and the narrowed `--scenario-group` at `:2700-2711`, `:2750-2760` |
| Non-exceeded cells/shapes/counters not re-measured, attempt-1 disposition standing | `_build_shape_confirmation_entries` `:4673-4699`, `:4735-4748`; `_build_counter_confirmation_entries` `:4821-4839`, `:4874-4885`; `adjudication` scope block `:7160-7168` | yes; tests `:2745-2770` (standing shapes/counters for `other_cell`), `:2797-2893` (`not_remeasured_cells`, `re_measured: false`) |
| Adjudication unchanged: `combined_ratio = sqrt((1+r1)*(1+r2))`, exact `Decimal`, strict `> +10 %`; counters confirmed only when exceeding in both attempts | `_combine_confirmation_ratios` untouched (`:4606-4626`); `confirmed = exceeded1 and exceeded2` (`:4886`) | yes; existing counterbalanced tests unchanged and passing; rescission tests `:2797-2893` assert `combined_ratio == round((1.25*0.9)**0.5, 6)` and `disposition == "rescinded"` |
| Budget guard conservative, 30 s reserve kept, ceiling | `_confirmation_scoped_estimate` (`:4518-4526`, `ROUND_CEILING` to ms, full ratio keeps elapsed); `_confirmation_budget_decision` (`:4529-4574`, `cells_2` clamped to `cells_1`, `remaining_dec >= required_dec` in `Decimal`, `margin_dec = 30.0`); `REGRESSION_CONFIRMATION_BUDGET_SAFETY_MARGIN_SECONDS = 30.0` and `PR_ENVELOPE_MAX_WALL_SECONDS = 900` unchanged | yes; truth table test `:3083-3125` covers 11 boundary cases incl. `(580.0, 320.0) → sufficient`, `(580.001, 319.999) → not`, `(342.659, 372.658) → not` |
| Refusal stays `confirmation_wall_budget_insufficient`, inconclusive, exit 2; never pass, never third attempt, no budget reset/extension | `:7621-7650` (`_finalize_confirmation_report(..., INCONCLUSIVE, CONFIRMATION_NO_PASS_BUDGET_REASON)`); `REGRESSION_CONFIRMATION_MAX_ATTEMPTS = 2`; no wall-budget mutation on the narrowing path | yes; test `:2895-2943` (760 s → 2 calls only, exit 2, `gate_passed False`, `attempted False`, narrowed required `410.0`, full `790.0`) |
| Time decomposition bounded, sanitized, report-only (gating false) | `_confirmation_time_decomposition` (`:4505-4515`, `gating: false`, `report_only: true`), per-cell `:4356-4411`, per-attempt `:4443-4502`, bounded walkers (64 / 4096 inspection caps, `:4309-4348`), attached at `:7614-7616` and `:7184-7186` | yes; tests `:3128-3203` (exact phase values, no `raw_ms` in serialized report, sanitization empty) and `:3207-3247` (absent timings → `None`, never gates) |
| Overlay/selection never widens approved cells | `build_runner_argv` rejects an unapproved or out-of-envelope group (`:6872-6886`); `test_build_runner_argv_bounds_the_scenario_group_to_the_envelope` (`:3250-3267`) expects `UsageError` for `all` and `ten_x` on `pr_bounded` | yes |
| `first_stage_approved` behaviour, `542` veto, `543` per-read targets | `_regression_confirmation_allowed` / `_regression_confirmation_trigger_reason` untouched; `_target_verdict` receives the attempt's own cells (`:7484`) | yes; existing tests unchanged and passing |

### 2.3 Nothing the closed 539 / 542 / 543 controls proved is weakened

| Control | Status at HEAD | Evidence |
| --- | --- | --- |
| Strict `> +10 %` boundary, exact `Decimal`, `+10 %` exactly is within boundary | unchanged | `_combine_confirmation_ratios` blob context unchanged (`:4606-4626`); existing tests unchanged and passing |
| 15 % `pr_bounded` noise rule | unchanged; noise is evaluated per cell from raw evidence and is cell-count independent (`:1756-1819`) so a narrowed one-cell report is evaluated by the same rule | `PR_ENVELOPE_NOISE_MAX_DRIFT_FRACTION` not in diff |
| 5 % reference / qualification rule | unchanged | not in diff |
| CPU 5.0 pp / memory 32 MiB floors, relative-only counters | unchanged | no constant in diff; `_confirmation_kind`/counter logic untouched |
| `PERF-R18` protected reference and gating state, publication-stage advisory | unchanged | `_confirmation_report_validity` (`:4906-4951`) untouched; reference path unmodified |
| `542` fixed-reference veto (never retry a fixed failure) | unchanged | trigger path unmodified (`:4186-4210` region); fixed-reference `REGRESSION` still denies |
| `543` per-read absolute targets | unchanged | `_target_verdict` unmodified; narrowed attempt uses its own measured cells only |
| Routing / envelope / no-pass rules | unchanged | `required_cells = selected_cells or envelope.cells` (`:5746`) |
| Workflow job `ci-assurance-performance` (`timeout-minutes: 15`, handles, permissions, retention), `Makefile.ps1`, manifest, scenario/fixture modules, dependencies | unchanged | `git diff --name-status 3ca4f403..HEAD` (§4.1) lists none of them |
| No active regression check disabled or made advisory | unchanged; `time_decomposition` is `gating: false, report_only: true`, same status as the pre-existing `diagnostics` / `host_probe` | `:4505-4515`; only `adjudication_scope()` added fields are metadata |
| Both cells measured when attempt 1 exceeds in both | yes | `:7544` strict `<`; tests `:2946-3016` and `:3019-3080` |

### 2.4 Boundary checks the reviewer considered and rejected as findings

- **A narrowed shape that did not exceed in attempt 1 is not re-adjudicated even if attempt 2 is slow** (`:4735-4748`). This is the ruling's "attempt-1 disposition standing" and is conservative: attempt 1 is the unchanged full run, and a shape that did not exceed there could not trigger confirmation; confirming on attempt-2 evidence alone would break the both-attempt rule. No gate weakening.
- **The per-cell ratio scaling is linear** (see A-569-3). Non-scaling attempt overhead (~20.7–23.4 s observed) is within the 30 s reserve, and an underestimate fails closed: each arm's `timeout` is `arm_remaining` (`:7364`) and wall exhaustion is a typed FAIL / `confirmation_wall_budget_insufficient` no-pass (`:7274-7345`).
- **Default budget block now always carries `required_seconds`** (was absent in the empty record; `:4022`). Additive schema consistency, no consumer broken (698 tests pass).
- **Policy summary line now says `PERF-R22+PERF-R27`** (`:7876`) and `REGRESSION_CONFIRMATION_SOURCE` names the re-entry (`:155-159`); both documented at `docs/06-backend/testing.md:2513-2516`; no other surface quotes the old string (grep).

---

## 3. Evidence reproduced by this validator

| # | Command (workdir `C:\py_dev\mkobi\.worktrees\misty-pixel`) | Result |
| --- | --- | --- |
| 1 | `git status --porcelain; git log --oneline -5; git rev-parse HEAD` | clean; `65ac1ac2` HEAD, parent `bafa0dce`, `6474c8aa`, base `3ca4f403` |
| 2 | `git diff --name-status 3ca4f403..HEAD` | 10 files: `.ai/plans/112-…md` (M), `.ai/tasks/done/569-…_DONE.yaml` (A), `.ai/tasks/todo/512-…yaml` (M), `.ai/tasks/todo/518-…yaml` (M), `.ai/tools/performance_regression.py` (M), `.ai/tools/qualification_runner.py` (M), `docs/00-overview/decision-register.md` (M), `docs/06-backend/testing.md` (M), `tests/test_performance_regression.py` (M), `tests/test_qualification_runner.py` (M). No `.github/`, `Makefile.ps1`, `pyproject.toml`/`uv.lock`, manifest, reference, scenario/fixture, `.agents/`, `.codex/`, `.opencode/`, `AGENTS.md`, `CODEOWNERS` change |
| 3 | closure helper `uv run --no-sync python .agents/skills/implement-multiple-tasks/scripts/check_task_move.py verify .ai/tasks/todo/569-…yaml 540996f6… 1c754309… 65ac1ac2…` | `Verified task move in 65ac1ac213a0968a9cc58e754a268c6e5764d3b5`, exit 0 |
| 4 | `uv run --no-sync pytest -q --no-cov tests/test_performance_regression.py tests/test_qualification_runner.py tests/test_ci_assurance_workflow.py tests/test_planning_docs.py tests/test_roadmap_render.py` | **698 passed** in 80.31 s, exit 0 |
| 5 | `pytest --collect-only -q` per file | 342 / 256 / 26 / 33 / 41 = 698 — matches the closure counts exactly |
| 6 | `uv run --no-sync ruff check .ai/tools/performance_regression.py .ai/tools/qualification_runner.py tests/test_performance_regression.py tests/test_qualification_runner.py` | `All checks passed!`, exit 0 |
| 7 | `uv run --no-sync ruff format --check` (same four files) | `4 files already formatted`, exit 0 |
| 8 | `.\Makefile.ps1 roadmap-check` | `verdict: 0 fail, 63 warn (exit 0)` — pre-existing warning set |
| 9 | `pwsh -NoProfile -NonInteractive -File ./Makefile.ps1 test-select tests/test_performance_regression.py tests/test_qualification_runner.py tests/test_ci_assurance_workflow.py` | **619 passed, 5 skipped** in 58.98 s, exit 0; skips are the pre-existing environment guards (`node`/frontend tools line `tests/test_ci_assurance_workflow.py:1433`; `pwsh` required at `:1634, :1693, :1720, :1770`) — none in the changed modules |
| 10 | Pre-fix RED reproduced: `git archive 3ca4f403 tests/dashboard_packages tests/conftest.py .ai/tools pyproject.toml docker` → `.ai/tmp/red-569`, HEAD `tests/test_performance_regression.py` + `tests/test_qualification_runner.py` copied in, `.venv/Scripts/python.exe -m pytest -q --no-cov … -k "observed_pr9 or narrowed_attempt_2 or attempt_2_measures_both or attempt_2_refuses_without_narrowing or confirmation_budget_guard_scales or report_carries_bounded or time_decomposition_is_report_only or build_runner_argv_bounds"` | **21 failed, 321 deselected**, exit 1 — exactly the recorded RED |
| 11 | Same scratch copy, `-k "single_read_cell or scenario_groups_never_widen"` | **3 failed, 253 deselected**, exit 1 (`KeyError: 'read_options_baseline_1x'` at the new test) — exactly the recorded RED |
| 12 | Reproduction artifacts: `Get-Content .ai/tmp/pr9-perf/attempt-N/report.json` inspected via grep | §2.1 table; attempts 1/2 `confirmation_wall_budget_insufficient` exit 2, attempt 3 `confirmed_regression` exit 1, attempt-2 `271.987 s`; `attempt-1/report.json` has no `image_build_ms`/`stack_ready_ms`/`migrate_ms`/`duration_ms`/`raw_ms` |
| 13 | Recomputed measurement wall from the three reports (`uv run --no-sync python -c …`) | `32.998` / `34.721` / `21.012 s` — exact match to the closure evidence |
| 14 | `git ls-remote origin refs/heads/worktree/mkobi-misty-pixel-73a051f6 refs/pull/9/head` | both `3ca4f403…`; local ahead 3, **no push** |
| 15 | `git show 6474c8aa -- docs/ROADMAP.md` and `git show 65ac1ac2 -- docs/ROADMAP.md tests/test_roadmap_render.py`; `git diff 3ca4f403..HEAD -- docs/ROADMAP.md tests/test_roadmap_render.py` | planning render pinned `569` at `S4`; closure re-render is **net byte-identical** to base (569 closed → not an open member), `LIVE_REGION_SHA256` back to base value; `roadmap-check` 0 fail |
| 16 | `grep "attempt_cell_not_remeasured|attempt_cell_unexpected" tests` | no matches → A-569-1 |
| 17 | `grep` for old policy/source strings (`PERF-R22 / Tech Lead design ruling`, `attempt_2_arm_order=candidate_first`) across repo | only `.ai/tools/performance_regression.py:157-158` and `:7876`; no doc/test quotes a stale value |
| 18 | Heading/anchor checks: `grep "Counterbalanced bounded regression confirmation" docs/06-backend/testing.md`; register table headings | heading `#### Counterbalanced bounded regression confirmation (PERF-R22)` at `testing.md:2348` (anchor `#counterbalanced-bounded-regression-confirmation-perf-r22` resolves; in-body link at `:2196`); `PERF-R27` at `decision-register.md:150`, last row of the `## Performance and single-pass processing` table (`:122`) immediately after `PERF-R26` (`:149`) and before `## Capacity and admission` (`:152`) |

---

## 4. Closure and scope integrity

### 4.1 Declared-path scope

`git diff --name-status 3ca4f403..HEAD` (command 2) shows **exactly** the ten declared paths: the two tools, the two test files, the two docs, the plan, the task-record move, and the `512`/`518` planning amendments. `docs/ROADMAP.md` and `tests/test_roadmap_render.py` were touched in the planning and closure commits and net to zero at HEAD (command 15); the pin is consistent (`roadmap-check` 0 fail). No dependency, workflow, Makefile, manifest, threshold, protected-reference, exception-manifest or CODEOWNERS change. No `.github/` path in the diff.

### 4.2 Task record (`569` → `done`, closure block)

- `status: done`; `closure.state: done`, `closed_by: implementor`, `closed_at: '2026-12-29'`, `revision: bafa0dceb9d4a5fded1750b80ec6def03fc37247` (`DONE.yaml:457-461`). The closure revision equals the implementation commit; the closure commit `65ac1ac2` adds only the record move + re-render + pin.
- Evidence entries cover: the finding repair at `bafa0dce`; the time decomposition table (build / stack start / data preparation / measurement / cleanup) with sources and the explicit residual basis; the adapted budget rule with the 30 s reserve and the four worked numbers; RED-before-fix (21 + 3, reproduced in commands 10–11); GREEN host counts (reproduced: command 4–5); container GREEN (reproduced: command 9); deliberately updated existing tests = **none** (confirmed: both test diffs are pure insertions, one hunk each); documentation evidence; scope statement. Truthful and independently reproducible.
- `acceptance_criteria` AC1–AC9 each map to a verified item in §2.2/§2.3: AC1 decomposition (§2.1, §3 command 13); AC2 overhead preservation (cells/groups only, §2.2); AC3 narrowed attempt 2 in candidate→base order with unchanged adjudication (§2.2, §2.3); AC4 budget guard and fail-closed (§2.2); AC5 user acceptance reproduced (§2.2 row 1, tests `:2654-2794`); AC6 invariants (§2.3); AC7 tests (additive, §5); AC8 documentation (§6); AC9 scope (§4.1).
- `out_of_scope` records the attempt-3 `confirmed_regression` on runtime-identical code as an observation not absorbed here — it is **not** claimed as delivered; the closure evidence mentions it only as context. Honest.
- Helper `verify` passes (command 3) with the recorded digests `540996f6…` (record) and `1c754309…` (protected).

### 4.3 Planning-state integrity

- `512` `status: in-progress` unchanged except the appended `batch_context` revision entry (`6474c8aa`, `.ai/tasks/todo/512-…yaml:1136-1203`) recording finding, ruling, edges and documentation obligations.
- `518` stays `pending`: `depends_on` gains `'569'`, `verifies` gains `'569'`, `source_findings` gains `F-PR9-CI-CONFIRMATION-WALL-BUDGET-01`, one verification step appended, and two append-only `amendments` entries whose `superseded` lists hold the original `verifies` (38 ids) and `depends_on` (37 ids) verbatim; executor, pass criteria and documentation surface otherwise unchanged.
- Closed `539`, `542`, `543` and every other closed record absent from the diff; held/excluded tasks absent; no status, milestone or objective transition.

---

## 5. Tests: quality and independence

- **Coverage of the three required behaviours**:
  - *Confirmed exceedance under the narrowed scope*: `test_observed_pr9_timing_narrows_attempt_2_to_exceeded_cell_and_confirms` (`:2654-2794`, both observed timings `457.294` / `451.715`, both parameterised directions) asserts the verdict, exit code 1, the exact `[base, candidate, candidate, base]` order, the groups `read_options` / `read_options` / narrowed / narrowed, the budget (`required_seconds`, `sufficient`, `attempt_2_narrowed`, `scope_fraction 0.5`, `full_attempt_2_sufficient False`), the adjudication (`confirmed_regression` for the exceeded shape with `combined_ratio 1.25`, standing `within_boundary` for the non-exceeded shape and for every shape/counter of the other cell with a single attempt-1 record), `not_remeasured_cells == [other_cell]`, no `raw_ms`, bounded size. Positive control: the confirmed case. Negative control: `attempt_2_measures_both_cells_when_attempt_1_exceeds_in_both` (`:2946-3016`, no narrowing, both cells, all entries `re_measured True`) and `attempt_2_refuses_without_narrowing_…` (`:3019-3080`, both cells + short budget → refuse, `attempt_2_narrowed False`, 2 calls).
  - *Rescinded exceedance*: `test_narrowed_attempt_2_rescinds_attempt_1_exceedance_within_budget` (`:2797-2893`, parametrised over `shape` and `counter`) asserts `pass` / exit 0 / `rescinded_pass`, the narrowed group, `attempt_2_cells == ["baseline_1x"]`, the exact combined ratio `round((1.25*0.9)**0.5, 6)`, `disposition == "rescinded"`, `attempt_1_disposition_standing False`, and the standing entries of the other cell.
  - *Insufficient budget*: `test_narrowed_attempt_2_insufficient_budget_fails_closed_no_pass` (`:2895-2943`: 760 s → narrowed required `410.0` > remaining `140.0` → inconclusive, `confirmation_wall_budget_insufficient`, `gate_passed False`, exit 2, **2 calls only**, `attempted False`, `attempt_2_narrowed True`, attempts list length 1). Positive control for the guard: truth table `:3083-3125` (11 cases, including exact-equality and 1 ms over).
  - *Report-only diagnostics*: `:3128-3203` asserts exact phase seconds, no `raw_ms`, `find_sanitization_problems == []`; `:3207-3247` asserts absence is `None`, never gates.
  - *Runner groups*: `tests/test_qualification_runner.py:7193-7238` (only the selected cell runs — one scenario subprocess, the other cells `not_selected`, cleanup proved) and `:7241-7253` (every group non-empty, duplicate-free, subset of `APPROVED_FIRST_STAGE_CELLS`; `all` and `read_options` unchanged).
- **Pre-fix RED is genuine and reproducible** (commands 10–11): the new tests fail against the base production code exactly as recorded (`21 failed, 321 deselected`; `3 failed, 253 deselected`). Note: in my first partial archive the two runner cases reported as *errors* (missing `docker/docker-compose.yml` fixture in the scratch copy); after archiving `docker/` they fail as `KeyError: 'read_options_baseline_1x'` — this was a scratch-copy artifact only, the implementor's "3 failed" is correct.
- **No existing test weakened/removed/skipped/marked**: both diffs are single pure-insertion hunks (`test_performance_regression.py` +742 at `:2528`; `test_qualification_runner.py` +69 at `:7185`); added lines contain only `@pytest.mark.parametrize`; no `skip`/`xfail`; collection counts rose 321 → 342 and 253 → 256; environment not widened (no conftest/pyproject/workflow change).
- **Gaps (advisory A-569-1)**: the two new fail-closed branches `attempt_cell_not_remeasured` and `attempt_cell_unexpected` have no direct test; they are unreachable through the current selection logic and are conservative, so not blocking.

---

## 6. Documentation accuracy

- `docs/06-backend/testing.md` `#### Counterbalanced bounded regression confirmation (PERF-R22)` (`:2348`) keeps the anchor and was updated with: the PERF-R27 re-entry ruling and condition (`:2364-2378`), the time decomposition evidence (`:2380-2394`), the overhead reduction that preserves validity (`:2396-2408`), the guard formula and the 30 s reserve with the both-cells rule (`:2409-2422`), reversed order and narrowed scope (`:2423-2434`), unchanged adjudication plus `attempt_1_disposition_standing` (`:2435-2457`), the extended typed report record and `adjudication` scope (`:2458-2480`), report-only `time_decomposition` (`:2481-2501`), and the unchanged-invariants list incl. `542`/`543` (`:2502-2516`). Values match the code (formula, `ROUND_CEILING`, reserve, field names, fail-closed reason). In-body links resolve; the register row links to the section (command 18).
- `docs/00-overview/decision-register.md`: exactly one **appended** row `PERF-R27` at `:150`, after `PERF-R26` (`:149`), status `active`, naming `PERF-R22` as re-entered, with rejected alternatives, owner `tech-lead`, the authority statement, evidence (run `52360506946` attempts 1-3 at `3ca4f403`) and links. No existing row rewritten or marked superseded (the diff hunk is a pure `+` line).
- No other doc or role surface changed (`.agents/`, `.codex/`, `.opencode/`, `AGENTS.md`, process document, playbook, `docs/ROADMAP.md` net-zero) — §4.1.
- **F-569-DOC-01 (minor, wording precision):** `testing.md:2427-2428` and the `PERF-R27` row say the narrowed attempt 2 "measures only the cells, shapes and gated counters that exceeded in attempt 1". The selection granularity is the **cell**: within the narrowed cell the scenario still measures all its shapes and required counters; only attempt-1 exceedances are *confirmation targets* (the immediately following sentences and `testing.md:2444-2448` say this precisely). Optional rewording; no code or gate impact.

---

## 7. Findings

| ID | Severity | Finding | Evidence | Action |
| --- | --- | --- | --- | --- |
| F-569-DOC-01 | minor (`DOC-UPDATE` precision) | Narrowed-scope sentence says "measures only the cells, shapes and gated counters"; selection granularity is the cell, adjudication narrows to exceedances. Clarified in the next sentences. | `docs/06-backend/testing.md:2423-2439` vs `.ai/tools/performance_regression.py:4242-4290`, `:4735-4748`, `:4874-4885`; `docs/00-overview/decision-register.md:150` | Optional wording; no rework of `569` required |
| A-569-1 | advisory | Defensive fail-closed branches `attempt_cell_not_remeasured` / `attempt_cell_unexpected` are untested. | `.ai/tools/performance_regression.py:4674-4675, :4681-4682, :4822-4823, :4827-4828`; `grep` in `tests/` → no matches | Add a negative control in a later task |
| A-569-2 | advisory | `_confirmation_publication_ms` sums every numeric leaf in `timings.publication`; the scenario's publication block contains overlapping totals (`publish_ms` ≈ `queue_wait_ms` + `create_ms`/`finalize_ms`; `tests/dashboard_packages/fixtures/qualification-first-stage.reference.json:391-423`), so `data_preparation_seconds` is an upper bound and the residual `cleanup_seconds` is clamped at 0 in the worst case. Report-only (`gating: false`). | `.ai/tools/performance_regression.py:4309-4348`, `:4360-4390`; fixture `:391-423` | If a future re-entry relies on the decomposition, document the sum as an upper bound or sum named non-overlapping stage keys |
| A-569-3 | advisory | The guard's per-cell ratio scaling assumes linear cost; non-scaling attempt overhead is covered by the 30 s reserve. No false-pass path (arm timeout = `arm_remaining`; exhaustion is typed FAIL/no-pass). Consider stating this rationale next to `CONFIRMATION_BUDGET_ESTIMATE_BASIS`. | `.ai/tools/performance_regression.py:4518-4526`, `:164-172`, `:7274-7345`, `:7364` | Optional documentation note |
| A-569-4 | advisory (bookkeeping) | The handoff brief and the planning text (`.ai/plans/112-…md` EXTEND, `512` `batch_context`) record "PR #9 … remote branch head `81d5b496`". Live read-only `git ls-remote` shows `refs/heads/worktree/mkobi-misty-pixel-73a051f6` and `refs/pull/9/head` = `3ca4f403`; `81d5b496` is an ancestor (the head seen at member `568` validation). No push occurred from this delivery (local ahead 3). | command 14; `git merge-base --is-ancestor 81d5b496 3ca4f403` → exit 0 | Record-only; the finding evidence at `3ca4f403` is unaffected |
| A-569-5 | advisory (bookkeeping) | Plan 112 EXTEND and `512` `batch_context` still link the `569` record at its planning-time `todo/` path; it now lives under `.ai/tasks/done/…_DONE.yaml`. Normal for append-only plan text. | `.ai/plans/112-…md` EXTEND; `.ai/tasks/done/569-…_DONE.yaml` | None |

---

## 8. Rollout / dependency analysis

- **Ordering:** `539 → 569` (lineage prerequisite, closed) and `569 → 518` (integrated verification). No cycle; `512` is the batch parent. `569` is closed; `518` remains the next pending member and now verifies the narrowed path as well.
- **Backward compatibility:** default-argument callers of `_confirmation_budget_decision` (`attempt_1_cells=1`, `attempt_2_cells=None`) get the exact pre-existing estimate `elapsed + 30`; `build_runner_argv` with no `scenario_group` resolves the envelope group and validates it (both built-in envelopes pass: `read_options ⊆ BOUNDED_PR_SCENARIOS`; `all == APPROVED_FIRST_STAGE_CELLS ⊆ envelope.cells`). `SCENARIO_GROUPS` additions are subsets and duplicate-free. Existing report fields keep their names and meaning; new fields are additive.
- **Rollback:** the implementation is one commit (`bafa0dce`, tool + docs + tests) followed by a lifecycle commit; reverting it restores the pre-fix guard and the two accepted refusal outcomes without touching Python 3.12 evidence, meaningful because no schema or migration is involved. The `PERF-R27` register row is append-only and would remain accurate as a historical record of the ruling even if the code were reverted (the ruling itself stands).
- **Residual gate (not a member defect):** the hosted `ci-assurance-performance` run on PR #9 will only re-execute after the Tech Lead/Product Owner pushes a head carrying `bafa0dce` and re-runs the gate; nothing in this delivery pushed, dispatched or claimed that run.

---

## 9. Checks run / checks not run

**Run (all at `65ac1ac2`, host Python 3.13.14 unless noted):** the five focused pytest files (698 passed); per-file collection (342/256/26/33/41); `ruff check` and `ruff format --check` on the four changed Python files; `.\Makefile.ps1 roadmap-check` (0 fail, 63 pre-existing warns); container `.\Makefile.ps1 test-select` on the three modules (Python 3.12.15, 619 passed, 5 skipped, exit 0); closure helper `verify`; pre-fix RED reproduction in a scratch copy of base `3ca4f403` (21 failed / 3 failed); artifact number re-derivation; diff/scope/plan/register/heading inspections; read-only `git ls-remote`.

**Not run (and not claimed):** the hosted GitHub Actions workflow (`ci-assurance-performance`, `timeout-minutes: 15`) or any GitHub API/checks call — no push and no authorized re-run; the full pytest suite (the targeted infiltration is out of scope for this member and remains the `518` / prepared-PR `worktree-finish main` stage); a live `agent-review` check run (no open-PR designation for this review, and this is a member validation, not the merge gate); Docker compose rebuild of the test image (the container run used the existing `test-app` image via `test-select`). No live hosted re-run evidence is claimed by `569`; where it is mentioned it is explicitly attributed to the Tech Lead / Product Owner.

---

## 10. Sign-off

- **Verdict:** `ACCEPTED WITH ADVISORIES` (Delivery ACCEPTED, Quality ACCEPTED, Evidence ACCEPTED).
- **Blocking findings:** none.
- **Report path:** `.ai/tasks/validation/569-pr9-confirmation-budget-rework.md` (untracked; not committed).
- **Acceptance limits:** this accepts rework member `569` only. Milestone `PERF-04`, objective `OBJ-033`, parent batch `512` and member `518` remain open; their acceptance is the maintainer's (and the Product Owner's for the hosted PR #9 re-run, live publication and merge).

**Signed:** independent batch `validator`, pinned to `65ac1ac213a0968a9cc58e754a268c6e5764d3b5`, 2026-12-29.
