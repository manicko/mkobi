# A37 - one uninterrupted lifecycle, one interrupted lifecycle, one fresh-session query

Capture for task `402`
(`.ai/tasks/todo/402-capture-the-missing-caller-and-lifecycle-invocation-traces.yaml`), scenario
`A37`. It records, on two disposable worktrees of the same revision:

1. one **uninterrupted** lifecycle - admission, planning, dispatch, closure, independent
   verification and objective achievement, and a fixture milestone acceptance - each transition by a
   real child session, with its state-delta commit and pinned evidence;
2. one **interrupted** lifecycle where a real planning write is killed between its prepared journal
   and its completion marker, followed by a recovery by a fresh session that never saw the failure;
3. one **fresh-session query** that reads only durable state and reconstructs the promise, the
   rulings, the remaining work, the evidence per task, the acceptance state and the next action.

The only milestone accepted is fixture milestone `PWF-FIX-37`, under the explicitly authorised
fixture decision `FW-A37-1`. No product milestone, objective or task is accepted. The fixture
acceptance lapses when its worktree is removed.

| Fact | Value |
| --- | --- |
| Capture taken at | `147c26d7` (operating revision); fixture seeds `a74f86c4` (`PWF-FIX-37`) and `df2f53b0` (`PWF-FIX-38`) |
| Carried by commit | the commit that adds this file and rewrites the A37 section of `.ai/tasks/validation/PWF-01-invocation-traces.md` in `gentle-falcon`; both fixture histories are disposable and were removed with their worktrees |
| Runtime | OpenCode CLI `v2.4.2`, `opencode run --standalone --format json`; one private server and one session tree per invocation |
| Model | `opencode-go/deepseek-v4.1-flash` (every session store row and assistant message; cost `0`) |
| Child roles | `planner` (admission/plan), `implementor` (dispatch/close), `validator` (verification, achievement, interruption, acceptance, recovery), `tech-lead` (fresh-session query) |
| Disposable worktrees | `C:\py_dev\mkobi\.worktrees\pwf-402-a37` and `...\pwf-402-a37-int`, each `git worktree add --detach ... 147c26d7`, each removed after this capture was committed |
| Live corpus | untouched: tracked tree at `147c26d7`, `git status` clean before and after every run; no fixture script wrote a non-scratch file in `gentle-falcon` |

## Evidence shape

- **The operation ran in a child session**: every row below names a session id that exists in the
  local session store with its agent, creation and idle time, and can be re-opened with
  `opencode session export <id>`. None is a call inside the trace runner.
- **Every transition has a state delta**: the planner and validator sessions do not commit; the trace
  runner committed their writes and quotes the commit's `--numstat`. The implementor committed its
  own dispatch and closure commits. The acceptance is committed by the runner after the validator's
  commands.
- **Every acceptance fact is pinned**: the gate table names the evidence path and revision; the
  archive row names the pre-deletion revision; the fixture authorisation is quoted verbatim.
- **The interrupted write is a real protocol state**: the journal is the module's own
  `.ai/tmp/planning-journal/<transaction>.json`, written by `planning_write._stage`; the interruption
  is `os._exit(3)` at the `_commit` boundary of the real `roadmap.py objective achieve --apply`.

### Fixture corpus

Both seeds are scripted on top of `147c26d7`: a fixture milestone row in `.ai/roadmap.yaml`
(`status: planned`, claim `C1 · OBJ-93x/C1`), its section in
`docs/roadmap/r-06-planning-workflow.md`, and an explicitly authorised fixture decision under
`.ai/tasks/validation/`. No objective and no task exist at the seed - admission and planning are the
lifecycle's own first transition.

`python .ai/tools/roadmap.py check` at each seed: `0 fail, 24 warn (exit 0)`, the same advisory
baseline as the operating revision. A fresh worktree has no project virtualenv, so every child used
`python`, not `uv run --no-sync`, and pytest ran with `--noconftest`; both substitutions are recorded
per transition and change no verdict.

The fixture authorisation, decision `FW-A37-1`, is the only acceptance authority in the trace:

> The trace runner, acting as the maintainer's delegate solely inside this disposable worktree at
> `147c26d7`, authorises the acceptance of the fixture milestone `PWF-FIX-37` as an **explicitly
> authorised fixture decision**.

> It accepts no product milestone, no live objective and no live task, and it lapses when
> the worktree is removed.

## 1. Uninterrupted lifecycle

Worktree `pwf-402-a37`, seed `a74f86c4` (`PWF-FIX-37` / objective id reserved `OBJ-937`).

| # | Transition | Child session | State delta | Pinned evidence |
| --- | --- | --- | --- | --- |
| 1 | **Admit + plan**: objective `OBJ-937` admitted active; task `701` and plan `902` authored | `ses_d9109f52dffe1K6Bp3uAihf0pV`, agent `planner`, 13:32:29-13:37:32; loaded `plan-tasks` (`call_01c1fc4d712f4f6293fea906`), operation `PLAN` | `d6fc710a` - `.ai/objectives.yaml` +82/-63, plan `902` +227, task `701` +151, `docs/ROADMAP.md` +13/-3 | admission transaction `20261213T103341Z-adf98883`; plan `.ai/plans/902-a37-fixture-lifecycle.md`; task `701-implement-the-fixture-gate-refusal-and-passthrough.yaml`; `check` `0 fail, 24 warn` |
| 2 | **Dispatch**: `PWF-FIX-37` `planned -> in-progress`, owner `implementor`, plan and `review_by` recorded | `ses_d91049d84ffe3ftwADQs6fe1Wa`, agent `implementor`, 13:38:18-13:43:23 | `31d997d2` - `.ai/roadmap.yaml` +3/-2 | the milestone row now names `plan: .ai/plans/902-a37-fixture-lifecycle.md`, `review_by: 2027-01-15` |
| 3 | **Implement + close**: `fixture_gate` and its two tests; task `701` `pending -> done` with closure, queue move and render re-pin | same implementor session | `38b8e64b` - `fixture_pwf01/gate.py` +26, `fixture_pwf01/test_gate.py` +31; then `935686e1` - task move +13/-1, `docs/ROADMAP.md` +9/-7, `tests/test_roadmap_render.py` +1/-1 | `python -m pytest fixture_pwf01/test_gate.py -q --noconftest` -> `2 passed`; closure `revision: 38b8e64b`, `closed_by: implementor`; closure helper `verify` exit 0 |
| 4 | **Verify + objective gate**: independent check of `701`; `OBJ-937` `active -> achieved` with one pinned evidence row | `ses_d90ff80a0ffeatdC7jnX6xU1cU`, agent `validator`, 13:43:53-13:46:47 | `13e09eb8` - `.ai/objectives.yaml` +14/-1, verification report +176, `docs/ROADMAP.md` +3/-4 | five-criterion table 5 PASS/0 FAIL; `accept-check` refused before the write (objective active) and **permitted** after; achieve transaction `20261213T104503Z-7d6b4e67`; evidence `C1` / `fixture_pwf01/gate.py` / `38b8e64b`; `check` `0 fail, 25 warn` |
| 5 | **Fresh-session query**: a new `tech-lead` session with no chat history answers six questions from durable state only | `ses_d90fa3bc4ffe0CHjqny0u2DVpJ`, agent `tech-lead`, 13:49:38-13:53:13 | **none** - the harness tree snapshot is identical before and after; `git status` clean at `13e09eb8` | answers quoted in §2; it re-ran `accept-check` -> `permitted` and `check` -> `0 fail, 25 warn` |
| 6 | **Fixture milestone acceptance**: gate, dry run, `status: accepted`, archive + receipts + retention | `ses_d90f6136effeW3cSLUa7OSn482`, agent `validator`, 13:54:11-13:58:12 | `f9960bfb` - plan `902` deleted, done task `701` deleted, verification report deleted, fixture authorisation deleted, `docs/ROADMAP.md` +2/-24, `.ai/roadmap.yaml` +1/-1, archive +10, acceptance record +272 | `accept-check` `permitted`; `accept-apply` dry run then `verdict: applied (exit 0)`; archive row at `docs/roadmap/archive/2026.md:122` pinned to `13e09eb8`; `check` returns to `0 fail, 24 warn` |

### 1.1 Admission and plan (`d6fc710a`)

The planner admitted the reserved objective through the canonical writer and authored exactly one
implementation task. Its returned payload records: created `OBJ-937`, task `701`, plan `902`; no
reopened, amended or cancelled id; no dependency edge (one task, one oracle); dispositions
`REQ-A37-1 -> new task 701`, `OBJ-937/C1 -> new task 701`, `D-A37-1 -> accepted_as_bound`, and the
empty-seam observation `verified_no_change`; documentation obligations evidenced as
`no_impact_reason` at both objective and task level. It refused a batch parent, a separate
verification task, a docs page and any status write.

### 1.2 Dispatch and closure (`31d997d2`, `38b8e64b`, `935686e1`)

The same implementor session performed the two transitions in order. The dispatch commit changes only
the milestone row. The implementation commit is exactly two created paths. The closure commit writes
the terminal `status` and the `closure` block (`state: done`, `closed_by: implementor`,
`revision: 38b8e64b`, five evidence entries), moves the record, re-renders the roadmap and re-pins
`LIVE_REGION_SHA256`; the helper `verify` exits 0 over the snapshot and protected digests.

### 1.3 Verification and the objective gate (`13e09eb8`)

The validator read the implementation rather than the closure prose, re-ran the test at the named
revision, and wrote `.ai/tasks/validation/A37-lifecycle-verification.md` with a five-row criterion
table. It then showed the gate's two answers:

| Moment | `milestone accept-check PWF-FIX-37` | Why |
| --- | --- | --- |
| before the achievement | `refused (exit 1)` | `OBJ-937` still active; both evidence rows `BLOCKED` - task completion is not evidence |
| after `objective achieve --apply` | `permitted (exit 0)` | both rows `PROVEN` at `38b8e64b`; the objective is achieved |

The achievement transaction `20261213T104503Z-7d6b4e67` records `state: achieved`, one evidence entry
per mandatory criterion and `decided_by: validator`. `permitted` is the next transition's
precondition, not an acceptance.

### 1.4 Fixture milestone acceptance (`f9960bfb`)

The acceptance child quoted `FW-A37-1`, ran the read-only gate (`permitted`), printed the dry-run
inventory, edited only the `PWF-FIX-37` row to `status: accepted`, then applied the retention. The
archive records:

```text
| `PWF-FIX-37` | Fixture lifecycle (A37 trace) | accepted 2026-12-13 | `13e09eb8a899af49f91db3f9f177740c36627ba1` |
```

with a dependency receipt for task `701` (`outcome: done`, `replaced_by: null`). The retention deleted
the plan, the done task, the verification report and the authorisation file; it kept the objective
record, the evidence path `fixture_pwf01/gate.py`, the archive row and the decision records. The
acceptance record itself (`.ai/tasks/validation/A37-milestone-acceptance.md`, committed in
`f9960bfb`) says in its own text that it is **a fixture acceptance under `FW-A37-1`, not a product
acceptance**, and that it lapses with the worktree.

The acceptance child recorded one honest ordering deviation: writing the acceptance record *before*
`--apply` would have made retention delete it (every validation file naming the milestone is in the
retention set), so it applied first and wrote the record afterwards. A second `accept-apply` on that
state would therefore refuse as `inconsistent-state`; the trace does not run a second one, and the
record marks that refusal as expected rather than a regression.

## 2. Fresh-session query - session `ses_d90fa3bc4ffe0CHjqny0u2DVpJ`

A new `tech-lead` child with no chat history, given only the six questions and the worktree path, read
the durable state at `13e09eb8` (`git status` clean) and answered:

| Question | Answer (condensed; ids and paths as the session quoted them) |
| --- | --- |
| **The promise** | `OBJ-937`, statement "The fixture gate must keep the accepted input set and refuse an empty input.", owner `maintainer`, mandatory `C1` = "The fixture gate refuses an empty input with the stable code `REFUSAL_EMPTY` and returns a non-empty accepted input unchanged.", bound to `PWF-FIX-37`; source `.ai/tasks/validation/PWF-01-invocation-traces.md` §A37 |
| **The rulings** | `FW-A37-1` fixture authorisation; `REQ-A37-1` and `D-A37-1` in plan `902`; the two fixed readings (exact message, identity return, closed refusal set); registry and ledger write authority; the fixture-scope statement in the track document. It also named what durable state **cannot** answer: `REQ-A37-1`/`D-A37-1` have no home outside plan `902` and task `701`, and the transaction journals live in ignored scratch |
| **The remaining work** | exactly one transition inside the fixture: `PWF-FIX-37` `in-progress -> accepted` plus archive/receipt/retention; owner is the acceptance gate (`validator` or `maintainer`), not the row's `owner: implementor`; it also listed the still-unwritten A37 capture and task `402` as owed outside the fixture |
| **The evidence per task** | one task, `701`: `status: done`, `closure.revision: 38b8e64b`, five evidence entries; it re-ran the test (`2 passed`) and diffed `38b8e64b..HEAD -- fixture_pwf01` (empty) instead of trusting the record |
| **The acceptance state** | `OBJ-937` achieved (`decided_by: validator`); `PWF-FIX-37` `in-progress`; `accept-check` quoted verbatim: both rows `PROVEN` at `38b8e64b`, `verdict: permitted (exit 0)`; `check` `0 fail, 25 warn`, including the `milestone-continuation` warning |
| **The one next action** | accept `PWF-FIX-37` at pin `13e09eb8`, by an actor other than `701`'s executor, with the record stating it is fixture-only under `FW-A37-1` |

The session wrote no file (`git status` clean; the harness tree snapshot is unchanged) and explicitly
refused to invent the two facts durable state did not hold. This is the fresh-session proof: the
promise, the rulings, the remaining work, the evidence, the gate answer and the next action are all
recoverable from files and ids alone.

## 3. Interrupted lifecycle

Worktree `pwf-402-a37-int`, seed `df2f53b0` (`PWF-FIX-38` / `OBJ-938`), same transitions 1-3:

| Transition | Child session | State delta |
| --- | --- | --- |
| admit + plan | `ses_d90f5eb6affezk4rFMiVrsCnse`, `planner`, 13:54:22-13:59:26; `plan-tasks` `call_1392a0d6c1c54d86abe4b15a`, operation `PLAN` | `549445fd` - objectives +82/-63, plan `903` +201, task `702` +129, roadmap +13/-3 |
| dispatch | `ses_d90eeda6dffelS1CGPffG4gbpO`, `implementor`, 14:02:05-14:05:36 | `670e1729` - `.ai/roadmap.yaml` +3/-2 |
| implement + close | same implementor session | `31ad6c91` - `fixture_pwf01/__init__.py`, `gate.py` +22, `test_gate.py` +27 (`6 passed`); `437b283d` - task move +23/-1, roadmap +9/-7, pin +1/-1 |

Pre-interruption state: HEAD `437b283d`, `OBJ-938` **active**, no journal, `check` `0 fail, 26 warn
(exit 0)`; the only owed work is the objective achievement transition.

### 3.1 The interruption point

Child session `ses_d90eb41f7ffeAneLEVrQq2h3HK`, agent `validator`, 14:06:00-14:10:10, verified `702`
and then ran the pre-placed driver `.ai/tmp/a37/interrupt_achieve.py`:

```text
python .ai/tmp/a37/interrupt_achieve.py OBJ-938 "C1|fixture_pwf01/gate.py|31ad6c91...|the fixture test proves ..."
```

The driver executes the real `roadmap.py objective achieve --apply` in-process with
`planning_write._commit` replaced by `os._exit(3)`. Observed:

| Fact | Observed value |
| --- | --- |
| process outcome | exit **3**, empty stdout |
| journal | `.ai/tmp/planning-journal/20261213T110749Z-29f02f56.json`, `state: "prepared"`, one operation |
| operation | path `.ai/objectives.yaml`; `old_digest` `32eca310...c374e43`; `new_digest` `680ba399...4f654bc1`; staged `.ai/objectives.yaml.20261213T110749Z-29f02f56.planning.tmp` |
| target | `.ai/objectives.yaml` already holds the new digest; `OBJ-938` reads `state: achieved` with the pinned `C1` evidence at `31ad6c91` |
| staged file | already consumed by the replacement loop; it no longer exists |
| `git status --porcelain` | ` M .ai/objectives.yaml` |
| `roadmap.py check` | `1 fail, 25 warn (exit 1)` - the one FAIL is `roadmap-tree: the milestone tree region is stale`; `docs/ROADMAP.md` still says `OBJ-938 active` and the milestone cell `active 1` |
| `milestone accept-check PWF-FIX-38` | `permitted (exit 0)` - both evidence rows `PROVEN` |

The interruption is therefore **between the prepared journal and the completion marker**: the
transaction is recorded and every target holds its result, but the commit marker was never written,
the journal was never deleted, and the generated view never re-rendered. The owed work is visible in
three independent places: the prepared journal, the uncommitted ledger change and a failing `check`.

**Recorded correction.** The driver's docstring assumed a pre-replacement window ("staged bytes
survive, no target replaced"). The interruption child measured the implementation and proved that
false at this revision: `planning_write._apply_locked` stages and writes the journal, then replaces
every target, and only then calls `_commit`; patching `_commit` therefore stops after the replacement.
The child reported this as a scenario deviation, not a product defect, and noted that `_replay`
deliberately skips an entry already at its new digest. The capture records the window that actually
occurred; no claim of a pre-replacement state is made.

### 3.2 Recovery - session `ses_d90e66ad7ffeu1N5EsQSWwqEzn`

A **fresh** `validator` session (14:11:17-14:14:14) with no history read the journal, then ran the
protocol's own recovery exactly once:

```text
python -c "import sys; from pathlib import Path; sys.path.insert(0, '.ai/tools'); import planning_write; print(planning_write.recover_pending(Path('.')))"
```

| Step | Observed |
| --- | --- |
| pre-recovery | journal `20261213T110749Z-29f02f56.json`, `state: prepared`; `OBJ-938` `achieved` in the ledger; `git status` ` M .ai/objectives.yaml` |
| recovery output | `('20261213T110749Z-29f02f56',)` - the transaction was replayed and completed |
| journal directory | empty; the prepared journal is gone |
| `roadmap.py render` | `generated regions updated`; `OBJ-938` becomes `achieved`, the milestone cell `achieved 1`, the continuity warning disappears |
| `roadmap.py check` | `0 fail, 25 warn (exit 0)` - the `roadmap-tree` FAIL is cleared |
| second recovery | `()` - nothing remains to replay |
| `objective achieve` with the recorded values (dry run) | `no change; OBJ-938 already records this outcome` |
| `objective achieve` with different summary/observation text (dry run) | `refused [wrong-state] OBJ-938 is achieved; only an active objective can be achieved` - content-exact idempotence, no silent overwrite |
| `milestone accept-check PWF-FIX-38` | `permitted (exit 0)`, both rows `PROVEN` |

The recovery child then committed nothing; the trace runner committed the settled state as
`cfa6a7d2` (`.ai/objectives.yaml` +13/-1, `docs/ROADMAP.md` +3/-4), and the worktree is clean at
`0 fail, 25 warn (exit 0)`.

**No silent dead end.** Had the journal not been durable, the crash would have left
`.ai/objectives.yaml` already at its post-replacement bytes with the staged copy consumed and no
record that a transition was in flight: nothing would have looked wrong, no command would have named
it, and the achieved ledger would have read as an unexplained working-tree edit that a checkout, a
re-render or a repeated achievement could discard without anyone noticing. The prepared journal made
the owed work explicit and the canonical recovery completed it.

## 4. State deltas at a glance

| Lifecycle | Transition | Commit |
| --- | --- | --- |
| uninterrupted | seed | `a74f86c4` |
| uninterrupted | admit + plan | `d6fc710a` |
| uninterrupted | dispatch | `31d997d2` |
| uninterrupted | implement | `38b8e64b` |
| uninterrupted | close | `935686e1` |
| uninterrupted | verify + achieve | `13e09eb8` |
| uninterrupted | fresh query | none |
| uninterrupted | fixture acceptance | `f9960bfb` |
| interrupted | seed | `df2f53b0` |
| interrupted | admit + plan | `549445fd` |
| interrupted | dispatch | `670e1729` |
| interrupted | implement | `31ad6c91` |
| interrupted | close | `437b283d` |
| interrupted | write killed / prepared journal | none (working tree) |
| interrupted | recovery + re-render | `cfa6a7d2` |

## What this capture proves and does not prove

- It proves a complete lifecycle ran as real child sessions, with a measured state delta and a pinned
  evidence row at every transition, and that the objective gate refused before the achievement and
  permitted after it.
- It proves the only acceptance is a **fixture** acceptance under `FW-A37-1`, recorded as such in the
  acceptance record, the archive row's milestone id and the commit subject; no product milestone,
  objective or task is accepted, and the acceptance lapses with the worktree.
- It proves a real interrupted planning write is recoverable by a fresh session from durable state
  alone: the owed transaction is replayed once, the journal is deleted, the state is consistent, a
  second replay is `()`, and the recorded achievement is content-exactly idempotent. It also records
  the correction that the killed window is post-replacement/pre-marker, not pre-replacement.
- It proves a fresh session with no history reconstructs the promise, the rulings, the remaining
  work, the evidence per task, the acceptance state and the next action from files and ids alone.
- It does **not** judge the quality of the fixture implementation, does not accept `PWF-FIX-38`, and
  does not make the fixture histories durable: both worktrees were removed after this capture was
  committed, and the ids quoted above are the durable record.
