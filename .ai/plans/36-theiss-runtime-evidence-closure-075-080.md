# Plan 36 (roadmap) — Theiss runtime evidence closure (tasks 075 → 080)

Completed batch ledger. Use the [Theiss roadmap](theiss-roadmap.md) for current milestones.

Owner: Planner (this document). The Implementor makes every code commit; this
roadmap sequences and sharpens 075–080 into a dependency-safe, single-implementor
execution order, adds no new requirement and rewrites no task file. The task YAMLs
under `.ai/tasks/todo/` are the SSOT; the authoritative signed audit
`.ai/tmp/audit-075-080.md` (Signed: Auditor) supplies the verified defect evidence.
The source plan `.ai/plans/36-theiss-runtime-evidence-closure.md` is the batch
origin (its "Next batch" table); this roadmap is the executable companion to it and
supersedes it only for *sequencing* — never for scope.

Reviewed candidate: branch `feat/react`, HEAD `37994b84` ("docs(testing): align the
069-074 harness docs with the implementation"). Working tree dirty only in
`.ai/**` + `AGENTS.md` (other agents' files; not touched). Docker server `29.9.2`
(driver `overlayfs`, **cgroup v2**); the `mkobi-test` stack is **UP**
(`mkobi-test-test-db-1`, `mkobi-test-test-redis-1`,
`mkobi-test-test-app-run-39134572ac56`) and the `mkobi` dev stack is **UP**
(`mkobi-db-1` :15432, `mkobi-app-1`, `mkobi-frontend-1`, `mkobi-rq-worker-1`,
`mkobi-redis-1`); unrelated `mko-bazuna-*` and `qdrant` container run alongside.
Every Python harness task in this batch runs **in-container**.

---

## 0. Rules for this batch

- **One Implementor at a time**, strict serial, one commit per task (harness/test
  module(s) + the task's own doc edit where listed) plus the task move
  `todo/*.yaml` → `done/*_DONE.yaml`. No `git add -A/.`; no reset/checkout/restore;
  no history rewrite; no push unless Codex asks.
- Python harness tasks (075–080) run **in-container** via
  `.\Makefile.ps1 test-select …` — the Windows host cannot run these modules
  (POSIX-only harness: `getrusage`, `/proc/self/status`, `libmagic`; every 075–080
  module reaches a POSIX-only surface — plans 30 §7, 33 §5, audit-075-080 §4).
- Constraints (non-negotiable): **no production change in `src/mkobi/**`** (harness
  tasks only touch `tests/dashboard_packages/**` plus their own doc paragraphs); no
  new `scripts/` directory — harness modules stay in `tests/dashboard_packages/`;
  English only; no `print()` (use `logging.getLogger(__name__)`); typed throughout
  (Pydantic v2 at boundaries); default test selection stays **offline / network-free**;
  `release` marker stays opt-in.
- Never distort production code to make a test pass (project rule 2). No test
  tautologies: every new test must fail against the pre-fix behaviour (see §4).
- Synthetic container proofs (075, 076, 080, 079) use a **disposable** Compose
  project / disposable named container / disposable named volume; **never mutate the
  running `mkobi` / `mkobi-test` projects or their volumes** (audit-075-080 §4).
- 079 is a **verification** task: it makes **no file edits** except its own
  `todo/*.yaml` → `done/*_DONE.yaml` move. Keep it that way.

---

## 1. Objective and scope

**Done** for this batch means three independent hardening outcomes plus the
executed end-to-end verification, none of which touches production behaviour:

1. **Role container/volume lifecycle (075–076).** The installed role verifier gives
   each role container a unique run-scoped identity (name + ownership labels derived
   from the validated run UUID), stops **only** the proven-owned role containers at
   the one shared deadline, verifies their terminal state within a finite cleanup
   allowance, and cleans a *failed* handshake on an **owned named volume** through a
   bounded offline cleanup container — removing only this run's
   `handshake/challenge`+`response` via the `BatchStaging` boundary, preserving the
   volume and unrelated namespaces, and surfacing a **typed** cleanup failure.
   Neither outcome may yield `parity_ok` when cleanup cannot be proved.

2. **Secondary budget + generation binding (077–078).** The presentation handoff
   derives a **finite integer row-budget interval** from the **observed returned-row
   totals** of the exact market/structure request pair the probe sends (not the
   packaged defaults), and binds each of the three roles to its **own** generation —
   the retained published V1 generation, the primary's empty precondition + expected
   first publication, and the secondary's observed published V2 generation — requiring
   usable V1 chart results without V2-only fields, keeping the secondary's own
   generation for calibration/low-budget requests, and refusing an empty V1 dashboard,
   a V2 fingerprint in the V1 role, aliased roles, a republished V1 binding or a
   mismatched generation **before** fixture writes.

3. **Sizing cgroup high-water (080).** The sizing CLI reads the **owned process
   cgroup's** `memory.peak` (and the available swap peak) at completion and records
   it as a **distinct** field from process RSS, scratch high-water, scratch backing
   and the configured cgroup counters, with **typed absence** for unsupported
   counters — without changing the existing envelope / cleanup / hard-kill
   semantics.

4. **Executed end-to-end verification (079).** The full synthetic presentation
   handoff runs headless on an explicitly owned disposable Compose project — pinned
   candidate, distinct local origins, distinct PostgreSQL and Redis namespaces,
   bounded worker + staging settings, identities verified before fixture writes —
   publishing the frozen V1 fixture and retaining its binding, seeding and calibrating
   the secondary, leaving the primary empty, running the **generated** probe command,
   and recording the sanitized verdict / candidate / role fingerprints / generations /
   scoped + combined rows / cleanup. Live browser acceptance stays with Codex.

**Out of scope (Codex-gated — no implementation this session).** Tasks **028, 045,
046, 047, 059** are blocked on external Codex-owned gates and are **not** part of
this batch's implementation. They are acknowledged in §7 so their ordering
consequences are not lost (audit-075-080 §1–§3, source plan 36 "Gate decisions"):

- **045** — `G-B07`: pinned candidate, authorized environment and lock-verified
  offline wheelhouse absent. The installed-wheel report command is delivered.
- **046** — `G-INSTALLED`: needs passing 045 evidence, 075–076 and the actual paired
  role run (so 075–076 remove *internal* blockers only; they do not open the gate).
- **047** — `G-SIZING`: needs `G-INSTALLED`, 080 and a complete bounded preparation
  run over the authorized 35 inputs. (The 35-file inventory **is present**.)
- **028** — `G-FINAL`: needs approved sizing, real-data checks, release docs and
  independent quality acceptance.
- **059** — Codex-owned independent quality verification (two full backend and
  frontend runs on **one** candidate; source plan 36 "059 execution record").

Landing the internal harness hardening first (075–078 + 080) means the external
evidence is produced against a **frozen** harness (audit-075-080 §6, ADVISORY).

---

## 2. Execution order and dependency rationale

Dependency edges from the task YAMLs:

```
075 ← 069 (done)
076 ← 075            (depends_on + blocked_by)
077 ← 074 (done)
078 ← 077            (depends_on + blocked_by)
079 ← 074, 078 (depends_on); blocked_by 078; verifies 074/077/078
080 ← 073 (done)
```

Three independent chains; the repo rule allows **exactly one implementor at a
time**, so this is a single linear sequence.

**Recommended single linear order: `075 → 076 → 077 → 078 → 080 → 079`.**

### 2.1 Ordering justification

1. **075 → 076 strictly serial.** Both edit
   `tests/dashboard_packages/theiss_installed_release_check.py` **and** its test
   module (audit-075-080 §5); 076 is 075's `blocked_by`, and 076's named-volume
   cleanup depends on 075's container naming/ownership. No safe parallelism — a
   second concurrent editor corrupts the same ~128 KB module.

2. **077 → 078 strictly serial.** Both edit
   `tests/dashboard_packages/theiss_v2_live_fixture.py` and its test module; 078 is
   077's `blocked_by` and 078's generation binding **consumes the interval 077
   derives** (binding after derivation avoids re-deriving the interval on the wrong
   generation — audit-075-080 §6, ADVISORY). 078 additionally edits
   `theiss_v2_live_checks.py` and its test module, so 078 must not interleave with
   077.

3. **080 runs after 073 and can sit anywhere before 079.** It shares **no file** with
   the role chain (`theiss_installed_release_check.py`) or the presentation chain
   (`theiss_v2_live_fixture.py` / `theiss_v2_live_checks.py`); its only shared
   resource is `docs/06-backend/testing.md` and the single implementor slot
   (audit-075-080 §5). Placing it **before 079** keeps the two long chains from
   overlapping with the verification window and lets the sizing evidence land while
   the presentation handoff is being proven (audit-075-080 §3).

4. **079 last.** It is the verification task for 074/077/078 (`verifies:`), so it
   must run on the **repaired** handoff. Its disposable-Compose / real-service proof
   should not contend with an implementor's in-container pytest runs, and it drives
   the runbook 080 finished landing into `docs/06-backend/testing.md`
   (audit-075-080 §3.4).

5. **Doc serialization.** `docs/06-backend/testing.md` is edited by **077, 078 and
   080** (and referenced by 079). Run them in the order above so each lands its own
   paragraph; never interleave two tasks' edits to that file (audit-075-080 §3.5,
   §5).

(The alternative placement of 080 first is dependency-legal — it is the shortest
chain and needs only 073 — but ordering it after the two implementation chains keeps
each long file's edit sessions contiguous per chain and holds the shared doc's edits
in wave order; audit-075-080 §3.)

### 2.2 Shared-file serialization table

| Shared file | Tasks | Consequence |
|---|---|---|
| `tests/dashboard_packages/theiss_installed_release_check.py` | **075, 076** | Strict serial 075 → 076 (076 is 075's `blocked_by`; both add container/volume lifecycle). |
| `tests/dashboard_packages/test_theiss_installed_release_check.py` | **075, 076** | Same serialization; one implementor. |
| `tests/dashboard_packages/theiss_v2_live_fixture.py` | **077, 078** | Strict serial 077 → 078. |
| `tests/dashboard_packages/test_theiss_v2_live_fixture.py` | **077, 078** | Same serialization. |
| `tests/dashboard_packages/theiss_v2_live_checks.py` | **078** only | 077 reads the probe contract but edits it via the fixture; 078 edits the probe itself. |
| `tests/dashboard_packages/test_theiss_v2_live_checks.py` | **078** only | Only 078 edits it (079 does not edit tests). |
| `tests/dashboard_packages/theiss_sizing_cli.py` | **080** only | No overlap with the role/presentation chains; shares the 072–073 DONE file history. |
| `tests/dashboard_packages/test_theiss_sizing_cli.py` | **080** only | Same. |
| `docs/06-backend/testing.md` | **077, 078, 080** (+ 079 references it) | Serialize doc edits in wave order 077 → 078 → 080; never interleave. |
| `tests/dashboard_packages/fixtures/theiss_frozen_v1/**` | **077, 078** (read) | Operator/committed frozen V1 resource; read-only. |

No task in this batch edits `src/mkobi/**` or the frontend; all work is additive to
`tests/dashboard_packages/**` plus the one shared doc.

---

## 3. Per-task semantic breakdown

Every task below has `status: pending` for this roadmap's purposes. (Notation
alignment with audit-075-080 §2: status is the code state after this batch's
predecessors land, not the YAML's current `blocked`/`pending` flag; the YAML flags
stay the SSOT.)

### 075 — Stop and verify owned role containers at the run deadline
- **Roadmap status:** `pending` · **Risk:** high · **Complexity:** complex
- **Dependencies:** 069 (`DONE`). No external gate. Startable now.
- **Files:** `tests/dashboard_packages/theiss_installed_release_check.py`
  (functions/anchors: `role_run_command`, `probe_role` / `collect_role_evidence`,
  `run_subprocess`, `_probe_pair`, `run_role_parity`, and the ownership-label
  constants near `ROLE_INTERPRETER` / `ROLE_SCRIPT` / `ROLE_TIMEOUT_S`),
  `tests/dashboard_packages/test_theiss_installed_release_check.py`.
- **Defect (verified):** `role_run_command` builds `docker run --rm --network …
  --entrypoint …` with **no `--name` and no `--label`** anywhere in the module;
  `run_subprocess` returns `returncode=124, timed_out=True` on `TimeoutExpired`
  without touching the container; the 069 A-2 cleanup removes only *handshake files*
  and never a container (audit-075-080 §1.1, §6 MANDATORY).
- **Acceptance-critical behaviors:**
  - Give each role container a **unique run-scoped name + ownership labels derived
    from the validated run UUID**.
  - Keep the **paired launch and one shared deadline** from 069.
  - On refusal or timeout explicitly **stop only the proven owned role containers**
    and verify their **terminal state within a finite cleanup allowance**.
  - Keep the **credential snapshot until both Docker consumers have settled**.
  - Do **not** treat a client-process timeout or `--rm` as container exit; return a
    **typed sanitized outcome** if ownership or cleanup cannot be proved; failed
    cleanup must never yield `parity_ok`.
- **Test intents (behaviour/integration only):**
  - **(T1)** The **actual operator path** (`run_role_parity`) with disposable
    containers: a **deliberately blocked role** is stopped at the bound, **neither
    owned container remains active**, and an **unrelated sentinel container is
    untouched**.
  - **(T2)** The **normal paired handshake still passes** on the operator path.
  - **(T3)** A **failed-cleanup / ownership-unprovable** case returns a typed
    sanitized refusal and **cannot** report `parity_ok`.
- **Verification command:**
  `.\Makefile.ps1 test-select tests/dashboard_packages/test_theiss_installed_release_check.py -q --no-cov`
  plus the disposable-container lifecycle proof (§5).

### 076 — Clean failed role handshakes on owned named volumes
- **Roadmap status:** `pending` · **Risk:** high · **Complexity:** complex
- **Dependencies:** 075 (`blocked_by` + `depends_on`).
- **Files:** `theiss_installed_release_check.py` (functions/anchors:
  `_remove_current_handshake`, `role_run_command` volume-mount construction,
  `_OWNED_VOLUME` guard, `BatchStaging` usage, plus a new bounded cleanup-container
  helper), `test_theiss_installed_release_check.py`.
- **Defect (verified):** `_remove_current_handshake` returns **immediately** when the
  staging source is not an absolute host path
  (`if not os.path.isabs(staging_source): return`), so a **named volume** (matching
  `_OWNED_VOLUME`) can never be cleaned from the host; on a failed handshake the
  challenge/response can survive on the named volume, and there is no "typed cleanup
  failure" surface (audit-075-080 §1.1, §6 MANDATORY).
- **Acceptance-critical behaviors:**
  - After 075 settles both roles, clean the two run-owned handshake references using
    the **existing `BatchStaging` boundary**.
  - For an **approved named volume**, use **one bounded offline cleanup container**
    with the **exact volume and run UUID**; for a **bind path**, retain the guarded
    cleanup.
  - Verify the **exact probe files are absent**; keep **unrelated files, namespaces
    and the volume itself intact**; surface a **typed cleanup failure** rather than
    assuming absence.
  - **Never remove the named volume** (`docker volume rm` is forbidden by the AC).
- **Test intents (behaviour/integration only):**
  - **(T1)** Disposable **named-volume success / peer-refusal / timeout** cases leave
    **no current challenge or response**.
  - **(T2)** A **different namespace's sentinel remains unchanged**.
  - **(T3)** **No Docker volume is removed** (the disposable volume survives).
  - **(T4)** A **typed cleanup failure** is surfaced when removal cannot be
    proved.
- **Verification command:**
  `.\Makefile.ps1 test-select tests/dashboard_packages/test_theiss_installed_release_check.py -q --no-cov`
  plus the disposable named-volume failure-path proof (§5).

### 077 — Derive the secondary budget from observed scoped rows
- **Roadmap status:** `pending` · **Risk:** high · **Complexity:** complex
- **Dependencies:** 074 (`DONE`). Startable now.
- **Files:** `tests/dashboard_packages/theiss_v2_live_fixture.py` (functions/anchors:
  `prepare_presentation_fixture`, `_budget_contract`, `_budget_document`,
  `_preconditions_problems`, `_market_expected`, `PAGING_LABEL_COUNT`,
  `GEOMETRY_POINTS`, the runbook writer), `tests/dashboard_packages/test_theiss_v2_live_fixture.py`,
  `docs/06-backend/testing.md`.
- **Defect (verified):** `_budget_contract`/`_budget_document` publish the **packaged
  defaults** (20 000 / 2 000) plus `market`/`paging`/`geometry` counts — entity,
  paging and geometry counts, **not** the observed returned-row totals of the
  market/structure request pairs the probe actually sends (`_probe_independent_budgets`
  via `_budget_body`); the handoff records no observed returned-row totals and derives
  no finite integer limit (audit-075-080 §1.2, §6 MANDATORY; source plan 36 "Next
  batch"/077).
- **Acceptance-critical behaviors:**
  - Calibrate on the **published secondary fixture** under **generous limits**, using
    the **existing probe request bodies** (`_budget_body` / `_scoped_body`).
  - Validate **exact chart sets**, **identical filter context and generation**,
    **complete results**, and **observed returned-row totals**.
  - Derive a **finite integer `max_rows_total` ≥ the larger scoped total and < the
    complete combined total**, and a **per-graph minimum** from the observed largest
    chart.
  - **Refuse when no interval exists.**
  - Write the **measured bounds + exact config and restart steps** to the handoff.
- **Test intents (behaviour/integration only):**
  - **(T1)** A **captured multi-row answer fixture** produces the required interval
    (derived, not hard-coded).
  - **(T2)** A **partial / stale / duplicate / wrong-context** scoped result **cannot
    certify** a budget.
  - **(T3)** A **synthetic live recheck** shows **each scoped request succeeds** and
    the **combined request hits its output limit**.
- **Verification command:**
  `.\Makefile.ps1 test-select tests/dashboard_packages/test_theiss_v2_live_fixture.py tests/dashboard_packages/test_theiss_v2_live_checks.py -q --no-cov`
  plus a synthetic in-container capture on an isolated synthetic secondary (§5, §6).

### 078 — Bind the presentation handoff to actual V1 and V2 roles
- **Roadmap status:** `pending` · **Risk:** high · **Complexity:** complex
- **Dependencies:** 077 (`blocked_by` + `depends_on`).
- **Files:** `theiss_v2_live_fixture.py` (functions/anchors: `_dashboard_binding`,
  the generation-binding builder, `_preconditions_*`, the runbook generator),
  `theiss_v2_live_checks.py` (functions/anchors: `_probe_v1`,
  `_probe_independent_budgets`, `_budget_body`, `_filter_context`,
  `_require_scoped_chart_set`), `test_theiss_v2_live_fixture.py`,
  `test_theiss_v2_live_checks.py`, `docs/06-backend/testing.md`.
- **Defect (verified):** staged `v1_retained` is `empty`
  (`published_revision=None`) built from the primary's generation and carries the
  (primary/primary-origin) fingerprint; the low-budget role gets
  `dict(generation)` = the primary's bound generation; `_probe_v1` accepts an
  empty/None-charts-only response (`[]` passes) and checks **no generation**;
  `_budget_body`/`_filter_context` carry the **primary's** generation to the
  secondary's read (audit-075-080 §1.2, §6 MANDATORY).
- **Acceptance-critical behaviors:**
  - Record **separately**: the **observed retained published V1 generation**, the
    **primary's empty precondition + expected first publication**, and the
    **secondary's observed published V2 generation**.
  - Validate the **frozen V1 definition identity** against the already-pinned V1
    resource (`FROZEN_V1_REVISION` / `V1_RESOURCE_DIR`) and **require usable V1
    chart results without V2-only fields**.
  - Use the **secondary's own generation** for calibration and low-budget requests.
  - Keep **public API parity**; refuse **aliased roles**, a **republished V1
    binding** or a **mismatched generation before fixture writes**.
  - Render an **executable, shell-quoted probe invocation** from the accepted
    handoff.
- **Test intents (behaviour/integration only):**
  - **(T1)** Tests **reject an empty V1 dashboard** and a **V2 fingerprint in the V1
    role**.
  - **(T2)** **Distinct primary and secondary publication revisions** are handled
    correctly (no generation aliasing).
  - **(T3)** The **normal primary batch still follows the current public flow**.
- **Verification command:**
  `.\Makefile.ps1 test-select tests/dashboard_packages/test_theiss_v2_live_fixture.py tests/dashboard_packages/test_theiss_v2_live_checks.py -q --no-cov`
  (Linux project test environment).

### 080 — Record container memory high-water with sizing evidence
- **Roadmap status:** `pending` · **Risk:** medium–high · **Complexity:** complex
  (not simple: a second, post-run cgroup read distinct from the pre-run
  `observe_container`, plus schema/typed-absence changes — audit-075-080 §2/080)
- **Dependencies:** 073 (`DONE`). Startable now.
- **Files:** `tests/dashboard_packages/theiss_sizing_cli.py` (functions/anchors:
  `ObservedEnvelope`, `observe_container`, `_cgroup_file`, `_run_evidence`,
  `_envelope_problems`, the evidence schema/adapter block),
  `tests/dashboard_packages/test_theiss_sizing_cli.py`, `docs/06-backend/testing.md`.
- **Defect (verified):** no `memory.peak`/`memory.swap.peak` read exists anywhere in
  `tests/dashboard_packages/**`; `ObservedEnvelope`/`observe_container` record
  **caps** only (`cpu_quota`, `memory_bytes` from `memory.max`, `swap_bytes` from
  `memory.swap.max`, `scratch_bytes` from `statvfs`, `scratch_backing`), and the
  evidence records process RSS + scratch high-water inside the `report.adapter`
  block, **not** as a cgroup counter (audit-075-080 §1.3, §6 MANDATORY).
- **Acceptance-critical behaviors:**
  - Read the **owned process cgroup's `memory.peak`** (and the available **swap
    peak**) **at completion** (a second read after the run, distinct from the pre-run
    `observe_container`).
  - Keep **process RSS**, **scratch high-water**, **scratch backing** and the
    **cgroup counters** as **distinct** fields.
  - Record **typed absence** for unsupported counters.
  - **Preserve non-approval state** and the existing **envelope / cleanup /
    hard-kill refusal semantics**.
  - Document how Codex uses the observed cgroup high-water + scratch backing for
    headroom.
- **Test intents (behaviour/integration only):**
  - **(T1)** Focused tests show the **container high-water is retained independently**
    of process RSS and scratch size (distinct fields, not conflated).
  - **(T2)** A **disposable cgroup-v2 synthetic run** records a **real peak or an
    explicit unavailable result** (typed absence).
- **Verification command:**
  `.\Makefile.ps1 test-select tests/dashboard_packages/test_theiss_sizing_cli.py -q --no-cov`
  plus the documented bounded synthetic Linux invocation (§5).

### 079 — Verify the full synthetic presentation handoff on owned services
- **Roadmap status:** `pending` · **Risk:** high · **Complexity:** complex
- **Dependencies:** 074 + 078 (`blocked_by` 078); `verifies: [074, 077, 078]`.
- **Files:** **none** — verification-only. It executes the generated probe command on
  an owned disposable Compose project and edits **no** file except its DONE move.
- **Defect (context, source plan 36 "Next batch"/079):** the earlier Compose render
  could verify structure but could not prove seeding or successful live requests
  (audit-075-080 §2/079).
- **Acceptance-critical behaviors (the executed proof):**
  - Use an **explicitly owned disposable Compose project**, **pinned candidate**,
    **distinct local origins**, **distinct PostgreSQL and Redis namespaces**, and
    **bounded worker and staging settings**; verify those identities **before**
    synthetic fixture writes.
  - Publish the **frozen V1** fixture and retain its binding, **seed and calibrate
    the secondary**, **leave the primary empty** for the probe's own public
    publication, then run the **generated** probe command with synthetic credentials
    **kept out of evidence**.
  - Record the **sanitized verdict**, exact **candidate**, **role fingerprints**,
    **generations**, **scoped + combined rows**, and **cleanup**; return the **first
    failed stage** on any refusal.
  - Clean up **only** the disposable project's owned resources; preserve other
    databases, services and volumes.
  - **Live browser acceptance stays with Codex.**
- **Test intents:** **none new** — this is a *verification* task; its assertions live
  in the probe it drives (077/078). Its deliverable is the executed, sanitized proof;
  on failure keep `G-PRESENTATION` open with sanitized failed-stage evidence.
- **Verification command:** the executed handoff (§5).

---

## 4. Test requirements — false-green traps

Every new test below **must fail against the pre-fix behaviour**. The traps listed
are the ways a naive test would falsely pass (extended from plans 33 §4 / 35 §4).

| Task | Exact acceptance property | False-green traps (must NOT pass) |
|---|---|---|
| **075** | Operator path with disposable containers: a blocked role is stopped at the bound, neither owned container remains active, an unrelated sentinel is untouched; the normal paired handshake still passes; failed cleanup cannot yield `parity_ok`. | (a) exercising the handshake **helper** rather than `run_role_parity` (the operator path); (b) asserting internal call counts / `docker stop` was *called* instead of proving the **container is gone / terminal**; (c) a "timeout" test that leaves the owned probe running (treating client timeout or `--rm` as exit); (d) a too-broad `docker stop` that would touch an unrelated container (no sentinel); (e) a `parity_ok` path reachable when cleanup was not proved. |
| **076** | Disposable named-volume success / peer-refusal / timeout leave no current challenge/response; a different namespace's sentinel is unchanged; no volume removed; typed cleanup failure surfaced. | (a) a test that only exercises the **bind-path** cleanup (already passing) and never the named-volume branch; (b) asserting the helper "ran" but not that the **exact probe files are absent**; (c) removing/asserting on the wrong namespace, so a broader delete would still pass; (d) letting a `docker volume rm` slip (must assert the disposable volume survives); (e) assuming absence instead of a typed failure when removal cannot be proved. |
| **077** | A captured multi-row fixture yields a **derived** interval from observed totals; partial/stale/duplicate/wrong-context results cannot certify a budget; synthetic recheck shows each scoped request succeeds and the combined hits its limit. | (a) a hard-coded `max_rows_total` (the packaged default) instead of one **derived** from observed totals; (b) a fixture without multi-row charts, so the interval is trivially satisfiable; (c) a "stale/duplicate" test that never varies the request context or generation; (d) asserting the interval is *computed* but not that an **impossible interval refuses**; (e) re-using the primary generation so the observed totals are the wrong set. |
| **078** | Empty V1 dashboard and a V2 fingerprint in the V1 role are rejected; distinct primary/secondary publication revisions handled correctly; the normal primary batch follows the public flow. | (a) a V1 probe that still accepts `charts == []` (empty passes); (b) checking `entity_scope`/`charts is None` only, never the **generation**; (c) low-budget/calibration requests still carrying the **primary's** generation; (d) a "distinct revisions" test that aliases the two roles (same `dict(generation)`); (e) breaking **public API parity** to make the new assertions pass. |
| **080** | Container high-water is retained **independently** of process RSS and scratch size; a disposable cgroup-v2 synthetic run records a **real peak or explicit unavailable** result. | (a) recording a **cap** (`memory.max`) or re-using the pre-run `observe_container` value as the "peak"; (b) conflating the cgroup high-water with process RSS/scratch high-water; (c) asserting a number on a host where `memory.peak` is absent without a typed-absence branch; (d) changing the envelope / cleanup / hard-kill semantics to force a peak; (e) a synthetic run that never actually allocates, so "peak" is meaningless. |
| **079** | (Executed verification, not a unit test) the public HTTP probe passes across the two origins with a usable retained V1 response, a real primary publication and the calibrated secondary row-limit behaviour; only the disposable project's resources are cleaned up. | (a) a "verification" that only renders Compose (structure) without seeding/requests; (b) leaving synthetic credentials in evidence; (c) mutating the running `mkobi`/`mkobi-test` projects or volumes; (d) claiming browser acceptance that is Codex's; (e) leaving resources behind instead of proving owned-only cleanup. |

Cross-cutting: never distort `src/mkobi/**` to make a test pass. Any in-container
mutation experiment copies to `/tmp`, never runs against the bind-mounted `/app`
(validation-048-058 W-8 incident).

---

## 5. Verification commands (per task)

All Python commands run **in-container**; the test stack is **UP** for this session.
Prepend `.\Makefile.ps1 test-up` once if it is not.

**Hard rule — never mutate the running `mkobi` / `mkobi-test` projects or their
volumes.** Every container/volume/Compose proof below uses a **disposable** project
(`-p mkobi-…`-scoped disposable), a **disposable named container**, or a
**disposable named volume**, and removes **only** what it created. `docker volume rm`
is forbidden on any pre-existing volume (`mkobi-test_pytest-tmp`,
`mkobi-test_test_postgres_data`, `mkobi-test_test_redis_data`, `mkobi_app_data`,
`mkobi_frontend_vite_cache`, `mkobi_postgres_data`, `mkobi_redis_data`,
`mkobi_frontend_*`, etc. — audit-075-080 §4).

```powershell
# 075 — installed verifier focused tests + disposable-container lifecycle proof
.\Makefile.ps1 test-select tests/dashboard_packages/test_theiss_installed_release_check.py -q --no-cov
#   075 additionally (disposable containers): run the operator path with a
#   deliberately blocked role; prove it is stopped at the bound, no owned container
#   remains active, and an unrelated sentinel container is untouched. Remove only the
#   containers this proof created; never touch mkobi / mkobi-test.

# 076 — installed verifier focused tests + disposable named-volume failure-path proof
.\Makefile.ps1 test-select tests/dashboard_packages/test_theiss_installed_release_check.py -q --no-cov
#   076 additionally (disposable named volume): success / peer-refusal / timeout
#   cases leave no current challenge/response; a different-namespace sentinel is
#   unchanged; no volume is removed. Create and use the proof's OWN disposable
#   volume; never remove mkobi-test_* / mkobi_* volumes.

# 077 — fixture + probe tests, then a synthetic in-container capture on an isolated
#       synthetic secondary
.\Makefile.ps1 test-select tests/dashboard_packages/test_theiss_v2_live_fixture.py tests/dashboard_packages/test_theiss_v2_live_checks.py -q --no-cov

# 078 — fixture + live-probe tests (Linux project test environment)
.\Makefile.ps1 test-select tests/dashboard_packages/test_theiss_v2_live_fixture.py tests/dashboard_packages/test_theiss_v2_live_checks.py -q --no-cov

# 080 — focused sizing evidence tests + the bounded synthetic Linux invocation
.\Makefile.ps1 test-select tests/dashboard_packages/test_theiss_sizing_cli.py -q --no-cov
#   080 additionally (disposable plugin/cgroup-v2 synthetic container): the documented
#   bounded synthetic run records a real cgroup memory high-water or an explicit
#   unavailable result (docs/06-backend/testing.md).

# 079 — the executed handoff (verification task; no file edits beyond the DONE move)
#   Prepare with prepare_presentation_fixture on an EXPLICITLY OWNED DISPOSABLE Compose
#   project (distinct DB/Redis namespaces), then run the GENERATED probe command;
#   record the sanitized verdict + cleanup; remove only the disposable project.
```

`--no-cov` is defensive only: `pyproject.toml` `addopts` sets `--cov-fail-under=65`
with no `--cov=`, so the floor is inert for `test`/`test-select` (audit-075-080 §4).

---

## 6. Agent notes

### 6.1 Auditor

Done — `.ai/tmp/audit-075-080.md` (Signed: Auditor, HEAD `37994b84`). It **proved**,
at HEAD, that all six defects are real and unfixed:

- 075: `role_run_command` emits `docker run --rm` with **no `--name`/`--label`**;
  `run_subprocess` returns on `TimeoutExpired` without touching the container — no
  container lifecycle tracking exists (§1.1, §6 MANDATORY).
- 076: `_remove_current_handshake` early-returns for any non-absolute staging
  source, so a named volume is never cleaned from the host; no typed cleanup-failure
  surface exists (§1.1, §6 MANDATORY).
- 077: the handoff `budget` publishes the packaged defaults 20 000 / 2 000 plus
  market/paging/geometry counts, not the observed totals the probe's request pair
  returns (§1.2, §6 MANDATORY).
- 078: `v1_retained` is `empty` and carries the primary/primary-origin generation;
  the low-budget role uses the same bound generation; `_probe_v1` accepts an empty
  response and checks no generation; `_budget_body`/`_filter_context` carry the
  primary's generation to the secondary (§1.2, §6 MANDATORY).
- 080: no `memory.peak`/`memory.swap.peak` read exists; `ObservedEnvelope` /
  `observe_container` record caps only (§1.3, §6 MANDATORY).

### 6.2 Implementor

One, strict serial, waves `075 → 076 → 077 → 078 → 080 → 079`; one commit per task
plus the `todo/*.yaml` → `done/*_DONE.yaml` move. Never run 075–076 concurrently
(shared verifier module **and** its test); never 077–078 concurrently (shared
fixture **and** its test); serialize `docs/06-backend/testing.md` edits across
**077 → 078 → 080**; 079 edits **no** file except its DONE move.

### 6.3 Researcher — per task

- **075 — not required (narrow question stays in-task).** Per plan 33 **Tech-Lead
  decision 3** ("064 research — IN-TASK, NO RESEARCHER": narrow Docker/cgroup
  questions are resolved by the implementor against the installed engine during the
  task, and the implementor stops and reports `IMPLEMENTATION_BLOCKED` with evidence
  rather than documenting something unenforceable), the open point — *how to identify
  and stop only the containers this run started when the `docker run` client may be
  killed, under Docker 29.9.2* — is resolved **in-task** (a unique `--name` + a
  `docker inspect`/`docker stop` on that name; the CLI/daemon split and `--rm`/timeout
  interaction is the one genuinely open point — audit-075-080 §2/075).
- **076 — not required (narrow question stays in-task).** Same plan-33 decision 3
  ruling (audit-075-080 §2/076 explicitly mirrors the 073 "in-task, no Researcher"
  ruling): the implementor resolves the minimal bounded one-shot cleanup container
  (image, mount syntax, offline network, non-root, read-only inputs) **in-task**.
- **080 — not required (narrow question stays in-task).** Same plan-33 decision 3
  ruling (audit-075-080 §2/080): whether `memory.peak`/`memory.swap.peak` are present
  for a container cgroup on engine 29.9.2 / cgroup v2, whether they reset per
  container, and what "typed absence" looks like when the file is missing **vs.**
  `max`, are resolved **in-task** by the implementor.
- **077 — narrow research; resolved in-tree + synthetic, no live Research agent.**
  The audit names a "narrow research" question: *what are the exact request bodies
  the probe sends for the market and structure scopes (chart ids, filter context,
  `expected_generation`, `profile_year`) and what returned-row counts do they
  produce against the published secondary fixture?* That is answerable from
  `_scoped_body` / `_budget_body` / `_filter_context` **in-tree**, and the *numbers*
  come from a **synthetic** fixture the implementor authors and runs **offline /
  in-container** — **not** from a live capture of a real target. If a live capture is
  ever needed, the implementor must make it **synthetic and offline**; a **real**
  capture stays **Codex-owned** (candidate/data authorization).
- **078 — narrow research; same ruling as 077.** The audit names the open point: *how
  the V2 generation of the secondary target is observed from the running API (which
  endpoint/field carries `published_revision`/`reset_epoch`/`definition_revision`/
  `fingerprint`)*. The fixture already has `_query` + `_observed_generation`; the
  implementor resolves the capture shape against the **synthetic** secondary in
  `test_theiss_v2_live_*` and Tree request bodies. A **real** capture stays
  **Codex-owned**; the implementor's version must be **synthetic and offline**.
- **079 — not required.** The preconditions and probe contract are fixed by 077/078
  (audit-075-080 §2/079).

### 6.4 Validator — required

- **After the role chain (075–076)** — one validation run on the focused selection
  plus the disposable-container lifecycle proof (075) and the disposable
  named-volume failure-path proof (076).
- **After the presentation chain (077–078)** — one validation run plus the synthetic
  scoped-row capture/interval derivation (077) and the generation-binding rejection
  cases (078).
- **After 080** — one validation run plus the bounded synthetic Linux
  high-water/unavailable demonstration.
- **Batch validation** — the six tasks' §3 acceptance behaviors on one frozen tree,
  with the stability-sensitive lifecycle/sizing properties run **twice** where
  applicable. The validator may not edit tests or production code; it reports and
  returns the task to rework on failure.

---

## 7. Risks and cross-task conflicts

### 7.1 Shared files (serialization hazards)

| File | Tasks | Consequence |
|---|---|---|
| `theiss_installed_release_check.py` | 075, 076 | Strict serial 075 → 076; one implementor. A second concurrent editor corrupts the same ~128 KB module. |
| `test_theiss_installed_release_check.py` | 075, 076 | Same serialization. |
| `theiss_v2_live_fixture.py` | 077, 078 | Strict serial 077 → 078. |
| `test_theiss_v2_live_fixture.py` | 077, 078 | Same serialization. |
| `theiss_v2_live_checks.py` | 078 only | 077 reads the probe contract via the fixture; 078 edits the probe itself. |
| `test_theiss_v2_live_checks.py` | 078 only | Only 078 edits it (079 does not edit tests). |
| `theiss_sizing_cli.py` | 080 only | No overlap with the role/presentation chains. |
| `test_theiss_sizing_cli.py` | 080 only | Same. |
| `docs/06-backend/testing.md` | **077, 078, 080** (+ 079 references it) | **Serialize doc edits in wave order 077 → 078 → 080; never interleave.** |
| `tests/dashboard_packages/fixtures/theiss_frozen_v1/**` | 077, 078 (read) | Operator/committed frozen V1 resource; read-only. |

### 7.2 Task-specific risks

- **075 — active-probe leakage / over-broad stop.** A wrong bound leaks an active
  probe container or leaves a stale challenge; a too-broad `docker stop` could touch
  an unrelated container (the AC demands an untouched sentinel). It also changes the
  operator command's argv, which `test_role_commands_are_ready_for_the_codex_owned_run`
  and the 067 wiring pin (audit-075-080 §2/075).
- **076 — shared-volume over-delete / stale challenge.** A too-broad cleanup could
  delete unrelated staging data on a shared owned volume; a failure to clean leaves a
  stale challenge a later run could answer. `docker volume rm` is **forbidden** by the
  AC; the volume and unrelated namespaces must survive.
- **077 — wrong interval.** A wrong interval either lets a scoped read trip the limit
  (false failure) or lets the combined read pass (false green). The calibration
  touches `prepare_presentation_fixture`, `_budget_contract`/`_budget_document`,
  `_preconditions_problems` and the runbook.
- **078 — generation aliasing / empty V1 acceptance.** A mistake could let an empty
  V1 dashboard pass or silently swap generations; public API parity must stay intact.
  Both the fixture (generation binding, `_dashboard_binding`, `_preconditions_*`,
  runbook) and the probe (`_probe_v1`, `_budget_body`/`_filter_context`) change.
- **080 — `memory.peak` availability is a host/engine property.** The cgroup v2 file
  may be absent; recording it wrong could mislead the sizing decision. `_run_evidence`,
  `ObservedEnvelope` and the evidence schema all change; the envelope / cleanup /
  hard-kill semantics must not move.
- **079 — ownership bound / real services.** Real services and real (synthetic) data;
  a wrong ownership bound could leak resources into another namespace. The prior
  Compose render only proved structure, not seeding/requests (source plan 36 line 26);
  079 must run on an **owned disposable** project only.

### 7.3 Cross-task conflict summary

- **Role chain (075–076):** one file + one test; strictly serial.
- **Presentation chain (077–078):** one fixture + its test + the probe + its test;
  strictly serial.
- **No interleaving across chains or with 080.** With one implementor, interleaving
  only reorders waves without gaining parallelism; keep the linear order for clean
  per-chain validation boundaries (§6).
- **`docs/06-backend/testing.md`** is the only file with cross-chain interest
  (077/078/080); the linear wave order makes its edits strictly sequential.
- **079 makes no file edits except its DONE move.** It executes the prepared handoff
  and records evidence; it must not be turned into an edit task.

### 7.4 Codex-gated tasks — acknowledged, out of scope

Per audit-075-080 §1–§3 and source plan 36 "Gate decisions", the following are
**blocked on external gates** and are **not** implemented this session. Recorded so
their ordering consequences are not lost (see §1 "Out of scope"):

| Task | Gate | Blocker cited |
|---|---|---|
| 045 | `G-B07` | Pinned candidate, authorized environment, lock-verified offline wheelhouse (source plan 36). |
| 046 | `G-INSTALLED` | Passing 045 evidence + 075–076 + actual paired role run. |
| 047 | `G-SIZING` | `G-INSTALLED` + 080 + complete bounded preparation over the 35 inputs (inventory present). |
| 028 | `G-FINAL` | Approved sizing, real-data checks, release docs, independent quality acceptance. |
| 059 | Codex quality gate | Two full backend + frontend runs on one candidate (source plan 36 "059 execution record"). |

External verification chain (after this batch lands, Codex-owned):
`075–076 → [G-INSTALLED] → 046` and `080 + [G-INSTALLED] → 047 → [G-SIZING] → 028`;
`077–078 → 079 → [G-PRESENTATION] → browser matrix → 059`.

---

## 8. Status ledger

| Task | Source defect (verified) | Predecessor | Roadmap status |
|---|---|---|---|
| 075 | `role_run_command` unnamed/unlabelled containers; timeout leaves the container (audit §1.1, §2/075) | 069 (`DONE`) | `done` (`84b67e30`) |
| 076 | `_remove_current_handshake` early-returns for a named volume (audit §1.1, §2/076) | 075 | `done` (`a973498b`) |
| 077 | handoff publishes packaged defaults, not observed scoped totals (audit §1.2, §2/077) | 074 (`DONE`) | `done` (`f42a3a66`, `81d5c3df`) |
| 078 | empty V1 role carries the V2/primary generation; probe accepts empty; secondary uses the primary generation (audit §1.2, §2/078) | 077 | `done` (`3b12edee`, `9f709440`, `751b5604`, `7d12d6df`) |
| 080 | no `memory.peak`/`memory.swap.peak` read; caps only (audit §1.3, §2/080) | 073 (`DONE`) | `done` (`ac47edbe`) |
| 079 | earlier Compose render proved structure, not seeding/requests (source plan 36; audit §2/079) | 074, 078 | `done` (`142012ce`) |

**Externally blocked and out of scope:** 028, 045, 046, 047, 059 (§7.4).

---

## 9. Progress log

> Append progress + signed agent findings here. The Tech Lead appends below this
> line; do not rewrite earlier entries.

<!-- Planner seeded this section; entries appended by the Tech Lead / Validator go below. -->

### Batch implementation — Tech Lead, 2026-11-09

All six tasks implemented in the roadmap order, one implementor at a time, one scoped
conventional commit per task.

| Task | Commit(s) | Outcome |
|---|---|---|
| 075 | `84b67e30` | Role containers get a run-scoped name + ownership labels from the validated run UUID; a shared deadline stops only the proven-owned pair and proves terminal state; real daemon proof (blocked role stopped, sentinel untouched) |
| 076 | `a973498b` | Bounded offline cleanup container mounts the owned named volume and removes only this run's handshake pair via `BatchStaging`; typed `handshake_cleanup_failed`; volume never removed |
| 077 | `f42a3a66`, `81d5c3df` | Row budget derived from observed scoped totals (28 < 42 combined on the shipped fixture, 42/15 on the live run) instead of the packaged 20000/2000; combined capture accepts a running-total limited read |
| 078 | `3b12edee`, `9f709440`, `751b5604`, `7d12d6df` | Three distinct role generations recorded and verified; V1 probe requires usable rows and its own generation; secondary requests use the secondary's generation; executable probe invocation |
| 080 | `ac47edbe` | `memory.peak`/`memory.swap.peak` read after the run as distinct sizing evidence with typed absence; real run recorded 71,032,832 B peak vs 33,316,864 B process RSS |
| 079 | `142012ce` | Executed handoff on an owned disposable stack: generated probe passed all 16 steps, primary rev 1, V1 rev 1, secondary rev 2, combined limited at 45 |

**Findings during the batch (079 drove four probe fixes at their source):**

1. `81d5c3df` — the combined-capture contract required `total_returned_rows == 0`, which a
   server enforcing a running row budget can never produce; it now requires a proper prefix
   of the complete combined set.
2. `9f709440` — options discovery omitted `entity_scope`, which an `entity_scope_v2` package
   refuses with 422 on every request (`dashboard_query_service._validate_entity_request`).
3. `751b5604` — options discovery was scoped to the market category; the paging expectation
   is the paging category (`total_count 201`, vs 6).
4. `7d12d6df` — the `if __name__ == "__main__"` guard preceded six definitions the probe
   uses, so `python -m` failed with `NameError: _budget_body_from`; the guard is now the last
   top-level statement, with an AST regression test.

Each defect was found on a real disposable stack, not in a unit test, and each was fixed
with a behaviour test that would have caught it. Environment: every disposable project was
torn down; the `mkobi` and `mkobi-test` stacks stayed up and untouched throughout.

**Process anomaly:** several implementor runs returned truncated or malformed results
(078 twice, the 077 combined-capture fix, the guard move). Each was resumed in the same
session, and the Tech Lead verified the resulting diff, checks and commit scope directly —
including correcting a lost indentation in the moved `__main__` guard body.

### Validation and remediation — Tech Lead, 2026-11-09

- **Validator, pass 1** (`.ai/tmp/validate-075-080.md`): PASS WITH MINOR NOTES —
  436 passed / 1 skipped, ruff clean, mypy 6 errors (7 at base) → none introduced,
  no `src/mkobi/**` change, `docker volume rm` absent, no assertion relaxed by the four
  probe fixes. Notes W-1..W-8.
- **Remediation:** the Tech Lead removed the leftover `mkobi-079-probe_default` network
  (W-1, the only finding where recorded evidence disagreed with the host). Commit
  `828f035c` closed W-2..W-7: 080 high-water proof and 075/076 container proofs retained
  under `.ai/tmp/`, the 077 lead-in now says "properly-limited combined read", 077's
  `files:` completed, 078's follow-up commits recorded, and the 076 named-volume cleanup
  container is now settled through the same `ContainerLifecycle` (W-7) with three new
  red→green tests.
- **Validator, pass 2** (`.ai/tmp/validate-075-080-recheck.md`): **PASS WITH MINOR
  NOTES** — 439 passed / 1 skipped (the +3 is exactly the W-7 tests), ruff clean, mypy
  identical before/after, W-7 cannot stop a container it does not own and issues no
  volume verb, no 075–080 leftovers, both stacks healthy.
- **Final bookkeeping:** `3204e0d5` repairs the 078 completion record (a truncated
  scalar and three misattributed `responsible_fixes` descriptions), which was the last
  open documentation note.
- **Carried forward (non-blocking):** the container-level 075/076/080 proofs are
  recorded artifacts, not re-runnable scripts; the two harness modules keep 6
  pre-existing mypy errors outside the project's `mypy src/ alembic/env.py` gate.

**Freeze point:** the harness is ready for the Codex-owned `G-INSTALLED` (045 → 046),
`G-SIZING` (047 → 028) and `G-PRESENTATION` (browser matrix → 059) evidence.

Signed: Planner, 2026-11-09T18:00:31Z

— Planner
