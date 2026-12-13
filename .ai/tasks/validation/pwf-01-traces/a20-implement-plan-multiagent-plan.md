# A20 - `implement-plan-multiagent` returns a canonical `PLAN` payload before dispatch

Capture for task `402` (`.ai/tasks/todo/402-capture-the-missing-caller-and-lifecycle-invocation-traces.yaml`),
scenario `A20`. It records a real Tech Lead child session that loaded `implement-plan-multiagent`,
delegated the canonical `PLAN` to a `planner` child that loaded `plan-tasks`, and dispatched the two
returned task ids only after that payload was returned.

| Fact | Value |
| --- | --- |
| Capture taken at | `a857e88f` (operating revision); fixture seed `51166c77` = `a857e88f` + the fixture commit |
| Carried by commit | `fd6fdf0c` in `gentle-falcon` (the commit that adds this file and its index entry); the fixture history below is disposable and was removed with the worktree |
| Runtime | OpenCode CLI `v2.4.2`, `opencode run --format json` for the caller; subagents inside the caller session |
| Model | `opencode-go/deepseek-v4.1-flash` (every session's assistant message; cost `0`) |
| Child role | `tech-lead` for the caller; `auditor`, `planner`, two `implementor` lanes and `validator` for the delegated work |
| Loaded skill ids | `implement-plan-multiagent` in the caller (tool call `call_fe90675345f547199feb9c15`); `plan-tasks` in the planner (tool call `call_2a31ae1a119c4107ab2843a0`) |
| Disposable worktree | `C:\py_dev\mkobi\.worktrees\pwf-01-a20`, `git worktree add --detach ... a857e88f`, removed after this capture was committed |
| Live corpus | untouched: whole-tree digest in `gentle-falcon` `1651 files, sha256:6a38c21306567d43380f996c7d98503495e70c62a8cbde38f35ec3b54fa0bbff` at 12:36 and identical at 13:00 after the A20/A22 runs; the later A21 post-approval run changed no live file either - `git status` stayed clean and the final `git diff --stat a857e88f..HEAD` lists only `.ai/tasks/validation/` paths. `neon-pixel` was never opened |

## Evidence shape

- **The caller loaded the skill by id**: the root stream contains one `tool_use` for tool `skill` with
  `input.id = "implement-plan-multiagent"` (`call_fe90675345f547199feb9c15`), and the procedure and its
  references were read from `.agents/skills/implement-plan-multiagent/**` in the disposable worktree.
- **The canonical operation ran in a separate session**: the `planner` child
  `ses_d9135f1baffeSiC4C9UZ3LbSWU` loaded `plan-tasks` by id (`call_2a31ae1a119c4107ab2843a0`) and
  returned the `PLAN` payload. The traced caller did **not** load `plan-tasks`; the load
  `call_40a12bbb1b814046afc7fff9` belongs to run 2 (`ses_d9137a50bffehlTIgUZz9O4i6g`, 12:43:03) and
  is not part of this tree.
- **Ordering is measured from the harness**: session creation and idle times come from the local session
  store (`session_v2`), and the payload completion time comes from the planner's exported assistant
  message. The implementor sessions were created only after the payload completed.
- **The state delta is a commit**: the trace runner committed the planning write and quotes its
  `--numstat`; each implementor committed its own scoped change.
- Full transcripts are re-openable with `opencode session export <session id>`; the ids are quoted below.

## Fixture corpus

Seed commit `51166c77` adds, on top of `a857e88f`: milestone `PWF-FIX-02` (`status: planned`,
`accepts_when: C1 - OBJ-902/C1`), objective `OBJ-902` with one mandatory criterion `C1`, and the
supplied plan `.ai/plans/903-a20-fixture-input.md` with two blocks - `A20-B1` (a pure `clamp_window`
helper with two stable refusal codes and its pinning test) and `A20-B2` (a fixture-local note with a
text assertion). `python .ai/tools/roadmap.py check` at the seed: `0 fail, 25 warn (exit 0)` - the 24
pre-existing advisories plus one "no open task names this milestone", which is the correct state of an
empty fixture milestone. A fresh worktree has no project virtualenv, so the children were told to use
`python`; the substitution changes no verdict.

**Plan status before the run**: `903` is a supplied plan, not an execution plan - it states intent and
acceptance but authors no task. That is what forces the caller to delegate an execution plan and a
canonical `PLAN` instead of dispatching prose.

## 1. Caller - session `ses_d913ce6eeffeyL7tYfUMduffn1`

| Field | Value |
| --- | --- |
| Child session | `ses_d913ce6eeffeyL7tYfUMduffn1` |
| Loaded skill | `implement-plan-multiagent` (`call_fe90675345f547199feb9c15`) |
| Role / agent | `tech-lead` |
| Operation | the skill's own procedure, whose planning handoff is canonical `PLAN` before dispatch |
| Session lifetime | created 12:36:49, idle 13:11:13 (outcome `succeeded`) |

**Input** (the invocation contract carried in the prompt): `caller: tech-lead` (task 402, scenario A20);
`operation: implement-plan-multiagent`; `target: PWF-FIX-02 / OBJ-902`; supplied plan
`.ai/plans/903-a20-fixture-input.md`; approved decisions `D-A20-1` (module-local refusal with a `code`)
and `D-A20-2` (stdlib only); scope `fixture_pwf01/**` plus the planning records and the generated
`docs/ROADMAP.md`; session limits - no task authored by the caller, no `docs/` prose, no `src/` or
`tests/`, no milestone acceptance; the run must report the child sessions, the `PLAN` payload and the
order.

## 2. Read-only verification lane - session `ses_d913c046affezDZIwTJnWbgTx7`

| Field | Value |
| --- | --- |
| Child session | `ses_d913c046affezDZIwTJnWbgTx7`, agent `auditor` |
| Task | verify plan `903` read-only: baseline facts, milestone/objective rows, duplicate search, plan-contract fit, `REQ-A20-1` consistency, risks |
| Lifetime | created 12:37:47, idle 12:43:39 |
| Verdict | `ready-with-conditions`, 13 findings (`AUD-A20-1` to `AUD-A20-13`) |

The auditor opened the two conditions that survive into the planner's payload as blockers `R1`
(`PWF-FIX-02.accepts_when` uses `-` where the gate resolves `^C\d{1,3} · OBJ-\d{3}/Cn`, so the milestone
acceptance gate refuses on `claim-reference`) and `R2` (`LIVE_REGION_SHA256` does not match the region
the run regenerates). It wrote one report under `.ai/tmp/` and changed no planning record.

## 3. Canonical `PLAN` - session `ses_d9135f1baffeSiC4C9UZ3LbSWU`

| Field | Value |
| --- | --- |
| Child session | `ses_d9135f1baffeSiC4C9UZ3LbSWU`, agent `planner` |
| Loaded skill | `plan-tasks` (`call_2a31ae1a119c4107ab2843a0`, `state.input.id = "plan-tasks"`) |
| Operation | `PLAN` (caller `implement-plan-multiagent`, target `OBJ-902` / `PWF-FIX-02`) |
| Lifetime | created 12:44:25, **payload completed 12:54:26**, idle 12:54:26 |

**Input**: the supplied plan `903` with blocks `A20-B1`/`A20-B2`, `REQ-A20-1`, `D-A20-1`/`D-A20-2`,
the observed revision `51166c77`, and the auditor's 13 findings; write authority limited to the next
execution plan, `.ai/tasks/todo/`, and `docs/ROADMAP.md` through `roadmap render`.

**Output** (returned `PLAN` payload, verbatim groups):

| Group | Ids |
| --- | --- |
| created | task `429` (`A20-B1`, implementation) and task `430` (`A20-B2`, implementation) |
| reopened | none - reopen-before-create ran by path, by primary symbol (`clamp_window`, `CadenceRefusal`, `CADENCE.md`) and by title; nothing covered the unit |
| amended / cancelled | none |
| unchanged | `OBJ-902`, milestone `PWF-FIX-02` (row untouched, no status), plan `903`, every pre-existing task, `src/`, `tests/`, `docs/` prose |
| plan written | `.ai/plans/904-a20-fixture-execution.md` |

Edges: `429 -> 430` (`depends_on`; the note documents the symbols `429` introduces). One external gate,
`CLOSURE-PIN` (`LIVE_REGION_SHA256`, owner `maintainer`), blocks closure, never dispatch. Documentation
obligations: `fixture_pwf01/CADENCE.md` is the only affected document (`create`), with a
`no_impact_reason` on `429` and once for `OBJ-902`; no `docs/` page is authored. Blockers: `R1`
(`accepts_when` separator) and `R2` (stale live-region pin), both owned by the maintainer and both
blocking the acceptance/closure gate only - **nothing blocks dispatch of `429`**. Dispositions: the
auditor's 13 findings are each disposed (`new task` into `429`/`430`, `verified_no_change` where the
condition is already satisfied, `bounded_deferred` with an owner and a re-entry for `R1`/`R2`), and two
pending decisions are left with the maintainer (`PD-1` registry `plan` repoint, `PD-2` fixture re-pin
policy). The payload also records one self-inflicted defect found and fixed before hand-off: a task first
carried `priority: low`, outside the closed table, corrected to `medium`.

## 4. Dispatch started only after the payload was returned

| Event | Harness time | Evidence |
| --- | --- | --- |
| planner `PLAN` payload returned | **12:54:26** | exported assistant message `msg_26ed236c5001FAmSDgizYyeaof`, `time.completed` |
| planner session idle | 12:54:26 | `session_v2.time_idle` |
| caller records the payload | 12:54:32 | root message "PLAN payload returned: created: 429, 430; edge 429 → 430 ... Verifying the authored records before dispatching 429" |
| caller dispatches `429` (first dispatch) | 12:54:49 (message) / 12:54:51 (`subagent` tool part `call_62c607c15ed44f65b4cc6d42`) | root message and the recorded tool part |
| implementor `429` session exists | 12:55:02 | `session_v2.time_created`, child of the caller |
| implementor `429` idle | 12:56:31 | `session_v2.time_idle`, commit `13ace208` |
| implementor `430` session exists | 12:56:54 | `session_v2.time_created`, child of the caller, after `429` went idle |
| implementor `430` idle | 12:58:01 | `session_v2.time_idle`, commit `34c41f33` |
| caller dispatches the verification lane | 12:58:24 | `subagent` tool part `call_c2fbc4f09fb3474390d1e5d1`, agent `validator` |
| verification session exists | 12:58:39 | `session_v2.time_created`, child of the caller |
| verification session idle | 13:07:30 | `session_v2.time_idle` |

The implementor sessions are children of the caller (`parent_id = ses_d913ce6e...`), so the order is a
session order, not a prose claim: the first implementor session was created **36 s after** the `PLAN`
payload completed, and **13 s after** the caller's dispatch message at 12:54:49 (or 11 s after the
recorded `subagent` tool part at 12:54:51); the second was created only after the first went idle. No
block was dispatched from plan prose; the caller dispatched `429` and `430`, the two ids in the returned
payload, on the returned edge.

### 4.1 The fifth child - session `ses_d9128ea61ffenkUALJmjnXM3hk`

The caller made **five** `subagent` calls, not four. The fifth child is the integrated verification
lane the capture previously omitted:

| Field | Value |
| --- | --- |
| Child session | `ses_d9128ea61ffenkUALJmjnXM3hk`, agent `validator`, title *Integrated verification of 904* |
| Lifetime | created 12:58:39, idle 13:07:30 |
| Tool parts | 48 (`shell` 32, `read` 8, `grep` 5, `write` 2, `glob` 1) |
| Writes | one attempted write that **errored** (`C:\Users\Om\AppData\Local\Temp\opencode\a20-pin-check.py`, `status: error`, permission rejected) and one completed report (`.ai/tmp/a20-validation-report.md`); both outside the planning state |
| Planning/committed writes | none |

The caller's own last actions (four `write` parts at 13:08:46-13:09:42 under
`C:\Users\Om\AppData\Local\Temp\opencode\a20-verify-1\`) happen after that lane idled, which is why the
caller lifetime ends at 13:11:13 rather than at the last implementor's idle time.

## 5. State delta

Planning write - commit `1b67f825` (the trace runner committed what the planner authored; the planner
does not commit). This is the **last** commit of the fixture chain, not the first: its parent is
`34c41f33`, so the planner's files stayed uncommitted while the implementors committed `13ace208` and
`34c41f33`, and the tree at `1b67f825` contains both the planning records and the implementation.

```text
170  0  .ai/plans/904-a20-fixture-execution.md
187  0  .ai/tasks/todo/429-create-the-fixture-cadence-clamp-and-pin-its-three-branches.yaml
140  0  .ai/tasks/todo/430-state-the-cadence-contract-in-the-fixture-note-and-pin-it-with-a-text-assertion.yaml
 12  4  docs/ROADMAP.md      # regenerated by `roadmap render` only
```

Implementor `429` - commit `13ace208`, 3 files, `81 insertions(+)`:

```text
 5  0  fixture_pwf01/__init__.py
35  0  fixture_pwf01/cadence.py
41  0  fixture_pwf01/test_cadence.py
```

Implementor `430` - commit `34c41f33`, 2 files, `62 insertions(+)`:

```text
42  0  fixture_pwf01/CADENCE.md
20  0  fixture_pwf01/test_cadence_note.py
```

Final gates at `1b67f825`: `python .ai/tools/roadmap.py check` -> `0 fail, 24 warn (exit 0)` (the seed
had 25; the ready tasks clear the derived `continuity: OBJ-902` advisory, and no failure is added), and
`python -m pytest fixture_pwf01 --noconftest -q` -> `7 passed` (six cases in `test_cadence.py` plus the
note's text assertion). The gate claim holds **because `1b67f825` is a descendant of both implementor
commits**: `git ls-tree -r --name-only 1b67f825 -- fixture_pwf01` lists all five fixture paths, and a
re-run of the suite in a throwaway worktree at `1b67f825` during the correction pass gives `7 passed`
(the correction pass verified this; the traced children did not run the suite at that revision). Both
the check and the test are the trace runner's measurements at the closing revision, not the children's
claims.

## 6. The duplicate runner, and why this capture is still a single trace

The trace runner's first attempt (session `ses_d913ce6eeffeyL7tYfUMduffn1`) was launched at 12:36:48
and its CLI client was killed by the runner's own 300 s timeout at 12:41:48. The **server-side session
tree did not stop**: the auditor finished, the caller resumed, the planner authored plan `904` and ran
`PLAN`, the two implementors completed, and the fifth child (the integrated verification lane)
completed afterwards. The runner then launched a second attempt
(`ses_d9137a50bffehlTIgUZz9O4i6g`, title *run 2*) in the same worktree without knowing the first tree
was alive. Run 2 detected the concurrent writer, proved it from the session store, and **refused**:

> A second, concurrent `tech-lead` session tree with the same mandate is executing in this same
> worktree ... My contract requires *my own* planner child ... dispatching on top would race on the same
> files and commits, and reporting the foreign planner's payload as mine would be fabrication.

Run 2's verdict is `BLOCKED`; its only child was an auditor (`ses_d9135dc3effe5leA7aeyX2Yslt`, created
12:44:30, idle 12:54:41), and it wrote only two scratch files under `.ai/tmp/`. Run 2 loaded
`implement-plan-multiagent` itself (`call_24aa0708bb1249ea8e265412`, 12:42:37) and `plan-tasks`
(`call_40a12bbb1b814046afc7fff9`, 12:43:03); neither call belongs to the traced caller. It produced no
task, no plan and no commit. That refusal is the procedure's own one-writer rule working: *"One writer
at a time in `.ai/tasks/`; never two planners."*

The capture above is therefore the **first** session tree, which completed the full procedure; run 2 is
recorded as an unplanned negative control and as an environment limitation. Its exact missing input, and
its owner, is: an isolated worktree per `opencode run` invocation (or a client-side stop that also stops
the server session tree) - the trace runner owns it. That is also why no root JSONL exists for the first
tree: its client was already gone when the tree finished; the durable session export and the commits are
the evidence, not a stdout stream.

## What this capture proves and does not prove

- It proves the caller loaded `implement-plan-multiagent` by id, delegated the canonical `PLAN` to a
  separate `planner` session that loaded `plan-tasks`, and dispatched only the returned ids `429`/`430`
  on the returned edge - with the payload completion (12:54:26) and the first implementor session
  creation (12:55:02) measured from the harness.
- It proves the returned plan and tasks exist as committed records and that the dispatch produced real,
  scoped commits (`13ace208`, `34c41f33`) and a green fixture proof.
- It does **not** accept `PWF-FIX-02`/`OBJ-902`, does not judge whether the two-task decomposition is the
  best one, and leaves `R1`/`R2`/`PD-1`/`PD-2` with the maintainer exactly as the payload states them.
- The fixture history is disposable and was removed with the worktree; the duplicate-runner incident is
  recorded rather than smoothed over, because it is the reason the run has no CLI transcript of its own
  final report.
