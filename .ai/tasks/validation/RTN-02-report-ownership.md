# RTN-02 — independent verification of report ownership (task 431)

| Field | Value |
| --- | --- |
| Task verified | `431` — "Select only the milestone's own reports into the acceptance purge scope" (`RTN-02`, objective `OBJ-018`) |
| Implementation commit | `a59c075981a19a6cec963c3b86a668c4263092d3` — `fix(RTN-02): decide acceptance-report disposal by ownership (431)` |
| Closure commit | `1b73d8bbd6c3ee0e229be389fdc6914a11f61cda` — `chore(RTN-02): close 431 on the ownership rule and the two live readings` |
| Revision qualified | `1b73d8bb`, tree clean |
| Environment | Windows, PowerShell 7; Python 3.13.14; pytest 9.1.0; ruff 0.15.17; `uv run --no-sync`. **Host only: no Docker and no container was started**; `neon-pixel` was never opened |
| Validator | Independent validator lane. It implemented none of `431`, fixed nothing, closed nothing, and wrote only this report |
| Subject under test | `.ai/tools/planning_retention.py` (`_add_mentioned`, `_report_claimed_by_own`, `_claimed_by_own_records`, `_names_milestone`, `_path_named_milestones`, `_foreign_claims`), `tests/test_planning_retention.py`, and the two live acceptance dry runs |

## Verdict

**`ACCEPTED WITH ADVISORIES` for the implementation; `REQUIRES REWORK` for the record's evidence.**

The ownership rule is implemented once, the preflight is byte-identical to the pre-change module, and the report
disposal behaves correctly in both live directions. Two of the task's own acceptance criteria are, however,
contradicted at the qualified revision: one of the seven fixtures does **not** fail on the pre-change module, and the
`RTN-01` dry run **does** carry a `refuse [` line at `1b73d8bb` that it did not carry at `a59c0759`. Neither is a code
regression; both make the closure's evidence inaccurate and must be re-based or re-run, and the second one blocks
`RTN-01`'s acceptance until its plan's ownership is decided. Findings `F1`–`F3` below are the required corrections.

## 1. The rule, as implemented

`_add_mentioned` no longer reads document text. For every file under the three report trees it asks two questions:

1. `_report_claimed_by_own` — the path's own **name** claims this milestone and no other (`_names_milestone`,
   whole-token, case-insensitive, over the registry's ids); or, when the path carries no milestone id, one of the
   milestone's own records claims it: a task's `source_reference`, a `files`/`deliverables` target, a
   `closure.evidence` citation, or the milestone plan's citation.
2. `_foreign_claims` — any other owner claims it: another milestone named on the path, another milestone's plan
   citation, another milestone's task `source_reference`/`files`/`deliverables`/`closure.evidence`, or a
   decision/ADR claim. A non-empty result excludes the path.

The same `_foreign_claims` is the preflight's reader, so construction and guard cannot disagree. `_mentions` and the
text scan it served are gone (grep for `_mentions` returns no definition or call). Verified by reading the code, by
extracting each function from `4752b043` and from `HEAD`, and by diffing them.

| Function | At `4752b043` vs `HEAD` | Evidence |
| --- | --- | --- |
| `cleanup_preflight` | **byte-identical** (1 815 characters, every line equal) | extracted both copies and compared |
| `REFUSAL_CODES` | **identical** (every code, message and order) | extracted both blocks and compared |
| `_add_research`, `_add_scratch` | **identical** | same extraction |
| `_foreign_claims` | extended: a name claim for the three report trees, a `closure.evidence` claim, the "a citation never transfers a named artifact" rule | same extraction; lines 989–1069 |
| `_add_mentioned` | replaced: no text read; own-claim then foreign-claim | lines 698–734 |
| `_mentions` | removed | no definition, no call site |

## 2. The seven new fixtures

`tests/test_planning_retention.py` gains exactly seven functions (39 → 46 tests in the module):

| Fixture | What it proves |
| --- | --- |
| `test_the_mutual_reports_each_belong_to_their_own_milestone` | the live shape: two reports naming each other, each owned, each scope excludes the other's |
| `test_a_report_cited_only_by_the_milestones_own_closure_evidence_is_deleted` | own `closure.evidence` is a claim |
| `test_a_report_cited_only_by_another_milestones_closure_evidence_is_retained` | a foreign closure citation is not a disposal right |
| `test_a_mention_only_report_is_retained` | a mention is not a claim |
| `test_a_report_two_milestones_claim_is_retained_by_both` | a joint, unnamed report is retained by both |
| `test_a_report_named_for_a_milestone_is_disposable_only_to_it` | the path name outranks a foreign citation |
| `test_the_preflight_still_refuses_a_forced_foreign_report` | the unchanged guard still returns `shared-evidence` (plus `decision-reference`) |

**Current module:** `uv run --no-sync pytest tests/test_planning_retention.py -q --no-cov` → **46 passed**, exit `0`,
13.83 s.

**Before the change:** I archived the pre-change tree (`git archive 4752b043` into `.ai/tmp/rtn02-base-4752b043`),
copied the current test module into it, and ran the seven new tests against the old `planning_retention.py` with the
archived fixture repository. Result: **6 failed, 2 passed** (the eighth selected test is the pre-existing
`test_the_preflight_still_refuses_a_forced_foreign_research_record`, which passes in both). The six failures are the
behaviour the fix changes — for example `m2-verification.md` and `joint-review.md` are selected into M1's old
mention-based scope, `closed-on-alpha.md` is absent from M1's old scope, and the forced foreign report yields only
`decision-reference` where the new guard also yields `shared-evidence`.

**The exception is `test_a_report_two_milestones_claim_is_retained_by_both`.** It **passes** on the pre-change
module, because the fixture's report text (`"A joint review of two milestones."`) names neither milestone, and the old
selector retained every report it did not see mentioned. The fixture therefore does not demonstrate a fixed defect —
it demonstrates a behaviour the old code happened to have for the wrong reason. This is finding `F1`.

## 3. The two live dry runs

Both were run read-only (no `--apply`; `git status` clean before and after).

### `RTN-01`

| Revision / tree | Result |
| --- | --- |
| At the implementation commit's own state (`a59c0759`, archive run with `-Root`) | `delete (3)`: the plan `100-acceptance-retention-scope.md`, `done/427…`, and its **own** `RTN-01-retention-scope.md`; `keep (8)`; **no `refuse [` line**; the `PWF-01` verification report is in neither list. This is exactly what the closure quotes |
| At the qualified revision (`1b73d8bb`, live tree) | `delete (3)` — same three, own report still deleted; `keep (8)`; the `PWF-01` report is in neither list; **one `refuse [shared-evidence]` line**: `.ai/plans/100-acceptance-retention-scope.md: referenced by task 431 of RTN-02 (owner tech-lead); another milestone closed on the artifact` |

The cause is exact and verifiable: the closing commit `1b73d8bb` writes task `431`'s `closure` block, whose evidence
text names `.ai/plans/100-acceptance-retention-scope.md`. `_foreign_tasks` includes every task outside the milestone,
and `_closure_cites` reads a done task's `closure.evidence`; at `a59c0759` task `431` was still `pending` in `todo/`
with no closure, so nothing claimed the plan. The closure's own evidence therefore created the claim that now refuses
`RTN-01`'s plan. The guard is behaving as designed; the quoted reading is revision-scoped and no longer true at the
revision it is attached to. This is finding `F2`.

### `PWF-01`

`accept-apply PWF-01 --accepted-by validator --revision 1b73d8bb` (dry run) prints **four** refusal lines (three
`open-objective`, one `open-task` — the same four the closure records), `delete (275)` and `keep (9)`. The `RTN-01`
verification report is **absent** from the set (neither deleted nor kept), and the milestone's own trace documents are
**present**: `a19`–`a24` **and** `a37` — seven files under `.ai/tasks/validation/pwf-01-traces/`. The closure says
"the six own trace documents `a19`-`a24`"; the set carries seven. This is finding `F3`.

The report-selection direction the task exists to fix holds in both runs: each milestone's own report is disposable,
and neither milestone's report enters the other's scope.

## 4. Documentation and docstring

- `docs/00-overview/development-process.md:258` (Validation and rework) and the Deleted-at-acceptance row
  (`:269`) now state the ownership rule: a report is owned when its path names the milestone as a whole token, or when
  its path names no milestone and exactly one milestone claims it through its plan, a task's evidence source, a
  produced deliverable or the verification evidence a task closed on; a mention is retained and a report another
  milestone is named for or claims is never disposed of. Read at the qualified revision; consistent with the code.
- The module docstring's disposable-class paragraph states the same rule, including "a mention is not a claim" and
  that the orphan rule, not the acceptance pass, removes an unclaimed artifact.
- `roadmap.py check` is `0 fail, 23 warn` (exit `0`) — no new failure.
- `ruff check .ai/tools/planning_retention.py tests/test_planning_retention.py` → `All checks passed!`, exit `0`.

## 5. Findings

| # | Class | Finding | Required action | Owner |
| --- | --- | --- | --- | --- |
| `F1` | `DOC-UPDATE` | Task `431`'s acceptance criterion 3 says the mention-only **and two-claimant** fixtures both fail at `4752b043`. Measured: 6 of 7 fail; `test_a_report_two_milestones_claim_is_retained_by_both` **passes** on the pre-change module, because the old selector retained every un-mentioned report | Restate the before/after evidence to the six fixtures that genuinely fail, or give the two-claimant fixture a premise the old rule would act on and re-measure. Do not claim a before-failure that does not reproduce | `tech-lead` |
| `F2` | `SPEC-DEVIATION` (record evidence) | The closure says the `RTN-01` dry run has "no `refuse [` line at all". True at `a59c0759`; **false at `1b73d8bb`**, where one `shared-evidence` line refuses `RTN-01`'s own plan because task `431`'s closure evidence cites it. Consequently `RTN-01` cannot be accepted while that claim stands | Re-run the reading at the closing revision and record the `shared-evidence` line with its cause and owner, or state the reading as revision-scoped to `a59c0759`; then decide the plan's ownership (clear the citation, or retain the plan as shared evidence) before `RTN-01`'s acceptance | `tech-lead` |
| `F3` | `DOC-UPDATE` | The closure says the `PWF-01` dry run gains "the six own trace documents `a19`-`a24`". The set carries **seven** (`a19`–`a24` and `a37`) | Correct the count | `tech-lead` |

No finding contradicts the ownership rule itself; `F1` and `F3` are record corrections, `F2` is a revision-scoped
claim that the closing commit invalidated and that has an operational consequence for `RTN-01`.

## 6. Checks run

| # | Command | Exit | Result |
| --- | --- | --- | --- |
| 1 | `uv run --no-sync pytest tests/test_planning_retention.py -q --no-cov` | 0 | 46 passed in 13.83 s |
| 2 | the seven new fixtures against the archived `4752b043` module (`.ai/tmp/rtn02-base-4752b043`) | 1 | 6 failed, 2 passed (the eighth is a pre-existing test) — `F1` |
| 3 | `uv run --no-sync python .ai/tools/roadmap.py milestone accept-apply RTN-01 -Root .ai/tmp/rtn02-a59c0759 …` (archive at the implementation commit) | 0 | dry run: `delete (3)`, `keep (8)`, no `refuse [` line |
| 4 | the same dry run on the live tree at `1b73d8bb` | 0 | dry run: `delete (3)`, `keep (8)`, one `refuse [shared-evidence]` on the plan — `F2` |
| 5 | `… accept-apply PWF-01 …` on the live tree | 0 | dry run: `delete (275)`, `keep (9)`, four refusals (3 `open-objective`, 1 `open-task`), `RTN-01` report absent, seven trace documents present — `F3` |
| 6 | `uv run --no-sync python .ai/tools/roadmap.py check` | 0 | `0 fail, 23 warn` |
| 7 | `uv run --no-sync ruff check .ai/tools/planning_retention.py tests/test_planning_retention.py` | 0 | `All checks passed!` |
| 8 | Function/source comparison at `4752b043` vs `1b73d8bb` | — | `cleanup_preflight`, `REFUSAL_CODES`, `_add_research`, `_add_scratch` identical; `_mentions` gone |

Not run: the container/suite gates (`test-all`, `config-check --contracts`) — the hard constraint forbids Docker in
this lane; they are unrelated to this task's scope and remain owned `maintainer`. No `--apply` was run and no status,
archive or task file was written.

## 7. Verdict

**`ACCEPTED WITH ADVISORIES` for the implementation.** The rule is stated once, read by both construction and
preflight, the guard is byte-identical and the report direction is correct in both live sets. **The record needs
`F1`–`F3` corrected, and `F2` must be resolved before `RTN-01` can be accepted** — the closing commit's own evidence
now refuses `RTN-01`'s plan under `shared-evidence`, and that fact is not in the closure.

This report verifies; it does not accept `431`, does not reopen or close anything, and does not decide `RTN-01`'s or
`RTN-02`'s acceptance. That decision remains the Tech Lead's / maintainer's.
