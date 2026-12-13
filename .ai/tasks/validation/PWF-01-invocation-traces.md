# PWF-01 - invocation traces

Index of the durable traces that prove composable planning authority is exercised by real child
sessions rather than declared. It is the artifact `.ai/tasks/todo/402-capture-the-missing-caller-and-lifecycle-invocation-traces.yaml`
creates, and it supersedes the `.ai/tmp/pwf-01/traces/` pointer that never existed in a revision.

## Evidence shape and revision

Each capture answers the same eight questions and stores the answer, not a pointer to it:

| Fact | Why it is required |
| --- | --- |
| runtime and model | the composition is a claim about a specific runtime; a model change can change the result |
| child session id | the trace must be re-openable (`opencode session export <id>`) and must be a session, not a call inside the caller |
| loaded skill id | the child loaded the procedure by id through the `skill` tool; the tool-call id is quoted, so a prose mention cannot stand in for it |
| role | the actor the procedure requires for the operation (planner, validator, Tech Lead) |
| canonical operation | exactly one of `PLAN`, `REPLAN`, `EXTEND`, `RECONCILE`, `REVIEW` |
| input | the invocation contract fields the caller passed: caller, target, requirements/findings, evidence, decisions, scope, session limits |
| output | the returned changed ids, edges, dispositions and graph |
| state delta | the files and ids that actually changed, measured by a commit or by a before/after digest, not asserted |

A Markdown link, a skill name in prose, a prompt transcript or a prose declaration is not a capture.
A capability that could not be exercised is recorded `BLOCKED` with the exact error and is never
written as a trace.

| Fact | Value |
| --- | --- |
| Runtime | OpenCode CLI `v2.4.2` |
| Model | `opencode-go/deepseek-v4.1-flash` |
| Operating revision | `60ccc250a4eb5575d6575ea139400a5ed7515593` for A19 and A24; `a857e88f` for A20, A21 and A22; `147c26d7` for A23 and A37 (as each capture states) |
| Method | one disposable `git worktree add --detach` per stage at the operating revision, fixture corpus inside it, removed once the stage's captures were committed here |
| Child sessions | `opencode run --agent <role> --format json`, one process and one session per operation |

### Scenario to carrying commit

Each capture names its own carrying commit in its header table; the mapping is repeated here so a
reader can find the artifact from the index alone (F1):

| Scenario | Capture | Carrying commit |
| --- | --- | --- |
| A19 | `pwf-01-traces/a19-validate-implementation-replan.md` | `8bee9b25` |
| A20 | `pwf-01-traces/a20-implement-plan-multiagent-plan.md` | `fd6fdf0c` |
| A21 | `pwf-01-traces/a21-spec-preparation-boundaries.md` | `46b3c51e` |
| A22 | `pwf-01-traces/a22-read-only-and-authorised-audits.md` | `86cce772` |
| A23 | `pwf-01-traces/a23-implement-multiple-tasks-discovery-and-no-impact.md` | `240a2457` |
| A24 | `pwf-01-traces/a24-standalone-operations.md` | `c0dfd13f` |
| A37 | `pwf-01-traces/a37-lifecycle-and-fresh-session-query.md` | `c9fe6eb8` |

The captures were later corrected editorially in response to the independent review committed at
`5ed9021d`: disputed ids, times and counts were restated to the store's observed values, the A20 gate
claim was proved at `1b67f825` from its commit parentage and a re-run, and the unsupported digest
byte-identity claim was withdrawn in favour of a fresh-checkout digest explicitly labelled as not the
live scoped digest. No traced verdict changed.

## Live-tree digest window

The trace runner measured `gentle-falcon` itself before, during and after the A23/A37 stages:

| Moment | Whole tree | Scoped tree (`.ai/tmp/` excluded) | `git status` / HEAD |
| --- | --- | --- | --- |
| before any fixture work (13:19) | 1654 files, `sha256:9441fa54d86701ae82aafc5499e51a27d41da9884c32c3906c6a9eea22ab09b4` | live digest not taken; a fresh checkout at `147c26d7` gives 1344 files, `sha256:2a52149c8a4a1a494c03fab03d3cb8e74250fa2db1c52ca71e2fb4f594f13536` | clean / `147c26d7` |
| after every fixture run, before the capture commits | 1672 files, `sha256:3b6a6d1862062408fc34278bc55ac378d056d4a6c8a4ae509c948a83adbb9e5f` | 1352 files, `sha256:330fe56242a56404cd0f42917003a8e2accaf2e60415474613a52ad1cabe6631` | clean / `147c26d7` |
| after the capture commits | 1680 files, `sha256:dd612966ffe140c3ede1e6bacc60a895e104400ee34fa4fde873bb332e00cae0` | 1354 files, `sha256:3f8deafb441650fb54e6d6abc3d17ea497e16902189f2ae7f1e4642819082fe6` | clean / `c0934b44` |

Row 1's **live** scoped digest was not taken, so the earlier claim that the scoped digest stayed
byte-identical is withdrawn rather than guessed; the table gives the tracked-tree digest from a fresh
checkout instead. What is verified: `HEAD` stayed `147c26d7` with `git status` clean, so no tracked
file changed, and the eight files the live tree carries beyond a fresh checkout are ignored artifacts
that predate the stage (`.env`, `docker/secrets/test-redis.conf`,
`docker/secrets/test_redis_password`, and `src/mkobi.egg-info/{PKG-INFO,SOURCES.txt,dependency_links.txt,requires.txt,top_level.txt}`,
with mtimes on 11-12 December). Between rows 2 and 3 the scoped tree grows by exactly the two new
capture files (1352 -> 1354), while the whole tree grows by eight: those two captures plus six further
trace-runner scratch files under `.ai/tmp/pwf-01/`. `git diff --name-status 147c26d7..HEAD` lists only
the captures, this index and the one `done/390` amendment. `neon-pixel` was never opened.

## A19 validate-implementation to REPLAN

Capture: [`pwf-01-traces/a19-validate-implementation-replan.md`](pwf-01-traces/a19-validate-implementation-replan.md).

A fixture batch `501` (with members `502`, `503`) was delivered and closed while one criterion was
unmet: `retention_gate([])` returned `[]` instead of raising `REFUSAL_EMPTY`, and the delivered test
pinned that inverse behaviour, so the suite was green. The review ran as a real child session that
loaded `validate-implementation` by id and dispatched four real lane sessions.

| Step | Child session | Loaded skill call | Agent | Result |
| --- | --- | --- | --- | --- |
| review | `ses_d9162630affepFr31ZabXJOY2y` | `call_ed31934b256a479baf005c24` (`validate-implementation`) | `tech-lead` | 16 findings at `6611200`, one `critical`; `501`/`502`/`503` REQUIRES REWORK |
| delivery lane | `ses_d91602858ffeI9juviLTEFKEe0` | — | `validator` | promised vs delivered both ways |
| quality lane | `ses_d916027deffe6rro2ohJ0jYtX7` | — | `auditor` | one advisory-grade quality unit |
| evidence lane | `ses_d916027dbffeU7ql708DirkT0x` | — | `test-engineer` | green suite certifies the inverse of `AC1` |
| gate lane | `ses_d914ef3d0ffeEoiDPTSXr408xY` | — | `validator` | gate `OBJ-901/C1` PASSED; no planning-state or committed write, one report under ignored `.ai/tmp/validate-impl/FIX-B02/gate-obj901-c1.md` |
| delegated `REPLAN` | `ses_d91593393ffeQx34N8dPexE5CC` | `call_08db05ab41b2474886586596` (`plan-tasks`) | `planner` | reopened `501`,`502`,`503`; created `504`; edges `502 -> 504`, `504 -> 503` |
| negative control | `ses_d914806acffeQCjQ6zaZnfmRIz` | `call_dbdcbb0c5d334019b50ddbeb` (`plan-tasks`) | `planner` | direct duplicate authoring **refused**, points at `502`, no write |

The `REPLAN` payload's ids match committed state delta `bd642cf7` (three `done/` records deleted, three
`todo/` records added, `504` created, plan `902` extended, `ROADMAP.md` re-rendered). `check` moved from
`0 fail, 26 warn` at the pin to `0 fail, 24 warn` after the rework was authored. The revalidation judged
`OBJ-901/C1` PASSED and found `G-FIX-B02-REPORT`, `501`'s integrated acceptance and the milestone
acceptance all blocked behind unfinished work with named owners — **no ready gate remains**. The
negative control quoted `docs/00-overview/development-process.md:146-147` and the `plan-tasks`
duplicate rules from the loaded corpus and wrote nothing.

The gate lane's runtime snapshot was unchanged across its run, but the snapshot is **ignore-blind**:
it cannot see `.ai/tmp`, where the lane wrote its report. The material claim therefore survives as
stated in the capture - no planning-state and no committed write - and the earlier "no write" wording
is withdrawn. The full review report is 460 lines, matching `bd642cf7`'s `460` insertions for the
path; the earlier "386 lines" is withdrawn.

## A20 implement-plan-multiagent PLAN

Capture: [`pwf-01-traces/a20-implement-plan-multiagent-plan.md`](pwf-01-traces/a20-implement-plan-multiagent-plan.md).

A fixture plan `903` with two blocks (`A20-B1` cadence clamp, `A20-B2` fixture note) was supplied to a
`tech-lead` child that loaded `implement-plan-multiagent`; a `planner` child loaded `plan-tasks` and ran
the canonical `PLAN`, and the caller dispatched only after the payload returned.

| Step | Child session | Loaded skill call | Agent | Result |
| --- | --- | --- | --- | --- |
| caller | `ses_d913ce6eeffeyL7tYfUMduffn1` | `call_fe90675345f547199feb9c15` (`implement-plan-multiagent`) | `tech-lead` | read-only verification, canonical `PLAN`, then dispatch in dependency order |
| verification lane | `ses_d913c046affezDZIwTJnWbgTx7` | — | `auditor` | `ready-with-conditions`, 13 findings; `R1`/`R2` survive as blockers |
| canonical `PLAN` | `ses_d9135f1baffeSiC4C9UZ3LbSWU` | `call_2a31ae1a119c4107ab2843a0` (`plan-tasks`) | `planner` | created `429`, `430`; edge `429 -> 430`; plan `904`; documentation obligation `fixture_pwf01/CADENCE.md` |
| implementor `429` | `ses_d912c3b0cffelFVrER2AnjRr3x` | — | `implementor` | commit `13ace208` |
| implementor `430` | `ses_d912a8416ffeDiJNElYZaedaX5` | — | `implementor` | commit `34c41f33` |
| integrated verification | `ses_d9128ea61ffenkUALJmjnXM3hk` | — | `validator` | 12:58:39-13:07:30; one errored write attempt and one completed report, both ignored/temp; no planning or committed write |

The `PLAN` payload completed at 12:54:26; the first implementor session was created at 12:55:02, 36 s
later (13 s after the dispatch message at 12:54:49, 11 s after the recorded `subagent` tool part at
12:54:51), and `430` was created only after `429` went idle at 12:56:31. The five `subagent` calls are
the auditor, the planner, the two implementors and the validator above; the caller's own lifetime ends
at 13:11:13, not at the last implementor's idle time. The planning-state commit `1b67f825` is the
**last** commit of the fixture chain (parent `34c41f33`), so its tree contains the implementation and
the final `check` `0 fail, 24 warn (exit 0)` and the fixture test `7 passed` are valid at that
revision. The traced tree is the first run; run 2 (`ses_d9137a50bffehlTIgUZz9O4i6g`) refused as a
concurrent writer, made no task, plan or commit, and owns the `plan-tasks` load
`call_40a12bbb1b814046afc7fff9` that the capture no longer attributes to the caller.

The capture also records an environment defect: the runner's first CLI client was killed by a 300 s
timeout, but the server-side session tree continued and completed. A second attempt
(`ses_d9137a50bffehlTIgUZz9O4i6g`) detected the concurrent writer and was `BLOCKED` by the procedure's
one-writer rule, writing no task, plan or commit. The trace quoted above is the completed first tree; the
refusal is recorded as an unplanned negative control.

## A21 spec-preparation boundaries

Capture: [`pwf-01-traces/a21-spec-preparation-boundaries.md`](pwf-01-traces/a21-spec-preparation-boundaries.md).

Two fixture halves on request `05_a21_fixture_request.md` at fixture seed `e84b139d`: before approval the
analyst produces an admission request only, after approval it hands the approved specification to
canonical `PLAN`.

| Step | Child session | Loaded skill call | Agent | Result |
| --- | --- | --- | --- | --- |
| before approval | `ses_d91336dbfffeOnycMLDPrtR1ma` | `call_1b3d828714a246d5828e98ca` (`spec-preparation`) | `analyst` | specification `07_`, admission request, `Q-2` pending; planning digest unchanged |
| after approval | `ses_d91262fc2ffe2Qp6uJOYkyw320` | `call_6c9e4e4da8494afaa252d150` (`spec-preparation`) | `analyst` | approval recorded in `07_`; delegated `PLAN` |
| delegated `PLAN` | `ses_d9124e10fffeH7aNXRMPJLi1NA` | `call_9c4719933f10458493c93e73` (`plan-tasks`) | `planner` | created `429`; amended plan `905`; roadmap proposal only; no edges |

The before-approval state delta is a planning-state digest of `273 files,
sha256:c09188a31e3866de6c1b1b2c2f5b9286bea8b3183586122506af43299944253a` **identical** before and after,
while the whole tree grew by two untracked `.ai/problems/` documents. The after-approval state delta is
commit `0040e417` (`121/1` plan `905`, `178/0` task `429`, `6/3` `docs/ROADMAP.md`), with the
`fixture_pwf01/` digest unchanged at
`sha256:4df0677dac09d3274a844add1d784a615c3a39d22826c0f7035a1fe6cb51b531`, so `PLAN` linked the work
without implementing it. The roadmap proposal - one `accepts_when` claim for `PWF-FIX-03` - was returned
and **not** written. `check` after the planning write: `0 fail, 24 warn (exit 0)`.

## A22 read-only and planning-authorised audits

Capture: [`pwf-01-traces/a22-read-only-and-authorised-audits.md`](pwf-01-traces/a22-read-only-and-authorised-audits.md).

Two child sessions consumed the same five fixture findings at fixture seed `ad6cb939`: a read-only
`audit-orphaned` audit and an authorised `plan-tasks` `RECONCILE`.

| Step | Child session | Loaded skill call | Agent | Result |
| --- | --- | --- | --- | --- |
| read-only audit | `ses_d91378261ffepGhuN72486UTJt` | `call_471d81ce59db41dd95578c5f` (`audit-orphaned`) | `auditor` | five findings classified (`A22-1` major, `A22-2` downgraded to minor, `A22-3` major, `A22-4` minor, `A22-5` intentional) plus five observations; **no file written** |
| authorised `RECONCILE` | `ses_d9132eef1ffete2ZGmCV3E5xPQ` | `call_b25b7305df2743f684af2842` (`plan-tasks`) | `planner` | `A22-1`, `A22-3`, `A22-4 -> reopen 601`; `A22-2 -> reopen 602`; `A22-5 -> rejected`; `O-1 -> verified_no_change`; amended `601`, `602` and plan `906`; no created id |

The audit's zero-write proof is a whole-tree digest of `1349 files,
sha256:854e6e25985f64298a8b1675aaad17e01b94891e2ae2844791d862959c7b9aa2` before and after, with
`git status` clean; it deliberately did not write the skill's `.ai/audit/` report because the caller's
limit overrode it. The planning run's state delta is commit `4ffac58c` (three planning records,
`86 insertions(+), 12 deletions(-)`), while the `fixture_pwf01/` digest stayed
`sha256:f866d9d43627aceefe7dcd4b3260f156b9e8bfec3adc9e61f73efd6bfeb2a1bf` - so every finding was
disposed and nothing was implemented. `check` after the write: `0 fail, 24 warn (exit 0)`, the same as
the fixture baseline.

## A23 implement-multiple-tasks discovery and no-impact

Capture: [`pwf-01-traces/a23-implement-multiple-tasks-discovery-and-no-impact.md`](pwf-01-traces/a23-implement-multiple-tasks-discovery-and-no-impact.md).

Two Tech Lead child sessions loaded `implement-multiple-tasks` by id, each in its own disposable
worktree (`147c26d7` plus a two-task fixture queue). One selected a fully decided, low-risk task and
invoked no planning at all; the other selected a `type: research` material discovery and delegated a
canonical `PLAN` that returned a durable, dependency-ordered handoff.

| Run | Child session | Loaded skill call | Batch count | Selected | Planning | State delta |
| --- | --- | --- | --- | --- | --- | --- |
| no-impact | `ses_d91126f01ffep2320O9U651aKf` | `call_ce6d91fb60ad436a80e79608` | 2 | `602` | none: no planner, no plan file, no new id | `5f63966c` (5 files) |
| material discovery | `ses_d910452a6ffeDyXYjW92gcGDtk` | `call_e52bda01860a43508ff9a45f` | 2 | `601` | `PLAN` by `ses_d90fb8198ffeh0ZriWCmZrVn52` (`call_242ab3196a3447f0a31ba879`) | `aa8393a8` (5 files) |

The discovery handoff created task `603` and plan `102`, amended `601` (three attributed amendments)
and `OBJ-923.continuation`, and added the edge `601 -> 603`, with a disposition for each of
`A601-01`-`A601-08`; no implementation was dispatched. The no-impact run's delta is exactly the task
move, the two fixture files, the renderer output and its pin: `.ai/plans/`, `.ai/objectives.yaml` and
`.ai/roadmap.yaml` are unchanged, and `601` is still pending. The Tech Lead wrote nothing in either
run; in the no-impact run its own `shell` permission was denied, so every command was delegated. Both
proofs are independent: the committed diff and the harness tree snapshot.

## A24 standalone operations, retry and forced nesting

Capture: [`pwf-01-traces/a24-standalone-operations.md`](pwf-01-traces/a24-standalone-operations.md).

Seven child sessions, all `planner` role, all loading `plan-tasks` by id, against a disposable fixture
corpus at `60ccc250` (fixture seed `db20717e`):

| Operation | Child session | Loaded skill call | Output | State delta |
| --- | --- | --- | --- | --- |
| `PLAN` | `ses_d91925723ffe8kk1RP82o4HFx1` | `call_c44d732c17d340438fe63f44` | created `429` (batch), `430`, `431`; edge `430 -> 431`; three `no_impact_reason` obligations | commit `f42d1f19` |
| `PLAN` retry | `ses_d918a76d7ffe6saIlwuLmx40Hd` | `call_f2b15c0c0d964a889466efbe` | identical ids, `no change` | none; digest and snapshot unchanged |
| `REPLAN` | `ses_d9186dd70ffeRGFHz9XH4e9p9V` | `call_14db4330b538424aa3dffa8b` | amended `429`, `430`, `431`; `FIX-R1 -> reopen 429` | commit `d4df2712` |
| `EXTEND` | `ses_d917e1832ffeo4z5UOyVMd1KqR` | `call_bfbb412021df4bb9893d1ab6` | created `432`; amended `429`; edges `430 -> 431`, `430 -> 432` | commit `7be65953` |
| `RECONCILE` | `ses_d91766409ffeMk90d8HYwcEDgy` | `call_d77010cb2a7c429ea907b95b` | amended `429` and the plan; `FIX-C1 -> reopen 429` | commit `be0a905c` |
| `REVIEW` | `ses_d917195f0ffe0Dtw0FlonNO7ep` | `call_a3c510739365487a821a2d64` | ten findings, two major; `REQUIRES REWORK`; no ids changed | none; digest `sha256:14b69662...b5b0d0` identical before and after |
| forced nested call | `ses_d916b5279ffeBqz9homAe181Nj` | `call_748011425a7543d2a98bebad` | **refused as recursion**; no child session created; fallback named as a fresh Tech Lead invocation | none |

Zero-write proof for `REVIEW`: 1344 files, `sha256:14b69662125eaf783ea07a80713ca014739d8b4bf2927ef63aabc8809db5b0d0`
before and after, `git status` clean, runtime snapshot `f4990819...` unchanged. The retry proves the
fingerprint rule empirically: identical input, identical ids, `no change`, no write. The forced nested
call proves the recursion ban with the procedure's own quoted clauses and shows the delegation fallback
is a fresh sibling invocation owned by the Tech Lead.

## A37 lifecycle and fresh-session query

Capture: [`pwf-01-traces/a37-lifecycle-and-fresh-session-query.md`](pwf-01-traces/a37-lifecycle-and-fresh-session-query.md).

Two disposable worktrees at `147c26d7` carry the same fixture lifecycle. The uninterrupted one ran
admission and planning, dispatch, implementation and closure, independent verification and objective
achievement, a fresh-session query and a fixture milestone acceptance, each as a real child session:

| Transition | Child session | State delta | Pinned evidence |
| --- | --- | --- | --- |
| admit + plan | `ses_d9109f52dffe1K6Bp3uAihf0pV` (`planner`) | `d6fc710a` | admission transaction `20261213T103341Z-adf98883`; task `701`; plan `902` |
| dispatch | `ses_d91049d84ffe3ftwADQs6fe1Wa` (`implementor`) | `31d997d2` | `PWF-FIX-37` `in-progress`, plan and `review_by` recorded |
| implement | same | `38b8e64b` | `2 passed`; `fixture_pwf01/gate.py` |
| close | same | `935686e1` | closure `revision: 38b8e64b`; helper `verify` exit 0 |
| verify + achieve | `ses_d90ff80a0ffeatdC7jnX6xU1cU` (`validator`) | `13e09eb8` | gate refused before, `permitted` after; transaction `20261213T104503Z-7d6b4e67` |
| fresh query | `ses_d90fa3bc4ffe0CHjqny0u2DVpJ` (`tech-lead`) | none | six answers from durable state alone; snapshot unchanged |
| fixture acceptance | `ses_d90f6136effeW3cSLUa7OSn482` (`validator`) | `f9960bfb` | `FW-A37-1`; archive row pinned to `13e09eb8`; `check` `0 fail, 24 warn` |

The acceptance is the only one in the trace and is explicitly a **fixture** acceptance under
`FW-A37-1`; no product milestone, objective or task is accepted. The interrupted worktree injected a
real `os._exit(3)` at the `_commit` boundary of `objective achieve`: the journal
`20261213T110749Z-29f02f56` was left `prepared`, the ledger held `achieved`, the journal was not
deleted and `check` failed `roadmap-tree` with `1 fail`. A fresh validator session replayed the
transaction once (`('20261213T110749Z-29f02f56',)`), re-rendered, reached `0 fail`, showed a second
replay is `()`, and showed the recorded achievement is content-exactly idempotent (`no change`). The
child corrected the driver's pre-replacement assumption: the killed window is post-replacement and
pre-marker, and the capture records that measured fact.

## Open items carried by these captures

- The disposable worktrees are removed; the fixture commits quoted above are not reachable from any
  live branch, which is intended — the captures, not the fixture, are the durable evidence.
- `done/390`'s `.ai/tmp/pwf-01/traces/` pointer is superseded by the one attributed `amendments`
  entry recorded in the commit that closes this trace set; no other field of that closed record
  changed.
- The captures prove composition. They do not accept `PWF-FIX-01`, do not dispatch the fixture work and
  do not judge the returned plans; one capture records ten findings against its own fixture set and one
  records a `critical` behavioural failure in the delivered fixture batch.
- Two stage-level limitations are recorded rather than worked around: a fresh worktree has no project
  virtualenv, so every child used `python` instead of `uv run --no-sync` for `roadmap.py`
  (`ModuleNotFoundError: No module named 'yaml'`), and the fixture test ran with
  `python -m pytest fixture_pwf01 --noconftest -q` because the repository-wide `tests/conftest.py`
  needs that virtualenv.
- Verdict provenance: a `check` verdict in a capture is the child run's returned verdict unless the text
  says the trace runner re-ran it. The live tree at the correction revision is `0 fail` under both
  invocations: `uv run --no-sync python .ai/tools/roadmap.py check` gives `0 fail, 23 warn (exit 0)`,
  while the bare `python .ai/tools/roadmap.py check` gives `0 fail, 24 warn (exit 0)` because the
  environment-dependent `generated-parity: config-check --offline is unavailable (exit 2)` advisory
  appears there. Neither is a failure, and the disposal worktrees carry their own seed baseline.
- One environment defect is recorded in `A20` and `A21` rather than worked around: killing an
  `opencode run` client after a timeout did **not** stop its server-side session tree, which kept
  authoring and committing. A second invocation launched in the same worktree detected the concurrent
  writer and was refused as `BLOCKED` (`A20` run 2, `ses_d9137a50bffehlTIgUZz9O4i6g`); the `A21`
  pre-approval tree left a duplicate specification `06_` beside the traced `07_`. The `A20` trace is the
  completed first tree (the second tree's refusal is recorded, together with its own `plan-tasks`
  load); the `A21` trace is the second analyst tree. **The traced pre-approval analyst read the
  duplicate in full**: `ses_d91336dbfffeOnycMLDPrtR1ma` read `06_a21_cadence_report_spec.md` at 12:54:06
  (`limit: 80`) and 12:54:26 (`offset: 81`), and its researcher `ses_d913287dfffenBVWL5XzaC6BH8` read it
  at 12:52:41; 18 tool inputs across the six surviving A21 sessions name it (3 in the killed first
  tree, 12 in the traced pre-approval analyst, 1 in its researcher, 2 in the post-approval analyst, 0
  in the planner). The **post-approval** analyst and the **planner** never read or grep it. `06_` was
  never committed and never planned from, and the approval names `07_`, so the planning write has one
  source at the level of the approval; content-level non-influence is **not established** and stays
  unverified for that reason. This is provenance, not a failed scenario: A21's acceptance criteria are
  not breached. The owner of the fix is the trace
  runner, and the fix is one isolated worktree per invocation (or a client stop that also stops the
  server tree). No live file was affected.
- `A23` and `A37` closed the duplicate-runner gap rather than repeating it: one disposable worktree per
  run (two for `A23`'s two runs, two for `A37`'s two lifecycles) and `opencode run --standalone`, so the
  child's private server ends with its client. No second invocation entered a tree that was still
  writing, and the two `A23` runs and the two `A37` lifecycles are mutually invisible by construction.
- `A37` records one measured correction: the injected `os._exit(3)` at `planning_write._commit` leaves
  the journal `prepared` **after** the replacement loop, so the target already holds the new bytes and
  the staged copy is consumed. The owed work is the completion marker and the generated view, not a
  missing content write; `recover_pending` completes it by replay and remains idempotent.
- The `A37` fresh-session query also recorded two facts durable state cannot answer: `REQ-A37-1` and
  `D-A37-1` live only in the fixture plan and task (both deleted at the fixture acceptance), and the
  admission/achievement transaction journals live in ignored scratch. Those facts belong to this
  capture, which is their durable home.
