# Theiss batch 3 — quality gates (028–096)

Historical execution record. The [Codex acceptance review](codex/44-theiss-batch-3-acceptance.md) records the accepted candidate and the 096 two-image dispatch decision.

Execution carrier for the eleven tasks triaged by
[audit-batch3-028-096](../tmp/audit-batch3-028-096.md), against the Codex review
[41-theiss-batch-2-acceptance](codex/41-theiss-batch-2-acceptance.md) and the batch-2
remediation record [40-theiss-batch-2-remediation-081-092](40-theiss-batch-2-remediation-081-092.md)
§8–§9.

Carrier/scheduling only. The YAMLs in `.ai/tasks/todo/` remain the contract of record for each
task's own acceptance criteria. This plan sequences them, names the environment enablers, states
who may change a task's contract, and records what a Validator must re-derive. No task here closes
a release gate (EI-2, inherited from plan 40 §6).

Verified premises reused below were re-confirmed this session: `src/mkobi/api/routes/graphs.py:164-170`
defaults `skip=0, limit=100` with no route-level ORDER BY; `src/mkobi/dashboard_packages/registry.py:28-45`
hard-refuses every key except the literal `"theiss"`; `BOOTSTRAP_CONTAINER_PREFIX` (`:224`) and the
unconditional `docker rm -f … || true` tail (`:2514`) are as the audit records; the 094 regression
is at `test_theiss_installed_release_check.py:2938-2985` with `timeout_s=0.1` (`:2953`) and
`time.sleep(1.0)` (`:2979`).

---

## 1. Session scope decision

**Tech Lead position (encoded here): the runnable set this session is 093 → 094 → 095 → 059.**
082 is deferred; 096 is blocked on its own wording; 028/045/046/047 are out of session behind
097 → DV2-5.

### 1.1 Runnable this session — 093 → 094 → 095 → 059

| Task | Why runnable now | Evidence class |
|---|---|---|
| **093** | Test-only. Failure reproduced deterministically after the `dashboard_packages` prefix and isolated to `test_theiss_v2_browser_targets.py`; needs only the test stack (up). | [V] audit §1/§2 |
| **094** | Test-only, one file. Green 12/12 isolated here; the work is **stabilisation of a timing race**, not repair of a red test. | [V] audit §1 |
| **095** | Harness + doc, one module. Three concrete gaps found; uses one throwaway `--network none` container plus focused (mostly non-Docker) tests. | [V] audit §1/§2 |
| **059** | The gate. Tooling exists (`Makefile.ps1` lint/typecheck on the `tools` image `b73389d3…`; host-native `fe-lint`/`fe-test` with `node_modules` present). It is blocked only by 093/094/095, all fixable here. | [V] audit §3 |

Order is strict serial (repo rule: one implementor at a time, ≤2 subagents, no background agents —
`.kilo/rules/commands.md`).

### 1.2 Deferred — 082 (awaiting Codex browser window)

082 is **not code-blocked**. It is a fresh, attributable re-stage request (the `fca8ce11` retirement
**appended** a block; it did not delete the task), re-opened by the Codex review `41:8,27` because
the prior handoff was never consumed (`.ai/tmp/082-live-final/browser-handoff.consumed.json` absent)
and the engine was retired at expiry. The blocker is a **coordinated browser window with Codex**, not
a defect, and this session cannot schedule that window.

**Status: `deferred (awaiting Codex browser window)`.**

Preconditions to start 082 (all must hold before dispatch):
- A Codex-owned browser run window is scheduled and communicated (roadmap `:31`).
- The 082 driver is run in a **new owned workspace** (`theiss_v2_browser_stage_driver.py`,
  `--lifetime-minutes 240`), never reusing `.ai/tmp/082-live-final`.
- One disposable Compose project (`mkobi-082-stage`) only; dev (`mkobi`) and test (`mkobi-test`)
  stacks untouched; no overlap with 096.
- The handoff is retained until recorded consumption **or** recorded expiry on the same UTC clock,
  with the atomic-handoff and live-origin-id assertions the batch-2 Validator added preserved.
- Teardown contract: `docker compose -p mkobi-082-stage -f <workspace>/docker-compose.stage.yml down -v --remove-orphans`
  plus an absent-network proof.

### 1.3 Blocked on its own wording — 096

096 as written presumes a **runtime registry switch**: *"Serve each trusted resource through the
ordinary package registry. Switch the served resource and call public preview and apply over HTTP
for V1 to V2 to V1."* That is **refuted** by `registry.py:28-45` — `load_dashboard_package`
hard-refuses any key except `"theiss"` and loads exactly one package; `get_preprocessor` accepts only
`"theiss_v1"`/v1; the frozen V1 tree lives under **test fixtures** (`COMMITTED_FROZEN_V1`), not the
shipped package. The public apply path (`dashboard_package_service.py:117-122`) therefore cannot
select a frozen V1 resource without a `src/mkobi/**` change, which no verification task may make.

**Status: `blocked (wording)`.** Two options, and **only the user or Codex may choose** — re-scoping
changes the task's contract:
1. **Re-scope to a two-image deploy switch.** Build/swap the `theiss` package resource in the image
   between two builds (the mechanism `LIVE_REVERSE_REQUIREMENT` at `theiss_v2_package_rollback.py:1334-1340`
   names), driven from a Docker-capable host shell on a disposable project. Then 096 is runnable.
2. **Withdraw** 096, leaving 088's in-process rehearsal as the evidence of record for DV2-5.

Neither option may be taken by an implementor or a Validator. If the user/Codex selects option 1,
the task YAML must be re-scoped first (its contract changes) and DV2-5 restated against the
deploy-switch evidence level.

### 1.4 Out of session — 028/045/046/047 (blocked on 097 → DV2-5)

The B07 chain is wholly out of this session; the chain is explicit:

```
DV2-5 ─▶ 097 ─▶ 045 ─▶ 046 ─▶ 047 ─▶ 098 ─▶ 028
```

- **097** (Codex) is blocked by **DV2-5**. DV2-5 needs 082 + 096 evidence (per roadmap `:24`).
- **045** is blocked by `['095','097']`. 095 is fixable here; **097 cannot be produced here**
  (no candidate, no wheelhouse). No `.whl` under `.ai/tmp`; `.ai/tmp/theiss-b07/` holds only a
  synthetic inventory, not an approved candidate.
- **046** blocked by 045; **047** blocked by 045 + 046.
- **028** blocked by 098 (approved bounds manifest) → 047 → 046 → 045 → 097 → DV2-5. The planned
  `docker/docker-compose.b07.override.yml` and the 098 manifest do not exist.

All four remain `blocked`. This plan does not dispatch them.

---

## 2. Execution order for the runnable four

Strict serial. Dependency edges and the shared-file constraint:

```
093 ─▶ 094 ─▶ 095 ─▶ 059
        │      │
        └──────┴─ share tests/dashboard_packages/test_theiss_installed_release_check.py
                  (strict serialisation; 094 must fully land before 095 opens the file)
```

| Edge | Reason |
|---|---|
| 093 → 094 | 093 is test-only and lands before the parity work; keeps the suite green incrementally. 094's selection runs the whole `test_theiss_installed_release_check.py`, which must sit on a suite where 093's ordering regression is fixed. |
| 094 → 095 | **Hard serialisation.** 094 and 095 **both edit `tests/dashboard_packages/test_theiss_installed_release_check.py`** (094 `:2938-2985`; 095 adds name-conflict/parallel/timeout ownership tests in the same module). They must never be open at once. 095 lands after 094 so its new tests run against the stabilised late-writer regression. |
| 095 → 059 | 059 is the gate: it needs 093+094+095 green on **one candidate**. |

No parallelism is admissible: one implementor at a time; 094 and 095 are not independent.

**Docker note.** 093/094/095 need the **test stack only** (095 adds one throwaway `--network none`
container). No disposable Compose project is opened in this session. 082/096 would each need their
own disposable project — that is why they are out of this window.

---

## 3. Per-task specifications

Constraints applying to **every** task (not repeated per task): harness/doc only — **never edit
`src/mkobi/**`**; English only (AGENTS.md #1); no `print()` (#12), except container-executed script
*strings*; follow existing patterns; write new evidence only under `.ai/tmp/**`; run
POSIX/Docker-backed modules through `.\Makefile.ps1 test-select …`. Each task's **agent-notes slot is
empty and lives in the task YAML**.

### 3.1 — 093 Fix admin graph access verification under suite ordering

- **Goal (one line):** Make the admin graph-access assertion hold across suite ordering, by fixing
  the **082 test fixture's teardown**, never production pagination.
- **Verified defect (audit file:line evidence):** The test asserts a superset (`>=`) over the **first
  page only** (`tests/test_accessible_dashboard_filter.py:188-192`). The endpoint defaults
  `skip=0, limit=100` with no ORDER BY (`src/mkobi/api/routes/graphs.py:164-170`); the admin branch
  reads the whole table (`:196-203`). The leak source is
  `tests/dashboard_packages/test_theiss_v2_browser_stage.py:69-97` (`live_db_override`'s `finally`
  disposes the engine only, never the committed dashboards/graphs — contradicting its own docstring
  at `:74-78`) plus `test_theiss_v2_browser_targets.py:61-111` (`prepared` creates three real
  dashboards per test). Once >100 graphs are committed, the two fresh graphs fall off page 1.
  `async_db_session` `commit()` persists cross-test (`tests/conftest.py:800-833`). Confirmed: fails
  deterministically after the `dashboard_packages` prefix, passes in isolation; the leak isolates to
  `test_theiss_v2_browser_targets.py` (added by `6291f3a9`, "082").
- **Files / symbols to touch:**
  - `tests/dashboard_packages/conftest.py` — the module/package-scoped `live_db_override` (or the
    equivalent teardown seam) that must delete the rows the module committed.
  - `tests/dashboard_packages/test_theiss_v2_browser_stage.py` — the `live_db_override` fixture whose
    `finally` must be extended (bounded teardown of committed rows).
  - `tests/dashboard_packages/test_theiss_v2_browser_targets.py` — the `prepared` fixture's committed
    population.
  - `tests/test_accessible_dashboard_filter.py` — the admin assertion site (adjust traversal only if
    the chosen remedy requires it; do **not** weaken it).
  - **Do not touch** `src/mkobi/api/routes/graphs.py` (production pagination).
- **Constraints:** The fix belongs in the **082 test fixture, never in production pagination**
  (AGENTS.md §2 — production code is king). The implementor **must choose between** these two
  candidate remedies and record the choice in agent-notes:
  1. **Bounded teardown** of the committed dashboards/graphs in the owning fixture's `finally`
     (dashboard deletion already cascades to its graphs — scope deletion to **its own** data only);
     **or**
  2. **An isolated schema/DB per module** so committed rows cannot be observed by later modules.
  No broad deletion; no production workaround; preserve non-admin filtering assertions (`:240-245`,
  `:284-288` use exact set equality and are unaffected — a fix limited to the admin read is safe).
- **Required meaningful tests (and why each is not trivial):**
  1. **Ordering regression reproducing the audit's exact failure** — run
     `tests/dashboard_packages/test_theiss_v2_browser_targets.py` **followed by**
     `tests/test_accessible_dashboard_filter.py::TestGraphsListAccessScope::test_admin_role_caller_sees_every_graph`
     in one process (`-p no:randomly`). Non-trivial: it pins the *cross-module state leak*, not a
     single-process pass; it must now pass where the audit recorded
     `1 failed, 1224 passed, 3 skipped`.
  2. **In-isolation pass** — the same filter test alone still passes (regression guard; the fix must
     not depend on the prefix).
  3. **Population larger than one page** — the assertion must hold when the committed population
     exceeds one page (AC1), proving the fix addresses the leak rather than masking the cap.
  4. **Missing-access still fails** — remove a grant / access to one fixture graph and the assertion
     still fails (AC2). Non-trivial: proves the fix did not turn the superset check into a tautology.
- **Acceptance evidence to return:** the chosen remedy with rationale; the ordering-regression
  command + result (target: passes where the audit failed); the in-isolation result; the
  >one-page result; the missing-access failure result; confirmation `src/mkobi/**` untouched.
- **Status:** `done` (`603c8ca6`, follow-up `d8117951`)
- **Agent notes:** Bounded teardown chosen over per-module isolation: the debt was one fixture committing rows it never deleted. 059's gate then found the **primary** assertion still read page 1 (heap order, no `ORDER BY`), so `d8117951` routed the original assertion and three latent siblings (graphs + layouts, admin + non-admin) through a shared page-walking helper — a tightening, not a weakening. Held across five candidate revisions, ten green full backend runs, and the ordering case every time. — [093]

### 3.2 — 094 Stabilize the late-writer handshake regression

- **Goal (one line):** Replace the fixed `time.sleep(1.0)` observation with **bounded coordination**
  that cannot pass or fail on scheduler timing, while failing deterministically if late-cleanup
  regresses.
- **Verified defect (audit file:line evidence):** `test_theiss_installed_release_check.py:2938-2985`
  — `:2953` sets a 100 ms pair deadline (`timeout_s=0.1`); the injected `collect` writes
  challenge/response immediately and keeps rewriting for 500 ms (`:2965-2974`); `:2979` is a fixed
  `time.sleep(1.0)`; `:2980-2985` asserts `leftover == []`. In
  `theiss_installed_release_check.py:4110-4136`, `run_role_parity` joins each probe only until the
  shared deadline and, on `unsettled`, fires the `late` event → `_remove_current_handshake` (`:4135`);
  a probe that outlives the deadline re-cleans its own pair (`:4139-4155`). The race is between the
  writer's **last** `write_text` (~500 ms) and the late-triggered cleanup vs the fixed 1000 ms read:
  the *ordering of the final write vs the observation* depends on scheduler/CPU load — exactly the
  "depends on an exact scheduling interval" defect named. Introduced by `5fdd65e0`. **Green 12/12
  isolated here — the work is stabilisation, not repair.**
- **Files / symbols to touch:**
  - `tests/dashboard_packages/test_theiss_installed_release_check.py` —
    `test_a_probe_still_writing_after_the_deadline_leaves_no_handshake` and its injected `collect`
    seam.
  - Reuse the existing synchronisation primitives in `theiss_installed_release_check.py`
    (`run_role_parity`'s `late` event / handshake removal), the collector seam, and the existing
    test's lifecycle recorder — **do not add a new concurrency framework**.
  - **Do not touch** production deadlines or cleanup bounds.
- **Constraints:** Bounded coordination — no fixed post-run sleep for the *observation*; no 100 ms
  *startup assumption*. The test must (a) demonstrate the late write was **attempted** before
  asserting absence, and (b) **fail deterministically** if cleanup or late-write protection is
  disabled. Preserve the actual parity timeout and handshake-removal assertions. 094 and 095 share
  this file → **094 must fully land before 095 opens it** (§2).
- **Required meaningful tests (and why each is not trivial):**
  1. **Stabilised regression** — repeated focused runs pass without depending on an exact scheduling
     interval (AC: "repeated focused runs pass"). Non-trivial: it is a *timing-race* test; a naive
     "it passed once" is insufficient — the coordination must remove the race, not the flake window.
  2. **Seam-run proof** — the test shows the collector ran and attempted its late write before the
     absence assertion is taken (AC1). Non-trivial: it proves the timing *relationship*, which the
     current fixed sleep only assumes.
  3. **Negative control** — disable cleanup / late-write protection and the test **fails**. The
     strongest requirement: a stabilised test that can no longer fail proves nothing; this pins the
     assertion's sensitivity.
  4. **Adjacent late-writer / cleanup tests** still pass in the same Linux test environment,
     preserving production deadlines and cleanup (AC2).
- **Acceptance evidence to return:** the bounded-coordination change; N repeated focused runs (all
  pass, no exact-interval dependence); the seam-run proof; the negative-control failure with the
  protection disabled; the adjacent-test results; confirmation production deadlines/cleanup unchanged.
- **Status:** `done` (`1bb9cec5`)
- **Agent notes:** `time.sleep(1.0)` replaced by a bounded wait on the asserted condition, signalled by the probes; the 500 ms writer duration was dropped after measuring that the original body *never* observed a leftover (0/40), i.e. the sleep was masking the contract. Negative control: protection disabled → 8/8 deterministic failures on the unweakened assertion. 20/20 under four busy-loop CPU hogs. — [094]

### 3.3 — 095 Verify offline bootstrap container ownership before cleanup

- **Goal (one line):** Make the offline bootstrap settle and verify **only the container created by
  the current run**, never a name-colliding or parallel-run container, and never suppress a cleanup
  failure.
- **Verified defect (audit file:line evidence) — three gaps in `theiss_installed_release_check.py`:**
  - **Gap 1 — unconditional removal by a reusable name.** `bootstrap_container_name`
    (`:2333-2344`) derives the name from **`artifact_id` only** (substring-truncated to 80 chars,
    prefix `BOOTSTRAP_CONTAINER_PREFIX` at `:224`); `bootstrap_shell_command` (`:2482-2514`) ends
    `; rc=$?; docker rm -f <NAME> … ; exit $rc` (`:2514`), so the removal runs **whatever the run
    result**. On a **name conflict** (`docker run` fails because a pre-existing container holds
    `<NAME>`), no container was created by this run yet the tail force-removes the pre-existing one
    → violates **AC1**.
  - **Gap 2 — cleanup failure suppressed.** `>/dev/null 2>&1 || true` swallows any removal failure
    and `exit $rc` re-asserts the bound's code, so a **failed removal yields a passing result** →
    violates **AC2**.
  - **Gap 3 — parallel-run collision.** Because the name depends only on `artifact_id`, two parallel
    invocations for the same artifact share `<NAME>`; a timed-out run's `docker rm -f <NAME>` settles
    the **other** run's container → violates **AC2**.
  Doc parity: `docs/06-backend/testing.md:601-604, 629, 671` carry the same single reusable
  `BOOT_NAME="$ARTIFACT_ID"` collision.
- **Files / symbols to touch:**
  - `tests/dashboard_packages/theiss_installed_release_check.py` —
    `bootstrap_container_name`, `bootstrap_shell_command`, and the owned-container lifecycle helpers
    (invocation token / ownership label; bounded cleanup; explicit failure reporting).
  - `tests/dashboard_packages/test_theiss_installed_release_check.py` — the new ownership tests
    (name-conflict, parallel-settlement, timeout-settles-own, failed-removal).
  - `docs/06-backend/testing.md` — **both** documented invocations (in the same commit — see below).
- **Constraints:** Fixes must satisfy **all three ACs**:
  - **AC1:** a name conflict leaves the pre-existing container untouched.
  - **AC2:** a timed-out run settles only its own container within a finite bound; a failed removal
    or unknown absence **cannot** produce a passing result; parallel invocations for the same
    artifact cannot settle each other's containers.
  - **AC3:** successful and refused offline preflights still produce their existing **sanitized
    reports**.
  - The three concrete gaps (reusable artifact-id-only name, `|| true` suppressed cleanup failure,
    no invocation token) must each be closed.
  - Keep derived-image identity and wheelhouse isolation (086).
  - **Doc↔builder parity is structural** (085/086 work in `830ce19d`/`5fc18b0a`): **any argv change
    must update `docs/06-backend/testing.md` in the same commit**, and the two documented invocations'
    structural parity test must stay green.
- **Required meaningful tests (and why each is not trivial):**
  1. **Name conflict → pre-existing container untouched** (AC1). Use a **disposable sentinel** for
     the real Docker collision proof. Non-trivial: it exercises the exact `docker run` name-conflict
     failure path that the current tail mishandles.
  2. **Parallel invocations for the same artifact cannot settle each other's containers** (AC2).
     Non-trivial: requires the invocation token to be real, not cosmetic.
  3. **Timed-out run settles only its own container within a finite bound** (AC2). Non-trivial:
     proves ownership is scoped to *this* invocation, not to the artifact id.
  4. **Failed removal / unknown absence → not a passing result** (AC2). Non-trivial: closes the
     silent-failure path — the strongest test, because the current code *always* passes here.
  5. **Successful and refused preflights still emit their sanitized reports** (AC3) — regression.
  6. **Both documented invocations' command-parity test stays green** (structural parity). Run the
     two command-parity tests (085/086 lineage).
- **Acceptance evidence to return:** the ownership fix; the four new tests' results; the AC3
  sanitized-report results; the two command-parity test results; the doc update committed with the
  argv change; confirmation no container is left behind on the sentinel proof.
- **Status:** `done` (`6e5a3ad0`, addendum `e1007c80`)
- **Agent notes:** Per-invocation token in the name plus ownership labels written by `docker run`; the settle removes only a container carrying **both**, so a name conflict leaves the holder untouched and a failed removal fails the run. The audit's `--filter` assumption for `docker inspect` was wrong and is recorded. Argv stays token-exact; the settle is compared by **derived decisions** (a decision table over owned/not-owned × removal outcome), because mirroring the builder's internal shell in the operator doc would be worse. Running the documented settle under the image's `sh` (dash) found a real syntax-error bug, now fixed and pinned by `dash -n`. 212 → 224 passed. — [095]

### 3.4 — 059 Independently verify the recovered quality gates

- **Goal (one line):** Be the gate: run both full suites plus the frontend gates **on one candidate**
  and record the results — re-implementing nothing.
- **Verified state (audit evidence):** Tooling exists — `Makefile.ps1:335` lint and `:343` typecheck
  run on the `tools` service (derived image `b73389d3…`); `fe-lint`/`fe-test` are host-native with
  `node_modules` present (462 entries). 048–057 all exist in `tasks/done/`. `blocked_by: ['093','094','095']`,
  all three pending. Per Codex review `41:15`, the quality gate must **use a fresh per-run database**
  and the graph-access failure is tied to the larger suite order.
- **Files / symbols to touch:** **none** — 059 is a verification task; it records evidence only
  (`execution_record: .ai/plans/codex/41-theiss-batch-2-acceptance.md`). Evidence writes go under
  `.ai/tmp/**` and the recorded execution path. **It must not re-implement checks** — it reruns the
  existing suites and gates.
- **Constraints:** Pin the repaired candidate revision in an isolated clean checkout. Run the
  repository typecheck (Linux tools image) + existing lint + frontend build; run the **complete
  default Python suite** and **complete frontend suite twice** on **that one revision**, with the
  established worker settings and no concurrent checkouts competing for resources; record collected
  counts, exits, elapsed times, deselections. Keep the opt-in installed-artifact run under 045 (do
  **not** run it here). Review the 056/057 managed ZIP/transport evidence; preserve the exact test ID
  and output of any repeated/new failure and return a scoped finding. Use a **fresh per-run database**
  for the gate.
- **Required meaningful tests (and why each is not trivial):** 059 **is** the gate; it reruns the
  existing suites rather than adding tests. What is non-trivial is the *evidence discipline*:
  1. **Two consecutive full runs on the same candidate** — both exit successfully with nonzero
     collection and their expected selections. Non-trivial: a single run cannot distinguish a fixed
     ordering defect from a lucky order; **two** runs on one revision is the contract.
  2. **Typecheck green without reduced strictness** — the declared strictness must not be lowered to
     pass. Non-trivial: catches "fix the gate by relaxing it".
  3. **One-candidate binding** — every recorded gate refers to the **one** pinned revision. Non-trivial:
     prevents mixing evidence from different candidate revisions.
  4. **Worker/database regressions demonstrate their stated contracts** (the scoped probe +
     database regressions). Non-trivial: the per-run DB must be clean so the counts are meaningful.
- **Acceptance evidence to return:** the pinned revision; typecheck/lint/build results; the two full
  Python suite runs and two full frontend suite runs with collected counts, exits, elapsed times and
  deselections; the scoped probe/database regression contract results; the 056/057 evidence review;
  the one-candidate binding statement. On failure: the failing slice with reproducible evidence and a
  scoped finding (never a re-implementation).
- **Status:** `done` (`35a2518d`)
- **Agent notes:** The gate earned its keep. It found the residual 093 paging flake (same code, same order, run 2 of 3 red), then a systemic frontend budget problem that took four rounds to close honestly: the real root cause was a `@mui/icons-material` **barrel** import costing ~118 s per worker (`ceccac84`, 384 s → 109 s), after which the failures were pure contention — and three successive budget attempts failed for instructive reasons: a config default was **shadowed** by per-test values, then removing it left light cases on 5 s with no headroom. Closed by measured, layered budgets (per-case 15 s/80 s, per-file 8 s for everything ≥ 1 404 ms in-gate, no global default) sized from the measured 3.56× contention factor. Final: backend 3170/13/0 twice, frontend 1182/1182 three times. — [059]

---

## 4. Blocked / deferred register

| Task | Status | Exact blocker | What would unblock it |
|---|---|---|---|
| **082** | `deferred (awaiting Codex browser window)` | Not code-blocked. Prior handoff never consumed (`.ai/tmp/082-live-final/browser-handoff.consumed.json` absent); engine retired at expiry. Needs a **coordinated Codex browser window**. | A scheduled Codex browser run window; stage in a **new owned workspace** with the 082 driver; retain until consumption or expiry on one UTC clock. |
| **096** | `blocked (wording)` | As written it presumes a **runtime registry switch** refuted by `registry.py:28-45` (single fixed `"theiss"` key; frozen V1 is a test fixture). | **User/Codex** chooses: (1) re-scope to a **two-image deploy switch** (task contract changes first), or (2) **withdraw** (088's in-process rehearsal stays the DV2-5 evidence of record). |
| **045** | `blocked` | `blocked_by: ['095','097']`. 095 is fixable here; **097 is a Codex approval that cannot be produced here** (no candidate, no wheelhouse). | 095 lands **and** Codex produces 097 on the same candidate. |
| **046** | `blocked` | `blocked_by: ['045']`; needs an **accepted 045** wheel report. | 045 accepted. |
| **047** | `blocked` | `blocked_by: ['045','046']`; needs accepted 045 + 046 and a real authorized 35-file inventory. | 045 and 046 accepted. |
| **028** | `blocked` | `blocked_by: ['098']` → 047 → 046 → 045 → 097 → DV2-5. The 098 bounds manifest and `docker/docker-compose.b07.override.yml` do not exist. | The full chain through 097, 047, 098. |
| **059** | `blocked` (until 093–095 land) | `blocked_by: ['093','094','095']`. | 093/094/095 green on one candidate. |
| **DV2-5 → 097 → B07 chain** | `blocked` | DV2-5 needs 082 + 096 evidence (roadmap `:24`). | 082 consumed **and** 096 resolvable (see 096 row). |

---

## 5. Environment plan

| Item | State | Action |
|---|---|---|
| **Poppler** | **[V] 26.09.0 present and on PATH** (`pdfinfo -v` → 26.09.0, scoop shims). **Plan 40 §1 C-2 and §3.1 are STALE** — they assert Poppler is absent and that `scoop install poppler` is a pending operator step. **Corrected here: Poppler IS installed.** | **Correction recorded.** No install step needed. If PATH is lost: `scoop install poppler`. Plan 40's C-2 must be read as superseded by this section. |
| **Derived tools image** | **[V]** `mkobi-tools@sha256:b73389d3…` present. | Use for 059's lint/typecheck. Rebuild: `docker compose -f docker/docker-compose.override.yml build tools`. |
| **Test stack** | **[V] up & healthy** (`mkobi-test-test-db-1` `:15434`, `test-redis` `:6381`). Dev (`mkobi`) up (`:8010`). | 093/094/095 need the test stack only. If down: `.\Makefile.ps1 test-up`. |
| **frontend `node_modules`** | **[V] present** (462). | `fe-lint`/`fe-test` host-runnable for 059. If missing: `.\Makefile.ps1 fe-install`. |
| **Stale `bidb_test_*` databases** | **[V] 31 leftover** (incl. four `bidb_test_probe83/87/88/89`). | **Clean BEFORE 059's full-suite gate**, or the counts will be unreliable. Cleanup (test container only; drops only `bidb_test_%`):<br>`docker exec mkobi-test-test-db-1 psql -U postgres -tAc "SELECT 'DROP DATABASE \"'||datname||'\";' FROM pg_database WHERE datname LIKE 'bidb_test_%' AND datname <> current_database();" \| docker exec -i mkobi-test-test-db-1 psql -U postgres`<br>Lower-risk alternative: `.\Makefile.ps1 test-reset` (rebuilds the test volume and re-runs `01-create-app-role.sh`). |
| **Foreign projects** | **[V]** `mko-bazuna-*` (7 containers, ~35 volumes) + `qdrant` — **unrelated to this repo's stack**. | **Must NEVER be touched** by any teardown or cleanup. Always use explicit `-p mkobi` / `-p mkobi-test` / task-scoped project names. |
| **Stale disposable projects** | **[V] none running** (no `mkobi-082*` container; 082/081/088 engines gone). Artifacts on disk only. | If a stale 082 stage reappears: `docker compose -p mkobi-082-stage -f .ai/tmp/082-live-final/docker-compose.stage.yml down -v --remove-orphans`. |
| **`b07` override** | **[V] absent.** | Created by 028 after 098 — out of this session. |

---

## 6. Risk register — what the Validator must check per task

| Task | Risk | Validator must check |
|---|---|---|
| **093** | Low blast radius but the fix could be mis-placed. | (a) the fix is in the **082 test fixture**, **not** production pagination — `src/mkobi/api/routes/graphs.py` is **unchanged**; (b) the ordering regression reproduces the audit's exact failure shape and now passes; (c) in-isolation pass preserved; (d) population > one page holds; (e) **missing access still fails** (no tautology); (f) non-admin exact-set assertions (`:240-245`, `:284-288`) unchanged; (g) no broad deletion — teardown scoped to the module's own rows. |
| **094** | Low, but a stabilised test that can no longer fail is worthless. | (a) no fixed post-run sleep drives the **observation**; no 100 ms startup assumption; (b) the test proves the late write was **attempted** before absence is asserted; (c) it **fails** when cleanup / late-write protection is disabled (negative control); (d) repeated focused runs pass without exact-interval dependence; (e) production parity timeout + handshake removal unchanged; (f) adjacent late-writer/cleanup tests green. |
| **095** | **Medium — a release-evidence tool with a silent-failure path.** | (a) **AC1** name conflict leaves the pre-existing container untouched (disposable sentinel proof); (b) **AC2** parallel invocations for the same artifact cannot settle each other's containers; (c) **AC2** a timed-out run settles only its own container within a finite bound; (d) **AC2** a failed removal / unknown absence **cannot** produce a passing result — the `|| true` silent-failure path is gone; (e) **AC3** successful **and** refused preflights still emit sanitized reports; (f) invocation token / ownership label is real, not cosmetic; (g) doc↔builder parity: **both** documented invocations updated **in the same commit** as any argv change, and the two command-parity tests stay green; (h) derived-image identity + wheelhouse isolation preserved; (i) no container left behind. |
| **059** | Medium — mixed evidence would invalidate the gate. | (a) **one** pinned candidate revision binds every recorded gate; (b) typecheck green **without reduced strictness**; (c) the complete Python suite and complete frontend suite each exit successfully **twice** with nonzero collection and expected selections; (d) the gate uses a **fresh per-run database** (stale `bidb_test_*` cleaned first); (e) the 056/057 evidence review is present; (f) 059 **re-implemented nothing** — it reran the existing suites; (g) the opt-in installed-artifact run was **not** taken here (remains under 045). |

---

## 7. Progress log

- 2026-11-11 — roadmap created from audit-batch3-028-096.md — [Planner]
- 2026-11-11 — 093 `603c8ca6`: bounded teardown of the 082 fixture's committed rows + page-walking assertion; 198 committed graphs → 0 — [Implementor]
- 2026-11-11 — 094 `1bb9cec5`: bounded coordination replaces the fixed sleep; 8/8 deterministic negative control — [Implementor]
- 2026-11-11 — test DBs cleaned (31 → 0) and the per-run mechanism re-verified before the gate — [Implementor]
- 2026-11-11 — 095 `6e5a3ad0` + `e1007c80`: per-invocation ownership; decision-table parity; dash syntax bug found by running the documented settle — [Implementor]
- 2026-11-11 — 059 attempt 1: backend 2/3 green (intermittent), frontend red; residual 093 paging flake found — [Implementor]
- 2026-11-11 — 093 follow-up `d8117951`: primary assertion and 3 latent siblings now traverse the collection — [Implementor]
- 2026-11-11 — frontend: barrel import `ceccac84` (384 s → 109 s), then three budget rounds (`8d747543`, `c2868c85`, `22c8c7e7`) each disproved by the gate — [Implementor]
- 2026-11-11 — `a911e54b`: measured layered budgets; five consecutive green `fe-test` runs plus one under a concurrent Python suite — [Implementor]
- 2026-11-11 — 059 `35a2518d`: all gates green; 059 and 093 promoted to `done/` — [Implementor]
- 2026-11-11 — batch Validator gate next — [Tech Lead]
- 2026-11-12 — batch Validator: **PASS-WITH-NOTES**; nine defects, none a release blocker; D-3 escalated to Codex as production-affecting — [Validator]
- 2026-11-12 — record corrections applied per `.ai/tmp/validate-batch3-093-059.md`: D-1/D-2 (059 attempt history is five ordered attempts, PASS only for `a911e54b`; `a911e54b` subject scope noted), D-3 (059 notes now state the batch's production-affecting frontend changes and that `vite.config.ts` is test-only config), D-8 (096 `status: blocked` with reason; requirements preserved) — [Implementor]

## 8. Batch outcome

Runnable scope delivered in this session: **093, 094, 095, 059**. 082 awaits a coordinated Codex browser window. The original 096 wording held up dispatch during this session. Codex subsequently made it ready by specifying the two-image switch. 028, 045, 046 and 047 remain behind DV2-5 and 097.

| Task | Commits | Outcome |
|---|---|---|
| 093 | `603c8ca6`, `d8117951` | Cross-module graph leak fixed in the 082 fixture, never in production pagination; four page-dependent assertions tightened. |
| 094 | `1bb9cec5` | Handshake regression test is now schedule-independent and still fails deterministically when protection is removed. |
| 095 | `6e5a3ad0`, `e1007c80` | Bootstrap cleanup is bound to the invocation that created the container; silent-failure path removed. |
| 059 | `35a2518d` | Gate green: backend 3170/13/0 twice, frontend 1182/1182 three times, lint/typecheck/build clean. |

Supporting commits outside the task set: `ceccac84` (barrel import, 384 s → 109 s), `8d747543` / `c2868c85` / `22c8c7e7` / `a911e54b` (frontend budgets).

## 9. Post-gate integration events

Another agent's commit `f4a44139` landed **after** the gate and removed `_admin_token` from the hardened stage module while the 082 targets module still imported it, breaking collection of `tests/dashboard_packages`. Repaired in `fe2b9c39` (targets adapted to the `stage_actor` contract; the 093 teardown and all assertions preserved). `f4a44139` + `fe2b9c39` are a single revert unit.

The docs pass then found three accuracy defects in the 095 surface — the `dash` test parsed the whole block instead of the settle tail, a parity docstring contradicted its code, and a source docstring described a non-existent `--filter` — plus two wrong figures in the docs. Fixed and committed in `7e90d5b1`; the earlier claim that dash rejects `&& exit` was itself wrong (a CRLF artifact), and the docs now record the forms dash genuinely rejects.

Final integration check on `7e90d5b1`: collection 3184 items with no errors; full backend suite 3170 / 13 skipped / 1 deselected / 0 failed; frontend 1181/1181 (the 1182 → 1181 delta is another agent's `e6e3086a`, which also raised coverage); `-k "installed_release or wheelhouse"` 229; `-k bootstrap` 14; lint and typecheck clean; no leftover containers or disposable projects. One orphan `bidb_test_6feb761e` from `f4a44139` was dropped.

**Open, non-blocking, not owned by this batch:** D-3 (Codex must review the production-affecting frontend commits), R-1 (the hardened `live_db_override` can skip the session-end drop, leaving an orphan test database), R-2 (one `testing.md` paragraph still frames the settle as a single conditional removal).

**Later verification:** [Task 105](../tasks/done/105-close-test-harness-follow-ups_DONE.yaml) closed R-1 and R-2. The browser fixture receives the creating session's database URL. The registered drop removed its database even after the live settings were redirected at session finish. Both documented shell forms now distinguish removal, confirmed absence and failure. The `f4a44139` and `fe2b9c39` rollback unit remains intact.
