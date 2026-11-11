# Theiss acceptance preparation — batch 081–088

Historical execution record. The [Codex acceptance review](codex/39-theiss-batch-081-088-review.md) reopens 081, 082, 085, 086 and 088 and governs corrective dispatch. The progress log below records implementation reports.

Batch execution plan created 2026-11-10 from [audit-081-088](../tmp/audit-081-088.md)
(verified at HEAD `3204e0d5`, branch `feat/react`). Use the [Theiss roadmap](codex/theiss-roadmap.md)
for milestone status and blockers. This plan sequences the batch from
[plan 37](codex/37-theiss-parallel-acceptance-preparation.md).

Scope: execution ordering, dependency edges, Docker capacity policy, per-task
semantic specification, evidence-integrity callouts, risk register, serialization
rules. Carrier/scheduling only — the task YAMLs in `.ai/tasks/todo/` remain the
contract of record for each task's own acceptance criteria.

## 1. Execution order and dependency graph

Authoritative order (strict serial queue; repo rule = one implementor at a time,
`.kilo/rules/commands.md`):

```
081 ──▶ 082 ──▶ 083 ──▶ 088 ──▶ 087 ──▶ 086 ──▶ 084 ──▶ 085
```

At batch planning, all eight tasks had satisfied task dependencies. The order above
serializes shared files and Docker capacity. The YAML dependency edges are:

```
081 ← 079(done)
082 ← 079(done)
083 ← 024(done), 079(done)
088 ← 025(done), 079(done)
087 ← 073(done), 080(done)
086 ← 065(done), 071(done)
084 ← 008(done), 038(done)
085 ← 031(done), 032(done), 038(done)
```

| # | Task | One-line rationale for this position | Type | Docker class | Risk |
|---|---|---|---|---|---|
| 1 | [081](../tasks/done/081-verify-effective-presentation-row-budget_DONE.yaml) | Reconcile the row-cap evidence for `G-PRESENTATION`. Shares the probe and fixture with 082, so land first in this batch. | implementation | disposable project (two-origin proof) | high |
| 2 | [082](../tasks/todo/082-stage-owned-browser-acceptance-fixture.yaml) | Recreates the 079 handoff into a staged browser target; shares the probe+fixture with 081, so it must serialize after 081 to avoid concurrent edits. | verification | disposable project | high |
| 3 | [083](../tasks/done/083-rehearse-managed-batch-api-acceptance_DONE.yaml) | Independent of 081/082 files (batch API + worker); placed here so B06 evidence lands while 088's candidate prep is still scoped. | verification | disposable project | high |
| 4 | [088](../tasks/done/088-rehearse-compatible-package-rollback_DONE.yaml) | Package preview/apply + rollback rehearsal; shares no file with 081–083 but needs Docker capacity → keep it last of the Docker-heavy group. | verification | disposable project | high |
| 5 | [087](../tasks/done/087-generate-private-sizing-inventory-manifest_DONE.yaml) | Sizing-CLI inventory generator; touches only `theiss_sizing_cli.py` (080 is done); no overlap with the Docker group. De-Dock the host between the two Docker waves. | implementation | host-native (synthetic files) | medium |
| 6 | [086](../tasks/done/086-make-offline-wheel-verification-bootstrap-runnable_DONE.yaml) | Offline wheel verifier doc + preflight dry run; one throwaway `--network none` container; independent of 087. Doc edit must precede 087 if both touch `docs/06-backend/testing.md`. | implementation | single throwaway container | medium |
| 7 | [084](../tasks/done/084-inspect-dashboard-png-acceptance-artifacts_DONE.yaml) | Host-native PNG inspection; no Python overlap; lighter than 085. | implementation | host-native (npm/vitest) | medium |
| 8 | [085](../tasks/done/085-inspect-dashboard-pdf-acceptance-artifacts_DONE.yaml) | Host-native PDF inspection; heaviest research (Poppler invocation on Windows); last so its research can absorb any earlier slippage. | implementation | host-native (npm + optional Poppler) | medium |

Order rationale in one line: **the only defect-revealing task first (081), its
shared-file sibling next (082), the independent Docker rehearsals (083, 088), then
the host-native preparation tasks (087, 086, 084, 085) with 086 before 087 only
where the shared doc demands it.**

## 2. Docker capacity policy

The host has one Docker daemon (server 29.9.2, cgroup v2). Tasks 081, 082, 083 and
088 each need a **disposable Compose project** with its own Postgres + Redis and
synthetic candidate/FK data.

- **Strictly serial.** 081, 082, 083, 088 run one at a time, in the order above.
  Never overlap two disposable projects; never share a project or volume between
  two of these tasks.
- **Teardown contract (per task, mandatory).** Each task must end with
  `docker compose -p <owned-project> down -v --remove-orphans`, then a **verification
  that the project's own network is absent** (the failure mode validate-075-080 W-1
  recorded for the 079 project, `mkobi-079-probe_default`, now resolved by
  `828f035c`/`3204e0d5`). Evidence must name the project and show the network gone
  (`docker network ls` filtered empty).
- **Naming.** Each disposable project uses an explicit, task-scoped project name
  (e.g. `mkobi-081-probe`, `mkobi-082-stage`, `mkobi-083-batch`, `mkobi-088-candidate`).
  Never reuse `mkobi` or `mkobi-test`.
- **Ports.** Use free loopback ports; the dev stack holds `:8010`/`:5173` and the
  test stack holds `:15434`/`:6381`.
- **Host-native / single-container group (084, 085, 086, 087).**
  - 084, 085: host-native npm/vitest; no long-lived services, no disposable Compose
    project.
  - 086: one disposable `--network none` container from the pinned tools image; no
    project, no volume to keep.
  - 087: synthetic files only; no Docker service.
- **De-Dock between waves.** Run 081→082→083→088 as the Docker wave, then confirm
  all four projects are torn down and their networks absent before starting
  087→086→084→085.

## 3. Mandatory evidence-integrity callouts

**[EI-1] — 081 must decide cap-mismatch vs service-defect, and must not reuse the
stale artifact.**
A well-formed response cannot return more rows than `max_rows_total` (the server
loop subtracts each emitted chart's returned rows; limited charts add 0). The 079
record's `combined.total_returned_rows=45` against
`calibrated_budget.max_rows_total=42` is therefore either **(a) a cap mismatch**
(the live capture ran under a different resolved `DATA__MAX_ROWS_TOTAL` than the 42
recorded) or **(b) a genuine service/metering defect**. 081 must record **which**
occurred and, if the service genuinely exceeds its cap, return the **minimal
reproduction** for Codex to scope. 081 must **NOT reuse**
`.ai/tmp/gate-handoff-20261109-49eeeb39/` as its input: that artifact predates
077/078, still carries the packaged defaults (`max_rows_total=20000`,
`max_rows_per_graph=2000`) and a `v1_retained` dashboard with the V2 fingerprint
`70493e…` / `published_revision: null`. It produced the 079 "42/45" figures and is
stale relative to HEAD.

**[EI-2] — None of these tasks closes a release gate.**
081–088 **prepare evidence only**. None closes `G-PRESENTATION`, `G-B05`,
`G-EXPORT`, `G-BATCH-ACCEPT`, `G-CANDIDATE`, `G-INSTALLED`, `G-SIZING` or
`G-FINAL`. Do not infer release authorization; this is stated in 088's own
pass-criteria and reaffirmed by plan 37's gate report.

## 4. Per-task specifications

Constraints applying to **every** task below (not repeated per task): harness-only —
**never edit `src/mkobi/**`**; English only; no `print()` (logger only, except
container-executed script *strings*); typed Pydantic v2 + `StrEnum` for constants;
follow existing patterns; work only under `.ai/tmp`, `tests/**`, `frontend/**`
(084/085) and `docs/**`. 084/085 inspection must stay **independent of production
export code** (AGENTS.md #2 + the export contract). Run POSIX/Docker-backed modules
through `.\Makefile.ps1 test-select …`; the Windows host cannot run `import magic`,
`os.statvfs`, `/proc/self/cgroup`.

### 4.1 — 081 Reconcile the secondary's effective row cap

- **Goal (one line):** Bind the probe to the secondary's actual resolved
  per-request/per-graph caps, add the count-vs-effective-cap reconciliation it
  lacks, and decide cap-mismatch vs service-defect without reusing the stale
  artifact.
- **Files / symbols to touch:**
  - `tests/dashboard_packages/theiss_v2_live_checks.py` — `_probe_independent_budgets`,
    `recheck_independent_budgets`, `_require_scoped_chart_set`, `_budget_body` /
    `_budget_body_from`, `_filter_context` / `_filter_context_from`,
    `MARKET_CHART_IDS` / `STRUCTURE_CHART_IDS` / `MARKETS_PLUS_STRUCTURE`, `_main`.
  - `tests/dashboard_packages/test_theiss_v2_live_checks.py` — focused cases for the
    new reconciliation.
  - `tests/dashboard_packages/theiss_v2_live_fixture.py` — `derive_row_budget`,
    `calibrate_row_budget`, `_calibrated_interval`, `_fitted_total`,
    `_per_graph_minimum`, `RowBudget.bounds()`, `BUDGET_SOURCE`.
  - `tests/dashboard_packages/test_theiss_v2_live_fixture.py`.
- **Constraints:** Do **not** edit `dashboard_query_service.py` — a service defect
  is *reported*, not fixed here. Record recommended vs effective limits separately.
  Refuse a mismatched capture or configuration before claiming independent budgets.
  Never read the stale `gate-handoff-20261109-49eeeb39/` as input.
- **Meaningful behaviour / integration tests (required, and why not trivial):**
  1. A case with `total_returned_rows=45` under effective cap 42 **must fail** (the
     exact production defect signature — a pure-internal unit test of the helper
     would not prove the probe rejects the real 079 evidence).
  2. A distinct effective cap of 45 **must pass only** with matching captured
     configuration **and** bounded complete scoped results (proves the reconciliation
     is a real count-vs-cap gate, not a tautology).
  3. Run the existing two-origin synthetic HTTP proof end-to-end (proves the live
     probe path, not just the pure function).
- **Acceptance evidence to return:** the actual resolved cap; scoped totals
  (market/structure) and combined totals; the recorded decision
  (cap-mismatch vs service-defect) with the reproduction command; and, if a defect,
  the minimal reproduction for Codex.
- **Status:** `done` (commit `bdc07e41`)
- **Agent notes:** Reconciler added as `_require_row_budget_contract` (five clauses) plus `_require_limited_combined`; effective cap attested by the manifest, recommended/scoped/effective/configured recorded separately. Verdict: **cap/build mismatch, not a service defect** — the 079 combined record is the pre-`40017a69` running-total semantic (limited charts carry rows), refused under both 42 and 45. Research established HEAD cannot exceed `max_rows_total` (`research-081-row-budget-contract.md`). No `src/mkobi/**` change. 186 passed / 1 pre-existing skip; no live two-origin proof — the `test-app` image has no Docker CLI, so the recorded 079 figures were used as synthetic input. Stale `gate-handoff-20261109-49eeeb39/` not used. — [081]

### 4.2 — 082 Stage the owned presentation target for browser acceptance

- **Goal (one line):** Recreate the 079 synthetic handoff as a staged, disposable
  browser target serving the pinned candidate frontend at the isolated API origin,
  and hand the URLs to Codex.
- **Files / symbols to touch:**
  - `tests/dashboard_packages/theiss_v2_live_fixture.py` — `prepare_presentation_fixture`,
    `ReadFrozenV1` / `FROZEN_V1_REVISION` / `read_frozen_v1`, `_dashboard_binding`,
    `_budget_document`, `probe_invocation()`, the runbook emitter.
  - `tests/dashboard_packages/theiss_v2_live_checks.py` — `_probe_v1`,
    `_probe_options`, `_main` / `__main__` guard.
- **Constraints:** This is the staging + handoff, **not** new business logic.
  Artifact schema stays `mkobi.theiss.v2.presentation-handoff/v1`. Visual setup must
  **not** depend on 081's row-limit reconciliation. Credentials stay in the run
  environment. Cleanup must touch only the disposable project's resources. The
  candidate's `frontend/dist` is git-ignored, so the bundle must be built or mounted
  deliberately.
- **Meaningful behaviour / integration tests (required, and why not trivial):**
  1. Verify ownership **before** fixture writes (prevents writing to a foreign
     dashboard — not an internal-detail check).
  2. Open the owned dashboard routes and the synthetic G11 centres, plus the retained
     V1 and unmanaged route entry points (proves the real route opens, not just that
     a bundle built).
  3. Reproducible start **and** teardown commands plus absent-network check (proves
     the disposable project is self-contained and re-runnable).
- **Acceptance evidence to return:** exact revision and synthetic dashboard URLs for
  Codex; expected centres and viewport checks; bounded lifetime or owned cleanup
  command; the handoff artifact path; teardown + absent-network proof.
- **Status:** `done` (commit `48728c01`, follow-up `59a8ff42` in §4.2b)
- **Agent notes:** Staging module `theiss_v2_browser_stage.py` plus a 9-check test. Live run on disposable project `mkobi-082-stage` at `http://127.0.0.1:18100` (`mkobi/app:local`, working tree `fc1a1cae`, bundle `sha256 fc7fd822…`); five routes (login, dashboards, owned, retained V1, unmanaged) all 200 `text/html`; G11 centres and 1280×720 / 390×844 viewports recorded. Handoff `.ai/tmp/082-live/browser-handoff.json`, schema `mkobi.theiss.v2.presentation-handoff/v1`, lifetime 120 min. Teardown `down -v --remove-orphans` exit 0; independent `network/volume/ps` filter empty; `mkobi`/`mkobi-test` untouched. Two live defects found and fixed (compose `--env-file` only interpolates → inline credentials; init-scripts mount now absolute). Browser usability does **not** depend on 081's row-budget work. — [082]

### 4.2b — 082 cross-test defect (follow-up)

- **Symptom:** `test_theiss_v2_browser_stage` starts a loopback uvicorn whose lifespan runs `DatabaseStarter.startup()` against the suite's global engine from a second event loop. Run after any DB-using module it kills pytest (`RuntimeError: … attached to a different loop` → `Startup failed after teardown`); it passes only when first or run alone, which is why 083's selection had to exclude it.
- **Required fix:** the 082 stage must not let the browser-side lifespan recreate the database — either drive the fixture through ASGITransport and serve only the static bundle over the socket, or ensure the lifespan never runs `recreate_test_database` under the test tier. It must pass in a full-suite ordering, not only in isolation.
- **Status:** `done` (`59a8ff42`)
- **Fix:** kept the real loopback socket (the browser origin is part of the stage contract) and set `server.config.lifespan = "off"` on the 082 `live_origin`, so the application startup hook — and therefore `recreate_test_database` — never runs. Two regression tests pin it: the served app never logs `Initializing application...`, and the `environment == TEST or recreate_test_db` mechanism is asserted so the guard fails with its reason. A second ordering defect in the 083 fixture (shared pooled engine across loops) was fixed in the same commit with a `NullPool` factory. Evidence: `-k "theiss_v2 or managed_batch"` **283 passed / 3 skipped without `--ignore`**; full `tests/dashboard_packages` 1083 passed / 3 skipped; full `tests/` 3005 passed / 13 skipped / 5 failed.
- **Reported for Codex, not fixed:** (i) `DatabaseStarter.startup()` recreates the database whenever `ENV=test`, so `RECREATE_TEST_DB` is decorative in the test tier and any second process reaching `startup()` drops the DB underneath others; (ii) `ensure_admin_user` runs before that recreation, so a bootstrap admin never survives a test-tier startup. Also pre-existing: 5 `TestReconcilerLoop` failures only in full-suite ordering in `tests/test_data_worker.py`.

### 4.3 — 083 Rehearse B06 publication, overlap and reset through the public API

- **Goal (one line):** Drive the two-member publish → overlap-Cancel → overlap-Load
  → data-only Clear flow through the real public API and worker on an owned
  synthetic dashboard, recording the evidence for the B06 browser handoff.
- **Files / symbols to touch:**
  - `src/mkobi/api/routes/dashboards.py`, `src/mkobi/api/routes/ingestion_batches.py`
    (read/reference only — public routes exercised, not edited).
  - Recipe 8 of `docs/99-reference/agent-verification-playbook.md` (procedure reference).
  - Existing managed-batch API fixtures under `tests/dashboard_packages/**`.
- **Constraints:** Use a **separate** owned synthetic dashboard and worker in a
  disposable project. Bounded status polling only. Change only the owned synthetic
  dashboard and stages; preserve the other synthetic dashboard fixtures. Codex still
  owns the browser upload and cache acceptance gate. Also correct the stale
  `status: blocked` header in `.ai/tasks/done/024-compose-upload-and-reset-actions.md`
  (docs only; the body is the delivered spec).
- **Meaningful behaviour / integration tests (required, and why not trivial):**
  1. Two distinct members published; a synthetic overlap **Cancel** leaves the
     published generation intact (proves the fence — not a mock-status assertion).
  2. A second overlap **Load** applies only its observed warning tuple; authoritative
     completion + query generation reconcile (proves the worker path end-to-end).
  3. Explicit data-only **Clear** bumps the reset epoch and a stale-generation request
     is refused (proves the epoch fence against the real API).
- **Acceptance evidence to return:** sanitized counts, statuses, revisions and the
  exact public commands for the B06 handoff; permission check; teardown + absent-network
  proof.
- **Status:** `done` (commits `7796d1f2` docs, `97d3201e` code)
- **Agent notes:** First attempt blocked on a harness defect: the loopback-uvicorn lifespan calls `DatabaseStarter.startup()`, which recreates the database whenever `ENV=test`, wiping the seeded admin. Root cause documented in `research-083-harness-blocker.md`. Reworked to `httpx.ASGITransport` over `mkobi.main.app` (no lifespan), admin seeded with `hash_password` + genuine `POST /auth/login`, and `run_ingestion_batch` awaited inline (never a worker thread). Evidence: two members completed (source 4 / eligible 4 / aggregate 44, revision 1, 11 charts); overlap Cancel held revision 1→1; overlap Load applied tuple (g=1, wr=1), revision 1→2; Clear set `reset_epoch` 0→1, revision 2→3 and a stale request returned 409 `DASHBOARD_PACKAGE_GENERATION_CONFLICT`. Confirmed in a live disposable `mkobi-083-batch` project with the real `rq-worker`; teardown and absent-network proof clean. Also corrected the stale `status: blocked` header in the 024 DONE record. The cross-test defect it exposed is closed in §4.2b. — [083]

### 4.4 — 088 Rehearse compatible activation and rollback on synthetic data

- **Goal (one line):** On a disposable synthetic candidate, rehearse V1→V2 and the
  compatible reverse transition through the public preview/apply routes and resource
  switch, proving compatibility, retained data/identities and observable fences.
- **Files / symbols to touch:**
  - `src/mkobi/api/routes/dashboard_packages.py` — `POST /packages/{package_key}/preview`
    and `…/apply` (public routes exercised).
  - `src/mkobi/services/dashboard_package_service.py` — `_preview`, `preview`, `apply`
    (behavior referenced, not edited).
  - Plan 26 preview/apply + resource-switch sequence (procedure reference).
  - Existing frozen V1 resource (`tests/dashboard_packages/fixtures/theiss_frozen_v1/`)
    and packaged V2 resource; the existing fenced fixture for prepared-publication checks.
- **Constraints:** Record artifact and definition identities **before** any apply.
  All operations on the owned synthetic project. **No production activation or release
  authorization is inferred** (EI-2). Cleanup scoped to the disposable project.
- **Meaningful behaviour / integration tests (required, and why not trivial):**
  1. Public preview/apply show compatibility and preserve retained data + identities
     in **both** directions (proves the real compatibility contract, not a unit stub).
  2. Definition revision changes; a stale request is refused (epoch/definition fence).
  3. An old prepared binding **cannot publish** under the new definition (fenced
     fixture — proves the published-binding fence at the service boundary).
- **Acceptance evidence to return:** sanitized evidence + exact commands for the
  eventual same-build candidate rehearsal; the compatibility/rollback assertions with
  observed identities; teardown + absent-network proof.
- **Status:** `done` (commit `823dc740`)
- **Agent notes:** `theiss_v2_package_rollback.py` (transport-agnostic `PackageApi` over the public preview/apply routes) plus an `mkobi-088-candidate` stage module and 12 ASGITransport integration tests. Identities recorded before apply: frozen V1 `dfb63bdc…b57` / data contract `51c1ae87…52c0`, revision 1, epoch 0, published `null`, 11 chart runtime ids + 1 layout id. Forward: acknowledgement not required, revision 1→2, contract unchanged, epoch 0, published 1, all identities retained. Reverse: revision restored, V1-shaped request 200 (V2 refused 422). Fences: stale 409 `DASHBOARD_PACKAGE_GENERATION_CONFLICT`, prepared batch at revision 1 fails after apply leaving published revision and rows unchanged. Live `mkobi-088-candidate` came up healthy and reproduced the create/re-apply/switch/422/409 sequence; teardown and absent-network proof clean. Artifact states explicitly: synthetic data only, no production activation, no release authorization, no gates closed. `-k "theiss_v2 or managed_batch"` 295 passed / 3 skipped (baseline 283 + 12). — [088]

### 4.5 — 087 Generate the private sizing input inventory

- **Goal (one line):** Add a read-only callable + command that takes an explicit
  ordered relative-path list under an owned root and emits the ordered `ManifestInput`
  tuple + digest (with byte ceilings and a deadline) as a private draft.
- **Files / symbols to touch:**
  - `tests/dashboard_packages/theiss_sizing_cli.py` — `ManifestInput`, `SizingRunManifest`,
    `load_manifest`, `resolve_inputs`, `ordered_contents_digest`, bounded hashing;
    reuse adjacent helpers in `theiss_prepare_capacity.py` / `theiss_measure_sources.py`.
  - `tests/dashboard_packages/test_theiss_sizing_cli.py`.
- **Constraints:** Reuse existing containment rules and bounded stream hashing. Require
  **finite** member and total byte ceilings and a deadline. Keep paths in the private
  draft; emit only counts and digests in shared output. No wildcard discovery; no source
  bytes written or decompressed. Candidate identity, final settings and approval stay
  with the existing manifest assembly.
- **Meaningful behaviour / integration tests (required, and why not trivial):**
  synthetic tests for **ordering, duplicates, path escapes, replacement, byte ceilings,
  deadline** — each is a real refusal path, not an internal-detail assertion.
- **Acceptance evidence to return:** the generated entries **round-trip** through
  existing `SizingRunManifest` validation and staged-byte verification; the focused
  synthetic test results.
- **Status:** `done` (commit `e2e83d74`)
- **Agent notes:** Generator added to `theiss_sizing_cli.py` — `generate_inventory`, `write_private_draft`, `build_manifest`, `inventory_main`, with `InventoryRefusal`, `InventoryBounds` and shared `MAX_MANIFEST_INPUTS`. 61 new behaviour tests in `test_theiss_sizing_inventory.py`. Round-trip proven three ways: draft → `SizingRunManifest.model_validate` with `ordered_contents_digest` equality, existing `verify_inputs` staged-byte acceptance (same-size replacement → `digest_mismatch`), and a real `prepare_capacity` run returning `COMPLETE` with the draft digest. Refusals exercised: ordering, duplicates (incl. symlink alias), escapes (`..`, absolute, drive, backslash, symlink out, `.`, `//`), replacement (`digest_mismatch`, `draft_replaced`), ceilings (member/total/production, plus `0`/negative/`inf`/`nan` → `invalid_bound`), deadline (past and mid-walk). Proven: every open is `rb`, `glob`/`rglob`/`iterdir` raise if consulted, and the brief carries only counts/digests. `-k sizing` 64 → 125 passed; docs subsection added additively. — [087]

### 4.6 — 086 Make the offline wheel verifier invocation executable

- **Goal (one line):** Replace the non-runnable documented 045 command (plain
  `python:3.12-bookworm`, no working dir, no writable evidence path) with an executable
  offline invocation on the pinned tools image, and expose the existing digest
  preflight as a dry run.
- **Files / symbols to touch:**
  - `tests/dashboard_packages/theiss_installed_release_check.py` — `preflight_wheelhouse`,
    `verify_wheelhouse_digests`, `wheelhouse_from_environment`,
    `RELEASE_WHEELHOUSE_MARKER`, `main`; module docstring's index-free contract.
  - `tests/dashboard_packages/test_theiss_installed_release_check.py`.
  - `docs/06-backend/testing.md` — the wheelhouse invocation section (L553–L558 area).
- **Constraints:** Use the existing credential-free Linux tools image pinned by
  immutable identity — `docker/docker-compose.override.yml` `tools` service, built from
  the `base` stage of `docker/Dockerfile`,
  `python:3.12-slim-bookworm@sha256:54c85f3c…`, with `uv` and `libmagic1`. Document the
  exact **no-network** invocation with the right interpreter, working directory,
  read-only source + wheelhouse, writable owned evidence path, bounded timeout. Reuse
  existing checks; keep package acquisition **outside** the verification invocation. No
  live candidate approval or download.
- **Meaningful behaviour / integration tests (required, and why not trivial):**
  synthetic cache cases **missing / tampered / complete**, plus machine-readable dry-run
  output (proves the documented command reaches the typed preflight inside a disposable
  `--network none` container rather than failing import/`uv` startup).
- **Acceptance evidence to return:** the corrected doc section; the bootstrap proof
  transcript; the dry-run output for each synthetic case; confirmed no download needed.
- **Status:** `done` (commit `ea05f0ca`)
- **Agent notes:** `--dry-run` preflight added to `theiss_installed_release_check.py` (typed `DryRunPreflight` codes, `mkobi.release-dry-run/v1` document) plus `bootstrap_command`, which is the documented argv, and a doc↔builder parity test so the doc cannot drift from the code. The doc example was replaced in place with a pinned-digest invocation (`python:3.12-slim-bookworm@sha256:54c85f3c…`), `--network none --read-only`, explicit `--workdir`, read-only source and wheelhouse mounts, a writable owned evidence path and a bounded stop timeout. Proof inside real `--network none` containers: complete `ok`; missing → `wheels_missing`; tampered → `wheels_mismatched`; the full run reached the real preflight and failed only with the bounded `uv.lock` gap list — not an import/`uv` error. No download; no container left behind. `-k "installed_release or wheelhouse"` 190 → 203 passed. One recorded behaviour change: `_DIGEST_IMAGE` now accepts Docker's valid `name:tag@sha256:<digest>` form. — [086]

### 4.7 — 084 Inspect real dashboard PNG export artifacts headlessly

- **Goal (one line):** Provide the smallest standalone independent PNG inspection entry
  point (extracted from the test decoder) that checks an explicit bounded PNG against an
  expected snapshot file, and emit sanitized pass/refusal facts.
- **Files / symbols to touch:**
  - `frontend/src/features/dashboards/model/managedPngMetadata.test.ts` — the independent
    decoder `decodeChunks`, `decodeItxt`, `fixtureCrc32` (extract/relocate to a bounded
    inspection entry point; note: **no `scripts/` dir exists**).
  - `frontend/src/features/dashboards/model/managedPngMetadata.ts` — the **production**
    writer (reference only — inspection must stay separate from it).
  - A new bounded inspection surface (command or callable) under the allowed frontend tree.
- **Constraints:** Inspection must remain **independent of production export and its
  serializer** (AGENTS.md #2). Read an **explicit bounded** PNG + expected snapshot file
  — no discovery. Evidence must name file digest and dimensions and must **not** echo
  dashboard labels or credentials.
- **Meaningful behaviour / integration tests (required, and why not trivial):** an actual
  synthetic exported PNG passes; **corrupt CRC**, **duplicate metadata**, **incorrect
  snapshot**, **incorrect chart ID** each fail — real decode/refusal behavior, not
  internal-detail checks.
- **Acceptance evidence to return:** the inspection entry-point location; test results;
  a sample sanitized pass/refusal record naming digest + dimensions.
- **Status:** `done` (commit `5840c67d`)
- **Agent notes:** Codec extracted to `inspection/png/pngChunks.ts` (typed bails instead of `expect()`, plus the missing IEND/length guards); callable `inspectManagedChartPng` in `inspection/png/inspectManagedChartPng.ts`; CLI `frontend/scripts/inspect-managed-chart-png.mjs` via `npm run inspect:png` (0 pass / 1 refusal / 3 usage). `managedPngMetadata.ts` untouched; the twin asserts both import allow-lists, so the oracle stays independent of the writer. Evidence is digest, byte count and IHDR dimensions only. 21 inspector tests cover pass plus corrupt CRC, duplicate metadata, snapshot mismatch and chart-ID mismatch, each through the real CLI. Baseline 1088 frontend tests pass; `eslint` and `npm run build` clean. The tests caught three real defects during implementation (decoder walking past IEND, `chart_id` read from the wrong level of the projection, missing `.ts` suffix under Node type stripping). — [084]

### 4.8 — 085 Inspect dashboard PDF acceptance artifacts headlessly

- **Goal (one line):** Provide a callable or exact bounded command recipe using independent
  Poppler tools that checks a real synthetic PDF's page count, A3 geometry, expected text
  and chart positions, embedded fonts and snapshot metadata, with a typed-unavailable path.
- **Files / symbols to touch:**
  - `frontend/src/features/dashboards/ui/managed/managedDashboardPdf.test.ts` — existing
    real pdfmake fixture tests (`node_modules` TTFs, A3-landscape assertions).
  - `frontend/src/features/dashboards/ui/managed/managedDashboardPdf.ts` +
    `managedDashboardPdfPlan.ts` — production encoder/planner (**generate fixtures only,
    never the independent oracle**).
  - A new independent inspection surface (no Poppler command exists in the repo).
- **Constraints:** Use the real bundled `pdfmake` TTFs for fixture generation. **Keep a
  typed unavailable result for missing tools** (`pdfinfo`/`pdftoppm` not confirmed on this
  host). Reuse the planner/writer **only** to generate fixtures, never as the oracle.
  Evidence must separate artifact metrics, font measurements and expected layout inputs,
  and be reusable for Vite dev and production downloads.
- **Meaningful behaviour / integration tests (required, and why not trivial):** a real
  synthetic PDF passes; **wrong page count**, **missing font**, **clipped or missing
  label**, **mismatched snapshot** each fail an applicable check — real geometry/font
  assertions, not internal-detail checks.
- **Acceptance evidence to return:** the inspection command/callable and its
  tool-detection behavior; test results; separated metrics/font/layout evidence.
- **Status:** `done` (commit `8d82917b`)
- **Agent notes:** `inspection/pdf/` splits the work into a toolchain probe, Poppler output parsers, inline-info and expectation readers, the callable `inspectManagedDashboardPdf`, and the `.mjs` entry (`npm run inspect:pdf`, plus `fixture:pdf`). Exit codes: 0 pass / 1 artifact defect / 2 typed unavailable / 3 usage. **Typed-unavailable is demonstrated on this host**, where Poppler really is absent: `outcome=unavailable tool=pdfinfo cause=tool_missing`, exit 2, every check `skipped`, and a stale `MKOBI_POPPLER_BIN` demoted to the same verdict — no `pass` is ever emitted. Four defect classes verified against recorded tool output on a real 4-page A3 artifact: page-count mismatch, missing/non-embedded font, clipped and missing label, snapshot mismatch/missing. Evidence separates `artifact` / `fonts` / `layout_expected` and is path-based, so the same bytes verify from Vite dev or a production download. `managedDashboardPdf.ts` and the planner are used only by `fixture:pdf` and the twin's fixture builder — never as the oracle. Dashboards suite 617 → 646 passed; `tsc -b`, `eslint .` and `build` clean. Operator action for a real pass: install Poppler or set `MKOBI_POPPLER_BIN`, then record `pdfinfo/pdffonts/pdftotext -v`. — [085]

## 5. Research / Validator recommendations (Tech Lead decides)

Recommendations only; each is read-only and does not block the serial queue.

| Task | Recommend | Why (from the audit's research flags) |
|---|---|---|
| 081 | **Narrow read-only Researcher** — one question | Confirm the exact returned-row contract of `dashboard_query_service` (does `consumed` always equal `returned_row_count` for a complete chart; can `count_override`/`OUTPUT_LIMIT` make `sum(returned) > max_rows_total`?). The code says no, so a live 45>42 is a defect or a wrong cap — confirm **before filing**. |
| 082 | **Narrow read-only Researcher** | Binding the exact candidate's built frontend at the isolated API origin on Windows/Docker: `frontend/dist` is git-ignored, so staging must build or mount the bundle deliberately. |
| 085 | **Narrow read-only Researcher** | Poppler availability + the exact `pdfinfo`/`pdftoppm` invocation yielding page count, A3 box geometry, embedded-font list and text positions on this Windows host; define the typed-unavailable path. |
| 088 | **Narrow read-only Researcher** | Plan 26 preview/apply + resource-switch sequence for a synthetic candidate (ordering of identity capture vs apply). |
| 081, 082, 083, 088 | **Validator pass after each** — yes | High-risk tasks; the Validator must independently reproduce the defect decision (081) and the fence/teardown evidence (082/083/088). |
| 083, 084, 085, 086, 087 | **Validator pass optional** | Medium-risk; a Validator pass is warranted only if the returned evidence does not already include the end-to-end reproduction (083) or round-trip proof (087). |

No task here requires a Planner re-pass: the defect/fix shape is already named in
plan 37's gate decisions and §4 above.

## 6. Risk register

| Task | Risk | What a Validator should check |
|---|---|---|
| **081** | **High** — may conceal a *service* metering defect (45>42) or a cap mismatch with different fixes; the stale artifact could mask both. | (a) 45>42 **fails** on the real probe path; (b) a distinct 45 cap passes **only** with matching config + bounded complete scoped results; (c) the stale `gate-handoff-20261109-49eeeb39/` was **not** used as input; (d) the decision and any reproduction command are present; (e) `src/mkobi/**` untouched. |
| **082** | **High** — disposable project could leak resources, write to a foreign dashboard, or serve a rebuilt-but-wrong bundle; visual setup could wrongly depend on 081. | (a) ownership verified **before** writes; (b) the pinned candidate's bundle is served at the isolated origin; (c) route + G11 centres + retained V1 + unmanaged entry points open; (d) teardown `down -v --remove-orphans` + own network absent; (e) target usability does **not** depend on 081. |
| **083** | **High** — could mutate non-owned dashboards or report mock statuses; epoch/fence evidence must be real. | (a) only the owned synthetic dashboard changed; (b) Cancel leaves the published generation intact; (c) Load applies its observed warning tuple; (d) Clear bumps the reset epoch and a stale generation is refused; (e) worker completes authoritatively; (f) teardown + absent-network proof. |
| **088** | **High** — could infer release authorization; identities must be captured before apply; fences must be observable. | (a) identities recorded **before** apply; (b) compatibility + retained data/identities preserved both directions; (c) definition revision changes; (d) stale request refused; (e) prepared binding cannot publish under the new definition; (f) **no** production activation inferred (EI-2); (g) teardown + absent-network proof. |
| **087** | Medium — wildcard discovery, unbounded reads, or leaking paths/settings into shared output. | (a) ordering, duplicates, escapes, replacement, byte ceilings, deadline all enforced; (b) no wildcard discovery; (c) no source bytes written/decompressed; (d) round-trip through `SizingRunManifest` + staged-byte verification; (e) only counts/digests in shared output. |
| **086** | Medium — the doc fix could still fail import/`uv` startup if the pinned image or working dir is wrong. | (a) documented command reaches the typed preflight in a `--network none` container; (b) missing/tampered/complete cases + machine-readable output; (c) pinned immutable image identity; (d) no download / no approval needed. |
| **084** | Medium — inspection could accidentally couple to the production serializer or echo labels/credentials. | (a) inspection independent of production export code; (b) corrupt CRC / duplicate metadata / wrong snapshot / wrong chart ID each fail; (c) evidence names digest + dimensions only, no labels/credentials. |
| **085** | Medium — Poppler may be absent (typed-unavailable must be honored) and the oracle must not reuse the writer. | (a) typed-unavailable path when tools missing; (b) wrong page count / missing font / clipped-or-missing label / mismatched snapshot each fail; (c) planner/writer used **only** to generate fixtures; (d) metrics/font/layout separated. |

## 7. Serialization rules

- **Never interleave edits** to the shared file pair
  `tests/dashboard_packages/theiss_v2_live_checks.py` +
  `theiss_v2_live_fixture.py` — 081 and 082 use both; 081 lands fully before 082 starts.
- **Never interleave edits** to `tests/dashboard_packages/theiss_sizing_cli.py` (087) with
  any other task's edits to that file.
- **Never interleave edits** to
  `tests/dashboard_packages/theiss_installed_release_check.py` (086).
- **Serialize edits to `docs/06-backend/testing.md`** — the SSOT for the test DB and the
  one doc edited by 086/087 (and referenced by 082/083/088). Hold its edits in wave order;
  if both 086 and 087 must touch it, **086 precedes 087**.
- **One implementor at a time; ≤2 subagents; no background agents** (`.kilo/rules/commands.md`).
  Because 081–088 all touch `tests/dashboard_packages/**` (and 084/085 add a frontend
  inspection surface), they are effectively a **serial queue**.
- **Docker serialization:** 081, 082, 083, 088 strictly serial with teardown + absent-network
  verification (§2); de-Dock before the host-native group.

## 8. Progress log

- 2026-11-10 — roadmap created from audit-081-088.md — [Planner]
- 2026-11-10 — research: HEAD cannot exceed `max_rows_total`; 079 45/42 is a pre-`40017a69` capture — [Researcher]
- 2026-11-10 — 081 done, `bdc07e41`, verdict cap/build mismatch — [Implementor]
- 2026-11-10 — 081 validator: PASS-WITH-NOTES; W-1/W-2 closed in `fc1a1cae`, N2 recorded as AC2-unrun addendum — [Implementor]
- 2026-11-10 — 082 done, `48728c01`, live staged target + teardown proof — [Implementor]
- 2026-11-10 — 083 blocked, then root-caused (`DatabaseStarter.startup()` recreates the DB under `ENV=test`) and reworked to ASGITransport — [Researcher]
- 2026-11-10 — 083 done, `7796d1f2` + `97d3201e`, ASGITransport rehearsal + live `mkobi-083-batch` confirmation — [Implementor]
- 2026-11-10 — 083 exposed a pre-existing 082 cross-test defect (loopback lifespan recreates the DB from a second loop); logged as §4.2b — [Implementor]
- 2026-11-10 — §4.2b fixed, `59a8ff42`: 082 lifespan disabled, ordering-independent; 2 findings reported for Codex — [Implementor]
- 2026-11-10 — 088 done, `823dc740`; 087 done, `e2e83d74`; 086 done, `ea05f0ca`; 084 done, `5840c67d`; 085 done, `8d82917b` — [Implementor]
- 2026-11-10 — all eight tasks delivered; batch Validator gate next — [Tech Lead]
- 2026-11-10 — batch Validator: PASS-WITH-NOTES; D-1 (083 rehearsal starved the worker reconciler, mislabelled pre-existing) and D-2 (084 wrong chart id) found — [Validator]
- 2026-11-10 — D-1 + D-2 fixed, `e76ae9a2`; batch recheck PASS — `-k theiss` 681 passed / 3 skipped, ruff clean — [Validator]

## 9. Batch outcome

All eight tasks delivered. Final gate: **PASS**. No commit touched `src/mkobi/**`; every disposable project was torn down with its network verified absent; all eight DONE records are additive-only.

| Task | Commits | Outcome |
|---|---|---|
| 081 | `bdc07e41`, `fc1a1cae` | Cap/build mismatch, not a service defect. AC2 (live two-origin proof) recorded as `not-run` — the `test-app` image has no Docker CLI. **Do not cite 081 as live evidence.** |
| 082 | `48728c01`, `59a8ff42` | Staged browser target + teardown proof; lifespan guard makes it ordering-independent. |
| 083 | `7796d1f2`, `97d3201e`, `e76ae9a2` | ASGITransport rehearsal of publish/Cancel/Load/Clear; later fix retired its batches so the worker reconciler is not starved. |
| 088 | `823dc740` | Compatible V1↔V2 activation and rollback with fences; EI-2 asserted in code. |
| 087 | `e2e83d74` | Private inventory generator with round-trip and every refusal path. |
| 086 | `ea05f0ca` | Offline wheel verification is runnable on the pinned image, with a dry run. |
| 084 | `5840c67d` | Independent PNG inspector; 21 tests across the four defect classes. |
| 085 | `8d82917b` | Independent PDF inspector; typed-unavailable demonstrated for real on this host. |

**Carried forward for Codex (not fixed here):** `DatabaseStarter.startup()` recreates the database whenever `ENV=test`, and `ensure_admin_user` runs before that recreation — filed as task 089. 081 AC2 remains unrun. 31 pre-existing leftover `bidb_test_*` databases should be dropped before the next full-suite gate. Record figures in the 083/084 DONE files need one cosmetic correction pass (N-2).
- 2026-11-10 — research: inspectors belong in `frontend/src/features/dashboards/inspection/**` + `.mjs` entries + vitest twin; Poppler absent → typed-unavailable — [Researcher]
- 2026-11-10 — Codex review through e76ae9a2 reopened 081, 082, 085, 086 and 088. Independent checks passed 625 backend tests and 74 focused frontend tests with one PDF availability failure. Corrective dispatch is in Plan 39.
