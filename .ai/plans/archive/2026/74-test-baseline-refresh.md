# TQ-01 evidence — verified clean-checkout test baseline

Signed: Implementor (baseline refresh), 2026-12-02T10:07+01:00
Milestone: `TQ-01` (row: `.ai/plans/codex/theiss-roadmap.md`, "Scoped developer
commands and covered backend entry point")
Task: none — this is a verification record for `TQ-01`, not a task YAML. The two
commits it describes were delivered in response to
`.ai/audit/tests/11-plan-implementation-status.md`.
Source: `.ai/audit/tests/08-test-improvement-plan.md` Phase 1B ("record the result
against the exact merge or candidate revision") and the Phase 2 exit ("reconcile
skips by ID and reason"); `.ai/audit/tests/11-plan-implementation-status.md`
findings PLAN-IMPL-001, -002, -003, -005 and -006
Plan: `.ai/plans/43-test-improvement-execution.md`
Precedent: `.ai/plans/codex/47-tq03-frontend-worker-evidence.md` (task 108) and
`.ai/plans/codex/51-tq03-postgresql-worker-evidence.md` (task 111)

This record follows the same convention: concise evidence is committed under
`.ai/plans/codex/` and the raw logs stay in git-ignored `.ai/tmp/`
(`.gitignore:259` `.ai/tmp/*`).

Verdict: **the covered backend gate and every frontend gate pass on a clean
isolated checkout at `0aa17c69`.** The backend gate passes at `56385857`, and
`0aa17c69` differs only by a line-ending normalization inside `frontend/`, which
the backend test image does not include (see §2.1), so the backend evidence
applies to `0aa17c69` unchanged. This is a local, reproducible baseline; it is
**not** a hosted CI result.

## 1. Scope and verdict

- Reproduced the pre-repair failure at `d2de8fcc`: the covered gate exits `1`
  with **3 failed, 3,588 passed, 39 skipped, 1 deselected** at **85.34%**
  coverage after **1352.14 s**.
- Recorded the repaired gate at `56385857`: **3,592 passed, 41 skipped, 1
  deselected, 0 failed** at **85.33%** coverage, pytest **1616.34 s (26:56)**,
  launcher **1684.1 s**, exit `0`.
- Recorded the frontend gates at `0aa17c69`: **94 files, 1,840 tests, 0 failed**
  in **208.29 s** (Vitest) / **210.5 s** wall, coverage **88.23% statements,
  82.17% branches, 88.79% functions, 90.74% lines**, ESLint exit `0`, production
  build exit `0`.
- Reconciled all **41** skips in the green run by owner and reason (§4). The
  pre-repair run had 39 of them; the two added ones are the recorded-provenance
  halves introduced by the repair.
- This record adds documentation only. It changes no source, test, runner
  configuration or coverage floor. The behaviour it verifies is contained in
  commits `56385857` and `0aa17c69`.
- No default changed: the backend gate stays serial, and the frontend keeps its
  existing Vitest defaults. The measured improvements in tasks 108 and 111
  remain advisory.

## 2. Revision and isolation

| Revision | Role | Result |
|---|---|---|
| `d2de8fcc` | original HEAD, pre-repair baseline | covered gate exit `1`: 3 failed, 3,588 passed, 39 skipped, 1 deselected; 85.34%; pytest 1352.14 s |
| `56385857` | gate repair | covered gate exit `0`: 3,592 passed, 41 skipped, 1 deselected; 85.33%; pytest 1616.34 s, launcher 1684.1 s |
| `0aa17c69` | line-ending normalization, final revision | frontend gates exit `0`; backend evidence carried over unchanged (§2.1) |

| Item | Value |
|---|---|
| Repository | `C:\Users\Om\.local\share\opencode\worktree\d5504e\calm-canyon` |
| Branch | `fix/clean-checkout-gate` |
| Isolated worktrees | `.ai/tmp/11-test-baseline/checkout` (detached at `d2de8fcc`) and `.ai/tmp/11-test-baseline/fixed` (detached at `0aa17c69`) |
| Checkout state, `checkout` | one modified path before the run: `M frontend/src/features/dashboards/model/managedDashboardPdfPlan.test.ts` — the mixed-line-ending blob normalized by `0aa17c69`; no backend input modified |
| Checkout state, `fixed` | clean — `git status --porcelain` empty |
| Dependency install | `npm ci` in the isolated `frontend/`: **628 packages** |
| Compose project | `mkobi-test` |
| Image | `mkobi-test-test-app` `sha256:606d09e8296ac7e697c8592473eaebb430a8a7ff49d8ba5ef2320346d37f656f` |

The pre-repair log records its dirty input explicitly
(`=== dirty inputs:  M frontend/.../managedDashboardPdfPlan.test.ts ===`).
The post-repair log records none (`=== dirty inputs:  ===`). The single
modified path is the one `0aa17c69` removes, so the green baseline was measured
with no reported dirty input.

### 2.1 Why the `56385857` backend evidence covers `0aa17c69`

`0aa17c69` changes exactly one file:
`frontend/src/features/dashboards/model/managedDashboardPdfPlan.test.ts`
(1 insertion, 1 deletion — CRLF → LF). The Compose test service builds and runs
the Python application from the backend tree; the backend container does not
mount `frontend/`, so no byte that the covered gate executes or imports changes
between `56385857` and `0aa17c69`. The only difference is outside the measured
image. The backend result at `56385857` therefore applies to `0aa17c69`
unchanged, and the frontend gates were measured at `0aa17c69` directly (§5).

### 2.2 Commands executed

Backend: the harness `.ai/tmp/11-test-baseline/run-backend-gate.ps1` (the
repaired run used the parameterized `.ai/tmp/11-test-baseline/run-gate.ps1`,
same body), run from each isolated checkout. It builds the image explicitly
before the repository covered route:

```
docker compose -p mkobi-test -f <checkout>/docker/docker-compose.test.yml \
  build test-app
docker compose -p mkobi-test -f <checkout>/docker/docker-compose.test.yml \
  up -d --wait --wait-timeout 240 test-db test-redis
docker compose -p mkobi-test -f <checkout>/docker/docker-compose.test.yml \
  run --rm --no-deps -e 'COVERAGE_FILE=/tmp/.coverage' test-app pytest \
  --cov=src/mkobi --cov-report=term-missing
```

`pyproject.toml` `addopts` supplies the rest of the gate
(`--import-mode=importlib -ra -v --strict-markers -m 'not release'
--cov-fail-under=65`). The logs record the build, database bring-up, pytest run
and exit code; they do not echo the literal argv, so the block above is
transcribed from the harness scripts rather than echoed by the run.

Frontend, from the isolated `frontend/` at `0aa17c69`:

```
npm ci
npm run test -- \
  --coverage.reportsDirectory=<scratch>/coverage-fixed \
  --reporter=default --reporter=json \
  --outputFile.json=<scratch>/coverage-results-fixed.json
npm run lint
npm run build
```

`npm run test` is `vitest run --coverage`; `npm run lint` is `eslint .`;
`npm run build` is `tsc -b && vite build`. The coverage flags above redirect the
reports and add the machine-readable record; they do not change the suite,
floors or timeouts.

## 3. Backend results before and after the repair

| | `d2de8fcc` (pre-repair) | `56385857` (repaired) |
|---|---|---|
| Exit | `1` | `0` |
| Passed | 3,588 | **3,592** |
| Failed | 3 | **0** |
| Skipped | 39 | **41** |
| Deselected | 1 | 1 |
| Coverage | 85.34% | **85.33%** |
| pytest duration | 1352.14 s | **1616.34 s (26:56)** |
| Launcher wall time | — | **1684.1 s** |

The three pre-repair failures:

1. `tests/test_agent_entry_documentation.py::TestAgentEntryInventoryCoversAllRoutes::test_agent_entry_inventory_covers_all_routes`
   — the live admin-only `GET /api/v1/dashboards/packages` route was missing from
   the committed `.ai/context/api-inventory.json`.
2. `tests/test_nginx_edge_listener.py::test_baseline_refused_the_png_blob` — the
   recorded CSP evidence under `.ai/tmp/codex-b07-c796de11/` is git-ignored and
   absent from a clean checkout, so the exact JSON comparison could not run.
3. `tests/test_nginx_edge_listener.py::test_baseline_image_only_allowance_still_refused_the_worker`
   — same missing evidence directory.

Count reconciliation: the three repaired checks now pass, one new in-process
regression test for the generator was added
(`TestApiInventoryGeneratorReproducesCommittedInventory`), and the two
recorded-provenance halves are the two new skips. 3,588 + 4 = 3,592 passed;
39 + 2 = 41 skipped.

Coverage moves from 85.34% to 85.33% (−0.01 pp). Both are far above the 65%
floor; the difference is not treated as a signal.

The post-repair sample is a single run and is slower than the pre-repair run
(1,616 s vs 1,352 s). No cause is claimed: the two runs built against differently
dirty inputs and were separate 22–27 minute samples on the same host.

## 4. Reconciled skip inventory (41)

| Group | Count | Node locations | Owner | Reason |
|---|---|---|---|---|
| PowerShell absent | **34** | `tests/test_makefile_dev_env_guard.py:101,143,155,171,189,206,231,256,277,297` (10) · `tests/test_makefile_test_shadow.py:205,258,303,329,356×4,391,429,567,598,636,656,675,702×3,746,763,796,812,833,849` (24) | repository test author (`TQ-01` maintenance) | `pwsh` is not installed in the Linux test image. `test_makefile_dev_env_guard.py` gates on `shutil.which("pwsh")`; `test_makefile_test_shadow.py` gates on `shutil.which("pwsh") is None or shutil.which("git") is None`. `git` is present in the image, so `pwsh` is the operative missing tool. |
| Docker CLI absent | **5** | `tests/dashboard_packages/test_theiss_v2_browser_stage.py:556` · `tests/dashboard_packages/test_theiss_v2_live_fixture.py:1741` · `tests/dashboard_packages/test_theiss_v2_managed_batch_rehearsal_stage.py:224` · `tests/test_nginx_edge_listener.py:328` ×2 | operator host / Codex live-stage evidence | the test image has no Docker CLI; the cases probe Compose configuration or the live production edge |
| CSP provenance absent | **2** | `tests/test_nginx_edge_listener.py:474` and `:502` | operator (Codex-owned evidence recorded on `c796de11`) | "recorded CSP evidence … is operator-local and absent; set `MKOBI_CSP_BASELINE_DIR` to the directory that holds it" |

34 + 5 + 2 = **41**. The pre-repair 39 is the same list without the two
provenance skips. Nothing else skipped: no case was conditionally skipped for a
missing service, tool or platform beyond these three groups.

The 34 PowerShell cases and the 5 Docker/live cases are the structural gap that
`TQ-01` records but does not close: the Linux-image covered gate does not
execute them, and this record does not claim it does. The 2 provenance cases are
runnable wherever the operator-local JSON exists, via `MKOBI_CSP_BASELINE_DIR`.

## 5. Frontend results at `0aa17c69`

| Gate | Command | Result | Wall time |
|---|---|---|---|
| Covered Vitest | `npm run test` | **94 files, 1,840 tests, 0 failed**, exit `0` | **208.29 s** Vitest / **210.5 s** wall |
| Coverage | (same run, v8) | **88.23%** statements, **82.17%** branches, **88.79%** functions, **90.74%** lines | — |
| ESLint | `npm run lint` | exit `0` | **54.9 s** |
| Production build | `npm run build` | exit `0`; Vite reports **9.86 s** | **31.9 s** |

Coverage floors are 42 statements / 47 branches / 31 functions / 42 lines; all
four pass with wide margin. The pre-existing chunk-size warning above 500 kB is
still emitted by the build and is unchanged by this work.

Slowest interaction: "loads candidates beyond 200 without chart requests, then
selects a late candidate and deselects an excluded valid value" at **28.6 s**
against its **80 s** budget. `ManagedDashboardView.test.tsx` reports **183.7 s**
for the file. **No timeout occurred** and no test failed.

## 6. Environment

| Item | Value |
|---|---|
| OS | Windows 10.0.26300 |
| CPU | 16 logical processors |
| Node | 24.15.0 |
| npm | 11.12.1 |
| Vitest | 4.1.7 |
| Vite | 8.0.10 |
| Python (test image) | 3.12.15 |
| Compose project | `mkobi-test` |
| Test image | `mkobi-test-test-app` `sha256:606d09e8296ac7e697c8592473eaebb430a8a7ff49d8ba5ef2320346d37f656f` |
| Test database | Compose `test-db` service, capped at 1 CPU |

## 7. What was repaired and why

### 7.1 Tracked API inventory generator

`.ai/context/api-inventory.json` is a committed document guarded by a test that
compares it with the live routes. It had drifted: the admin-only
`GET /api/v1/dashboards/packages` route existed in the application but not in the
document, so a clean checkout failed the gate for a documentation reason.

`56385857` adds the tracked generator `.ai/tools/generate_api_inventory.py`
with `build_inventory()`, `--output` and `--check`. Behaviour:

- It walks `app.routes` and emits records sorted by `(path, method)` with a
  `SOURCE_DATE_EPOCH`-aware `generated_at`.
- It reproduces the previous 72 records **byte-for-byte**.
- The regenerated inventory adds exactly **one** record — `GET
  /api/v1/dashboards/packages`, `admin`, `DashboardPackageCatalogPage`, tag
  `dashboards` — plus the `generated_at` line.
- `Makefile.ps1` gains `api-inventory` with `-Check` (uses `--output` or
  `--check` respectively, inside the `test-app` image, so `libmagic` is
  available). The aggregate `check` target was deliberately left unchanged.
- `tests/test_agent_entry_documentation.py` gains
  `TestApiInventoryGeneratorReproducesCommittedInventory`, which loads the
  tracked generator in-process and asserts it reproduces the committed file.
  This is where the extra passing test comes from.

The point of the repair is that the inventory can now be regenerated and
verified on a clean checkout instead of being hand-maintained. It does not add a
gate to `check`; `api-inventory -Check` is a separate, explicit command.

### 7.2 Split nginx CSP negative controls

`tests/test_nginx_edge_listener.py` used two negative controls whose evidence
lives in `.ai/tmp/codex-b07-c796de11/`. That directory is git-ignored, so the
tests could never pass on a clean checkout. `56385857` splits each control:

- An **artifact-free invariant** that always runs and reads only tracked files:
  `test_baseline_policy_has_no_image_blob` and
  `test_image_only_allowance_leaves_the_worker_refused`.
- A **recorded-provenance assertion** that compares the exact JSON and is
  guarded by `skipif` when the evidence file is absent, with the skip reason
  naming `MKOBI_CSP_BASELINE_DIR`.

The provenance halves keep the original names
(`test_baseline_refused_the_png_blob`,
`test_baseline_image_only_allowance_still_refused_the_worker`), so the recorded
evidence is still checked when an operator points the environment variable at
it. The repair removes the clean-checkout failure without weakening the
invariant half.

### 7.3 Line-ending normalization

The repository contained one mixed-line-ending blob:
`frontend/src/features/dashboards/model/managedDashboardPdfPlan.test.ts`. With
`core.autocrlf`, a fresh checkout permanently reported it as modified, and
`.\Makefile.ps1 test-shadow` correctly refused with `dirty-checkout` for a tree
that had no real change — a false dirty state no contributor could clear.

`0aa17c69` normalizes the file to LF (2 lines changed, 1 insertion /
1 deletion). `git ls-files --eol` reports `i/lf w/lf attr/text eol=lf`; content
is byte-identical modulo CR (equal SHA-256 after stripping CR). This is why the
green baseline is measured on a genuinely clean tree.

## 8. Deviations and open items

1. **The pre-repair baseline was not clean.** Its checkout carried the
   mixed-line-ending blob described in §7.3. That is the condition being
   repaired, not a separate confound: the file is a frontend test that the
   backend gate does not execute, and its content is unchanged modulo CR.
2. **The post-repair backend sample is slower than the pre-repair one**
   (1616.34 s vs 1352.14 s; launcher 1684.1 s). Both are single samples. No
   speed claim is made in either direction, and no dependency install or cache
   state is claimed to be identical.
3. **Coverage differs by 0.01 pp** (85.34% → 85.33%). Both runs clear the 65%
   floor. The difference is not attributed to the repair.
4. **34 PowerShell-gated cases still do not run in the Linux image.** They are
   host-only. Closing this needs a `pwsh` install in the `test` stage or an
   explicit written decision to keep them host-only. `TQ-01` covers the
   Linux-image entry point and is not blocked by them.
5. **5 Docker/live cases still defer to an operator host**; they are
   configuration probes and a live production-edge check, not covered-gate
   cases.
6. **The 2 provenance skips require operator-local evidence.** They pass only
   when `MKOBI_CSP_BASELINE_DIR` points at a directory holding
   `export-csp-baseline.json` and `export-worker-csp-baseline.json`.
7. **No hosted CI evidence exists.** No runner was confirmed and no PR was
   mapped; `TQ-03` remains blocked on both. Nothing in this record should be
   read as a CI result.
8. **Task records 107 and 108 remain inconsistent with the ledger (inherited
   `PLAN-IMPL-003`).**
   `.ai/tasks/done/107-bind-test-shadow-to-checkout_DONE.yaml` and
   `.ai/tasks/done/108-benchmark-frontend-test-workers_DONE.yaml` still declare
   `status: pending` and carry no `evidence:` block, while the ledger and the
   roadmap present the work as delivered. This batch did **not** fix that: the
   session permission layer rejected edits to `.ai/tasks/**`. The correction is
   an open follow-up (a task-record change, not a measurement gap); the
   implementations are present, and the evidence for 108 is
   `47-tq03-frontend-worker-evidence.md`.
9. **The archived `85657b30` figures remain historical.** That log (3,226
   passed, 37 skipped, 1 deselected, 84.10%) describes an earlier revision and
   an earlier suite; it is superseded as a baseline by the numbers above and is
   kept only as history in the ledger.
10. **Raw logs are operator-local.** Every table here derives from the files in
    §9, which are git-ignored and not committed. The derived tables are
    reproducible only from those files or by re-running the commands in §2.2.

## 9. Retained logs and artifacts

All under `.ai/tmp/11-test-baseline/` (git-ignored — `.gitignore:259`
`.ai/tmp/*`; retained on disk, not committed, operator-local):

| Path | Content |
|---|---|
| `backend-gate.log` | pre-repair covered gate at `d2de8fcc`: build, bring-up, full pytest output, coverage table, failures, exit `1` |
| `backend-gate-fixed.log` | repaired covered gate at `56385857`: same shape, skips, coverage, exit `0` |
| `run-backend-gate.ps1`, `run-gate.ps1` | the backend harnesses used for the pre-repair and repaired runs |
| `frontend-install.log` | `npm ci` transcript (628 packages) |
| `frontend-test.log` | covered Vitest run at `d2de8fcc` (pre-repair) |
| `fixed-test.log` | covered Vitest run at `56385857` |
| `final-test.log` | covered Vitest run at `0aa17c69` |
| `coverage-results.json`, `coverage-results-fixed.json` | machine-readable per-test records |
| `frontend-lint.log`, `frontend-build.log` | ESLint and production build at `d2de8fcc` |
| `fixed-lint.log`, `fixed-build.log` | ESLint and production build at `56385857` |
| `final-lint.log`, `final-build.log` | ESLint and production build at `0aa17c69` |
| `run-frontend.ps1`, `run-frontend-fixed.ps1` | the frontend harnesses used for the pre-repair and later lanes |
| `checkout/` | detached worktree at `d2de8fcc` |
| `fixed/` | detached worktree at `0aa17c69`, with the isolated `frontend/node_modules` |

The logs are the source for every count in this record. They are not portable:
they live outside version control and a fresh checkout will not contain them.
