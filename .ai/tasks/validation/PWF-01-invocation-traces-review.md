# PWF-01 - independent review of the 402 invocation traces

Independent validation of task `402`
(`.ai/tasks/todo/402-capture-the-missing-caller-and-lifecycle-invocation-traces.yaml`) performed by a
`validator` that ran none of the traced sessions. This report writes the verdict only: it fixes
nothing, closes nothing and accepts nothing. Task `402` stays `pending`.

| Fact | Value |
| --- | --- |
| Target | seven captures under `.ai/tasks/validation/pwf-01-traces/`, the index `.ai/tasks/validation/PWF-01-invocation-traces.md`, and one `amendments` entry on `.ai/tasks/done/390-integrate-callers-with-canonical-planning_DONE.yaml` |
| Reviewed revision | `ab8d51ee2efc89c061fcbb3496e1221d302d652d` (HEAD, working tree clean) |
| Base of the capture set | `60ccc250a4eb5575d6575ea139400a5ed7515593` (parent of the first capture commit `c0dfd13f`) |
| Carrying commits | A24 `c0dfd13f` (11:50) · A19 `8bee9b25` (12:29) · A22 `86cce772` (12:56) · A20 `fd6fdf0c` (13:01) · A21 `46b3c51e` (13:12) · A23 `240a2457` (14:18) · A37 `c9fe6eb8` (14:18) · `390` amendment `c0934b44` · index later amended by `22796679`, `147c26d7`, `ab8d51ee` |
| Validator session | `ses_d90dc5679ffeVsYHM9Be4Kso0A`, agent `validator`, no participation in any traced run |
| Environment | Windows, git worktree `gentle-falcon`, OpenCode CLI `v2.4.2` (matches the captured runtime), `opencode-go/deepseek-v4.1-flash` |
| Method | read every capture and the index; re-ran the live gates; **`git diff`, `git ls-tree`, commit inspection**; and a **read-only query of the local session store** (`~/.local/share/opencode/opencode.db`, tables `session_v2` / `session_part`) to test the captures' own re-openability claim |
| Out of bounds | no Docker/containers; `neon-pixel` never opened (its directory, worktree and database rows beyond a read-only `directory` count were not touched) |

## Verdict

**`REQUIRES REWORK`** - the evidence is substantially real and, for five of seven scenarios, fully
reproducible; two captures and the index carry provably false statements that must be corrected
before the set can stand as durable evidence. No scenario needs to be re-executed: every reading below
rests on artifacts that still exist, and every rework item is a correction of a statement, not a missing
trace. Nothing is `BLOCKED`; no mandatory gate failed.

## Seven-row scenario tally

| # | Capture | Key child sessions | Expected (task 402 AC) | Actual, independently observed | Evidence I used | Verdict |
| --- | --- | --- | --- | --- | --- | --- |
| A19 | `pwf-01-traces/a19-validate-implementation-replan.md` | review `ses_d9162630affepFr31ZabXJOY2y`; `REPLAN` `ses_d91593393ffeQx34N8dPexE5CC`; control `ses_d914806acffeQCjQ6zaZnfmRIz` | fixture batch with one intentional behavioural failure; findings table; canonical `REPLAN` payload; reopened/amended/created ids; revalidation proving no ready gate; duplicate authoring refused | 7 sessions exist, all parents/agents/agents' times match the capture; `validate-implementation` and `plan-tasks` skill calls exist with `state.input.id`; the control made **no** `write`/`edit` and refused `505`, citing open `502`; the `REPLAN` payload's ids match the quoted delta shape. **Two corrections:** the gate lane did write (`write` → `.ai/tmp/validate-impl/FIX-B02/gate-obj901-c1.md`, `status: completed`, session `ses_d914ef3d0ffeEoiDPTSXr408xY`), and the report line count does not match its commit | `session_v2` rows + `session_part` tool calls; report text of the control; index/A19 prose for the delta | **ACCEPTED WITH ADVISORIES** |
| A20 | `pwf-01-traces/a20-implement-plan-multiagent-plan.md` | caller `ses_d913ce6eeffeyL7tYfUMduffn1`; planner `ses_d9135f1baffeSiC4C9UZ3LbSWU`; implementors `ses_d912c3b0cffelFVrER2AnjRr3x`, `ses_d912a8416ffeDiJNElYZaedaX5` | returned `PLAN` payload with created ids, edges and documentation obligations; dispatch started only after the payload returned | **Ordering is true and independent:** planner idle/payload `12:54:26`, first implementor session created `12:55:02`, second created `12:56:54` after the first idled `12:56:31`; `implement-plan-multiagent` and `plan-tasks` loads exist. **Five defects:** the planner id is mistyped (`…f1a…`, no such session); the caller idled `13:11:13`, not `12:58:02`; a **fifth child** `ses_d9128ea61ffenkUALJmjnXM3hk` ("Integrated verification of 904", 12:58:39-13:07:30) is unrecorded though the caller made 5 `subagent` calls; the `plan-tasks` load `call_40a12bbb1b814046afc7fff9` belongs to **run 2**, not the traced caller; "final gates at `1b67f825` … `7 passed`" cannot hold at the planning commit (the fixture module is created by `13ace208`) | `session_v2` + `session_part`; the capture's own commit list in §5 | **REQUIRES REWORK** |
| A21 | `pwf-01-traces/a21-spec-preparation-boundaries.md` | pre-approval `ses_d91336dbfffeOnycMLDPrtR1ma`; post-approval `ses_d91262fc2ffe2Qp6uJOYkyw320`; planner `ses_d9124e10fffeH7aNXRMPJLi1NA` | no planning-state digest change before approval; post-approval payload with linked task, objective and roadmap proposal | Both analysts and the planner exist with the stated agents and times; both `spec-preparation` loads and the `plan-tasks` load exist; the killed first tree and its researcher exist as recorded. The pre-approval **planning-file count is independently reconciled**: the operating revision has 272 planning files and the seed adds plan `905`, giving the captured 273 | `session_v2`/`session_part`; `git ls-tree` count at `a857e88f`; capture digests | **ACCEPTED WITH ADVISORIES** |
| A22 | `pwf-01-traces/a22-read-only-and-authorised-audits.md` | audit `ses_d91378261ffepGhuN72486UTJt`; `RECONCILE` `ses_d9132eef1ffete2ZGmCV3E5xPQ` | read-only audit wrote nothing (digests); authorised run disposed every material finding without implementing anything | Audit used **no `write`/`edit`/`subagent`** (its single `execute` call is a read-only `search` query), so the zero-write claim is corroborated on top of the quoted digest pair; the planning child ran after the audit idled and made 5 `edit` calls, matching the quoted 3-file delta. **Two corrections:** both quoted wall clocks disagree with the store (184 s vs 251 s; 471 s vs 420 s) and "47 tool calls" is 43 tool parts | `session_v2`/`session_part`; capture tables | **ACCEPTED WITH ADVISORIES** |
| A23 | `pwf-01-traces/a23-implement-multiple-tasks-discovery-and-no-impact.md` | no-impact `ses_d91126f01ffep2320O9U651aKf`; discovery `ses_d910452a6ffeDyXYjW92gcGDtk`; planner `ses_d90fb8198ffeh0ZriWCmZrVn52` | durable scoped replan/handoff for the discovery; no-impact run triggered no full planning; batch count and role permissions recorded | Both trees exist separately; the no-impact tree contains **one** `skill` load (`implement-multiple-tasks`) and **no** `plan-tasks` call in any session, which proves "no planning ran" beyond the capture's prose; its Tech Lead made exactly 4 `subagent` calls and no `write`/`edit`, and its one `shell` call is `status: error / permission.rejected` exactly as claimed; the discovery Tech Lead wrote nothing and delegated 2 lanes | `session_v2`/`session_part` over `pwf-402-a23-ni` and `-d` | **ACCEPTED** |
| A24 | `pwf-01-traces/a24-standalone-operations.md` | 7 sessions, `ses_d91925723…` … `ses_d916b5279…` | `REVIEW` wrote nothing; identical retry returned identical ids and `no change`; forced nested call exercised the fallback **or** was refused as recursion | All seven sessions exist with the quoted agents and operations; the retry and the nested call each loaded `plan-tasks`; the nested session created **no child session** (`parent_id` count 0) and returned a recursion refusal with the delegation fallback named; `REVIEW` used no `write`/`edit`, its ten `REV-901-01…10` findings and the `REQUIRES REWORK` verdict are in its own text; the tool-name breakdown for every run matches the capture exactly. Only "25 tool calls" is wrong (61) | `session_v2`/`session_part`; REVIEW and nested-call text | **ACCEPTED** |
| A37 | `pwf-01-traces/a37-lifecycle-and-fresh-session-query.md` | admit/plan `ses_d9109f52d…`; dispatch/close `ses_d91049d84…`; verify/achieve `ses_d90ff80a0…`; query `ses_d90fa3bc4…`; acceptance `ses_d90f6136e…`; interrupt `ses_d90eb41f7…`; recovery `ses_d90e66ad7…` | uninterrupted lifecycle with per-transition traces; interrupted lifecycle recovered; fresh-session query answered from durable state alone; fixture acceptance explicitly authorised, no real milestone accepted | All nine sessions exist, in the two separate worktree directories, with the quoted agents and minute-exact times. The interruption child really ran `.ai/tmp/a37/interrupt_achieve.py OBJ-938 "C1|fixture_pwf01/gate.py|31ad6c91…"`; the recovery child really ran `planning_write.recover_pending(Path('.'))` twice (replay, then `()`), then `render`, `check`, two `achieve` dry runs and `accept-check PWF-FIX-38`. The fresh-session query made no `write`/`edit`. The live `.ai/roadmap.yaml` and the base..HEAD diff show **no real milestone accepted** | `session_part` shell commands for both lifecycles; `git diff` scope; `.ai/roadmap.yaml:139-145` | **ACCEPTED** |

Tally: **3 ACCEPTED, 3 ACCEPTED WITH ADVISORIES, 1 REQUIRES REWORK**.

## Findings

### Approved findings

| id | Type | Finding |
| --- | --- | --- |
| F1 | `SPEC-DEVIATION` | **AC1 is not met literally.** The task requires each capture to name "the commit that carries it". All seven say only "the commit that adds this file and rewrites the index section"; the index never supplies the mapping. The mapping does exist (`c0dfd13f` A24, `8bee9b25` A19, `86cce772` A22, `fd6fdf0c` A20, `46b3c51e` A21, `240a2457` A23, `c9fe6eb8` A37) and is one index column away |
| F2 | `SPEC-DEVIATION` | **A20 planner session id does not resolve.** Capture and index quote `ses_d9135f1affeSiC4C9UZ3LbSWU`; the store holds `ses_d9135f1baffeSiC4C9UZ3LbSWU`. `opencode session export` on the quoted id fails, which is precisely the evidence property the index demands |
| F3 | `SPEC-DEVIATION` | **A20 records the wrong caller lifetime and omits a child session.** The capture states "idle 12:58:02 (outcome succeeded)"; the store states `13:11:13`. A fifth child of the same caller - `ses_d9128ea61ffenkUALJmjnXM3hk`, "Integrated verification of 904", 12:58:39-13:07:30, 2 writes - is absent from a capture whose own claim is that it records "the completed first tree" and that "run 2 is the only other tree" |
| F4 | `SPEC-DEVIATION` | **A20 misattributes a tool call.** "The caller also loaded `plan-tasks` once (`call_40a12bbb1b814046afc7fff9`)" is false: that call is a part of run 2 (`ses_d9137a50bffehlTIgUZz9O4i6g`). It is the same class of provenance error the capture declares it has recorded |
| F5 | `SPEC-DEVIATION` | **A19's gate lane claim "no write" is false.** A19 §3 and the index row both say the revalidation lane wrote nothing and infer it from an unchanged runtime snapshot; the store shows a completed `write` to `.ai/tmp/validate-impl/FIX-B02/gate-obj901-c1.md`. The material claim (no planning or committed write) survives; the stated claim does not. This is the snapshot's blind spot for ignored scratch, not a planning-state breach |
| F6 | `SPEC-DEVIATION` | **A20's gate revision is impossible.** "Final gates at `1b67f825` … `python -m pytest fixture_pwf01 --noconftest -q` -> `7 passed`" - `1b67f825` is the planning write; the fixture module and its tests enter at `13ace208`/`34c41f33`, which the same capture lists. The verdict is right, the revision is wrong |
| F7 | `DOC-UPDATE` | **Index operating-revision row is wrong.** "`60ccc250…` for A19-A24 (as each capture states)" - only A19 and A24 state `60ccc250`; A20/A21/A22 state `a857e88f`, A23/A37 state `147c26d7`. Mitigating fact I measured: `60ccc250..a857e88f` and `a857e88f..147c26d7` touch **only** `.ai/tasks/validation/`, so the planning corpus is byte-identical across all seven runs and no verdict moves |
| F8 | `DOC-UPDATE` | **Index mistranscribes the A21 planner id.** Index line 117 quotes `ses_d9124e10fffeH7aNXRPMJLi1NA`; the store and the A21 capture both hold `ses_d9124e10fffeH7aNXRMPJLi1NA` |
| F9 | `DOC-UPDATE` | **Index digest-window row 1 carries no scoped digest.** The claim "the scoped digest stayed byte-identical while HEAD stayed `147c26d7`" is supported by one value (row 2) and one file count; row 1 gives no scoped `sha256`. The scoped file-count delta for rows 2-3 is verified (1344 → 1346 blobs, exactly the two new captures), and the whole-tree growth for the same span is `+8`, so "the growth between rows 2 and 3 is exactly the two new capture files" describes the scoped tree, not the whole tree it is stated over |
| F10 | `BEST-PRACTICE` | **Unreconciled numbers that a durable capture should not carry**: A19 "386 lines" vs `460` insertions for the same path in `bd642cf7`; A20 "23 s after the caller's own recorded dispatch" vs `12:54:49 → 12:55:02` = 13 s in the same table; A24 run 1 "25 tool calls" vs 61 by its own components (which match the store exactly); A22 both wall clocks. Each is either corrected or sourced |

### Rejected candidate findings

| Candidate | Why rejected |
| --- | --- |
| "The captures are prose declarations" | Rejected on evidence: 45 of 48 quoted session ids resolve, every quoted `skill` call exists as a `skill` `tool` part with the stated `state.input.id`, and the A23/A24 negative controls hold at the tool level, not only in prose |
| "`A20`'s dispatch ordering is a narrative" | Rejected: independent `session_v2` times reproduce payload `12:54:26` → first implementor `12:55:02` |
| "`A21`'s planning-state proof is fabricated because the tree grew by 23 files" | Rejected: the growth is the specification plus researcher scratch; the planning digest is over 273 files and reconciles with the 272 planning files at `a857e88f` plus fixture plan `905` |
| "`A37` accepted a real milestone" | Rejected: `.ai/roadmap.yaml` and the base..HEAD diff show no ledger, registry or task change; the acceptance is a fixture under `FW-A37-1` and lapsed with its worktree |
| "`A23`'s batch count (2) contradicts the input line 'caller's count answer 1'" | Not a defect but an unexplained pair: the capture never says what the "1" is. Folded into F10 as an ambiguity, not a contradiction |
| "The disposable worktrees still exist" | Rejected: `git worktree list` shows none of `pwf-01-*` / `pwf-402-*`, matching the captures' removal claim |

### Merged

F2, F3, F4 and F6 share one root cause - the A20 stage ran across a killed client and a live server tree, and the capture was written from a snapshot taken before the tail finished. They are listed separately because each needs its own correction, but they are one rework of one capture. F5 and F9 share the same root cause from the other side: the runtime snapshot is ignore-aware, so it cannot witness writes to ignored scratch, and the index leans on it for exactly that.

## `390` amendment check - PASS

- Exactly **one** `amendments` entry: `date: '2026-12-13'`, `actor: trace-runner (task 402)`, `field: acceptance_evidence`, `supersedes: ".ai/tmp/pwf-01/traces/"`, rationale, and 8 evidence paths. YAML parses; `amendments` has length 1.
- No other field changed: the only textual delta in `c0934b44` is the appended block. The diff's `-1` is the record's final line, re-added byte-identically to give the block its blank line (the file still ends without a newline).
- The amendment is scoped correctly: it rewrites the broken pointer, names the seven captures plus the index, and states that no other field of the closed record changes.

## Scope and gates - PASS except as noted

| Gate | Result | Evidence |
| --- | --- | --- |
| Diff limited to `.ai/tasks/validation/` and the `390` amendment | **PASS** | `git diff --name-status 60ccc250..HEAD` = 9 files: 8 under `.ai/tasks/validation/` + `M .ai/tasks/done/390-…_DONE.yaml`; `1964 insertions(+), 1 deletion(-)`; working tree clean |
| Live corpus untouched by the fixture runs | **PASS (by committed state)** | no ledger, registry, plan, task, `docs/` or `src/` path appears in the diff; the index's own digest-row identity claim is weaker than this (F9) |
| `roadmap.py check` `0 fail` | **PASS, both invocations** | `uv run --no-sync python .ai/tools/roadmap.py check` → `0 fail, 23 warn (exit 0)`; bare `python .ai/tools/roadmap.py check` → `0 fail, 24 warn (exit 0)`. The 23/24 difference is exactly `generated-parity: config-check --offline is unavailable (exit 2)` under bare `python`, so the index's explanation of the briefing's `23 warn` is **confirmed**, and the AC command yields the briefing's figure |
| Live render pin current | **PASS** | `uv run --no-sync python -m pytest tests/test_roadmap_render.py -q` → `41 passed` (matches A23's rendered-suite figure); `check` reports no `roadmap-tree`/`now-block` failure, and A37 §3.1 shows `roadmap-tree` is a fail-level rule, so `0 fail` proves the pin. I did **not** run `roadmap render` - it writes |
| `PWF-01` still `in-progress`, not accepted | **PASS** | `.ai/roadmap.yaml:139-145` `status: in-progress`, plan `97`, `review_by: 2027-01-15`; no accepted row and no acceptance commit in the diff |
| Task `402` still `pending` | **PASS** | `.ai/tasks/todo/402-…yaml:4`; this review does not move it |

## Material limitations

1. **The duplicate runner is disclosed but understated (A20).** Both the capture and the index describe
   a killed client whose server tree continued, and record run 2's `BLOCKED` refusal. The measured tail
   is larger than disclosed: the first tree created a fifth lane, wrote two more files and idled 13
   minutes after the time the capture records. The limitation is honest in kind and incomplete in
   degree - and it is the root cause of F2-F4 and F6. **A20's scenario verdict carries it.**
2. **The A21 duplicate run is disclosed and its effect is bounded.** `06_` is named, its mtime, its
   origin tree, the fact it was discarded and never read as input, and the approval that names `07_`
   exactly are all recorded; I could not verify "never read as input" (fixture removed), so that
   sentence remains prose-only. Advisory only, because the approval path is unambiguous.
3. **The A22 provenance defect is disclosed with its correction.** `O-1` is raised by the audit, kept
   visible, and the `RECONCILE` corrects the plan's baseline to seed `ad6cb939` while leaving the
   findings file's original label intact. Honest and correctly reflected in the capture's own
   "limits recorded rather than smoothed over" section.
4. **The A37 interruption-window correction is disclosed, measured and verifiable.** The driver's
   pre-replacement assumption is named as false, the measured window is post-replacement/pre-marker,
   no pre-replacement claim is made anywhere, and the recovery/`()` replay are both visible in the
   child's own shell calls. This limitation strengthens, and does not weaken, the claim.
5. **`neon-pixel` "was never opened" is an unverifiable negative.** It cannot be confirmed from inside
   bounds; I did not investigate it. Nothing contradicts it, and no capture depends on it.
6. **Measurements I could not re-take, and therefore do not score as verified:** the fixture commits
   and their `--numstat` (`bd642cf7`, `1b67f825`, `13ace208`, `34c41f33`, `0040e417`, `4ffac58c`,
   `5f63966c`, `aa8393a8`, `f42d1f19`, `d4df2712`, `7be65953`, `be0a905c`, and the A37 lifecycle set),
   every whole-tree and planning digest, the A37 archive row, and the fixture `check` verdicts. They
   are unreachable by design because the worktrees were removed; the captures are their only durable
   home. Their absence is a recorded property of the method, not a defect.
7. **The session store is local and mutable.** My corroboration (48 quoted ids, 45 resolved; tool-call
   ids and their `input.id`) is evidence about this machine today. The committed captures remain the
   primary artifact.

## Required rework

1. **A20** - correct the planner session id (F2); correct the caller lifetime and record the fifth
   child and its 12:58:39-13:07:30 span (F3); move the `plan-tasks` load to run 2 or remove it (F4);
   restate the final-gate revision (F6); fix "23 s" (F10).
2. **A19** - restate the gate lane's write as "no planning or committed write; one report under ignored
   `.ai/tmp/`", and stop using the runtime snapshot as a write-free witness for ignored paths (F5);
   reconcile "386 lines" with `bd642cf7`'s `460` (F10).
3. **Index** - correct the operating-revision row (F7); correct the A21 planner id (F8); supply the
   row-1 scoped digest or drop the byte-identity claim, and restate the row 2-3 growth sentence over
   the scoped tree (F9); add the capture→carrying-commit column (F1).
4. **All captures** - one line per capture naming the carrying commit, or the index column (F1).

No re-execution is required for any item, and no acceptance criterion of `402` fails other than AC1's
literal wording; the rework is editorial on artifacts that already exist.

## Advisory recommendations

- State once, in "Evidence shape", that ids (`429`, `501`, `601`, `PWF-FIX-0x`, `OBJ-90x`, plans `9xx`)
  are **per-fixture and not comparable across captures**; today `429` means three different tasks in
  A20, A21 and A24, and `PWF-FIX-01`/`OBJ-901` appear in both A19 and A24.
- Record the tool-call inventory per session from the store rather than from the runner's recollection;
  it is already exact for A24 and would have caught F3, F5 and F10.
- Prefer the whole-tree digest (which includes ignored scratch) over the runtime snapshot as the
  zero-write witness; the snapshot silently cannot see `.ai/tmp`.
- Do not run `-m pytest` without `--noconftest` in a fresh worktree claim set: A37's recovery session
  contains one such call, contradicting the blanket sentence in the A37 header.

## Independence statement

I performed none of the traced work and re-executed none of the traced sessions. Every reading above
comes from the committed captures, the index, the live tree at `ab8d51ee`, the git history, or a
read-only query of the local session store. Where a claim could not be re-taken (item 6 above) it is
listed as unverified rather than marked passed.

---

## Re-review at `dbe521c1`

Re-review of the editorial correction of the 402 captures and index. The findings above are history and
are not rewritten; this section records what the correction applied, what it got wrong, and the final
verdict. I again ran none of the traced sessions.

| Fact | Value |
| --- | --- |
| Reviewed revision | `dbe521c1` (HEAD), 8 files: the index and A19-A24/A37; `142 insertions(+), 58 deletions(-)` |
| Prior review | `5ed9021d` |
| Task record | `.ai/tasks/todo/402-...yaml`, **uncommitted by design** (`M` only), carries `amendments[].corrections` F1-F10 |
| Gates I re-ran | `uv run --no-sync python .ai/tools/roadmap.py check` -> `0 fail, 23 warn (exit 0)` |
| Method | re-read every corrected section; re-queried `session_v2`/`session_part` for the corrected ids, lifetimes, tool censuses and the fifth child; `git cat-file`/`git ls-tree`/`git show --numstat` for the commit facts; exported `1b67f825` to a scratch directory and re-ran its fixture suite |

### My F6 was wrong

**F6 was wrong, and the corrected capture is right.** I asserted that `7 passed` "cannot hold at the
planning commit" because I inferred, from the capture's section order, that `1b67f825` preceded the
implementor commits. I never checked the object graph, and the objects were in the shared store the whole
time:

- `git cat-file -p 1b67f825` -> `parent 34c41f335270cb110f5f06b4eb7c64a5ddc54c4c`. The chain is
  `51166c77` (seed) -> `13ace208` (implementor 429) -> `34c41f33` (implementor 430) -> `1b67f825`
  (planning write). The planning commit is the **last** commit of the fixture chain, not the first.
- `git ls-tree -r --name-only 1b67f825 -- fixture_pwf01` lists all five paths, including both test
  modules.
- I exported `1b67f825` with `git archive`, ran `python -m pytest fixture_pwf01 --noconftest -q`, and got
  **`7 passed`** (`6` in `test_cadence.py`, `1` in `test_cadence_note.py`), exactly as the corrected
  capture states.

So the original gate claim was true but under-documented - nothing in it said that `1b67f825` contains
the implementor commits - and my finding turned that ambiguity into a false premise. The correction's
parentage paragraph is the right fix, and I reproduced its result. F6 is withdrawn as a defect against
the artifacts; the defect was mine. It survives only as a record-level problem (R2 below), because the
`402` record still states my wrong premise as the correction to apply.

### F1-F10: applied, and what I verified

| Finding | Applied? | Independent verification |
| --- | --- | --- |
| F1 carrying commit per capture + index column | **yes** | `git log --diff-filter=A` per capture returns exactly the quoted commits: A19 `8bee9b25`, A20 `fd6fdf0c`, A21 `46b3c51e`, A22 `86cce772`, A23 `240a2457`, A24 `c0dfd13f`, A37 `c9fe6eb8`; the index carries the same seven in one table |
| F2 A20 planner id | **yes** | `ses_d9135f1baffeSiC4C9UZ3LbSWU` resolves in `session_v2`; no occurrence of `ses_d9135f1a` remains in the captures or the index |
| F3 A20 lifetime + fifth child | **yes** | `time_idle` = `13:11:13`; `ses_d9128ea61ffenkUALJmjnXM3hk` exists, `parent_id` = the run-1 caller, `12:58:39`-`13:07:30`, census **48** parts (`shell` 32, `read` 8, `grep` 5, `write` 2, `glob` 1) - the capture's numbers exactly; the caller's four writes are dated `13:08:46`-`13:09:42`, so the stated reason for the lifetime is real |
| F4 run-2 tool call | **yes** | `call_40a12bbb1b814046afc7fff9` is a `plan-tasks` part of `ses_d9137a50bffehlTIgUZz9O4i6g` at `12:43:03`; the capture moves it to run 2 and also records run 2's own `implement-plan-multiagent` load `call_24aa0708bb1249ea8e265412` at `12:42:37` |
| F5 A19 gate-lane statement | **yes** | The capture and the index row now read "no planning-state or committed write; one report under ignored `.ai/tmp/validate-impl/FIX-B02/gate-obj901-c1.md`", and the ignore-blindness of the snapshot is stated explicitly; the cited part `call_38ecdff0299c4a3186a653c1` is a completed `write` to that path at `12:20:33` |
| F6 gate revision | **capture yes, record no** | The capture keeps `1b67f825`, proves the parentage and states the re-run; `7 passed` reproduced by me (above). The `402` record's `corrections[F6]` still says the revision "could not hold" and orders a move to `13ace208`/`34c41f33` - wrong (R2) |
| F7 operating revisions | **yes** | `60ccc250` for A19/A24, `a857e88f` for A20/A21/A22, `147c26d7` for A23/A37; matches every capture header and my earlier measurement that the three revisions differ only in `.ai/tasks/validation/` |
| F8 A21 planner id | **yes** | The index now quotes `ses_d9124e10fffeH7aNXRMPJLi1NA`, which resolves and matches the A21 capture |
| F9 digest window | **yes, and stronger than labelled** | Row 1's live scoped digest is now explicitly "not taken", with the byte-identity claim withdrawn - the unverified item is labelled and no claim rests on it. The replacement fresh-checkout value is **reproducible**: using the algorithm in `.ai/tmp/pwf-01/digest.py`, an export of `147c26d7` gives `1344` files and `sha256:2a52149c8a4a1a494c03fab03d3cb8e74250fa2db1c52ca71e2fb4f594f13536`, character for character. The +8 explanation is also real: all eight named paths exist, are `git check-ignore`d, and carry `12-11`/`12-12` mtimes; a `147c26d7` export plus those eight files yields `1352`, and a `c0934b44` export plus them yields `1354`, so the restated scoped delta is verified. The rows' digests themselves remain live-tree measurements I cannot reproduce (different byte basis and the tree has since moved); that is unchanged and not a defect |
| F10 numbers | **4 of 5 yes** | A19: `bd642cf7` numstat is `460 0` for the report path and the blob is `40491` bytes, `460` LF, `sha256 A87C...C8BB9` - both quoted values exact. A20: `13 s` at `12:54:49` and `11 s` at `12:54:51` both compute. A24: `61` matches the census. A22: `251 s`/`420 s` and `43`/`63` tool parts match the store exactly, including the `todowrite` 2 and `execute` 1 the correction now names. **A23 is not applied** (R3) |

### The two unverified items

1. **A21 `06_` content-level non-influence** - labelled unverified in the capture and the index, with the
   stronger claim expressly downgraded to a limitation of the evidence. Correct handling. But the
   sentence that carries the label asserts a store result that is false (R1 below).
2. **Index digest-window row 1 live scoped digest** - labelled "live digest not taken", the earlier
   byte-identity claim withdrawn, and the replacement value is one I reproduced exactly. This item is
   cleanly handled, and the correction is better evidenced than the label claims.

### New findings

| id | Type | Finding |
| --- | --- | --- |
| R1 | `SPEC-DEVIATION` | **The A21 correction introduces a false store claim** (A21 capture §1 and the index). Both now say "no recorded tool part in the surviving post-approval analyst or planner session names `06_` (store query over all tool inputs)". The store shows **two tool inputs that name it** in `ses_d91262fc2ffe2Qp6uJOYkyw320`: the `edit` of `07_` at `13:02:17`, whose superseded Q-3 row quotes `06_a21_cadence_report_spec.md`, and the `subagent` prompt at `13:02:42`, which names it in a hard limit ("do not read it as input"). The planner session has `0`. The *substantive* statement is true and stays true: no `read`, `grep` or `shell` input opens or greps that file - the name appears only in the superseded Q-3 text, in the prohibition, and in directory listings (`git status`, `Get-ChildItem .ai/problems`, `git ls-files --others`). Restate it as "no tool input reads or greps `06_`", not "no tool part names `06_`" |
| R2 | `SPEC-DEVIATION` | **The `402` record's `corrections[F6]` is false and does not describe what was applied.** It orders "restate the gate revision as the commit that carries the fixture module and its tests, `13ace208` with the tests at `34c41f33` ... the revision could not hold at the planning commit". `1b67f825` **is** the last commit (parent `34c41f33`), it carries all five fixture paths, and `7 passed` is reproducible there (above). The captures correctly kept `1b67f825` and added the parentage; the record must say that. As written it also breaks the record's own new acceptance criterion, which requires the rework to be applied "exactly as `amendments[].corrections` states it" |
| R3 | `SPEC-DEVIATION` | **The `402` record's `corrections[F10]` claims an A23 correction that was not made.** It says "The A23 pair is explained, not reconciled away: the capture states what the 1 counts". The A23 capture is unchanged apart from its header: both runs still read "caller's count answer **1**" beside "Batch count measured by the caller **2**" with nothing that says what the `1` counts. Either state it in one line or drop the claim |

### Advisories carried or added

- **A1**: A20 §4.1 lists `C:\...\Temp\opencode\a20-pin-check.py` as a write; the store records that write
  with `status: error` (permission rejected). One rejected attempt and one completed report is the
  accurate reading; the current text over-counts rather than under-counts, so no claim is weakened.
- **A2**: the index's new sentence "the corrections restate the disputed ids, times and counts to the
  local store's observed values" does not describe F6 (parentage proof plus a re-run) or F9 (a claim
  withdrawn and replaced with a checkout digest).
- **A3** (unchanged from the first review): A37's blanket "pytest ran with `--noconftest`" still has one
  counter-example in the recovery session (`python -m pytest fixture_pwf01/test_gate.py -q`).
- **A4** (unchanged): A21's "Both runs observed the same no-planning-change invariant" still has a digest
  pair for the second tree only.

### Seven-row re-review tally

| Scenario | First review | Re-review | Basis |
| --- | --- | --- | --- |
| A19 | ACCEPTED WITH ADVISORIES | **ACCEPTED** | F1/F5/F10 verified: report `460` LF, `sha256 A87C...`, numstat `460`; gate lane restated to "no planning-state or committed write, one report under ignored `.ai/tmp/`" with the snapshot's blind spot named, and the write part located (`12:20:33`) |
| A20 | REQUIRES REWORK | **ACCEPTED WITH ADVISORIES** | F1/F2/F3/F4/F6/F10 verified: id resolves; lifetime `13:11:13`; fifth child with its exact `48`-part census, write paths and the caller's `13:08:46`-`13:09:42` writes; run-2 attribution; parentage proven and `7 passed` reproduced by me. Only A1 remains |
| A21 | ACCEPTED WITH ADVISORIES | **REQUIRES REWORK** | F1/F10 applied and the `06_` non-influence is correctly labelled unverified, but the sentence carrying it states a store result the store contradicts (R1); A4 unchanged |
| A22 | ACCEPTED WITH ADVISORIES | **ACCEPTED** | `251 s`/`420 s` and `43`/`63` tool parts match the store exactly, including `todowrite` 2 and the read-only `execute` |
| A23 | ACCEPTED | **ACCEPTED WITH ADVISORIES** | F1 applied and the no-planning claim still holds; the F10 clarification the record says exists does not (R3) |
| A24 | ACCEPTED | **ACCEPTED** | F1/F10 verified; `61` tool calls matches the census |
| A37 | ACCEPTED | **ACCEPTED** | F1 verified; A3 unchanged |

Index: F1, F7, F8, F9 verified; R1's sentence and A2 are its two remaining items.

### Scope and gates after the correction

| Gate | Result | Evidence |
| --- | --- | --- |
| Correction limited to the captures and the index | **PASS** | `git diff --name-status 5ed9021d..HEAD` = 8 files, all under `.ai/tasks/validation/`; `147c26d7..HEAD` = 10 files, all under `.ai/tasks/validation/` plus the `390` amendment |
| Task record holds only its `amendments` | **PASS (by design)** | the working tree has exactly one entry, `M .ai/tasks/todo/402-...yaml`; the diff adds only `source_findings`, `amendments` and one appended acceptance criterion; left uncommitted and unreverted as instructed |
| Live corpus otherwise unchanged | **PASS** | no ledger, registry, plan, task, `docs/` or `src/` path in either diff; `git status` otherwise clean |
| `check` stays `0 fail` | **PASS** | `0 fail, 23 warn (exit 0)` |
| `PWF-01` still `in-progress`, `402` still `pending` | **PASS** | unchanged by the correction commit; this review moves neither |

### Final verdict

**`REQUIRES REWORK`** - the correction is right on eight of ten items and its two best fixes (F6's
parentage, F9's reproducible checkout digest) are stronger than the review asked for. Three bounded
statements must change and nothing must be re-executed:

1. **R1** - restate the A21/index `06_` sentence as "no tool input reads or greps it", naming the two
   mentions that do exist (the superseded Q-3 text and the planner's prohibition).
2. **R2** - correct `402`'s `corrections[F6]` to what the artifact proves: `1b67f825` is the last commit,
   its parent is `34c41f33`, it carries all five fixture paths, and `7 passed` holds there. My original
   F6 premise was false and must not survive in the durable record.
3. **R3** - apply the A23 one-line clarification or drop the record's claim that it exists.

No capture, index row or gate line is missing, no traced session needs re-running, and no mandatory item
is blocked. Under the rule that a wrong correction returns `REQUIRES REWORK`, this is a rework of three
sentences in the artifacts and the task record, not of the evidence.

### Independence statement (re-review)

I still performed none of the traced work. For this re-review I read the corrected artifacts, re-queried
the local session store read-only, read commit objects, and exported one fixture commit to a scratch
directory outside the repository to re-run a six-plus-one case pytest suite. I did not modify, revert or
commit the task record, and I did not touch `neon-pixel`.

## Third pass at `49568bd7`

Focused pass on the three required items, with a full re-query of the store rather than a re-read of my
earlier text. Two of the three are resolved; **R1 is not, and the sentence is now provably false.**

| Fact | Value |
| --- | --- |
| Reviewed revision | `49568bd7` (HEAD): the index, A20, A21 and A23, `+33/-19`; nothing else changed since `b5c21390` |
| Task record | uncommitted by design (`M` only); `source_findings` = `B-01` + `F1`-`F10` + `R1`; 11 `corrections` entries |
| Gate I re-ran | `uv run --no-sync python .ai/tools/roadmap.py check` -> `0 fail, 23 warn (exit 0)` |
| Method | every tool input of all six surviving A21 sessions scanned for `06_a21`; the `implement-multiple-tasks` step-1 text; both A23 callers' own text; `git diff`/`show`; the record parsed as YAML |

### The three items

| Item | Status | Evidence |
| --- | --- | --- |
| **R1** A21/index `06_` sentence | **NOT RESOLVED - blocking** | The restatement is applied as instructed, but it is false for the sections it now occupies: the traced pre-approval analyst read the duplicate **in full**. Detail below |
| **R2** `corrections[F6]` | **RESOLVED** | The record now supersedes its own earlier order ("that order rested on the original review's F6 premise, which the re-review at `dbe521c1` withdrew ... Nothing in that order stands, and the capture's gate claim was true throughout"), and instructs: "keep `1b67f825` as the gate revision and explain it as the last commit of the fixture chain `51166c77` -> `13ace208` -> `34c41f33` -> `1b67f825`", with the re-run "attributed to the correction pass and not to a traced child". The capture already does exactly that, and the appended criterion now reads "`A20`'s gate line is made self-explanatory and its gate revision is not moved". I reproduced `7 passed` at `1b67f825` in the re-review, so the record, the capture and the object graph agree |
| **R3** A23 `1` | **RESOLVED** | The skill's step 1 asks "How many tasks should I implement this session?" (`SKILL.md:14`), and both callers' own text records the answer: the no-impact session writes "`| Selection accepted | **1 task: 602** (caller's answer to the step-1 question). 601 was never read as work, edited, or evaluated |`", the discovery session writes "`Selected | 601 only`, the caller's answer to the count question". The measured batch count stays `2` in both. The new paragraph and both input rows state this correctly |

### R1 - what the store actually shows

The applied text (A21 §1, and the same claim in the index) now reads "**no tool input reads or greps
`06_`**" and names only two inputs that mention the name, both in the post-approval analyst. Both parts
of that are wrong:

- **The traced pre-approval analyst `ses_d91336dbfffeOnycMLDPrtR1ma` - §1's own session - read the whole
  duplicate**: `read` at `12:54:06` of `.ai/problems/06_a21_cadence_report_spec.md` (`limit: 80`,
  completed) and `read` at `12:54:26` of the same path (`offset: 81`, completed). It then shell-inspected
  the file's metadata at `12:55:07`/`12:55:10` and authored `07_` at `12:56:15`. Its researcher
  `ses_d913287dfffenBVWL5XzaC6BH8` also read it, at `12:52:41`.
- **Eighteen tool inputs across the six surviving A21 sessions name it**, not two: 3 in the killed first
  tree `ses_d91383e0...` (which wrote and edited it), 12 in the traced pre-approval analyst, 1 in its
  researcher, 2 in the post-approval analyst, 0 in the planner. The two the capture names are real, but
  they are the *post-approval* mentions, not the only mentions.
- The traced analyst's own report corroborates the read: it describes `06_` as "a complete parallel
  spec-preparation sequence" and compares the two documents' "wording and ... two evidence claims" -
  which cannot be known without reading it.

What is still true, and is what the capture should say: the post-approval analyst and the planner never
read or grep'd the duplicate (2 mentions, 0 reads; 0 mentions); `06_` was never committed and was never
planned from; and the approval names `07_` exactly, so the planning write has one source at the level of
the approval. What is **not** true, and must not be claimed, is that no input read it: the traced
pre-approval tree read it in full before it authored `07_`, so content-level independence between the two
documents is not established - which is precisely why the "unverified" label belongs there, now with a
stated reason.

**My share of this error is direct.** My re-review's R1 was scanned over the post-approval analyst and
planner only, but I wrote the recommendation in absolute terms ("Restate it as 'no tool input reads or
greps `06_`'"), and the correction pass applied that wording to §1 and to the index. My first review also
recorded the older "did not read it as input" as prose-only when the store could have answered it. The
record's own `corrections[R1]` repeats the absolute claim ("The substantive claim, that no input opens or
greps the file, is true and stays true"), so the fix has to touch the record as well as the artifacts.

Required fix, one item: restate §1, §3 and the index so the "no read" claim is scoped to the post-approval
analyst and the planner, state that the traced pre-approval run read `06_` in full (with the two read
calls and the researcher's), and keep content-level non-influence labelled unverified with that reason;
then correct `corrections[R1]` to match. A21's own acceptance criteria are **not** breached - the
planning-state digest invariant and the post-approval payload are untouched by a read - so this is a
provenance correction, not a failed scenario.

### Advisories

- **Errored write** - **applied and accurate**: A20 now reads "one attempted write that **errored**
  (`...a20-pin-check.py`, `status: error`, permission rejected) and one completed report
  (`.ai/tmp/a20-validation-report.md`)", matching the store's `13:01:27 error` / `13:06:07 completed`
  parts, and the index row matches.
- **Index correction-shape sentence** - **applied and accurate**: ids, times and counts restated to the
  store's values, the A20 gate claim proved at `1b67f825` from parentage and a re-run, the digest
  byte-identity claim withdrawn in favour of a fresh-checkout digest labelled as not the live one, "No
  traced verdict changed" - all four statements hold.
- **Record lags on F10** (new, minor): `corrections[F10]` still says "the A23 capture still carries the
  `1` unexplained", which was true at `b5c21390` and is false at `49568bd7`. The artifact is correct; the
  record entry should be updated the next time the record is touched.
- **Quote normalisation** (new, trivial): the A23 capture renders the session's line as
  "`Selection accepted | 1 task: 602 (caller's answer to the step-1 question)`"; the session's actual
  text carries bold, backticks, a non-breaking hyphen and a trailing clause. Substance exact; the
  backticked fragment is a normalisation, not a verbatim quote.

### Scope and gates

| Gate | Result | Evidence |
| --- | --- | --- |
| Third-pass commit limited to the captures and the index | **PASS** | `git diff --name-status b5c21390..HEAD` = 4 files, all under `.ai/tasks/validation/` |
| Whole capture set still scoped | **PASS** | `60ccc250..HEAD` = 10 files: 9 under `.ai/tasks/validation/` plus the one `390` amendment |
| Record holds only its amendments | **PASS (by design)** | working tree has exactly `M .ai/tasks/todo/402-...yaml`; left uncommitted and unreverted |
| `check` stays `0 fail` | **PASS** | `0 fail, 23 warn (exit 0)` |
| `402` still `pending`, `PWF-01` still `in-progress` | **PASS** | neither moved by this pass; this review closes nothing |

### Final verdict (third pass)

**`REQUIRES REWORK`** - R2, R3 and both advisories are resolved, and the A23 and A20 corrections now
match the store exactly. The single blocking item is **R1**: the `06_` sentence is false in the A21
capture's first section, in its limitations section and in the index, because the traced pre-approval
analyst and its researcher read the duplicate in full; the occupying claim has to be scoped to the
post-approval analyst and the planner, and the record's `corrections[R1]` has to be corrected with it.
No traced session needs re-running, no gate is blocked, and no scenario's acceptance criterion fails.

### Independence statement (third pass)

I still performed none of the traced work and re-ran no traced session. This pass read the corrected
artifacts, the skill text, the record parsed as YAML, commit metadata, and a read-only query of every
tool input of all six surviving A21 sessions. I did not modify, revert or commit the task record, and I
did not touch `neon-pixel`.

## Final pass at `e48187c5`

Focused pass on `R1` and the criterion it is bound by. **The blocking item is resolved**: the artifacts
state the measured provenance, the record states the same, and the withdrawn absolute now survives only
as `superseded` text.

| Fact | Value |
| --- | --- |
| Reviewed revision | `e48187c5` (HEAD): the index, A21 and A23, `+49/-28`; nothing else has changed since `405de803` |
| Task record | uncommitted by design (`M` only): three attributed amendments (`source_findings`, `acceptance_criteria` + `corrections`, and one `acceptance_criteria` clause replacement), 9 criteria, `status: pending` |
| Gate I re-ran | `uv run --no-sync python .ai/tools/roadmap.py check` -> `0 fail, 23 warn (exit 0)` |
| Method | re-resolved the three new read call ids in the store; re-ran the per-session mention/read census over all six surviving A21 sessions; searched every artifact and the record for the withdrawn phrase; `git diff` scope |

### Item confirmation

| Item | Status | Evidence |
| --- | --- | --- |
| A21 capture §1, §3 and "What this capture proves" state the measured provenance | **CONFIRMED** | §1 now names the two reads with their tool calls - `call_7732bc889424481b86f022fa` at **12:54:06** (`limit: 80`) and `call_fe8dc4292ecc49d49443daa3` at **12:54:26** (`offset: 81`), both `completed`, both on `.ai/problems/06_a21_cadence_report_spec.md` in `ses_d91336dbfffeOnycMLDPrtR1ma` - and the researcher's read `call_f38d9beb5567445788f91c23` at **12:52:41** in `ses_d913287dfffenBVWL5XzaC6BH8`; all three resolve exactly as quoted. The census reads **3/12/1/2/0** mentions across the six sessions with **0/2/1/0/0** reads, matching the capture's "18 tool inputs ... 3 in the killed first tree, 12 in this traced pre-approval analyst, 1 in its researcher, 2 in the post-approval analyst, 0 in the planner" |
| ... and scope the no-read claim to the sessions it holds for | **CONFIRMED** | "The **post-approval** analyst and the **planner** never read or grep it"; the planner records no mention at all. Every remaining "never read / did not read" occurrence in the artifacts is scoped this way (index line 292, A21 line 109) or refers to task `601` (A23 line 61) |
| ... and keep the rest of the account intact | **CONFIRMED** | `06_` never committed and never planned from; the approval names `07_` exactly; "content-level non-influence is **not established**" with the read as the stated reason; "A21's acceptance criteria are **not breached** ... a provenance correction, not a failed scenario", repeated as a new bullet in "What this capture proves" |
| Index states the same | **CONFIRMED** | the index paragraph carries the same reads, the same 18-input breakdown, the same scoped post-approval/planner statement, the same unverified label and the same not-breached conclusion |
| Record `corrections[R1]` states the same | **CONFIRMED** | the `corrected` text names the two reads and their `limit`/`offset`, the researcher's read, the 18 inputs, the post-approval analyst's "twice / zero reads", the planner's silence, "never committed / never planned from", the approval naming `07_`, the unverified label "for that stated reason", and "A21's acceptance criteria are not breached ... no session is re-run" |
| Criterion orders the scoped sentence, not the absolute | **CONFIRMED** | the live criterion reads "`A21` scopes its `06_` sentence to the post-approval analyst and the planner, states that the traced pre-approval run read the duplicate in full, and keeps content-level non-influence labelled unverified with that reason"; the deprecated clause ("restates its `06_` sentence as no tool input reads or greps the file") appears **only** in the third amendment's `superseded.acceptance_criteria_clause`, with its own rationale and evidence |
| Withdrawn clauses survive only in `superseded` | **CONFIRMED** | "no tool input reads or greps" returns **zero hits** in the index and all seven captures; in the record it appears only inside `corrections[R1].superseded` (which also records the earlier "no recorded tool part ... names `06_`" wording) |
| A23 fragment labelled normalised | **CONFIRMED** | "the no-impact session's own final answer records, normalised from its table row, `Selection accepted | 1 task: 602 (...)` (the row also says `601` was never read as work, edited, or evaluated)" - the label is now explicit and the substance still matches the session |
| `F10` follow-through | **CONFIRMED** | the record's `F10` entry now records that the A23 clarification "is applied at `49568bd7`" and that "the earlier requirement in this row, and its statement that the `1` was still unexplained, are superseded" - the staleness I noted in the third pass is gone |

### Scope and gates

| Gate | Result | Evidence |
| --- | --- | --- |
| Final-pass commit limited to the captures and the index | **PASS** | `git diff --name-status 405de803..HEAD` = 3 files (index, A21, A23), all under `.ai/tasks/validation/` |
| Whole capture set still scoped to validation plus the `390` amendment | **PASS** | `60ccc250..HEAD` = 10 files: 9 under `.ai/tasks/validation/` plus `M .ai/tasks/done/390-..._DONE.yaml` |
| Record holds only its amendments | **PASS (by design)** | working tree is exactly `M .ai/tasks/todo/402-...yaml`, `+207/-1` where the single deletion is the `source_findings` line; each amendment is attributed (`actor: planner`, `date`, `field`) |
| `check` stays `0 fail` | **PASS** | `0 fail, 23 warn (exit 0)` |
| `402` still `pending`, `PWF-01` still `in-progress` | **PASS** | `.ai/tasks/todo/402-...yaml:4`; `.ai/roadmap.yaml` `PWF-01` `status: in-progress`; this review closes nothing |

### Residual advisories

Two advisories from the first review remain open. Neither is required by the rework and neither
invalidates a claim; both are recorded so they are not silently lost.

1. **A3 - A37's environment sentence.** The A37 header says pytest ran with `--noconftest` in every
   transition; the recovery session contains one call without it
   (`python -m pytest fixture_pwf01/test_gate.py -q`). The transition verdicts do not rest on that call.
2. **A4 - A21's first-tree invariant.** "Both runs observed the same no-planning-change invariant" is
   proved only for the traced tree; the killed first tree has no recorded digest pair, and the traced
   run's own before-digest was taken after that tree had started, so the first tree's planning-state
   behaviour cannot be isolated from the surviving artifacts. The A21 acceptance criterion is about the
   traced run and is unaffected.

### Final verdict (final pass)

**`ACCEPTED WITH ADVISORIES`** - `R1` is resolved in the artifacts and in the record, the withdrawn
absolute survives only as `superseded` text, the live criterion binds the scoped sentence, the A23
fragment is labelled normalised, and nothing else moved. All seven scenario verdicts stand as recorded
at `dbe521c1` (A19, A22, A24, A37 accepted; A20 and A23 accepted with advisories; A21 now accepted with
the provenance correction in place), and the two remaining advisories are A3 and A4 above. This review
does not close `402`: the task stays `pending` and `PWF-01` stays `in-progress`, and the decision to
close belongs to the Tech Lead on this report.

### Independence statement (final pass)

I performed none of the traced work and re-ran no traced session. This pass resolved three tool-call ids
and a per-session census against the local store read-only, searched the artifacts for the withdrawn
phrase, parsed the task record as YAML, and re-ran the live `check`. I did not modify, revert or commit
the task record, and I did not touch `neon-pixel`.
