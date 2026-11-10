# Plan 35 — Theiss harness hardening (tasks 069 → 074)

Owner: Planner (this document). The Implementor makes every code commit; this
roadmap sequences and sharpens 069–074 into a dependency-safe, single-implementor
execution order and records their external block. This roadmap adds **no new
requirement** and rewrites **no task file**; the task YAMLs under `.ai/tasks/todo/`
are the SSOT and the authoritative audit
`.ai/tmp/audit-028-074.md` (Signed: Auditor) supplies the verified defect evidence.

Reviewed candidate: branch `feat/react`, HEAD `efd83913`. Working tree dirty only in
`.ai/**` + `AGENTS.md` (other agents' files, per plan 33 §7). Docker server `29.9.2`
available; the `mkobi` dev stack is up (`mkobi-db-1` on `127.0.0.1:15432`); the test
stack was brought **UP** for this session (`.\Makefile.ps1 test-up`). Every Python
harness task in this batch runs **in-container**.

---

## 0. Rules for this batch

- **One Implementor at a time**, strict serial, one commit per task (harness/test
  module(s) + the task's own doc edit where listed) plus the task move
  `todo/*.yaml` → `done/*_DONE.yaml`. No `git add -A/.`; no reset/checkout/restore;
  no history rewrite; no push unless Codex asks.
- Python harness tasks (069–074) run **in-container** via
  `.\Makefile.ps1 test-select …` — the Windows host cannot run these modules
  (POSIX-only harness: `getrusage`, `/proc/self/status`, `libmagic` — plans 30 §7,
  33 §5).
- Constraints (non-negotiable): **no production change in `src/mkobi/**`** (harness
  tasks only touch `tests/dashboard_packages/**` plus their own doc paragraphs); no
  new `scripts/` directory — harness modules stay in `tests/dashboard_packages/`;
  English only; no `print()` (use `logging.getLogger(__name__)`); typed throughout
  (Pydantic v2 at boundaries); default test selection stays **offline / network-free**;
  `release` marker stays opt-in.
- Never distort production code to make a test pass (project rule 2). No test
  tautologies: every new test must fail against the pre-fix behaviour (see §4).
- Synthetic container proofs (069, 073, 074) use a **disposable** Compose project;
  the running `mkobi` / `mkobi-test` stacks and volumes stay untouched.

---

## 1. Objective and scope

**Done** for this batch means three independent hardening outcomes, none of which
touches production behaviour:

1. **A concurrency-correct, credential-confined, identity-complete installed role
   verifier (069–071).** The paired role probes start under one finite deadline
   instead of serially (`run_role_parity`); the role credential env file is parsed
   and restricted to the approved keys (currently `DATABASE__PASSWORD`) and passed
   through a private per-run snapshot; and the role preflight requires the complete
   pinned resource identity (including `manifest.json`) with typed refusals before
   any probe launches.
2. **A deadline-bounded, envelope-verified sizing CLI (072–073).** The cooperative
   deadline is constructed immediately after the manifest is accepted and applied
   to every chunk of input verification (including a growing source); and the real
   run binds and observes the approved CPU/memory/swap/scratch envelope, refusing
   unknown or larger bounds before hashing sources, with one runnable operator
   entry point.
3. **A reproducible V1/V2 presentation fixture handoff (074).** The offline
   generator and probe gain the smallest prepare/runbook support to stage the frozen
   V1 resource, the shipped V2 files, the empty V2 primary and the separately
   published V2 low-budget target in an operator-owned workspace, with verified
   retained-data and definition fingerprints.

**Out of scope (Codex-gated — no implementation this session).** Tasks **028, 045,
046, 047, 059** are blocked on external Codex-owned gates and are **not** part of
this batch's implementation. They are acknowledged in §7 so their ordering
consequences are not lost. Reasoning (audit §2, §3, §4):

- **028** — `blocked_by: [G-SIZING]`; `docker/docker-compose.b07.override.yml`
  does not exist and no approved bounds manifest is in the repo (audit §2/028,
  §4). The override file is itself an output of the gate; it must not be invented.
- **045** — `blocked_by: [G-B07]`; 065 (its code dependency) is delivered, but the
  Codex-authorized candidate ID/platform, operator-owned wheelhouse and pinned
  candidate revision are absent (audit §2/045). It is a *run*, not a code change.
- **046** — `blocked_by: ['045', '071']`; needs 045's report **and** the 069–071
  repairs (plan 34 line 12; audit §2/046).
- **047** — `blocked_by: ['073', G-INSTALLED]`; needs 073 landed and the installed
  gate passed, plus Codex run authorization and an owned candidate identity.
  Note (audit §2/047, §4, §6, MANDATORY): the 35-file inventory **is present**
  (`data/tmp_uploads/theiss/data/`, 35 files, 352 112 434 B) — the "absent locally"
  rationale is stale; authorization + owned identity are the real blockers.
- **059** — Codex-owned independent quality verification (two full backend and
  frontend runs on **one** candidate); all 12 predecessors are `done/` (audit
  §2/059, §3).

These five tasks gate on artifacts that do not exist in the repo; no harness work
in this batch can open them. Landing 069–073 first means a future external
candidate is verified against a **frozen** harness (audit §6, ADVISORY).

---

## 2. Execution order and dependency rationale

Dependency edges from the task YAMLs:

```
069 ← 067 (done)
070 ← 069            (depends_on + blocked_by)
071 ← 070            (depends_on + blocked_by)
072 ← 064 (done)
073 ← 072            (depends_on + blocked_by)
074 ← 057 (done)
```

Two independent chains plus one independent task. The repo rule allows **exactly
one implementor at a time**, so this is a **single linear sequence**:

```
Wave 1:  069   (role parity concurrency)
Wave 2:  070   (role credential env file)
Wave 3:  071   (installed artifact identity)
Wave 4:  072   (sizing preflight deadline)
Wave 5:  073   (sizing container envelope)
Wave 6:  074   (presentation fixture handoff)
```

**Recommended single linear order: `069 → 070 → 071 → 072 → 073 → 074`.**

### 2.1 Ordering justification

1. **069 → 070 → 071 strictly serial.** All three edit
   `tests/dashboard_packages/theiss_installed_release_check.py` **and** its test
   module; 070 also edits `docs/06-backend/testing.md`. Each is the next one's
   `blocked_by` (audit §3.2, §5). There is no safe parallelism — a second
   implementor editing the same 109 KB verifier would collide. 069 is the chain
   head (its predecessor 067 is `DONE`), and 070/071 are *correctness* consequences
   of the handshake 069 stabilizes, so the chain must run in that order.

2. **072 → 073 serial, same files.** 073 is `blocked_by: [072]` and both edit
   `tests/dashboard_packages/theiss_sizing_cli.py` + its test module; 073 also edits
   `docs/06-backend/testing.md`. 072 is a prerequisite for the *evidence* 073
   verifies (a bounded preflight) — the deadline 072 introduces is what 073's
   envelope check then constrains (audit §3.1, §5). Run them out of order and they
   collide in the same file.

3. **Role chain (069–071) before sizing chain (072–073).** The two chains do **not**
   share files, so either order works with one implementor. The role chain leads
   because it is the longer chain and the critical path for `G-INSTALLED`/046; the
   sizing chain has the shorter internal critical path and 073 also unblocks 047.
   Starting the longer chain first minimizes the risk that its head is delayed.

4. **074 independent — placed last.** 074 depends only on 057 (done) and touches a
   different module (`theiss_v2_live_fixture.py`) + its test + a distinct section of
   `docs/06-backend/testing.md` (audit §2/074, §5). It could be interleaved anywhere
   without a code conflict, but it **shares `docs/06-backend/testing.md`** with 070
   and 073, so the ordering keeps all doc edits of one file in a single pass per
   chain: 070 (doc) → 073 (doc) → 074 (doc), never interleaved. With one implementor,
   interleaving 074 mid-chain only reorders waves without gaining parallelism
   (same reasoning as plan 33 §2), so it stays last.

5. **No interleaving across chains.** Because 069–071 and 072–073 are separate
   files, an alternative interleave (`069 → 072 → 070 → 073 → 071 → 074`) is
   technically dependency-legal, but it interleaves two long files' edit sessions
   and gains nothing under a one-implementor rule. Keep the linear order; it gives
   clean per-chain validation boundaries (§6).

6. **059 — not scheduled here.** It is independent of 069–074 but its in-container
   Python runs (two ~978 s suites per plan 31) should not contend with an
   implementor's in-container test runs (audit §3.7). Codex schedules it when no
   sizing/role run is active.

### 2.2 Shared-file serialization table

| Shared file | Tasks | Consequence |
|---|---|---|
| `tests/dashboard_packages/theiss_installed_release_check.py` | **069, 070, 071** | Strict serial 069 → 070 → 071. |
| `tests/dashboard_packages/test_theiss_installed_release_check.py` | **069, 070, 071** | Same serialization; one implementor. |
| `tests/dashboard_packages/theiss_sizing_cli.py` | **072, 073** | Strict serial 072 → 073. |
| `tests/dashboard_packages/test_theiss_sizing_cli.py` | **072, 073** | Same. |
| `tests/dashboard_packages/theiss_prepare_capacity.py` | **072** (reuses 061's chunked `_stage`) | 072 reads/relies on the 061 `_stage`; no other pending task edits it. |
| `docs/06-backend/testing.md` | **070, 073, 074** (pending) | Serialize doc edits; each task lands its own paragraph in order. |
| `tests/dashboard_packages/theiss_v2_live_fixture.py` | **074** | Only 074 edits it; independent. |

No task in this batch edits `src/mkobi/**` or the frontend; all work is additive to
`tests/dashboard_packages/**` plus the one shared doc.

---

## 3. Per-task semantic breakdown

Every task below has `status: pending` for this roadmap's purposes. (Notation
alignment with audit §2: status is the code state after this batch's predecessors
land, not the YAML's current `blocked`/`pending` flag; the YAML flags stay as the
SSOT.)

### 069 — Run the paired role probes under one deadline
- **Roadmap status:** `pending` · **Risk:** high · **Complexity:** complex
- **Dependencies:** 067 (`DONE`). No external gate. Startable now.
- **Files:** `tests/dashboard_packages/theiss_installed_release_check.py`
  (class/function names: `run_role_parity`, the role collector it builds, and the
  handshake helpers `staging_handshake`/comparator), `tests/dashboard_packages/test_theiss_installed_release_check.py`.
- **Defect (verified):** `run_role_parity` builds the reports with a **serial dict
  comprehension** `{role: collector(...) for role, candidate in candidates.items()}`;
  the API role is collected to completion before the worker starts, while the API
  role's staging handshake waits for the worker's response (audit §2/069; plan 34
  line 22). No test starts both roles before awaiting either.
- **Acceptance-critical behaviors:**
  - Start both role commands **before** awaiting either result.
  - Use **one finite deadline** for the pair; preserve role-labelled outcomes.
  - **Settle both owned commands** on any refusal or timeout (no active owned probe
    container left behind).
  - Remove **only** the current handshake's challenge/response on success or
    failure; preserve the per-run namespace and the source-free image boundary.
- **Test requirements (behavior/integration only):**
  - **(T1)** A collector whose API **cannot finish until the worker starts** must
    fail under the old serial impl and pass with the bounded pair — i.e. a test that
    encodes the handshake ordering dependency itself, not internal call counts.
  - **(T2)** A **disposable two-container same-volume operator-path proof** that
    exercises `run_role_parity` (the operator command), **not** the handshake helper
    alone.
  - **(T3)** A **timeout / peer-failure** case asserts **no active owned probe**
    remains and a **sanitized** verdict is reported.
- **Verification command:**
  `.\Makefile.ps1 test-select tests/dashboard_packages/test_theiss_installed_release_check.py -q --no-cov`
  plus the disposable two-container same-volume operator-path run (Docker; no real
  candidate).

### 070 — Constrain the role probe credential file
- **Roadmap status:** `pending` · **Risk:** high · **Complexity:** complex
- **Dependencies:** 069 (`blocked_by` + `depends_on`).
- **Files:** `theiss_installed_release_check.py` (`validate_env_file` and the role
  command construction/credential passing), `test_theiss_installed_release_check.py`,
  `docs/06-backend/testing.md`.
- **Defect (verified):** `validate_env_file` checks only existence, `0o600`, and
  evidence-tree exclusion — it does **not** parse the file. Docker's `--env-file`
  consumes **every** key, so a database override, a shell var, a duplicate
  credential, or a bare inherited key all reach the container unchecked (audit
  §2/070).
- **Acceptance-critical behaviors:**
  - Accept **only** the explicit credential keys the role requires (currently
    `DATABASE__PASSWORD`).
  - **Reject** duplicates, missing values, bare inherited keys, and all unrelated
    entries — before Docker.
  - Pass the **validated bytes** through a **private immutable per-run snapshot** so
    validation and Docker consumption refer to the same bytes.
  - Keep the secret out of **argv, logs, report and error paths**; **remove the
    private snapshot** after both probes settle.
- **Test requirements (behavior/integration only):**
  - A file containing a **database override / shell-runtime var / duplicate
    credential / inherited value** is **refused before Docker** (assert the runner
    is *not* called).
  - The **valid secret is absent** from argv, logs, report and every error path —
    including the failure/refusal paths, not only the happy path.
- **Verification command:**
  `.\Makefile.ps1 test-select tests/dashboard_packages/test_theiss_installed_release_check.py -q --no-cov`
  focused on the role-preflight, command-construction and secret-containment cases.

### 071 — Require complete installed artifact identity at role preflight
- **Roadmap status:** `pending` · **Risk:** high · **Complexity:** complex
- **Dependencies:** 070 (`blocked_by` + `depends_on`).
- **Files:** `theiss_installed_release_check.py` (`parity_preflight`,
  `_manifest_digest`, the resource-map validation and the comparator the verified
  digest is passed to), `test_theiss_installed_release_check.py`.
- **Defect (verified):** `parity_preflight` accepts a merely **nonempty** resource
  map (`if not digests`) and checks `len(sha256) != 64` for the wheel digest without
  hex validation; `_manifest_digest` returns `""` when `manifest.json` is absent, so
  the **optional empty-digest acceptance path** is real (audit §2/071).
- **Acceptance-critical behaviors:**
  - Require **exactly** the package's pinned resource roles, **including
    `manifest.json`**, in the accepted wheel report.
  - Validate wheel **and** resource SHA-256 **hex** values.
  - Require **verdict and identity to agree**; use **full immutable image-reference
    validation**.
  - Refuse **malformed staging run IDs** or **incomplete explicit DB coordinates**
    before launching probes.
  - Pass the verified manifest digest to the existing comparator; **remove the
    empty-digest acceptance path** for the candidate entry point.
- **Test requirements (behavior/integration only):**
  - Typed preflight refusal **without a collector call** for: missing
    `manifest.json` / other resource; invalid hex; malformed pinned references;
    incomplete DB coordinates; contradictory wheel verdicts.
  - The **genuine 065 report shape passes**, and a mismatched role manifest or
    resource digest **fails comparison**.
- **Verification command:**
  `.\Makefile.ps1 test-select tests/dashboard_packages/test_theiss_installed_release_check.py -q --no-cov`
  (default offline selection).

### 072 — Apply the sizing deadline during input verification
- **Roadmap status:** `pending` · **Risk:** medium · **Complexity:** complex
- **Dependencies:** 064 (`DONE`). Startable now.
- **Files:** `tests/dashboard_packages/theiss_sizing_cli.py` (`main`,
  `verify_inputs`, `_bounded_cancellation` construction point, the limit/expected-size
  checks), `tests/dashboard_packages/test_theiss_sizing_cli.py`. Reads 061's chunked
  `_stage` in `theiss_prepare_capacity.py`.
- **Defect (verified):** `verify_inputs(manifest, paths)` runs **before**
  `_bounded_cancellation(...)` is constructed, so every input is hashed to
  completion before the cooperative deadline exists; `verify_inputs` does
  `path.stat()` + `_digest(path)` with no bound and no growth check, so a source that
  grows during the read is not stopped (audit §2/072).
- **Acceptance-critical behaviors:**
  - Construct the **cooperative deadline immediately after accepting the manifest**.
  - Apply it during path checks and **each chunk** of input verification, including
    the limit and expected-size checks.
  - Reuse **061's staged-byte verification** as the authoritative check before
    `prepare_batch`.
  - Emit **typed nonzero early-cancellation evidence** when a private report exists;
    **preserve the outer hard-timeout behavior** and normal evidence.
- **Test requirements (behavior/integration only):**
  - **(T1)** A **controllable clock expiring during an input hash** stops the run
    **before the preparation adapter** (assert the adapter is not reached).
  - **(T2)** A **growing file cannot make the preflight read beyond its bound**.
  - All normal evidence and cleanup tests still pass.
- **Verification command:**
  `.\Makefile.ps1 test-select tests/dashboard_packages/test_theiss_sizing_cli.py tests/dashboard_packages/test_theiss_prepare_capacity.py -q --no-cov`

### 073 — Verify the actual container envelope before real sizing
- **Roadmap status:** `pending` · **Risk:** medium–high · **Complexity:** complex
- **Dependencies:** 072 (`blocked_by` + `depends_on`).
- **Files:** `theiss_sizing_cli.py` (`_envelope_problems` and the real-run
  binding/evidence path), `test_theiss_sizing_cli.py`, `docs/06-backend/testing.md`
  (recipe lines + a runnable operator entry point).
- **Defect (verified):** `_envelope_problems` checks **only** a positive
  `max_elapsed_seconds`; its own docstring states CPU, memory-swap and scratch are
  outer flags. Real-run CPU/memory/scratch limits exist only as recipe flags in
  `docs/06-backend/testing.md`, which the CLI cannot fail closed on (audit §2/073).
- **Acceptance-critical behaviors:**
  - Bind the **approved worker image, CPU quota, memory/swap cap and dedicated
    scratch quota** to the manifest and evidence.
  - **Verify observed Linux cgroup and filesystem bounds before hashing sources**.
  - **Refuse unknown or larger bounds**; keep synthetic invocations explicit.
  - One runnable **operator entry point** mounting only the authorized input/probe
    files, **network off**, with a **derived** hard timeout.
  - Verify a **quota-bounded scratch mount** and **record its backing type**
    (memory-backed vs disk-backed) so measurements can be interpreted.
- **Test requirements (behavior/integration only):**
  - **Omitting or exceeding** CPU, memory or scratch bounds **refuses before
    preparation**.
  - A **disposable Linux synthetic run** demonstrates **real observed bounds** and a
    **typed resource stop**. No real source run is required.
- **Verification command:** the focused envelope unit checks **plus** the documented
  bounded synthetic Linux command in `docs/06-backend/testing.md` (finite
  `--tmpfs /scratch`, `--envelope-bound`), using the project image `mkobi/app:local`
  (digest recorded in the doc); no real inventory.

### 074 — Make the V1/V2 presentation fixture setup reproducible
- **Roadmap status:** `pending` · **Risk:** medium · **Complexity:** complex
- **Dependencies:** 057 (`DONE`). Startable now with synthetic inputs (plan 34 line
  27); independent of 069–073.
- **Files:** `tests/dashboard_packages/theiss_v2_live_fixture.py`
  (`generate_live_fixture` and the new prepare/runbook support),
  `test_theiss_v2_live_fixture.py`, `docs/06-backend/testing.md` (runbook
  paragraph). References the probe `theiss_v2_live_checks.py` (not edited) and the
  older browser recipe `.ai/plans/_code-context/theiss-browser-validation-recipe.md`.
- **Defect (verified):** the shipping probe requires an existing **empty V2
  primary**, a **retained V1 target** and a **separately seeded low-budget origin**,
  but the older browser recipe predates them (audit §2/074).
- **Acceptance-critical behaviors:**
  - Reuse the **existing trusted fixture generator and public routes**; add only the
    **smallest** offline prepare/runbook support to stage the frozen V1 resource
    (from `95a1152d`), the shipped V2 files, and the empty V2 primary + published V2
    low-budget target in an **operator-owned workspace**.
  - Verify **V1/V2 retained-data fingerprints agree** and **definition fingerprints
    differ**.
  - Specify exact isolated setup/handoff steps for a retained published V1 binding,
    the empty V2 primary, and a published V2 low-budget target; **record independent
    origin and generation values** and verify the **row-budget interval from the
    fixture** (do not guess a cap).
  - Keep **credential and storage ownership explicit**; produce a **repeatable
    manifest and probe invocation** for Codex to run. **Live browser acceptance
    stays with Codex.**
- **Test requirements (behavior/integration only):**
  - **Synthetic proof** that the handoff binds **two distinct origins** and the
    **three expected dashboard roles**, with the **secondary publishing before the
    probe** and the **primary empty**.
  - The exact candidate and owned targets can be verified **before writes**.
  - A **disposable synthetic Compose** verification of the handoff.
- **Verification commands:**
  `.\Makefile.ps1 test-select tests/dashboard_packages/test_theiss_v2_live_fixture.py tests/dashboard_packages/test_theiss_v2_live_checks.py -q --no-cov`
  then the disposable synthetic Compose handoff proof.

---

## 4. Test requirements — false-green traps

Every new test below **must fail against the pre-fix behaviour**. The traps listed
are the ways a naive test would falsely pass (extended from plan 33 §4 conventions).

| Task | Exact acceptance property | False-green traps (must NOT pass) |
|---|---|---|
| **069** | Both probes start before either is awaited; one finite deadline; timeout/peer-failure leaves no active owned probe; only the current challenge/response is removed. | (a) a collector that completes regardless of start order; (b) asserting internal call counts instead of the handshake ordering; (c) exercising the handshake **helper** rather than `run_role_parity` (the operator path); (d) a "timeout" test that leaves the owned probe running; (e) leaking challenge content / host path into evidence. |
| **070** | Only the approved credential keys pass; duplicates/missing/bare-inherited/unrelated entries refused **before Docker**; secret absent from argv/logs/report/error paths; snapshot removed after both probes. | (a) a metadata-only assertion (already passing today); (b) checking only the happy path and never the refusal path for secret leakage; (c) a "private snapshot" that is not asserted removed; (d) credentials surfacing in argv. |
| **071** | Missing `manifest.json`/other resource, invalid hex, malformed pinned refs, incomplete DB coordinates, contradictory verdicts each refuse with **no collector call**; genuine 065 shape passes; mismatch fails comparison. | (a) a nonempty-but-partial resource map still passing (`if not digests`); (b) length-only wheel digest accepted; (c) asserting the refusal message but not that the collector was **not** called; (d) a synthetic comparison not consuming the exact 065 shape. |
| **072** | Wall deadline expiring **during** an input hash stops **before** the preparation adapter; a growing file cannot read past its bound; normal evidence/cleanup preserved. | (a) asserting the deadline is *parsed* only; (b) a fast-clock test that never actually hashes; (c) monkeypatching the digest (loses "grows during read"); (d) asserting a stop but not that `prepare_batch`/the adapter was unreached; (e) breaking the outer hard-timeout evidence. |
| **073** | Omitted/exceeded CPU, memory or scratch bounds refuse **before** preparation; a disposable Linux synthetic run shows real observed bounds and a typed resource stop. | (a) trusting the doc flags without re-verifying the `/scratch` quota; (b) asserting `--envelope-bound` on the wall value only (already passing); (c) a synthetic run without explicit CPU/disk bounds; (d) recording, not deriving, the outer timeout; (e) not recording the scratch backing type. |
| **074** | Two distinct origins + three dashboard roles bound; secondary publishes before probe; primary empty; retained-data fingerprints agree, definition fingerprints differ; row budget read from the fixture. | (a) a single-origin handoff; (b) a "fingerprints agree" assertion that also requires definition fingerprints to agree (wrong contract); (c) a hard-coded row cap instead of one read from the fixture; (d) claiming browser acceptance that is Codex's. |

Cross-cutting: never distort `src/mkobi/**` to make a test pass. Any in-container
mutation experiment copies to `/tmp`, never runs against the bind-mounted `/app`
(validation-048-058 W-8 incident).

---

## 5. Verification commands (per task)

All Python commands run **in-container**; the test stack is **UP** for this session
(`.\Makefile.ps1 test-up`). Prepend once per session if needed.

```powershell
# 069, 070, 071 — installed verifier, in-container
.\Makefile.ps1 test-select tests/dashboard_packages/test_theiss_installed_release_check.py -q --no-cov
#   069 additionally: disposable two-container same-volume operator-path run (Docker; no real candidate)
#   070 additional focus: role-preflight + command construction + secret containment
#   071 additional focus: preflight refusals (no collector call) + genuine 065 shape mismatch

# 072 — sizing CLI, in-container
.\Makefile.ps1 test-select tests/dashboard_packages/test_theiss_sizing_cli.py tests/dashboard_packages/test_theiss_prepare_capacity.py -q --no-cov

# 073 — focused envelope unit checks + documented bounded synthetic Linux command
#   (docs/06-backend/testing.md recipe; --envelope-bound; finite --tmpfs /scratch; project image mkobi/app:local)

# 074 — fixture/probe in-container, then disposable synthetic Compose handoff
.\Makefile.ps1 test-select tests/dashboard_packages/test_theiss_v2_live_fixture.py tests/dashboard_packages/test_theiss_v2_live_checks.py -q --no-cov
```

`--no-cov` is defensive: `pyproject.toml` `addopts` sets `--cov-fail-under=65` with
no `--cov=`, so the floor is inert for `test`/`test-select` (audit §1.3) — keep
`--no-cov` as written.

---

## 6. Agent assignment

- **Auditor:** done — `.ai/tmp/audit-028-074.md` (Signed: Auditor). All six defects
  are confirmed present at HEAD.
- **Implementor:** one, strict serial, waves `069 → 070 → 071 → 072 → 073 → 074`;
  one commit per task plus the `todo/*.yaml` → `done/*_DONE.yaml` move. Never run
  069–071 concurrently (shared verifier module **and** its test) and never 072–073
  concurrently (shared sizing CLI **and** its test); serialize `docs/06-backend/
  testing.md` edits across 070 → 073 → 074.
- **Researcher:** **not required for any task in this batch.** Justification:
  - **069** — the Docker concurrency semantics are already resolved; the fix is a
    bounded `Popen` + deadline, no external design gate (audit §2/069). 066 already
    fixed the equivalent at the helper level; 069 exercises the operator path.
  - **070, 071** — credential passing and identity validation are in-module
    corrections with defect evidence pinned in the audit; no open research question
    (audit §2/070, §2/071).
  - **072** — the deadline-bounding pattern reuses 061/064 idioms already in the
    file; no external dependency.
  - **073** — research **is named** (cgroup-v2 `--cpus` / `--memory`/`--memory-swap`
    and scratch `tmpfs size=` vs `--storage-opt size=`), but plan 33 **Tech Lead
    decision 3** explicitly keeps this **in-task for the implementor** ("IN-TASK, NO
    RESEARCHER"); no separate Researcher is launched unless the Tech Lead re-opens
    it. If the approved envelope cannot be enforced or demonstrated, the implementor
    stops and reports `IMPLEMENTATION_BLOCKED` with evidence rather than documenting
    an unenforceable recipe.
  - **074** — the fixture-difference contract is already pinned
    (`V1_FILE_SHA256`, `V1_DEFINITION_FINGERPRINT`, `V1_DATA_FINGERPRINT`); no
    research needed (audit §2/074).
- **Validator:** **required** after each chain and once for the batch (independent
  verification of the acceptance properties):
  - **After 069–071** (installed verifier chain) — one validation run on the
    focused selection plus the disposable operator-path proof for 069.
  - **After 072–073** (sizing chain) — one validation run plus the bounded synthetic
    Linux envelope demonstration for 073.
  - **After 074** — one validation of the synthetic handoff proof.
  - **Batch validation** — the six tasks' §3 acceptance behaviors on one frozen
    tree, the stability-sensitive properties run twice where applicable. The
    validator may not edit tests or production code; it reports and returns the task
    to rework on failure.

---

## 7. Risks and cross-task conflicts

### 7.1 Shared files (serialization hazards)

| File | Tasks | Consequence |
|---|---|---|
| `theiss_installed_release_check.py` | 069, 070, 071 | Strict serial; one implementor. A second concurrent editor corrupts the same 109 KB module. |
| `test_theiss_installed_release_check.py` | 069, 070, 071 | Same serialization. |
| `theiss_sizing_cli.py` | 072, 073 | Strict serial 072 → 073. |
| `test_theiss_sizing_cli.py` | 072, 073 | Same. |
| `docs/06-backend/testing.md` | **070, 073, 074** (pending) + done 060/064/065/067 | Serialize doc edits so one pass does not interleave conflicting paragraphs; land them in wave order 070 → 073 → 074. |
| `theiss_prepare_capacity.py` | 072 (reads 061 `_stage`) | 072 depends on 061's chunked staged-byte check; no other pending task edits it. |
| `theiss_v2_live_fixture.py` | 074 only | Independent; no conflict with 069–073. |

### 7.2 Task-specific risks

- **069 — active-probe leakage.** A wrong bound can leak an active probe container
  or leave a stale staging challenge on the shared volume — the exact defect 066
  fixed at the helper level. 069 **must** prove the operator path, not the helper
  alone.
- **070 — secret exposure.** A slip can leak `DATABASE__PASSWORD` into argv, logs,
  report or an error path. The private per-run snapshot must be the **same bytes**
  Docker consumes and must be removed after both probes settle.
- **071 — weak preflight opens `G-INSTALLED`.** A nonempty-but-partial resource map
  or a length-only digest could let a mismatched candidate pass. Do not let an
  implementor "simplify" the acceptance properties.
- **072 — outer hard-timeout regression.** The cooperative deadline must be added
  **without** changing the outer hard-timeout behavior or normal evidence; a fast
  clock must stop **before** the preparation adapter.
- **073 — silently exceeding the envelope.** Over-trusting recipe flags would let a
  real run exceed the approved CPU/memory/scratch envelope; the CLI must **fail
  closed** on a missing bound and verify the observed cgroup/filesystem bounds.
- **074 — ownership ambiguity / wrong fingerprint contract.** Must keep
  credential/storage ownership explicit and prove **retained-data** fingerprints
  agree while **definition** fingerprints differ; live browser acceptance is
  Codex's.
- **Cross-cutting — working tree.** The tree carries unrelated `.ai/**` +
  `AGENTS.md` edits from other agents; a later clean-checkout task (059, Codex) must
  exclude them. Do not touch those files.

### 7.3 Cross-task conflict summary

- **Installed verifier chain (069–071):** one file + one test + one doc; strictly
  serial — no overlap possible if the order is respected.
- **Sizing chain (072–073):** one file + one test + one doc; strictly serial.
- **The two chains do not share files** and cannot conflict; the only shared
  resource is the single implementor slot.
- **`docs/06-backend/testing.md`** is the only file with cross-chain interest
  (070/073/074); the linear wave order makes its edits strictly sequential.

### 7.4 Codex-gated tasks — acknowledged, out of scope

Per audit §2/§3/§4, the following are **blocked on external gates** and are **not
implemented this session**. Recording them here so their ordering consequences are
not lost:

| Task | Gate | Predecessor / blocker cited |
|---|---|---|
| 028 | `G-SIZING` | No `docker-compose.b07.override.yml`, no approved bounds manifest (audit §2/028, §4). |
| 045 | `G-B07` | 065 delivered; candidate ID/platform, wheelhouse, pinned revision absent (audit §2/045). |
| 046 | `G-INSTALLED` | Needs 045 **and** 071 (audit §2/046; plan 34 line 12). |
| 047 | `G-INSTALLED` + authz | Needs 073 + gate; **inventory present** (35 files, 352 112 434 B) — authorization + owned identity are the blockers (audit §2/047, §6 MANDATORY). |
| 059 | Codex quality gate | All 12 predecessors `done/`; two full suites + nonincremental typecheck on **one** candidate (audit §2/059). |

External verification chain (after this batch lands, Codex-owned):
`073 + [G-B07] → 045 → (045 + 071) → 046 → [G-INSTALLED]` and
`073 + [G-INSTALLED] → 047 → [G-SIZING] → 028` (audit §3).

---

## 8. Status ledger

| Task | Source defect (verified) | Predecessor | Roadmap status |
|---|---|---|---|
| 069 | `run_role_parity` serial collection (audit §2/069) | 067 (`DONE`) | `done` (`fc3b1c8e`, `5fdd65e0`) |
| 070 | `validate_env_file` metadata-only (audit §2/070) | 069 | `done` (`bff0b8fc`, `5fdd65e0`) |
| 071 | `parity_preflight`/`_manifest_digest` accept partial map + empty digest (audit §2/071) | 070 | `done` (`9f383798`, `5fdd65e0`) |
| 072 | `verify_inputs` runs before the deadline (audit §2/072) | 064 (`DONE`) | `done` (`21041f1c`, `36c5f81d`) |
| 073 | `_envelope_problems` checks only the wall bound (audit §2/073) | 072 | `done` (`156e7fb8`, `36c5f81d`) |
| 074 | browser recipe predates the V2 fixture setup (audit §2/074) | 057 (`DONE`) | `done` (`4225d0fa`) |

**Externally blocked and out of scope:** 028, 045, 046, 047, 059 (§7.4).

---

## 9. Progress log

> Append progress + signed agent findings here. The Tech Lead appends below this
> line; do not rewrite earlier entries.

<!-- Planner seeded this section; entries appended by the Tech Lead / Validator go below. -->

### Batch implementation — Tech Lead, 2026-11-09

All six tasks implemented in the roadmap order `069 → 070 → 071 → 072 → 073 → 074`,
one implementor at a time, one scoped conventional commit per task.

| Task | Status | Commit | Verification evidence |
|---|---|---|---|
| 069 | `done` | `fc3b1c8e` | `_probe_pair` starts both probes before either is joined under one deadline; current run's handshake pair removed in `finally`; 120 passed in-container (was 116); red→green reinstall proof |
| 070 | `done` | `bff0b8fc` | `read_credential_environment` refuses non-approved keys, bare/duplicate/empty values before Docker; `credential_snapshot` hands both probes a private `0600` per-run copy removed in `finally`; 139 passed; docs updated |
| 071 | `done` | `9f383798` | `parity_preflight` requires exactly `PINNED_RESOURCES` including `manifest.json`, image-reference and DB-coordinate/run-id validation, verdict/identity agreement; empty-digest path removed; probes now emit the manifest digest; 162 passed; docs updated |
| 072 | `done` | `21041f1c` | deadline constructed immediately after `load_manifest`, applied to path resolution, size checks and every hash chunk with per-member bound; typed `cancelled` evidence; 57 passed; mypy clean |
| 073 | `done` | `156e7fb8` | `ContainerEnvelope` (image/cpu/memory/swap/scratch) verified against observed cgroup v2 + `statvfs` before hashing; typed refusals; real synthetic container runs (matching → 0, looser → 2, absent → 2, tiny scratch → 1 `resource_exhausted`); 72 passed; docs updated |
| 074 | `done` | `4225d0fa` | `prepare_presentation_fixture` binds two origins/three roles, frozen V1 export from `95a1152d` (blob hashes verified), agreeing data / differing definition fingerprints, budget interval from fixture; 120 passed; whole `tests/dashboard_packages/` 945 passed; docs updated |

Findings recorded during the batch (signed findings below are appended as they occur):

- **069 note (implementor).** The deadline's `daemon=True` probe threads that overrun keep
  running until their own transport timeout; the command still returns promptly and reports
  `parity_timeout`. Operator runs are additionally bounded by `run_subprocess(timeout_s=…)`.
- **071 decision (Tech Lead).** The emitted identity document now carries
  `identity.resource_sha256["manifest.json"]` in addition to the five `manifest.files`
  resources, so the strict "exactly `PINNED_RESOURCES`" preflight accepts a genuine report.
  This is an additive map entry, not a schema version bump; a pre-071 document without it is
  refused. Recorded here so a future 045 capture is read against the current shape.
- **073 note (implementor).** Measured on engine 29.9.2: `--memory-swap == --memory` yields
  `memory.swap.max = 0`; `swap_bytes` in the manifest is an *allowance*, so the derived recipe
  uses `memory_swap_total = memory + swap`.
- **072 anomaly.** The first implementor run returned a malformed result with no evidence;
  the same session was resumed, and the committed result was verified independently
  (diff, tests, mypy, scoped commit).
- **Out of scope, unchanged:** 028, 045, 046, 047, 059 remain blocked on Codex-owned gates.
  Audit §2/047's stale "inventory absent locally" claim stands corrected in §7.4.

### Validation and remediation — Tech Lead, 2026-11-09

- **Validator, pass 1** (`.ai/tmp/validate-069-074.md`): PASS WITH MINOR NOTES — 354 passed /
  1 skipped / 1 deselected, ruff clean, mypy 4 pre-existing errors only, no test weakened.
  Required fixes R-1 (doc `--memory-swap` drift) and R-2 (DONE YAML statuses); advisories
  A-1/W-3 (pinned `worker_image` reference), A-2 (069 timeout-cleanup race), A-5 (dead
  assertion).
- **Remediation commits:** `5fdd65e0` (069–071: statuses, A-2 late-cleanup + 2 red→green
  tests, N-6 docstring) and `36c5f81d` (072–074: R-1 doc alignment, `ContainerEnvelope.worker_image`
  full pinned reference required under `--envelope-bound`, A-5 assertion removed, statuses).
- **Validator, pass 2** (`.ai/tmp/validate-069-074-recheck.md`): **PASS** — 357 passed /
  1 skipped / 1 deselected, ruff clean, same 4 pre-existing mypy errors, A-1 cannot be
  bypassed, A-2 empirically red→green, all six DONE YAMLs `status: done` with requirement
  text untouched.
- **Residual non-blocking notes:** M-1..M-5 (doc wording, test-helper symmetry, a test
  docstring, pre-existing mypy errors, manual-proof advisories A-3/A-4). The 073 manual
  synthetic-run commands with exit codes (0 / 2 / 2 / 1) are recorded in the implementor
  reports and repeated here for 047/028 operators: matching envelope → 0, looser container →
  2 `envelope_bound_exceeded`, envelope absent → 2 `envelope_incomplete`, 64 KiB scratch →
  1 `resource_exhausted`.
- **Anomaly note:** two implementor runs (072 and the 072–074 remediation) returned malformed
  results; both were resumed, and every committed result was verified independently by the
  Tech Lead (diff review, scoped commit, suite numbers) and by the Validator.

---

Signed: Planner, 2026-11-09T12:34:44Z

— Planner
