# Theiss batch 4 — verification and test isolation (096, 101–104)

Execution carrier for the five tasks triaged by [audit-batch4-096-104](../tmp/audit-batch4-096-104.md),
against the Codex review [44-theiss-batch-3-acceptance](codex/44-theiss-batch-3-acceptance.md), the
prior execution record [42-theiss-batch-3-quality-gates-028-096](42-theiss-batch-3-quality-gates-028-096.md)
§8–§9, and the [test improvement execution](43-test-improvement-execution.md) ledger.

Carrier/scheduling only. The YAMLs in `.ai/tasks/todo/` remain the contract of record for each
task's own acceptance criteria. This plan sequences them, encodes the Tech Lead's rulings on stale
premises, states the environment enablers, and records what a Validator must re-derive. **No task
here closes a release gate.** 096 is **release-adjacent evidence** for milestone `DV2-5`; producing
its evidence is not release approval (`096 pass_criteria`: "Production release approval remains a
separate milestone").

Recorded revision: `21be1b8c44ae939158f65f64f59807fc5eb17230` (repo clean,
`git status --porcelain` = 0). Premises below were re-confirmed read-only this session against that
revision; where a premise was **re-derived from the audit**, it is marked `[audit]` and the audit's
file:line is carried forward verbatim.

---

## 1. Session scope decision

The audit found **two stale premises** and **two pending premises that hold**:

| Task | Audit verdict | Ruling encoded here |
|---|---|---|
| **101** | Already implemented by `f4a44139`; task `status: in_progress` is stale. | **Bookkeeping, not implementation.** Promote to `done/` after one confirmation run. **No re-implementation.** |
| **096** | Registry premise confirmed; the *YAML wording* is un-re-scoped and its `blocked_reason` asserts a runtime switch the registry cannot provide. | **Dispatchable** via the two-image deploy switch already present in `verification_steps`. Record an **attributed addendum** that supersedes `blocked_reason` without deleting it. |
| **102** | Real-broker enqueue lane is not isolation-qualified; no xdist today. | **Pending; premise holds.** Implement F-3. |
| **103** | No target, no test file; additive tooling only. | **Pending; premise holds.** Implement F-4. |
| **104** | Seven tests re-run the whole rehearsal; fixture is function-scoped. | **Pending; premise holds.** Implement F-5. |

### 1.1 — 101 is bookkeeping, not implementation

Commit `f4a44139` ("test: harden batch repository and browser stage fixtures", 2026-11-12 14:17)
delivered **all three** acceptance-criterion groups of task 101:

- **Independent handoff fixture.** The module-global `_STAGED` producer/consumer coupling was
  removed; a self-owning, module-scoped `staged_browser` fixture builds its own targets through the
  public routes — `tests/dashboard_packages/test_theiss_v2_browser_stage.py:433` (fixture), consumed
  at `:495, 565, 588, 632, 657, 916, 947, 1023`. `grep` finds **no `_STAGED`** and **no
  `pytest.skip("the handoff is produced…")`** in the current module; the only `pytest.skip` is the
  docker-CLI guard at `:558`. The audit's in-container reproduction now yields **`1 passed in 7.54s`**
  (predicted `SKIPPED`), and the five handoff consumers run standalone as **`5 passed`** — `[audit]`
  §0/§1.
- **Real `project_networks` call with a stubbed subprocess.**
  `test_network_absence_never_reports_the_repository_stacks` calls
  `stage.project_networks(project, executable="docker")` with the subprocess boundary stubbed
  (`monkeypatch.setattr(stage.subprocess, "run", …)`, and a similar-prefix neighbour at
  `:680/:683`), asserting the real filter at `:708` — `[audit]` §1; confirmed at
  `tests/dashboard_packages/test_theiss_v2_browser_stage.py:680-708`.
- **Real lock-contention proof replacing `asyncio.sleep(0.03)`.**
  `_blocked_contender` observes `select(func.pg_blocking_pids(contender_pid))` on a third connection
  under `asyncio.timeout(5)` and cleans up — `tests/dashboard_packages/test_batch_repository.py:46,
  67`; `_wait_for_database_deadline` polls the DB clock — `:83`. No `sleep(0.03)` remains. The
  fixture-owned `batch_case` deletes only its own admission rows.

**Ruling.** The premise "six consumers skip when selected alone; the network test copies the
predicate; sleep-based contention" is **false today** — the work is already in the tree. Task 101 is
a **stale bookkeeping item**: promote it to `done/` with the `f4a44139` evidence, **after one
confirmation run**, and **do not re-implement**.

> **Revert-unit note (from plan 42 §9).** `f4a44139` also removed `_admin_token` from the hardened
> stage module while `test_theiss_v2_browser_targets.py` still imported it, breaking collection of
> `tests/dashboard_packages`; repaired in `fe2b9c39` (targets adapted to the `stage_actor` contract,
> 093 teardown and assertions preserved). **`f4a44139` + `fe2b9c39` are a single revert unit** — any
> rollback of the 101 change set reverts both, never one alone.

### 1.2 — 096 is dispatchable (attributed addendum supersedes the stale `blocked_reason`)

096's `verification_steps` **already specify the two-image deploy switch** (`096-…yaml:44-46`):

- *"Build two disposable image variants from the same application revision … Package the committed
  frozen V1 resource in one and the distributed V2 resource in the other **at the existing registry
  anchor** …"*
- *"Recreate only the API and worker with the next pinned image variant, retaining the database and
  owned volumes."*

The **stale element is the `blocked_reason` block** (`:8-39`), which asserts the task "presumes a
runtime package-registry switch" and that no such switch exists. That reasoning is **correct about a
runtime switch** — `src/mkobi/dashboard_packages/registry.py:30-32` hard-rejects every key but the
fixed literal `"theiss"` and anchors the package at `files("mkobi.dashboard_packages.theiss")`;
there is no runtime V1/V2 selection seam — **but it misreads the verification step.** "At the
existing registry anchor" means *the packaged resource that the image's own registry resolves*, not
*a runtime key switch*. The fixed `"theiss"` key and the image overlay are precisely what make the
two-image route faithful: each image ships different **resource bytes behind the same fixed key**.

**Ruling (user has directed implementation).** Record an **attributed addendum that supersedes
`blocked_reason` without deleting it** — the blocker text stays as historical record, and a new
attributed note states:

1. The verification step is satisfied by a **two-image deploy switch**, not a runtime switch.
2. The fixed `"theiss"` key (`registry.py:30-32`) and the **image resource overlay** are what make
   the two-image route faithful; the audit confirms the route is feasible **without any repo
   `src/mkobi/**` change** (`[audit]` §1, "no `src/mkobi/**` change in the repo").
3. The stale `blocked_reason` is **superseded**, not withdrawn; the preserved
   `verification_steps`/`pass_criteria`/`failure_action` (`:37-39`, `:43-51`) stand unchanged.

The addendum must be attributed (author = Tech Lead, date, supersedes = the D-8 `blocked_reason`).
The status flips from `blocked` to `pending` (dispatchable). **Only user/Codex may change a task
contract** (plan 42 §1.3); the addendum is that change, made under the user's explicit direction.
096 stays behind `depends_on: ['088']` (088 is `done`) and does not gate on any other 4 batch task.

### 1.3 — 102, 103, 104 are pending and their premises hold

- **102** — `tests/test_task_queue.py:54-79` enqueues onto the shared `DEFAULT_QUEUE_NAME`
  (`src/mkobi/core/task_queue.py:41`) on a **real** Redis (`_test_redis_connection` at `:21-27`) and
  drains with `while connection.llen(queue.key) > original_len: connection.rpop(queue.key)`. `rpop`
  removes the **most recently pushed** job — possibly another run's. No xdist today (no `-n` in
  `Makefile.ps1`); the realistic collision is **two concurrent pytest processes** sharing `test-redis`
  (:6381). `test_rq_worker.py` and `test_data_worker.py` mock/duplicate Redis and are **not**
  affected — only `TestQueueReceivesJob`. DB/staging ownership is already per-run
  (`tests/conftest.py:34-70,231-349`).
- **103** — `tests/test_makefile_test_shadow.py` **does not exist** (`Test-Path` → `False`) and
  `Makefile.ps1` has no `shadow`/`test-shadow` target (`grep`). Additive only: a new target + a new
  contract test + a doc line.
- **104** — `rehearsed` is **function-scoped** (`test_theiss_v2_managed_batch_rehearsal.py:145`) and
  **seven** tests consume it (`:263, 311, 342, 379, 417, 446, 467`), paying the full setup journey
  per case (`[audit]` §0; `02-performance.md:42` PERF-004, ~229.10s). The two
  **mutation/reconciliation** cases are `test_the_rehearsal_retires_its_own_batches` (`:263`) and
  `test_a_later_reconciler_tick_is_not_slowed_by_the_rehearsal` (`:311`); the **five read-only**
  cases are `:342, :379, :417, :446, :467`.

---

## 2. Execution order

Strict serial (repo rule: one implementor at a time, ≤2 subagents, no background agents —
`.kilo/rules/commands.md`).

```
101 (bookkeeping → done)  ─▶ 102  ─▶  103  ─▶  104  ─▶  096
                                   (099 done)          (088 done)
```

| Edge | Reason |
|---|---|
| **101 → 102** | 102's `blocked_by`/`depends_on` is `['101']`. 101 must be **bookkept** `done` before its dependents open. There is **no hard code dependency** (the `test_task_queue.py` lane is independent of the 101 files), but the declared edge and the isolation-first sequencing both require 101 to close first. |
| **102 → 103** | 103's target emits a plan and, when executing a known selection, runs **reviewed existing commands**. One of those reviewed selections is the real-broker lane 102 qualifies; sequencing 102 first means the shadow's reviewed command set is stable and the host/container routing (F-4) is written against a settled test layout. 103 declares `depends_on: ['099']` (done); the 102 order is planner sequencing, not a YAML edge. |
| **103 → 104** | 104's evidence contract (matched baseline/candidate **timings**, outcome + **selection parity** before promotion) is exactly the paired-outcome measurement 103's record must state is "not yet evidenced" (`103 AC5`). Landing the shadow first gives 104 a reviewed, reproducible way to express baseline vs candidate selections. 104 declares `depends_on: ['100','101']`; 100 and 101 are the YAML edges, 103 is planner sequencing. |
| **104 → 096** | **096 last — heaviest, Docker-isolating.** 096 needs **two app-image builds** plus a **disposable Compose project** keeping named volumes across an app/worker image swap. It must **not overlap any other Docker work** in this batch (`42 §5`; audit §4). 102 needs the test stack only, 103 is mostly host-native, 104 is test-stack only — all three must be **fully settled and torn down** before 096 opens its disposable project, so 096's evidence is attributable to a quiet Docker host. |

**Docker serialisation note.** 104 and 096 both touch the reusable rehearsal discipline but in
different stacks: 104 edits the in-suite `test_theiss_v2_managed_batch_rehearsal.py` (test stack), 096
opens a disposable project (`mkobi-088-*` prefix). They must not run concurrently — 104 fully lands
first.

No parallelism is admissible in this batch: one implementor at a time, and 096 is the only task that
opens a disposable Compose project.

---

## 3. Per-task specifications

Constraints applying to **every** task (not repeated per task): harness/doc/test only — **never edit
production `src/mkobi/**`** except where the task's own files list permits; English only
(`AGENTS.md` #1); no `print()` (#12), except container-executed script *strings*; follow existing
patterns; write new evidence only under `.ai/tmp/**`; run POSIX/Docker-backed, libmagic-reaching
modules through `.\Makefile.ps1 test-select …`. Each task's **agent-notes slot is empty and lives in
the task YAML**.

### 3.1 — 101 Make browser handoff and batch race tests independent (**bookkeeping**)

- **Goal (one line):** Promote the already-landed `f4a44139` change set to `done/` with evidence,
  after one confirmation run — **re-implementing nothing**.
- **Verified premise (audit file:line evidence):** all three AC groups delivered by `f4a44139`
  (§1.1). Isolated run `1 passed in 7.54s` (no skip); five handoff consumers standalone `5 passed`;
  module `43 passed / 1 docker-cli skip`.
- **Exact files/symbols to touch (NO line numbers):**
  - **Task bookkeeping only:** move `.ai/tasks/todo/101-isolate-handoff-and-batch-tests.yaml` to
    `.ai/tasks/done/` with the `_DONE` suffix convention, set `status: done`, and record the
    evidence (commit `f4a44139`, the confirmation command, the pass counts) in the task's
    agent-notes slot.
  - **Reviewed, not edited:** `tests/dashboard_packages/test_theiss_v2_browser_stage.py`
    (`staged_browser` fixture; `test_network_absence_never_reports_the_repository_stacks`) and
    `tests/dashboard_packages/test_batch_repository.py` (`_blocked_contender`,
    `_wait_for_database_deadline`, `batch_case`). Confirm they exist and pass; change no source.
- **Constraints:** Bookkeeping only. **Do not re-implement.** Do not touch the two source modules
  beyond reading them for the confirmation run. Keep `f4a44139`+`fe2b9c39` understood as a single
  revert unit.
- **Confirmation command (exactly one, through the container):**
  ```
  .\Makefile.ps1 test-select tests/dashboard_packages/test_theiss_v2_browser_stage.py tests/dashboard_packages/test_batch_repository.py -rs -q
  ```
  Expect `~43 passed / 1 skipped` with the single skip identified **by ID** via `-rs` (the docker-CLI
  guard). **Non-trivial:** the confirmation must be run in-container — the browser/rollback modules'
  import graph reaches `services/file_processing.py`, so the Windows host cannot import it
  (`ImportError: failed to find libmagic`).
- **Acceptance evidence to return:** the confirmation command + observed `passed/skipped` with the
  skip ID; the `f4a44139` commit reference; the promotion (todo → done) with the evidence line; the
  statement that no source was edited.
- **Status:** `done` (`91e7b03f`) — promoted after the confirmation run; the work landed in `f4a44139`, repaired in `fe2b9c39` (single revert unit).
- **Agent notes:** Isolated case 1 passed (no skip); both modules 43 passed / 1 docker-CLI skip in both orderings. AC→symbol map recorded. No re-implementation. — [101]
- **Agent notes:** _(empty — filled by the implementor)_

### 3.2 — 102 Qualify backend worker resource ownership

- **Goal (one line):** Give the real-broker enqueue lane **per-run/worker queue ownership** so a
  concurrent process cannot settle another run's job.
- **Verified premise (audit file:line evidence):** `tests/test_task_queue.py:54-79`
  (`TestQueueReceivesJob::test_enqueue_job_delivers_to_queue`) enqueues on the shared
  `DEFAULT_QUEUE_NAME` (`src/mkobi/core/task_queue.py:41`) on a **real** Redis
  (`_test_redis_connection` `:21-27`) and drains newest-first via `rpop`. No xdist today (no `-n` in
  `Makefile.ps1`). `test_rq_worker.py`/`test_data_worker.py` do **not** touch a real broker. DB and
  staging ownership are already per-run (`tests/conftest.py:34-70,231-349`).
- **Exact files/symbols to touch (NO line numbers):**
  - `tests/test_task_queue.py` — `TestQueueReceivesJob::test_enqueue_job_delivers_to_queue` and its
    `coherent_config`/`_test_redis_connection` seams: introduce **either** a tokenised queue name
    (e.g. `rq:queue:test_<run token>` derived from the run token, alongside the per-worker component
    when present) **or** an explicit **serial lane** with a **test-ID ledger**. The chosen option must
    be recorded in agent-notes with its rationale.
  - `tests/conftest.py` — **only if** the token must be exposed to the test (extend the existing
    per-run token/`worker_id` mechanism; do not add a new isolation framework).
  - `docs/06-backend/testing.md` — record the qualified lane (the file already documents per-run
    DB/staging, so the queue lane belongs in the same section).
  - **Do not touch** `src/mkobi/core/task_queue.py` (production queue name) unless a change is
    unavoidable and justified; the test must adapt to the seam, not production.
- **Constraints:** F-3 from the audit. The lane must be **per-run/worker** (tokenised name) **or**
  explicitly serial with a test-ID ledger — not both left ambiguous. Preserve the existing
  DB/staging per-run isolation unchanged. Keep the actual enqueue/drain assertions intact.
- **Required meaningful tests (and why each is non-trivial):**
  1. **Neighbour job survives a killed worker.** Under two overlapping processes (or two queue
     names), kill/abort the contender's worker and assert a neighbour run's job is still present and
     settles correctly. **Non-trivial:** proves ownership is scoped to *this* run, not the broker —
     the exact `rpop`-steals-newest defect.
  2. **Two concurrent processes cannot settle each other's jobs.** Run the lane from two processes
     sharing `test-redis` and assert neither drains the other's job. **Non-trivial:** the collision
     only appears under real concurrency; a single-process pass proves nothing.
  3. **DB/staging per-run isolation unchanged.** Re-assert the existing per-run DB/staging contract
     (`bidb_test_<token>`, staging root sweep) still holds. **Non-trivial:** guards against the queue
     fix silently weakening the established isolation.
- **Acceptance evidence to return:** the chosen mechanism with rationale; the neighbour-survival
  result after a killed worker; the two-concurrent-process non-settlement result; the DB/staging
  isolation re-assertion; the doc update; confirmation `src/mkobi/core/task_queue.py` is unchanged (or
  justified).
- **Status:** `done` (`c401142a`).
- **Agent notes:** `TEST_RUN_QUEUE_NAME = mkobi_test_<token>` seeded from the existing run token; the real-broker lane drains only its own job ids via `LREM` (never `rpop` by length). Three ownership tests: neighbour survival (control: reinstating the old drain fails it), interleaved tokens, killed consumer. `test_task_queue.py` 8 → 11 passed. — [102]
- **Agent notes:** _(empty — filled by the implementor)_

### 3.3 — 103 Implement the local changed-path shadow runner

- **Goal (one line):** Add a **local, advisory** changed-path selection runner that emits a complete
  **plan** and routes each selection to the correct runner, honoring the host/container split.
- **Verified premise (audit file:line evidence):** `tests/test_makefile_test_shadow.py` does not
  exist (`Test-Path` → `False`); `Makefile.ps1` exposes `test-fast` (`Invoke-TestFast`), `test-select`
  (`Invoke-TestSelect`), `test`, `test-all`, `test-fresh` — **no** `shadow` target. `099` (done) built
  these. `tests/conftest.py` already isolates per-run DB/staging. **libmagic host limitation:** any
  selection whose import graph reaches `src/mkobi/services/file_processing.py` cannot collect on the
  Windows host (`.kilo/rules/commands.md`).
- **Exact files/symbols to touch (NO line numbers):**
  - `Makefile.ps1` — a new advisory target (e.g. `test-shadow` / `Invoke-TestShadow`), additive to
    the existing test targets; it must **not** change the default suite scope or the complete gate
    (`test` / `test-all` stay separate).
  - `tests/test_makefile_test_shadow.py` — **new** contract test pinning the plan output (candidate,
    merge base, changed paths, selection, escalation reasons, complete commands), rename handling,
    and the non-success `full-required` result.
  - `.ai/context/commands.md` — one entry for the new target (mirror of the SSOT
    `.kilo/rules/commands.md`; update the SSOT too if adding an entry there is warranted).
- **Constraints (F-4):** The plan must **compute merge base + changed paths**, **map** them to a
  **reviewed selection**, and **emit a plan** containing candidate, base, changed paths, selection,
  escalation reasons, and **complete commands**. It must **consider both rename paths** (old and new
  path each mapped). It must return a **non-success "full-required"** result for an **unresolved
  scope** (unknown path, missing base, cross-cutting) when executing — never silently pass an empty
  selection. **Host/container split:** any selection whose import graph reaches
  `file_processing.py` must be routed to the **container runner** (`test-select`); the plan must
  **say which runner each selection uses**. **Advisory only** — the complete gate stays separate. The
  record must state **hosted adoption / paired outcomes are not yet evidenced** (`103 AC5`).
- **Required meaningful tests (and why each is non-trivial):**
  1. **Plan output pins all fields** (candidate, merge base, changed paths, selection, escalation
     reasons, complete commands). **Non-trivial:** the plan is the contract; a free-form output
     cannot be reviewed.
  2. **Both rename paths considered.** A rename yields both the old and the new path in the plan's
     changed-path set with the correct selection. **Non-trivial:** a naive `--name-only` diff drops
     one side of a rename and mis-selects.
  3. **Unknown path / missing base / cross-cutting → non-success `full-required`.** **Non-trivial:**
     the strongest requirement — an advisory runner that silently succeeds on an unresolved scope
     would erode trust exactly as F-4 warns.
  4. **Known scoped selections execute reviewed commands and propagate failures.** **Non-trivial:**
     proves the runner does not swallow a selection's non-zero exit.
  5. **Runner routing is named per selection (host vs container).** **Non-trivial:** proves the
     libmagic split is honored, not assumed.
- **Acceptance evidence to return:** the target + contract test; the plan-output evidence for a
  divergent base, known path, unknown path, add, delete, rename (both paths) and missing base; the
  `full-required` non-success result; the per-selection runner labels (host/container); the doc
  entry; the advisory-only / hosted-adoption-not-evidenced statement.
- **Status:** `done` (`8b149cc1`).
- **Agent notes:** `.\Makefile.ps1 test-shadow` with `--plan/--base/--candidate/--paths`; exit 0 scoped, 2 full-required. Reviewed map with explicit runners; no `tests/test_*.py` glob, so an unreviewed path is `unknown`. 10 contract tests: plan shape, rename both-sides, unknown path, missing base, cross-cutting escalation, container routing, empty selection. Host/container routing honours the libmagic split. Advisory: the plan states hosted adoption is not yet evidenced. — [103]

- **Goal (one line):** Give the **five read-only** rehearsal cases a module-scoped,
  snapshot-detached observation while the **two mutation/reconciliation** cases stay independently
  provisioned — and measure it against a matched baseline before promotion.
- **Verified premise (audit file:line evidence):** `rehearsed` is function-scoped
  (`test_theiss_v2_managed_batch_rehearsal.py:145`); seven tests consume it (`:263, 311, 342, 379,
  417, 446, 467`); setup phases billed ~229.10s (`02-performance.md:42` PERF-004). Read-only
  inspectors: `test_two_distinct_members_publish`, `test_cancel_leaves_the_published_generation_intact`,
  `test_load_applies_only_its_observed_tuple_and_reconciles`,
  `test_clear_bumps_the_reset_epoch_and_refuses_a_stale_generation`,
  `test_the_handoff_names_the_public_commands_for_the_dashboard`. Mutation cases:
  `test_the_rehearsal_retires_its_own_batches`,
  `test_a_later_reconciler_tick_is_not_slowed_by_the_rehearsal`.
- **Exact files/symbols to touch (NO line numbers):**
  - `tests/dashboard_packages/test_theiss_v2_managed_batch_rehearsal.py` — the `rehearsed` fixture
    and the five read-only consumers: add a **module-scoped, snapshot-detached** read-only
    observation fixture (F-5) that the five read-only cases consume, while the two mutation cases
    keep the **function-scoped** independent provisioning. Any new fixture must dispose its engine
    and clear session state exactly as the current `rehearsed` fixture does.
  - **Do not touch** the rehearsal engine (`theiss_v2_managed_batch_rehearsal.py`) or its stage
    module except where a snapshot-detach seam is required and justified.
- **Constraints (F-5):** **Only the five read-only cases** may share the observation; the **two
  mutation/reconciliation cases stay independently provisioned**. The shared observation must be
  **snapshot-detached per case** — each case reads its own detached copy, never a live mutable
  handle. **Do not serialise the whole module** as a shortcut. Cleanup must work **after setup and
  assertion failures** and affect **only owned resources**. Promotion requires **matched
  baseline/candidate timings** plus **outcome and selection parity** (`104 AC4`) — no promotion on
  timing alone.
- **Required meaningful tests (and why each is non-trivial):**
  1. **Per-case isolation preserved.** Each read-only case asserts against its own detached snapshot
     and a mutation in one case cannot affect another. **Non-trivial:** proves the sharing did not
     introduce the cross-case coupling the audit names as the risk.
  2. **Standalone execution.** Each read-only case still runs **by itself** and passes. **Non-trivial:**
     the whole point of Phase 2A/3C is per-case selectability; a shared fixture must not create an
     order dependency.
  3. **Cleanup after failure.** Force a setup and an assertion failure and assert cleanup runs and
     affects only owned resources. **Non-trivial:** shared module-scoped fixtures are exactly where a
     failure leaks rows into later modules.
  4. **Baseline vs candidate timings + parity.** Record matched baseline (current function-scoped)
     and candidate (module-scoped) timings **and** outcome/selection parity. **Non-trivial:** the
     measurement is the promotion gate (`104 AC4`); timing without parity is not evidence.
- **Acceptance evidence to return:** the candidate fixture; per-case isolation result; standalone
  per-case passes; cleanup-after-failure result; matched baseline/candidate timings with outcome and
  selection parity; the explicit statement that the two mutation cases remain independently
  provisioned.
- **Status:** `done` (`9afa8a1e`).
- **Agent notes:** Read-only lane uses a function-scoped `provisioned` with a per-module cache (one real rehearsal) and hands each of the five cases its own clone; detachment is `dataclasses.replace` + per-chart row maps (not `deepcopy`, which shares equal ints, and not `asdict`, which flattens UUIDs), and `assert_no_shared_containers` refuses aliasing. The two mutation cases stay function-scoped. Module 7 passed / 124.15 s → 11 passed / 96.19 s; read-only setup 17.1 s → 0.27 s; selection and outcome parity preserved; no timing threshold encoded. — [104]
- **Agent notes:** _(empty — filled by the implementor)_

### 3.5 — 096 Rehearse same-dashboard rollback through the deployed HTTP path

- **Goal (one line):** Prove the **same binding advances revision 1 → 2 → 3** through the live
  `preview`/`apply` HTTP endpoints across a **two-image deploy switch**, with data preservation and
  stale-generation refusals after both transitions.
- **Verified premise (audit file:line evidence):**
  - Registry constraint confirmed — `registry.py:30-32`; no runtime V1/V2 seam. `[audit]` §1.
  - The **only** live route is the two-image switch; the in-process reverse is monkeypatch-only
    (`theiss_v2_package_rollback.py` `preview`/`_apply` monkeypatch `DashboardPackageService._load_definition`;
    `LIVE_REVERSE_REQUIREMENT` at `:1334-1340`). `[audit]` §1.
  - The disposable project retains named volumes `postgres_data` + `app_data`
    (`theiss_v2_package_rollback_stage.py` volumes at `:116, 152, 172, 191`) and mounts host `src/`
    at **`/opt/mkobi-src:ro`** (`:107`), **never over `/app/src`** — so the **image's own**
    `/app/src/mkobi/dashboard_packages/theiss` resource is served. `[audit]` §1.
  - Preview/apply routes: `POST /api/v1/dashboards/packages/theiss/preview` and `/apply`
    (`src/mkobi/api/routes/dashboard_packages.py`); body `{"dashboard_id": "…"}`,
    `Authorization: Bearer`. No monkeypatch needed on the two-image route. `[audit]` §1.
  - Reverse is ack-free: `dashboard_package_service.py` sets `requires_acknowledgement` only when the
    **data-contract fingerprint** changes; V1/V2 share the data contract (only presentation/layout +
    the `entity_scope_v2` capability differ), so the reverse needs no ack. Rollback rehearsal green
    **14/14**. `[audit]` §1.
- **Exact files/symbols to touch (NO line numbers):**
  - **No repo `src/mkobi/**` change.** The variant resource is an **image-build overlay** in a
    disposable workspace: package the committed frozen V1 resource in one image variant and the
    distributed V2 resource in the other, **at the existing registry anchor** (the image's own
    `mkobi/dashboard_packages/theiss`). Reuse the 088 disposable-project pattern
    (`theiss_v2_package_rollback_stage.py`; `PROJECT_PREFIX = "mkobi-088-"`,
    `DEFAULT_PROJECT = "mkobi-088-candidate"`).
  - Existing rollout pieces to **reuse, not rewrite**: the stage module's Compose rendering (host
    `src/` at `/opt/mkobi-src:ro`), the retained named volumes, and the public routes.
    **_Reconcile the existing task YAML file list before dispatch_ — as written, 096's `verification_steps` imply an image overlay/disposable workspace, so any helper the implementor adds
    must land under `.ai/tmp/**` or the disposable workspace, never under `src/mkobi/**`.**
- **Constraints:**
  - **Image-overlay mechanism:** the variant resource sits at the real registry anchor (the image's
    packaged `theiss` tree); host `src/` is mounted at **`/opt/mkobi-src`**, **never over `/app/src`**.
    Both variants are built from the **same application revision** and runtime deps; record immutable
    image identities and verify the complete resource fingerprints (frozen V1 `manifest.json` version
    `1.0.0`, no `entity_scope_v2`; packaged V2 version `2.0.0` with `entity_scope_v2`).
  - **Retained named volumes** (`postgres_data`, `app_data`); provision one V1 dashboard and publish
    synthetic data through the API and worker.
  - **Worker settle before each swap** — settle active worker work before recreating the API and
    worker with the next pinned image variant, **retaining the database and owned volumes**.
  - **HTTP preview/apply sequence** on the **same dashboard** after each switch; exercise **V1 → V2 →
    V1** and **recheck stale-generation refusals after both transitions**.
  - **Cleanup:** tear the disposable project down (`down -v --remove-orphans`) and prove the network
    is absent; never touch foreign projects.
- **Required meaningful tests (and why each is non-trivial):** this is a `type: verification` task —
  it runs the live sequence, not a unit test:
  1. **Two-image deploy switch** with recorded immutable image identities and verified resource
     fingerprints. **Non-trivial:** only a real overlay proves the registry resolves the intended
     resource behind the fixed key.
  2. **Same binding 1 → 2 → 3** through live preview/apply with the expected fingerprint and data
     preservation after each switch. **Non-trivial:** a single transition does not prove the
     **reverse**; the contract is 1→2→3.
  3. **Ack-free reverse** observed live (no `requires_acknowledgement` refusal on V2→V1). **Non-trivial:**
     it exercises the data-contract-fingerprint path that the in-process rehearsal only asserts
     indirectly.
  4. **Stale-generation refusals after both transitions.** **Non-trivial:** proves the fences survive
     the image swap, which the deploy path could plausibly reset.
  5. **Scoped cleanup / absent network.** **Non-trivial:** a leaked disposable project would corrupt
     the host for later tasks.
- **Acceptance evidence to return:** application revision; the two image identities + resource
  fingerprints; the API origin; the preview/apply requests and outcomes; the 1→2→3 transition trail
  with fingerprint + data preservation; the stale-generation refusal outcomes after each transition;
  the live prepared-batch fence evidence where supported (citing 088 for any in-process-only fence);
  the scoped teardown + absent-network proof. **The record must state that production release
  approval is a separate milestone.**
- **Status:** `done` (`d0b17adf`) — `blocked_reason` superseded by an attributed addendum; verification steps implemented as the two-image contract.
- **Agent notes:** Base `mkobi/app:local` `a30effae…`; V1 `3337247e…` (frozen tree at the real anchor), V2 `b48c4c3d…`. Fingerprints probed in-image: V1 definition `dfb63bd…` / contract `51c1ae87…`; V2 `70493ead…` / same contract. One dashboard, revision 1→2→3 via public preview/apply; ids, data contract, publication and epoch preserved; V1-shaped read restored. Switch = `up -d --no-deps --wait --force-recreate app rq-worker` with the queue settled; db/redis/migrate image ids unchanged and volumes retained. Both stale-generation refusals 409 `definition_only: true`. Prepared-batch fence is in-process-only and cited to 088. Teardown and absence proven. 1247 → 1269 passed. EI-2 asserted. — [096]
- **Agent notes:** _(empty — filled by the implementor)_

---

## 4. Environment plan

| Item | State | Action |
|---|---|---|
| **Test stack** | Must be up (`test-db` :15434, `test-redis` :6381). | `.\Makefile.ps1 test-up` if down. Required by 101, 102, 103 (container lane), 104. |
| **`mkobi-tools` image** | `mkobi-tools@sha256:b73389d3…` present. | Used by `lint`/`typecheck`; present. |
| **Poppler** | **26.09.0 present on PATH** (`pdfinfo -v`). | No install step. If PATH lost: `scoop install poppler`. |
| **Frontend `node_modules`** | Present (462 entries). | `fe-*` host-native; needed only if a task touches frontend gates (none in this batch). |
| **Leftover `bidb_test_*`** | **0** (clean). | Keep at 0 before any full-suite evidence; if a run leaks one, drop it (`test-reset` or the container-only `DROP DATABASE` sweep scoped to `bidb_test_%`). |
| **Stale disposable projects** | **None** (`mkobi-088`/`mkobi-082` networks/volumes absent). | Before 096, prove none exist; if a stale `mkobi-088-*` reappears, tear down with its own project name. |
| **Foreign `mkobi-test-tqpilot-*`** | **Present — MUST NEVER BE TOUCHED** (`…-test-db-1`, `…-test-redis-1`, network `mkobi-test-tqpilot_test_network`). | Distinct Compose project from `mkobi-test`. 102's two-concurrent-process test may only **share** the `test-redis` broker; it must never address or tear down the tqpilot stack. |
| **Foreign `mko-bazuna-*` + `qdrant`** | Present, unrelated to this repo. | **Must NEVER be touched.** Always use explicit `-p mkobi` / `-p mkobi-test` / task-scoped project names; never a daemon-global prune. |
| **libmagic host limitation** | Host pytest of browser/rollback modules fails (`ImportError: failed to find libmagic`). | **Browser/rollback modules cannot run on the Windows host.** Route them through `.\Makefile.ps1 test-select …` (container). This applies to 101's confirmation, 104's rehearsal module, and to 103's routing decision (F-4). |
| **Repo state** | Clean at `21be1b8c…`. | Evidence writes go under `.ai/tmp/**` and the recorded execution path only. |

---

## 5. Risk register — what the Validator must check per task

| Task | Risk | Validator must check |
|---|---|---|
| **101** | Low — test-only; the risk is re-doing landed work or a partial revert. | (a) **No source was re-implemented** — the change set is `f4a44139`; (b) the confirmation run is in-container (`test-select`) and reports the expected `passed/skip` with the **skip identified by ID**; (c) the promotion is `todo → done` with the `f4a44139` evidence and a confirmation command; (d) the record states `f4a44139`+`fe2b9c39` are a **single revert unit**; (e) `test_theiss_v2_browser_stage.py` and `test_batch_repository.py` are **unchanged**. |
| **102** | **Medium — broker collision across concurrent processes.** | (a) the queue lane is **per-run/worker tokenised** or **explicitly serial with a test-ID ledger** — not ambiguous; (b) a **neighbour run's job survives a killed worker**; (c) **two concurrent processes cannot settle each other's jobs**; (d) the existing per-run DB/staging isolation is **unchanged**; (e) `src/mkobi/core/task_queue.py` is unchanged (or the change is justified); (f) the foreign `mkobi-test-tqpilot-*` stack was **not touched**; (g) the doc update landed. |
| **103** | Low — additive tooling; the risk is an advisory runner read as a gate change. | (a) the plan output carries **candidate, merge base, changed paths, selection, escalation reasons, complete commands**; (b) **both rename paths** are present; (c) unknown path / missing base / cross-cutting → **non-success `full-required`**; (d) known selections execute **reviewed commands** and **propagate failures**; (e) the plan **names the runner (host vs container)** per selection and honours the **libmagic split**; (f) the complete gate (`test`/`test-all`) is **unchanged and separate**; (g) the record states **hosted adoption / paired outcomes are not yet evidenced**. |
| **104** | **Medium — sharing a rehearsal risks cross-case coupling.** | (a) **only the five read-only cases** share the observation; (b) the **two mutation/reconciliation cases** stay **independently provisioned**; (c) snapshots are **detached per case**; (d) each case still runs **by itself** and passes; (e) cleanup works **after setup and assertion failures** and affects **only owned resources**; (f) **matched baseline/candidate timings + outcome and selection parity** are recorded **before** promotion — no timing-only promotion. |
| **096** | **High — release-adjacent evidence, Docker-heavy (DV2-5).** | (a) **release-adjacent ≠ release approval** — the record states production release approval is a separate milestone; (b) **no repo `src/mkobi/**` change** — the variant resource is an image overlay; host `src/` mounts at **`/opt/mkobi-src`**, **never over `/app/src`**; (c) both variants are built from the **same application revision**; (d) **same binding 1→2→3** through live preview/apply with fingerprint + data preservation; (e) the **reverse is ack-free**; (f) **stale-generation refusals after both transitions**; (g) the retained named volumes survived the swap; (h) **scoped teardown + absent-network proof**; (i) the disposable project did **not overlap** other Docker work; (j) the attributed **addendum supersedes** the stale `blocked_reason` without deleting it, and the preserved `verification_steps`/`pass_criteria`/`failure_action` stand. |

---

## 6. Progress log

- 2026-11-12 — roadmap created from audit-batch4-096-104.md — [Planner]
- 2026-11-12 — 101 `91e7b03f`: bookkeeping only; `f4a44139` delivered the isolation work, `fe2b9c39` repaired its cross-file break — [Implementor]
- 2026-11-12 — 102 `c401142a`: per-run queue ownership; neighbour-survival control reproduced the old defect — [Implementor]
- 2026-11-12 — 103 `8b149cc1`: advisory `test-shadow` with a reviewed map and host/container routing — [Implementor]
- 2026-11-12 — 104 `9afa8a1e`: one shared rehearsal for the five read-only cases; mutation lane independent; 124 s → 96 s with parity — [Implementor]
- 2026-11-12 — 096 `d0b17adf`: live two-image switch, same dashboard 1→2→3, both fences, teardown proven — [Implementor]
- 2026-11-12 — all five delivered; batch Validator gate next — [Tech Lead]
- 2026-11-12 — batch-4 Validator (read-only) verdict **PASS-WITH-NOTES** on `d0b17adf`; report `.ai/tmp/validate-batch4-096-104.md` — [Validator]
- 2026-11-12 — corrections recorded in the DONE records (no source or test change); one commit `docs(ai): correct the batch-4 records after validation` — [Implementor]

### 6.1 — Validator verdict and record corrections (2026-11-12)

**Validator verdict: PASS-WITH-NOTES.** All five tasks deliver their stated outcome; no
`src/mkobi/**` change; no gate closed. The notes are bookkeeping/scope defects plus one
build-process note on the 096 image variants; none re-opens a task as unimplemented.

Corrections applied to the DONE records (original text preserved, corrections attributed):

- **104 (mandatory) — contract restored.** The DONE record had dropped the original
  `verification_steps`/`pass_criteria`/`failure_action` equivalent — the pre-move contract
  (id, title, status, milestone, priority, `depends_on`, source, description, `files:`, all
  four `acceptance_criteria`). It is restored under `original_requirements`, byte-identical
  to `git show 9afa8a1e^:.ai/tasks/todo/104-measure-managed-rehearsal-reuse.yaml` (972 bytes
  equal, verified by script). The evidence addendum is kept, separately attributed. A
  `files_correction` records the actual changed paths (`docs/06-backend/testing.md` added,
  rule 14).
- **096 — image-difference precision.** "Differ only in the packaged resource" is imprecise.
  Corrected: the **served definition fingerprint and manifest** are the packaged V2
  resource (what the rehearsal proves); the image's **anchor** also carries extra files from
  the V2 build context (repo root: 1979 files vs the base package's ~12; all 1979 differing
  `/app` files are inside the anchor). An attributed `build_process_note` tells Codex the
  overlay should copy only the packaged resource directory (or use a `.dockerignore`-scoped
  context); **evidence validity is unaffected** because `load_dashboard_package` reads the
  definition/manifest at the anchor and the fingerprints were verified in-image. No rebuild
  or re-run; the evidence stands.
- **102 / 103 — `files:` drift.** Both records' contracts omitted files their commits
  touched. 102 (`c401142a`): `tests/test_task_queue.py` and `docs/06-backend/testing.md`;
  103 (`8b149cc1`): `docs/06-backend/testing.md` and `.kilo/rules/commands.md`. Each now has
  an attributed `files_correction` listing the actual changed paths from
  `git show --stat <commit>`; justification is rule 14 — the testing doc and the command
  SSOT are the documented homes.
- **102 — broker-clean claim.** The **queues** are clean (no pending jobs, no
  `mkobi_test_*` queue keys), but RQ retains one permanent `rq:finished:<id>` result key
  per run by design (11 observed; TTL = −1). The claim is restated to match observable
  state; bounded and per-run-keyed, isolation unaffected.

The source and test tree was not touched by these corrections.

## 7. Batch outcome

| Task | Commits | Outcome |
|---|---|---|
| 101 | `91e7b03f` | Already implemented by `f4a44139`; promoted with an AC→symbol map and the revert-unit note. |
| 102 | `c401142a` | Real-broker lane is per-run and id-scoped; three ownership tests. |
| 103 | `8b149cc1` | Advisory changed-path shadow; unresolved scope is `full-required`, never a silent pass. |
| 104 | `9afa8a1e` | Read-only rehearsal shared with detached snapshots; 28 s saved per module run, parity kept. |
| 096 | `d0b17adf` | Live same-dashboard rollback across two pinned image variants; DV2-5 evidence, no gate closed. |

Supporting: `f4a44139` (delivered 101, broke the 082 import), `fe2b9c39` (repair; same revert unit).

### 7.1 Post-validation corrections

`96b72dc9` restored 104's original contract (byte-identical, 972 bytes), corrected 096's image-difference claim and added the build-process note, reconciled the 102/103 `files:` lists, and corrected the finished-registry key form.

`4f0b5ad7` closed the last residue: `rq:finished:<queue>` is one key per queue with `TTL = -1` and a **future-dated** member score, so RQ's own `cleanup()` could never remove it. The drain now `zrem`s the owned job id by member (score-independent) and deletes the emptied key, sparing neighbours. `test_task_queue.py` 11 → 12 passed; after a run the `rq:finished:*` scan is empty.

`8a003737` committed the documentation review: the queue section, the completed cross-cutting list, `test-shadow` exit codes and host-only note, Recipe 15 for the two-image rollback, and the harness row plus corrected test-module counts.

**Residual for Codex:** 096's V2 overlay uses the repo root as build context (1979 files at the anchor vs ~12), so the variants' anchors are not byte-identical; the served definition fingerprint is correct and the evidence stands, but the build should copy only the packaged resource. Pre-existing `rq:workers:mkobi_test_*` keys from earlier runs remain outside the drain's scope.
