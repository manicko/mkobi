# Research 513 — Select minimal assurance tooling and gate design

- **Task:** `513` (`type: research`, `batch_parent: '512'`), batch `512`, milestone `PERF-04`,
  objective `OBJ-033`.
- **Date:** 2026-12-21.
- **Observed HEAD:** `4cec23ebb90c5c5fdc56d0c139781bc2cf05db84` (`plan(512, PERF-04): release continuous
  assurance batch after accepted 505`, 2026-12-21T11:40:35+03:00).
- **Parent-start commit:** `41a150fa32a6034ccc082cfb31049ec65004a17e` (`chore(512, PERF-04): start
  continuous assurance batch execution`).
- **Worktree:** `C:\py_dev\mkobi\.worktrees\hidden-lagoon`.
- **Lane attribution:** this durable report assembles two signed `researcher` lane reports measured at
  `4cec23eb`, compiled and committed by the `implementor` lane as the `513` closure deliverable:
  - `.ai/tmp/513-research-toolchain.md` — architecture/code-quality static gate half (AC1, AC2, and the
    dead-code/clone part of `514` AC3);
  - `.ai/tmp/513-research-gate-design.md` — performance regression gate, operational telemetry/alerts and
    workflow reuse half (AC3–AC5).

  Signed audits `.ai/tmp/audit-513.md`, `audit-514.md`, `audit-515.md`, `audit-516.md`, `audit-517.md`,
  `audit-518.md`, `audit-522.md` and `.ai/tmp/batch-512/context.md` were read as inputs. The Product Owner
  decisions in §7 were obtained through the Tech Lead decision pack on 2026-12-21 and are reproduced
  verbatim; no answer was invented.
- **Scope:** inventory existing lint/typecheck/tests/Template Compliance/CI/workload/telemetry facilities
  and compare ready-made candidates against actual gaps (AC1); select one minimal toolchain and canonical
  entry points with rejected alternatives and approval matrix (AC2); define the performance regression
  gate contract — immutable reference identity, two verdicts, routing, matched/fixed comparison, noise and
  bounded rerun, retention, reseed authority and budget (AC3); define operational telemetry/alerts from
  existing instrumentation with minimal bounded additions, typed classification and staged exercise (AC4);
  decide reuse versus a new workflow and the exact trigger/permission/artifact/521-evidence contract (AC5).
  Not in scope: implementing any gate (`514`/`515`/`516`/`517`/`522`), installing packages, editing
  `pyproject.toml`/locks/`Makefile.ps1`/workflows/decision register, or hosted Actions evidence.
- **Method:** read-only on repository code, tasks, docs and Git. Ephemeral candidate pilots ran under
  `.ai/tmp/513-pilot/` (ignored by `.ai/tmp/*` in `.gitignore`; scratch only, not durable evidence — every
  observed result is transcribed into this report). No installs into the repository, no lockfile edits, no
  Docker start/stop, no mutating Git, no Actions writes or dispatch. `git status --porcelain` was 0 lines
  at start and end of both researcher sessions. No tests were run by `513` (`tests_to_run: []`); pilots
  and bounded probes only.
- **Environment observed:** PATH Python 3.14.0; project `.venv` Python 3.13.14 with pytest 9.1.0; uv
  0.11.28; Node v24.15.0; npm 11.12.1; ruff 0.15.17; mypy 2.1.0; eslint v10.3.0; git 2.51.1. CI pins
  differ (Python 3.12, uv 0.11.16, Node 24.23.0, npm 11.21.3; `.github/workflows/ci.yml:29-35`) and are
  unchanged by this research.

---

## 1. Decision summary

- **Core (no new dependency, existing pytest/stdlib pattern):** extend the existing pure-AST pytest census
  pattern (`tests/test_api_layering.py`, `tests/test_no_pandas.py`) for backend direct layer direction,
  dead-module and zero-reference-symbol signals, and a `tomllib`+AST declared-dependency census; raise
  structural coverage inside the already-selected `tests/dashboard_packages/test_template_compliance.py`
  (registry-parameterized over `theiss` and `demo`) and remove the duplicate import-guard copy in
  `test_resource_contracts.py`; keep `frontend/src/shared/__tests__/layering.test.ts`. One committed
  machine-readable exception manifest with owner/rationale/re-entry and a shrink-only ratchet.
- **Approved complementary checks (Product Owner, 2026-12-21, new pinned dev dependencies in
  `frontend/package.json` + lockfile):**
  - `knip` pinned `6.57.0`, blocking scope `files,dependencies,devDependencies` (~3.8 s; baseline 1 unused
    file, 0 unused deps/devDeps); `exports`/`types` advisory/reviewed; generated API
    (`src/shared/api/generated`) ignored.
  - `jscpd` pinned `5.4.4`, cross-language clone signals (~1.9 s combined) at `--min-lines 20
    --min-tokens 100`; fails only on new clone pairs beyond the 3 reviewed baseline pairs; generated/test
    paths excluded; clone signals require human/agent semantic review.
- **Rejected on the measured comparison:** `import-linter 2.18` (direct contracts duplicate the AST census;
  transitive defaults conflict with DI composition; ignore options deprecated), `vulture 2.16` (491
  findings at confidence 60 vs 16-name narrow census, mostly framework hooks), `deptry 0.25.1` (equivalent
  `tomllib`+AST coverage; optional owner swap only), `pylint duplicate-code` (unpiloted, Python-only,
  heavier), custom ESLint layer rules (no project graph; duplicates the Vitest layering test).
- **Performance gate contract:** immutable reference identity + committed digest pin + deterministic
  guard; regression verdicts strictly separate from absolute product target verdicts; conservative
  impact routing with deterministic guards on every PR; matched base/candidate plus fixed-reference
  cumulative comparison; existing 5 % noise-rejection rule; PO-approved **+10 % slowdown = regression** on a
  noise-stable comparison, inconclusive → at most one bounded confirmation rerun → no-pass; no auto-reseed
  (Product Owner authority); PO-approved 15-minute PR envelope (matched base+candidate on bounded
  read/options scenarios, ≤1 rerun, scratch ≤3 GiB) and 7-day artifact retention.
- **Telemetry:** reuse existing `/health`, admin `/health/detailed`, `request_duration` JSON logs, queue
  exporter on 9101, `managed_batch_stage` logs/spans and capacity refusals; add only bounded justified
  gaps; typed four-class classification (capacity refusal / correctness failure / missing data / SLO
  regression) with absence-not-zero; staged/synthetic alert-recovery exercise; numeric thresholds and
  additions remain Product Owner decisions.
- **Workflow reuse:** no new workflow file. `516` extends `.github/workflows/ci.yml`; `522` extends
  `.github/workflows/performance-qualification.yml`; both consume the single `515` callable runner/report.
- **Product Owner decisions recorded 2026-12-21:** approve both `knip`+`jscpd`; clone threshold 20 lines /
  100 tokens; +10 % regression boundary with the 5 % noise-rejection rule unchanged; 15-minute bounded
  read+options matched base+candidate PR envelope with 1 confirmation rerun and scratch ≤3 GiB; 7-day
  retention. See §7 (authoritative verbatim).

---

## 2. Existing facilities, seams and gaps

### 2.1 Static / code-quality facilities

| Facility | Exact seam / observed fact | Already guarantees | Does not cover |
|---|---|---|---|
| **Ruff** | `pyproject.toml:66-123`; `select = E,F,I,B,UP`, ignores `E501,B008`; `.\Makefile.ps1 lint` (`Makefile.ps1:2602-2606`) runs check + format in `tools` container. Host ruff 0.15.17. | Unused imports (`F401`), unused locals (`F841`), import order, bugbear, pyupgrade. | Module-level unused defs/classes, dead modules, unused deps, layers, clones. |
| **Mypy** | `pyproject.toml:126-146`; `follow_imports = "skip"`; `.\Makefile.ps1 typecheck` (`Makefile.ps1:2614-2616`). Host mypy 2.1.0. | Typed-def checking within modules; `no_implicit_reexport`. | Import-graph / layer rules; cross-module reachability. |
| **Pytest** | `pyproject.toml:149-166`; `testpaths = ["tests"]`; `addopts = "--import-mode=importlib -ra -v --strict-markers -m 'not release'"`; coverage `fail_under = 65`. | Full suite (`test-all`), structural meta-tests. | Nothing structural by itself; selection matters. |
| **ESLint (type-aware)** | `frontend/eslint.config.js:8-45`; `js.configs.recommended` + `tseslint.configs.recommendedTypeChecked` (`tsconfig.app.json`), react-hooks, react-refresh; `globalIgnores(['dist','coverage','src/shared/api/generated'])`; `scripts/**/*.mjs` non-type-aware. Host eslint v10.3.0. | Type-aware lint, unused locals/imports via TS rules, React hooks. | Project-wide import graph, unused exports/files/deps, layer boundaries. |
| **TypeScript build** | `frontend/tsconfig.app.json:20-23` sets `noUnusedLocals: true`, `noUnusedParameters: true`; `fe-build` runs `tsc -b && vite build`. | Unused locals/parameters in app sources. | Unused exports, unused files, unused deps. |
| **Template Compliance** | `tests/dashboard_packages/test_template_compliance.py`; registry keys from `registry.trusted_packages()` (`theiss`, `demo`; `registry.py:63-70`); `FORBIDDEN_PACKAGE_IMPORTS` 7 prefixes (`:68-77`); transitive guard `_assert_no_forbidden_imports` (`:861-908`); shared-prep leaf guard (`:911-926`); built-wheel isolated probe (`:227-480`); `compliance_control` env seam `MKOBI_TEMPLATE_COMPLIANCE_CONTROL` with 6 classes (`:78-86,173-220`); `.\Makefile.ps1 template-compliance` fixed selection (`Makefile.ps1:1779-1808`). | Registry-parameterized package admission/resources/capabilities/DB first-write/package import graph (transitive), package negative-control classes. | Full API→service→repository layering, general dead-code/dead-deps/clone detection, registry-wide structural single-pass invariants (Demo witness gap per audit 514), exception manifest with owner/re-entry. |
| **`tests/test_api_layering.py`** | 4 tests (`:46-116`): routes must not call `select/text/insert/execute`; must not import `select/text/insert` from SQLAlchemy; anti-vacuity ≥10 route modules; request-boundary `commit()` presence. | Route→raw-SQL boundary only. | Route→repository/service direction; service→API/FastAPI; repository→service/API. Only collected by `test-all`/ad hoc pytest, not `test-fast`. |
| **Resource-contract duplicate import guards** | `tests/dashboard_packages/test_resource_contracts.py:43-51` repeats the same 7-prefix tuple; `:1282-1293` direct import scan; `:1295-1311` shared-prep leaf guard. | Direct package→application-layer guard and shared-prep leaf. | Partially duplicates `test_template_compliance.py` (`:895-926`), which is transitive and supports the negative-control extra scan path. |
| **`tests/test_no_pandas.py`** | Pure AST census over `tests/**/*.py` with anti-vacuity floor `_MIN_MODULES = 85` (`:19-70`). Host run: 2 passed in 3.30 s (6.19 s wall incl. pytest start), exit 0. | Pattern for deterministic, zero-dependency census meta-tests. | Its rule instance only. |
| **Frontend FSD layering** | `frontend/src/shared/__tests__/layering.test.ts` 5 test cases: shared ↛ features/app; dashboards↔upload public-entry rule; 2 pure negative fixtures (`:152-175`). Observed `npx vitest run --coverage.enabled=false src/shared/__tests__/layering.test.ts`: 6 passed in 2.15 s (3.96 s wall), exit 0. | Three specific FSD rules with in-test negative controls. | Full feature dependency matrix; no relation to backend layers. |
| **Existing structural/performance-shape guards** | Single canonical transformation per member (`test_batch_preparation.py:1196-1227`); EXPLAIN single-source scan (`test_dashboard_query_generic_plan.py`); grouped options one-statement tests (`test_dashboard_query_options.py`); derived coverage + retired-helper absence (`test_dashboard_query_coverage.py:1960-1989`); DIA draft zero-read/zero-render contract (`managedDashboardInteractionContract.test.tsx`, 14 tests); witness oracle (`test_theiss_witness_oracle.py`, archive half skips without a hard-coded Windows path `C:\py_dev\mkobi\data\tmp_uploads\theiss\data`, `:35`). | Existing structural oracles for a subset of paths (mostly Theiss/specific charts). | Registry-wide parameterization incl. Demo; 365 scratch witnesses (`SERVICE_FLOW_OK`, `STATEMENT_SHAPES_OK`) absent from this worktree (audit 506/514, trusted). |
| **`test-shadow`** | Advisory changed-path selector; reviewed `$ShadowSelections` (`Makefile.ps1:1972`), `Get-ShadowPathKind` (`:2166-2188`), runner (`:2491`), documentation `docs/06-backend/testing.md:597-678`; unknown/cross-cutting exits 2, checkout binding exits 3. | Existing impact-routing map; advisory only. | Not a mandatory gate; no runtime cases or code-quality checks. |
| **Bounded Makefile targets** | `test-fast` fixed 5 files (`Makefile.ps1:1703-1723`); observed 143 passed in 3.72 s (5.93 s wall). `template-compliance` fixed 10-item selection (`:1787-1798`) in `test-app` container after `test-up`. `fe-lint` (`:2618-2624`) observed 30.98 s, clean. `fe-test`, `fe-build`, `check` (`:2678-2700`). `test-all` full suite. | Existing canonical entries. | `test-fast` runs only `test_time_utils.py`, `test_validators.py`, `test_pydantic_models.py`, `test_graph_service.py`, `test_layout_service.py`; it does **not** run `test_api_layering.py` or `tests/dashboard_packages`. Host lacks `libmagic` so tests importing app layers cannot run on host. |
| **CI** | `.github/workflows/ci.yml`: `pull_request` + `workflow_dispatch`, `contents: read`; `ci-static-and-frontend` runs lint/typecheck/fe-lint/fe-test/fe-build (`:98-115`); `ci-backend-tests` runs `template-compliance` (`:183-185`) then `test-all` (`:189-191`). | Every PR already runs full pytest via `test-all`, so any new pytest module is exercised in required PR CI once committed. | No dedicated architecture/quality/dead-code/perf gate job; `ci.yml`/`Makefile.ps1` owned by `516`. |
| **Dead code / deps / clones** | `git grep`/lock inspection: no vulture, import-linter, deptry, jscpd, knip, pylint, madge, dependency-cruiser, eslint-plugin-import in `pyproject.toml`, `uv.lock`, `frontend/package.json`, `frontend/package-lock.json`. Root `package.json` declares `ts-morph`/`ts-node`/`tsx`/`js-yaml` but root `node_modules` is absent and `.ai/research/207-dependency-and-toolchain-compatibility.md:223` records them as never invoked. | None. | Entire dead-code/dead-dependency/clone surface. |
| **`tests/test_api_layering.py` host blocker (observed)** | `from mkobi.api.routes import __file__ as routes_init` (`:28`) imports `mkobi.api.routes` → admin → deps → `ingestion_batch_service` → `file_processing` → `import magic` → `ImportError: failed to find libmagic`; collection exit 2. | — | The file is not host-runnable even though its tests are pure AST; path can be resolved via `Path(__file__).resolve().parents[1] / "src/mkobi/api/routes"` without importing `mkobi`. |

### 2.2 Observed backend import-direction census (read-only AST pilot)

`layer_census.py` (ephemeral, `.ai/tmp/513-pilot/layer_census.py`) parsed 165 `src/mkobi` modules and 753
first-party imports in **0.795 s**. Observations:

- **Already clean (0 direct edges):** `services → api`; `db.repositories → services`; `db.repositories →
  api`; `services → fastapi` directly; `core → higher layers`; `workers → api`; `dashboard_packages →
  application layers`.
- **Existing exceptions, not new defects:**
  - `api.routes → mkobi.db.repositories`: 2 edges, both documented accepted debt in
    `docs/06-backend/architecture.md:67-85`: `routes/admin.py:30 → registration_request_repo`,
    `routes/auth.py:60 → user_repo` (runtime imports because FastAPI evaluates `Depends` annotations and
    those modules lack `from __future__ import annotations`).
  - `api` non-route layer (`api/deps.py`) → `db.repositories`: 26 edges — the DI composition root,
    expected and intentionally allowed.
  - `services → workers`: 1 lazy in-function import (`services/file_processing.py:645`) to enqueue the
    worker function; legitimate.
  - `db → services`: 3 in `db/seeders/demo_dashboard.py:34-35,104` (dev seeding orchestration).
  - `utils → services`: 1 lazy import (`utils/staging_capacity.py:997`).
  - `utils/exceptions.py:28-29` imports `mkobi.core`; `:9-12` imports `fastapi`/`starlette` (a *transitive*
    "services never import FastAPI" contract is a false positive; direct-only is correct).
  - `models/auth.py:311` lazy import of `mkobi.core.security`.
- Existing SQL guard is satisfied today: route files import only `sqlalchemy.ext.asyncio.AsyncSession` /
  `sqlalchemy.exc.IntegrityError`; `git grep` found no `select(`/`text(`/`insert(`/`execute(` call in
  `src/mkobi/api/routes` (exit 1 = no matches).

### 2.3 Gaps for static quality (from audit-513/514, spot-checked)

1. **Layer direction:** only route-raw-SQL + services-no-rq are enforced; no route→service/repository,
   service→API/FastAPI, repository→service/API rules. Documented debt and DI exceptions must be preserved
   rather than failed; new edges fail.
2. **Registry-wide structural coverage incl. Demo:** Template Compliance covers registry admission/imports,
   but structural single-pass/query invariants are Theiss/specific-chart tests; no per-registered-release
   structural suite; 365 scratch witnesses are not present.
3. **Dead code / dead exports / unused dependencies:** none detected by existing lint/tests/compliance.
4. **Clone signals:** none; only hand-written structural duplicate tests exist.
5. **Owned exception + baseline ratchet:** existing exceptions live in prose (decision register `D-05-J`,
   `SPEC.md` 3.42) or code comments; Template Compliance has env negative controls but no machine-readable
   exception manifest with owner/rationale/re-entry and no "cannot silently grow" ratchet.
6. **Placement:** host `test-fast` runs 5 fixed files; `test_api_layering.py` is not host-collectible and
   not selected; container `template-compliance` runs a fixed selection; `Makefile.ps1` is not in `514`'s
   `files` list (`516` owns wiring). New pure-AST tests must be placed/selected deliberately or they only
   run in `test-all` (which CI does run) or ad hoc.
7. **Ownership of new-dependency/config files:** `pyproject.toml`, `uv.lock`, `frontend/package.json`,
   `frontend/package-lock.json` are contract references in `513` but are not in `514` or `516` `files`
   lists; any new pinned dev dependency needs PO approval and a Tech Lead ownership decision/amendment.

### 2.4 Performance-regression facilities (existing, authoritative inputs)

| Facility | Observed state (do not re-create) | Authority / limit |
|---|---|---|
| Protected reference fixture | `tests/dashboard_packages/fixtures/qualification-first-stage.reference.json`; `schema_version: mkobi.qualification-reference/v1` (`:2957`), `reference_status: completed` (`:2956`), `capacity_claim: none`, `measured_reference` populated from hosted run `50674529338` attempt 2 at revision `20d87c24c1514b983c980ddde2b84096f77176e6` (`:298`) with attempt-1 caveat. | 519 decision + 510 implementation; reference is **initial**: `comparison_permitted` is `false` in every cell and 4 of 5 cells are `noise.status: rejected` (`docs/06-backend/testing.md:1350-1367,1629-1633`; `docs/10-deployment/deployment.md:1629-1633`). |
| Pinned manifest | `qualification-first-stage.manifest.yml`: `budget_seconds: 5400`, five approved cells (`baseline_1x` read 30, `read_3x` read 30, `fresh` publication 1, `append` publication 1, `concurrent_load` concurrency 1), recipe `theiss-first-stage-synthetic-v1` SHA-256 `6152abea…`. No `revision_sha` embedded. | Runner refuses extra cells/unapproved budget (`testing.md:1266-1294`; manifest validation in `qualification_runner.py`). |
| Scenario/oracle harness | `tests/dashboard_packages/qualification_first_stage_scenario.py` + `qualification_first_stage_fixture.py`; exact oracles, deterministic fixture, single-pass/result schema `mkobi.qualification-cell/v1`, cleanup proof; validates reference recipe/oracle digests. | 510 deliverable; host-native tests are pure. |
| Canonical qualification runner | `.ai/tools/qualification_runner.py`: modes `smoke` (900 s) / `first-stage` (5400 s); single corrected revision only; disposable origin; production pins (PG 18 digest, Redis 7.4 digest, compose limits); `run_stats` nearest-rank p95 for n≥15; `evaluate_noise` 5 % rejection; exit `0/1/2/3/4`; sanitized artifacts; cleanup proof. | 520/510; states regression comparison belongs to 515 (lines 13–16, 31–40). |
| Approved 520 workflow | `.github/workflows/performance-qualification.yml`: `workflow_dispatch` only (`:18-37`), `contents: read`, concurrency `performance-qualification` `cancel-in-progress: false`, ubuntu-24.04, timeout 120 min (`:64-66`), artifact retention 7 days (`:362-373`), cleanup always. Contract pinned by `tests/test_performance_qualification_workflow.py` (`set(triggers) == {"workflow_dispatch"}`, inputs, permissions, SHA-pinned actions, bounded/retention). | PO decision 519 Q5; `522` owns extension. |
| Existing routing prior art | `Makefile.ps1` `test-shadow` (`$ShadowSelections` at `:1972`; `Get-ShadowPathKind` `:2166-2188`; classes `module/cross-cutting/informational/unknown`; unknown/cross-cutting/empty/missing base → `full-required` exit 2; checkout binding refusal exit 3). | Advisory only (`testing.md:597-678`); runs no performance cases. |
| Existing CI | `ci.yml` triggers `pull_request` + `workflow_dispatch` (`:18-20`), `contents: read` (`:22-24`), concurrency (`:25-27`), six stable job handles (`:14-15,692-694`). | Comments declare original job names and triggers stable branch-protection handles and must not change. |
| Existing absolute targets / approved figures | 200 ms p95 options/filter target; OBJ-011/C1 10× full-dashboard read within 30 s; OBJ-011/C2 truthful cardinality refusal; 5 % noise-rejection rule; queue admission limit `max(1, floor(3600/900)) = 4`, job timeout 900 s, waiting budget 3600 s; compose limits; storage 50 GiB budget / 4 GiB reserve; reconciler 300 s sweep; RPO/RTO. | 519 lines 7, 43–65, 90; `deployment.md:1509-1530,1674-1693`; `docs/05-health/health-api.md:378-387`. |
| Stale load-profile premise (verified) | `.ai/tools/load_profile.py:170-208` drives five shapes; **four of five** target retired routes: `legacy_status` (`/api/v1/upload/status/{task_id}`), `layout_metadata` (`/api/v1/layouts`), `aggregate_reads` (`/api/v1/data/aggregated`), `single_worker_upload_bursts` (`POST /api/v1/upload/{dashboard_id}`). `src/mkobi/api/routes/*` has no `upload.py`, no `/layouts`, no `/data/aggregated`; `app.py:517-523` includes only auth, users, dashboards, ingestion_batches, dashboard_queries, client_errors, admin. Only `managed_staging` matches the live ingestion-batches capabilities route. (Audit-513 §2/§6.1 said two of five; route inspection confirms four of five, matching 519/507 `A-507-LOAD-PROFILE-LEGACY-ROUTES`.) | Handoff to `515`: do not build the comparison on `load_profile.py`. |

**Critical truthful finding for 515:** the approved first-stage reference is an **initial
correctness/provenance reference with `capacity_claim: none` and `comparison_permitted: false` everywhere**,
and four cells were noise-rejected under the 5 % rule. It is the protected immutable fixed reference for
identity, exact oracles, recipe and recorded measurements, but it is **not yet a calibrated pass/fail
regression oracle**. `515` may not silently treat its values as noise-calibrated thresholds; it must
re-evaluate noise per comparison and return `inconclusive`/no-pass where comparison is not permitted.

### 2.5 Operational telemetry — existing instrumentation (verified; do not duplicate)

- **Health:** `GET /health` DB-only exact two-key body, anonymous; `GET /health/detailed` admin-gated,
  401/403/503-on-Redis semantics; pinned component set (`database`, `static_files`, `redis`,
  `stale_processing_reconciler`, `reconciler_heartbeat`); `capacity` and `multipart_spool` sub-records are
  last-admission/per-process values (refusal counters per process); `reconciler_heartbeat` aggregate status
  live/stale/unknown/unavailable. `DP-1`, `DP-2`, `D-15-G`, `D-15-H` in the decision register.
- **Request duration:** `RequestDurationMiddleware` emits one JSON log record `message="request_duration"`
  with exact `DURATION_RECORD_FIELDS = ("route","method","status","duration_ms")`; route is router template
  or `"unmatched"`; never path/query/headers/body/credentials. No aggregation/p95/scrape surface; no
  request id, batch id or revision field. Contract in `tests/test_request_duration.py` and
  `docs/06-backend/architecture.md:498-522`; nginx edge timing not in the redacted log format.
- **Queue exporter:** stdlib Prometheus text on internal container port `9101` (`/metrics`, `/healthz`),
  profile-gated, no host port/nginx route, bounded probes; metrics `mkobi_metrics_scrape_up`,
  `mkobi_metrics_scrape_duration_seconds`, `mkobi_rq_queue_{depth,oldest_job_age_seconds,live_subscribers,admission_permits,admission_limit,admission_refusals_total}`; only label `queue`;
  healthy-empty (`scrape_up 1`, depth 0) vs unavailable (`scrape_up 0`, series absent; absent is not
  zero). No scraper/alert rules in tree; `queue_exporter.py` line 3: "The deployment ships no metrics
  stack".
- **T1 stage instrumentation:** `managed_batch_stage` structured logs from
  `services/ingestion_batch_service.py` / `db/repositories/ingestion_batch_repo.py::_stage_event` with
  stages `member_uploaded`, `queued`, `claimed`, `member_prepared`, `preparation_completed`,
  `confirmation_required`, `confirmed`, `finalizing_started`, `publication_committed`, `settled`; fields
  include `batch_id`, `generation`, `attempt`, `execution_token`, `ordinal`, `duration_ms`,
  `queued_wait_ms`, `overlap_ms`, `store_ms`, `options_ms`, row/byte counts. Persisted instants and
  per-batch `_stage_spans` exist on batch status read. Logs/spans only: no exported stage histogram or
  throughput series. Pinned by `test_batch_stage_events.py`.
- **Capacity refusals/resources:** typed `503 UPLOAD_STORAGE_UNAVAILABLE` + finite `Retry-After` (staging
  reserve) and typed `503 UPLOAD_QUEUE_UNAVAILABLE` (admission depth), admission gate counters in Redis;
  compose per-service CPU/memory limits declared (`db` 1 GiB/1 CPU, `app` 1 GiB/1 CPU, `rq-worker`
  512 MiB/0.5, `redis` 256 MiB/0.5, `queue-metrics` 128 MiB/0.25, `nginx` 128 MiB), not exported. Storage
  is pull/event-driven (`observed_free_bytes`, `staged_bytes`, `budget_bytes`, `budget_reserved_bytes`,
  refusal counters), no periodic storage series; CPU/memory sampling exists only in qualification tooling.
- **T2 query cost:** no live per-statement counter on HTTP path; `pg_stat_statements` not
  installed/enabled; 510 reference records typed `unavailable` and uses `pg_stat_database` deltas only in
  qualification evidence.
- **Frontend supported signals:** only `POST /api/v1/client-errors` (bounded/truncated fields,
  rate-limited, ERROR log, no DB persistence). No web-vitals/`PerformanceObserver`/`performance.mark`
  found. "Supported frontend signals" is this boundary unless a bounded addition is approved.
- **Correlation/revision/ownership/gaps:** batch correlation keys (`batch_id`+`generation`, attempt,
  `execution_token`) complete on stage events; no request id; deployed revision is absent from `/health`,
  `/health/detailed`, `/`, logs and metrics (only distribution version at `/` and image tag/qualification
  compose label). No Prometheus/Grafana/alert-rule files; no named operator or alert/recovery runbook;
  prose thresholds only; `deployment.md` Monitoring gaps owns the boundary. Queue oldest-job age was
  recorded typed `oldest_job_read_unavailable` in every hosted 510 cell (`deployment.md:1622-1623`).

### 2.6 Workflow comparison

| Workflow | Triggers | Permissions/concurrency | Contract/bounds | Reuse decision |
|---|---|---|---|---|
| `.github/workflows/ci.yml` | `pull_request` + `workflow_dispatch` (`:18-20`); comments call original job names/triggers stable branch-protection handles (`:14-15,692-694`). | `contents: read` (`:22-24`); PR cancel-in-progress (`:25-27`). | Six stable jobs (`ci-static-and-frontend`, `ci-backend-tests`, `ci-postgresql18-parity`, `ci-config`, `ci-deployable-images`, `ci-host-contracts`), timeouts 25/60/25/25/35/25 min; test-stack teardown always. No performance comparison job today. | **516 reuses this file and its existing triggers.** Add always-run new job(s); never rename/remove existing handles or change triggers. |
| `.github/workflows/dependency-maintenance.yml` | Path-filtered `pull_request` + daily/weekly `schedule` + `workflow_dispatch` (`:24-39`). | `contents: read`; PR concurrency cancel-in-progress. | Explicitly advisory and must never be required because path filtering leaves required checks absent (`:1-7`); candidate-vs-base comparison, sanitized summaries, 14/30-day artifacts (`:226-237,518-530`). | **Do not use as required-gate template and do not copy path-filtered required triggers.** Reuse only the read-only/sanitized-artifact/report pattern. |
| `.github/workflows/performance-qualification.yml` (520) | `workflow_dispatch` only, validated inputs (`mode`, `revision_sha`, `manifest_path`); contract test asserts exactly `{workflow_dispatch}`. | `contents: read`; concurrency `performance-qualification` `cancel-in-progress: false`; ubuntu-24.04; timeout 120 min. | Single corrected revision, no comparison; dispatch validation pre-checkout; disposable origin; cleanup always; artifact retention 7 days; PO-owned dispatch. | **522 extends this existing workflow** (and the 515 runner), preserving the manual PO dispatch contract and adding only PO-approved triggers/modes/bounds. **516 must not reuse it for PR** (would mix PO-only heavy qualification with PR, require trigger change, break its pinned dispatch contract). |

### 2.7 Consolidated gap list

- **AC1/AC2 (static):** no full layer-direction guard; no registry-wide structural witness coverage incl.
  Demo (365 scratch witnesses absent); no dead-code/dead-export/unused-dependency/clone detection; no
  machine-readable owned-exception manifest or ratchet; `test_api_layering.py` not host-collectible; new
  tests placement issue; package manifest/lock/orchestration file ownership undefined for 514/516.
- **AC3 (performance):** no unified cross-revision gate; `test-shadow` advisory only; `load_profile.py`
  4/5 shapes stale; reference initial/noise-rejected; no approved relative effect threshold, PR runtime
  budget/rerun envelope, or retention; `qualification_runner.py` single-revision only.
- **AC4 (telemetry):** no route p95/error/refusal aggregation; no stage duration/throughput aggregates;
  queue oldest-job age unavailable; no live T2 query-cost counter; no CPU/memory series; no deployed
  revision correlation; no alert rules, numeric thresholds, named owner/runbook; no staged exercise.
- **AC5 (workflows):** no PR comparison job; no schedule/release qualification trigger; hosted evidence
  and branch-protection handle addition are PO-owned external actions.

---

## 3. Candidate comparison matrix with measured pilots

All candidate tools were run ephemerally via `uvx`/`npx` (user caches only; no repo install, no lockfile
change). Versions are the latest observed on 2026-12-21; pinning to exact versions is an adoption
requirement.

| Candidate (observed version) | Capability fit against gaps | Observed runtime | False-positive / baseline profile (observed) | Deployment / CI coupling | Incremental cost / maintenance / pinned dependency | Adds beyond existing lint/tests/compliance? | Decision |
|---|---|---|---|---|---|---|---|
| **Extend existing pytest AST census pattern** (stdlib `ast` + `tomllib`; no version) | Backend layer directions, dead modules, zero-reference top-level symbols, pyproject dependency-declaration check; matches `tests/test_no_pandas.py`/`test_api_layering.py` style. | `layer_census` 0.795 s (165 modules); dead-module pilot 3.53 s naive (single-pass/optimized ≈1 s); symbol pilot 3.82 s naive; `test_no_pandas` 2 tests / 3.30 s test time. | 2 documented route→repo debt edges; 1 dead module (`api/routes/filters.py`, documented retired placeholder); 16 zero-reference top-level symbols of 1164 (needs human review); 0 real unused deps after explicit mapping/allowlist. Deterministic; no heuristic framework noise. | Zero new dependency; runs in existing pytest; host-runnable if it never imports `mkobi` (fix path resolution); no Docker. | Minimal; code lives in tests; single exception manifest; no lockfile change. | Complements existing ruff/mypy/tests; covers the exact missing rules with no overlap. | **Adopt as core for layers + dead code + dependency declarations.** |
| **Import Linter 2.18** | Python layer contracts (`forbidden`, `layers`), transitive or direct (`allow_indirect_imports`). | 0.49–0.59 s wall; 225 files, 1415 dependencies; graph build 0.028 s. | **Direct** contracts reproduced the AST census exactly: 1 broken (2 documented route→repo edges), 4 kept. **Default transitive** produced many failures through DI (`api.deps`) and `utils.exceptions→fastapi`; needs `allow_indirect_imports=True`. `ignore_imports` is module→module; both ignore option names emitted **deprecation warnings** (`ignored_imports`, `unmatched_ignored_imports_alerting`). | New Python dev dependency (`import-linter` + `grimp`) → `uv.lock` + tools container/manifest change; new config file; no Docker needed in existing env. | Runtime fine; cost = new pinned dependency, extra config dialect, exception manifest cannot carry owner/rationale/re-entry. | Adds transitive layer graph, but architecture uses DI/indirect composition so transitive defaults are wrong; direct rules duplicate what 30 lines of existing-style AST already does. **No measured gap.** | **Reject** (overlaps; new dependency without measured gap; deprecated ignore options). |
| **Vulture 2.16** | Python dead code (functions, classes, methods, variables, attributes). | 1.4 s on `src/mkobi --min-confidence 60 --exclude .venv,node_modules,alembic`. | Fixture control worked (3/3 dead symbols; used symbols not flagged), but repo run produced **491 findings**: 207 variables, 187 methods, 65 functions, 26 classes, 4 attributes, 2 properties — mostly FastAPI route handlers, Pydantic validators/config models, middleware `dispatch`, framework hooks. Only 1 finding at 100% confidence. A usable gate would need dozens of ignore decorators/names and still retain a large baseline. | New Python dev dependency → lockfile; runnable host/container; deterministic but heuristic. | Small runtime; high configuration/baseline maintenance; every false positive becomes an exception entry. | Detects unused symbols, but a narrow custom zero-reference census found 16 candidates without framework noise (narrower, text-heuristic). | **Reject** as a gate; optional unpinned manual diagnostic only. |
| **Deptry 0.25.1** | Python declared-vs-imported dependency check (DEP001 missing, DEP002 unused, etc.). | 0.63 s on `src` (165 files); 0.95 s on default repo scan (203 files incl. `.ai/tools`). | Unconfigured `src` scan: 20 issues — 6 DEP002 (`uvicorn`, `python-jose`, `email-validator`, `python-multipart`, `aiofiles`, `python-magic`) and 14 DEP001 (`starlette`, `pydantic_core`, `jose`, `magic`), all explainable by distribution→module names, transitive framework imports, dynamic startup checks and deployment-only `uvicorn`. With 4 mappings + per-rule ignores it reports **0 issues**. Fixture with 2 unused deps correctly failed. | New Python dev dependency → `uv.lock` + config in `pyproject.toml` (`[tool.deptry]`) or wrapper flags; no service. | 0.6 s runtime; config mapping/allowlist maintenance; `pyproject.toml` ownership not currently in 514/516 `files`. | Real capability but equivalent DEP002 coverage can be a small stdlib `tomllib`+AST census with the same explicit mapping/allowlist; DEP001 not required by AC3 and noisy without mappings. | **Reject for the minimal toolchain** (no measured gap over census pattern); acceptable **optional owner swap** if PO prefers a mature pinned tool, configured as tested. |
| **Knip 6.57.0** | Frontend unused files, exports, exported types, dependencies/devDependencies, duplicate exports. | Full frontend scan 4.02 s; scoped `--include files,dependencies,devDependencies` 3.76 s; exit 1 when findings exist. | Full scan: 1 unused file (`src/shared/hooks/useApiError.ts`, verified no importer via `git grep`), 48 unused exports, 35 unused exported types, 1 duplicate export; many flagged exports are used only in their own file or generated (`src/shared/api/generated/api.ts` flagged). Scoped files+deps: **1 unused file, 0 unused deps/devDeps**. | New pinned npm dev dependency in `frontend/package.json`/`package-lock.json`; runs in existing Node job; no service or browser. | 3.8–4.0 s; config needed for ignores (generated API) and rule calibration; 83 exports/types entries too large for blanket suppression; scope files+deps is tiny baseline. | Only existing facility with project-wide TS unused files/exports/deps detection; existing `tsc`/ESLint only cover locals/imports. | **Adopt, scoped** (`files`, `dependencies`, `devDependencies` blocking; `exports`/`types` advisory or enumerated reviewed baseline; generated API ignored) — PO approved 2026-12-21. |
| **jscpd 5.4.4** | Cross-language clone signals (Python + TS/TSX). | Py `src/mkobi` at `--min-lines 15 --min-tokens 70`: 2.22 s wall (146 py files, 9 clones, 0.26 % duplicated). Frontend `src` same thresholds excluding tests/generated: 1.92 s (124 files, 6 clones, 0.28 %). Combined at `--min-lines 20 --min-tokens 100` excluding tests/generated: 1.94 s (267 files, **3 clones**). | Low threshold produced intra-file repeated blocks and form patterns; high threshold baseline is 3 pairs: `admin/ui/RegistrationRequests.tsx ↔ UserManagement.tsx` (39 lines/163 tokens), same-file `core/security.py` (24/114), same-file `db/repositories/ingestion_batch_repo.py` (21/105). Explicitly **clone signals**, not proven behavioral duplicates; generated/test dirs must be ignored. | New pinned npm dev dependency (or equivalent pinned runner) → lockfile; runs host; no service. | ~2 s per combined run; threshold is a policy value requiring PO approval; baseline file must fingerprint clone pairs (not line-sensitive). | No existing duplicate detector; existing structural duplicate tests remain. | **Adopt** with approved threshold (`20` lines / `100` tokens) and reviewed baseline ratchet — PO approved 2026-12-21. |
| **Pylint duplicate-code (`R0801`)** | Python clone detection only. | **Unpiloted** (pylint not installed; not run). | Expected heavier and Python-only; same dependency-approval category as jscpd, no TS coverage. | New Python dev dependency + config; does not cover frontend. | Higher runtime/maintenance than jscpd; duplicates jscpd capability for half the codebase. | No advantage over jscpd; incomplete for frontend. | **Reject** (unpiloted; overlapping, narrower). |
| **Custom ESLint architecture rules** | Per-file import restrictions via built-in `no-restricted-imports`; project-wide layer rules need new plugins. | **Unpiloted** (analysis only; existing `fe-lint` 30.98 s observed). | Flat config is type-aware and already ignores generated; per-file `no-restricted-imports` cannot express project graph or dynamic imports reliably; existing Vitest layering test already covers the 3 FSD rules with pure negative fixtures. | No new dependency if built-in rules only, but config ownership (`frontend/eslint.config.js`) and 31 s lint cost; duplicates Vitest gate. | If a new approved FSD matrix rule appears, extend `layering.test.ts` (pure fixture pattern) first. | No measured gap for current rules; duplicates existing FSD test. | **Reject** for current rules; extend existing Vitest layering test if a new approved boundary rule is needed. |
| **Extend existing Template Compliance / resource-contract tests** | Registry/package import and structural rules. | Container-dependent (not run here; Docker stack not started per constraint). | Already registry-parameterized; duplication between two selected modules noted. | Existing `template-compliance` target/selection; no new dependency. | Minimal; remove duplicate, extend existing selected module. | Complements (already the home for package boundaries). | **Adopt / extend** for registry-wide & package invariants; **dedupe** the two copies. |

**Explicit rejection statement:** `import-linter`, `vulture`, `deptry` (for the minimal set), pylint
duplicate-code and custom ESLint layer rules are rejected because they either duplicate an existing
measurable capability (pytest AST census / Vitest layering) or produce a false-positive profile far worse
than the signal without a measured gap. `knip` and `jscpd` are the only candidates with a measured
exclusive gap (project-wide frontend dead-code/deps and cross-language clone signals); both required PO
approval as new pinned dependencies, which was granted on 2026-12-21 (§7).

---

## 4. Observed pilot evidence (positive and negative controls)

Scratch outputs live under `.ai/tmp/513-pilot/` and are ephemeral. Commands were run from the worktree (or
`.ai/tmp/513-pilot` for fixtures); `git status --porcelain` remained empty.

### 4.1 Existing facilities / controls

| Evidence | Command (observed) | Observed result |
|---|---|---|
| Pytest baseline bounded suite | `uv run --no-sync pytest -q --no-cov -p no:cacheprovider` on the 5 `test-fast` files (`PYTHONDONTWRITEBYTECODE=1`) | **143 passed in 3.72 s**, wall 5.93 s, exit 0. |
| Existing AST census on host | same on `tests/test_no_pandas.py` | **2 passed in 3.30 s**, wall 6.19 s, exit 0. |
| Existing layering meta-test on host | `uv run --no-sync pytest -q --no-cov -p no:cacheprovider tests/test_api_layering.py` | **Collection error**, exit 2: `ImportError: failed to find libmagic` via `from mkobi.api.routes import __file__` → `file_processing.py` → `magic`. Real reproducible blocker for the bounded host entry. |
| Frontend lint | `npm --prefix frontend run lint` | Clean banner only; wall 30.98 s. |
| Frontend FSD layering + negative fixtures | `npx vitest run --coverage.enabled=false src/shared/__tests__/layering.test.ts` | **6 passed**, wall 3.96 s (duration 2.15 s), exit 0. |
| Route raw-SQL premise | `git grep -n "\bselect(\|\btext(\|\binsert(\|\bexecute(" -- src/mkobi/api/routes` | No matches (exit 1); SQLAlchemy imports in routes are only `ext.asyncio` / `exc`. |
| Template Compliance 6 negative-control classes | Code inspection `test_template_compliance.py:78-86,173-220`, `Makefile.ps1:1752-1808`, `docs/90-adr/adr-009…:182` | **Not executed** in this session (no Docker start/run allowed; derived stack not running). Control seam `MKOBI_TEMPLATE_COMPLIANCE_CONTROL` (off by default), container-only, injects in-memory/temp faults without mutating tracked files; classes `missing-resource`, `malformed-resource`, `unsupported-capability`, `rejected-hook`, `forbidden-dependency`, `unbound-provisioning`; control runs exit 1, invalid args exit 2 before Docker. Rely on signed audit-513/514 + code inspection. |

### 4.2 Candidate pilots

| Pilot | Command / fixture | Runtime | Observed true/false result |
|---|---|---|---|
| **Custom AST layer census** | `python -B .ai/tmp/513-pilot/layer_census.py` | 0.795 s | Found exactly the 2 documented route→repo debt edges; 0 violations for services→api, repos→services/api, services→fastapi direct, core→higher, workers→api, dashboard_packages→app. False-positive control: `utils/exceptions` → fastapi appears only if transitivity is (incorrectly) applied; direct-only avoids it. |
| **Custom dead-module census** | `python -B .ai/tmp/513-pilot/dead_module_census.py` | 3.53 s (naive; optimize in 514) | 165 modules; 2 unimported; after entrypoint/dynamic filter **1 candidate** `mkobi.api.routes.filters` — verified as a 6-line retired placeholder docstring, not referenced by any src/test/tool file and not among `app.py:517-523`'s 7 included routers. True positive for "dead/unused module signal"; retain-vs-remove review item. |
| **Custom zero-reference symbol census** | `python -B .ai/tmp/513-pilot/unused_symbols_census.py` | 3.82 s (naive text regex; optimize in 514) | 1164 top-level undecorated defs/classes in `src/mkobi`; **16 names appear nowhere else in repo Python text** (list §9.2). Candidate signal only (textual heuristic counts comments/docstrings; does not prove behavioral deadness); 16 is a reviewable baseline vs vulture's 491. |
| **Vulture fixture control** | `uvx --from vulture vulture .ai/tmp/513-pilot/vulture_fixture --min-confidence 60` | 0.43 s | True positives: `dead_function`, `DeadClass`, `DeadClass.dead_method`; false-positive control: `used_function`, `UsedClass`, used import not flagged. Detection works; rejection is due to repo noise (491). |
| **Vulture repo noise** | `uvx --from vulture vulture src/mkobi --min-confidence 60 --exclude .venv,node_modules,alembic` | 1.4 s | 491 findings (207 var, 187 method, 65 function, 26 class, 4 attribute, 2 property), mostly framework/Pydantic callbacks; exit 1. |
| **Import Linter direct contracts** | `PYTHONPATH=src uvx --from import-linter lint-imports .ai/tmp/513-pilot/importlinter-direct.ini --no-cache --no-logo --show-timings` | 0.50 s | 225 files, 1415 dependencies; graph build 0.028 s; **BROKEN**: routes-no-repositories (2 edges: admin→registration_request_repo l.30, auth→user_repo l.60); **KEPT**: services-no-api, repositories-no-services, services-no-fastapi, routes-no-orm-models. Same output as simple AST. |
| **Import Linter transitive contract** | `.ai/tmp/513-pilot/importlinter.ini` (without `allow_indirect_imports`) | 0.49 s | Failed through `api.deps` DI chains and `services→utils.exceptions→fastapi`, showing default transitive semantics conflict with the repo's documented DI pattern; also required `include_external_packages=True` for `fastapi`, and emitted deprecated-option warnings. |
| **Import Linter exception ratchet** | `.ai/tmp/513-pilot/importlinter-exceptions.ini` with `ignore_imports` ×2 + `unmatched_ignore_imports_alerting=error` | ~0.5 s | **KEPT (2 ignored imports, 2 warnings)** exit 0. Exceptions can be pinned, but options are deprecated and ignore is module→module without owner/rationale/re-entry metadata. |
| **Deptry fixture** | `uvx --from deptry deptry . --no-ansi` in `.ai/tmp/513-pilot/deptry_fixture` | — | Correctly flagged 2 unused deps (`requests`, `definitely-unused-fixture-package`) as DEP002, exit 1 (negative control); code imports only stdlib. |
| **Deptry repo** | `uvx --from deptry deptry src --no-ansi` then configured run with `--package-module-name-map "python-jose=jose,python-multipart=multipart,python-magic=magic,email-validator=email_validator" --per-rule-ignores "DEP001=starlette\|pydantic_core,DEP002=uvicorn\|aiofiles\|email-validator\|python-multipart"` | 0.63 s both | Unconfigured: 20 explainable findings (6 DEP002, 14 DEP001); configured: **Success! No dependency issues found**, exit 0. Shows both capability and the exact mapping/allowlist needed. |
| **jscpd positive/negative** | `npx --yes jscpd src/mkobi --min-lines 15 --min-tokens 70 …`; frontend `frontend/src` same; combined `--min-lines 20 --min-tokens 100` excluding tests/generated | 2.22 s / 1.92 s / 1.94 s | Detection works; baseline 9 py clones at 15/70, 6 TS clones at 15/70, **3 clones at 20/100** (listed §3). Clone signals only; not proven semantic duplicates. |
| **Knip scope** | `npx --yes knip --include files,dependencies,devDependencies --no-progress` (cwd `frontend`) | 3.76 s | Exit 1; **1 unused file** `src/shared/hooks/useApiError.ts` (verified via `git grep`: only self-reference/docstring), 0 unused deps/devDeps. Full scan additionally reports 48 unused exports, 35 unused exported types, 1 duplicate export; generated API file appears in exports/types and needs an ignore. |
| **Knip full** | `npx --yes knip --no-progress --reporter compact` (cwd `frontend`) | 4.02 s | Full baseline findings observed; not suitable as a hard gate without ignoring generated/dynamic sources and calibrating exports/types. |

**Explicitly unpiloted (labelled):** pylint duplicate-code (`pylint` not installed/run); custom ESLint
`no-restricted-imports` rule (analysis only, no fixture run); Template Compliance negative-control runs
(container/Docker not started, per read-only/no-service constraint); full frontend `fe-test` (would write
coverage and is long; only the layering test ran with coverage disabled); `fe-build` not re-run (tsconfig
facts read from source). No paid or external CI service was contacted.

---

## 5. Selected minimal toolchain and canonical entry points

### 5.1 Adopted toolchain

**Part A — existing facilities, no new dependency (core):**

1. **Backend layer and liveness meta-tests (stdlib AST, pytest):**
   - Extend the existing `tests/test_api_layering.py` pattern (one home for layer rules) with direct-import
     contracts: routes must not import `mkobi.db.*`; services must not import `mkobi.api` or `fastapi`
     directly; repositories must not import `mkobi.services` or `mkobi.api`; package/application boundary
     uses the existing Template Compliance transitive guard (do not add a third copy). Encode the 2
     documented route→repo debt edges and the `api.deps` composition root as exact owned exceptions.
   - Add a narrow dead-code census: unimported module detection and zero-reference top-level def
     detection over `src/mkobi`, plus a declared-dependency census over `pyproject.toml` using `tomllib` +
     AST, with explicit distribution→module map and implicit-use exceptions (the exact 4–6 entries deptry
     needed). Baseline: 1 dead module candidate, 16 zero-reference symbol candidates, 0 unused deps.
   - Fix `tests/test_api_layering.py` path resolution to avoid importing `mkobi.api.routes` so it runs on
     the host without `libmagic` (§9.2, `R513-API-LAYERING-HOST`).
2. **Registry / package structural coverage:** extend the already-selected
   `tests/dashboard_packages/test_template_compliance.py` (registry-parameterized over `theiss`/`demo`)
   and reconcile/dedupe `test_resource_contracts.py`; no new tool.
3. **Frontend layering:** keep `frontend/src/shared/__tests__/layering.test.ts`; extend only with approved
   rules and pure negative fixtures; no new tool/rule for the existing 3 rules.
4. **Exception manifest + ratchet** (stdlib JSON): one machine-readable manifest with
   `gate/rule/path/target/symbol/fingerprint/owner/rationale/reentry`; checker fails on unlisted
   violations, stale entries, missing metadata, or expired re-entry; baseline can only shrink.

**Part B — approved complementary checks (PO 2026-12-21, pinned dev dependencies in
`frontend/package.json` + lockfile):**

5. **Frontend dead code/deps — `knip` pinned `6.57.0`.** Gate scope
   `--include files,dependencies,devDependencies` (3.76 s; baseline 1 unused file, 0 unused deps) blocking;
   `exports`/`types` advisory/reviewed (not blocking on an unowned 83-entry baseline); configure ignores
   for `src/shared/api/generated` and any dynamic/test fixture sources; document that semantic duplicates
   remain human/agent review. Approved scope: files/dependencies/devDependencies blocking; exports/types
   advisory/reviewed; generated API ignored.
6. **Clone signals — `jscpd` pinned `5.4.4`.** Combined run over `src/mkobi` and `frontend/src` with
   generated/test paths excluded and approved threshold `--min-lines 20 --min-tokens 100` (baseline 3
   clone pairs). Gate fails on new clone pairs not in the reviewed baseline; clone signals are not treated
   as proven behavioral duplication; semantic duplicates are explicitly a human/agent review obligation
   recorded in the test/doc process.

**Not adopted:** deptry (optional owner swap only), import-linter, vulture, pylint duplicate-code, custom
ESLint layer rules (reasons in §3). No additional runner, paid tool or external CI service is proposed.

### 5.2 Canonical callable entry point per gate family

Reuse existing targets; no new workflow/job. Names/changes for new targets are for **516** to own/wire in
`Makefile.ps1`/`ci.yml` (514 must not edit them). One canonical callable CI entry point per gate.

| Gate family | Canonical callable entry point | Observed cost / wiring |
|---|---|---|
| Python lint / typecheck | `.\Makefile.ps1 lint`, `.\Makefile.ps1 typecheck` (existing) | Unchanged; ruff/mypy container targets. |
| Registry/package compliance & structural invariants | `.\Makefile.ps1 template-compliance` (existing fixed selection; `Makefile.ps1:1787-1798`) | Container `test-app`; already a step in required `ci-backend-tests` (`ci.yml:183-185`). Additions inside `test_template_compliance.py` run with no target change. |
| Backend architecture/liveness static meta-tests (bounded host) | `.\Makefile.ps1 test-fast` (existing) after **516** appends `tests/test_api_layering.py` and the new hygiene meta-test module to the fixed 5-file list (`Makefile.ps1:1703-1710`) | Observed baseline 5 files = 5.93 s wall; pure AST additions ~1–4 s naive/optimizable. Also covered in required PR CI by `test-all` (`ci.yml:189-191`). If 516 prefers a separate host target instead of widening `test-fast`, that is one canonical host entry; no new workflow/job. |
| Frontend layering/contract tests | `.\Makefile.ps1 fe-test` (full Vitest; includes `layering.test.ts` and DIA contract); `fe-test-fast <filter>` for local single-file evidence | Observed layering test 3.96 s wall / 6 passed; existing required `ci-static-and-frontend` step. |
| Frontend lint | `.\Makefile.ps1 fe-lint` (existing ESLint type-aware) | Observed 30.98 s host; unchanged. |
| Dead-code / dependency / clone static quality | One new host-only target for **516** to wire in `Makefile.ps1` (suggested name `static-quality`; avoid existing names) running `knip --include files,dependencies,devDependencies` and `jscpd` (and `deptry` only if swapped in), with exception comparison; invoked from one new step in existing `ci-static-and-frontend` | Combined observed ~5.7 s (3.76 s + 1.94 s); no new job/workflow, read-only, bounded output; `node_modules`/`uv` already installed in existing static job. If a single target is undesirable, one command per tool may remain but only one canonical Makefile entry is exposed. |

### 5.3 Exception manifest and ratchet model (all adopted checks)

- Store exceptions in one committed JSON (stdlib-parseable; suggested path under `tests/fixtures/` or
  `.ai/context/`, owner assigned by Tech Lead plan). Required fields per entry: `gate`, `rule`, exact
  `path`/`module`/`target` (or normalized clone fingerprint), `owner`, `rationale`, `reentry` (condition or
  date). No wildcard entries, no count-only blanket suppressions.
- The check fails if (a) a violation is absent from the manifest (new exception), (b) a manifest entry is
  stale/unmatched (forces ratchet-down), or (c) metadata is missing/expired. Baseline may only decrease;
  growth needs named owner + independent review per batch constraints.
- Clone baseline entries use a normalized token/intra-file fingerprint (not raw line numbers), since lines
  drift; changes are reviewed as "signal accepted" with rationale.
- Existing documented debts (route→repository imports; retired `filters.py` placeholder if retained; root
  `package.json` unused toolchain pending decision) are recorded as owned exceptions, not hidden.

### 5.4 Approval matrix

| Item | Needs Product Owner? | Basis / exact ask | If declined |
|---|---|---|---|
| `knip` pinned dev dependency + gate scope | **Yes** — new dependency (513 AC2; plan 112:34) | Approve `knip@6.57.0` in `frontend/package.json` + `frontend/package-lock.json`; files/deps blocking; exports/types advisory/baseline; generated ignore. | Fall back to a Vitest unimported-file census using existing `typescript`; no unused-export/deps guarantee (bounded deferral). |
| `jscpd` pinned dev dependency + clone threshold | **Yes** — new dependency + undefined policy threshold | Approve pin `5.4.4` + `--min-lines 20 --min-tokens 100`, baseline 3 clone pairs; exclusions for generated/tests; fail new signals, human review for semantics. | No automated clone gate; keep existing structural duplicate tests + mandatory human/agent review (does not fully satisfy duplicate-detection AC2). |
| Dependency declaration census (custom) | **No** — existing stdlib + pytest, no new dependency | Implement in 514; explicit mapping/allowlist entries are owned exceptions approved via Tech Lead/owner review. | — |
| Layer/dead-code/dead-module AST tests + manifest | **No** — existing pytest pattern | Implement in 514; Tech Lead approves manifest path/file-list amendment. | — |
| `deptry` (optional swap for custom dep census) | **Yes** — new Python dependency | Approve pin + config mapping/per-rule ignores as tested. | Keep custom census. |
| Import-linter / vulture / pylint | **No — rejected** | — | — |
| Additional runners / paid tools / external CI services | **No new ones proposed** | None requested; all runs occur in existing Linux hosted runner/jobs with ~6 s added. | — |
| New targets/CI step names | **No PO cost approval**; Tech Lead/516 ownership | 516 owns `Makefile.ps1`/`ci.yml`; one new host target only if Part B adopted (it is approved). | — |

**PO outcome:** both `knip` and `jscpd` were approved on 2026-12-21, with clone threshold 20 lines / 100
tokens and the 3 reviewed baseline clone pairs (§7).

---

## 6. Gate contract

### 6.1 Protected immutable reference: identity and pinning

Define one **reference identity tuple** and bind every comparison and verdict to it:

- reference path `tests/dashboard_packages/fixtures/qualification-first-stage.reference.json` plus its
  **content SHA-256** (a committed approved digest constant/pin);
- `schema_version` (`mkobi.qualification-reference/v1`), `fixture_id`, `recipe.name` + `recipe.sha256`;
- linked manifest path + file SHA-256 (`mkobi.qualification-manifest/v1`), which embeds no revision;
- recorded measurement provenance: `candidate_revision: 20d87c24…`, hosted workflow
  `performance-qualification`, run `50674529338` attempt `2`, artifact identity/digest, attempt-1 caveat;
- exact oracle hashes and fixture/oracle module identity.

Required 515 mechanics (all under existing authority):

1. A deterministic guard test in required CI recomputes the reference file digest and asserts it equals
   the committed approved pin. A change to the reference without changing the authorised pin/record fails
   the deterministic gate (and the reverse change also fails review/guard).
2. The regression runner verifies the same identity at run start for both arms and the reference; missing,
   malformed, recipe-digest-mismatched, oracle-mismatched or digest-mismatched reference is a typed
   **fail-closed** verdict (`invalid_reference`), never a skip or pass.
3. The gate never writes, rewrites or regenerates the reference. `measured_reference` is not amended to
   make a gate green. A candidate revision cannot supply its own reference.
4. Reference identity (path+digest+recipe) and the candidate/base/reference revisions are recorded in
   every verdict/report/artifact and in the concise comparison summary.
5. Any new workload/scale/reference measurement (for example heavier scale if later authorised) is a
   **new** reference with its own attributed PO/independent-review decision and identity; the existing
   first-stage reference is not repurposed beyond its declared axes (`1x`, `3x` row-volume-fixed-cardinality,
   disjoint APPEND, bounded 4-client concurrency; never 10× or cardinality/period growth — reference
   fixture labels and `testing.md:1394-1410`).

### 6.2 Regression verdict versus absolute product target verdict

Every report emits **two independent verdict objects**; neither mutates the other:

- `regression_verdict` per scenario/metric: `pass | regression | inconclusive | unavailable |
  skip_non_impact` (runtime only), with reason, noise evidence, confidence/spread and revisions.
- `target_verdict` per absolute requirement: `dia_200ms_p95` (met/miss/not_applicable/unmeasured;
  bounded-fixture-only caveat), `obj_011_c1_10x_30s` (unmeasured until a separately authorised 10× run),
  `obj_011_c2_refusal` (unmeasured below unchanged caps), `task_362` (blocked). Targets stay owned by their
  objectives/requirements.
- Rules: a known baseline target **miss** stays a miss in its owning requirement/gate; it never becomes a
  regression pass, never forces an initial speedup, and never silently blesses or redefines the target. A
  regression verdict never alters an absolute target verdict, and a target verdict never masks or
  authorises a regression. Recording a baseline miss does not pass a gate. Overall gate failure is driven
  by real regression, bad correctness, missing/inconclusive required evidence, invalid reference,
  unauthorised skip/change or resource/cleanup failure — not by the existence of a pre-existing target miss
  (which remains visible and reported to its owner).

### 6.3 Impact routing (smallest effective, conservative)

Routing applies to the **runtime comparison** lane only. Deterministic architecture/quality guards (514)
run on **every** PR with no skip (516 AC1/AC2; plan 112 lines 20–22).

- Input: validated base and candidate 40-hex SHAs and the changed-path set from the PR (renames contribute
  both paths). Empty/missing/unresolvable scope is **not** a skip: it escalates to the complete bounded
  relevant suite (same conservatism as `test-shadow` `full-required`).
- Three routing outcomes, each recorded as typed JSON with rule id, reviewed-map revision, changed paths
  and reason:
  1. `runtime_required` — performance-relevant change; run the affected bounded scenario group(s), or
     **all bounded relevant scenarios** for shared/unknown changes (PO decision: runtime only for
     performance-relevant or unknown/shared changes).
  2. `runtime_skip_non_impact` — only when every changed path is in a reviewed non-runtime allowlist (e.g.
     documentation-only `docs/**`/`*.md`, non-runtime planning metadata). Recorded reason; deterministic
     checks still run; never allowed for a mixed path set containing any performance-relevant/unknown
     path.
  3. `invalid_routing` — selector error/output shape invalid/missing; gate fails.
- Performance-relevant classes (default required): backend runtime code (`src/mkobi/**`, especially
  `services`, `api`, `db`, `workers`, `core`, `utils`, `models`, `dashboard_packages`), query/SQL/migrations
  (`alembic/**`), dependencies (`uv.lock`, `pyproject.toml`, `frontend/package*.json`),
  configuration/resource limits (`docker/**`, `src/mkobi/config.py`), frontend runtime/query/render/state
  paths, generated API contracts, and **the assurance tooling itself** (reference/manifest/scenario,
  `.ai/tools/qualification_runner.py`, `.ai/tools/load_profile.py`, selector/routing map, CI gate wiring).
  Changes to the gate or reference require the bounded suite, never a skip.
- Shared/cross-cutting/unknown changes (existing `test-shadow` cross-cutting classes: `tests/conftest.py`,
  gate config, `Makefile.ps1`, root tooling, `docker/**`, `src/mkobi/**`, `alembic/**`, `frontend/**`, or
  any unmapped path) default to **all bounded relevant scenarios**.
- The reviewed mapping must have named owner, justification and re-entry/expiry for exceptions;
  adding/removing an allowlist entry is a reviewed change, not an agent-local bypass. Reuse
  `test-shadow`'s reviewed-map/classification vocabulary as prior art, but the mandatory runtime selector
  must be a callable pure function in the 515 runner/entry point invoked by 516 — not the advisory target
  as-is. No GitHub `paths:` filter and no job-level `if` may replace the selector for a required gate: the
  required job must report on every PR and fail on a missing/invalid routing decision.

### 6.4 Matched base/candidate versus fixed-baseline comparison

Two distinct comparisons, both retained and reported separately:

1. **Matched base/candidate** (regression detection and noise/environment calibration): sequential base
   then candidate arms on comparable isolated same-runner hardware (519 line 90), identical pinned
   fixture/oracle/recipe, declared cache state, isolated databases/queues/staging, production PG 18 on
   disk-backed DB, pinned container limits, recorded actual runner resources and parity gaps. A/A probe
   and host-duty-cycle probe bracket the run; reject comparison when either drifts > 5 %; improvements
   within observed A/A variation are inconclusive; rejected runs are recorded and confirmation runs count
   against the approved budget. `qualification_runner.py` is the single-revision executor and may be called
   once per revision by 515; 515 owns the comparison shell and statistics convention (use the 510
   nearest-rank p95 `n ≥ 15` convention, not `load_profile.py`'s linear interpolation, for a single
   comparable p95 definition).
2. **Fixed immutable reference** (cumulative drift): compare candidate to the recorded reference
   identity/measurements for the same fixture/axes. The reference never auto-moves or ratchets, so
   successive small slowdowns accumulate against one fixed point instead of being absorbed by a moved
   baseline. Because the reference is initial/noise-rejected, each fixed-baseline comparison must still
   apply the approved noise rule and must return `inconclusive` (not pass) if comparison is not permitted;
   a cumulative-drift verdict is only valid under the approved decision rule (§6.5, PO decision §7.3). A
   sequence of PRs cannot silently update the reference to hide drift.

Per 515 AC, report per stage/scenario deltas, correctness, CPU/memory/storage/SQL/queue counters, p95 only
where valid (`n ≥ 15`), confidence/spread, cold/warm, environment drift and typed missing measurements.

### 6.5 Calibration/noise, bounded rerun, fail vs inconclusive (incl. approved rule)

- Keep the existing 5 % noise rejection rule (`NOISE_MAX_DRIFT_FRACTION = 0.05`; `evaluate_noise` returns
  `comparison_permitted = stable`) and `capacity_claim: none`/initial-reference semantics; never derive a
  regression verdict from a rejected comparison.
- **Approved regression rule (PO 2026-12-21):** on a noise-stable comparison, a slowdown **greater than
  +10 %** against matched base or the fixed reference is a regression. The approved 5 % A/A and host-drift
  noise-rejection rule is unchanged: noise drift > 5 % or insufficient samples is
  **inconclusive** (at most one bounded confirmation rerun, then no-pass). Regression verdicts stay
  separate from absolute product target verdicts.
- Typed states and exit posture:
  - **PASS**: every required comparison is noise-stable and within the approved +10 % regression boundary,
    exact oracles correct, cleanup/resource checks passed; or an explicit recorded `skip_non_impact` for
    the runtime lane with all deterministic checks passed.
  - **FAIL**: detected regression under the approved rule (slowdown > +10 % on a noise-stable comparison);
    exact-oracle/correctness mismatch; resource/cleanup failure; invalid/unauthorised reference; required
    measurement missing or typed `unavailable`; required scenario skipped without approved recorded reason;
    timeout/budget overrun; invalid selector.
  - **INCONCLUSIVE**: noise drift > 5 %, insufficient samples, improvement within observed variation,
    unresolved spread. **Never a pass.** A single bounded confirmation rerun may be executed only within
    the approved budget/rerun count (§7.4); if still inconclusive, the gate fails non-zero with the typed
    reason (no-pass).
  - **UNAVAILABLE/BLOCKED**: runner/host prerequisites, disk/memory envelope, missing manifest/authorization
    or missing hosted run. **Never a pass**; recorded as an owned blocker.
- Type the verdict and exit code machine-readably; reuse the existing qualification exit vocabulary shape
  (`0` pass, `1` fail, `2` unavailable/no-pass, `3` usage/validation, `4` blocked on an owned missing
  input), with the workflow step/job failing on any non-zero so inconclusive/unavailable cannot appear
  green.
- Correctness is never traded for timing: every response must still match the pinned exact oracle; a
  timing improvement with wrong output is a fail.

### 6.6 History retention (approved)

- Retain per-run sanitized artifacts only: typed verdict JSON, concise per-scenario comparison
  (base/candidate/reference revisions and identities, noise/confidence, correctness, resources, routing
  reason), dispatch/suitability/result/cleanup proofs, run/attempt/SHA binding. Bounded sizes (reuse
  existing runner bounds; result ≤ 16 MiB, sanitized, no credentials/raw data/absolute host paths).
- **Approved retention (PO 2026-12-21): 7 days** for PR comparison artifacts and scheduled/release
  assurance artifacts. No durable history store beyond GitHub artifacts + committed reference + decision
  records. Existing precedents (7 days for `performance-qualification`; 14/30 days for dependency
  maintenance) need no change for the assurance lanes.
- Expiry of PR artifacts does not break the cumulative guard because the fixed reference is committed.

### 6.7 Baseline reseed authority

- Existing approved authority: keep the baseline **fixed until an independently reviewed, explicitly
  authorised reseed** (plan 112 lines 16–27; 513 amendment lines 64–71); owner is the Product Owner (plan
  112 lines 136–137). No automatic overwrite, no agent update to get a green check, no threshold lowering.
- The gate must not be able to merge a self-modified reference: deterministic reference-digest guard
  (§6.1), runtime digest check, documented reseed procedure, and independent/maintainer review of the
  reference change + evidence. Bounded exceptions/skips likewise require named owner, justification,
  expiry/re-entry and independent review (batch context lines 53–55).
- Whether branch protection/CODEOWNERS mechanically enforces the review is external PO action (§9
  `R513-HOSTED-ACTIONS`); the repository-side guard must still fail closed and the procedure is documented
  in `docs/00-overview/development-process.md` by 516 and `docs/06-backend/testing.md` by 515.

### 6.8 Budget/time/storage envelope (approved and gated)

| Item | Status | Source |
|---|---|---|
| Standard GitHub-hosted `ubuntu-24.04`, no dedicated runner | Approved for qualification lane | 519 Q3, line 34, 86; workflow line 4 |
| Smoke mode: 900 s wall, ≥6 GiB free disk, 1–3 GiB scratch, ≥2 CPU, ≥6 GiB RAM total / ≥4 GiB available; workflow timeout 120 min | Approved/implemented for 520 | `qualification_runner.py:205-228`; workflow `:64-66` |
| First-stage 60–90 min (3600–5400 s) five approved cells | Approved and executed for 510 reference | 519 43–45, 114; manifest/`testing.md:1266-1310` |
| PO manual `workflow_dispatch`; agents read via `GH_READ_TOKEN` only | Approved | 519 36, 47, 92; 521 |
| 200 ms p95 options/filter target; 10×/30 s OBJ-011/C1 retained | Approved existing targets | 519 7, 43, 61 |
| 5 % A/A/host-drift comparison-rejection rule | Existing implemented protocol; unchanged | 519 90; `qualification_runner.py:1108-1169` |
| **PR runtime envelope** | **Approved 2026-12-21:** maximum 15-minute PR runtime job; matched base+candidate arms on the bounded read/options scenario group; at most 1 confirmation rerun within budget; scratch ≤3 GiB; deterministic guards on every PR regardless | §7.4 |
| Relative regression-effect threshold | **Approved 2026-12-21:** +10 % slowdown = regression on a noise-stable comparison | §7.3 |
| Heavier workloads: 10×, distinct-cardinality/period growth, overlap confirmation, repeated APPEND, soak/sustained, export/render/Apply beyond bounded coverage, full Cartesian matrix, 4-hour campaign, 10 GiB temp/20 GiB free floor, 5-minute sustained cell | **Not approved / unmeasured**; runner refuses extra manifest cells; scheduled/release cadence and scope gated by `R513-SCHEDULE-AUTHORITY` | 519 59–65, 80, 110–165; plan 112 61–68; `testing.md:1394-1410` |

Heavier workloads stay PO-approval-gated; missing authorisation is a visible blocker, never a capacity
proof or a green pass.

### 6.9 Operational telemetry and alerts (for 517)

**Minimal bounded additions (existing instrumentation first, one canonical path, no duplicate monitoring
stack):**

1. **Deployed revision correlation (bounded, one identity, not per-request high-cardinality).** Choose one
   bounded revision/image identifier available to a deployment (not a new secret), expose it on
   admin-gated `/health/detailed` (never change `/health` two-key body), in structured log context, and —
   if metrics are exposed — as a single build-info style gauge (constant label value per deployment, e.g.
   `mkobi_build_info{revision=...} 1`), not as a per-request label or multiplied onto every series. Record
   how an operator maps route/stage to that revision. Scope approval: `R513-TELEMETRY-SCOPE`.
2. **Request p95/error/refusal by route or bounded operation.** Choose one canonical mechanism after the
   scope decision:
   - *Option A (smallest, no new exposure):* document and test a reproducible log aggregation over
     existing `request_duration` JSON (`route`, `method`, `status`, `duration_ms`) and capacity-refusal
     logs; prove p95/error/refusal queries and missing-log visibility; keep instrumentation unchanged.
   - *Option B (bounded histogram extension, if approved):* add fixed-bucket route-template-labelled
     request duration histograms and status-class/error/refusal counters, reusing the existing stdlib
     exposition pattern (no new stack/dependency), bounded to router templates + method + status class,
     excluding concrete path/query/user/batch identifiers and `"unmatched"` detail; p95 computed from
     buckets/aggregation; absent-not-zero semantics.
   Do not build both. Route-template cardinality is already bounded and redacted; never add a full path,
   user identifier, query text or per-request UUID label.
3. **T1 stage and throughput.** Reuse `managed_batch_stage` events and `BatchStage` vocabulary; publish or
   record bounded stage duration aggregates and throughput (completed batches/members, rows/bytes per time
   window) either via log-derived reproducible queries or bounded counters/histograms in the approved
   option. Keep stage names and existing fields stable (additive only if required); no filenames/content/
   private identifiers; document counter restart/reset semantics beside any in-process counter.
4. **Queue waits.** Reuse existing exporter series and envelope derivation (`depth + permits >= admission
   limit`; limit from config; worst-case wall `(limit + 1) * job_timeout`). Explicitly reconcile
   `mkobi_rq_queue_oldest_job_age_seconds`: 510 evidence recorded typed `oldest_job_read_unavailable` in
   every hosted cell (`deployment.md:1622-1623`); 517 must verify/probe whether the exporter can read the
   managed job's enqueued hash/age, fix or document the limitation honestly (absent-never-zero), and add
   no replacement queue stack.
5. **T2 query cost.** No live per-statement counter exists (`pg_stat_statements` not enabled). Either add a
   bounded, justified sampled DB counter reading (approved scope; no raw queries/parameters exported, only
   bounded counts/durations/series names) or record T2 query cost as explicitly unmeasured with named owner
   and re-entry condition; never imply coverage. Do not expose raw SQL text or query parameters.
6. **CPU/memory/storage headroom.** Storage pull surface exists (`capacity` sub-record, staging
   reserve/budget); per-service CPU/memory are declared limits only. Either add a bounded periodic headroom
   signal through the approved single mechanism (e.g., self/container cgroup reading where safely
   available, or document operator-provisioned container metrics as the named external scrape) or record
   the unmeasured axes with owner/re-entry. Reuse approved storage ceilings (50 GiB budget, 4 GiB reserve,
   24 h temp/90 day logs) as envelope facts; do not invent warning fractions. Declare per-process vs
   shared/Redis-backed counter restart semantics.
7. **Typed four-class classification (mandatory).** Define one contract, documented in
   `docs/05-health/health-api.md` and `docs/10-deployment/deployment.md` and tested for absence-not-zero:
   - `capacity_refusal`: typed `503 UPLOAD_STORAGE_UNAVAILABLE` / `503 UPLOAD_QUEUE_UNAVAILABLE` with
     finite `Retry-After`; admission refusal counter; separate from generic errors.
   - `correctness_failure`: non-refusal 5xx / failed processing or batch state / oracle mismatch /
     unexpected error code; alert separately.
   - `missing_data`: `mkobi_metrics_scrape_up == 0` with no queue series, health component
     `unavailable`/`unknown`, typed `unavailable` metric readings, absent log stream/artifact; **missing
     is not zero and not a pass**.
   - `slo_regression`: measured healthy signal breaches an owner-approved threshold; must not be inferred
     when telemetry is missing (missing takes precedence) or when correctness is failing (correctness
     failure takes precedence for attribution).
   Precedence with reasons: missing telemetry → report missing, never fabricate zero/regression; capacity
   refusal → refusal class, not correctness; correctness failure → correctness owner; only then SLO
   regression.
8. **Alert thresholds, ownership, runbook and routing.** Do not invent numbers. Thresholds derive only from
   an approved envelope or an explicit owner decision. Approved candidates that can anchor an alert (still
   requiring the owner to set the actual expression/severity/duration): admission limit 4 / waiting budget
   3600 s / job timeout 900 s / worst-case wall 4500 s; storage 50 GiB budget, 4 GiB reserve, 24 h temp,
   90 day logs; compose CPU/memory limits; 200 ms p95 filter target (production applicability/scope
   caveat); reconciler sweep interval 300 s; RPO 24 h / RTO 4 h / backup check. **No approved numbers**
   exist for generic route p95/error/refusal rates, first-stage stage-duration/throughput alerts
   (reference noise-rejected/single-observation, `capacity_claim: none`), T2 query-cost thresholds,
   resource warning percentages, queue oldest-age alert value, or 10×/30 s (unmeasured). This is
   `R513-TELEMETRY-THRESHOLDS` (Product Owner).
   - Named operator/alert owner, escalation path, receiver provisioning (currently "operator-gated", no
     name), runbook steps and the reproducible diagnostic command must be supplied/approved; record them
     where the existing docs own them (`deployment.md`, `health-api.md`) rather than a new runbook store.
     The repository can carry a provider-neutral alert contract/rule definitions and tests without adding
     a metrics stack; an actual external receiver remains operator-provisioned and must not be claimed
     before deployment.
9. **Staged alert + recovery exercise; missing telemetry visible failure.** Use an isolated
   staging/synthetic environment (existing compose/test/acceptance isolation, synthetic data), inject at
   least: (a) a capacity refusal (`UPLOAD_STORAGE_UNAVAILABLE`/queue refusal) classified as capacity, (b) a
   correctness failure, (c) missing telemetry (`scrape_up 0`/absent series/unavailable health) that fails
   visibly and is not read as zero/pass, (d) an SLO threshold breach with healthy telemetry, and
   demonstrate recovery back to normal. Include a reproducible diagnostic command and route to the named
   operator. Label the evidence explicitly **staged/synthetic**, never production telemetry. 517 must not
   claim production telemetry before real deployment; production deployment/alert receiver provisioning
   stays operator/PO-owned and outside the staged acceptance.
10. **Low-overhead proof.** Measure overhead of any added instrumentation under a bounded representative
    workload using the 515 runner/report schema (method, conditions, scope, provenance per `PERF-R8`);
    record existing middleware/export machinery costs; never assert low overhead from reasoning alone.
11. **Frontend signals.** State the supported boundary honestly (currently only bounded client-error
    reporting). Adding web-vitals/performance marks is a new frontend telemetry scope/dependency decision
    (`R513-TELEMETRY-SCOPE`); absent approval, do not imply performance coverage and record the unmeasured
    axis with owner/re-entry.

**Seams/files 517 should touch and contracts that must stay stable:**

- Likely seams (517 owns; disjoint from 514–516 CI files):
  - `src/mkobi/app.py` — only additive admin-side revision correlation on `/health/detailed` (never
    `/health`); keep pinned component set/contracts.
  - `src/mkobi/core/request_duration.py` (and `docs/06-backend/architecture.md` if its record contract
    changes) or a new small bounded metrics module following the stdlib `queue_exporter.py` pattern;
    `src/mkobi/queue_exporter.py` if extending the existing exposition; `src/mkobi/core/logging_config.py`
    if revision/correlation log context is added.
  - Stage/queue/capacity seams only where needed: `src/mkobi/services/ingestion_batch_service.py`,
    `src/mkobi/db/repositories/ingestion_batch_repo.py` (`_stage_event`),
    `src/mkobi/core/task_queue.py` / `utils/staging_capacity.py` / `api/multipart_spool_slots.py` for
    refusal classification/counter semantics; no new sink/table/store.
  - `docs/05-health/health-api.md` (metric/health boundaries, absent readings, classification) and
    `docs/10-deployment/deployment.md` (alerts, thresholds, ownership, runbook, staged vs production,
    monitoring gaps). **Serialize `deployment.md` with 522.**
  - Tests: `tests/test_health.py`, `tests/test_request_duration.py`, `tests/test_queue_exporter.py`,
    `tests/test_processing_logs.py` (mandatory `tests_to_run`) plus bounded additions for
    classification/absence-not-zero/cardinality/staged evidence; never weaken existing pinned assertions.
- Contracts that must stay stable: `/health` exact two-key DB-only body; `/health/detailed` admin role and
  pinned component set; Redis outage 503 on detailed must not be misread as an outage (monitor `/health` or
  authenticate); `request_duration` record identity/redaction and existing field contract (additive only
  if approved; never path/query/credentials); `queue_exporter` metric names, `queue` label, `/healthz`
  without Redis, bounded probes, absent-not-zero and healthy-empty semantics; stage event names/fields and
  `BatchStage` enum; typed RFC 9457 refusal codes/`Retry-After`; error-code vocabulary guards; no
  high-cardinality personal labels, raw queries/parameters or secrets in logs/metrics; no duplicate
  monitoring stack and no new dependency without approval.

### 6.10 Workflow reuse decision

**Decision: no new workflow file and no duplicate per-stage workflow.** Use the **515 callable
runner/report** as the single shared execution unit:

- **516** wires deterministic guards (514) and the bounded performance lane (515 selector/runner) into
  existing `ci.yml`, reusing `pull_request` + `workflow_dispatch`, read-only permissions and existing
  concurrency. Do not add a redundant broad `push` trigger; do not use workflow `paths` filters or
  job-level `if` skips for the required gate.
- **522** extends existing PO-approved `performance-qualification.yml` and the same 515 runner/reference
  for scheduled/full and release qualification. Do not create `performance-pr.yml` or a separate
  framework; do not add `pull_request` to `performance-qualification.yml`.
- Justification: the execution/acceptance boundary that differs is **bounded PR enforcement** (required
  check on every PR, cheap) versus **heavier scheduled/release qualification** (PO-controlled, expensive,
  serialized, not per-PR). Those boundaries already map to `ci.yml` and `performance-qualification.yml`;
  a third/shared workflow file would add trigger/handle/contract surface without a distinct boundary.
- Rejected alternatives: a workflow per stage/scale; adding `pull_request` to the qualification workflow;
  a broad `push` trigger; a path-filtered required performance workflow; a separate shared `workflow_call`
  wrapper duplicating the trigger surface.

**Exact triggers, permissions, artifacts, cleanup, concurrency, 521:**

- **516 PR lane triggers:** existing `pull_request` + `workflow_dispatch` in `ci.yml` only. A PO push on an
  existing PR can trigger `pull_request`; a push without a PR is **not** assumed to run the workflow (plan
  112 51–59). If push-without-PR is ever wanted it requires a narrow explicit approved trigger decision;
  default is no new push trigger. Never broad `push`.
- **522 triggers (all PO-approved before change):** keep `workflow_dispatch` (manual PO dispatch, existing
  bounded input validation; mode/input changes require PO approval and honest updates to
  `tests/test_performance_qualification_workflow.py`). Add `schedule` with the exact PO-supplied cron(s)
  only after approval (`R513-SCHEDULE-AUTHORITY`); scheduled workflows run from the default branch in UTC
  and are disabled after 60 days without repository activity (`dependency-maintenance.yml` comment 18–21).
  Release qualification requires an explicitly approved ref/trigger (for example PO manual dispatch with an
  approved release ref/SHA, or a narrow approved tag/release event); no deploy side effect.
- **Permissions:** `contents: read` for both workflows; SHA-pinned actions; every checkout
  `persist-credentials: false`; no secrets/registry push/`gh` write/token mutation; synthetic disposable
  credentials only in qualification; sanitized artifacts. Never broaden permissions for telemetry or
  evidence; agents read with 521.
- **Artifact contract/retention:** keep existing qualification artifact names/contents
  (`performance-qualification-<mode>-<run_id>-<attempt>`: `dispatch.json`, `suitability.json`,
  `result.json`, `cleanup.json`; sanitized, bounded, 7-day retention). PR lane artifact: sanitized typed
  routing decision, per-scenario comparison with `base_sha`/`candidate_sha`/`reference_identity`/revisions,
  noise/confidence, correctness, resource counters, verdict/exit, cleanup proof; name includes
  mode/run_id/attempt; bounded size; no raw CSV/credentials/absolute host paths. Required files must fail
  the step if absent (do not silently `warn` away required evidence). Retention is **7 days** for both PR
  comparison and scheduled/release assurance artifacts (§7.5); no new state store.
- **Cleanup:** existing runner ownership-marker cleanup always runs (workflow `:338-360`); PR/test stack
  teardown with `if: always()`; isolated project/scratch/secret namespaces; no host port for internal
  metrics; 522 keeps serialized heavy measurements via `concurrency` `cancel-in-progress: false` and proves
  teardown/absence; cancel of a superseded PR run is never a pass.
- **521 read-only evidence protocol:** after a PO push/dispatch, agents map `GH_READ_TOKEN` to
  process-local `GH_TOKEN` only for the explicit repository, use read-only Actions/Contents requests, and
  record repository, workflow, event, exact SHA, run ID, attempt, job, conclusion and sanitized artifact
  digest/log hash (`.ai/research/521-actions-evidence.md`; Recipe 17). Queued, skipped, cancelled, absent,
  stale, mismatched-SHA/attempt or inaccessible evidence is **not success**; the credential is never used
  to dispatch, rerun or cancel. Both 516 and 522 acceptance evidence use this protocol; hosted runner
  access/trigger is a PO-owned blocker, never a local proxy for a pass.
- **Preserve current required job names/handles (516):** do not rename, remove or retarget the six existing
  `ci.yml` jobs; do not change the `pull_request`/`workflow_dispatch` trigger shape. Add a new
  always-running job handle (or two, deterministic vs runtime, each reporting on every PR) inside `ci.yml`;
  its name is a new required-check handle that the PO must add to branch protection/ruleset outside the
  file (`R513-HOSTED-ACTIONS`). No job-level `if`/path filter for skip: the selector runs inside the
  callable gate and emits a typed recorded reason; deterministic checks always execute; unknown/shared
  change defaults to the full bounded relevant suite; invalid reference/missing/inconclusive/unauthorized
  skip fails non-zero. `ci-host-contracts` remains required; no job gains broader permissions.

---

## 7. Product Owner decision record (authoritative, verbatim)

**Authority:** Product Owner. **Decision date:** 2026-12-21. **Obtained through:** the Tech Lead decision
pack. The five answers below are recorded verbatim; no answer was inferred, paraphrased or self-approved.

1. **New pinned dev dependencies: "Approve both knip + jscpd (Recommended)"**
   — `knip 6.57.0` (frontend unused files/deps, ~3.8 s, files/dependencies/devDependencies blocking;
   exports/types advisory/reviewed; generated API ignored) and `jscpd 5.4.4` (cross-language clone signals,
   ~1.9 s); core AST census still has no new dependency.
2. **Clone threshold: "20 lines / 100 tokens (Recommended)"**
   — fails only on new clone pairs beyond the 3 reviewed baseline pairs; generated/test paths excluded;
   clone signals require human/agent semantic review.
3. **Regression rule: "+10% slowdown = regression"**
   — on a noise-stable comparison, a slowdown greater than +10 % against matched base or the fixed
   reference is a regression; the approved 5 % A/A and host-drift noise-rejection rule is unchanged; noise
   drift >5 % or insufficient samples is inconclusive (at most one bounded confirmation rerun, then
   no-pass); regression verdicts stay separate from absolute product target verdicts.
4. **PR runtime envelope: "15 min, bounded read+options, 1 rerun (Recommended)"**
   — maximum 15-minute PR runtime job, matched base+candidate arms on the bounded read/options scenario
   group, at most 1 confirmation rerun within budget, scratch ≤3 GiB; deterministic guards run on every PR
   regardless.
5. **Artifact retention: "7 days"**
   — PR comparison and scheduled/release assurance artifacts retained 7 days; no durable store beyond
   GitHub artifacts + committed reference + decision records.

---

## 8. Proposed decision-register candidates (candidates only; register not edited)

IDs below are **proposals** for the Tech Lead/planner to place using the register's existing append-only
row format (`docs/00-overview/decision-register.md` "How to use it" lines 25–34). `513` is read-only and
does not edit the register; owning implementation tasks write the rows where they update docs. Existing
sections/IDs may be assigned by the owner; wording must not weaken mandatory scope.

**Affected section: `## Performance and single-pass processing`** (or a new section if preferred).

| Proposed ID | Decision | Rejected alternative | Consequence | Status | Evidence |
|---|---|---|---|---|---|
| `PERF-R12` | The protected performance reference is **immutable** and authoritative by its committed identity (path, content SHA-256 pin, schema, recipe SHA-256, linked manifest SHA-256). Regression detection uses matched base/candidate runs on comparable isolated hardware for detection/calibration and the fixed reference for cumulative drift; successive changes never auto-update/ratchet the reference. Reseed or a new scale reference requires an attributed Product Owner decision, independent review and recorded new identity/digest; an agent may never change the reference to obtain a green check; an unauthorised reference change fails the gate closed. | Auto-updating/ratcheting the baseline, a mutable stored baseline, agent/CI reseed, copying a new reference over the old one without decision and independent review. | 515 pins the reference digest/guard and never writes the reference; 516 fails unauthorised reference changes; reference changes are reviewed and recorded; cumulative drift accumulates against one fixed point. | proposed/active | plan 112 16–27, 43–49, 132–137; 513 amendment 64–71; 519 13–31, 90; 516 AC3; 515 AC2. |
| `PERF-R13` | Regression verdicts and absolute product target verdicts are **separate outputs**. A target miss stays visible in its owning requirement/gate and is never blessed, relaxed or converted to a regression pass; a regression never alters an absolute target; known target misses require no initial speedup; bounded first-stage fixture measurements are never extrapolated as capacity proof (10×/30 s and exact-cardinality refusal remain owned/unmeasured until their objectives record an approved amendment/measurement). | Treating a baseline target miss as regression failure to force speedups; relaxing/redefining 200 ms p95 or 10×/30 s to match the baseline; treating the bounded first-stage fixture (3× row volume fixed cardinality) as 10× or capacity proof. | Every 515/518 report emits both verdicts with provenance; target owners remain responsible; the regression gate fails only on actual regression, bad correctness, missing/inconclusive required evidence, invalid reference or unauthorised skip. | proposed/active | plan 112 24–27, 44–49; 519 7, 43, 61, 65, 80; `testing.md` 1350–1360, 1435–1449; 515 AC2/AC3; 518 AC. |
| `PERF-R14` | Impact routing for runtime comparisons is **conservative and recorded**: deterministic guards run on every PR; runtime comparisons run only for performance-relevant changes; shared/cross-cutting/unknown/empty unresolved scope defaults to the complete bounded relevant suite; only an explicitly reviewed proven non-impact allowlist (e.g. docs-only) may skip runtime with a recorded reason, never skipping deterministic checks. Unavailable, inconclusive, missing required measurement, invalid reference or unauthorised skip is never a pass; inconclusive triggers only a bounded rerun within approved budget then no-pass. | Measuring everything on every PR; skipping shared/unknown changes by inference; path-filtered required workflows or job-level skips; treating an advisory selector (`test-shadow`) or a missing check as green; allowing agents to edit the skip map without review/expiry. | 515 provides the typed selector/report; 516 invokes it in an always-reporting required job; skip exceptions carry named owner, rationale, expiry/re-entry and independent review; 518 demonstrates conservative selection and negative controls. | proposed/active | plan 112 20–23, 52–59; 513 amendment 64–71; 515 AC3; 516 AC1–AC4; `Makefile.ps1` `$ShadowSelections`/`Get-ShadowPathKind`; `testing.md` 597–678. |
| `PERF-R15` | A single shared callable performance runner/reference is used by both lanes; bounded PR assurance reuses existing `ci.yml` `pull_request` + `workflow_dispatch`, stable job handles and `contents: read`, with no redundant broad `push` trigger or path-filtered required workflow; scheduled/full and release qualification extends the existing PO-approved `performance-qualification.yml` only within an explicitly PO-approved schedule/ref/budget/scope and never deploys or mutates production. No workflow per stage unless a distinct execution/acceptance boundary justifies it. Agents read hosted evidence read-only through the 521 protocol and never push/dispatch/rerun; missing, missed, skipped, stale or mismatched evidence is never a pass. | A workflow per stage/scale; adding `pull_request` to the qualification workflow; a broad push trigger or path-filtered required performance workflow; a duplicate runner/framework; an agent dispatching or proxying local success as hosted evidence. | 516 adds always-run job(s) inside `ci.yml` without touching existing handles/triggers; 522 extends `performance-qualification.yml` and updates its pinned contract tests only with PO approval; 521 retrieval binds exact SHA/run/attempt/artifact digest; hosted blockers remain owned, not green. | proposed/active | plan 112 51–68, 79–99, 135; 516 AC2–AC4; 522 AC2/AC3; 521 report; workflow files. |
| `PERF-R16` | Operational telemetry reuses existing surfaces (`/health`, admin `/health/detailed`, `request_duration` JSON logs, queue exporter on 9101, `managed_batch_stage` logs/spans, capacity refusals, compose limits) and adds only bounded, justified gaps; no duplicate monitoring stack, no high-cardinality personal/data labels or raw queries/parameters, absent telemetry is never zero, typed classification distinguishes capacity refusal vs correctness failure vs missing data vs SLO regression, deployed revision is a bounded deployment identity (not per-request label), and staged/synthetic evidence is never claimed as production telemetry before deployment. | A second metrics/observability stack; per-request UUID/full-path/user labels or raw SQL; treating absent series as zero or a pass; treating a 401/403/503 admin health probe as an outage; claiming staged evidence as production monitoring. | 517 touches only the named seams/docs/tests, preserves pinned health/exporter/log/stage contracts, documents supported frontend boundary and unmeasured axes honestly, includes missing-telemetry visible-failure and staged alert/recovery proof with named operator/runbook. | proposed/active | plan 112 70–75; 517 AC1–AC3; audit-517 §2/§4; `DP-1`, `DP-2`, `D-15-G`, `D-15-H`; `deployment.md` 1652–1744; `health-api.md` 378–459. |

**Threshold/authority row (proposed id, e.g. in `## Performance and single-pass processing` or
`## Capacity and admission`):**

| Proposed ID | Decision | Rejected alternative | Consequence | Status | Evidence |
|---|---|---|---|---|---|
| `PERF-R17` | No regression-effect threshold or telemetry alert threshold is accepted by assumption, observed noise or agent choice; it derives only from an approved envelope figure or an explicit Product Owner/owner decision recorded before implementation. Baseline changes/reseeds and bounded exceptions require Product Owner/independent review; unset thresholds fail closed (inconclusive/missing-data, not a pass). | Inventing thresholds from observed noise/first-stage single observations, letting the implementor pick alert numbers, lowering/relaxing thresholds to pass, silently accepting a baseline miss. | 515/517 parameterise thresholds and remain fail-closed until values are recorded; 516/522 enforce no-pass; decision register/owner evidence cites each value; validator rechecks the row. | proposed/active | 513 AC3/AC4; plan 112 29–34, 132–137; 519 61–65; 516 AC1/AC3; 517 AC2; audit-517 §3. |

---

## 9. Handoff contracts and residual dispositions

### 9.1 Handoff to `514` (architecture and new-code quality invariants)

**Invariants to encode:**

1. **Backend direct layer direction** in `tests/test_api_layering.py` (existing file, 514 `files`):
   - Keep existing raw-SQL tests and anti-vacuity floor; add route→`mkobi.db` direct import ban.
   - Services must not directly import `mkobi.api` or `fastapi`; repositories must not directly import
     `mkobi.services` or `mkobi.api`.
   - **Preserve documented/legitimate exceptions** rather than inventing new rules that fail current
     architecture: `api/routes/admin.py → mkobi.db.repositories.registration_request_repo` and
     `api/routes/auth.py → mkobi.db.repositories.user_repo` (accepted debt
     `docs/06-backend/architecture.md:67-85`); `api/deps.py → mkobi.db.repositories.*` (DI composition
     root); `services/file_processing.py:645 → workers` (lazy enqueue); `db/seeders/demo_dashboard.py →
     services` (dev seeding); `utils/staging_capacity.py:997 → services`; `utils/exceptions.py`/
     `utils/validators.py`/`models/auth.py` lazy imports. Encode rules direct-only; do not use transitive
     layering (import-linter transitive trial proved it conflicts with DI).
   - **Fix host collectability:** resolve routes path from `Path(__file__)` (e.g.
     `Path(__file__).resolve().parents[1] / "src/mkobi/api/routes"`) instead of
     `from mkobi.api.routes import __file__`; do not import any `mkobi` module in this pure-AST file, so
     `test-fast` can run it without `libmagic`.
2. **Dead code signals (Python):** unimported module census (baseline 1: `mkobi.api.routes.filters`, 6-line
   retired placeholder not in `app.py:517-523`; review retain vs remove) and zero-reference top-level def
   census (baseline 16 names below; review each — remove or record rather than blindly suppress):
   `dashboard_packages/theiss/preprocessing.py:86 metrics_definition`,
   `db/repositories/dashboard_query_repo.py:2848 _measure_text`,
   `interfaces/service_interfaces.py:837 IDashboardQueryService`,
   `models/dashboard_query.py:233 QueryChartSelection`, `models/types.py:28 DimensionData`, `:40 MetricData`,
   `:64 FilterCondition`, `:72 ChartFilterConfig`, `:247 LoginResponse`, `:279 DimensionModel`,
   `:291 MetricModel`, `:333 FilterConfigModel`,
   `services/file_processing.py:578 get_and_validate_processing_log`, `utils/exceptions.py:268
   FileUploadException`, `:301 AuthenticationException`, `:308 ConflictException`. These are **signals**,
   not proven behavioral deadness; human/agent review required.
3. **Dependency declarations (Python):** `tomllib` + AST census of `pyproject.toml` declared deps vs
   imports across `src/`, `tests/`, `alembic/`, `.ai/tools`; explicit distribution→module map
   (`python-jose→jose`, `python-multipart→multipart`, `python-magic→magic`,
   `email-validator→email_validator`, `pydantic-settings→pydantic_settings`, etc.) and owned implicit-use
   exceptions (observed: `uvicorn` deployment-only, `aiofiles` dynamic startup check, `email-validator`
   pydantic runtime, `python-multipart` FastAPI form runtime). Do not gate transitive/missing-dep
   DEP001-like issues.
4. **Registry-wide/package invariants:** parameterize structural checks over `REGISTERED_KEYS` (`theiss`,
   `demo`) rather than Theiss-only fixtures; promote/recreate structural witness checks (365 scratch
   witnesses absent — do not assume copyable). Existing single-pass/EXPLAIN/options/coverage/DIA tests
   remain the base; add missing registered-release coverage without editing production artifacts. Package
   import graph already registry-wide via Template Compliance.
5. **Frontend:** keep existing FSD layering test. `knip 6.57.0` is approved: configure generated ignore
   (`src/shared/api/generated`), gate `files,dependencies,devDependencies` blocking with `exports/types`
   advisory/reviewed; existing `noUnusedLocals`/`Parameters` + ESLint remain the baseline for locals.
   `jscpd 5.4.4` is approved at `--min-lines 20 --min-tokens 100` with the 3 reviewed baseline clone pairs.

**Dedupe existing import-guard duplication:**

- `tests/test_template_compliance.py::_assert_no_forbidden_imports` (`:861-908`) and
  `test_package_import_graph_never_reaches_application_layers` (`:895-908`) are the **more complete**
  guard (transitive over `src/mkobi/dashboard_packages` plus optional extra scan path for negative
  control).
- `tests/dashboard_packages/test_resource_contracts.py` repeats the same `FORBIDDEN_PACKAGE_IMPORTS` tuple
  (`:43-51`), a direct-only scan (`test_package_modules_never_import_application_layers`, `:1282-1293`),
  and the shared-prep leaf guard (`test_shared_preparation_does_not_import_a_template_package`,
  `:1295-1311`), duplicating `test_template_compliance.py:911-926`.
- **Do not add a third copy.** Choose one owner for the forbidden tuple/helper (keep
  `test_template_compliance.py` as guard home or extract one shared support constant/helper under
  `tests/dashboard_packages/`), have the other module call/delegate, and verify both modules stay in the
  `template-compliance` selected set (`Makefile.ps1:1787-1798`). Behaviour stays identical (transitive
  plus extra scan path, shared-prep leaves) and the `forbidden-dependency` negative control must still
  fail the gate.

**Placement so bounded PR checks actually run them:**

- Host `test-fast` executes only 5 fixed files and no `tests/dashboard_packages`, and does not include
  `test_api_layering.py`; `Makefile.ps1` is **not** in 514's `files`. 514 must put pure-AST
  architecture/hygiene tests in host-runnable files (extend `tests/test_api_layering.py` for layer rules;
  for a new hygiene module path the Tech Lead plan must add/approve it because 514's `files` list names
  only `tests/test_api_layering.py` and `tests/dashboard_packages`), and hand 516 the exact file list to
  append to `Invoke-TestFast`'s fixed selection (or one canonical host target if 516 prefers not to widen
  `test-fast`). Until 516 wires it, 514's callable evidence is direct
  `uv run --no-sync pytest -q --no-cov tests/test_api_layering.py [new module]`; it is already collected by
  `test-all` and therefore runs in required `ci-backend-tests` (`ci.yml:189-191`).
- Container `template-compliance` runs the fixed selection; additions inside `test_template_compliance.py`
  (in selection) run automatically. New modules under `tests/dashboard_packages` require 516 to add them
  to the selection (or rely on `test-all`). Host lacks `libmagic`; tests that import `mkobi`/services stay
  container-only. Keep deterministic AST/census tests import-free so they run host-fast.
- Frontend: existing `fe-test` runs all Vitest tests including `layering.test.ts`; `fe-lint` runs ESLint.
  New knip/jscpd need the single canonical target wired by 516 in existing `ci-static-and-frontend`; no new
  job/workflow.
- `test-shadow` remains advisory; do not rely on it as the mandatory gate.

**Exception manifest storage:** single committed machine-readable manifest (JSON; owner-assigned path
under `tests/fixtures/` or `.ai/context/`) with per-entry `gate`, `rule`, `path/module/target` (or clone
fingerprint), `owner`, `rationale`, `reentry` (expiry/condition). Suggested initial entries: 2 route→repo
edges (documented debt + docs reference), `api.deps` DI allowance (rule scope exclusion rather than
exception), `routes/filters.py` (if retained), reviewed subset of the 16 symbol candidates, implicit
dependency allowances, 1 knip unused file, 3 jscpd clone pairs. Missing metadata, stale entries, or new
violations fail. No blanket suppressions and no line-count targets; semantic duplicates require explicit
human/agent review recorded in the test/doc process. Ratchet: baseline must only shrink; a stale entry is
an error until removed/updated; any new exception requires owner/rationale/re-entry and independent review
(`docs/00-overview/development-process.md`).

**Negative controls without mutating production artifacts:**

- Follow existing seams:
  - **Pure fixture / tmp_path** (like `layering.test.ts:152-175` and Template Compliance's
    `_install_resource_directory`): write a temporary mini-tree under `tmp_path` containing a violating
    route import / dead module / duplicate block, run the same pure checker function, assert the exact
    offender and metadata; production sources untouched.
  - **Env-scoped fault injection** (like `MKOBI_TEMPLATE_COMPLIANCE_CONTROL`,
    `test_template_compliance.py:78-86,173-220`): add a separate off-by-default env seam (e.g.
    `MKOBI_ARCHITECTURE_CONTROL`) or use the existing extra-scan-path list pattern so a control run fails
    by exact mechanism and exits non-zero without editing tracked files. End-to-end `--negative-control
    <class>` target wiring belongs to 516 (`Makefile.ps1`); 514 provides the seam and fixture tests.
  - **CLI tool controls:** run knip/jscpd (or deptry if substituted) against a tiny isolated fixture
    directory under `tmp_path` with one deliberate unused file/dependency/clone; never mutate production
    files; in CI the regular repo run is the positive control.
- Keep `test-fast`/`template-compliance` clean path green and a deliberate failure demonstrating the exact
  class for each new guard.

**Ownership / file-list blockers for 514/516:**

- 514's allowed `files`: `tests/test_api_layering.py`, `tests/dashboard_packages/test_template_compliance.py`,
  `frontend/eslint.config.js`, `tests/dashboard_packages` (plus docs `docs/06-backend/testing.md`,
  `docs/11-guides/create-dashboard.md`). A new root test module, exception manifest,
  `pyproject.toml`/lockfile, `frontend/package.json`/`frontend/package-lock.json` are **not** in that list;
  516 owns `Makefile.ps1`/`ci.yml`. Planning must explicitly assign: new test module path, manifest path,
  package manifest/lock owner (PO-approved knip/jscpd pins), and target wiring owner.
- Documentation obligations: `docs/06-backend/testing.md` (gate usage, exception ownership, negative
  control classes) by 514; `docs/00-overview/development-process.md` (required checks/authority) by 516.

### 9.2 Handoff to `515` (matched performance regression and capacity suite)

- **Consume:** 510 reference/manifest/scenario and `.ai/tools/qualification_runner.py` (call once per
  revision; do not fork a parallel benchmark); 519 approved figures/noise rule; §6 gate contract; 519/510
  exact oracle and `capacity_claim: none` semantics.
- **Deliver:** one callable headless runner with explicit pinned workload/reference/revisions/envelope and
  typed machine-readable result + exit verdict; two-verdict schema (`regression_verdict` vs
  `target_verdict`); reference identity/digest pin + deterministic guard test; matched base/candidate +
  fixed-reference comparisons; noise/confidence/spread/environment drift/missing measurements; bounded
  representative coverage of ingestion, FRESH/APPEND, read/options/Apply/render/export and contractual
  counters (API-first; rendered evidence only where needed); impact selector/routing output for 516;
  bounded rerun policy (PO-approved max 1 confirmation rerun within the 15-minute env); sanitized
  artifacts; no auto baseline overwrite/relaxation.
- **Fix first:** `.ai/tools/load_profile.py` has 4/5 request shapes on retired routes (verified; §2.4).
  Reuse its sanitized metric definitions/refusal/queue/PG probes, but exercise live Managed routes and a
  single statistics contract; do not let its linear-interpolated p95 replace the 510 nearest-rank p95
  convention. Reuse `.ai/tools/qualification_runner.py` and
  `tests/dashboard_packages/qualification_first_stage_scenario.py`; **do not build the comparison on
  `load_profile.py`**. Do not edit `Makefile.ps1` or shared fixtures without serialization with 514/516.
- **Reference honesty:** the first-stage reference is initial/noise-rejected (`comparison_permitted: false`
  everywhere, 4/5 cells rejected, `capacity_claim: none`, raw samples absent, artifact expires
  2026-12-28). 515 pins the immutable reference identity/digest guard, re-evaluates noise per comparison,
  returns `inconclusive`/no-pass where comparison is not permitted, and never rewrites the reference.
- **Acceptance evidence:** runner + approved reference identity + typed report/exit contract; positive and
  negative controls for an injected real extra work/time/resource regression, cumulative drift, wrong
  output, missing metric and noisy environment; `tests_to_run` `test-fast` and
  `test_qualified_options_latency_benchmark.py -s`; document in `docs/06-backend/testing.md`.
- **Blocked until:** PO decisions on +10 % regression boundary (now given, §7.3), 15-minute PR runtime
  envelope with 1 rerun (now given, §7.4) and 7-day retention (now given, §7.5) — all recorded 2026-12-21.

### 9.3 Handoff to `516` (bounded assurance gates in PR CI)

- **Deliver:** wire 514 deterministic guards (every PR, no skip) and 515 bounded selector/runner into
  `ci.yml`; add always-running job handle(s) calling one canonical Makefile/callable entry point per gate;
  pass validated base/candidate SHAs; typed routing decision and comparison summary artifact; fail
  non-zero on detected regression, missing/inconclusive/invalid-reference evidence, unauthorised skip;
  keep `pull_request` + `workflow_dispatch`, `contents: read`, existing concurrency and all six existing
  job names/handles unchanged (no broad push; no path filter; no job-level `if` skip).
- **Workflow reuse (approved):** no new workflow file — 516 extends `ci.yml` only, with always-reporting
  job(s), preserving `pull_request` + `workflow_dispatch`, `contents: read`, six stable handles, no broad
  push, no path filter, consuming 515's event-neutral entry point.
- **Do not:** use path-filtered required workflow/job-level skip; change existing trigger/job handles;
  claim local evidence as hosted; use `GH_READ_TOKEN` to write/dispatch.
- **Acceptance:** actual required lane evidence after PO push with an open PR, positive and negative
  (controlled failing candidate) hosted runs verified read-only via 521 exact-SHA/run/attempt; new handle
  added to branch protection/ruleset by PO; `roadmap-check`, `config-check --offline`,
  `template-compliance`; docs `docs/00-overview/development-process.md` and `docs/06-backend/testing.md`;
  retention (7 days) and cleanup proof.
- **Blocked until:** hosted PO actions (`R513-HOSTED-ACTIONS`); threshold/budget/retention decisions are
  now recorded (§7).

### 9.4 Handoff to `517` (operational regression telemetry and alerts)

- **Consume:** audit-517 findings/facts and §6.9 design; preserve existing health/exporter/request-
  duration/stage contracts; no new observability platform/dependency; no overlaps with CI wiring;
  serialize `docs/10-deployment/deployment.md` with 522.
- **Deliver:** one canonical bounded mechanism per signal (pending `R513-TELEMETRY-SCOPE`), route/operation
  p95/error/refusal, T1 stages/throughput, T2 query-cost treatment, queue waits reconciliation
  (`oldest_job_read_unavailable` probe/fix or typed limitation), CPU/memory/storage headroom treatment
  (bounded signal or honest unmeasured with owner/re-entry), supported frontend boundary statement,
  deployed revision correlation, typed four-class mapping with absence-not-zero tests, named
  owner/runbook/diagnostic command from `R513-TELEMETRY-THRESHOLDS`, staged alert+recovery exercise with
  missing-telemetry visible failure, sampled low-overhead evidence per `PERF-R8`, docs `health-api.md` and
  `deployment.md`, mandatory tests `test_health.py`, `test_request_duration.py`,
  `test_queue_exporter.py`, `test_processing_logs.py`.
- **Must not:** claim real production telemetry before deployment; touch `/health` shape/admin gating;
  emit high-cardinality personal labels/raw SQL/parameters; add a second stack or weaken existing tests;
  invent alert thresholds/operator names.
- **Blocked until:** `R513-TELEMETRY-THRESHOLDS` and `R513-TELEMETRY-SCOPE` (Product Owner).

### 9.5 Handoff to `522` (scheduled and release capacity qualification in Actions)

- **Deliver (after `R513-SCHEDULE-AUTHORITY`):** extend `performance-qualification.yml` + 515 runner for
  PO-approved schedule/release qualification using the same runner/reference; exact PO-approved cron,
  permitted refs, dispatch/release trigger, scope/envelope, timeout/runner/cost/storage limit, serialized
  heavyweight concurrency (`cancel-in-progress: false`), artifact contract/retention (7 days), cleanup
  proof, periodic-failure notification/re-entry and alert owner, no deploy side effect, no PR trigger
  duplication/full-matrix default/4-hour campaign; update `tests/test_performance_qualification_workflow.py`
  honestly with approved trigger/input contract; docs `docs/06-backend/testing.md` and
  `docs/10-deployment/deployment.md` (serialize with 517); hosted evidence via 521 exact SHA/run/attempt
  only after PO action; missed/failed/unavailable required qualification is not a pass.
- **Workflow reuse (approved):** 522 extends existing `performance-qualification.yml` and its policy
  tests only under `R513-SCHEDULE-AUTHORITY`; no new workflow file.
- **Blocked until:** `R513-SCHEDULE-AUTHORITY` and `R513-HOSTED-ACTIONS`. Until then only trigger-neutral
  preparation is permitted; the existing 520 manual dispatch contract stays intact.

### 9.6 Expectations for `518` (independent verification, `executor: Codex`)

- Perform local independent verification and negative controls when dispatched in a non-DeepSeek
  host-capable lane: demonstrate architecture violation, extra work, dead/duplicate new code,
  latency/resource regression, slow cumulative drift, missing evidence and a simulated operational
  regression fail the actual required gate while the clean control passes at a pinned revision; exercise
  the conservative impact selector, noise rejection, bounded rerun and no-pass states; verify reference
  immutability/digest guard and that no agent can silently change the protected reference or evade a
  required gate; verify staged alert/recovery with missing-data classification and absence-not-zero; map
  AC1–AC5 to OBJ-033/C1–C5 in `.ai/tasks/validation/512-continuous-assurance.md`.
- Hosted-Actions evidence (516 positive/negative controls, 522 scheduled/release runs) remains blocked
  until the PO performs the actions in `R513-HOSTED-ACTIONS` (push/PR, branch-protection/ruleset handle
  addition, default-branch qualification workflow, authorized dispatches, `GH_READ_TOKEN`); local or
  branch-only evidence is never a pass.

### 9.7 Material findings and dispositions

These match the `513` task record's `residual_items` exactly.

1. `A-365-STRUCTURAL-GUARD` — **`reopen 514`**, owner `implementor`: 365 scratch witnesses
   `SERVICE_FLOW_OK`/`STATEMENT_SHAPES_OK` absent from this worktree; durable oracle archive half skips
   without a hard-coded Windows path; 514 encodes registry-wide structural invariants over
   `REGISTERED_KEYS` (`theiss`, `demo`) and recreates/promotes witnesses without assuming scratch scripts
   are copyable.
2. `R513-LOAD-PROFILE-RETIRED` — **`reopen 515`**, owner `implementor`: 4 of 5 `load_profile.py` request
   shapes target retired routes (`/api/v1/layouts`, `/api/v1/upload/status/{task_id}`,
   `/api/v1/data/aggregated`, `/api/v1/upload/{dashboard_id}`); only `managed_staging` is live; reuse
   `.ai/tools/qualification_runner.py` + `tests/dashboard_packages/qualification_first_stage_scenario.py`;
   515 must not build the comparison on `load_profile.py`.
3. `R513-REFERENCE-INITIAL` — **`reopen 515`**, owner `implementor`: 510 first-stage reference is
   initial/noise-rejected (`comparison_permitted: false` everywhere, 4/5 cells rejected, `capacity_claim:
   none`, raw samples absent, artifact expires 2026-12-28); 515 pins the immutable reference
   identity/digest guard, re-evaluates noise per comparison, returns inconclusive/no-pass where comparison
   is not permitted, never rewrites the reference.
4. `R513-GATE-RULE` — **`mapped_to_objective`**, owner `tech-lead`: OBJ-033/C3; PO decision 2026-12-21
   gives the +10 % slowdown regression boundary with the 5 % noise-rejection rule unchanged, inconclusive
   → at most one bounded rerun → no-pass, separate regression vs absolute target verdicts.
5. `R513-PR-ENVELOPE` — **`mapped_to_objective`**, owner `tech-lead`: OBJ-033/C3; PO decision 2026-12-21
   gives the 15-minute bounded read+options matched base+candidate PR envelope, max 1 confirmation rerun
   within budget, scratch ≤3 GiB, deterministic guards on every PR, runtime only for
   performance-relevant or unknown/shared changes.
6. `R513-RETENTION` — **`mapped_to_objective`**, owner `tech-lead`: OBJ-033/C3; PO decision 2026-12-21
   gives 7-day retention for PR comparison and scheduled/release artifacts; no durable history store
   beyond GitHub artifacts + committed reference + decision records.
7. `R513-NEW-DEPS` — **`reopen 514`**, owner `implementor`: PO approved 2026-12-21 `knip 6.57.0` and
   `jscpd 5.4.4` plus the 20 lines/100 tokens threshold and 3 reviewed baseline clone pairs; planning
   assigns `frontend/package.json` and lockfile ownership; 514/516 implement gates and one canonical host
   entry point.
8. `R513-REJECTED-TOOLS` — **`rejected`**, owner `tech-lead`: rejected 2026-12-21 on the measured
   comparison — `import-linter 2.18` (duplicate direct contracts; transitive conflicts with DI; deprecated
   ignore options), `vulture 2.16` (491 findings at confidence 60, mostly framework hooks),
   `deptry 0.25.1` (equivalent coverage by `tomllib`+AST census; optional owner swap only), pylint
   duplicate-code (unpiloted, Python-only, heavier), custom ESLint layer rules (no project graph;
   duplicates the Vitest layering test).
9. `R513-DUPLICATE-IMPORT-GUARD` — **`reopen 514`**, owner `implementor`: `test_resource_contracts.py`
   duplicates the forbidden-package tuple and shared-preparation leaf guard owned by
   `test_template_compliance.py`; consolidate to one owner without a third copy; keep
   forbidden-dependency negative control failing.
10. `R513-DEAD-SIGNALS` — **`reopen 514`**, owner `implementor`: baseline signals — 1 unimported module
    (retired placeholder `api/routes/filters.py`, not in `app.py` routers), 16 zero-reference top-level
    symbols (heuristic, not proven dead), 1 knip unused file
    (`frontend/src/shared/hooks/useApiError.ts`), 0 unused Python/frontend deps; review each, remove
    genuinely dead legacy or record an owned exception with owner/rationale/re-entry in one
    machine-readable manifest; no blanket suppression, no blind deletion.
11. `R513-API-LAYERING-HOST` — **`reopen 514`**, owner `implementor`: `tests/test_api_layering.py` cannot
    collect on host because importing `mkobi.api.routes` pulls `libmagic`; 514 resolves the routes path
    via `Path(__file__)` and keeps the file import-free so bounded host checks run it; 516 appends the
    pure-AST meta-test files to the bounded entry point.
12. `R513-ROOT-NODE-TOOLCHAIN` — **`pending_decision`**, owner `tech-lead`: decision request — root
    `package.json` declares `ts-morph`/`ts-node`/`tsx`/`js-yaml` but root `node_modules` is absent and
    research 207 records them as never invoked; decide retain with owned exception, retire in bounded
    cleanup, or adopt; outside frontend knip scope; no blind deletion; what the answer unblocks: root
    toolchain disposition and 514 dead-dependency scope.
13. `R513-TELEMETRY-THRESHOLDS` — **`pending_decision`**, owner `Product Owner`: decision request —
    approve numeric alert thresholds/expressions/severity/duration for route p95/error/refusal, queue
    depth/oldest-age/refusal, T1 stage/throughput, T2 query cost, CPU/memory/storage headroom,
    frontend/client errors and missing telemetry; name operator/alert owner, escalation path, receiver
    provisioning and runbook owner (approved figures exist only for 200 ms filter p95, admission limit
    4/worst-case wall 4500 s, 50 GiB/4 GiB storage, compose limits, reconciler 300 s, RPO/RTO); what the
    answer unblocks: 517 alert rules/tests/runbook and staged exercise; 518 simulated operational
    regression/alert-recovery acceptance.
14. `R513-TELEMETRY-SCOPE` — **`pending_decision`**, owner `Product Owner`: decision request —
    approve/reject bounded additions: (i) log-derived reproducible queries vs bounded stdlib
    histogram/route-template metric extension, (ii) deployed revision identifier on admin
    `/health/detailed` + log context + build-info gauge, (iii) CPU/memory headroom and T2 query-cost
    bounded signals vs typed unmeasured with owner/re-entry, (iv) frontend performance signals vs keeping
    client-errors-only boundary, (v) isolated staging/synthetic alert-recovery exercise authority; what
    the answer unblocks: 517 implementation seams/tests and 518 production-signal and staged
    alert/recovery verification.
15. `R513-SCHEDULE-AUTHORITY` — **`pending_decision`**, owner `Product Owner`: decision request — 519
    grants no schedule/trigger authorization; authorize 522 exact UTC cron cadence, permitted refs,
    release trigger form (operator dispatch on approved ref vs narrowly approved event/tag),
    scenario/scale/cardinality/concurrency/sustained envelope (existing five approved cells only vs
    heavier), runner/time/storage/cost limits, periodic-failure notification/re-entry and alert owner;
    what the answer unblocks: all 522 trigger/contract-test changes, schedule activation and hosted
    evidence; absent authorization stays unavailable and never a pass.
16. `R513-HOSTED-ACTIONS` — **`pending_decision`**, owner `Product Owner`: decision/action request — push
    the candidate branch and open the first PR for 516 positive/negative controls, configure branch
    protection/ruleset on `main` requiring the new gate handle(s), merge the reviewed qualification
    workflow to the default branch and perform authorized dispatches for 522, keep/provide
    `GH_READ_TOKEN` for read-only 521 evidence retrieval; what the answer unblocks: 516/522 acceptance
    evidence and 518 independent hosted verification; local or branch-only evidence is never a pass.
17. `R513-TELEMETRY-SEAMS` — **`reopen 517`**, owner `implementor`: deployed revision absent from
    health/logs/metrics; queue oldest-job age typed unavailable in all 510 hosted cells; T2 query cost has
    no live per-statement counter (`pg_stat_statements` not enabled); CPU/memory have no exported series;
    517 adds only bounded justified signals or records typed unmeasured axes with owner/re-entry,
    reconciles oldest-job age honestly, defines the four-class
    refusal/correctness/missing-data/SLO-regression mapping with absence-not-zero, and serializes
    `docs/10-deployment/deployment.md` with 522.
18. `R513-FRONTEND-BOUNDARY` — **`verified_no_change`**, owner `tech-lead`: at `4cec23eb` the only
    supported frontend signal is bounded `POST /api/v1/client-errors`; no
    web-vitals/`PerformanceObserver`/`performance.mark`; document the boundary honestly; additions
    covered by `R513-TELEMETRY-SCOPE`.
19. `R513-TEST-SHADOW` — **`verified_no_change`**, owner `tech-lead`: `test-shadow` stays advisory
    unchanged; the mandatory impact selector is a new pure callable in the 515 runner invoked by an
    always-reporting required 516 job.
20. `R513-WORKFLOW-REUSE` — **`reopen 516`**, owner `implementor`: no new workflow file; 516 adds
    always-reporting job(s) inside existing `ci.yml` preserving `pull_request` + `workflow_dispatch`,
    `contents: read`, six stable handles, no broad push, no path filter, consuming 515's event-neutral
    entry point; 522 extends existing `performance-qualification.yml` and its policy tests only under
    `R513-SCHEDULE-AUTHORITY`.

Additional supporting observations (subsumed by the dispositions above): Template Compliance negative
controls were not executed in this research session (Docker stack not running; 514's `tests_to_run` and
518's independent verification exercise them); the documentation serialization handoff for
`docs/10-deployment/deployment.md` between 517 and 522 is recorded in `R513-TELEMETRY-SEAMS`; and the
existing route→repository debt (`admin.py:30`, `auth.py:60`) plus `api/deps.py` DI composition root are
**accepted as bound** owned exceptions in the layer manifest with rationale/re-entry (new edges fail).

---

## 10. Scratch evidence note

Ephemeral pilots and fixtures written by the two researcher lanes live under `.ai/tmp/513-pilot/`
(`layer_census.py`, `dead_module_census.py`, `unused_symbols_census.py`, `importlinter*.ini`,
`deptry_fixture/`, `vulture_fixture/`, and captured tool outputs). `.ai/tmp/*` is gitignored and scratch
only; this report retains every durable fact so the selection stands without the scratch directory.

## Signature

- **Lane:** implementor (assembly and closure of two signed `researcher` lane reports; no new
  measurements taken in this assembly).
- **Date:** 2026-12-21.
- **Observed HEAD:** `4cec23ebb90c5c5fdc56d0c139781bc2cf05db84` (research observations); closure task
  lifecycle recorded at `41a150fa32a6034ccc082cfb31049ec65004a17e`.
- **Evidence observed:** `.ai/tmp/513-research-toolchain.md`, `.ai/tmp/513-research-gate-design.md` (signed
  researcher lane reports); `.ai/tmp/audit-513.md` .. `.ai/tmp/audit-522.md`;
  `.ai/tmp/batch-512/context.md`; `.ai/tasks/todo/513-select-minimal-assurance-tooling-and-gate-design.yaml`;
  `.ai/plans/112-continuous-architecture-performance-assurance.md`; `.ai/research/519-po-capacity-decision.md`,
  `.ai/research/521-actions-evidence.md`, `.ai/research/207-dependency-and-toolchain-compatibility.md`;
  `.github/workflows/ci.yml`, `dependency-maintenance.yml`, `performance-qualification.yml`;
  `pyproject.toml`, `frontend/package.json`, `frontend/eslint.config.js`, `frontend/tsconfig.app.json`;
  `Makefile.ps1`; `.ai/tools/qualification_runner.py`, `.ai/tools/load_profile.py`;
  `tests/dashboard_packages/qualification_first_stage_scenario.py`,
  `tests/dashboard_packages/fixtures/qualification-first-stage.reference.json`,
  `qualification-first-stage.manifest.yml`; `tests/test_api_layering.py`, `tests/test_no_pandas.py`,
  `tests/dashboard_packages/test_template_compliance.py`,
  `tests/dashboard_packages/test_resource_contracts.py`,
  `frontend/src/shared/__tests__/layering.test.ts`; `docs/06-backend/testing.md`,
  `docs/10-deployment/deployment.md`, `docs/05-health/health-api.md`,
  `docs/00-overview/development-process.md`; ephemeral pilots under `.ai/tmp/513-pilot/` (tool versions:
  vulture 2.16, import-linter 2.18, deptry 0.25.1, knip 6.57.0, jscpd 5.4.4; host probes: python 3.14.0,
  uv 0.11.28, `.venv` 3.13.14, pytest 9.1.0, node 24.15.0, npm 11.12.1, ruff 0.15.17, mypy 2.1.0,
  eslint 10.3.0); Product Owner decisions of 2026-12-21 obtained through the Tech Lead decision pack.
  No reachable test failure, service, Docker start/stop, install, workflow/lock/register edit or hosted
  Actions operation was performed for this deliverable.
