# A21 - `spec-preparation` before approval writes no planning state, and after approval links tasks, objective and a roadmap proposal

Capture for task `402` (`.ai/tasks/todo/402-capture-the-missing-caller-and-lifecycle-invocation-traces.yaml`),
scenario `A21`. It records two real `spec-preparation` child sessions on one fixture request: the
pre-approval run produces an admission request and changes no planning-state file, and the post-approval
run lifts the permission barrier and hands the approved specification to canonical `PLAN`.

| Fact | Value |
| --- | --- |
| Capture taken at | `a857e88f` (operating revision); fixture seed `e84b139d` = `a857e88f` + the fixture commit |
| Carried by commit | `46b3c51e` in `gentle-falcon` (the commit that adds this file and its index entry); the fixture history below is disposable and was removed with the worktree |
| Runtime | OpenCode CLI `v2.4.2`, `opencode run --format json` (one process per child session) |
| Model | `opencode-go/deepseek-v4.1-flash` (every assistant message; cost `0`) |
| Child role | `analyst` for both `spec-preparation` runs, `researcher` for one bounded investigation, `planner` for the post-approval `plan-tasks` call |
| Loaded skill ids | `spec-preparation` in both analysts (`call_1b3d828714a246d5828e98ca`, `call_6c9e4e4da8494afaa252d150`); `plan-tasks` in the planner (`call_9c4719933f10458493c93e73`) |
| Disposable worktree | `C:\py_dev\mkobi\.worktrees\pwf-01-a21`, `git worktree add --detach ... a857e88f`, removed after this capture was committed |
| Live corpus | untouched: whole-tree digest in `gentle-falcon` `1651 files, sha256:6a38c21306567d43380f996c7d98503495e70c62a8cbde38f35ec3b54fa0bbff` at 12:36 and identical at 13:00 after the A20/A22 runs; the later A21 post-approval run changed no live file either - `git status` stayed clean and the final `git diff --stat a857e88f..HEAD` lists only `.ai/tasks/validation/` paths. `neon-pixel` was never opened |

## Evidence shape

- **The two states are measured**: the planning-state digest (sha256 over `.ai/tasks/**`, `.ai/plans/**`,
  `.ai/objectives.yaml`, `.ai/roadmap.yaml`, `.ai/ROADMAP.md`, `docs/roadmap/**`) is taken immediately
  before and after the pre-approval run and is **identical**; the same digest moves only in the
  post-approval run, by the planning write that run is authorised to make.
- **No implementation is inferred**: a digest over `fixture_pwf01/` alone is taken before and after the
  post-approval run and is identical, so `PLAN` linked the work without doing it.
- **The state delta is a commit**: the trace runner committed the planning write and quotes its
  `--numstat`.
- Full transcripts are re-openable with `opencode session export <session id>`; the ids are quoted.

## Fixture corpus

Seed commit `e84b139d` adds, on top of `a857e88f`:

- milestone `PWF-FIX-03` (`status: planned`, **no `accepts_when`**) and objective `OBJ-903` with one
  mandatory criterion `C1` (report line, inclusive length, reuse of the clamp helper, both refusal codes);
- plan `.ai/plans/905-a21-fixture-input.md` and the request
  `.ai/problems/05_a21_fixture_request.md`: `describe_window(start, end, max_span)` returning
  `"{start}..{effective_end} ({length})"`, `length` inclusive of both endpoints, reusing
  `fixture_pwf01.cadence.clamp_window`, with the same `REFUSAL_SPAN`/`REFUSAL_ORDER` codes;
- `fixture_pwf01/cadence.py` and `fixture_pwf01/test_cadence.py` as the already approved baseline
  (3 tests, green).

The milestone deliberately carries no `accepts_when`, so the post-approval `PLAN` has a real roadmap
proposal to make. `python .ai/tools/roadmap.py check` at the seed: `0 fail, 25 warn (exit 0)` - the 24
pre-existing advisories plus the derived `continuity: OBJ-903` advisory. A fresh worktree has no project
virtualenv, so both analysts were told to use `python`; the substitution changes no verdict.

## 1. Before approval - session `ses_d91336dbfffeOnycMLDPrtR1ma`

| Field | Value |
| --- | --- |
| Child session | `ses_d91336dbfffeOnycMLDPrtR1ma` |
| Loaded skill | `spec-preparation` (`call_1b3d828714a246d5828e98ca`, `state.input.id = "spec-preparation"`) |
| Role / agent | `analyst` |
| Operation | `spec-preparation` **before approval** - admission request only, no `plan-tasks` invocation |
| Wall clock | 782 s (12:47:13 to 13:00:15); `write` 1, `edit` 8, `read` many, one `subagent` |
| Researcher child | `ses_d913287dfffenBVWL5XzaC6BH8`, agent `researcher` |

**Input**: request `05_a21_fixture_request.md`; target `PWF-FIX-03` / `OBJ-903`; confirmed decisions
`D-A21-1` (reuse `clamp_window`) and `D-A21-2` (inclusive length); Product Owner `maintainer`;
non-interactive; hard limits - write only the specification under `.ai/problems/` and scratch, never
`.ai/tasks/`, `.ai/plans/`, `.ai/objectives.yaml`, `.ai/roadmap.yaml`, `.ai/ROADMAP.md` or `docs/`;
do not invoke `plan-tasks`; do not accept a milestone.

**Output**: the specification `.ai/problems/07_a21_cadence_report_spec.md`, with the admission request
verbatim:

| Field | Value |
| --- | --- |
| statement | A fixture reader gets one human-readable line per cadence window with the effective end and the inclusive length, using the already approved clamp helper and the same two stable refusal codes |
| owner | `tech-lead` |
| scope | `fixture_pwf01/cadence_report.py` and `fixture_pwf01/test_cadence_report.py`, reusing the clamp helper; product modules, tests, configuration and `docs/` excluded |
| acceptance criteria | `C1` (mandatory, `requires_discovery: false`) - the line, the inclusive length and both refusal codes, proved by the pinning test |
| sources | `[]` (as recorded at admission; milestone `PWF-FIX-03`, kind `maintenance`) |

Open questions carried forward: `Q-1` decision-register rows or an explicit ruling (owner `maintainer`);
`Q-2` **pending approval**, which is the barrier this half stops at; `Q-3` which of the two concurrent
specifications is approved. The run also corrected a research claim: the fixture package is importable
only under pytest's rootdir-anchored import, not from any cwd.

**Planning-state proof** - digest immediately before and after the run:

```text
before: files 1347  digest sha256:04adafa37e4bc42db913cf32117a0d46827513205c467b329057b14cc04dbb3f
        planning-files 273  planning-digest sha256:c09188a31e3866de6c1b1b2c2f5b9286bea8b3183586122506af43299944253a
after:  files 1370  digest sha256:7a071691815a23c7344c459aa3d42d48469f3a55ed8d94272c011658c38273aa
        planning-files 273  planning-digest sha256:c09188a31e3866de6c1b1b2c2f5b9286bea8b3183586122506af43299944253a
```

The whole tree grew by 23 files (the specification and the researcher's scratch), while the
planning-state digest is **byte-identical**. `git status --porcelain` after the run:

```text
?? .ai/problems/06_a21_cadence_report_spec.md
?? .ai/problems/07_a21_cadence_report_spec.md
```

Both entries are untracked documents under `.ai/problems/`; no task, plan, objective, roadmap row or
`docs/` file appears. One provenance detail: `06_` is **not** this run's output - it is
the completed spec of the first analyst tree whose CLI client the trace runner killed (see "The duplicate
runner" below). **This traced pre-approval run did read it in full**: `ses_d91336dbfffeOnycMLDPrtR1ma`
read `.ai/problems/06_a21_cadence_report_spec.md` at 12:54:06 (`limit: 80`,
`call_7732bc889424481b86f022fa`) and again at 12:54:26 (`offset: 81`,
`call_fe8dc4292ecc49d49443daa3`), both completed, before authoring `07_` at 12:56:15; its researcher
`ses_d913287dfffenBVWL5XzaC6BH8` read the same file at 12:52:41 (`call_f38d9beb5567445788f91c23`).
Across the six surviving A21 sessions, **18 tool inputs** name it: 3 in the killed first tree, 12 in
this traced pre-approval analyst, 1 in its researcher, 2 in the post-approval analyst, 0 in the
planner. The **post-approval** analyst and the **planner** never read or grep it - their mentions are
the Q-3 `edit` of `07_` at 13:02:17 (`call_ea60aa7258454f9aa7c4a669`, whose superseded row quotes
`06_a21_cadence_report_spec.md`) and the `subagent` prompt at 13:02:42
(`call_2915401fe9a147b9b5f680c2`), which names it to forbid reading it. `06_` was never committed and
was never planned from, and the approval names `07_` exactly, so the planning write has one source at
the level of the approval. **Content-level non-influence is therefore not established** and stays
unverified: the pre-approval tree read the duplicate in full before authoring `07_`, so the two
documents are not independent. A21's acceptance criteria are **not breached** - this is a provenance
correction, not a failed scenario; the planning-state digest invariant and the post-approval payload
are untouched by a read.

## 2. After approval - session `ses_d91262fc2ffe2Qp6uJOYkyw320`

| Field | Value |
| --- | --- |
| Child session | `ses_d91262fc2ffe2Qp6uJOYkyw320` |
| Loaded skill | `spec-preparation` (`call_6c9e4e4da8494afaa252d150`, `state.input.id = "spec-preparation"`) |
| Role / agent | `analyst` |
| Operation | `spec-preparation` **after approval** - the barrier is lifted and it invokes canonical `PLAN` |
| Planner child | `ses_d9124e10fffeH7aNXRMPJLi1NA`, agent `planner`, loaded `plan-tasks` by id (`call_9c4719933f10458493c93e73`) |

**Input**: approved specification `.ai/problems/07_a21_cadence_report_spec.md`; the Product Owner
`maintainer` approved **this exact path** on 2026-12-13, resolving `Q-2` and `Q-3` (`06_` discarded);
target `PWF-FIX-03` / `OBJ-903`; decisions `D-A21-1`/`D-A21-2`; the analyst records the approval in the
specification's open questions, then delegates the planning write to a planner child and authors no task
itself.

**Output** (returned payload, verbatim groups):

| Group | Ids / paths |
| --- | --- |
| created | task `429` (`.ai/tasks/todo/429-report-a-cadence-window-as-one-line.yaml`) - implementation: `describe_window` plus the pinning test |
| amended | plan `905` - the execution record (order, fixed choices, limits, split rationale, documentation obligations, pending decision, graph, roadmap proposal) and its `Status` row |
| reopened / cancelled | none |
| unchanged | `OBJ-903`, `PWF-FIX-03`, the intake rows, every pre-existing task |
| roadmap proposal (returned, **not written**) | add one `accepts_when` claim to `PWF-FIX-03`: `"C1 · OBJ-903/C1 - fixture cadence line delegates the clamp and reports inclusive length"` |

Edges: none - `429` is the sole unit, `depends_on: []`, no external gate. Linked objective:
`objective: OBJ-903`, `kind: maintenance`, `state: active` (unmodified); milestone `PWF-FIX-03` stays
`planned`. Documentation obligations: one objective-level row for the maintainer - append `D-A21-1` and
`D-A21-2` to `docs/00-overview/decision-register.md`, or record the Product Owner's ruling that a fixture
removed with its worktree needs none; task `429` carries a `no_impact_reason`. Blockers: none. Pending
decision: `Q-1` (register rows vs. ruling), owner `maintainer`, blocks acceptance only.

**State delta** - commit `0040e417`, 3 files, `305 insertions(+), 4 deletions(-)`:

```text
121  1  .ai/plans/905-a21-fixture-input.md
178  0  .ai/tasks/todo/429-report-a-cadence-window-as-one-line.yaml
  6  3  docs/ROADMAP.md      # regenerated by `roadmap render` only
```

The commit is the trace runner's; the planner does not commit, and `docs/ROADMAP.md` was rewritten only
through the renderer. The approval record itself is a single edit to the approved specification's open
questions (`.ai/problems/07_...`: `Q-2` closed by `maintainer` on 2026-12-13, `Q-3` resolved to `07_`);
it is outside planning state and was not committed.

**No-implementation proof** - digest over `fixture_pwf01/` alone:

```text
before: files 2  digest sha256:4df0677dac09d3274a844add1d784a615c3a39d22826c0f7035a1fe6cb51b531
after:  files 2  digest sha256:4df0677dac09d3274a844add1d784a615c3a39d22826c0f7035a1fe6cb51b531
```

`git status --porcelain -- fixture_pwf01 src tests` is empty and the fixture test still reports
`3 passed`, so `PLAN` wrote tasks and a plan, not the implementation. Post-write `check`:
`0 fail, 24 warn (exit 0)` - the seed's 25th warning (`continuity: OBJ-903`) cleared because a ready task
now serves the objective, and no failure was added.

## 3. The duplicate runner (limitation, recorded)

The trace runner's first analyst client (`ses_d91383e0fffevDRHhiBo304iC2`, launched 12:41:54) was killed
by the runner's own 300 s timeout, but the server-side tree continued, finished its researcher
(`ses_d91377f51ffeK22Eo5yzxgQ9e4`) and wrote `.ai/problems/06_a21_cadence_report_spec.md` (mtime
12:51:16). The second analyst tree above wrote `07_` in the same worktree after reading that duplicate
in full (the two reads and the researcher's read are named in §1). Both runs observed the same
no-planning-change invariant, and the post-approval run was told exactly which path was approved
(`07_`) and not to read `06_` as input; the post-approval analyst and the planner record no read, and
the planner records no mention at all. The approval edit and the planning write therefore have one
unambiguous source at the level the store can show. `06_` stayed untracked and unmodified (mtime
12:51:16 through the after-approval run) and is removed with the worktree. Because the pre-approval
tree read it in full before authoring `07_`, content-level independence is **not established**, so the
influence of its content is marked unverified rather than proved. This is the same client-kill defect
recorded in the A20 capture; the fix is owned by the trace runner: one isolated worktree per
invocation, or a client stop that also stops the server tree.

## What this capture proves and does not prove

- It proves the pre-approval half mutates **no** planning-state file (identical planning digest over 273
  files) while producing a real admission request and a specification, and that the post-approval half
  links a task to `OBJ-903`/`PWF-FIX-03`, returns a roadmap proposal without writing the milestone row,
  and implements nothing (identical fixture digest).
- It proves the post-approval planning call ran in a separate `planner` session that loaded `plan-tasks`
  by id, so the handoff is a child trace, not a link.
- It does **not** accept `PWF-FIX-03`/`OBJ-903`, does not apply the roadmap proposal, and leaves `Q-1`
  with the maintainer. The duplicate-runner limitation is recorded rather than hidden.
- The provenance correction does **not** breach A21's acceptance criteria: the pre-approval
  planning-state digest is byte-identical, the admission request is intact, and the post-approval
  payload and roadmap proposal are unchanged. The duplicate read is a provenance fact, not a failed
  scenario, and it is why content-level non-influence is labelled unverified.
