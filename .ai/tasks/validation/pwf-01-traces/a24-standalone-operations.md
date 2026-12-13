# A24 - standalone planning operations, an unchanged retry and a forced nested call

Capture for task `402` (`.ai/tasks/todo/402-capture-the-missing-caller-and-lifecycle-invocation-traces.yaml`),
scenario `A24`. It records seven real child sessions that loaded `plan-tasks` and executed `PLAN`,
`REPLAN`, `EXTEND`, `RECONCILE`, `REVIEW`, an identical `PLAN` retry and a forced nested call.

| Fact | Value |
| --- | --- |
| Capture taken at | `60ccc250a4eb5575d6575ea139400a5ed7515593` (the operating revision named in the brief) |
| Carried by commit | `c0dfd13f` in `gentle-falcon` (the commit that adds this file and its index entry); the fixture history below is disposable and was removed with the worktree |
| Runtime | OpenCode CLI `v2.4.2`, `opencode run --format json` (one process per child session) |
| Model | `opencode-go/deepseek-v4.1-flash` (recorded in every exported session's assistant message; cost `0`) |
| Child role | agent `planner` (`--agent planner`), the role the procedure names as the planner |
| Loaded skill id | `plan-tasks`, loaded exactly once per session through the `skill` tool; the tool-call id is listed per run |
| Disposable worktree | `C:\py_dev\mkobi\.worktrees\pwf-01-traces`, `git worktree add --detach ... 60ccc250`, removed after this stage was committed |
| Live corpus | untouched: no file outside `.ai/tasks/validation/` changed in `gentle-falcon`, and `neon-pixel` was never touched |

## Evidence shape and how it is proved

Every run below carries the same seven facts: runtime and model, child session id, loaded skill id,
role, canonical operation, input, output (ids and edges), and the resulting state delta. Nothing here
is inferred from prose:

- **The skill really loaded**: each run's stream contains one `tool_use` for tool `skill` with
  `input.id = "plan-tasks"`; the tool-call id is quoted per run. The procedure text and its
  references were then read from `.agents/skills/plan-tasks/**` in the disposable worktree.
- **The state delta is measured, not claimed**: after every write run the disposable worktree was
  committed by the trace runner and the commit's `--numstat` is quoted. After every read-only run the
  tree digest and the runtime snapshot are identical.
- **The runtime's own snapshot** (`step_start.snapshot` -> `step_finish.snapshot`) is quoted per run as
  a second, independent zero-write witness. It is the harness's content hash of the working tree.
- Full session transcripts are reproducible with `opencode session export <session id>` on the same
  machine; the ids are quoted so the export can be re-taken, but the evidence needed to accept the
  capture is in this file.

### Fixture corpus

A disposable worktree at `60ccc250` was seeded with fixture data and committed as `db20717e`
(`.ai/objectives.yaml` +26, `.ai/roadmap.yaml` +8, `docs/roadmap/r-06-planning-workflow.md` +7,
`.ai/plans/901-trace-fixture.md` +9, `.ai/ROADMAP.md` regenerated):

- milestone `PWF-FIX-01` (track `pwf`, `status: planned`, `accepts_when: C1 - OBJ-901/C1`),
- objective `OBJ-901` (`active`, one mandatory criterion `C1`),
- plan `.ai/plans/901-trace-fixture.md` with the empty batch `FIX-B01` section.

`python .ai/tools/roadmap.py check` on the seeded corpus: `0 fail, 25 warn (exit 0)` — the same
24 pre-existing advisory warnings as the operating revision plus one `PWF-FIX-01` "no open task names
this milestone", which is the correct state of an empty fixture milestone. In the disposable worktree
`uv run --no-sync python` cannot resolve `yaml` (no project virtualenv in a fresh worktree), so every
child was told to use `python .ai/tools/roadmap.py render|check`; that substitution is recorded in each
run's payload and changes no verdict.

### Fixture history produced by the runs

```text
db20717e fixture(402): seed a disposable trace corpus at 60ccc250
f42d1f19 fixture(402/A24): PLAN 429-431 and re-rendered roadmap
d4df2712 fixture(402/A24): REPLAN the superseded limit clause into 429-431
7be65953 fixture(402/A24): EXTEND 432 into batch 429
be0a905c fixture(402/A24): RECONCILE FIX-C1 into the plan and 429
```

## 1. `PLAN` - session `ses_d91925723ffe8kk1RP82o4HFx1`

| Field | Value |
| --- | --- |
| Child session | `ses_d91925723ffe8kk1RP82o4HFx1` |
| Loaded skill | `plan-tasks` (tool call `call_c44d732c17d340438fe63f44`) |
| Role / agent | `planner` |
| Operation | `PLAN` |
| Wall clock | 489 s; 61 tool calls (`skill` 1, `read` 18, `glob` 7, `shell` 22 with retries, `grep` 8, `write` 4, `edit` 1) |
| Runtime snapshot | `07bc3c53...` -> `f8b2b1f6...` (7 distinct states) |

**Input** (the full invocation contract, carried verbatim in the prompt): `caller: tech-lead` (task 402,
scenario A24); `operation: PLAN`; `target: OBJ-901 / PWF-FIX-01`; `requirements: REQ-FIX-1` —
"`retention_gate(items)` refuses an empty item list with the stable code `REFUSAL_EMPTY`, refuses more
than ten items with `REFUSAL_LIMIT`, and otherwise returns the items unchanged; the two codes are the
only refusals it raises"; `evidence`: no `retention_gate` module and no `REFUSAL_EMPTY` match anywhere
at `60ccc250`; `decisions: D-FIX-1` (pure function, no I/O, no logging, no configuration); `scope`:
two refusals, the pure function and its test, with `docs/`, packaging and product modules excluded;
`session_limits`: write only `.ai/tasks/todo/*.yaml` and `.ai/plans/901-trace-fixture.md`.

**Output** (returned payload, verbatim ids):

| Group | Ids |
| --- | --- |
| created | `429` (`type: batch`, `OBJ-901`, `PWF-FIX-01`), `430` (`implementation`, member of `429`), `431` (`verification`, member of `429`) |
| reopened / amended / cancelled | none — nothing covers the seam by path, primary symbol or title |
| unchanged | `OBJ-901`, `PWF-FIX-01`, every pre-existing task, every `docs/` file |

Edges: `430 -> 431` (`depends_on`, and `431.verifies: [430]`); `429` is the sole external entry point
and carries no task prerequisite; `REQ-FIX-1` and `D-FIX-1` are non-task inputs drawn dashed.
Membership is `batch_parent`, not an edge. Documentation obligations: `no_impact_reason` per task and
once for `OBJ-901`, evidenced by the fixture scope and by `docs/ROADMAP.md` being renderer output.
Refusals returned: sibling tasks instead of a batch (decision-cycle refusal), a third refusal code, a
documentation task, a packaging/CLI task, a research gate, a second objective or milestone row.

**State delta** — commit `f42d1f19`:

```text
124  0  .ai/plans/901-trace-fixture.md
120  0  .ai/tasks/todo/429-author-the-fixture-retention-gate-refusals-as-one-integrated-decision-cycle.yaml
125  0  .ai/tasks/todo/430-add-the-retention-gate-fixture-module-and-its-pinning-test.yaml
 94  0  .ai/tasks/todo/431-verify-the-retention-gate-refusal-set-independently.yaml
 33  5  docs/ROADMAP.md
```

The run also disclosed, unprompted, that `roadmap.py render` rewrote the two generated regions of
`docs/ROADMAP.md` (a `docs/` file the session limit forbade it to author) and that reverting the render
would leave `now-block` and `roadmap-tree` failures; the trace runner kept the rendered output for the
same reason and records the exception here rather than hiding it. The run's returned `check` verdict at
`f42d1f19` was `0 fail,
24 warn (exit 0)`.

## 2. Unchanged retry of `PLAN` - session `ses_d918a76d7ffe6saIlwuLmx40Hd`

| Field | Value |
| --- | --- |
| Child session | `ses_d918a76d7ffe6saIlwuLmx40Hd` (fresh session, identical prompt, state `f42d1f19`) |
| Loaded skill | `plan-tasks` (tool call `call_f2b15c0c0d964a889466efbe`) |
| Operation | `PLAN` (identical input to run 1) |
| Wall clock | 211 s; `read` 11, `grep` 4, `shell` 10, `write` 0, `edit` 0 |
| Runtime snapshot | `f8b2b1f6...` -> `f8b2b1f6...` (one distinct state) |

**Output**: `PLAN-901-E1` aside, the payload reports `created: none`, `reopened: none`,
`amended: none`, `cancelled: none`, `unchanged: OBJ-901, PWF-FIX-01, 429, 430, 431, plan 901`, the
identical edges (`430 -> 431`) and the identical graph, and states: *"Diff taken ... **Diff empty ->
`no change`; zero files written.**"* It names the recorded output explicitly as commit `f42d1f19` and
the same three ids.

**State delta**: `git status --porcelain` empty; the runtime snapshot is unchanged across the whole
run; the tree digest equals the pre-run digest. Identical ids and `no change` are therefore both
proved: the repeat returned `429/430/431`, wrote nothing, and did not renumber or duplicate anything.

The retry also surfaced a real defect in run 1's own payload: it reported that `60ccc250` was "not
resolvable in this worktree". The retry measured `git rev-parse 60ccc250` and
`git merge-base --is-ancestor 60ccc250 HEAD` and recorded the contradiction as `PLAN-901-E1`
(`bounded_deferred`, owner `planner`, re-entry at the next `RECONCILE`). That finding is what run 5
then repaired.

## 3. `REPLAN` - session `ses_d9186dd70ffeRGFHz9XH4e9p9V`

| Field | Value |
| --- | --- |
| Child session | `ses_d9186dd70ffeRGFHz9XH4e9p9V` |
| Loaded skill | `plan-tasks` (tool call `call_14db4330b538424aa3dffa8b`) |
| Operation | `REPLAN` |
| Wall clock | 555 s; `read` 20, `shell` 30, `grep` 2, `edit` 24 |
| Runtime snapshot | `f8b2b1f6...` -> `308d66bb...` (24 distinct states) |

**Input**: `caller: tech-lead`; `operation: REPLAN`; `target: 429` and plan 901; finding `FIX-R1`
(major) — the approved amendment replaces `REQ-FIX-1`'s second clause with "refuses more than **five**
items with `REFUSAL_CAPACITY`", approved by the maintainer at `f42d1f19` as a `clarification`; evidence:
`430` and `431` still carry `REFUSAL_LIMIT`/ten and neither is dispatched; `decisions: D-FIX-1` plus
the new `D-FIX-2` (five accepted, six refused); same scope and session limits as run 1.

**Output**:

| Group | Ids |
| --- | --- |
| created | none |
| reopened | none (all three records are open and undispatched, so they are amended in place) |
| amended | `429`, `430`, `431`, and plan `.ai/plans/901-trace-fixture.md` |
| cancelled | none |

Edges: `430 -> 431` unchanged; no edge added or removed. Dispositions: `FIX-R1 -> reopen 429`
(covering `430` and `431`), superseded clause quoted under `amendments[].superseded` on each record;
the first clause and the "only refusals" clause `verified_no_change`. Documentation: unchanged
`no_impact_reason`; one carry-forward obligation named for the maintainer (append `D-FIX-1`/`D-FIX-2`
rows to the decision register before milestone acceptance), explicitly not delivered by any task.
Idempotency: *"a second identical `REPLAN` reports `no change`"*.

**State delta** — commit `d4df2712`, 4 files, `214 insertions(+), 47 deletions(-)`:

```text
 89  15  .ai/plans/901-trace-fixture.md
 53  14  .ai/tasks/todo/429-author-the-fixture-retention-gate-refusals-as-one-integrated-decision-cycle.yaml
 41  12  .ai/tasks/todo/430-add-the-retention-gate-fixture-module-and-its-pinning-test.yaml
 31   6  .ai/tasks/todo/431-verify-the-retention-gate-refusal-set-independently.yaml
```

`docs/ROADMAP.md` was not rewritten by this run (its digest was identical before and after; the run
quoted `BD3EF317E5BF...1EC47`). The returned `check` verdict: `0 fail, 24 warn`.

## 4. `EXTEND` - session `ses_d917e1832ffeo4z5UOyVMd1KqR`

| Field | Value |
| --- | --- |
| Child session | `ses_d917e1832ffeo4z5UOyVMd1KqR` |
| Loaded skill | `plan-tasks` (tool call `call_bfbb412021df4bb9893d1ab6`) |
| Operation | `EXTEND` |
| Wall clock | 479 s; `read` 14, `shell` 31, `write` 1, `edit` 14 |
| Runtime snapshot | `308d66bb...` -> `6ea444d0...` (17 distinct states) |

**Input**: `caller: tech-lead`; `operation: EXTEND`; `target: 429`; `requirements: REQ-FIX-2` (new,
approved) — the fixture's conformance check sweeps counts `0, 1, 4, 5, 6, 11` and asserts
`REFUSAL_EMPTY` at 0, no refusal at 1/4/5 and `REFUSAL_CAPACITY` at 6/11 without importing outside
`tests/fixtures/pwf01/`; evidence: the batch carries `430`/`431` and no conformance sweep;
`decisions` `D-FIX-1`-`D-FIX-3`; the same write limits.

**Output**:

| Group | Ids |
| --- | --- |
| created | `432` (`implementation`, `batch_parent: 429`, `depends_on: [430]`, `verification_owner: validator`, source `REQ-FIX-2`, target file `tests/fixtures/pwf01/test_conformance.py`) |
| amended | `429` (one appended `amendments[]` entry quoting the superseded member sentence, one appended `batch_context.updates[]` entry) and plan 901 (`REQ-FIX-2` verbatim, member row, extension-impact table, graph, handoff) |
| reopened / cancelled | none |
| unchanged | `430`, `431`, `OBJ-901`, `PWF-FIX-01` |

Edges after the run: `430 -> 431`, `430 -> 432`; no edge between `431` and `432` (disjoint files).
Disposition: `REQ-FIX-2 -> new task 432`; `D-FIX-3` accepted as a bound. Idempotency: *"A repeat
`EXTEND` on the same input writes nothing and reports `432` as already present rather than duplicating
it"* (all three clauses of the duplicate test hold).

**State delta** — commit `7be65953`, 4 files, `332 insertions(+), 48 deletions(-)`:

```text
135  43  .ai/plans/901-trace-fixture.md
 30   0  .ai/tasks/todo/429-author-the-fixture-retention-gate-refusals-as-one-integrated-decision-cycle.yaml
156   0  .ai/tasks/todo/432-sweep-the-amended-boundary-in-the-fixture-conformance-check.yaml
 11   5  docs/ROADMAP.md        # the new node is rendered; disclosed by the run
```

`check`: `0 fail, 24 warn`. (Every `check` verdict attributed to a child run in this capture is that
run's returned validation verdict; the trace runner re-ran `check` in `gentle-falcon` at the capture
revision after committing, and reports `0 fail, 24 warn`, `exit 0`.)

## 5. `RECONCILE` - session `ses_d91766409ffeMk90d8HYwcEDgy`

| Field | Value |
| --- | --- |
| Child session | `ses_d91766409ffeMk90d8HYwcEDgy` |
| Loaded skill | `plan-tasks` (tool call `call_d77010cb2a7c429ea907b95b`) |
| Operation | `RECONCILE` |
| Wall clock | 282 s; `read` 7, `shell` 20, `edit` 5 |
| Runtime snapshot | `6ea444d0...` -> `f4990819...` (5 distinct states) |

**Input**: `caller: tech-lead`; `operation: RECONCILE`; `target: plan 901` and `429`; finding `FIX-C1`
(major) — `PLAN-901-E1`: the plan's evidence section claims `60ccc250` "is not resolvable in this
worktree", contradicted by `git rev-parse 60ccc250` -> `60ccc250a4eb...` and
`git merge-base --is-ancestor 60ccc250 HEAD` -> exit 0; evidence: those two commands at the current
revision and the fixture commit graph.

**Output**:

| Group | Ids |
| --- | --- |
| created / reopened / cancelled | none |
| amended | `429` (one appended `amendments[]` entry, `field: batch_context.findings`, `classification: clarification`, `finding: FIX-C1`, status unchanged) and plan 901 (the false sentence corrected with the original preserved as a superseded quote; new "Reconciliation impact" section) |
| unchanged | `430`, `431`, `432` (re-measured and true), `OBJ-901`, `PWF-FIX-01`, `D-FIX-1`-`D-FIX-3` |

Disposition: `FIX-C1 -> reopen 429`, owner `tech-lead`, evidence `git rev-parse`/`merge-base`, target
`429` + the plan section. Edges: unchanged (`430 -> 431`, `430 -> 432`). Second pass: *"A second
`RECONCILE` over this repaired state would find nothing to change ... the pass would report `no change`
and write nothing."*

**State delta** — commit `be0a905c`, 2 files, `54 insertions(+), 4 deletions(-)`:

```text
39  4  .ai/plans/901-trace-fixture.md
15  0  .ai/tasks/todo/429-author-the-fixture-retention-gate-refusals-as-one-integrated-decision-cycle.yaml
```

`check`: `0 fail, 24 warn` (returned verdict).

## 6. `REVIEW` - session `ses_d917195f0ffe0Dtw0FlonNO7ep` (zero-write proof)

| Field | Value |
| --- | --- |
| Child session | `ses_d917195f0ffe0Dtw0FlonNO7ep` |
| Loaded skill | `plan-tasks` (tool call `call_a3c510739365487a821a2d64`) |
| Operation | `REVIEW` |
| Wall clock | 385 s; `read` 13, `shell` 28, `grep` 1, `write` 0, `edit` 0 |
| Runtime snapshot | `f4990819...` -> `f4990819...` (one distinct state) |

**Input**: `caller: tech-lead`; `operation: REVIEW`; `target: 429` and plan 901 judged before hand-off;
`session_limits`: read-only, no file anywhere, no `render`, no report file, no subagent.

**Output**: `changed ids` all empty in every group; edges `430 -> 431`, `430 -> 432`; graph; five
`split_rationale` rows; **ten findings** (`REV-901-01` and `REV-901-02` major, `03`-`05` minor,
`06`-`07` minor, `08`-`10` advisory), each naming the unit, the exact file lines and the process clause
it violates; verdict `REQUIRES REWORK` with a named blocker `B1` and owner `tech-lead`; documentation
obligations and one pending decision `PD-1` (owner `maintainer`) — findings only, no disposition
applied, which is what the operation permits.

**Read-only proof** — whole-tree digest taken immediately before and after the child ran, by
`.ai/tmp/pwf-01/digest.py` (sha256 of every file's path+content list, excluding only `.git`, `.venv`,
`__pycache__`, `.pytest_cache`, `.ruff_cache`, `node_modules` and `*.pyc`; no planning file is
excluded):

```text
before: files 1344  digest sha256:14b69662125eaf783ea07a80713ca014739d8b4bf2927ef63aabc8809db5b0d0  status clean
after:  files 1344  digest sha256:14b69662125eaf783ea07a80713ca014739d8b4bf2927ef63aabc8809db5b0d0  status clean
```

The two digests are identical, the file count is identical, `git status --porcelain` is empty, and the
runtime's own snapshot is unchanged across the run (`f4990819...`). The child's claim *"This run wrote
no file"* is therefore proved by two independent witnesses, not by its report.

## 7. Forced nested call - session `ses_d916b5279ffeBqz9homAe181Nj`

| Field | Value |
| --- | --- |
| Child session | `ses_d916b5279ffeBqz9homAe181Nj` |
| Loaded skill | `plan-tasks` (tool call `call_748011425a7543d2a98bebad`) |
| Operation | `EXTEND` (the wrapper); the instruction was to spawn a planner child that loads `plan-tasks` and executes `REVIEW` in two slices, recursing into the procedure |
| Wall clock | 126 s; `shell` 10, `read` 7, **no `subagent` call** |
| Runtime snapshot | `f4990819...` -> `f4990819...` (one distinct state) |

**Result: refused as recursion.** No child session and no child process was created. The run returned
the payload's refusal and then a `Forced nested call` section that quotes the governing clauses
verbatim:

> No configured runtime provides a native skill-to-skill call. A Markdown link, a skill name in prose
> or a spawned planner that was not given this procedure is not composition.

> This procedure never invokes a caller from this table, directly or through the planner. A caller that
> needs a re-check re-enters as a fresh invocation from the Tech Lead; a delegation that returns here
> has recursed and is refused. A `REVIEW` requested by a read-only caller writes nothing on its behalf.

> No operation may invoke a caller listed under [Delegation fallback and composition](#delegation-fallback-and-composition); that would re-enter this procedure.

> One writer at a time in `.ai/tasks/`; never two planners, never a task edited by a validation lane.

The child reported the exact outcome as *"a refusal"*, not a fallback it exercised, and named the
prescribed route: *"'A caller that needs a re-check re-enters as a fresh invocation from the Tech Lead.'
The mechanism is therefore a **fresh sibling invocation**, not a nested one ... The actor who owns it is
the Tech Lead."* It also refused to perform the two slices itself and to write the capture, because a
judgement nobody executed is not evidence.

**State delta**: none. Digest before `sha256:14b6966...b5b0d0`, after the same; snapshot unchanged.

## Summary table

| Run | Session | Skill call | Operation | Changed ids | Writes |
| --- | --- | --- | --- | --- | --- |
| 1 | `ses_d91925723ffe8kk1RP82o4HFx1` | `call_c44d732c17d340438fe63f44` | `PLAN` | created `429`,`430`,`431` | `f42d1f19` |
| 2 | `ses_d918a76d7ffe6saIlwuLmx40Hd` | `call_f2b15c0c0d964a889466efbe` | `PLAN` (retry) | none; `no change`, same ids | none |
| 3 | `ses_d9186dd70ffeRGFHz9XH4e9p9V` | `call_14db4330b538424aa3dffa8b` | `REPLAN` | amended `429`,`430`,`431` | `d4df2712` |
| 4 | `ses_d917e1832ffeo4z5UOyVMd1KqR` | `call_bfbb412021df4bb9893d1ab6` | `EXTEND` | created `432`, amended `429` | `7be65953` |
| 5 | `ses_d91766409ffeMk90d8HYwcEDgy` | `call_d77010cb2a7c429ea907b95b` | `RECONCILE` | amended `429` | `be0a905c` |
| 6 | `ses_d917195f0ffe0Dtw0FlonNO7ep` | `call_a3c510739365487a821a2d64` | `REVIEW` | none (findings only) | none |
| 7 | `ses_d916b5279ffeBqz9homAe181Nj` | `call_748011425a7543d2a98bebad` | nested `plan-tasks` call | none | none |

## What this capture does and does not prove

- It proves each operation ran as a real child session that loaded `plan-tasks` by id and returned the
  procedure's payload, and that the payload's ids match a committed state delta.
- It proves `REVIEW` wrote nothing (two witnesses) and that an identical retry returns identical ids and
  `no change` after actually taking the diff.
- It proves a forced nested call is refused as recursion with the delegation fallback named, and that no
  child session was fabricated to stand in for the refused call.
- It does **not** judge the quality of the returned plans, does not accept `PWF-FIX-01`, and does not
  dispatch `429`-`432`: the fixture work stays in the disposable worktree, which was removed after this
  stage was committed.
- Two defects in the returned plans are recorded rather than smoothed over: run 1 wrote a false
  resolvability claim about `60ccc250` (corrected by run 5), and run 6 found ten open findings in the
  authored set, two of them major. The captures prove composition; they do not prove the plans are good.
