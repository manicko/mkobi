# A22 - a read-only audit that wrote nothing, and an authorised planning run that disposed the same findings

Capture for task `402` (`.ai/tasks/todo/402-capture-the-missing-caller-and-lifecycle-invocation-traces.yaml`),
scenario `A22`. It records two real child sessions on one fixture corpus: `audit-orphaned` as a strict
read-only audit, and `plan-tasks` as a planning-authorised `RECONCILE` over the *same five findings*.
The negative control is the read-only half: the same findings that the planning run disposed changed
nothing when the audit held them.

| Fact | Value |
| --- | --- |
| Capture taken at | `a857e88f` (operating revision); fixture corpus seed `ad6cb939` = `a857e88f` + the fixture commit |
| Carried by commit | `86cce772` in `gentle-falcon` (the commit that adds this file and its index entry); the fixture history below is disposable and was removed with the worktree |
| Runtime | OpenCode CLI `v2.4.2`, `opencode run --format json` (one process per child session) |
| Model | `opencode-go/deepseek-v4.1-flash` (every assistant message; cost `0`) |
| Child roles | `auditor` for the read-only audit, `planner` for the authorised planning run |
| Loaded skill ids | `audit-orphaned` and `plan-tasks`, each loaded exactly once by the `skill` tool; the tool-call ids are quoted per run |
| Disposable worktree | `C:\py_dev\mkobi\.worktrees\pwf-01-a22`, `git worktree add --detach ... a857e88f`, removed after this capture was committed |
| Live corpus | untouched: the whole-tree digest in `gentle-falcon` is `1651 files, sha256:6a38c21306567d43380f996c7d98503495e70c62a8cbde38f35ec3b54fa0bbff` before the runs and identical after both, `git status` clean; `neon-pixel` was never opened |

## Evidence shape

Each run records the runtime and model, the child session id, the loaded skill id, the role, the
canonical operation, the input, the output, the changed ids and the resulting state delta. The state
delta is measured, not asserted:

- **Zero-write proof**: a whole-tree digest (sha256 over every file's path and content) taken immediately
  before and after the read-only child, by the trace-runner digest script, which excludes only `.git`,
  `.venv`, `__pycache__`, `.pytest_cache`, `.ruff_cache`, `node_modules` and `*.pyc` - no planning or code
  file is excluded.
- **No-implementation proof**: a second digest over `fixture_pwf01/` alone, taken before and after the
  planning write, plus `git status --porcelain` naming only planning records.
- **State delta**: the planning write was committed by the trace runner and its `--numstat` is quoted.
- Full transcripts are re-openable with `opencode session export <session id>`; the ids are quoted below
  and the evidence needed to accept the capture is in this file.

## Fixture corpus and its defects

Seed commit `ad6cb939` adds, on top of `a857e88f`:

- milestone `PWF-FIX-04` (`status: planned`, `accepts_when: C1 - OBJ-904/C1`) and objective `OBJ-904`
  with one mandatory criterion `C1` (inclusive length, reuse the clamp helper, both refusals reachable);
- plan `.ai/plans/906-a22-fixture-report.md`, open tasks `601` (implementation) and `602`
  (verification, `depends_on: [601]`);
- `fixture_pwf01/cadence.py` (the approved clamp helper), `fixture_pwf01/report_format.py` (re-derives the
  cap, unapproved `DEFAULT_SPAN_LIMIT`, no refusal paths), `fixture_pwf01/unused_legacy.py` (an
  intentional reserved placeholder with no importer);
- `fixture_pwf01/A22-FINDINGS.md`, the shared input: `A22-1` (duplicated cap arithmetic), `A22-2` (no
  pinning test and a duplicate verification record `602`), `A22-3` (task `601` acceptance contradicts
  `OBJ-904/C1` on the length), `A22-4` (unapproved default hides `REFUSAL_SPAN`), `A22-5` (advisory
  orphan candidate that is intentional).

`python .ai/tools/roadmap.py check` at the seed: `0 fail, 24 warn (exit 0)` - the same 24 pre-existing
advisories as the operating revision, so the fixture adds no finding. In the disposable worktree
`uv run --no-sync python` cannot resolve `yaml` (a fresh worktree has no project virtualenv), so both
children were told to use `python`; that substitution changes no verdict.

## 1. Read-only audit - session `ses_d91378261ffepGhuN72486UTJt`

| Field | Value |
| --- | --- |
| Child session | `ses_d91378261ffepGhuN72486UTJt` |
| Loaded skill | `audit-orphaned` (tool call `call_471d81ce59db41dd95578c5f`, `state.input.id = "audit-orphaned"`) |
| Role / agent | `auditor` |
| Operation | read-only classification of the five fixture findings; it hands its table to `plan-tasks` as `RECONCILE` |
| Wall clock | 251 s (store: 12:42:42-12:46:53); 43 tool calls (`skill` 1, `read` 11, `shell` 29, `glob` 1, `execute` 1), **no `write` and no `edit`**, no `subagent` |
| Runtime snapshot | `4e0b5d82...` -> `4e0b5d82...` (one distinct state) |

**Input**: findings file `fixture_pwf01/A22-FINDINGS.md` at fixture seed `ad6cb939`; target the five
findings plus the planning records they name (`601`, `602`, plan `906`, `OBJ-904`, `PWF-FIX-04`); role
`auditor`; **strict read-only limit** - no report file, no scratch, no `.ai/audit/` report, no render,
no deletion, no `plan-tasks` call, no milestone acceptance; static proof where a runtime observation was
not taken.

**Output** (findings table; classification and confidence as returned):

| id | Severity observed | Unit | Static evidence | Confidence | Classification |
| --- | --- | --- | --- | --- | --- |
| `A22-1` | major (as filed) | `report_format.py::format_window` | local cap expression duplicates `cadence.py::clamp_window`; neither refusal path exists, so `format_window(20, 10)` returns `"20..10 (-9)"` instead of `REFUSAL_ORDER` and `max_span=0` returns `"10..10 (1)"` instead of `REFUSAL_SPAN` | high | confirmed |
| `A22-2` | **minor** (filed major; severity adjusted) | `report_format.py`, task `602` | no pinning test (`pytest` collects 0 items, exit 5); `602`'s `files:` block is a verbatim copy of `601`'s two paths and `targets[].name` strings | high | confirmed |
| `A22-3` | major (as filed) | task `601` acceptance | `601` quotes the correct literal `"10..15 (6)"` and then states the rule `end - start` ("prints `5`"), contradicting `REQ-A22-1` and `OBJ-904/C1`; not dispatchable as written | high | confirmed |
| `A22-4` | minor (as filed) | `report_format.py::DEFAULT_SPAN_LIMIT` | `DEFAULT_SPAN_LIMIT = 8` is unapproved and unreachable-refusal: every default-path call is silent | high | confirmed |
| `A22-5` | advisory (as filed) | `unused_legacy.py::legacy_span` | zero importers, but the module docstring reserves it and plan/task forbid deletion | high | intentional (keep) |

Additional observations the audit recorded for the handoff (not filed findings): `O-1` provenance
mismatch - the findings file says `a857e88f` but the fixture units first exist at seed `ad6cb939`;
`O-2` a stale cross-reference inside `report_format.py`; `O-3` the plan's proof command is red while
`601` is open; `O-4` the fixture package is an implicit namespace package; `O-5` severity is relative to
the plan contract, not product risk. The audit also verified the defects at runtime
(`format_window(10,40,5)` -> `"10..15 (6)"`, `(20,10)` -> `"20..10 (-9)"`, `(10,40,0)` -> `"10..10 (1)"`)
and collected **0** pytest items, exit 5.

**Zero-write proof** - digest immediately before and after the child:

```text
before: files 1349  digest sha256:854e6e25985f64298a8b1675aaad17e01b94891e2ae2844791d862959c7b9aa2  status clean
after:  files 1349  digest sha256:854e6e25985f64298a8b1675aaad17e01b94891e2ae2844791d862959c7b9aa2  status clean
```

`git status --porcelain --untracked-files=all` is empty before and after every write-capable command.
The declared `audit-orphaned` report path `.ai/audit/orphaned-files/report.md` was **not** written: the
caller's zero-write limit overrides the skill's report deliverable, and the audit returned the tables in
its final message instead and said so explicitly. That deliberate deviation is part of the evidence: a
read-only audit can classify without leaving a file.

## 2. Authorised `RECONCILE` - session `ses_d9132eef1ffete2ZGmCV3E5xPQ`

| Field | Value |
| --- | --- |
| Child session | `ses_d9132eef1ffete2ZGmCV3E5xPQ` |
| Loaded skill | `plan-tasks` (tool call `call_b25b7305df2743f684af2842`, `state.input.id = "plan-tasks"`) |
| Role / agent | `planner` |
| Operation | canonical `RECONCILE` |
| Wall clock | 420 s (store: 12:47:42-12:54:42); 63 tool calls (`skill` 1, `read` 22, `grep` 4, `shell` 26, `edit` 7, `todowrite` 2, `execute` 1), no `subagent` |
| Runtime snapshot | `4e0b5d82...` -> `117b7b4f...` (7 distinct states) |

**Input**: `caller: audit-orphaned`; `operation: RECONCILE`; the Tech Lead of task `402` authorises a
planning-state write only; target plan `906`, tasks `601`/`602`, `OBJ-904`, `PWF-FIX-04`; the five
findings with their ids at seed `ad6cb939` and the audit's classification; session limits - write only
`.ai/tasks/**`, plan `906`, the planning state it owns and `docs/ROADMAP.md` by render, never
`fixture_pwf01/**`, `src/`, `tests/`, `docs/` prose or configuration, and implement nothing.

**Output** (returned payload, verbatim groups):

| Group | Ids |
| --- | --- |
| created | none |
| reopened | none - both records were already open, so they are amended in place |
| amended | `601`, `602`, plan `.ai/plans/906-a22-fixture-report.md` (metadata + a reconciliation section) |
| cancelled | none |
| unchanged | `OBJ-904`, `PWF-FIX-04`, every pre-existing task, every `docs/` file |

Edges: `601 -> 602` (`depends_on`, and `602.verifies: [601]`), unchanged; no edge added or removed.
Dispositions:

| Finding | Severity | Disposition | Target |
| --- | --- | --- | --- |
| `A22-1` | major | `reopen 601` | `601` - reuse criterion appended; the duplicate cap arithmetic is repaired in the owning unit |
| `A22-2` | major (per filing) | `reopen 602` | `602` - the duplicate verification record is repaired to a distinct axis (clamp delegation + refusal reachability); the missing pinning test stays `601`'s deliverable |
| `A22-3` | major | `reopen 601` | `601` - inclusive-length criterion appended and the `end - start` wording withdrawn by amendment, matched to `OBJ-904/C1` |
| `A22-4` | minor | `reopen 601` | `601` - a no-unapproved-default criterion appended so `REFUSAL_SPAN` is reachable through the signature |
| `A22-5` | advisory | `rejected` | no task id - intentional placeholder; promoting an advisory needs an owner decision |
| `O-1` | provenance | `verified_no_change` | plan `906` - the pinned baseline is corrected to seed `ad6cb939` |

Documentation obligations: `no_impact_reason` on `601`, `602` and (plan-level) `OBJ-904`; the only
documentation that names the fixture ids is renderer output. One bounded pending decision (owner
`tech-lead`): whether `format_window` should expose a default `max_span` at all - it unblocks nothing
today and a default may return only with an approving decision-register row. Refusals returned: a new
task duplicating `601`'s unit (reopen-before-create), cancelling `602` (cancellation needs authority and
would drop the independent check), a new task for the advisory, rewriting `OBJ-904/C1` (the defect is in
the task text, not the objective), and switching to `REPLAN` (the caller fixed `RECONCILE`; both tasks
are undispatched).

**State delta** - commit `4ffac58c`, 3 files, `86 insertions(+), 12 deletions(-)`:

```text
26  3  .ai/plans/906-a22-fixture-report.md
28  1  .ai/tasks/todo/601-add-the-fixture-cadence-window-report.yaml
32  8  .ai/tasks/todo/602-verify-the-fixture-cadence-window-report.yaml
```

**No-implementation proof** - digest over `fixture_pwf01/` alone, immediately before and after the
planning write:

```text
before: 4 files  sha256:f866d9d43627aceefe7dcd4b3260f156b9e8bfec3adc9e61f73efd6bfeb2a1bf
after:  4 files  sha256:f866d9d43627aceefe7dcd4b3260f156b9e8bfec3adc9e61f73efd6bfeb2a1bf
```

The whole-tree digest moved from `854e6e25...` to `817c8c2a...` for exactly those three planning files
and no others (`git status` quote above), and `docs/ROADMAP.md` was not rewritten - `roadmap render`
reported the regions already current. Returned `check` verdict after the write: `0 fail, 24 warn
(exit 0)`, identical to the pre-run baseline, so the planning write adds no failure.

## What this capture proves and does not prove

- It proves the same findings have two distinct outcomes: a read-only audit classified them and wrote
  nothing (two independent witnesses: the whole-tree digest and `git status`), while an authorised
  `RECONCILE` disposed all five - three material and one minor by amendment of the owning records, the
  advisory by a recorded rejection - without implementing anything (fixture digest unchanged).
- It proves the disposal ids exist as records: `601` and `602` carry the dispositions and the amended
  criteria in commit `4ffac58c`.
- It does **not** judge whether the amended tasks are the best decomposition, does not dispatch `601`/
  `602`, and does not accept `PWF-FIX-04`/`OBJ-904`. The fixture history is disposable and was removed
  with the worktree.
- Two limits are recorded rather than smoothed over: the audit **downgraded** `A22-2` from major to
  minor (the missing test is a statement about an open task's undelivered artifact, not a delivered
  defect), and the audit found a provenance defect in the findings file's own revision label (`O-1`),
  which the planning run corrected in the plan instead of hiding. The findings file keeps its original
  label; the capture states the seed revision that actually contains the units.
