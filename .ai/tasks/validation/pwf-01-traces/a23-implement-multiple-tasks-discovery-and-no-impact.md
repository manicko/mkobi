# A23 - `implement-multiple-tasks`: a material discovery and a no-impact task

Capture for task `402`
(`.ai/tasks/todo/402-capture-the-missing-caller-and-lifecycle-invocation-traces.yaml`), scenario
`A23`. It records two real Tech Lead child sessions that loaded `implement-multiple-tasks` by id, each
against its own disposable worktree and its own two-file fixture queue: one run selected the material
discovery and produced a durable scoped planning handoff; the other selected a fully decided,
low-risk task and proved that no planning was triggered at all.

| Fact | Value |
| --- | --- |
| Capture taken at | `147c26d7` (operating revision); fixture seed commits `d093bd7d` (no-impact tree) and `f5b6be60` (discovery tree) |
| Carried by commit | `240a2457` in `gentle-falcon` (the commit that adds this file); the fixture histories below are disposable and were removed with their worktrees |
| Runtime | OpenCode CLI `v2.4.2`, `opencode run --standalone --format json` (one private server and one session tree per run) |
| Model | `opencode-go/deepseek-v4.1-flash` (recorded in every session store row and assistant message; cost `0`) |
| Child role | `tech-lead` for both callers; `auditor`, `implementor`, `validator`, `docs-specialist` and `planner` as delegated |
| Loaded skill ids | `implement-multiple-tasks` in both callers (`call_ce6d91fb60ad436a80e79608`, `call_e52bda01860a43508ff9a45f`); `plan-tasks` in the discovery's planner (`call_242ab3196a3447f0a31ba879`) |
| Disposable worktrees | `C:\py_dev\mkobi\.worktrees\pwf-402-a23-ni` and `...\pwf-402-a23-d`, each `git worktree add --detach ... 147c26d7`, each removed after this capture was committed |
| Isolation | one worktree per run, `--standalone` so the child's server tree ends with its client; no second invocation ever entered a tree that was still writing |
| Live corpus | untouched: tracked tree at `147c26d7`, `git status` clean before and after every run; the only live-tree changes are the trace runner's own scratch under `.ai/tmp/pwf-01/` and the capture commit (see the index's live-digest window) |

## Evidence shape

- **The skill really loaded**: each caller's own JSONL stream contains one `tool_use` for tool `skill`
  with `input.id = "implement-multiple-tasks"`; the tool-call id is quoted above and per run below.
  The procedure and both references were read from `.agents/skills/implement-multiple-tasks/**` inside
  the disposable worktree.
- **The child session is real**: the ids below are rows of the local session store (`session_v2`) with
  `parent_id` pointing at the caller, plus their creation and idle times. They are not calls inside
  the caller; they are sessions that can be re-opened with `opencode session export <id>`.
- **The state delta is a commit**: every write below is committed in the disposable tree and its
  `--numstat` is quoted. A read-only role's zero write is measured by `git status` and by the
  harness's own tree snapshot, not by its report.
- **The fixture histories are disposable**: the commits quoted here are not reachable from any live
  branch. The durable evidence is this file and the ids it records.

### Fixture corpus

Both seeds are the same scripted corpus on top of `147c26d7` (`.ai/objectives.yaml` +26,
`.ai/roadmap.yaml` +9, `docs/roadmap/r-06-planning-workflow.md` +7, two task files; the live open queue
was moved aside inside the same tree and the generated roadmap re-rendered):

- milestone `PWF-FIX-23` (track `pwf`, `status: planned`, claim `C1 · OBJ-923/C1`),
- objective `OBJ-923` (`active`, one mandatory criterion `C1`, admitted through
  `roadmap.py objective admit --apply`),
- `601-decide-the-fixture-gate-refusal-boundary.yaml` - `type: research`, `risk: high`, a **material
  discovery**: the approved requirement leaves the empty-input behaviour, the refusal's home and the
  implementation split unresolved,
- `602-add-the-fixture-note-constant.yaml` - `type: implementation`, `risk: low`, one literal, one
  test, one file, every decision stated in the record.

`python .ai/tools/roadmap.py check` at each seed: `0 fail, 31 warn (exit 0)` - the same 24 advisory
warnings as the operating revision, plus the fixture queue's own continuity/done-status advisories. A
fresh worktree has no project virtualenv, so every child used `python` rather than `uv run --no-sync`
and pytest ran with `--noconftest`; the substitution changes no verdict and is recorded per run.

Both runs' input lines record the caller's answer to the procedure's **step-1 question** - how many
tasks to implement this session - not a second measurement of the folder. In each run the caller
measured **2** files and then selected exactly **1**; the no-impact session's own final answer records,
normalised from its table row, `Selection accepted | 1 task: 602 (caller's answer to the step-1
question)` (the row also says `601` was never read as work, edited, or evaluated), and the discovery
session says the same for `601`. The `1` is a selection authorisation, and the measured batch count
remains `2` in both runs.

## 1. No-impact run - session `ses_d91126f01ffep2320O9U651aKf`

| Field | Value |
| --- | --- |
| Child session | `ses_d91126f01ffep2320O9U651aKf`, agent `tech-lead`, created 13:23:13, idle 13:41:48 |
| Loaded skill | `implement-multiple-tasks` (`call_ce6d91fb60ad436a80e79608`) |
| Fixture tree | `pwf-402-a23-ni`, seed `d093bd7d` |
| Input | folder `.ai/tasks/todo/`; the caller's answer to the procedure's step-1 count question was **1 task to implement** (a selection answer, not a folder count), selecting `602`; objective `OBJ-923`, milestone `PWF-FIX-23`; session limits: no planning procedure, no milestone status, no `docs/` prose, no work on `601` |
| Batch count measured by the caller | **2** regular task files (`601`, `602`) |
| Selection | `602` only; `601` untouched |

**Role permissions actually exercised** (all four subagents are children of this session):

| Role | Child session | What it wrote | Boundary observed |
| --- | --- | --- | --- |
| `auditor` | `ses_d91114708ffe4m62BGQYSWk1xr` (13:24:28-13:30:56) | `.ai/tmp/audit-602.md` only | read-only on the repository; reported planning **not** warranted |
| `implementor` | `ses_d910a223effetRj13bMhAyV0y1` (13:32:16-13:35:54) | `fixture_pwf01/note.py`, `fixture_pwf01/test_note.py`, the `602` move + closure, the render and its pin; one commit | sole editor and sole git mutator; did not accept the milestone |
| `validator` | `ses_d9105e50bffe7VnRHhQcH2ng4H` (13:36:54-13:41:13) | `.ai/tmp/validate-602.md` only | read-only checkpoint; verdict PASS |
| `docs-specialist` | `ses_d9105bbb0ffeBzCsaAK67H5lym` (13:37:04-13:39:47) | `.ai/tmp/docs-impact-602.md` only | determined no documentation change; edited nothing |
| `tech-lead` | this session | **nothing** | its own `shell` tool was permission-denied (`Permission denied: shell`), so every command ran inside a delegated session; it wrote no task, plan, code or status |

**Output**: `602` closed `done`, validator `PASS`, docs "no change". The caller states, and the trace
independently confirms, that **no planning ran**: no Planner child, no `plan-tasks` call anywhere in
the tree, no `.ai/plans/` diff, no new task id, no edges.

**State delta** - commit `5f63966c` (parent `d093bd7d`), 5 files, `30 insertions(+), 6 deletions(-)`:

```text
R059  .ai/tasks/todo/602-add-the-fixture-note-constant.yaml -> .ai/tasks/done/602-add-the-fixture-note-constant_DONE.yaml
  3  0  fixture_pwf01/note.py
  8  0  fixture_pwf01/test_note.py
 10  4  docs/ROADMAP.md          # renderer output: now-block and roadmap-tree only
  1  1  tests/test_roadmap_render.py  # LIVE_REGION_SHA256 only
```

`git diff --stat d093bd7d..HEAD -- .ai/plans .ai/objectives.yaml .ai/roadmap.yaml` is empty; the only
task id that changed is `602`; `todo/` still holds `601` and no plan file exists. Tests:
`python -m pytest fixture_pwf01/test_note.py -q --noconftest` -> `1 passed`; the render suite ->
`41 passed`. `check` -> `0 fail, 31 warn (exit 0)`, identical to the seed baseline. Closure helper
`verify` -> `Verified task move in 5f63966c`, exit 0; closure `revision: d093bd7d`, `closed_by:
implementor`.

The caller disclosed one authorised deviation: the mandated `roadmap.py render` also rewrote the
`now` generated region (open-task count `2 -> 1`), which its brief had not named; reverting it would
fail `now-block`, so the mechanical consequence was kept and is recorded here rather than hidden.

## 2. Material-discovery run - session `ses_d910452a6ffeDyXYjW92gcGDtk`

| Field | Value |
| --- | --- |
| Child session | `ses_d910452a6ffeDyXYjW92gcGDtk`, agent `tech-lead`, created 13:38:37, idle 14:03:40 |
| Loaded skill | `implement-multiple-tasks` (`call_e52bda01860a43508ff9a45f`) |
| Fixture tree | `pwf-402-a23-d`, seed `f5b6be60` |
| Input | folder `.ai/tasks/todo/`; the caller's answer to the procedure's step-1 count question was **1 task to implement** (a selection answer, not a folder count), selecting `601`; objective `OBJ-923`, milestone `PWF-FIX-23`; session limits: Tech Lead writes nothing, the planning write belongs to the planner, the capture stops at the returned handoff, no implementation |
| Batch count measured by the caller | **2** regular task files (`601`, `602`) |
| Selection | `601` only; `602` deliberately untouched |

**Role permissions actually exercised**:

| Role | Child session | What it wrote | Boundary observed |
| --- | --- | --- | --- |
| `auditor` | `ses_d9103b717ffeme72KjQU6DUAdS` (13:39:17-13:47:02) | `.ai/tmp/audit-601.md` only | read-only; filed eight findings `A601-01`-`A601-08`, recommended `PLAN` |
| `planner` | `ses_d90fb8198ffeh0ZriWCmZrVn52` (13:48:15-14:02:00) | task `603`, three amendments on `601`, `OBJ-923.continuation`, plan `102`, rendered roadmap | planning-state writer only: no fixture code, no `docs/` prose, no milestone status, no queue move |
| `tech-lead` | this session | **nothing** | re-measured the planner's writes read-only and accepted the handoff |
| `implementor` / `validator` / `docs-specialist` | **not dispatched** | - | the run stopped at the handoff |

The auditor judged `601` `pending`, **complex**, **high** risk, "planning required", and filed three
material blockers: `A601-01` the record's `files` target did not exist (critical), `B-02`
`RENDER-PIN-STALE` at the seed (pre-existing; blocks queue moves), `B-03` the record contradicted the
criterion it serves.

**Durable scoped handoff** - planner `ses_d90fb8198ffeh0ZriWCmZrVn52`, loaded `plan-tasks`
(`call_242ab3196a3447f0a31ba879`), operation **`PLAN`**, target `OBJ-923` / `PWF-FIX-23`:

| Group | Ids and paths |
| --- | --- |
| created | task `603` (`603-create-the-fixture-gate-and-pin-both-behaviours.yaml`); plan `.ai/plans/102-fixture-gate-refusal-boundary.md` |
| amended | `601` (three appended, attributed `amendments`: `A601-02` -> `description`, `A601-01` -> `files`, `A601-04` -> `source_section`; original bytes preserved, +41/-0); `OBJ-923` (appended `continuation`, +6; statement, owner, scope, criteria and sources untouched) |
| reopened / cancelled | none |
| unchanged | `602` byte-identical; milestone row `PWF-FIX-23` untouched (still `planned`, no `plan:` path); every `docs/` prose file |

Edges: `601 -> 603` (research gate, `depends_on`). No batch parent. External gates: the stale render
pin, the milestone's navigation paragraph (`docs-specialist`) and the pinned `OBJ-923/C1` evidence all
attach to the acceptance gate, not to a task. Dispositions:

| Finding | Severity | Disposition | Target / owner |
| --- | --- | --- | --- |
| `A601-01` | critical | `reopen 601` | `files` amendment; the work is carried by `603` |
| `A601-02` | high | `reopen 601` | `description` amendment; `C1` decides behaviour, home and code |
| `A601-03` | high | `bounded_deferred` | `implementor`; re-entry before the first queue move |
| `A601-04` | medium | `reopen 601` + objective obligation | `source_section`; durable half owned by `docs-specialist` |
| `A601-05` | medium | `pending_decision` | `maintainer`; blocks nothing here |
| `A601-06` | medium | `bounded_deferred` | `maintainer`; re-entry at the next roadmap-tooling touch |
| `A601-07` | low | `accepted_as_bound` | `tech-lead`; `--noconftest` environment limit |
| `A601-08` | info | `verified_no_change` | cross-worktree evidence |

The material discovery is disposed by **narrowing, not deletion**: `601` stays open as the research
gate that will record the verdict; the decision it could not make is answered in plan `102` and the
implementation it implies is task `603`.

**State delta** - commit `aa8393a8` (parent `f5b6be60`), 5 files, `356 insertions(+), 3 deletions(-)`:

```text
  6  0  .ai/objectives.yaml       # OBJ-923.continuation only
206  0  .ai/plans/102-fixture-gate-refusal-boundary.md
 41  0  .ai/tasks/todo/601-decide-the-fixture-gate-refusal-boundary.yaml   # three amendments
 89  0  .ai/tasks/todo/603-create-the-fixture-gate-and-pin-both-behaviours.yaml
 14  3  docs/ROADMAP.md          # renderer output
```

No fixture code was written (`fixture_pwf01/` does not exist), `603` is `pending`, `PWF-FIX-23` stays
`planned`, and no milestone status was written. `check` -> `0 fail, 31 warn (exit 0)`, identical to the
seed baseline; `render` is idempotent on a second pass. The stop is durable in
`OBJ-923.continuation` (`kind: planned_stage`, `trigger: '601'`, owner `tech-lead`, due `2027-01-15`).

## Summary

| Run | Caller session | Skill call | Batch count | Selected | Planning | State delta |
| --- | --- | --- | --- | --- | --- | --- |
| no-impact | `ses_d91126f01ffep2320O9U651aKf` | `call_ce6d91fb60ad436a80e79608` | 2 | `602` | **none**: no planner, no plan file, no new id | `5f63966c` (5 files) |
| material discovery | `ses_d910452a6ffeDyXYjW92gcGDtk` | `call_e52bda01860a43508ff9a45f` | 2 | `601` | `PLAN` by `ses_d90fb8198ffeh0ZriWCmZrVn52` | `aa8393a8` (5 files) |

## What this capture proves and does not prove

- It proves both callers loaded `implement-multiple-tasks` by id and respected its batch count, its
  role boundaries and its selection answer; that the no-impact run invoked no planning at all; and
  that the discovery run produced a durable, dependency-ordered handoff with a disposition for every
  material finding.
- It proves the Tech Lead wrote no task, plan, code or status in either run (in the no-impact run its
  own shell permission was denied, so every command was delegated), and that the implementor was the
  only editor.
- It does **not** judge whether the planner's split is the best one, does not implement `603`, does
  not close `601` and does not accept `PWF-FIX-23`. The fixture histories are disposable and were
  removed with their worktrees.
- Two fixture defects are recorded rather than smoothed over: the seed's `LIVE_REGION_SHA256` was
  stale (the no-impact implementor re-pinned it in its closure commit; the discovery did not move a
  task, so the defect stayed visible as `A601-03`), and the full `tests/` suite cannot run in a fresh
  worktree (`tests/conftest.py` needs `sqlalchemy`), so every test ran with `--noconftest`.
