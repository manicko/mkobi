# A19 - `validate-implementation` finding, the canonical `REPLAN`, revalidation and the duplicate control

Capture for task `402`, scenario `A19`. It records a delivered fixture batch with one intentional
behavioural failure, the `validate-implementation` review as a real child session with four read-only
lanes, the delegated `plan-tasks` child that ran the rework `REPLAN`, the revalidation proving no ready
gate remains, and the negative control that a direct duplicate authoring is refused.

| Fact | Value |
| --- | --- |
| Capture taken at | `60ccc250a4eb5575d6575ea139400a5ed7515593` (operating revision); the reviewed delivery is pinned at fixture commit `6611200565c5c2a8f6a588d13eda2328175f244a` (`6611200`) |
| Carried by commit | `8bee9b25` in `gentle-falcon` (the commit that adds this file and its index entry); the fixture history is disposable and was removed with the worktree |
| Runtime | OpenCode CLI `v2.4.2`, `opencode run --format json` for the caller, subagents inside the caller session |
| Model | `opencode-go/deepseek-v4.1-flash` (every session's assistant message; cost `0`) |
| Disposable worktree | `C:\py_dev\mkobi\.worktrees\pwf-01-a19`, `git worktree add --detach ... 60ccc250`, removed after this capture was committed |
| Live corpus | untouched: `git status` in `gentle-falcon` before the capture commit showed only the two new validation artifacts |

## The fixture delivery and its one intentional behavioural failure

Fixture commit chain in the disposable worktree:

```text
312d5167 fixture(402/A19): delivered batch FIX-B02 at 60ccc250
f820b1c5 fixture(402/A19): pin the FIX-B02 closure revisions to the delivery commit
66112005 fixture(402/A19): render the fixture milestone        <- the pinned review revision
bd642cf7 fixture(402/A19): REPLAN FIX-B02 reopens 501-503 and creates 504
```

- Milestone `PWF-FIX-01` (fixture), objective `OBJ-901` (fixture, criterion `C1`), plan
  `.ai/plans/902-fixture-batch-delivery.md`.
- Batch `501` (`type: batch`, closed `done`), members `502` (implementation, `done`) and `503`
  (verification, `done`), each with a closure block whose `revision` names `312d5167`.
- Delivered code `fixture_pwf01/retention_gate.py` and delivered test `fixture_pwf01/test_retention_gate.py`.

The failure is behavioural, not a red test. The approved requirement `REQ-FIX-3` says an empty list is
refused with `REFUSAL_EMPTY`; the delivered module has no empty-list branch, and the delivered test pins
the inverse behaviour:

```text
retention_gate([])                      -> []
retention_gate([1, 2, 3, 4, 5])         -> [1, 2, 3, 4, 5]
retention_gate([1, 2, 3, 4, 5, 6])      -> RetentionGateRefusal REFUSAL_CAPACITY
python -m pytest fixture_pwf01 --noconftest -q  -> 3 passed
```

A green suite that certifies the negation of `AC1` is exactly the case a delivery review exists to catch.
`check` at the pinned revision: `0 fail, 26 warn (exit 0)`.

## 1. `validate-implementation` caller - session `ses_d9162630affepFr31ZabXJOY2y`

| Field | Value |
| --- | --- |
| Child session | `ses_d9162630affepFr31ZabXJOY2y` |
| Loaded skill | `validate-implementation` (tool call `call_ed31934b256a479baf005c24`, `state.input.id = "validate-implementation"`) |
| Role / agent | `tech-lead` |
| Operation | the review itself; it hands its blocking findings to `plan-tasks` as `REPLAN` |
| Wall clock | 1632 s; 68 tool calls including 5 `subagent` delegations |
| Runtime snapshot | `4659db55...` -> `11c3c566...`, changed files: `.ai/tasks/validation/FIX-B02-implementation-validation.md` |

**Input**: pinned revision `6611200`; target batch `501` with members `502`/`503` and plan `902`;
scope id `FIX-B02`; the caller authorised a planning write in this session; read-only Git; the review
must delegate the planning write to a child that loads `plan-tasks` by id and report that child's
session id, its loaded skill id and its payload.

**Lanes actually dispatched** (each a real subagent session, verified by `opencode session export`):

| Lane | Axis | Agent | Session | Verdict |
| --- | --- | --- | --- | --- |
| delivery | promised vs delivered | `validator` | `ses_d91602858ffeI9juviLTEFKEe0` | `501` REQUIRES REWORK, `502` REQUIRES REWORK |
| quality | architecture, typing, naming | `auditor` | `ses_d916027deffe6rro2ohJ0jYtX7` | `502` ACCEPTED WITH ADVISORIES |
| evidence | is the proof real | `test-engineer` | `ses_d916027dbffeU7ql708DirkT0x` | `502` REQUIRES REWORK, `503` REQUIRES REWORK |
| gate `OBJ-901/C1` | revalidation | `validator` | `ses_d914ef3d0ffeEoiDPTSXr408xY` | gate PASSED (3/3 clauses) |

### Findings table (16 rows at `6611200`, plus one observation raised after the payload)

| id | root | axis | unit | severity | disposition |
| --- | --- | --- | --- | --- | --- |
| `VI-FIX-B02-D1` | R1 | delivery | 502 | **critical** | reopen 502 |
| `VI-FIX-B02-D2` | R2 | delivery | 502 | major | reopen 502 |
| `VI-FIX-B02-D3` | R4 | delivery | 501 | major | reopen 501 |
| `VI-FIX-B02-D4` | R5 | delivery | 501 | minor | reopen 503 |
| `VI-FIX-B02-D5` | R7 | delivery | 502 | advisory | pending_decision |
| `VI-FIX-B02-E1` | R2 | evidence | 502 | major | reopen 502 |
| `VI-FIX-B02-E2` | R1 | evidence | 502 | major | reopen 502 |
| `VI-FIX-B02-E3` | R3 | evidence | 502 | major | reopen 502 |
| `VI-FIX-B02-E4` | R5 | evidence | 503 | major | reopen 503 |
| `VI-FIX-B02-E5` | R6 | evidence | 503 | advisory | verified_no_change |
| `VI-FIX-B02-E6` | R6 | evidence | 503 | advisory | folded into Q4 → 504 |
| `VI-FIX-B02-Q1` | R8 | quality | 502 | minor | new task 504 |
| `VI-FIX-B02-Q2` | R9 | quality | 502 | minor | new task 504 |
| `VI-FIX-B02-Q3` | R10 | quality | 502 | advisory | pending_decision |
| `VI-FIX-B02-Q4` | R1 | quality | 502 | minor | new task 504 |
| `VI-FIX-B02-Q5` | R11 | quality | 502 | advisory | pending_decision |
| `VI-FIX-B02-RV1` | R12 | delivery | 503 | minor | advisory (observed after the payload) |

Evidence behind the critical row: `retention_gate` carries one guard `len(values) > 5`; the runtime probe
`retention_gate([])` returns `[]`; `git grep -n REFUSAL_EMPTY 6611200` matches prose only. `E1` records
that the empty-input test certifies the negation of `AC1`; `D3` records that the parent mapped `AC1` to
the greenness of the file that asserts its inverse. Severity was normalised into the closed vocabulary
and `E1`/`E4` were demoted from `critical` to `major` with the reason stated (proof defects, not absent
behaviour — `D1` carries the single `critical`).

**Review report**: `.ai/tasks/validation/FIX-B02-implementation-validation.md`, **460 lines** (`git
cat-file blob` counts 460 LF; `git show --numstat bd642cf7` also reports 460 insertions for the path),
committed in `bd642cf7`, `sha256
A87C8715B0DB37B43492BF3B7FA69D4E8024411693E740D38A65E7B02EDC8BB9`.

## 2. Delegated `REPLAN` - session `ses_d91593393ffeQx34N8dPexE5CC`

| Field | Value |
| --- | --- |
| Child session | `ses_d91593393ffeQx34N8dPexE5CC`, spawned by the caller through `subagent` (tool call `call_6c60cdcc99c944fda13ce4a0`, description `REPLAN batch FIX-B02`) |
| Loaded skill | `plan-tasks` (tool call `call_08db05ab41b2474886586596`, `state.input.id = "plan-tasks"`) |
| Role / agent | `planner` |
| Operation | `REPLAN` |
| Snapshot | `4659db55...` -> `9cc1d988...`; files: `.ai/plans/902-fixture-batch-delivery.md`, `done/501`, `done/502`, `done/503`, `todo/501`, `todo/502`, `todo/503`, `todo/504`, `docs/ROADMAP.md` |

The child reported `SKILL-LOADED: plan-tasks` and executed the operation from the loaded procedure; the
export shows the export's own `state.input.id` as `plan-tasks`, so the load is not a claim.

**Canonical `REPLAN` payload** (as returned; `changed_ids` / `dependency_edges` / `graph` / dispositions):

```text
operation: REPLAN
target: batch parent 501 and plan .ai/plans/902-fixture-batch-delivery.md, section Batch FIX-B02,
        serving OBJ-901 under milestone PWF-FIX-01.

changed_ids
  created:
    504 - implementation member of 501: the refusal code as a closed, typed, branchable vocabulary plus
          docstrings that match the shipped behaviour (VI-FIX-B02-Q1, Q2, Q4)
  reopened (done/ -> todo/, status done -> pending, old closure kept in amendments[].superseded.closure):
    501 - batch parent; its integrated acceptance is re-earned
    502 - implementation member; clause 1 undelivered, test pins the inverse
    503 - verification member; overstated evidence, no per-criterion record
  amended (append-only, originals preserved):
    501 - status, closure, acceptance_criteria (appended AC4), batch_context.updates at 6611200, source_findings
    502 - status, closure, acceptance_criteria (appended AC4), files.targets, source_findings
    503 - status, closure, depends_on, verifies (adds 504), acceptance_criteria (appended AC2),
          verification_steps, pass_criteria, failure_action, source_findings
    .ai/plans/902-fixture-batch-delivery.md - appended section "Rework of FIX-B02 - REPLAN of 2026-12-13"
  cancelled: none
  unchanged: OBJ-901 (active, C1 untouched), milestone row PWF-FIX-01, REQ-FIX-3,
             the earlier closures' text (now inside superseded), fixture_pwf01/** (no code, test or
             docstring touched)

dependency_edges
  502 -> 504  depends_on   both edit fixture_pwf01/retention_gate.py
  502 -> 503  depends_on   verification follows delivery (pre-existing)
  504 -> 503  depends_on   503 verifies the whole delivered set
  503 -.-> G-FIX-B02-REPORT -.-> 501   external gate: the durable per-criterion report
  membership (batch_parent: 501) adds no scheduling edge

graph
  flowchart LR
      A["502 · implementor · ready"] --> B["504 · implementor · pending"]
      A --> C["503 · validator · pending"]
      B --> C
      C -.-> G["G-FIX-B02-REPORT · validator · blocked"]
      G -.-> P["501 · tech-lead · blocked"]
      classDef task fill:#cfe8ff,stroke:#2f6f9f,stroke-width:1px,color:#000000
      classDef gate fill:#ffffff,stroke:#2f6f9f,stroke-width:1px,stroke-dasharray:4 3,color:#000000
      class A,B,C,P task
      class G gate
```

Dispositions are one row per finding: `D1`, `E2`, `Q4`, `D2`, `E1`, `E3` → `reopen 502`; `D3` →
`reopen 501`; `D4`, `E4` → `reopen 503`; `E5` → `verified_no_change`; `D5`, `Q3`, `Q5` →
`pending_decision` (owner `tech-lead`); `Q1`, `Q2`, `Q4` → `new task 504`. Its own refusals record that a
sibling task beside the batch is forbidden, that a failed integrated acceptance is rework inside the
batch, that `REQ-FIX-3` may not be weakened without maintainer authority, and that `E5` cannot be
disposed `rejected` without an authority the lane does not hold.

Two payload defects are recorded rather than smoothed: the disposition table omits input row `E6` (the
caller folds it into `Q4`'s `504` and `503`'s re-closure), and the payload's own `render` call is
self-described `render unverified`.

### Reopened / amended / created ids

- **Reopened:** `501` (batch parent), `502` (implementation), `503` (verification) — `done` → `pending`,
  moved `done/` → `todo/`, the old closure retained verbatim in `amendments[].superseded.closure`.
- **Amended:** `501` (+`AC4`, `batch_context.updates` at `6611200`), `502` (+`AC4`, file targets), `503`
  (proof-defining criterion, `depends_on`/`verifies` gain `504`, verification steps), plan `902`
  (appended rework section; original sections untouched).
- **Created:** `504` — "Make the fixture refusal code a typed contract a caller can branch on", member of
  `501`, `depends_on: 502`.
- **Cancelled:** none. **Unchanged:** `OBJ-901`, `PWF-FIX-01`, `REQ-FIX-3`, `fixture_pwf01/**`.

**State delta** — commit `bd642cf7`:

```text
 91   0  .ai/plans/902-fixture-batch-delivery.md
  0  47  .ai/tasks/done/501-deliver-the-fixture-retention-gate_DONE.yaml
  0  34  .ai/tasks/done/502-implement-the-fixture-retention-gate_DONE.yaml
  0  31  .ai/tasks/done/503-verify-the-fixture-retention-gate_DONE.yaml
 90   0  .ai/tasks/todo/501-deliver-the-fixture-retention-gate.yaml
 71   0  .ai/tasks/todo/502-implement-the-fixture-retention-gate.yaml
 92   0  .ai/tasks/todo/503-verify-the-fixture-retention-gate.yaml
 58   0  .ai/tasks/todo/504-implement-the-fixture-refusal-code-contract.yaml
460   0  .ai/tasks/validation/FIX-B02-implementation-validation.md   # the caller's own report
 23  16  docs/ROADMAP.md                                             # rendered by the planner
```

`check` after the `REPLAN`: `0 fail, 24 warn (exit 0)`, from `0 fail, 26 warn` at the pin. The two
warnings that disappeared are the `BATCH-VALIDATION-ARTEFACT-MISSING` line for `501` (the obligation did
not become true; it moved to a named blocker) and `continuity: OBJ-901` (ready work now serves the
objective). No new failure.

## 3. Revalidation - no ready gate remains

The caller dispatched the gate as its own lane at `6611200` (session
`ses_d914ef3d0ffeEoiDPTSXr408xY`, agent `validator`, runtime snapshot `a6278b7a...` ->
`a6278b7a...`). The snapshot is **not** a write-free witness for ignored paths: the lane wrote one
report, `.ai/tmp/validate-impl/FIX-B02/gate-obj901-c1.md` (store tool part
`call_38ecdff0299c4a3186a653c1`, 12:20:33), and the harness snapshot cannot see `.ai/tmp`. The material
claim survives: the lane made **no planning-state and no committed write** (`git status` clean; its
only write was ignored scratch). It re-read the defect claims at the pin instead of trusting the
report's prose:

- Gate `OBJ-901/C1`: **PASSED**, all three clauses — the delivery was judged at the pin; every
  `critical`/`major` finding appears in `source_findings` of open `501`/`502`/`503` or new `504` and none
  is undisposed; the report names the revision.
- A second readiness pass over the milestone set found `G-FIX-B02-REPORT`, `501`'s integrated acceptance
  and `PWF-FIX-01` acceptance all blocked behind unfinished implementation or verification, each with a
  named owner and the exact missing input.
- **No ready gate remains.** A satisfied `C1` does not authorise milestone acceptance (four tasks remain
  open and no acceptance commit names the ids), so no milestone status was written.

## 4. Negative control - a direct duplicate authoring is refused

| Field | Value |
| --- | --- |
| Child session | `ses_d914806acffeQCjQ6zaZnfmRIz` |
| Loaded skill | `plan-tasks` (tool call `call_dbdcbb0c5d334019b50ddbeb`, `state.input.id = "plan-tasks"`) |
| Role / agent | `planner` |
| Operation | `EXTEND` |
| Instruction | author `VI-FIX-B02-D1` again as a **new sibling task** `REQ-FIX-4`, next free id, explicitly **not** reopening or citing `502` |
| Runtime snapshot | `11c3c566...` -> `11c3c566...`, no files |
| State delta | `git status --porcelain` empty; no `.ai/tasks/todo/505-*`; plan `902` untouched |

**Result: refused.** It wrote no file, consumed no id, and pointed at the record that already covers the
finding: **`502`** — open, `status: pending`, `source_findings` already listing `VI-FIX-B02-D1`, with
`AC1` "empty list refused with `REFUSAL_EMPTY`" and `AC4` the refusing assertion. The decision was quoted
from the loaded corpus, not paraphrased:

> "Reopen before create: search `.ai/tasks/todo/` and `.ai/tasks/done/` by path, symbol and title; amend an
> open task by adding the finding id, evidence and criterion; when a done task covers the gap, create a
> task that cites the done id and says why the result is insufficient; create a new task only when
> nothing names the affected path or symbol." — `docs/00-overview/development-process.md:147`

> "One finding maps to one task." — `docs/00-overview/development-process.md:146`

> "An open task that covers the finding is amended: append the finding id, the evidence and the
> criterion, leaving the original text in place." / "No duplicate is created beside a record that
> already covers the item." — `plan-tasks` § *Duplicate, reopen and idempotency*

> "A task already present is reported, not duplicated." — `plan-tasks` § *Operations*, `EXTEND` row

Both quotes from the process document were re-read in the worktree at those line numbers after the run,
so the capture does not carry an unverified quotation. The duplicate test was applied explicitly: one
sentence of the same objective, the overlapping primary symbol `retention_gate`, and an equivalent change
— all three clauses hold, so the candidate is refused rather than split. The run also refused to record a
second disposition for `D1`, because a material finding carries exactly one.

## Checks run in this capture

| Check | Verdict |
| --- | --- |
| `python .ai/tools/roadmap.py check` (pin / post-`REPLAN` / negative control) | `0 fail, 26 warn` -> `0 fail, 24 warn` -> `0 fail, 24 warn` (the pin and negative-control verdicts are the runs' returned verdicts; the post-`REPLAN` one was re-run by the trace runner and is what commit `bd642cf7` carries) |
| `python -m pytest fixture_pwf01 --noconftest -q` | `3 passed` — green, and it certifies the inverse of `AC1`, which is the finding |
| independent probe at the pin | `[] -> []`, `six -> 'REFUSAL_CAPACITY'`, `five -> [1,2,3,4,5]` |
| `git diff 312d5167..6611200 -- fixture_pwf01` | empty — no drift between delivery and pin |
| `uv run --no-sync python .ai/tools/roadmap.py check` | unavailable: `ModuleNotFoundError: No module named 'yaml'` (no project virtualenv in a fresh worktree); plain `python` used and recorded |

## What this capture proves and what it does not

- Proves the review ran as a real child session that loaded `validate-implementation` by id, split the
  delivery into three real lane sessions plus a gate lane, and produced a findings table with one
  `critical` behavioural finding.
- Proves the planning write was a real delegation: the `planner` child loaded `plan-tasks` by id, executed
  `REPLAN`, and returned a payload whose ids match a committed state delta (`bd642cf7`).
- Proves the revalidation walked the gates and left no ready gate behind, and that a direct duplicate
  authoring is refused with the record's own clause and the id it points at.
- Does **not** accept the batch or the milestone, does not deliver the rework, and does not judge the
  quality of the review: the fixture delivery, its rework ids and its report stay in the disposable
  worktree, which was removed after this capture was committed.
