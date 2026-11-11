# Theiss batch 2 remediation — 081–092

Execution carrier for the nine tasks dispatched by
[Codex's review](codex/39-theiss-batch-081-088-review.md), sourced from
[audit-batch2-081-092](../tmp/audit-batch2-081-092.md). Prior batch:
[plan 38](38-theiss-acceptance-preparation-batch-081-088.md) (PASS).

Carrier/scheduling only — the nine YAMLs in `.ai/tasks/todo/` remain the contract of record
for each task's own acceptance criteria. This plan sequences them, names the environment
enablers, and states what a Validator must re-derive.

Batch composition: **081, 082, 085, 086, 088** are reopened tasks (original IDs retained,
original requirements preserved, corrections are attributed addenda only — EI-3);
**089, 090, 091, 092** are first-filed this batch. All nine currently `status: pending`.

---

## 1. Execution order and dependency edges

Authoritative order (strict serial; repo rule = one implementor at a time, ≤2 subagents, no
background agents, `.kilo/rules/commands.md`):

```
092 ─▶ 091 ─▶ 090 ─▶ 089 ─▶ 085 ─▶ 086 ─▶ 081 ─▶ 082 ─▶ 088
```

YAML dependency edges (all prerequisites already landed):

```
081 ← 079(done)          082 ← 079(done)          085 ← 031,032,038(done)
086 ← 065,071(done)      088 ← 025,079(done)      089 ← (none)
090 ← 084(done)          091 ← 084(done)          092 ← (none)
```

Serialization constraints (plan 39 L49) and how this order satisfies each:

| Shared resource | Constraint | Satisfied by |
|---|---|---|
| Fixture files `theiss_v2_live_checks.py` + `theiss_v2_live_fixture.py` | 081 and 082 serialize | 081 fully lands before 082 |
| PDF inspection (`inspection/pdf/**`, `inspectManagedDashboardPdf.test.ts`) | 085, 091, 092 serialize | 092 → 091 … 085, each fully landing before the next |
| PNG inspection (`inspection/png/**`, `inspectManagedChartPng.test.ts`) | 090 and 091 serialize | 091 fully lands before 090 |
| 082 staging vs 089 | 082 may stage independently of 089 | 082 runs after 089 in this order; independence is preserved because 082's stage uses `lifespan="off"` on its own disposable DB (082 L114–116) and does not consume 089's change |

**Audit-recommended order: `092 → 091 → 090 → 089 → 085 → 086 → 081 → 082 → 088`.**
**Plan 40 adopts it verbatim.** No correction to the sequence itself.

Two **corrections to the audit's *reasons*, not its order**, are recorded here so the
Implementor does not follow a false premise:

- **C-1 (095/092 frontend serialisation wording).** The audit (L252–256) serialises 091 and
  092 on `inspectManagedDashboardPdf.test.ts`. Confirmed: 092 edits that module
  (`inspection/pdf/inspectManagedDashboardPdf.test.ts`, 092 `files`), and 091 edits it too
  (091 `files` lists both `inspection/png/inspectManagedChartPng.test.ts` and
  `inspection/pdf/inspectManagedDashboardPdf.test.ts`). 092 before 091 is correct: 091 must
  not fight the availability-test rewrite in the same PDF test module.
- **C-2 (Poppler premise is false — see §3).** The audit and the user's brief both say
  Poppler is "already installed on this host". It is **not**: `Get-Command
  pdfinfo,pdffonts,pdftotext,pdftoppm` returns nothing, `Test-Path
  $env:USERPROFILE\scoop\apps\poppler` is `False`, and `$env:MKOBI_POPPLER_BIN` is empty.
  Scoop **is** installed (`C:\Users\Om\scoop\shims\scoop.ps1`, buckets `main` + `extras`).
  This changes 085/092's enabling step from "record versions" to "install first". §3 states
  the corrected enabling sequence.

| # | Task | One-line rationale for this position | Type | Env class | Risk |
|---|---|---|---|---|---|
| 1 | [092](../tasks/todo/092-make-pdf-tool-availability-tests-deterministic.yaml) | Frontend-only, low risk; fixes the one currently-failing `fe-test` assertion (39 L58) and must precede 091 on the shared PDF test module. | implementation | host-native (vitest) | Low |
| 2 | [091](../tasks/todo/091-protect-inspector-inputs-from-evidence-writes.yaml) | Frontend-only; the reproduced input-destruction defect (39 L60); serializes with 092 on the PDF test module and with 090 on the PNG module. | implementation | host-native (vitest + `.mjs`) | Medium |
| 3 | [090](../tasks/todo/090-bound-png-inspection-inputs.yaml) | Frontend-only PNG; serializes with 091 on the PNG inspector; independent of 085. | implementation | host-native (vitest + `.mjs`) | Medium |
| 4 | [089](../tasks/todo/089-make-test-startup-reset-explicit.yaml) | The **only** task allowed to touch `src/mkobi/**`; independent of every frontend task and of 082 (39 L49). Run through the Linux/test tier. | implementation | test tier (`.\Makefile.ps1 test-select`) | **High** (production) |
| 5 | [085](../tasks/todo/085-inspect-dashboard-pdf-acceptance-artifacts.yaml) | Needs real Poppler on the host (§3); serialize with 091/092 on PDF inspection. | implementation | host-native npm + Poppler | Medium |
| 6 | [086](../tasks/todo/086-make-offline-wheel-verification-bootstrap-runnable.yaml) | Needs the **derived** tools image identity (§3); one throwaway `--network none` container. | implementation | single throwaway container | Medium |
| 7 | [081](../tasks/todo/081-verify-effective-presentation-row-budget.yaml) | Code complete; run-only. Needs a Docker-capable host (the `test-app` image has **no Docker CLI**); own disposable Compose project. First of the shared-fixture pair. | implementation | disposable project (two-origin proof) | Medium |
| 8 | [082](../tasks/todo/082-stage-owned-browser-acceptance-fixture.yaml) | Heaviest new work (frozen V1 binding + worker + retained handoff); shares the fixture files with 081 → must land **after** 081. Development mode on its own disposable DB. | verification | disposable project (staged target) | High |
| 9 | [088](../tasks/todo/088-rehearse-compatible-package-rollback.yaml) | Genuine reverse transition on the upgraded dashboard; last of the Docker-heavy group. | verification | disposable project (candidate) | High |

**Order rationale (one line):** frontend-only low-risk first (092 → 091 → 090, serialized on the
shared inspector test modules), then the single production task in the Linux tier (089), then
the environment-gated host tasks (085 with Poppler, 086 with the derived image), then the
Docker wave (081 → 082 → 088) with the shared-fixture pair kept adjacent and ordered 081-before-082.

---

## 2. Per-task specifications

Constraints applying to **every** task (not repeated per task): harness-only — **never edit
`src/mkobi/**` except 089**; English only (AGENTS.md #1); no `print()` (#12), except
container-executed script *strings*; Pydantic v2 + `StrEnum` for constants (#10/#11); follow
existing patterns; write new evidence only under `.ai/tmp/**`. Frontend inspection must stay
**independent of the production writer/planner** (AGENTS.md #2). Run POSIX/Docker-backed
modules through `.\Makefile.ps1 test-select …`.

Each task's **agent-notes slot is empty and lives in the task YAML** (`.ai/task` progress
belongs there, not in this carrier).

### 2.1 — 092 Make PDF tool availability tests independent of the host installation

- **Goal (one line):** Make the PDF availability test assert the CLI's typed verdict for the
  *actual* resolved tool set on any host shape, instead of assuming finding `pdfinfo` implies
  the whole toolchain.
- **Codex requirement satisfied:** 39 L47 — "Fix the availability test that assumes finding
  pdfinfo means every Poppler tool is installed." Reproduced at 39 L58: "The test expects exit
  0 or 1 when only pdfinfo exists, while the CLI correctly reports missing remaining tools with
  exit 2."
- **Files / symbols to touch:**
  - `frontend/src/features/dashboards/inspection/pdf/inspectManagedDashboardPdf.test.ts` —
    `popplerInstalled()`, the `typed unavailable ▸ resolves a missing tool to a typed verdict on
    the real host through the committed CLI` case.
  - (read-only reference) `frontend/scripts/inspect-managed-dashboard-pdf.mjs`,
    `inspection/pdf/pdfToolchain.ts` — the `MKOBI_POPPLER_BIN` override and absolute-Node-executable path.
- **Constraints:** Three host shapes must each pass: no Poppler (exit 2), `pdfinfo`-only (exit 2),
  complete toolchain (0-or-1). Drive all three through the **existing `MKOBI_POPPLER_BIN`
  override + absolute Node executable**, never through PATH mutation alone. Gate any real
  complete-toolchain smoke check on **all required executables** and label it in the test name.
  **Mocked availability must never count as a pass.** Do not change the production CLI.
- **Meaningful behaviour / integration tests (why each is non-trivial):**
  1. `pdfinfo`-only host → CLI exits **2** with sanitized `unavailable` evidence. Not a trivial
     assertion: it pins the real CLI engine's correct refusal, which the current test rejects.
  2. No-Poppler host → exit **2** (already green; kept to prove no regression).
  3. Complete-toolchain smoke (gated) → `outcome ∈ {pass, refusal}`, exit 0/1. Proves the real
     engine runs the whole chain, not a mock.
- **Acceptance evidence to return:** the availability-test rewrite; a run showing it now passes
  on **this** host (which is the `pdfinfo`-only shape once Poppler is partially installed, or
  the no-Poppler shape before §3); the exit codes observed per shape; `fe-lint` clean on the changed file.
- **Status:** `pending`
- **Agent notes:** _(empty)_

### 2.2 — 091 Protect PNG and PDF inputs from evidence output aliases

- **Goal (one line):** Refuse an evidence destination that aliases either input artifact or
  expectation file, for **both** inspectors and both CLI entry points, before any write.
- **Codex requirement satisfied:** 39 L46 — "Refuse evidence destinations that alias input
  artifacts or expectation files." Reproduced at 39 L60: "A disposable copy of the real 084 PNG
  passed inspection with its own path as the evidence destination, then contained JSON instead
  of PNG bytes."
- **Files / symbols to touch:**
  - `frontend/scripts/inspect-managed-chart-png.mjs`, `frontend/scripts/inspect-managed-dashboard-pdf.mjs`
    — resolve/compare real paths (`fs.realpathSync`, `fs.statSync` `ino`/`dev`) in the CLI file port.
  - `frontend/src/features/dashboards/inspection/png/inspectManagedChartPng.ts` — the
    `files.writeText(input.evidencePath, …)` call (PNG callable).
  - `frontend/src/features/dashboards/inspection/pdf/inspectManagedDashboardPdf.ts` — the same
    evidence-write call (PDF callable).
  - `inspection/png/inspectManagedChartPng.test.ts`, `inspection/pdf/inspectManagedDashboardPdf.test.ts`.
- **Constraints:** Refuse identical paths, relative aliases, and supported **symlink** and
  **hard-link** aliases, resolved via Node fs facts before the write. Apply through the callable
  entry points too, using the injected file port. Validate **before any evidence write,
  including failure and unavailable verdicts** (a missing-tool run must not be able to overwrite
  its input). Keep output paths optional; preserve the sanitized evidence schema; keep
  distinct-output writes working. Do not add a generic filesystem framework.
- **Meaningful behaviour / integration tests (why each is non-trivial):**
  1. Input path used as evidence destination → refused, and **both input digests unchanged**
     (the reproduced destruction must not recur). Real data-flow test.
  2. Relative alias and symlink/hard-link alias → refused. Proves identity resolution, not
     string equality.
  3. Distinct output path → still writable (regression guard: the fix must not break the
     happy path).
  4. Unavailable verdict with aliased destination → refused, input intact. Proves the check
     precedes writes on every verdict branch.
- **Acceptance evidence to return:** test results; a CLI transcript showing the aliased
  destination refused with the input digest unchanged; a transcript showing a distinct output
  still written.
- **Status:** `pending`
- **Agent notes:** _(empty)_

### 2.3 — 090 Bound PNG inspection before reading and decoding inputs

- **Goal (one line):** Enforce the 12 MiB encoded-PNG, 256 KiB snapshot and 16,777,216
  decoded-pixel ceilings with bounded reads that cannot be escaped by a growing file.
- **Codex requirement satisfied:** 39 L45 — "Bound PNG and snapshot reads and enforce the export
  pixel ceiling." The audit (L401–408) confirms no size bound exists on the input read
  (`read: (path) => readFileSync(path)` at `inspect-managed-chart-png.mjs:36`); the production
  ceilings exist only at `managedDashboardExport.ts:95` (`16_777_216`) and `:97` (`12 * 1024 * 1024`).
- **Files / symbols to touch:**
  - `frontend/scripts/inspect-managed-chart-png.mjs` — the `read` port (replace `readFileSync`
    with a bounded read of permitted size **+1** bytes).
  - `frontend/src/features/dashboards/inspection/png/inspectManagedChartPng.ts` — `readBytes`
    callable path; the metadata-bound site (`:268` region, currently bounds only decoded metadata).
  - `inspection/png/inspectionEvidence.ts` — typed refusal codes.
  - `inspection/png/inspectManagedChartPng.test.ts`.
- **Constraints:** **Restate** the three ceilings in the oracle; do **not** import them from
  `managedDashboardExport.ts` (oracle independence, 090 L17). Bound the read at permitted size
  **+1 byte**, including when the file grows after the initial `stat`. Reject oversized
  in-memory input **before hashing or chunk traversal**. Return typed sanitized refusals through
  the existing evidence + exit contract. Do not change the production exporter or the current valid-artifact checks.
- **Meaningful behaviour / integration tests (why each is non-trivial):**
  1. Boundary-sized input (exactly the ceiling) → supported. Proves the bound is not off-by-one.
  2. Ceiling **+1 byte** PNG and snapshot → deterministically refused. Real refusal, not an internal flag.
  3. IHDR declaring **> 16,777,216** pixels → refused before decode. Pins the pixel ceiling.
  4. **Growing input** → the read bound is observed and refusal occurs before chunk decoding/hashing.
     The strongest test: it proves no unbounded allocation window exists.
  5. Real 084 fixture still passes with its matching chart ID and snapshot (regression).
- **Acceptance evidence to return:** test results; a transcript of the +1-byte refusal and the
  IHDR pixel-ceiling refusal; confirmation the 084 fixture still passes.
- **Status:** `pending`
- **Agent notes:** _(empty)_

### 2.4 — 089 Make test database reset explicit during application startup

- **Goal (one line):** Make `recreate_test_db` the sole startup reset trigger, so `ENV=test`
  alone preserves data, and seed the configured admin after the final reset + schema init.
- **Codex requirement satisfied:** 39 L44 — "Make test reset explicit and preserve the seeded
  admin after an intentional reset." Defect located at `src/mkobi/db/starter.py:276` —
  `if self._config.env == EnvironmentEnum.TEST or self._config.recreate_test_db:` — with
  `ensure_admin_user()` at `:265`, **before** the reset block. See §5 for the full contract.
- **Files / symbols to touch:**
  - `src/mkobi/db/starter.py` — `DatabaseStarter.startup`, `DatabaseStarter.recreate_test_database`,
    `DatabaseStarter.ensure_admin_user`. **The only permitted `src/mkobi/**` change in the batch.**
  - `tests/test_starter.py`, `tests/test_starter_recreate_lock.py` — the corrected-contract regressions.
  - `tests/dashboard_packages/test_theiss_v2_browser_stage.py` — replace the guard that pins the
    wrong behaviour (see §5.3).
  - `docs/06-backend/testing.md` — the test-DB SSOT (edit its own section in place; §7 serialization).
- **Constraints:** See §5 — no new flag, no production-default change, no migration, no alternate
  initializer; preserve the environment/name/exclusion-lock gates inside `recreate_test_database`.
- **Meaningful behaviour / integration tests:** See §5.4 (the regression suite definition).
- **Acceptance evidence to return:** the `starter.py` change; the replaced + new tests; ruff and
  source mypy clean on the changed file; the two-startup sentinel + admin-login result; the
  explicit-reset result; the production-tier and unsafe-name refusal results.
- **Status:** `pending`
- **Agent notes:** _(empty)_

### 2.5 — 085 Inspect dashboard PDF acceptance artifacts headlessly

- **Goal (one line):** Run the inspector against **actual** Poppler binaries on the real
  fixture, simplify snapshot extraction via `pdfinfo -custom`, and enforce the input bounds.
- **Codex requirement satisfied:** 39 L41 — "Validate the inspector against actual Poppler
  output and simplify snapshot extraction." Evidence at 39 L54: "`pdfinfo -custom` returns one
  `mkobi.export.snapshot.v1` field and no `Info:` block."
- **Files / symbols to touch:**
  - `frontend/src/features/dashboards/inspection/pdf/pdfPopplerOutput.ts` — the metadata parser
    (adapt to real captured `-custom` stdout).
  - `frontend/src/features/dashboards/inspection/pdf/pdfInlineInfo.ts` — retire the handwritten
    object/stream parser **if** `-custom` removes its last supported use (085 L101–103).
  - `frontend/src/features/dashboards/inspection/pdf/inspectManagedDashboardPdf.ts` — add the
    ≤64 MiB + 1 byte PDF bound and a metadata-expectation bound (**currently absent**).
  - `inspection/pdf/inspectManagedDashboardPdf.test.ts` — an actual passing inspection, then
    relabel the shaped-output tests as **parser tests**.
  - `inspection/pdf/inspectManagedDashboardPdf.test.ts` is also touched by 091/092 → serialize.
- **Constraints:** Run the real pdfmake fixture against actual `pdfinfo`/`pdffonts`/`pdftotext`
  (§3 enables Poppler). Record tool versions + artifact identity in sanitized evidence. Keep
  Poppler invocation timeouts/output limits finite. **Separate measured geometry/font facts from
  planned `label_pt`** — do not label expected `label_pt` as a measured font floor (085 L110–112).
  Reuse the planner/writer only to *generate* fixtures. Do not change production images.
- **Meaningful behaviour / integration tests (why each is non-trivial):**
  1. **A real passing inspection** of the fixture (exit 0) against actual Poppler — the missing
     deliverable; shaped stdout cannot satisfy it.
  2. Real defect captures (wrong page count, font refusal, clipped/missing label, mismatched
     snapshot) each fail the applicable check — real geometry/font assertions.
  3. Oversized PDF (> 64 MiB) refused **before reading more than 64 MiB + 1 byte**; oversized
     metadata expectation refused before unbounded parsing. New bounds; none exist today.
  4. Shaped-output tests retained but **relabelled** as parser tests (may only be relabelled
     after a real pass exists).
- **Acceptance evidence to return:** the real inspection transcript with Poppler versions;
  the four real defect captures; the bound refusals; the relabelled parser tests; the
  measured-vs-planned separation; any unverified raster typography explicitly flagged for the
  final `G-EXPORT` browser/captured-placement gate.
- **Status:** `delivered` — real pass recorded against Poppler 26.09.0 (see the task's DONE
  addendum). Two genuine artifacts were found by the real run and fixed: the `pdffonts` row
  parser mis-read variable-width columns, and `pdftotext -raw` separates pages with a form feed
  the splitter ignored. Both bounds (`pdf_too_large`, `expectation_too_large`) are enforced
  before reading past the ceiling; `pdfInlineInfo.ts` is retired.
- **Agent notes:** _(empty)_

### 2.6 — 086 Make the offline wheel verifier invocation executable

- **Goal (one line):** Pin the **derived** tools image's immutable identity, run *that*
  interpreter verbatim under `--network none`, and make the outer runtime deadline real.
- **Codex requirement satisfied:** 39 L42 — "Use a real derived tools image identity and
  reproduce the offline bootstrap." 39 L53: "The exact 086 upstream-image/interpreter invocation
  fails at OCI process creation."
- **Files / symbols to touch:**
  - `tests/dashboard_packages/theiss_installed_release_check.py` — `bootstrap_command`,
    `_DIGEST_IMAGE`/pinned-image constant, the preflight `main`, the outer runtime-deadline
    handling (replace the `--stop-timeout` misuse, 086 L117–119).
  - `tests/dashboard_packages/test_theiss_installed_release_check.py`.
  - `docs/06-backend/testing.md` — rewrite its own section in place (hold edits; §7).
- **Constraints:** The documented image must contain `/app/.venv/bin/python` — i.e. the **derived
  `base` stage** of `docker/Dockerfile` (uv + libmagic1 + `/app/.venv`), built by the `tools`
  service, **not** the upstream `python:3.12-slim-bookworm@sha256:54c85f3c…` FROM digest
  (086 L41–42, 39 L14). Obtain the immutable identity per §3. Correct the former
  "successful reproduction" claim with the real evidence. Preserve the doc↔builder parity test,
  the pinned-syntax checks, offline wheelhouse verification and installed-artifact isolation.
  Keep package acquisition **outside** the verification invocation. No live candidate approval.
- **Meaningful behaviour / integration tests (why each is non-trivial):**
  1. The **documented command executes verbatim** on the derived image, reaching the typed
     preflight under `--network none` (dry run). Proves image + interpreter + workdir are right.
  2. Missing / tampered / complete synthetic cache cases with machine-readable output — real
     refusal paths.
  3. Non-dry-run reaches the **bounded** release preflight (not an import/`uv` error).
  4. A **real** runtime deadline (a running-container deadline, not `--stop-timeout` shutdown grace).
- **Acceptance evidence to return:** the corrected doc section; the derived image's recorded
  immutable identity; the verbatim bootstrap transcript; the three synthetic dry-run outputs;
  the real-deadline demonstration; confirmation no download and no container left behind.
- **Status:** `pending`
- **Agent notes:** _(empty)_

### 2.7 — 081 Reconcile the secondary's effective row cap

- **Goal (one line):** Run the missing fresh two-origin public proof from a Docker-capable host
  and record the actual resolved caps and returned totals (the reconciler code is already complete).
- **Codex requirement satisfied:** 39 L39 — "Run the missing fresh two-origin proof and record
  actual effective caps and returned totals." 39 L9: "The DONE record explicitly leaves AC2
  unrun. … Recorded 079 counts are synthetic input to a checker."
- **Files / symbols to touch (run-only; code is complete):**
  - `tests/dashboard_packages/theiss_v2_live_checks.py` —
    `_probe_independent_budgets`, `recheck_independent_budgets`, `reconcile_recorded_budget`, `_main`.
  - `tests/dashboard_packages/theiss_v2_live_fixture.py` — `derive_row_budget`,
    `calibrate_row_budget`, `prepare_presentation_fixture`, `probe_invocation()`.
  - The captured two-origin artifact under `.ai/tmp/**`.
- **Constraints:** Reuse the shipped fixture/probe — **do not feed recorded 079 totals into the
  reconciliation function**. **Do not reuse** the stale `.ai/tmp/gate-handoff-20261109-49eeeb39/`
  (EI-1; §6). Capture the secondary's actual runtime `max_rows_total` and `max_rows_per_graph`
  beside complete scoped results, the genuinely limited combined response, exact chart identities
  and role generations. Verify returned totals ≤ effective cap and per-graph counts. Record
  recommended limits separately. If runtime evidence reveals a service defect, **report the
  reproduction** rather than changing production limits to force a pass.
- **Meaningful behaviour / integration tests (why each is non-trivial):** The live two-origin
  capture **is** the test. A pure-unit reconciliation pass cannot satisfy it — the gap is a run artifact.
- **Acceptance evidence to return:** the actual resolved cap; scoped (market/structure) and
  combined totals from the live run; the recorded decision (cap-mismatch vs service-defect) with
  reproduction command; candidate + image identities; bounded commands; sanitized results;
  owned teardown + absent-network proof. AC2 becomes `satisfied`, not `not-run`.
  **The `test-app` image has no Docker CLI — drive this from the host shell** (§4).
- **Status:** `pending`
- **Agent notes:** _(empty)_

### 2.8 — 082 Stage the owned presentation target for browser acceptance

- **Goal (one line):** Stage a populated V2 + genuinely retained V1 + unmanaged browser target
  on the pinned candidate, publish rows through the public batch API + worker, and retain the
  live handoff until consumed.
- **Codex requirement satisfied:** 39 L40 — "Repair and stage a populated V2, genuinely retained
  V1 and unmanaged browser target."
- **Files / symbols to touch:**
  - `tests/dashboard_packages/theiss_v2_browser_stage.py` — the stage bootstrap, Compose render,
    `LiveStageActions.prepare`, `require_browser_routes`.
  - `tests/dashboard_packages/test_theiss_v2_browser_stage.py`.
  - `tests/dashboard_packages/theiss_v2_live_fixture.py` — `prepare_presentation_fixture`,
    frozen-V1 binding provisioning, `ReadFrozenV1` / `FROZEN_V1_REVISION` / `read_frozen_v1`.
    **Shared with 081 → land after 081** (§1).
- **Constraints:** Provision a **real frozen V1 binding** (not a role name on an ordinary
  dashboard — 082 L118–119). Add the **worker** to the Compose render and the shared staging
  wiring needed for public batch publication (082 L114–116). Use **development mode** on
  dedicated disposable volumes with the **real application lifespan**. Publish synthetic data
  through the public batch API + worker, then query **non-empty** V1 and V2 results; **derive**
  the G11 centres from returned data (not constants). Build the candidate frontend and record
  its digest + exact image identity. **Deliver a retained live target** — do **not** tear it down
  before handoff; retain until consumed or lifetime expires (082 L126–128). Keep credentials in
  local run artifacts. `frontend/dist` is git-ignored → build or mount deliberately.
- **Meaningful behaviour / integration tests (why each is non-trivial):**
  1. **Frozen V1 binding fingerprint + V1 query shape** asserted (not a role name) — proves the
     managed V1 path is genuinely exercised.
  2. **Worker publication** produces non-empty V1 and V2 rows — real publication, not staged constants.
  3. Ownership verified **before** fixture writes (regression from batch 1, preserved).
  4. G11 centres **derived from returned data**, routes + referenced assets + query generations
     open on the same owned origin.
- **Acceptance evidence to return:** the exact revision + synthetic dashboard URLs for Codex;
  expected centres and viewport checks; a **bounded lifetime** and ownership-scoped teardown
  command; the handoff artifact path; candidate/image identity; the **retained** target
  confirmation (live at handoff). **The `test-app` image has no Docker CLI — drive live staging
  from the host shell** (§4).
- **Status:** `pending`
- **Agent notes:** _(empty)_

### 2.9 — 088 Rehearse compatible activation and rollback on synthetic data

- **Goal (one line):** Rehearse a **genuine V2 → V1** definition change on the **same** upgraded
  dashboard through the public preview/apply route, finishing at the frozen V1 fingerprint with
  a genuinely increased revision.
- **Codex requirement satisfied:** 39 L43 — "Rehearse a real reverse transition on the upgraded
  dashboard." 39 L16: "The reverse branch creates a second dashboard already bound to V1, copies
  data into it and reapplies V1 at revision 1. This is a no-op."
- **Files / symbols to touch:**
  - `tests/dashboard_packages/theiss_v2_package_rollback.py` — the `PackageApi` rehearsal
    (reverse branch), `theiss_v2_package_rollback_stage.py` (candidate render + handoff).
  - `tests/dashboard_packages/test_theiss_v2_package_rollback.py`.
  - (public routes exercised, not edited) `src/mkobi/api/routes/dashboard_packages.py`
    (`POST /packages/{package_key}/preview`, `…/apply`); `dashboard_package_service.py` (`preview`, `apply`).
- **Constraints:** **Remove** the second V1 sandbox and direct retained-row copying as
  substitutes (088 L128–130). Apply the frozen compatible V1 definition to the **same upgraded
  dashboard** via the public preview/apply route; start from the **observed V2 fingerprint and
  revision** and finish at the frozen V1 fingerprint with a **genuinely increased** revision.
  Compare the **same** dashboard identity/rows/digest/epoch before and after **each** direction.
  Refuse a pre-rollback V2 expected generation. Scope registry injection only to the existing
  **in-process definition seam**, and label that proof separately from any live candidate check
  (088 L134–136). Preserve scoped cleanup; **correct** the existing `reverse_v2_to_v1`
  revision-1 no-op claim; report a real incompatibility rather than substituting a dashboard.
  Record identities **before** any apply. EI-2 (§6).
- **Meaningful behaviour / integration tests (why each is non-trivial):**
  1. Reverse transition on the **same** dashboard: V2 fingerprint/revision → frozen V1
     fingerprint with **increased** revision. The defect-revealing test.
  2. Same identity/rows/digest/epoch compared before/after each direction — real continuity check.
  3. Pre-rollback V2 expected generation refused (fence) — real epoch/generation fence.
  4. Prepared-old-binding cannot publish under the new definition (preserved from batch 1).
- **Acceptance evidence to return:** the genuine reverse with observed identities and increased
  revision; the fence refusals; sanitized rehearsal evidence + exact candidate commands;
  teardown + absent-network proof; EI-2 assertions (`release_authorization_inferred is False`,
  `closed_gates == []`).
- **Status:** `pending`
- **Agent notes:** _(empty)_

---

## 3. Environment plan

### 3.1 Poppler on the host (085, 092)

**Corrected fact (C-2, §1).** Poppler is **absent** on this host: `Get-Command
pdfinfo,pdffonts,pdftotext,pdftoppm` returns nothing; `$env:USERPROFILE\scoop\apps\poppler` does
not exist; `$env:MKOBI_POPPLER_BIN` is empty. Scoop **is** installed
(`C:\Users\Om\scoop\shims\scoop.ps1`, buckets `main` + `extras`). The brief's "already installed"
premise is wrong and must not be relied on.

**Recommended enabling step (operator-run, user scope):**

```powershell
scoop install poppler
pdfinfo -v ; pdffonts -v ; pdftotext -v   # record the version lines as evidence
```

Record the version lines into 085's evidence (`artifact.tool_versions`) and 092's test
environment. If Poppler is installed somewhere not on PATH, set `MKOBI_POPPLER_BIN=<dir>`
(the inspector's existing override) and record that.

**Fallback (if the host install is unavailable):** a **pinned, digest-recorded container** that
carries the full Poppler toolchain, run by the **operator** on a Docker-capable shell, producing
the real capture for 085. The operator records the image's immutable digest with the capture.
The container fallback does **not** satisfy 092's three-host-shape matrix (see below); 092
remains a host-native vitest task.

**Who installs, and when.** The **operator/consumer of this plan performs the `scoop install
poppler` before 085 starts** — this is a one-time, user-scoped host action, not an implementor
task (implementors must not mutate host tooling as a build step). The enabling step runs
**after 089 and before task 5 (085)** in §1's order. It must be done **before 092's
`pdfinfo`-only case can be exercised as a real shape** — see the ordering note next.

**Ordering so 092 can test the real three shapes.** 092 runs **first** (position 1). Its three
required host shapes are:

| Shape | When it is observable | How 092 tests it |
|---|---|---|
| No Poppler | Currently true on this host (before install) | Real: PATH/override with no executable → exit 2 |
| `pdfinfo`-only | Only exists **transiently** during/after a partial install | Simulated through the `MKOBI_POPPLER_BIN` override pointing at a dir containing **only** `pdfinfo` (a stub/shim that answers `-v`), so the shape is deterministic and reproducible |
| Full toolchain | After `scoop install poppler` | Real, **gated** on all required executables being present; labelled as the complete-toolchain smoke |

Because a real `pdfinfo`-only host is a transient state, 092 **must** construct it via the
`MKOBI_POPPLER_BIN` override rather than relying on the host's actual install state — this is
exactly what 092's `files`/`changes` require. The operator's `scoop install poppler` therefore
only needs to precede 085; when it lands, 092 (already green) exercises its **full-toolchain
gated** branch on the next `fe-test` run. Negating sequence risk: if Poppler is installed
**before** 092 runs, 092's no-Poppler case must be driven by an override pointing at an empty
dir, not by the host's absence of tools.

### 3.2 The derived tools image identity (086)

086 must reference the **derived** image — the image that actually contains `/app/.venv/bin/python`,
`uv` and `libmagic1` — not the upstream `python:3.12-slim-bookworm@sha256:54c85f3c…` FROM digest
(086 L41–42; 39 L14). That image is the `base` stage of `docker/Dockerfile`, built by the `tools`
service in `docker/docker-compose.override.yml` (086 L31–34).

**How to obtain and record the immutable identity (operator-run):**

```powershell
docker compose -f docker/docker-compose.override.yml build tools    # build the derived base stage
docker image inspect --format '{{index .RepoDigests 0}}' mkobi-tools:latest
# If the locally built tag has no RepoDigest (local-only build), record instead:
docker image inspect --format '{{.Id}}' mkobi-tools:latest          # immutable local content id
```

Record whichever identity is stable — a registry `name@sha256:<64 hex>` if pushed, otherwise the
local image **content ID** (`sha256:…`). The documented 086 command must reference that recorded
identity and execute verbatim under `--network none`. The `mkobi-tools:latest` **tag alone is
mutable and must not be used** as the recorded identity (086 L33–34).

### 3.3 Poppler / image enabling summary and order in §1

1. **Before task 5 (085):** operator runs `scoop install poppler` and records `-v` lines (or sets up the pinned container fallback and records its digest).
2. **Before task 6 (086):** operator builds the derived `tools` image and records its immutable identity (§3.2).
3. **Task 7 (081):** requires a **Docker-capable host shell** (§4).
4. **Tasks 8–9 (082, 088):** require the same Docker-capable host shell.

None of these enabling steps is an implementor code task; they are operator preconditions
recorded in each task's evidence.

---

## 4. Docker capacity policy (081 / 082 / 088)

One Docker daemon. 081, 082 and 088 each need **one disposable Compose project** with its own
Postgres + Redis. Strictly serial, never overlapping, never sharing a project/volume.

- **Naming:** explicit task-scoped project names — `mkobi-081-probe`, `mkobi-082-stage`,
  `mkobi-088-candidate`. Never reuse `mkobi` or `mkobi-test`.
- **Start:** reproducible start command recorded in the task evidence; free loopback ports
  (dev holds `:8010`/`:5173`; test holds `:15434`/`:6381`).
- **Teardown contract (per task, mandatory):**
  `docker compose -p <owned-project> down -v --remove-orphans`, then an **absent-network proof**
  (`docker network ls` filtered on the project name → empty; also empty volumes/containers).
  Evidence must name the project and show the network gone. The dev/test stacks must be untouched.
- **081 portability:** the two-origin proof needs the real `mkobi/app` image (or equivalent) on
  a Docker-capable host, not the `test-app` runner.
- **Wave de-Dock:** 085/086 are host-native/single-container; run them before the Docker wave
  (§1 order already does this). After 088, confirm all three projects are torn down.

**Key design constraint (081 AC2, 082 live staging).** The `test-app` image has **no Docker
CLI** — verified:
`docker run --rm --entrypoint sh mkobi-tools:latest -c "command -v docker || echo NO-DOCKER-CLI"`
→ `NO-DOCKER-CLI` (validate-081-088-batch L69). Therefore:

- 081's **live two-origin HTTP capture** and 082's **live staging** cannot be driven from the
  test runner's Python process. They must be driven from the **host shell** — an
  **operator-capable process** that can call `docker`/`docker compose` directly — with the test
  modules' fixture/probe code reused as a library where possible.
- 088's candidate render is likewise operator/host-driven for the live check; the in-process
  rehearsal (ASGITransport) covers the transition logic and fences.
- The three documented no-Docker-CLI skips (`browser_stage.py`, `live_fixture.py`,
  `managed_batch_rehearsal_stage.py`) remain until the host drives them.

---

## 5. 089 risk section — production blast radius

089 is the **only** task in the batch authorised to touch `src/mkobi/**` (089 L16;
audit §4.1). Defect at `src/mkobi/db/starter.py:276–277`:
`if self._config.env == EnvironmentEnum.TEST or self._config.recreate_test_db: await
self.recreate_test_database()`; `ensure_admin_user()` runs at `:265`, **before** the reset block
(comment at `:263`), so a bootstrap admin is created then destroyed on every test-tier startup.

### 5.1 Exact behavioural contract to implement

1. **`recreate_test_db` is the sole startup reset request.** Drop the `ENV == TEST` disjunct
   from the startup reset condition.
2. **`ENV=test` alone preserves data.** A second test-tier startup with the flag unset must not
   recreate.
3. **An explicitly requested reset happens before subsequent startup work** against that
   reset database (ordering: reset → then remaining startup steps that depend on it).
4. **The configured admin is seeded after the final reset and schema init** — move
   `ensure_admin_user()` to after the (optional) reset so the seeded admin survives.
5. **Preserve the existing gates inside `recreate_test_database`:** the environment gate
   (`:305`, "configured environment is test") and the name gate (`:326`,
   `assert_safe_test_database_name`) — both must still refuse **before** any destructive SQL.
6. **No new flag, no production-default change, no migration, no alternate initializer.**
7. **Preserve direct recreation** from the pytest session fixture (`setup_test_database`) and
   the explicit CLI path (`:806 asyncio.run(starter.recreate_test_database())`).

### 5.2 Blast radius

- Every test-tier API startup: `src/mkobi/app.py` logs `Initializing application...` then
  `await starter.startup()`.
- The pytest session fixture `setup_test_database` (owned DB `bidb_test_<token>`) — must
  **still recreate** (it calls recreation directly, not via the flag).
- The explicit CLI path.
- Any harness that reached `startup()` expecting a reset (e.g. the 082 origin — but 082 uses
  `lifespan="off"`, so it is unaffected either way; do **not** couple the tasks).

### 5.3 Tests that currently pin the WRONG behaviour — replace, not delete

- `tests/dashboard_packages/test_theiss_v2_browser_stage.py::test_starting_the_application_lifespan_would_recreate_the_database`
  — asserts `recreate is True` when `ENV=test` (L259–261: "the test tier alone triggers
  recreation; if this changes … this guard can be revised"). **Replace** it with a behavioral
  regression for the corrected startup contract (reset **only** on `recreate_test_db`), per
  089 L22–23.
- **Sibling guard whose survival must be decided:**
  `test_the_stage_origin_does_not_run_the_application_lifespan` (L208–232) asserts the 082
  origin does not log `Initializing application...`. Once `ENV=test` no longer resets, 082
  *may* be able to run the real lifespan — but **089 must not change 082's `lifespan="off"`**
  (082's scope is binding + worker + retained handoff; 082 §5). **Decision for the Implementor:**
  keep the sibling guard (the origin's `lifespan="off"` remains a valid, harmless choice) and
  leave 082's stage untouched; only the *reason* string in the guard may be updated to stop
  citing the (now-fixed) auto-reset. Document the decision in 089's agent-notes.

### 5.4 Regression suite to define

1. **Two test-tier startups with reset disabled** preserve a sentinel row **and** a usable admin
   login (proves both the data-preservation and the admin-survival fixes).
2. **An explicit reset** removes the sentinel **and** leaves the configured admin usable after
   startup (proves the moved `ensure_admin_user`).
3. **Production-tier reset refusal** and **unsafe-name refusal** still occur **before** any
   destructive SQL (proves the preserved gates are not bypassed by the reorder).
4. Cover configurations where the application and test database URLs **match and differ**
   (089 L22).
5. Run `tests/test_starter.py`, `tests/test_starter_recreate_lock.py`,
   `tests/dashboard_packages/test_theiss_v2_browser_stage.py`, plus the whole
   `tests/dashboard_packages` + `tests/test_data_worker.py` ordering unit (to prove no
   D-1-class regression), through `.\Makefile.ps1 test-select`.

### 5.5 089 validation demands

- `src/mkobi/db/starter.py` is the **only** `src/` change; ruff + source mypy clean on it.
- No new flag / production-default change / migration / alternate initializer (grep-verifiable).
- The replaced test asserts the **corrected** contract and provably fails against the old behaviour.

---

## 6. Evidence-integrity callouts

- **EI-1 — 081 must not reuse the stale artifact.** `.ai/tmp/gate-handoff-20261109-49eeeb39/`
  is stale (pre-077/078; packaged defaults `max_rows_total=20000`, `max_rows_per_graph=2000`; a
  `v1_retained` dashboard with V2 fingerprint `70493e…` / `published_revision: null`). 081 must
  produce a **fresh** two-origin capture, not feed the 079 literals or this handoff into the
  checker (plan 38 §3 EI-1; 039 audit L442–443). The directory still exists on disk.
- **EI-2 — no task closes a release gate.** 081–092 **prepare evidence only**. None closes
  `G-PRESENTATION`, `G-B05`, `G-EXPORT`, `G-BATCH-ACCEPT`, `G-CANDIDATE`, `G-INSTALLED`,
  `G-SIZING` or `G-FINAL` (plan 38 §3 EI-2; 088 L101–105 asserts it in code). Every owning
  milestone (`DV2-3-VERIFY`, `DV2-4`, `DV2-5`, `B07`) stays **Blocked**.
- **EI-3 — reopened tasks keep their original IDs and preserve the original requirements.**
  081, 082, 085, 086, 088 retain IDs and their delivered outcome; the `codex_review` addenda are
  the only correction mechanism. Implementors edit **only** under the attributed addendum —
  never rewrite the original fields (validate-081-088-recheck §3 confirms this discipline held).
- **EI-4 — the 083/084 DONE records need the cosmetic N-2 correction pass.** Assign to the task
  that best owns it: **086** (the task that edits `docs/06-backend/testing.md` and the
  documentation surface) **is the natural owner** — but N-2 touches `.ai/tasks/done/083-…_DONE.yaml`
  and `.ai/tasks/done/084-…_DONE.yaml`, which are **not** in 086's `files`. Therefore, treat
  N-2 as an **explicit non-task chore for the operator/Tech Lead**, listed here so it is not lost:
  - `.ai/tasks/done/084-…_DONE.yaml` — make `corrected_command` executable from the repo root
    (use `--png ../.ai/tmp/084/e2e/mkobi-g01.png`, or state the working directory).
  - `.ai/tasks/done/083-…_DONE.yaml` — correct the `fix:` line to "71 passed" (agrees with
    `minimal_repro`) and quote the candidate/tick figures as run-specific.
  Alternatively, if the operator prefers it inside a task, **092** (the first frontend task,
  already editing the PDF surface) or **085** could fold it in as an attributed addendum — but
  neither lists those DONE files, so an operator-run chore is the lower-risk home.

---

## 7. Risk register — what a Validator must check per task

| Task | Risk | Validator must check |
|---|---|---|
| **092** | Low — could still assume a complete toolchain. | (a) passes on no-Poppler / `pdfinfo`-only / full-toolchain shapes; (b) `pdfinfo`-only → exit **2** with sanitized unavailable evidence; (c) complete-toolchain check is **gated** on all executables and labelled; (d) **no mock** counts as a real pass; (e) production CLI unchanged. |
| **091** | Medium — evidenced input destruction; must cover both inspectors. | (a) identical/relative/symlink/hard-link aliases refused for **both** PNG and PDF; (b) **both input digests unchanged** after refusal; (c) distinct output still writable; (d) refusal precedes writes on failure/unavailable verdicts too. |
| **090** | Medium — bound could be off-by-one or bypassable by a growing file. | (a) boundary-size supported, +1 refused for PNG **and** snapshot; (b) IHDR > 16,777,216 pixels refused; (c) growing input: read bound observed, refusal **before** decode/hash; (d) ceilings **restated**, not imported from production; (e) 084 fixture still passes. |
| **089** | **High — production blast radius.** | §5.5: only `src/mkobi/db/starter.py` changes; the corrected-contract test **fails** on old behaviour; two-startup sentinel + admin login preserved; explicit reset removes sentinel and admin usable; production-tier + unsafe-name refusals **before destructive SQL**; no new flag/default/migration/initializer; ruff + source mypy clean; `tests/dashboard_packages` + `tests/test_data_worker.py` ordering unit green. |
| **085** | Medium — real Poppler must actually run; oracle must not reuse writer. | (a) a **real passing** inspection with recorded Poppler versions; (b) four real defect captures fail; (c) the ≤64 MiB + 1 byte and metadata-expectation bounds refuse; (d) `-custom` used; `pdfInlineInfo` retired or justified; (e) measured-vs-planned `label_pt` separated; (f) planner/writer used **only** to generate fixtures; (g) shaped tests **relabelled** as parser tests only after a real pass. |
| **086** | Medium — could still pin the wrong image; timeout may be fake. | (a) documented command executes **verbatim** on the **derived** image under `--network none`; (b) derived image identity recorded (not the upstream FROM digest, not the mutable tag); (c) missing/tampered/complete synthetic cases; (d) a **real running deadline** (not `--stop-timeout`); (e) former reproduction claim corrected; (f) no download / no container left. |
| **081** | Medium — stale artifact could mask the result. | (a) a **fresh** two-origin capture exists (not the 079 literals, not `gate-handoff-20261109-49eeeb39/`); (b) actual resolved caps + scoped/combined totals recorded; (c) totals ≤ effective cap; (d) decision (cap-mismatch vs defect) with reproduction; (e) `src/mkobi/**` untouched; (f) teardown + absent-network proof. |
| **082** | **High — live staging integrity.** | (a) a **retained** live target was handed off (not torn down before); (b) frozen V1 **binding** fingerprint + V1 query shape asserted; (c) **worker** publishes **non-empty** V1 and V2 rows; (d) G11 centres **derived** from returned data; (e) candidate frontend digest + image identity recorded; (f) ownership before writes; (g) teardown + absent-network; (h) 081's row-budget code not a dependency. |
| **088** | **High — live staging integrity; must not infer release authorization.** | (a) reverse runs on the **same** dashboard from observed V2 → frozen V1 with **increased** revision (no second sandbox, no row-copy substitute); (b) same identity/rows/digest/epoch compared before/after each direction; (c) pre-rollback V2 generation refused; (d) prepared-old-binding cannot publish; (e) identities recorded **before** apply; (f) EI-2 asserted in code; (g) registry-injection proof labelled separately from the live check; (h) teardown + absent-network. |

---

## 8. Progress log

- 2026-11-11 — roadmap created from audit-batch2-081-092.md — [Planner]
- 2026-11-11 — 092 `35dae2eb` (three host shapes, `.cmd` shim rejected by Node hardening → compiled C# shim; inspection 51/1), 091 `7f8b42a2` (alias matrix, inputs byte-identical, 69/1), 090 `37fa7d81` (12 MiB / 256 KiB / 16,777,216 px, refuses before read, 79/1) — [Implementor]
- 2026-11-11 — 089 `bee751b0`: `recreate_test_db` is the sole startup reset; admin seeded after it. `-k starter` 77 passed; ordering unit 1235/3 unchanged — [Implementor]
- 2026-11-11 — 085 `33f35d4e`: Poppler 26.09.0 installed user-scoped; **first genuine end-to-end pass** (exit 0, 4 A3 pages, 9 checks) and it exposed two real parser defects; `pdfInlineInfo` retired; 64 MiB + 256 KiB bounds; inspection 94 passed — [Implementor]
- 2026-11-11 — 086 `1d387990`: derived image `mkobi-tools@sha256:b73389d3…` recorded; pre-fix OCI failure reproduced; real deadline (`timeout --foreground` + `docker rm -f`) proven (exit 137, container absent); 209 passed — [Implementor]
- 2026-11-11 — 081 `95e11260` + `c64a9bbf`: live two-origin run proves market 39 / structure 42 / combined 57 under effective 61/15; fixed the recommended-cap regression my own W-1 fix introduced; 191 passed — [Implementor]
- 2026-11-11 — 082 `6291f3a9` (in-container seam failed: the running server never enters `_load_definition`), then `a3542cd5` corrected it to the 083 pattern — in-process seeding against the staged DB, served over the socket. Retained target at `:18100` until `2026-11-11T21:14:34Z` — [Implementor]
- 2026-11-11 — 088 `2d1be8eb`: genuine reverse on the same dashboard, revision 2→3, exact-id preservation, both stale-generation fences 409, both prepared-batch fences — [Implementor]
- 2026-11-11 — all nine delivered; batch Validator gate next — [Tech Lead]
- 2026-11-11 — batch Validator: all nine PASS on completeness; 082 handoff defects (stale id, RW mounts, envelope drift, EI-2 absent) and record hygiene found — [Validator]
- 2026-11-11 — 082 `ebfa0c06`: handoff now refused unless the live origin serves every recorded id; atomic replace; mounts read-only; envelope at `2d1be8eb` dirty with 20 paths; EI-2 asserted. Fresh target `:18100` until `23:01:57Z` — [Implementor]
- 2026-11-11 — records `a90080d2`: 081 live findings resolved, 086/088/089 hashes filled, 083 count reconciled to 71, 084 corrected command — [Implementor]
- 2026-11-11 — final gates: full suite 1 failed / 3152 passed / 13 skipped (the failure is pre-existing graph-row test isolation, deterministic under the `dashboard_packages` prefix, passes in isolation); ordering unit 1256/3; frontend 690 passed, lint+build clean; ruff clean; declared mypy gate 144 files success — [Validator]
- 2026-11-11 — docs `830ce19d` + `5fc18b0a`: bootstrap doc aligned to the builder, structural parity for **both** documented invocations, and a real `PYTHONPATH` bug exposed and fixed — [docs-specialist] + [Implementor]

## 9. Batch outcome

All nine tasks delivered. Final verdict: **PASS-WITH-NOTES**. No task closed a release gate (EI-2).

| Task | Commits | Outcome |
|---|---|---|
| 081 | `95e11260`, `c64a9bbf` | Fresh live two-origin capture: market 39 / structure 42 / combined 57 under effective 61/15; recommended cap kept out of the observed bound. |
| 082 | `6291f3a9`, `a3542cd5`, `ebfa0c06` | Retained target with a genuine frozen-V1 binding, real worker publication, socket-proven V1/V2 shapes, atomic verified handoff, read-only mounts, EI-2. |
| 085 | `33f35d4e` | First genuine Poppler pass; two real parser defects fixed; `pdfInlineInfo` retired; 64 MiB / 256 KiB bounds. |
| 086 | `1d387990`, `830ce19d`, `5fc18b0a` | Derived image identity, real deadline, both documented invocations structurally parity-pinned, `PYTHONPATH` bug fixed. |
| 088 | `2d1be8eb` | Genuine reverse on the same dashboard 2→3, exact-id preservation, both fences. |
| 089 | `bee751b0` | `recreate_test_db` is the sole startup reset; admin survives it; the only `src/` change. |
| 090 | `37fa7d81` | 12 MiB / 256 KiB / 16,777,216 px, refused before read. |
| 091 | `7f8b42a2` | Alias matrix refused for both inspectors and both CLIs; inputs byte-identical. |
| 092 | `35dae2eb` | Three host shapes, host-independent, no mock counts as a pass. |

**Carried forward for Codex:** the 082 target is a **dirty-tree snapshot at `2d1be8eb`**, unconsumed, expiring `2026-11-11T23:01:57Z`. R-1 (graph-row test isolation: `test_admin_role_caller_sees_every_graph`) is pre-existing and should be scheduled before the next full-suite gate is trusted. 088's live reverse remains limited to the in-process definition seam (recorded as `live_reverse_requirement`).
