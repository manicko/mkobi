# 86 — Quality and verification execution plan

Execution plan for the two remediation plans in this folder:

- [08 code quality remediation](quality-verification/08-code-quality-remediation-plan.md)
- [09 test coverage remediation](quality-verification/09-test-coverage-remediation-plan.md)

Source of verified state: `.ai/tmp/08-code-quality-audit-context.md` and
`.ai/tmp/09-test-coverage-audit-context.md` (both verified on this baseline), plus the
post-audit integration order in `.ai/plans/postaudit/README.md`.

This document adds execution precision only. It never widens, narrows or reinterprets the
two remediation plans. Where an input plan already decides something, the decision is
restated here as a constraint.

## 0. Baseline and rules of engagement

| Item | Value on this baseline |
| --- | --- |
| Worktree | `C:\py_dev\mkobi\.worktrees\gentle-harbor` (branch `worktree/mkobi-gentle-harbor-c5d210b7`) |
| HEAD | `39d477a679beaac3f51a3e7c1f1e005919aa9615`, clean working tree |
| Source vs validated findings | identical (`git diff d7ff8516..HEAD -- src frontend pyproject.toml Makefile.ps1 .ai/tools .github docs` is empty) |
| Host toolchain | Python 3.13.14 (`.venv`), ruff 0.15.17, mypy 2.1.0, Node 24.15.0 / npm 11.12.1, uv 0.11.x, pwsh 7, git, Docker engine 29.9.2 |
| CI toolchain | Ubuntu runners, Python 3.12 (`UV_PYTHON=3.12`), three jobs, all `ubuntu-24.04` |
| Images | no `test-app` image built for this worktree yet; every Docker command below may need a first `docker compose -p mkobi-test -f docker/docker-compose.test.yml build test-app` |

Execution rules for every block:

1. One block = one conventional commit. A block is not done until every gate in its
   `verification` section has been run and recorded in §F.
2. Semantic anchors only: modules, classes, functions, methods, DTOs, config keys, check
   ids. No line numbers anywhere in a task description, a commit body or the log.
3. Behaviour edits precede the mechanical formatting sweep (B17 closed the first pass; B15 was
   completed after the feat/react sync, and the sync re-applied the formatter in 925e3981).
4. Contracts are regenerated inside the bump commit that changes the DTOs, never in a
   later "fix drift" commit. Order is fixed:
   edit Python DTOs → `.ai/tools/export_openapi.py` in the pinned `test-app` image
   (the host has no `libmagic`) → `npm --prefix frontend run generate` →
   `.venv\Scripts\python.exe .ai\tools\config_check.py --offline` +
   `npm --prefix frontend run check`.
5. Pure host unit runs need `JWT__SECRET_KEY` (≥ 32 chars); the repo `.env` supplies it.
6. Never "fix" a test to keep a wrong contract: production code and the published
   contract win (AGENTS.md rule 2). The only sanctioned test edit is the deliberate
   behaviour change named in the block.

### 0.1 Verified gate commands

| Gate | Host command | Container command | Docker |
| --- | --- | --- | --- |
| Ruff check | `.venv\Scripts\ruff.exe check src/ tests/ alembic/env.py alembic/versions/` | `.\Makefile.ps1 lint` | host no / container yes |
| Ruff format check | `.venv\Scripts\ruff.exe format --check src/ tests/ alembic/env.py alembic/versions/` | inside `.\Makefile.ps1 lint` after B17 | host no |
| Mypy | `.venv\Scripts\mypy.exe src/ alembic/env.py` | `.\Makefile.ps1 typecheck` | host no |
| Config/contract offline | `.venv\Scripts\python.exe .ai\tools\config_check.py --offline` | same (host Python is the wrapper) | no |
| TS contract drift | `npm --prefix frontend run check` | `.\Makefile.ps1 config-check --contracts` | contracts lane yes |
| OpenAPI export | none on host (no `libmagic`) | `docker compose -p mkobi-test -f docker/docker-compose.test.yml run --rm --no-deps -v "<repo>/.ai/context:/app/.ai/context" test-app python /app/.ai/tools/export_openapi.py` | yes |
| Frontend unit | `npm --prefix frontend run test` | `.\Makefile.ps1 fe-test` | no |
| Frontend lint/build | `npm --prefix frontend run lint` / `build` | `.\Makefile.ps1 fe-lint` / `fe-build` | no |
| Pure host pytest | `uv run --no-sync pytest -q --no-cov <files>` | — | no |
| DB/Redis pytest | — | `.\Makefile.ps1 test-select <files> -q` (needs `test-up`) | yes |
| Full suite | — | `.\Makefile.ps1 test` / `test-all` | yes |
| Aggregate gate | — | `.\Makefile.ps1 check` (needs the test stack) | yes |
| Migration drift | — | `.\Makefile.ps1 migration-check` | yes |

Classification rule, applied by every block below: a module belongs in the **container**
column when it imports `mkobi.main` / `mkobi.app` / the routes at module scope (the host has
no `libmagic`), or when it touches the database or Redis. Everything else is host-runnable.
A block that lists a module in the host column must be able to run it on a clean host with
only `JWT__SECRET_KEY` set; a block that cannot is a planning defect, not a flake.

---

## A. Preconditions and cross-plan dependency status

### A.1 Plan 05 typed worker-error classification (LANDED via feat/react)

The first pass found the worker classifier still falling back to a substring table. Plan 05
landed on feat/react and was integrated by the sync merge (98fa0129): the classifier is now
type-first, `_map_processing_error_to_code` reads the typed `ErrorCode`, and no substring
table remains.

Consequences recorded in this plan:

- B08 removed the worker's redundant `metric_agg` normalisation and passes the raw stored
  value to `AggregationService.aggregate_for_dashboard`, whose module-level
  `_resolve_metric_agg` is the single normalisation point and raises
  `AppException(code=ErrorCode.VALIDATION_ERROR)`. The sync merge had to reapply this because
  feat/react's DP-212 work reintroduced worker-side normalisation; 785e0788/8f85ed39 fixed it.
- QLT-009's acceptance clause is **CLOSED**: ee682b4e drives a real worker run and asserts the
  durable FAILED row carries `VALIDATION_ERROR` and the resolver detail, not the generic
  `PROCESSING_FAILED` fallback.
- No `avg` alias exists: `AggregationFunctionEnum` has `MEAN = "mean"`. "Verify old
  supported aliases" therefore means verifying stored enum values, including case/whitespace
  forms the resolver already accepts — not a code alias.

### A.2 Plan 07 final limiter surface (LANDED; B03 scope unchanged)

Plan 07 landed on feat/react (fixed-window admission with server-side expiry), so the
limiter contract the fake models is now the shipped one. B03 still asserts only the **double's**
TTL/deadline semantics; plan 07 owns the real-Redis fixed-window/reset assertions. The fake's
command surface stayed additive, and zero-argument construction still works. No B03 change
was required by the sync.

### A.3 Plan 10 PG18/PG19 parity and image/driver pins (LANDED; TST-003 CLOSED)

Plan 10 landed on feat/react (`ci-postgresql18-parity`, `docker/docker-compose.parity.yml`,
PG18/PG19 pinned digests, asyncpg 0.32.0 unchanged, docs).

- B06 delivered the database harness smoke and the documented covered entry point.
- TST-003's paired compatibility clause names both versions. Both halves are **CLOSED**: the
  parity lane reproduced PG18 180006 / 100 / 3 / alembic head 000000000008 and PG19 190000 /
  100 / head 000000000008 with a clean teardown. No pin or image change was made by this plan.

### A.4 Cross-plan file ownership

| Area | Owner | This plan's rule |
| --- | --- | --- |
| `src/mkobi/services/user_service.py` (locks, refusal codes, last-admin) | plan 12 | B14 deletes only the dead module-level `_validate_role`. No other edit to this file. Rebase and re-read the file before deleting; if plan 12 changed the module, delete only that symbol. |
| `frontend/src/shared/types/formSchemas.ts` (FE-009) | plan 13 | B09 edits only the dashboard name schemas and the shared code-point helper. `frontend/src/shared/types/api.types.ts` is **untouched** by this plan. |
| layout/config presentation (`LayoutCreate`, `LayoutUpdate`, `DashboardConfig`, chart presentation) | plan 16 | B10 adds `extra="forbid"` to the *write model only* and never touches nested `definition` / `config` maps. Plan 16 owns every presentation field. |
| typed worker errors / DP-212 | plan 05 | B08 landed before plan 05 consumed it; QLT-009 is now CLOSED (plan 05 landed + ee682b4e durable-row evidence; see A.1). |
| PG18 / image pins | plan 10 | B06 stops at documentation + smoke (A.3). |

One writer per contract field: if a listed neighbouring plan has landed on this branch,
rebase before editing, re-run the projection checks, and record the rebase in §F. Two
blocks never edit the same contract field in different commits.

### A.5 Baseline facts that change task shape

- `config_check.py` has **two** projections of `constraints.ts`: the Node generator
  (`frontend/scripts/generate-api-types.mjs`) writes it and the Python checker
  (`projected_values` + `parse_constraints_module`) re-derives and compares it. A new
  projected constant must be added to **both**, plus `tests/test_config.py`
  (`_CONFIG_CHECK_EXPECTED_EXPORTS` and the synthesized-module writer used by the
  container lane).
- `tests/test_config.py::TestConfigCheckLanes::test_offline_passes_with_only_the_catalog_generator_process`
  asserts the offline lane starts **exactly one** process. The QLT-006 guard must
  therefore be pure Python with no subprocess (this decides §D.1).
- `docs/06-backend/testing.md` is 1,979 lines (above the repo's 1,000-line hard split
  threshold) and is parsed by `tests/dashboard_packages/test_theiss_installed_release_check.py`
  (`DOCUMENTED_INVOCATION`, `_bootstrap_block` selects exactly one `bash` fence per form
  containing the release module and `docker run`).
- No release-notes artifact exists in this repository; API-visible behaviour changes are
  documented in the owning docs (B18).

---

## B. Block map

| Block | Findings | Scope (one line) | Depends on | Commit type |
| --- | --- | --- | --- | --- |
| B01 | TST-006 | Remove the redundant `AuthService.__init__` patch/cache/restore machinery from `tests/conftest.py` | — | `test` |
| B02 | TST-007 | Enum-backed role seeds in shared fixtures and rate-limit tests | B01 | `test` |
| B03 | TST-001 | Clock-and-deadline Redis fake with TTL sentinels and lifetime coverage | B02 | `test` |
| B04 | TST-004 | Owned per-run staging root: visible early log and graceful removal | B03 | `test` |
| B05 | TST-002 | One coverage authority for `test` and `test-all`; no shared-helper coverage | B03 | `fix` |
| B06 | TST-003 (partial) | Database harness smoke for the documented covered entry point | B05 | `test` |
| B07 | TST-008 (+ VAL-09-001 evidence) | Required Windows host-contract CI job that cannot pass green on skips | B06 | `ci` |
| B08 | QLT-009 (partial) | Route raw `metric_agg` through the aggregation service resolver | — | `refactor` |
| B09 | QLT-001 | One published dashboard name constraint across API, contracts and four client schemas | — | `feat` |
| B10 | EXT-015 / VAL-07-006 | Closed write envelopes reject undeclared keys with an RFC 9457 422 | B09 | `feat` |
| B11 | QLT-012 | Delete unused TypedDicts; derive published examples from live enums | B10 | `refactor` |
| B12 | QLT-006 | SPA route-declaration / backend fallback parity guard in the offline lane | B09 | `feat` |
| B13 | QLT-004 + QLT-010 | Atomic mypy suppression removal and stale-ignore cleanup | B12 | `fix` |
| B14 | QLT-005 + QLT-011 | One typed raising role validator; delete dead helpers and dead tests | B13 | `refactor` |
| B15 | QLT-008 | Extract typed CSV preparation from the worker transaction body (done after the feat/react sync) | B08, plans 05/06 | `refactor` |
| B16 | QLT-007 | Production frontend build inside the aggregate local check | B05 | `ci` |
| B17 | QLT-002 + QLT-003 | Mechanical import sort + formatter gate (last executable code block) | B16 | `style` |
| B18 | TST-005 + docs debt | Documentation refresh by a docs specialist | every executable block B01–B18 | `docs` |

Block status summary:

- **First pass:** B01–B14, B16, B17, B18.
- **Completed after the feat/react sync:** B15 (QLT-008), plus the QLT-009 and TST-003 gate
  closures. B15 was blocked in the first pass because plans 05/06 were absent; the sync
  merge 98fa0129 brought them in and the block then landed with the typed design (see the
  B15 brief, §D.5 and §F).

Ordering rationale: see §G. Final acceptance sweep: see §I.

---

## C. Per-block task briefs

Each brief follows `.ai/tasks/templates/task_template.yaml`. `files.targets` are semantic
units; `semantic_anchors` name the symbol a change attaches to. "Out of scope" is binding.

### B01 — Remove the redundant AuthService initializer patch machinery

```yaml
id: B01_tst006_auth_init_patch
title: Remove the redundant AuthService initializer patch from the test fixtures
priority: medium
status: pending
source_reference: .ai/plans/postaudit/quality-verification/09-test-coverage-remediation-plan.md
source_section: TST-006 — redundant AuthService initializer patch
depends_on: []
description: >
  The autouse Redis fixture caches AuthService.__init__ and reinstalls a pass-through
  wrapper on every test. AuthService.__init__ constructs no rate limiter, so the patch
  protects nothing. The fixture census (verified) finds the accessor, the cached original
  and the patch only in tests/conftest.py. Remove the machinery, keep the Redis injection.
goals:
  - delete the cached-original accessor and the pass-through patch
  - keep strict_redis behaviour after removing the "restore" step
  - keep the autouse and opt-in Redis fixtures injecting the same fake
files:
  - path: tests/conftest.py
    targets:
      - type: module_symbol
        name: _get_original_auth_init
      - type: module_symbol
        name: _original_auth_init
      - type: fixture
        name: _auto_mock_redis
      - type: fixture
        name: mock_redis
      - type: fixture
        name: strict_redis
    semantic_anchors:
      remove:
        - name: _get_original_auth_init
          reason: accessor exists only to hold the saved initializer
        - name: _original_auth_init
          reason: module-level cache of the saved initializer
      preserve:
        - name: _clear_redis_client_caches
          reason: Redis client cache reset is independent of the auth patch
changes:
  - action: delete_code
    description: >
      Remove the saved-initializer global and accessor, the pass-through wrapper installed
      by the autouse fixture, the second copy of that wrapper inside mock_redis, and the
      "restore the original" call in strict_redis. Every fixture keeps its Redis
      monkeypatch and its module docstring, rewritten to state what the fixture does and
      what it explicitly does not guarantee.
  - action: update_docstring
    description: >
      Rewrite the three fixture docstrings so they no longer claim an AuthService
      stand-in. Keep the existing warning that no fixture bypasses rate limiting.
out_of_scope:
  - adding or removing fixtures
  - changing what mock_redis or strict_redis injects
  - tests/conftest.py regions owned by TST-001/TST-004/TST-007 (B02-B04)
acceptance_criteria:
  - tests/conftest.py no longer contains the cached original, the accessor or any
    AuthService.__init__ monkeypatch
  - a repository-wide search for the removed symbols returns no match
  - the rollout suites below pass unchanged (no test relies on the patch)
  - no new fixture and no changed fixture contract
tests_to_run:
  container:
    - .\Makefile.ps1 test-select tests/test_client_errors.py -q
    - .\Makefile.ps1 test-select tests/test_rate_limiting.py tests/test_revocation_store_outage.py tests/test_client_errors.py -q
verification:
  - .\Makefile.ps1 lint
  - .\Makefile.ps1 test-select tests/test_auth.py tests/test_admin_user_management.py -q
```

Architectural constraints: fixture docstrings are the project's fixture contract (the
testing guide is their SSOT; B18 updates the rows). Do not touch `MockRedis` here — B03
rewrites it.

Commit: `test(conftest): remove redundant AuthService initializer patch`
Staging: `tests/conftest.py` only.

Evidence for §F: the pre/post grep for `_get_original_auth_init`, the rollout run summaries.

---

### B02 — Enum-backed role seeds in shared fixtures

```yaml
id: B02_tst007_role_seeds
title: Use the production UserRole vocabulary in shared fixture seeds
priority: low
status: pending
source_reference: .ai/plans/postaudit/quality-verification/09-test-coverage-remediation-plan.md
source_section: TST-007 — role literals in shared fixtures
depends_on: [B01]
description: >
  The shared test_user fixture seeds role="admin" and tests/test_rate_limiting.py seeds
  seven role="viewer" literals. The production column is a Postgres enum mapped through
  UserRole, so a string literal bypasses the vocabulary the code compares against.
goals:
  - replace the shared admin literal and the seven viewer literals with UserRole members
  - keep every seeded user's effective role identical
  - do not change test_user's admin default (three modules document it by name)
files:
  - path: tests/conftest.py
    targets:
      - type: fixture
        name: test_user
  - path: tests/test_rate_limiting.py
    targets:
      - type: module_import
        name: mkobi.models.enums.UserRole
      - type: helper
        name: "every viewer seed passed to the user repository create call"
changes:
  - action: refactor
    description: >
      Import UserRole and pass UserRole.ADMIN in test_user and UserRole.VIEWER at each
      viewer seed. Leave the client construction, headers and assertions untouched.
constraints:
  - one writer per field: this block does not touch utils.validators, auth_service or
    tests/test_validators.py (B14 owns those)
  - do not add a new shared non-admin client fixture; any normal-user assertion added
    later must create its own explicit non-admin user in-test
  - test_user stays admin (documented by tests/test_dashboards_filters_api.py,
    tests/test_dashboards_access_api.py, tests/test_refusal_code_normalisation.py)
out_of_scope:
  - production validation changes
  - new fixtures
acceptance_criteria:
  - no role string literal remains in the named seed sites
  - permission behaviour is byte-identical (same effective roles)
  - the four verification suites pass
tests_to_run:
  container:
    - .\Makefile.ps1 test-select tests/test_permissions.py -q
    - .\Makefile.ps1 test-select tests/test_rate_limiting.py tests/test_upload_api.py -q
verification:
  - .\Makefile.ps1 test-select tests/test_deps.py tests/test_permissions.py tests/test_dashboards_access_api.py -q
```

Commit: `test(fixtures): seed roles from the UserRole vocabulary`
Staging: `tests/conftest.py`, `tests/test_rate_limiting.py`.

---

### B03 — Clock-and-deadline Redis fake with lifetime coverage

```yaml
id: B03_tst001_redis_expiry
title: Model Redis TTL semantics in the shared fake and cover both lifetimes
priority: high
status: pending
source_reference: .ai/plans/postaudit/quality-verification/09-test-coverage-remediation-plan.md
source_section: TST-001 — expiry-blind Redis doubles
depends_on: [B02]
description: >
  The fake records TTLs and never expires anything, so no test can observe a deadline.
  Implement expiry from an injectable monotonic clock and absolute deadlines, honour the
  Redis TTL sentinels, prune on reads and mutations, model a normal set replacing the
  previous expiry, and land the lifetime checks in the same commit.
goals:
  - exercise the temporary-password deadline deterministically
  - prove both fake paths (single-key and pipeline) honour deadlines
  - keep the existing compatibility surface the suite depends on
files:
  - path: tests/conftest.py
    targets:
      - type: class
        name: MockRedis
      - type: class
        name: MockPipeline
      - type: fixture
        name: _auto_mock_redis
      - type: fixture
        name: async_client
    semantic_anchors:
      preserve:
        - name: "MockRedis() with no arguments"
          reason: more than fifteen construction sites
        - name: "_data"
          reason: tests write counters directly and read them back
        - name: "_ttls"
          reason: tests assert a recorded TTL duration on this mapping
  - path: tests/core/test_temp_password_store.py
    targets:
      - type: class
        name: MockRedis
      - type: class
        name: MockPipeline
      - type: test_class
        name: "the temporary password lifetime tests"
  - path: src/mkobi/core/temp_password_store.py
    targets:
      - type: method
        name: store
    semantic_anchors:
      read_only: true
      value: set key password ex=self._ttl
changes:
  - action: add_code
    description: >
      Give the fake an injectable clock (default time.monotonic) and a deadline map
      alongside the existing duration map. Store/expose:
        MockRedis(clock: Callable[[], float] | None = None)
        _deadlines: dict[str, float]        # absolute expiry instants
        _ttls: dict[str, float]             # configured duration, compatibility surface
      Semantics to implement exactly:
        set(key, value, ex=None)  -> clears any prior deadline; sets one when ex is given
        setex(key, ttl, value)    -> sets value and deadline
        expire(key, ttl)          -> sets deadline on an existing key only
        get/exists/ttl/incr       -> prune the key first when its deadline has passed
        delete                    -> removes value and deadline
        clear()                   -> resets _data, _ttls AND _deadlines (a reset must not
                                     leave a stale deadline that later prunes a re-seeded key)
        ttl                       -> -2 missing, -1 persistent, else remaining whole
                                     seconds (Redis rounded-down integer contract)
      A key written directly into _data by a test is persistent (no deadline).
      _ttls stays the recorded configured duration (the compatibility surface tests read);
      _deadlines is the expiry authority. Neither replaces the other.
  - action: refactor
    description: >
      Reuse the shared fake from the temp-password module (established pattern:
      `from tests.conftest import MockRedis` in five modules). If collection order makes
      that impossible, extract the fake to tests/support/redis_fake.py and re-export it
      from conftest; do not keep two divergent implementations.
  - action: add_tests
    description: >
      Add a fake-semantics module covering: available immediately before a deadline;
      absent at the deadline; persistent key returns -1; missing key returns -2; a normal
      set clears the prior TTL; expire on a missing key is a no-op; pipeline delete clears
      the deadline (the current pipeline variant does not); subclass override of setex
      keeps working. Add temp-password lifetime tests using the injected clock: readable
      before the configured deadline, absent after it, and single-use independent of
      expiry.
constraints:
  - this block asserts the double; it must not assert production limiter correctness
    (plan 07 owns that) and must not add a real-Redis fixed-window test
  - the pipeline keeps both conventions the suite uses: awaited incr/expire and
    queued get/delete executed by execute()
  - subclassing (_FaultingRevocationRedis) and monkeypatched get/exists/setex keep working
  - the fake's command surface stays additive so plan 07's final command can be added
out_of_scope:
  - mkobi.core.security limiter changes
  - tests/test_data_worker.py's separate worker fake
  - staging-root behaviour (B04)
acceptance_criteria:
  - a controlled clock proves availability before the deadline, absence at expiry, and
    single-use independent of expiry
  - both fake paths honour deadlines and the -1/-2 sentinels
  - every consumer suite below still passes without an assertion rewrite beyond the
    documented sentinel semantics
tests_to_run:
  host:
    - uv run --no-sync pytest -q --no-cov tests/core/test_temp_password_store.py tests/test_redis_fake_semantics.py
  container:
    - .\Makefile.ps1 test-select tests/api/test_temp_password_retrieval.py tests/test_rate_limiting.py tests/test_auth.py -q
verification:
  - .\Makefile.ps1 test-select tests/test_user_token_revocation_marker.py tests/test_revocation_store_outage.py tests/test_admin_user_management.py tests/test_redis_client_sharing.py -q
  - .\Makefile.ps1 test-select tests/dashboard_packages/test_theiss_v2_package_rollback.py tests/test_client_errors.py -q
  - .\Makefile.ps1 lint
```

Known compatibility reads that must keep working (verified in the coverage audit):
`tests/test_rate_limiting.py` calls `clear()` and also deletes `_data` and `_ttls` to simulate
a reset, then reads `_data` counters; `tests/test_user_token_revocation_marker.py` asserts a
recorded `_ttls` value and writes `_data` directly; `tests/test_admin_user_management.py`
subclasses the fake and overrides `setex`. `clear()` must therefore reset the deadline map as
well as `_data` and `_ttls`, or a reset leaves a stale deadline that prunes a re-seeded key and
the reset tests become time-dependent. If a test pinned the fabricated `ttl` default of 300,
replace it with the documented sentinel expectation and say so in the commit body.

Commit: `test(redis-fake): model TTL deadlines and cover both lifetimes`
Staging: `tests/conftest.py`, `tests/core/test_temp_password_store.py`,
`tests/test_redis_fake_semantics.py` (or `tests/support/redis_fake.py` if extracted).

---

### B04 — Owned per-run staging root: visible early log and graceful removal

```yaml
id: B04_tst004_staging_root
title: Log and remove this run's owned upload staging root
priority: medium
status: pending
source_reference: .ai/plans/postaudit/quality-verification/09-test-coverage-remediation-plan.md
source_section: TST-004 — per-run staging root never removed
depends_on: [B03]
description: >
  Every pytest process creates mkobi_test_uploads_<token><worker> under the system temp
  and never removes it. Announce the owned root through a visible channel at session
  start and remove exactly that root on graceful exit, after the sweep and without
  preventing the database drop.
goals:
  - make the owned root identifiable during a run
  - remove only this process's exact root on graceful exit
  - keep sibling, redirected and other worktree roots intact
  - keep the database teardown independent of staging removal
files:
  - path: tests/conftest.py
    targets:
      - type: function
        name: pytest_sessionstart
      - type: function
        name: pytest_sessionfinish
      - type: function
        name: _resolve_sweep_bases
      - type: function
        name: _sweep_is_confined
      - type: module_symbol
        name: TEST_RUN_ROOT
      - type: module_symbol
        name: _staging_directory_name
    semantic_anchors:
      preserve:
        - name: _drop_test_database_if_owned
          reason: database cleanup must be attempted even when removal fails
        - name: cleanup_stale_temp_files
          reason: existing sweep keeps its confinement
changes:
  - action: add_code
    description: >
      In pytest_sessionstart, emit the resolved owned root, the run token and the worker
      suffix through the terminal reporter when it is registered (the only channel that
      is visible on a passing run) and keep a logger.info line for the captured log. In
      pytest_sessionfinish, after the existing confinement check and sweep, remove this
      run's own tree with a logged, contained exception, then run the database drop as
      today.
  - action: add_code
    description: >
      Add a refusal guard, testable with monkeypatched roots: remove only when
      TEST_RUN_ROOT resolves to a direct child of the harness staging base and its name
      equals _staging_directory_name(RUN_TOKEN, WORKER_SUFFIX); refuse when the resolved
      path differs from the unresolved path (a link/redirection), when a path component
      escapes the base, or when the base is not the resolved system temp directory. Keep
      the base in a module-level symbol so tests can monkeypatch it next to
      TEST_RUN_ROOT.
  - action: add_tests
    description: >
      Extend the harness tests in tests/test_config.py with a staging-ownership class:
      normal completion removes the exact root; an ordinary failure still removes it and
      still drops the database; a sibling directory with a matching prefix survives; a
      redirected/linked root is refused; two concurrent roots are independent; a removal
      error is logged and does not suppress the database drop. Existing sweep-containment
      cases must pass unchanged.
constraints:
  - xdist controllers and workers each own a distinct root by worker suffix; never remove
    anything but the current process's root
  - a hard kill skips sessionfinish; the manual recovery path is documented in B18, not
    solved here
  - no generic stale-root reaping (no reliable liveness signal exists)
out_of_scope:
  - file_cleanup sweeper changes
  - sweeping older runs' directories
acceptance_criteria:
  - a graceful run leaves no directory of its own; a failing run leaves none either
  - sibling, redirected and concurrent roots are preserved or refused explicitly
  - the log line naming the exact root appears on a passing run
  - the database drop still happens when staging removal raises
tests_to_run:
  host:
    - uv run --no-sync pytest -q --no-cov tests/test_config.py -k staging
  container:
    - .\Makefile.ps1 test-select tests/test_config.py tests/test_file_cleanup.py -q
verification:
  - .\Makefile.ps1 test-select tests/test_starter.py -q
  - .\Makefile.ps1 lint
```

Commit: `test(harness): own and remove the per-run upload staging root`
Staging: `tests/conftest.py`, `tests/test_config.py`.

---

### B05 — One coverage authority for the full-suite entry points

```yaml
id: B05_tst002_coverage_authority
title: Make test and test-all measure the same source against the same threshold
priority: medium
status: pending
source_reference: .ai/plans/postaudit/quality-verification/09-test-coverage-remediation-plan.md
source_section: TST-002 — local full run measures nothing
depends_on: [B03]
description: >
  addopts carries --cov-fail-under=65 without any --cov, so a bare run measures nothing
  while the CLI option makes the configured fail_under inert. Remove the duplicate option,
  give Invoke-Test the same covered behaviour as Invoke-TestAll at the call site, and keep
  focused runs untouched.
goals:
  - one measurement site and one threshold ([tool.coverage.report] fail_under = 65)
  - both full-suite targets report the same source and enforce the same floor
  - focused and partial runs stay coverage-free unless explicitly asked
files:
  - path: pyproject.toml
    targets:
      - type: config_table
        name: tool.pytest.ini_options.addopts
      - type: config_table
        name: tool.coverage.report.fail_under
      - type: config_table
        name: tool.coverage.run.source
    semantic_anchors:
      remove:
        - value: "--cov-fail-under=65"
          reason: duplicate authority; the plugin ignores config while the CLI option exists
      preserve:
        - value: "--import-mode=importlib -ra -v --strict-markers -m 'not release'"
  - path: Makefile.ps1
    targets:
      - type: function
        name: Invoke-Test
      - type: function
        name: Invoke-TestAll
      - type: function
        name: Invoke-TestAppPytest
      - type: function
        name: Invoke-TestSelect
      - type: function
        name: Invoke-TestFast
      - type: help_section
        name: Show-Help
    semantic_anchors:
      preserve:
        - name: Invoke-TestAppPytest
          reason: shared by every runner; adding --cov here would silently cover focused runs
        - name: Invoke-TestSelect
          reason: "$Rest must keep verbatim argument forwarding"
        - name: Invoke-TestFast
          reason: "--no-cov is deliberate"
changes:
  - action: config_change
    description: >
      Remove --cov-fail-under=65 from [tool.pytest.ini_options] addopts. Leave
      [tool.coverage.run] source and [tool.coverage.report] fail_under as the single
      authority.
  - action: refactor
    description: >
      In Invoke-Test, add the same per-call coverage arguments Invoke-TestAll passes
      (--cov=src/mkobi, --cov-report=term-missing) at the Invoke-TestAppPytest call site.
      Add the missing service-start failure guard (`if ($LASTEXITCODE -ne 0) { return }`
      after the compose up) so a failed stack does not surface as a coverage failure.
      Invoke-TestAppPytest, Invoke-TestSelect and Invoke-TestFast are unchanged.
  - action: help_update
    description: >
      Update Show-Help: test and test-all both run the full suite with the coverage floor;
      test-fresh inherits it; test-select forwards arguments verbatim and stays uncovered
      unless the caller passes --cov; test-fast stays uncovered.
constraints:
  - coverage arguments are supplied at the call site, never inside the shared helper
  - test-fast keeps --no-cov; test-select keeps $Rest passthrough untouched
  - the opt-in for a selected coverage report must disable the floor, because a partial
    population cannot meet 65 percent (verified)
out_of_scope:
  - changing the threshold value
  - module-only instrumentation work (B06 documents it as diagnostic)
  - documentation text (B18)
acceptance_criteria:
  - a bare container `pytest` no longer carries a threshold option
  - both full-suite targets pass --cov=src/mkobi and enforce 65 from configuration
  - a partial run reports its population and a distinguishable threshold failure
  - a selected run with no --cov collects no coverage at all
  - a failed service start stops the target instead of reporting a coverage failure
tests_to_run:
  host:
    - uv run --no-sync pytest -q --no-cov tests/test_time_utils.py
  container:
    - .\Makefile.ps1 test-all
evidence_commands:
  - "expected-failure, not a gate: `uv run --no-sync pytest -q tests/test_time_utils.py --cov=src/mkobi --cov-report=term` exits 1 at the 65 percent floor because the population is one module. Record the exit code, the reported total and the threshold line as proof that the config-only authority is live and that a partial population cannot pass."
verification:
  - .\Makefile.ps1 test
  - .\Makefile.ps1 test-select tests/test_time_utils.py -q
  - .\Makefile.ps1 lint
```

Documented opt-in (B18 publishes it; verify it works in this block):
`.\Makefile.ps1 test-select tests/<module>.py --cov=src/mkobi --cov-report=term-missing --cov-fail-under=0`
— the explicit `0` disables the floor for a partial population and is not a gate. Any focused
`--cov` invocation without `--cov-fail-under=0` is expected to fail and is recorded as
evidence, never as a green gate.

Commit: `fix(test-gates): make test and test-all share one coverage authority`
Staging: `pyproject.toml`, `Makefile.ps1`.

---

### B06 — Database harness smoke for the documented covered entry point

```yaml
id: B06_tst003_harness_smoke
title: Add a harness smoke that proves the documented covered entry point
priority: low
status: pending
source_reference: .ai/plans/postaudit/quality-verification/09-test-coverage-remediation-plan.md
source_section: TST-003 — module-scoped coverage crash / undocumented limitation (mitigation)
depends_on: [B05]
description: >
  The supported covered entry point is test-all with --cov=src/mkobi. No small test proves
  that session setup, migration and one query work under it. Add that smoke and keep the
  module-only --cov=<module> mode documented as diagnostic only. Image and driver pins
  belong to plan 10.
goals:
  - prove the documented path terminates with an ordinary pytest summary
  - give operators a reproducible infrastructure check
  - record no PG18 or PG19 lane and no pin change here
files:
  - path: tests/test_harness_smoke.py
    targets:
      - type: test_module
        name: harness smoke
    semantic_anchors:
      uses:
        - name: setup_test_database
        - name: async_test_engine
        - name: async_db_session
changes:
  - action: add_code
    description: >
      Add one small module with a session-scoped dependency on setup_test_database and one
      query executed through the engine (a dialect-level select of a constant plus one
      migrated table read). Document in the module docstring that it is an infrastructure
      smoke for the documented covered mode, that it asserts nothing about production
      behaviour, and that it must produce a normal pytest summary under
      --cov=src/mkobi.
constraints:
  - no PG18 or PG19 lane, no image pin, no compose edit (plan 10 owns them)
  - no module-only --cov=<module> invocation in any gate
  - the module must not import mkobi.main or the file-processing path, so it stays
    runnable wherever the suite runs
out_of_scope:
  - crash mechanism investigation
  - driver or image pin changes
  - documentation text (B18)
acceptance_criteria:
  - the smoke passes inside the container full-suite path and prints a normal summary
  - the module performs session setup, uses the migrated schema, and runs one query
tests_to_run:
  evidence_commands:
    - "evidence, not a gate: `.\Makefile.ps1 test-select tests/test_harness_smoke.py -q --cov=src/mkobi --cov-report=term-missing --cov-fail-under=0`. The focused run needs the floor disabled because a single module cannot meet 65 percent; label its output 'focused smoke evidence'. It never replaces the gate."
  container:
    - .\Makefile.ps1 test-select tests/test_harness_smoke.py -q
verification:
  - .\Makefile.ps1 test-all
  - .\Makefile.ps1 lint
```

Commit: `test(harness): add a smoke for the documented covered entry point`
Staging: `tests/test_harness_smoke.py`.

---

### B07 — Required Windows host-contract CI job

```yaml
id: B07_tst008_host_lane
title: Run the four Makefile contract modules in a required Windows CI job
priority: high
status: pending
source_reference: .ai/plans/postaudit/quality-verification/09-test-coverage-remediation-plan.md
source_section: TST-008 — host Makefile contract modules never run in CI
depends_on: [B06]
description: >
  The four host contract modules require pwsh 7 and a real git checkout, and one of them
  writes a Windows .cmd uv recorder. Neither the test image (no pwsh, no .git) nor an
  ubuntu job can execute them honestly. Add a dedicated required windows-latest job that
  runs them through the locked uv environment and fails on skips.
goals:
  - execute 100 percent of the collected cases in a required job
  - fail the job when the toolchain or checkout context is missing
  - compute the expected count instead of hard-coding a forever total
  - keep the container suite as the backend product gate
files:
  - path: .github/workflows/ci.yml
    targets:
      - type: workflow
        name: ci
      - type: job
        name: "new job: ci-host-contracts"
    semantic_anchors:
      preserve:
        - name: ci-static-and-frontend
        - name: ci-backend-tests
        - name: ci-config
      pattern:
        - "unprivileged checkout with persist-credentials: false"
        - "actions pinned by commit SHA"
        - "setup-uv pinned to env.UV_VERSION with cache-dependency-glob: uv.lock"
        - "per-job timeout-minutes"
changes:
  - action: add_code
    description: >
      Add job ci-host-contracts: runs-on windows-latest, job-level
      `defaults.run.shell: pwsh`, timeout-minutes 25, permissions contents read.
      Steps, in order:
        1. checkout with persist-credentials: false and fetch-depth: 1
        2. setup-uv pinned, cache on uv.lock
        3. toolchain verification that fails early for Windows-specific prerequisites:
           pwsh major version >= 7, git present, uv version equals env.UV_VERSION
        4. copy .env.example to .env (the session-start JWT requirement and settings load
           need it, exactly as the other jobs do)
        5. pwsh -NoProfile -File ./Makefile.ps1 uv-sync
        6. compute the collected count:
           $collected = (uv run --no-sync pytest <four modules> --collect-only -q |
             Select-String -Pattern '\\d+ tests? collected' ) ... parse int; fail if 0
        7. run the four modules with -q --no-cov, capture the exit code, then assert
           passed == collected and the summary contains no 'skipped'; fail the step
           otherwise
        8. echo an evidence summary (counts + versions) for the log
      Modules, exactly these four:
        tests/test_makefile_dev_env_guard.py
        tests/test_makefile_test_shadow.py
        tests/test_makefile_worktree_isolation.py
        tests/test_makefile_worktree_provisioning.py
  - action: add_code
    description: >
      Document in a job comment why this is Windows-hosted (the .cmd uv recorder in
      tests/test_makefile_test_shadow.py, pwsh-only guards, git worktree semantics), that
      it is required, that it must not be allowed to pass on skips, and that the container
      suite remains the backend product gate.
constraints:
  - do not move the four modules into the linux jobs; they skip there (84 skips, exit 0)
  - do not reuse linux Docker steps in this job; Windows runners cannot run them
  - do not hard-code the count; the collect-only step is the source
  - assert on collected == executed > 0 and zero skips
  - the workflow file can only make the job exist; marking it required is a branch
    protection / ruleset change outside the repository
out_of_scope:
  - porting the recorder to POSIX (alternative rejected, see §D.2)
  - changing the container test-all gate
  - documentation text (B18)
acceptance_criteria:
  - the job runs on windows-latest and executes every collected case
  - a missing pwsh/git or a non-checkout tree fails the job before pytest
  - a deliberately failing contract assertion produces a failing job result
  - the backend product suite stays a distinct container check
  - per-module executed counts are recorded and match the collect-only split
tests_to_run:
  host:
    - uv run --no-sync pytest -q --no-cov tests/test_makefile_dev_env_guard.py tests/test_makefile_test_shadow.py tests/test_makefile_worktree_isolation.py tests/test_makefile_worktree_provisioning.py --collect-only -q
    - uv run --no-sync pytest -q --no-cov tests/test_makefile_dev_env_guard.py tests/test_makefile_test_shadow.py tests/test_makefile_worktree_isolation.py tests/test_makefile_worktree_provisioning.py
verification:
  - "workflow lint: read the new job against the existing three for permissions, pinning, timeout, concurrency and teardown conventions"
  - "negative proof recorded in the log: break one assertion in a scratch copy under .ai/tmp, run the job's command, observe a non-zero exit, delete the scratch copy"
```

Evidence for §F (also closes VAL-09-001's evidence request): the exact collect-only count,
the exact executed count, the **per-module executed split** (baseline 14 / 24 / 31 / 15 for
dev-env guard / test shadow / worktree isolation / worktree provisioning — record the
observed split, never assume it), the interpreter/uv/pwsh versions, the no-pwsh silent-skip
comparator (`PATH` without pwsh reproduces skips with exit 0 — which is precisely what the
lane now refuses), and the container comparator (the same four modules report skips inside
`test-app`).

External prerequisite (record in §F, not solvable in the workflow file): "required" is a
branch-protection or repository-ruleset setting. The commit makes the job exist and fail
honestly; making it block merges is an out-of-repository action the operator performs on the
ruleset, and the log records that it was done (or that it is pending) separately.

Commit: `ci(host-contracts): run the Makefile contract modules on a required Windows job`
Staging: `.github/workflows/ci.yml`.

---

### B08 — Route raw `metric_agg` through the aggregation service resolver

```yaml
id: B08_qlt009_metric_normalisation
title: Delete the worker's redundant metric_agg normalisation
priority: high
status: pending
source_reference: .ai/plans/postaudit/quality-verification/08-code-quality-remediation-plan.md
source_section: QLT-009 — worker metric_agg normalisation (delivered; typed acceptance closed after plan 05 landed)
depends_on: []
description: >
  _store_aggregates re-implements normalisation that AggregationService._resolve_metric_agg
  already owns, and its failure is a bare ValueError classified by message text. Pass the
  raw stored value to the service entry point, keep the unset/empty default, and verify
  the stored values that must keep working.
goals:
  - one normalisation point (the service resolver)
  - preserve the unset and empty-string default of sum
  - preserve every stored value the resolver already accepts
  - keep the failure typed by the service, not by worker text
files:
  - path: src/mkobi/workers/data_worker.py
    targets:
      - type: function
        name: _store_aggregates
    semantic_anchors:
      replace:
        - expression: "metric_agg = (processing_config_dict or {}).get('metric_agg') or 'sum'"
          with: "raw value is passed to aggregate_for_dashboard unchanged"
        - expression: "AggregationFunctionEnum(str(metric_agg).strip().lower())"
          with: "removed; the service resolver performs it"
  - path: src/mkobi/services/aggregation_service.py
    targets:
      - type: function
        name: _resolve_metric_agg
      - type: method
        name: AggregationService.aggregate_for_dashboard
    semantic_anchors:
      read_only: true
      reason: the resolver is the destination; it is not modified here
  - path: tests/test_data_worker.py
    targets:
      - type: test_class
        name: TestStoreAggregates
      - type: test_class
        name: TestStoreAggregatesCoercesPresentNoneMetricAgg
changes:
  - action: refactor
    description: >
      In _store_aggregates, keep the unset/empty/None coercion to "sum" (the producer
      emits a PRESENT None key) and pass that value to
      aggregate_for_dashboard without an isinstance check and without constructing the
      enum in the worker. Update the surrounding comment so it names the service resolver
      as the single normalisation point instead of describing a worker-level conversion.
  - action: update_tests
    description: >
      Keep the DP-002 producer-shape test and the DP-101 present-None default test, and
      make their intent explicit: the value handed to the service is the stored value and
      the fallback, not a worker-built enum. Where a test asserted the worker's
      whitespace/case normalisation, move that assertion to the service suite
      (tests/test_aggregation_service.py already covers the resolver) and note the move in
      the commit body.
  - action: add_tests
    description: >
      Add one test that an invalid stored metric aggregation surfaces as an AppException
      carrying VALIDATION_ERROR through the service entry point, and that the worker's
      code-first classifier reports validation_error for it. Do not assert plan 05's typed
      classifier.
constraints:
  - this is a focused commit; do not fold the extraction (B15) into it
  - do not add an "avg" alias; no alias exists and none is in scope
  - the unset/empty default stays "sum"
  - acceptance clause "typed classification defined by plan 05" is CLOSED after plan 05 landed; ee682b4e pins the durable row
out_of_scope:
  - plan 05 typed error mappings and DP-212
  - frame-preparation extraction (B15)
  - aggregation service behaviour changes
acceptance_criteria:
  - the worker no longer normalises metric_agg
  - the stored fallback is unchanged for absent, None and empty values
  - a stored enum value, a differently-cased value and a whitespace-padded value all
    still aggregate correctly
  - an invalid stored value produces a VALIDATION_ERROR-carrying AppException and is
    classified validation_error by the existing code-first path
tests_to_run:
  host:
    - uv run --no-sync pytest -q --no-cov tests/test_aggregation_service.py
  container:
    - .\Makefile.ps1 test-select tests/test_data_worker.py -q -k store_aggregates
verification:
  - .\Makefile.ps1 test-select tests/test_data_worker.py tests/test_aggregated_read_path.py -q
  - .\Makefile.ps1 typecheck
```

Commit: `refactor(worker): use the aggregation service resolver for metric_agg`
Staging: `src/mkobi/workers/data_worker.py`, `tests/test_data_worker.py`.

§F record: QLT-009 acceptance status = `CLOSED (plan 05 DP-209/DP-212 + ee682b4e durable-row evidence)` with the `validation_error` evidence attached.

---

### B09 — One published dashboard name constraint

```yaml
id: B09_qlt001_dashboard_name
title: Publish one dashboard name constraint and use it on every write path
priority: high
status: pending
source_reference: .ai/plans/postaudit/quality-verification/08-code-quality-remediation-plan.md
source_section: QLT-001 — dashboard name constraint
depends_on: []
description: >
  Three unrelated name rules exist today: a validator-only create rule that publishes
  nothing, an unbounded update field that passes an explicit null into a NOT NULL column,
  and a length-only package rule. Define one neutral annotation, apply it to the three
  write DTOs, project it into the client contract, and unify the four client schemas on
  code-point counting.
goals:
  - one published 3..100 Unicode code-point rule with text kept verbatim
  - explicit null refused at the boundary with a clean 422, omitted name keeps patch
    semantics
  - legacy stored names still receive unrelated edits
  - API and the four client schemas agree, including supplementary characters
files:
  - path: src/mkobi/models/dashboard_name.py
    targets:
      - type: new_module
        name: neutral name annotation
    semantic_anchors:
      must_not_live_in: src/mkobi/models/dashboard.py
      reason: dashboard.py already imports dashboard_package.py, so a shared annotation there would cycle
  - path: src/mkobi/models/dashboard.py
    targets:
      - type: class
        name: DashboardCreate
      - type: class
        name: DashboardUpdate
      - type: field_validator
        name: DashboardCreate.validate_name
    semantic_anchors:
      remove:
        - name: DashboardCreate.validate_name
          reason: validator-only rules publish nothing; the Field constraint replaces it
  - path: src/mkobi/models/dashboard_package.py
    targets:
      - type: class
        name: DashboardPackageApplyRequest
      - type: field
        name: DashboardPackageApplyRequest.name
  - path: frontend/scripts/generate-api-types.mjs
    targets:
      - type: const
        name: dashboard description allow-list (pattern to mirror)
      - type: function
        name: projectDashboardDescriptionMaxLength
      - type: function
        name: renderConstraints
  - path: .ai/tools/config_check.py
    targets:
      - type: function
        name: projected_values
      - type: const
        name: DASHBOARD_DESCRIPTION_SCHEMAS (allow-list mirror)
  - path: tests/test_config.py
    targets:
      - type: const
        name: _CONFIG_CHECK_EXPECTED_EXPORTS
      - type: function
        name: _write_generated_modules
  - path: frontend/src/shared/types/formSchemas.ts
    targets:
      - type: function
        name: countCodePoints
      - type: function
        name: boundedCodePoints
      - type: schema
        name: dashboardNameSchema (new strict shared name schema)
      - type: schema
        name: updateDashboardFormSchema (new lenient edit-form schema)
      - type: schema
        name: createDashboardSchema
      - type: schema
        name: updateDashboardSchema
  - path: frontend/src/features/admin/model/dashboardCreation.ts
    targets:
      - type: schema
        name: genericDashboardDraftSchema
      - type: schema
        name: packageDashboardDraftSchema
      - type: const
        name: PACKAGE_NAME_MIN_LENGTH
      - type: const
        name: PACKAGE_NAME_MAX_LENGTH
  - path: frontend/src/features/admin/ui/DashboardManagement.tsx
    targets:
      - type: component
        name: DashboardManagement
      - type: function
        name: handleEdit
      - type: function
        name: openEditDialog
      - type: hook
        name: "the edit-form useForm resolver (currently zodResolver(updateDashboardSchema))"
      - type: hook
        name: "the create-form useForm resolver (zodResolver(createDashboardSchema))"
    semantic_anchors:
      swap_resolver:
        from: zodResolver(updateDashboardSchema)
        to: zodResolver(updateDashboardFormSchema)
        where: the edit dialog only
      preserve:
        - name: handleCreate
          reason: create keeps the strict createDashboardSchema and its resolver
        - name: "the edit-form field set (name, description)"
          reason: the writer key pin must not change
changes:
  - action: add_code
    description: >
      New neutral module under src/mkobi/models exporting the numeric bounds and one
      Annotated string:
        DASHBOARD_NAME_MIN_LENGTH: int = 3
        DASHBOARD_NAME_MAX_LENGTH: int = 100
        DashboardName = Annotated[str, Field(min_length=..., max_length=...)]
      Field constraints are the only form that publishes JSON Schema, so no
      field_validator may re-implement the length rule.
  - action: refactor
    description: >
      DashboardCreate.name becomes DashboardName and loses validate_name (drop the now
      unused re import only if nothing else in the module uses it). DashboardUpdate.name
      becomes DashboardName | None = None plus a before-validator that rejects a provided
      None while leaving an omitted field untouched, so exclude_unset keeps patch
      semantics and the NOT NULL column is never written with null.
      DashboardPackageApplyRequest.name becomes DashboardName | None = None (replacing the
      inline Field bounds).
  - action: add_code
    description: >
      Extend the Node generator allow-list with DashboardCreate.name, DashboardUpdate.name
      and DashboardPackageApplyRequest.name, project a shared integer minLength and
      maxLength (reject divergence, resolve the nullable anyOf branch with the existing
      helper), and emit DASHBOARD_NAME_MIN_LENGTH and DASHBOARD_NAME_MAX_LENGTH next to
      the description constant.
  - action: add_code
    description: >
      Mirror the projection in .ai/tools/config_check.py::projected_values with the same
      allow-list and divergence rule, add both names to
      tests/test_config.py::_CONFIG_CHECK_EXPECTED_EXPORTS, and emit both constants in
      _write_generated_modules so the container lane's synthesized module matches.
  - action: refactor
    description: >
      In formSchemas.ts add two schemas:
        dashboardNameSchema — the STRICT name rule: 3..100 Unicode code points via
        countCodePoints + isWellFormedUnicode against the generated bounds (a range variant of
        boundedCodePoints; keep the existing max-only helper untouched for descriptions).
        updateDashboardFormSchema — the LENIENT edit-form schema: name optional, no 3..100
        bound at form level, still rejecting malformed Unicode (isWellFormedUnicode), with the
        same description rule.
      createDashboardSchema and updateDashboardSchema keep dashboardNameSchema, so both remain
      strict request projections: createDashboardSchema.name required 3..100,
      updateDashboardSchema.name optional 3..100. In dashboardCreation.ts replace both
      literal-bound schemas with dashboardNameSchema, drop the ASCII class, and keep
      PACKAGE_NAME_MIN_LENGTH / PACKAGE_NAME_MAX_LENGTH as aliases of the generated constants so
      existing imports keep working.
  - action: refactor
    description: >
      In DashboardManagement, swap the EDIT dialog's resolver from
      zodResolver(updateDashboardSchema) to zodResolver(updateDashboardFormSchema). Without that
      swap the tightened schema rejects a legacy stored name before the omit-unchanged logic can
      run, because the resolver validates the pre-filled form on submit. The edit path then:
      (i) validates the form with the lenient updateDashboardFormSchema; (ii) omits name when it
      equals the edited row's stored name (remember that name in state when opening the dialog);
      (iii) validates the request payload with the strict updateDashboardSchema; (iv) surfaces
      the first error otherwise. Create keeps zodResolver(createDashboardSchema) and its strict
      3..100 rule. Rationale in a code comment: the server contract applies to the request body,
      so the projection is what must satisfy 3..100, and form-level validation cannot express
      "unchanged is not submitted".
  - action: add_tests
    description: >
      Backend model tests in tests/test_pydantic_models.py: two, three, 100 and 101 code points;
      a supplementary character counted once; punctuation and non-ASCII accepted; explicit null
      on the update model refused; omitted name accepted. Route tests in
      tests/test_dashboards_api.py: create with a 101-code-point name is a 422, update with
      explicit null is a 422 naming the field, update of a 2-code-point legacy row with no name
      in the body succeeds, package apply keeps its optional-name behaviour. Frontend tests in
      frontend/src/shared/types/__tests__/formSchemas.test.ts: the shared matrix on the four
      schemas plus the lenient updateDashboardFormSchema accepting a legacy 2-code-point name
      while rejecting malformed Unicode. dashboardCreation.test.ts: replace the ASCII-only
      expectation with Unicode acceptance and code-point bounds.
      frontend/src/features/admin/__tests__/DashboardManagement.test.tsx: a legacy-name edit
      renders, validates and sends no name, while a changed invalid name is refused before the
      request.
constraints:
  - no database migration: the column is unchanged and no stored value is rewritten
  - do not put the annotation in models/dashboard.py (import direction)
  - generated modules and the OpenAPI artifact are never hand-edited
  - one writer per field: formSchemas dashboard-name schemas only; api.types.ts untouched
  - published shape versus boundary rule: the DashboardUpdate.name JSON Schema stays
    OPTIONAL and NULLABLE (an anyOf of the bounded string and null), because the field is
    optional for patch semantics; the boundary refuses an explicit null through the
    before-validator, so the wire contract is "optional but not null". Do not restructure
    the validator into a non-nullable shape to make the schema agree; B18 documents
    "optional but not null" on the dashboard API page.
  - two schemas, two jobs: dashboardNameSchema is the strict request rule, and
    updateDashboardFormSchema is the lenient edit-form rule used only by the edit dialog's
    resolver. Do not loosen the strict schema and do not let the lenient one reach a
    request body.
out_of_scope:
  - package manifest title rules
  - stored data cleanup of legacy names
  - description rules
  - documentation text (B18)
acceptance_criteria:
  - one positive/negative matrix (2, 3, 100, 101 code points, supplementary characters,
    punctuation, previously valid names) passes on the API and on the four client schemas
  - a legacy name reads unchanged; an unrelated patch succeeds without resubmitting it;
    explicit null is refused by the write route with a field-level 422
  - the edit dialog validates with the lenient schema, omits an unchanged name, and validates
    the request payload with the strict schema
  - the published contract shows the shared bounds on all three write schemas and keeps
    DashboardUpdate.name optional and nullable
  - package synchronization keeps its existing metadata and consent behaviour
contract_regeneration:
  order:
    - edit Python DTOs
    - export OpenAPI in the pinned test-app image
    - npm --prefix frontend run generate
    - .venv\Scripts\python.exe .ai\tools\config_check.py --offline
    - npm --prefix frontend run check
tests_to_run:
  host:
    - uv run --no-sync pytest -q --no-cov tests/test_pydantic_models.py
    - npm --prefix frontend run test -- --run src/shared/types/__tests__/formSchemas.test.ts src/features/admin/__tests__/dashboardCreation.test.ts src/features/admin/__tests__/DashboardManagement.test.tsx
  container:
    - .\Makefile.ps1 test-select tests/test_dashboards_api.py tests/test_config.py -q
verification:
  - .\Makefile.ps1 config-check --offline
  - npm --prefix frontend run check
  - .\Makefile.ps1 test-select tests/dashboard_packages/test_package_provisioning_api.py -q
```

Commit: `feat(dashboards): publish one dashboard name constraint`
Staging: the new neutral module, the three DTO modules, the generator, `config_check.py`,
`tests/test_config.py`, `.ai/context/openapi.json`,
`frontend/src/shared/api/generated/{api.ts,constraints.ts}`, `formSchemas.ts`,
`dashboardCreation.ts`, `DashboardManagement.tsx`, and these five test files:
`tests/test_pydantic_models.py`, `tests/test_dashboards_api.py`,
`frontend/src/shared/types/__tests__/formSchemas.test.ts`,
`frontend/src/features/admin/__tests__/dashboardCreation.test.ts`,
`frontend/src/features/admin/__tests__/DashboardManagement.test.tsx`. Nothing else.

Backend test ownership, stated explicitly (they do not exist today, so they are added, not
updated):

| File | Cases |
| --- | --- |
| `tests/test_pydantic_models.py` | model matrix: 2/3/100/101 code points, supplementary character counted once, punctuation and non-ASCII accepted, explicit null refused, omitted name accepted, package-apply optional name |
| `tests/test_dashboards_api.py` | route level: create 101-code-point name → 422; update explicit null → 422 naming the field; update a 2-code-point legacy row with no name → success; package apply unchanged |

Risk anchors for the reviewer: legacy names (A.5 and §E), explicit null vs NOT NULL,
supplementary-character counting, the edit-dialog resolver swap, and the "optional but not
null" publication rule.

---

### B10 — Closed write envelopes reject undeclared keys

```yaml
id: B10_ext015_write_envelopes
title: Apply extra=forbid to the closed write envelopes on the dashboard, layout and user families
priority: medium
status: pending
source_reference: .ai/plans/postaudit/quality-verification/08-code-quality-remediation-plan.md
source_section: EXT-015 / VAL-07-006 — write-envelope extra policy
depends_on: [B09]
description: >
  Five named top-level request envelopes silently ignore undeclared keys while four
  sibling envelopes already forbid them. Declare strictness on the write model only, keep
  nested extension maps and read shapes tolerant, and prove rejection with RFC 9457 422
  field naming.
goals:
  - a caller sending an undeclared envelope key gets a field-level 422
  - nested dashboard config, layout definition and read models stay tolerant
  - first-party producers send only declared keys
  - the published contract shows additionalProperties false on those bodies
files:
  - path: src/mkobi/models/dashboard.py
    targets:
      - type: class
        name: DashboardCreate
    semantic_anchors:
      pattern: "ConfigDict(from_attributes=True, extra='forbid', json_schema_extra=...)"
      preserve:
        - name: DashboardRead
        - name: DashboardConfig
        - name: DashboardWriteConfig
          reason: nested extension maps stay tolerant
  - path: src/mkobi/models/layout.py
    targets:
      - type: class
        name: LayoutCreate
      - type: class
        name: LayoutUpdate
    semantic_anchors:
      pattern:
        - "LayoutCreate ALREADY declares model_config with from_attributes and a sales_layout json_schema_extra: ADD extra='forbid' to that existing ConfigDict, do not replace it and do not rebuild it from LayoutBase.model_config (the example would be lost)"
        - "LayoutUpdate: add extra='forbid' to its existing ConfigDict"
      preserve:
        - name: LayoutCreate json_schema_extra (sales_layout example)
        - name: LayoutRead
        - name: LayoutBase
          reason: read model shares the base and must stay tolerant
  - path: src/mkobi/models/user.py
    targets:
      - type: class
        name: UserUpdateRequest
      - type: class
        name: UserUpdateActiveRequest
      - type: class
        name: UserCreateRequest
    semantic_anchors:
      preserve:
        - name: UserRead
        - name: UserUpdate
changes:
  - action: config_change
    description: >
      Add per-model extra="forbid" to DashboardCreate, LayoutCreate, LayoutUpdate,
      UserUpdateRequest and UserUpdateActiveRequest. Add it to each model's EXISTING
      ConfigDict (DashboardCreate and LayoutCreate already carry a json_schema_extra example;
      preserve it). Where a read model shares a base and the write model has no config of its
      own, use the GraphCreate composition pattern. Do not add a strict base class.
  - action: investigate
    description: >
      Enumerate the remaining closed top-level write envelopes on these three route
      families (at minimum UserCreateRequest and the deprecated PUT /users/{id} shape).
      Add strictness only where the envelope has no open extension map; record the
      decision for any envelope left tolerant in the commit body.
  - action: verify
    description: >
      Compare every first-party producer with its declared keys and fix any producer that
      sends an undeclared key before the model becomes strict: admin createDashboard
      (name, description, layout_id; the UI-only layout name is already resolved to an id
      before the POST), admin changeUserRole (role), and both user update routes.
  - action: add_tests
    description: >
      Extend tests/test_request_boundary_extra_forbid.py: for each new envelope, an
      HTTP-level negative case (one undeclared field -> 422 problem+json naming that
      field) and a positive case (every declared key still validates). Add an
      OpenAPI-level assertion that those request bodies declare
      additionalProperties: false. Add a round-trip test proving nested extension data
      (DashboardCreate.config filters/settings, LayoutCreate.definition) and a
      DashboardRead constructed from a stored row still validate.
constraints:
  - declare on the write model only; never on a shared base used by reads
  - nested and read shapes stay tolerant; per-model configuration avoids propagation
  - UserUpdateRequest is used by two routes; the strictness applies to both and must be
    stated in the commit body
  - one writer per field: layout/config presentation fields remain plan 16's
out_of_scope:
  - extension-contract exceptions (none identified)
  - release notes (no artifact exists; B18 documents the behaviour)
  - plan 12's user-service locks and refusal codes
acceptance_criteria:
  - each newly strict envelope accepts a valid payload and rejects the same payload plus
    one undeclared field as an RFC 9457 422 naming that field
  - stored dashboard and layout definitions round-trip and schema generation reports no
    drift
  - every documented accepted field is actually applied by the route
contract_regeneration:
  order: same five steps as B09
tests_to_run:
  container:
    - .\Makefile.ps1 test-select tests/test_request_boundary_extra_forbid.py -q
    - .\Makefile.ps1 test-select tests/test_request_boundary_extra_forbid.py tests/test_dashboards_api.py tests/test_layout_service.py -q
verification:
  - .\Makefile.ps1 test-select tests/test_users_api.py tests/test_admin_user_management.py tests/test_package_provisioning_api.py -q
  - .\Makefile.ps1 config-check --offline
  - npm --prefix frontend run check
```

Commit: `feat(api): reject undeclared keys on closed write envelopes`
Staging: the three DTO modules, `tests/test_request_boundary_extra_forbid.py`,
`.ai/context/openapi.json`, `frontend/src/shared/api/generated/api.ts`, and any producer
fix. Nothing else.

---

### B11 — Delete unused TypedDicts; derive published examples from live enums

```yaml
id: B11_qlt012_dead_declarations
title: Remove unused TypedDicts and replace drifted example literals with live enum members
priority: low
status: pending
source_reference: .ai/plans/postaudit/quality-verification/08-code-quality-remediation-plan.md
source_section: QLT-012 — unused TypedDicts and drifted examples
depends_on: [B10]
description: >
  Three TypedDicts have no reader outside their own module, and two published examples
  name values the live enums do not contain ("success" for status, "avg" for the
  aggregation function). Delete the declarations and derive the examples from enum
  members, then regenerate the contract.
goals:
  - no declaration exists only to describe an unused shape
  - published examples are values the API actually accepts
files:
  - path: src/mkobi/models/types.py
    targets:
      - type: class
        name: TransformationConfig
      - type: class
        name: AggregationConfig
      - type: class
        name: ProcessingConfigData
    semantic_anchors:
      preserve:
        - name: "every other TypedDict and model in the module"
      note: models/__init__.py re-exports the Pydantic AggregationConfig, not these
  - path: src/mkobi/models/processing_logs.py
    targets:
      - type: json_schema_extra
        name: "the example whose status is success"
  - path: src/mkobi/models/dashboard.py
    targets:
      - type: json_schema_extra
        name: "the example whose filter type is avg"
changes:
  - action: delete_code
    description: >
      Delete the three TypedDicts after a repository-wide search confirms the only
      occurrences are inside the declaring module.
  - action: refactor
    description: >
      Replace the drifted literals with members of ProcessingStatus and
      AggregationFunctionEnum (for example the completed member and the mean member),
      keeping the surrounding example shape identical. The examples are evaluated at class
      creation, so referencing the enum is deterministic.
constraints:
  - this is the only place example values change; do not touch other examples
  - the OpenAPI artifact and the TS modules are regenerated, never edited
out_of_scope:
  - any other TypedDict, model or example
acceptance_criteria:
  - the three declarations are gone and nothing references them
  - the published document contains no value outside the live enum vocabulary
  - existing enum-driven contract tests still pass
contract_regeneration:
  order: same five steps as B09
tests_to_run:
  container:
    - .\Makefile.ps1 test-select tests/test_openapi.py -q
    - .\Makefile.ps1 test-select tests/test_pydantic_models.py -q
verification:
  - .\Makefile.ps1 config-check --offline
  - npm --prefix frontend run check
  - .\Makefile.ps1 lint
```

`tests/test_openapi.py` imports the application (`mkobi.main`) and cannot run on this host
(no `libmagic`), so it is a container-only gate.

Commit: `refactor(models): drop unused TypedDicts and align published examples`
Staging: `src/mkobi/models/types.py`, `processing_logs.py`, `dashboard.py`,
`.ai/context/openapi.json`, generated `api.ts` if it changes.

---

### B12 — SPA route-declaration / backend fallback parity guard

```yaml
id: B12_qlt006_route_parity
title: Guard agreement between AppRoutes declarations and the server SPA fallback list
priority: medium
status: pending
source_reference: .ai/plans/postaudit/quality-verification/08-code-quality-remediation-plan.md
source_section: QLT-006 — SPA route/segment parity
depends_on: [B09]
description: >
  The SPA fallback set is a function-local literal and nothing compares it with the
  routes the frontend actually declares, so a deep link can silently start 404ing. Hoist
  the set to module scope and add an offline config-check guard that derives the first
  segments from AppRoutes with a pure-Python reader.
goals:
  - one inspectable fallback list, case-sensitive compared
  - a frontend-only route or a server-only segment fails the offline lane
  - no third hand-maintained list and no new process in the offline lane
files:
  - path: src/mkobi/app.py
    targets:
      - type: module_symbol
        name: SPA_TOP_LEVEL_SEGMENTS
      - type: function
        name: _setup_static_files
    semantic_anchors:
      move:
        - from: function-local literal inside the bundle-available branch
          to: module scope
      preserve:
        - name: "the api guard branch"
        - name: "first_segment membership test"
  - path: .ai/tools/config_check.py
    targets:
      - type: function
        name: run_offline
      - type: new_check
        name: offline.spa-route-segments
      - type: dataclass
        name: Check
    semantic_anchors:
      pattern:
        - "frozen Check(id, status, detail)"
        - "missing inputs are unavailable, never clean"
        - "no process is started (the offline lane's process inventory is asserted by tests)"
  - path: tests/test_config.py
    targets:
      - type: const
        name: _CONFIG_CHECK_FIXTURE_FILES
      - type: const
        name: _CONFIG_CHECK_FIXTURE_DIRECTORIES
      - type: function
        name: _build_offline_fixture
  - path: docker/docker-compose.test.yml
    targets:
      - type: service
        name: test-app
      - type: service_key
        name: volumes
    semantic_anchors:
      add_mount:
        - "read-only mount of ../frontend/src/app at /app/frontend/src/app"
        - "if the fixture builder or the reader needs more of the tree, mount ../frontend/src read-only instead"
      reason: >
        test-app does not mount frontend/, so _build_offline_fixture copying
        frontend/src/app/routes.tsx raises FileNotFoundError inside the container and breaks
        tests/test_config.py.
      preserve:
        - name: "every existing test-app volume and environment entry"
        - name: "the read-only convention used by the other .ai/docs mounts"
changes:
  - action: refactor
    description: >
      Hoist SPA_TOP_LEVEL_SEGMENTS to module scope in src/mkobi/app.py with a docstring
      stating it is the published fallback vocabulary and naming routes.tsx as its
      counterpart. _setup_static_files reads the module constant.
  - action: add_code
    description: >
      Add check id offline.spa-route-segments to run_offline. The check reads
      src/mkobi/app.py with ast and finds the module-level SPA_TOP_LEVEL_SEGMENTS binding,
      accepting BOTH ast.Assign and ast.AnnAssign forms (a plain `NAME = frozenset({...})`
      and an annotated `NAME: frozenset[str] = frozenset({...})` must both be read; a
      re-annotated or non-literal value fails). It evaluates the value with
      ast.literal_eval, requires a frozenset/set of strings, and fails when the binding is
      missing, non-literal or ambiguous. It then reads
      frontend/src/app/routes.tsx and extracts the first path segment of every literal
      path="..." attribute inside the AppRoutes component, skipping routes with no path
      attribute (element-only containers), the root "/" and the catch-all "*", and failing
      on any path={expression}, on any path attribute outside AppRoutes, and on any
      construct the reader cannot classify. Comparison is case-sensitive and set-exact,
      and the detail names every frontend-only and server-only segment.
  - action: config_change
    description: >
      Mount the frontend route source into the pinned test image, read-only, in
      docker/docker-compose.test.yml's test-app service: add a volume for
      ../frontend/src/app at /app/frontend/src/app. If the fixture builder or any existing
      test needs more of the tree (for example other frontend modules imported by
      tests/test_config.py), mount ../frontend/src read-only instead. Do not mount the whole
      repository and do not change any other test-app volume or environment entry. Without
      this mount the fixture builder's copy of frontend/src/app/routes.tsx raises
      FileNotFoundError in the container and tests/test_config.py fails there.
  - action: add_tests
    description: >
      Add src/mkobi/app.py and frontend/src/app/routes.tsx to _CONFIG_CHECK_FIXTURE_FILES
      and their parent directories (src/mkobi, frontend/src/app) to
      _CONFIG_CHECK_FIXTURE_DIRECTORIES so the fixture builder can create and copy them.
      Add lane tests against the fixture copy: the current tree passes; adding a
      frontend-only route fails; adding a server-only segment fails; replacing a literal
      path with an expression fails; an annotated module-level constant is still read; a
      non-literal constant fails; a missing routes file is unavailable, not clean.
      Keep asserting that the offline lane still starts exactly one process.
constraints:
  - pure Python, no Node, no subprocess: the offline lane runs in the test-app image
    (no Node) and its process inventory is asserted
  - the reader accepts ast.Assign and ast.AnnAssign; anything else is a finding
  - the test-app mount is read-only and minimal; do not mount the whole repository
  - do not add a third hand-maintained list
  - runtime fallback behaviour is already covered; do not duplicate it
out_of_scope:
  - runtime static-file behaviour and the existing bundle tests
  - nested route semantics beyond first segments
  - documentation text (B18)
acceptance_criteria:
  - the guard passes for the current six segments and fails if a frontend-only route or a
    server-only fallback segment is added
  - the guard reads an annotated module-level constant as well as a plain assignment
  - tests/test_config.py passes inside the container (the fixture builder can copy the route
    source)
  - the real server still returns the SPA shell for an established deep link and a real
    404 for an unknown path or asset (existing tests, unchanged)
tests_to_run:
  host:
    - .venv\Scripts\python.exe .ai\tools\config_check.py --offline
    - uv run --no-sync pytest -q --no-cov tests/test_config.py -k "offline or spa"
  container:
    - .\Makefile.ps1 test-select tests/test_config.py tests/test_static_bundle.py -q
    - .\Makefile.ps1 config-check --offline
verification:
  - .\Makefile.ps1 lint
  - .\Makefile.ps1 typecheck
```

Commit: `feat(config-check): guard SPA route and fallback segment parity`
Staging: `src/mkobi/app.py`, `.ai/tools/config_check.py`, `tests/test_config.py`,
`docker/docker-compose.test.yml`. Nothing else.

---

### B13 — Atomic mypy suppression removal and stale-ignore cleanup

```yaml
id: B13_qlt004_qlt010_mypy_gate
title: Remove both package-wide mypy suppressions in one typecheck commit
priority: high
status: pending
source_reference: .ai/plans/postaudit/quality-verification/08-code-quality-remediation-plan.md
source_section: QLT-004 (with QLT-010) — type suppressions and no-any-return
depends_on: [B12]
description: >
  Removing the db.models ignore alone turns typecheck red, because two relationship
  comments are only "unused" while the module is suppressed. Fix the four no-any-return
  return expressions, delete the two stale comments, then drop both overrides in the same
  commit.
goals:
  - both suppressed packages are inside the normal gate
  - no replacement broad ignore and no new ignore comment
  - one commit; the tree is red between the two halves and green at the end
files:
  - path: src/mkobi/db/models/filters.py
    targets:
      - type: method
        name: "__str__"
      - type: attribute
        name: dashboards (relationship)
    semantic_anchors:
      fix: "return self.name -> return str(self.name)"
      remove: "the type ignore comment on the relationship declaration"
  - path: src/mkobi/db/models/user.py
    targets:
      - type: method
        name: "__str__"
  - path: src/mkobi/db/models/layout.py
    targets:
      - type: method
        name: "__str__"
  - path: src/mkobi/db/models/dashboard.py
    targets:
      - type: method
        name: "__str__"
  - path: src/mkobi/db/models/processing_configs.py
    targets:
      - type: attribute
        name: dashboard (relationship)
    semantic_anchors:
      remove: "the type ignore comment on the relationship declaration"
  - path: pyproject.toml
    targets:
      - type: config_table
        name: "tool.mypy.overrides for mkobi.db.models.*"
      - type: config_table
        name: "tool.mypy.overrides for mkobi.interfaces.*"
changes:
  - action: fix_types
    description: >
      Wrap each __str__ return in str(...) at the returning expression. Do not change
      annotations, do not add casts, do not add ignore comments.
  - action: delete_code
    description: >
      Delete the two stale relationship ignore comments. Re-run mypy in the same pass: if
      a name-defined error appears, replace the string annotation with a quoted
      TYPE_CHECKING reference instead of restoring the ignore (the models' per-file
      ignores already permit forward references).
  - action: config_change
    description: >
      Remove the mkobi.db.models.* and mkobi.interfaces.* override tables. The
      interfaces package produces zero lifted diagnostics, so it is dropped without source
      changes.
constraints:
  - one commit; do not split the source fixes from the override removal
  - no new ignore, no cast, no Any in a signature, no tests/ type-check scope
  - do not touch run-guide text here; B18 owns it and §E tracks the debt
out_of_scope:
  - widening or narrowing the mypy scope
  - the ruff sections of pyproject.toml (B17)
  - documentation (B18)
acceptance_criteria:
  - mypy passes with no ignore_errors override for either package
  - the two relationship comments are gone and no name-defined error appears
  - deliberately breaking a return type in a previously suppressed module now fails the
    gate
tests_to_run:
  host:
    - .venv\Scripts\mypy.exe src/ alembic/env.py
  container:
    - .\Makefile.ps1 typecheck
verification:
  - .\Makefile.ps1 test-select tests/test_dashboards_api.py tests/test_layout_service.py -q
  - .\Makefile.ps1 lint
```

Commit: `fix(types): remove package-wide mypy suppressions`
Staging: the five model modules, `pyproject.toml`.

---

### B14 — One typed raising role validator; delete dead helpers

```yaml
id: B14_qlt005_qlt011_role_validator
title: Consolidate role validation into one raising function and delete dead validators
priority: medium
status: pending
source_reference: .ai/plans/postaudit/quality-verification/08-code-quality-remediation-plan.md
source_section: QLT-005 (with QLT-011) — role validation and unused validators
depends_on: [B13]
description: >
  Three role implementations exist: a boolean validator with no production caller, an
  instance method on AuthService, and a dead duplicate in the user service. Replace them
  with one module-level raising validator backed by UserRole, keep the consumed error
  shape, and delete the three unrelated unused helpers with their isolated tests.
goals:
  - one role vocabulary, one raising boundary, no service-to-service coupling
  - the route's 422 detail and the ValueError message shape are unchanged
  - three unused helpers and their dead-code tests are gone
files:
  - path: src/mkobi/utils/validators.py
    targets:
      - type: function
        name: validate_role
      - type: function
        name: validate_string
      - type: function
        name: validate_uuid
      - type: function
        name: raise_if_invalid
      - type: module_docstring
        name: validators
    semantic_anchors:
      add:
        - name: "one raising role validator returning the UserRole member"
      preserve:
        - name: EMAIL_REGEX
        - name: password_policy_schema_extra
        - name: validate_password_or_raise
  - path: src/mkobi/services/auth_service.py
    targets:
      - type: method
        name: AuthService._validate_role
      - type: method
        name: AuthService.register_user
    semantic_anchors:
      preserve:
        - name: "the ValueError raised on an invalid role"
        - name: "the error log carrying role and allowed roles"
  - path: src/mkobi/services/user_service.py
    targets:
      - type: module_symbol
        name: _validate_role
    semantic_anchors:
      ownership: plan 12 owns this file; delete only this dead symbol
  - path: tests/test_validators.py
    targets:
      - type: test_class
        name: TestValidateRole
      - type: test_class
        name: TestValidateUuid
      - type: test_class
        name: TestValidateString
      - type: test_class
        name: TestRaiseIfInvalid
      - type: test_class
        name: TestValidatePasswordOrRaise
changes:
  - action: add_code
    description: >
      Add a module-level raising validator in utils.validators that accepts a string or a
      UserRole, returns the UserRole member, and raises ValueError with the existing
      message shape ("Invalid role: '<value>'. Allowed values: <comma-joined enum values
      in declaration order>") while logging the same structured extras the service method
      logs today. It is the only role validator in production code.
  - action: refactor
    description: >
      auth_service.register_user calls the shared validator and its private method is
      deleted, together with any import that becomes unused. The route layer's
      ValueError-to-VALIDATION_ERROR mapping is unchanged.
  - action: delete_code
    description: >
      Delete user_service's dead module-level duplicate (after rebasing on plan 12), and
      delete validate_role, validate_uuid, validate_string and raise_if_invalid from
      utils.validators. Rewrite the module docstring so it describes only the surviving
      surface (email pattern, password policy metadata and validation, role validation).
  - action: update_tests
    description: >
      Replace the boolean role tests with raising tests (each member accepted, invalid
      string and empty string raise with the message shape, an enum member is returned
      unchanged). Delete the three dead-helper test classes. Keep the password tests
      untouched.
constraints:
  - no service-to-service import: the helper lives in utils and both callers import it
  - no new exception type; ValueError stays the boundary contract
  - UserRole already exists in models/enums and is already imported by validators
out_of_scope:
  - permission checks and role semantics
  - plan 12's user-service behaviour
  - routes' error envelopes
acceptance_criteria:
  - one role validator exists and both live call sites use it
  - invalid roles still produce the same HTTP detail and the same ValueError text
  - the deleted helpers have no reference anywhere
  - active auth and user integration tests pass with the same envelope and vocabulary
tests_to_run:
  container:
    - .\Makefile.ps1 test-select tests/test_validators.py -q
    - .\Makefile.ps1 test-select tests/test_auth_service.py tests/test_auth.py tests/test_users_api.py tests/test_route_error_detail_vocabulary.py -q
verification:
  - .\Makefile.ps1 test-select tests/test_admin_user_management.py tests/test_user_service.py -q
  - .\Makefile.ps1 lint
  - .\Makefile.ps1 typecheck
```

`tests/test_auth_service.py` imports the service layer and its settings path, so it is a
container gate here; `tests/test_validators.py` is genuinely import-safe and runs on the host.

Commit: `refactor(validation): one raising role validator and fewer dead helpers`
Staging: `src/mkobi/utils/validators.py`, `src/mkobi/services/auth_service.py`,
`src/mkobi/services/user_service.py`, `tests/test_validators.py`.

§F record: the plan-12 rebase outcome (file unchanged / already contains plan-12 work).

---

### B15 — Extract typed CSV preparation from the worker transaction body

```yaml
id: B15_qlt008_frame_preparation
title: Extract CSV load/normalise/validate/transform/aggregate preparation
priority: high
status: pending
depends_on: [B08]
depends_on_reason: >
  B08 removed the worker's metric_agg normalisation from the same module. The former
  blockers landed on feat/react (plan 05 typed worker errors, plan 06 artifact lifecycle,
  plus plan 10 for the TST-003 gate) and were merged into this branch by the sync merge
  98fa0129 (feat/react tip 6f0a6b78).
source_reference: .ai/plans/postaudit/quality-verification/08-code-quality-remediation-plan.md
source_section: QLT-008 — worker frame preparation
description: >
  The preparation half of the legacy processing flow sits inline in the transaction body.
  Extract it behind one typed result while every persistence, transition, filter-rebuild,
  legacy-delivery and unlink decision stays in orchestration, preserving transaction and
  commit order. Plan 05's typed failure codes must travel unchanged: preparation raises one
  typed CsvValidationFailure and orchestration persists its code/detail without re-wrapping
  or text classification.
goals:
  - one focused preparation unit with a typed result
  - identical frames, identical aggregates, identical payloads for a known CSV
  - no database access, no status write, no commit, no unlink inside preparation
  - no import cycle between the preparation module and data_worker
files:
  - path: src/mkobi/workers/csv_preparation.py
    targets:
      - type: new_module
        name: csv preparation
      - type: dataclass
        name: CsvPreparationResult
      - type: function
        name: prepare_csv_frame
      - type: function
        name: _validate_processing_config (moved here)
      - type: function
        name: _apply_post_aggregation_limit (moved here)
    semantic_anchors:
      result_fields:
        - frame
        - validation
        - validation_summary (None when there are no warnings)
      error_type:
        - "CsvValidationFailure(AppException) carrying code=VALIDATION_ERROR and detail=<the composed validation message>"
      loader_injection:
        - "prepare_csv_frame(..., *, loader: CSVLoader) receives the loader constructed in orchestration, preserving the get_config patch seam used by TestCeilingComesFromConfiguration and keeping CSVLoader used in data_worker"
      import_direction:
        - "csv_preparation imports the two helpers from its own module; data_worker imports csv_preparation, never the reverse (avoids the cycle)"
  - path: src/mkobi/workers/data_worker.py
    targets:
      - type: function
        name: _process_csv_file_async
      - type: function
        name: _run_with_transaction
      - type: function
        name: _validate_processing_config
      - type: function
        name: _apply_post_aggregation_limit
      - type: function
        name: _update_processing_log_status
    semantic_anchors:
      re_export:
        - "_validate_processing_config and _apply_post_aggregation_limit are imported from csv_preparation and re-exported from data_worker by name, so tests/test_data_worker.py's TestValidateProcessingConfig and every direct import keep working unchanged"
      stay_in_orchestration:
        - "the PROCESSING transition and both commits"
        - "_store_aggregates and the filter rebuild"
        - "terminal COMPLETED and the failure path's FAILED write"
        - "failure classification and _compose_completion_message"
        - "every unlink site and its ordering relative to the commit"
        - "the preview payload built from the prepared frame"
      not_edited_here:
        - "_store_aggregates is NOT edited by B15; B08 owns that function"
changes:
  - action: add_code
    description: >
      Add prepare_csv_frame(file_path, processing_config_dict, *, loader) returning the typed
      result. It owns, in this order: settings extraction (separator, encoding, column_types,
      decimal_separator, date_format, renames, required_columns, computed_fields),
      loader.load_csv through asyncio.to_thread with the configured max_file_size,
      decimal-separator replacement, declared column-type casting (absent-column failure and
      per-column cast failure, both typed per plan 05), renames, DataValidator construction
      and validate, computed fields, ProcessingConfig construction with the None-dropping
      coercion plus _validate_processing_config, apply_transformations (no sort_by),
      conditional calculate_aggregations, and the post-aggregation limit. A validation
      failure raises CsvValidationFailure(code=VALIDATION_ERROR, detail=<composed message>);
      it never writes status and returns no frame on failure.
  - action: move_symbols
    description: >
      Move _validate_processing_config and _apply_post_aggregation_limit into the new
      preparation module and import them back into data_worker by name (re-export with the
      package's noqa convention if needed). This keeps the direction one-way
      (data_worker -> csv_preparation) and preserves the existing test imports of
      data_worker._validate_processing_config. Do not duplicate either helper and do not
      import data_worker from csv_preparation.
  - action: refactor
    description: >
      In the transaction body, build the loader where it is built today and call the
      preparation unit at the same position, then continue with the payload build,
      _store_aggregates, the filter rebuild, the terminal status and the return value. Catch
      ONLY CsvValidationFailure, write the pre-existing FAILED row with message=exc.detail
      and error_code=VALIDATION_ERROR.value in the same session/arguments, then bare-raise
      the SAME exception so plan 05's typed code and detail survive. Every other exception
      passes through untouched. Do not reorder any write relative to the commit.
  - action: add_tests
    description: >
      Add focused tests for prepare_csv_frame: a known CSV produces the expected columns,
      dtypes, warnings and ordering; a validation failure raises CsvValidationFailure with
      code VALIDATION_ERROR and the composed detail and touches no session; column_types
      naming an absent column is a hard typed failure (plan 05 DP-208, not the old warning);
      present-None required_columns still loads; computed fields and the post-aggregation
      limit keep their position. Keep the existing end-to-end worker tests as the parity
      gate.
  - action: update_tests
    description: >
      tests/test_documented_processing_examples.py scans data_worker.py as a text blob for
      settings keys and config.<field> reads. After the move it must scan the worker pipeline
      (data_worker.py plus csv_preparation.py). This is the only deliberate test edit; its
      intent (documented settings are read) is preserved and named in the commit body.
constraints:
  - preparation is pure with respect to persistence: no session parameter, no commit, no
    status write, no unlink, no durable-message logging
  - preserve the accepted-artefact rule and every unlink edge exactly as documented in the
    worker docstring
  - plan 05 typed classification travels unchanged: never convert a typed failure to
    ValueError and never key a write on a code (the cast/config/loader arms share codes and
    never wrote pre-raise); catch only CsvValidationFailure
  - untyped pydantic.ValidationError from ProcessingConfig must stay untyped (its mapping is
    plan 05's)
  - preserve the get_config patch seam by constructing the loader in orchestration
  - plan 06 owns artifact lifecycle; the deletion sites must not move relative to the
    commit
  - legacy delivery claims, the claim-refusal early return, DP-212 append resolution and
    the accepted-artifact docstring stay in orchestration
  - import direction is one-way; re-export preserves the existing test imports
  - _store_aggregates is untouched (B08 owns it)
out_of_scope:
  - transaction semantics, retry policy, failure classification
  - metric_agg normalisation (B08)
  - artifact lifecycle changes
acceptance_criteria:
  - a known CSV yields identical frame shape, warnings, aggregates and response payload
    before and after extraction
  - existing worker and artifact tests cover success, rollback, terminal classifications
    and commit-before-delete without edits (except the documented examples scan)
  - an invalid processing config still yields the same typed AppException, the same
    validation_error row and the same detail through the orchestrator
  - preparation performs no database write and no unlink
  - no import cycle exists and data_worker still exposes both moved helper names
unblock_evidence:
  - plans 05, 06 and 10 landed on feat/react; sync merge 98fa0129 integrated 6f0a6b78
  - full suite green on the synced tree: 4565 passed, exit 0
tests_to_run:
  container:
    - .\Makefile.ps1 test-select tests/test_data_worker.py tests/test_file_cleanup.py tests/test_validation_warning_logging.py tests/test_processing_config_boundary.py -q
    - .\Makefile.ps1 test-select tests/test_e2e_upload.py tests/test_upload_api.py tests/test_data_transformations.py tests/test_aggregated_read_path.py -q
    - .\Makefile.ps1 test-select tests/test_processing_logs.py tests/test_legacy_delivery_claim.py tests/test_upload_error_classification.py tests/test_data_csv_loader.py tests/test_package_data_boundaries.py tests/test_documented_processing_examples.py -q
  baseline: 508 collected / 505 passed / 1 skipped across the 14 parity modules on the synced tree
verification:
  - .\Makefile.ps1 typecheck
  - .\Makefile.ps1 lint
  - .\Makefile.ps1 test-all
```

Evidence for §F: before/after aggregates and payload for one named CSV fixture (same
values), plus the unchanged test counts for `tests/test_data_worker.py`,
`tests/test_file_cleanup.py`, `tests/test_validation_warning_logging.py`,
`tests/test_e2e_upload.py`, `tests/test_upload_api.py` and
`tests/test_data_transformations.py`.

Status: **DONE** after the feat/react sync. Commits: b28190f1 (extraction),
f44766f7 (mechanical format), b90230fd (doc references + regenerated contracts). Parity:
14 modules 508/505/1; test-all 4575 passed, 86.64%, exit 0.

Commit: `refactor(worker): extract typed CSV preparation from the transaction body`
Staging: `src/mkobi/workers/csv_preparation.py`, `src/mkobi/workers/data_worker.py`,
`tests/test_csv_preparation.py`, `tests/test_documented_processing_examples.py`.

---

### B16 — Production frontend build inside the aggregate local check

```yaml
id: B16_qlt007_fe_build_in_check
title: Run the production frontend build as part of the aggregate local check
priority: medium
status: pending
source_reference: .ai/plans/postaudit/quality-verification/08-code-quality-remediation-plan.md
source_section: QLT-007 — production frontend build in the local aggregate check
depends_on: [B05]
description: >
  Invoke-FeBuild exists and CI runs it, but the aggregate local check does not, so a
  Vite/TypeScript production break is invisible locally. Add the gate and report its real
  failure in the accumulated list.
goals:
  - a frontend type or build failure fails the aggregate local check
  - the gate accumulates rather than short-circuiting
  - help text matches the gate list
files:
  - path: Makefile.ps1
    targets:
      - type: function
        name: Invoke-Check
      - type: function
        name: Invoke-FeBuild
      - type: help_section
        name: Show-Help
    semantic_anchors:
      preserve:
        - name: "the accumulator pattern ($failed) and the single verdict exit"
        - name: "the deliberate exclusion of Invoke-Test from the aggregate"
changes:
  - action: code_change
    description: >
      Call Invoke-FeBuild inside Invoke-Check next to the other frontend gates and add
      'fe-build' to the failure list and to the pass line. Update the two help blocks that
      describe check so the gate list is exact.
constraints:
  - no new Makefile target; the existing function is the gate
  - do not stop at the first failing gate
out_of_scope:
  - CI wiring (CI already runs fe-build)
  - documentation text (B18 removes the workaround note)
acceptance_criteria:
  - the aggregate check lists fe-build among its gates and fails when it fails
  - an intentionally broken frontend type makes the aggregate check fail
tests_to_run:
  host:
    - npm --prefix frontend run build
  container:
    - .\Makefile.ps1 check
verification:
  - "negative proof recorded in the log: introduce a temporary type error in a scratch file under frontend/src, run .\\Makefile.ps1 check, observe 'fe-build' in the failure list, delete the scratch file, re-run to green"
```

Commit: `ci(makefile): include the production frontend build in the aggregate check`
Staging: `Makefile.ps1`.

---

### B17 — Mechanical import sort + formatter gate (last executable code block)

```yaml
id: B17_qlt002_qlt003_format
title: Enable import sorting and the formatter, and wire the format check into lint
priority: medium
status: pending
source_reference: .ai/plans/postaudit/quality-verification/08-code-quality-remediation-plan.md
source_section: QLT-002 / QLT-003 — ruff import rule and formatter gate
depends_on: [B16]
description: >
  The import rule is selected and ignored, the formatter is configured and never invoked,
  and obsolete Black/isort configuration remains. Land one mechanical commit: sort imports,
  format, remove the obsolete tool configuration, and make the lint path check formatting.
goals:
  - both checks run in the normal gate and in CI through the existing lint target
  - one mechanical commit with no behaviour change
  - E501 stays an explicit formatter policy, not a silent exception
files:
  - path: pyproject.toml
    targets:
      - type: config_table
        name: tool.ruff.lint.ignore
      - type: config_table
        name: tool.ruff.format
      - type: config_table
        name: tool.black
      - type: config_table
        name: tool.isort
      - type: config_table
        name: tool.ruff.lint.isort
    semantic_anchors:
      remove:
        - value: "I001 from tool.ruff.lint.ignore"
        - value: "the isort-handles-imports comment"
        - value: "the Black-enforces-line-length comment"
        - value: "tool.black table"
        - value: "tool.isort table"
      preserve:
        - value: "E501 in ignore, with a comment naming the formatter policy for long literals and comments"
        - value: "preview = true and the existing quote/indent settings"
        - value: "tool.ruff.lint.isort known-first-party / combine-as-imports"
  - path: Makefile.ps1
    targets:
      - type: function
        name: Invoke-Lint
      - type: function
        name: Invoke-Format
      - type: help_section
        name: Show-Help
    semantic_anchors:
      preserve:
        - name: "the path set src/ tests/ alembic/env.py alembic/versions/"
        - name: "the one-Invoke-per-gate dispatch switch"
changes:
  - action: config_change
    description: >
      Remove I001 from the ignore list and delete the two obsolete comment lines; delete
      the Black and isort tables; add a comment stating that E501 remains ignored because
      the formatter cannot break long literals and comments.
  - action: mechanical_reformat
    description: >
      In this order, on the gate path set: (1) `ruff check --select I --fix` to sort
      imports, (2) `ruff format` to apply the formatter. Then run the full gate. If preview
      formatting changes output that the checker then rejects, settle it by re-running the
      two steps in the same order, never by relaxing a rule.
  - action: code_change
    description: >
      Invoke-Lint runs `ruff check` and then `ruff format --check` over the same path set
      and returns non-zero if either fails, without double-running the formatter. Invoke-
      Format runs `ruff check --fix` and then `ruff format`. Update both help entries so
      lint is described as check plus format check and format as fix plus format.
constraints:
  - one mechanical commit; it must land after every executable behaviour edit (this is the
    last executable code block before documentation)
  - B15 (QLT-008) landed after the feat/react sync as its own behaviour commits; the sync
    re-ran the format step (925e3981) rather than reopening this sweep
  - do not reformat `.ai/tools` (outside the gate path set) and do not add a new path
  - do not change line-length, quote style, indent style, magic trailing comma or preview
  - `tests/*` E731 and the db-models F821/E402 per-file ignores stay
out_of_scope:
  - E501 remediation
  - CI workflow edits (CI calls the lint target)
  - documentation text (B18)
acceptance_criteria:
  - the gate fails on a deliberately unformatted file and on an unsorted import fixture
  - the full gate passes after the mechanical change
  - no Black/isort configuration or comment remains and no package named black or isort
    appears in the lock
  - the changed file set contains only import/format churn plus the three intended files
tests_to_run:
  host:
    - .venv\Scripts\ruff.exe check src/ tests/ alembic/env.py alembic/versions/
    - .venv\Scripts\ruff.exe format --check src/ tests/ alembic/env.py alembic/versions/
  container:
    - .\Makefile.ps1 lint
verification:
  - .\Makefile.ps1 typecheck
  - .\Makefile.ps1 test-fast
  - .\Makefile.ps1 check
```

Commit: `style: enable import sorting and the ruff formatter in the lint gate`
Staging: `pyproject.toml`, `Makefile.ps1`, and the mechanical churn under `src/`, `tests/`,
`alembic/`. Commit body must state that the third-party file list is import/format only and
name the three intent files.

Risk anchors: `preview = true` at ruff 0.15.17; sort before format; low-conflict window.

---

### B18 — Documentation refresh (docs specialist, separate commit)

```yaml
id: B18_tst005_docs
title: Refresh the testing guide, the run guide and the API contract notes
priority: medium
status: pending
source_reference: .ai/plans/postaudit/quality-verification/09-test-coverage-remediation-plan.md
source_section: TST-005 — testing guide inventory (with the documentation debt from B05..B17)
depends_on: [B01, B02, B03, B04, B05, B06, B07, B08, B09, B10, B11, B12, B13, B14, B15, B16, B17]
depends_on_note: >
  B15 (QLT-008) is an executable dependency: it landed after the feat/react sync and its
  references/contracts were updated in b90230fd. The first-pass docs commit described the
  extraction as pending; that text is superseded by the post-sync follow-up.
description: >
  Every behaviour this plan changed is documented in two SSOT documents plus the dashboard
  API page. Update them in one docs commit written by a docs specialist, preserving the
  installed-release contract fences and not splitting the over-long documents.
goals:
  - the suite inventory is reproducible, not a stale headline total
  - each entry point's coverage behaviour is stated truthfully
  - the fixture descriptions match the new Redis fake, the removed auth patch and the
    staging-root ownership
  - operator recovery for an abrupt exit is documented
  - mypy scope, formatter and the strict write envelopes are documented where their owners
    live
files:
  - path: docs/06-backend/testing.md
    targets:
      - type: section
        name: suite inventory (headline count and module tree)
      - type: section
        name: fixture descriptions
      - type: section
        name: coverage behaviour and entry points
      - type: section
        name: host Makefile contract lane
    semantic_anchors:
      preserve:
        - name: "every bash fence that the installed-release check selects (module name + docker run)"
        - name: "frontmatter id/domain/tags/related"
      avoid:
        - "adding any new bash fence containing the release module and docker run"
        - "splitting or restructuring the document in this commit"
  - path: docs/99-reference/run-guide.md
    targets:
      - type: section
        name: Testing
      - type: section
        name: coverage floor
      - type: section
        name: mypy scope note
  - path: docs/02-dashboards/dashboards-api.md
    targets:
      - type: section
        name: Create Dashboard
      - type: section
        name: Update Dashboard
      - type: section
        name: Dashboard Package Catalog and Creation
changes:
  - action: docs_update
    description: >
      testing.md: replace the fixed module total with a dated snapshot plus a reproducible
      inventory command (the same command the readers can run); add the eight modules the
      inventory omits; describe the Windows host-contract job and state that it is required
      and refuses skips; rewrite the MockRedis / mock_redis / strict_redis rows for the new
      deadline semantics and remove every "AuthService.__init__ stand-in" phrase; add the
      staging-root ownership row and the manual recovery note (the root is logged at
      session start; a hard kill leaves it and requires scoped manual removal); describe
      each entry point's coverage behaviour (test and test-all share the floor; test-fast
      and test-select are uncovered unless asked; the documented opt-in disables the floor);
      document the harness smoke and state that module-only --cov=<module> is a diagnostic
      mode with an unverified native mechanism.
  - action: docs_update
    description: >
      run-guide.md: lint now runs ruff check plus ruff format --check and format runs fix
      plus format; the typecheck scope section no longer names the two removed overrides;
      the coverage-floor section states that both test and test-all enforce the configured
      floor from [tool.coverage.report] and that no duplicate CLI threshold exists.
  - action: docs_update
    description: >
      dashboards-api.md: document the published name rule (3..100 Unicode code points, text
      stored verbatim, an unchanged name may be omitted by an edit) and state the update
      contract explicitly as "optional but not null": the request field is optional for patch
      semantics and the server refuses an explicit null. Document that the closed write
      envelopes on the dashboard, layout and user families reject undeclared keys with an RFC
      9457 422 while nested extension data (config, definition, filters, settings) stays open.
      Keep it concise; the page is already above the soft split threshold and must not cross
      the hard limit.
constraints:
  - documentation only; no source, test, workflow or contract edit in this commit
  - preserve the installed-release bash fences exactly
  - do not split testing.md in this commit; record the pre-existing length violation as
    known doc debt in the commit body
  - English only, frontmatter preserved, relative links
out_of_scope:
  - restructuring either long document
  - release notes (no artifact exists)
acceptance_criteria:
  - the inventory command reproduces the stated counts and lists the previously omitted
    modules
  - each documented entry point's coverage behaviour matches what the gates actually do
  - the fixture table has no removed-machinery description and describes the fake's
    sentinels
  - the installed-release contract tests pass unchanged
  - the historical filter extension point's integration tests still pass (source 08
    acceptance criterion 4) — verified by the explicit gate below, not assumed
tests_to_run:
  container:
    - .\Makefile.ps1 test-select tests/dashboard_packages/test_theiss_installed_release_check.py -q
  host:
    - uv run --no-sync pytest -q --no-cov tests/test_config.py -k "offline"
verification:
  - .\Makefile.ps1 config-check --offline
  - .\Makefile.ps1 test-select tests/test_services_integration.py -q
  - "filter extension point: .\\Makefile.ps1 test-select tests/test_services_integration.py -q -k FilterServiceIntegration (or the equivalent named filter-service integration selection in that module); record the selected node ids and the pass count. This is the gate for 'the historical filter extension point's integration tests still pass'."
```

Commit: `docs(quality): refresh the testing guide, run guide and dashboard API notes`
Staging: the three documentation files only.

---

## D. Resolved technical choices and rationale

### D.1 QLT-006 extractor — pure-Python `path="..."` reader (not Node)

Decision: the `offline.spa-route-segments` check extracts the first segment of every
literal `path="..."` attribute inside `AppRoutes`, skipping element-only container routes,
the root `/` and the catch-all `*`, and fails on `path={expression}`, on path attributes
outside `AppRoutes`, and on any construct it cannot classify. The hoisted
`SPA_TOP_LEVEL_SEGMENTS` is read with `ast` + `ast.literal_eval`, not by importing
`mkobi.app`. Comparison is case-sensitive and set-exact.

Rationale:

1. The offline lane must run in the pinned `test-app` image, which has no Node, and in
   `tests/test_config.py` against a synthetic checkout. A Node/TSX parser would turn the
   lane into "unavailable" exactly where CI already runs it.
2. `tests/test_config.py::TestConfigCheckLanes::test_offline_passes_with_only_the_catalog_generator_process`
   pins the offline lane's process inventory to one generator. A Node step would break a
   real, meaningful contract test.
3. Importing `mkobi.app` inside the checker would drag the FastAPI application (and the
   libmagic-dependent import chain) into a tool whose contract is "reads tracked files".
   `ast` keeps the tool dependency-free.
4. Strict rejection keeps the guard honest: any construct the reader cannot classify is a
   finding, so the extractor cannot silently pass a route it failed to understand. A third
   hand-maintained list is explicitly excluded by the source plan.

Rejected alternative: a Node extractor with an explicit `unavailable` exit — correct in
theory but it weakens the lane precisely in the environment that runs it, and it breaks
the single-process assertion.

Fixture consequence: `src/mkobi/app.py` and `frontend/src/app/routes.tsx` join
`_CONFIG_CHECK_FIXTURE_FILES`, and `src/mkobi` plus `frontend/src/app` join
`_CONFIG_CHECK_FIXTURE_DIRECTORIES` (the builder copies files, it does not create parents).
Because the pinned `test-app` service does not mount `frontend/`, the same commit adds a
read-only mount of `../frontend/src/app` (or `../frontend/src` if the builder needs more) so
the fixture copy does not raise `FileNotFoundError` in the container. The constant reader
accepts both `ast.Assign` and `ast.AnnAssign` module-level bindings.

### D.2 TST-008 runner — dedicated required `windows-latest` job

Decision: a new job (`ci-host-contracts`) on `windows-latest`, job-level
`shell: pwsh`, unprivileged checkout (`persist-credentials: false`), locked uv environment
(`uv-sync` → `uv sync --frozen`), the same `.env` provisioning as the other jobs, an
explicit pwsh/git/uv prerequisite check, a computed collect-only count, and an assertion
that passed == collected > 0 with zero skips. Making it a *required* check is a branch
protection / repository-ruleset action outside the workflow file; the commit makes the job
exist and fail honestly, and the log records the ruleset action separately.

Rationale:

- `tests/test_makefile_test_shadow.py::_write_recorder` writes a `.cmd` `uv` recorder
  (`@echo off`, `%*`, `%COVERAGE_FILE%`, `exit /b`). On Linux a `.cmd` file is not
  executable, so eleven parametrised call sites would run the real uv and never write the
  invocation log: the job would fail, not pass. This is a construction defect of the module
  on POSIX, not a footnote.
- An `ubuntu-24.04` job cannot reuse the Linux Docker steps those jobs need, so "the
  existing locked-Python job" is not actually available as-is.
- Windows GitHub runners ship pwsh 7, git and uv; the modules set their own git identity
  and build scratch repos, so no runner configuration is needed.
- A skip-tolerant lane is the defect TST-008 describes: the four modules report skips with
  exit 0 when pwsh is absent. The count assertion is the only thing that makes the lane
  real.
- The container suite stays the backend product gate; this job is the host contract gate.

Known defects / risks of this choice (stated, not hidden):

- Windows runner minutes cost more than Linux minutes; the local run is ~157 s, so the job
  fits comfortably in a 25-minute timeout.
- Windows path length can affect git worktree creation. If `test_makefile_worktree_isolation`
  fails on the runner with a path-length error, the mitigation is a job-step
  `git config --system core.longpaths true` — recorded as a contingency, not applied
  speculatively.
- Portability alternative if the Windows job proves unworkable: port `_write_recorder` to a
  POSIX executable recorder and keep an Ubuntu job. That is a behavioural change to a test
  module owned by an earlier task, so it is the fallback, not the default.

### D.3 TST-002 coverage authority

Decision: remove `--cov-fail-under` from `[tool.pytest.ini_options].addopts`; keep
`[tool.coverage.run].source` and `[tool.coverage.report].fail_under` as the single
authority; give `Invoke-Test` the same per-call coverage arguments `Invoke-TestAll` already
passes; add the missing service-start guard to `Invoke-Test`; leave `Invoke-TestAppPytest`,
`Invoke-TestSelect` (verbatim `$Rest`) and `Invoke-TestFast` (`--no-cov`) untouched; publish
the selected-coverage opt-in with `--cov-fail-under=0`.

Rationale: the plugin only registers when `--cov` is present, and only then does it ignore
`fail_under` because the CLI option wins. Adding `--cov` inside the shared helper would
silently cover focused and selected runs and would make a partial population fail a floor
it cannot meet (verified: 25 % on a selected module). `test-fresh` inherits `Invoke-Test`
by design and is documented as such.

### D.4 QLT-001 dashboard name

Decisions:

1. One neutral module under `src/mkobi/models` (new `dashboard_name.py`) owning
   `DASHBOARD_NAME_MIN_LENGTH = 3`, `DASHBOARD_NAME_MAX_LENGTH = 100` and
   `DashboardName = Annotated[str, Field(min_length=..., max_length=...)]`. Not in
   `dashboard.py`: that module already imports `dashboard_package.py`, so a shared
   annotation there would create the cycle the plan warns about. `Field` is required
   because a `field_validator` publishes no JSON Schema.
2. `DashboardCreate.name: DashboardName`, and `validate_name` is deleted.
   `DashboardUpdate.name: DashboardName | None = None` plus a before-validator that rejects
   a *provided* `None`; because defaults are not validated, an omitted name keeps patch
   semantics, `exclude_unset` never emits it, and the NOT NULL `String(255)` column is never
   written with null. `DashboardPackageApplyRequest.name: DashboardName | None = None`.
3. Projection: extend the Node allow-list with the three schema/field pairs, reuse the
   existing `stringBranch` resolver (handles the nullable `anyOf`), reject divergence, and
   emit two integer constants. Mirror the projection in `config_check.projected_values`,
   add both names to `_CONFIG_CHECK_EXPECTED_EXPORTS`, and emit them in
   `_write_generated_modules` (otherwise the container fixture assertion fails).
4. Client schemas: TWO schemas with two jobs. `dashboardNameSchema` is the strict shared
   name rule using `countCodePoints` + `isWellFormedUnicode` against the generated bounds,
   used by `createDashboardSchema`, `updateDashboardSchema`, `genericDashboardDraftSchema`
   and `packageDashboardDraftSchema`. `updateDashboardFormSchema` is the **lenient** edit-form
   schema (name optional, no 3..100 bound at form level, still rejecting malformed Unicode)
   and is used only by the edit dialog's resolver. The ASCII character class is dropped,
   because the authoritative policy is 3..100 code points with text kept verbatim. Zod
   `.min/.max` count UTF-16 units and must not be used for this field.
5. Edit flow: the edit dialog currently binds `zodResolver(updateDashboardSchema)`; tightening
   that schema alone would reject a legacy stored name on submit, before the omit-unchanged
   logic runs. The dialog therefore swaps to `zodResolver(updateDashboardFormSchema)`, the
   handle builds a payload without `name` when it is unchanged, and the payload is validated
   with the strict `updateDashboardSchema`. This is the only shape that both enforces 3..100
   on a changed name and lets a legacy row receive an unrelated edit; form-level validation
   cannot express "unchanged is not submitted".
6. Publication rule: `DashboardUpdate.name` stays optional and nullable in JSON Schema
   (optional for patch semantics); the boundary refuses an explicit null. The documented
   contract is "optional but not null" and the validator is not restructured to make the
   schema non-nullable.
7. Backend tests do not exist today (only frontend tests pin the old ASCII split), so they
   are added, not updated: `tests/test_pydantic_models.py` (model matrix) and
   `tests/test_dashboards_api.py` (route-level explicit-null/omitted-name/legacy-row cases).

### D.5 QLT-008 extraction boundary (UNBLOCKED by the feat/react sync)

Status: unblocked. Plans 05 (typed worker errors), 06 (artifact lifecycle) and 10
(PG18/PG19 parity) landed on `feat/react` and were integrated by merge `98fa0129`
(feat/react tip `6f0a6b78`). The design below is the post-merge decision set.

Decision: a new focus module `src/mkobi/workers/csv_preparation.py` exports one typed
result (`frame`, `validation`, `validation_summary`) and one async preparation function that
performs settings extraction, loading (through an injected `CSVLoader` built in orchestration,
preserving the `get_config` patch seam), decimal-separator replacement, casting, renaming,
validation, computed fields, `ProcessingConfig` construction with the None-dropping
coercion, `_validate_processing_config`, transformations, aggregations and the
post-aggregation limit.

The preparation unit is persistence-free: no session, no commit, no status write, no unlink.
A validation failure raises `CsvValidationFailure(AppException)` with
`code=VALIDATION_ERROR` and `detail=<composed message>`; orchestration catches only that
type, writes the pre-existing FAILED row with the same detail and code, then bare-raises the
same exception. Plan 05's type-first classifier therefore sees the same code and detail;
no `ValueError` re-wrap and no text matching are used. Every other exception passes through
untouched (including an untyped `pydantic.ValidationError`, whose mapping belongs to plan 05).

Import direction: `_validate_processing_config` and `_apply_post_aggregation_limit` move into
the preparation module and are re-exported by name from `data_worker`, so
`tests/test_data_worker.py::TestValidateProcessingConfig` and any direct import keep working
and `data_worker -> csv_preparation` stays one-way (no cycle).

Everything else stays: both commits and the PROCESSING transition, `_store_aggregates` (which
B08 owns and B15 does not edit, including the DP-212 append measure resolution), the filter
rebuild, COMPLETED, failure handling, legacy-delivery claims and the claim-refusal early
return, unlink ordering and every deletion site, the accepted-artifact docstring, plus the
preview payload built from the prepared frame.

Behaviour parity is proven by 14 modules (508 collected / 505 passed / 1 skipped on the
synced tree): `test_data_worker`, `test_file_cleanup`, `test_validation_warning_logging`,
`test_processing_config_boundary`, `test_e2e_upload`, `test_upload_api`,
`test_data_transformations`, `test_aggregated_read_path`, `test_processing_logs`,
`test_legacy_delivery_claim`, `test_upload_error_classification`, `test_data_csv_loader`,
`test_package_data_boundaries`, `test_documented_processing_examples`. The last module scans
the worker pipeline text and is the single deliberate edit: it must include the new module so
the documented-settings intent survives the move.

### D.6 QLT-005 role validation

Decision: one module-level raising validator in `utils.validators`, backed by `UserRole`,
returning the member, raising `ValueError` with the existing message shape
(`Invalid role: '<value>'. Allowed values: <comma-joined enum values in declaration order>`)
and logging the same structured extras. `auth_service.register_user` calls it; the private
method is deleted. `user_service._validate_role` (dead duplicate) is deleted in the same
commit, and only that symbol is touched in that file. `validate_string`, `validate_uuid` and
`raise_if_invalid` are deleted with their isolated test classes; the module docstring is
rewritten to the surviving surface. The route's `VALIDATION_ERROR` detail
("Invalid user role update") is unchanged because it is the route's mapping of `ValueError`.

### D.7 EXT-015 write-envelope strictness

Decision: per-model `extra="forbid"` on `DashboardCreate`, `LayoutCreate`, `LayoutUpdate`,
`UserUpdateRequest`, `UserUpdateActiveRequest`, added to each model's **existing** config
(`DashboardCreate` and `LayoutCreate` already carry a `json_schema_extra` example, which must
survive; `LayoutCreate`'s config is extended in place rather than rebuilt from
`LayoutBase.model_config`). The `GraphCreate` composition pattern is used only where a write
model has no config of its own and shares a base with reads. `UserCreateRequest` is inspected
and made strict only if it is a closed envelope with no open extension map; the decision is
recorded in the commit body. First-party producers are verified before strictness lands.
Tests cover a positive payload per envelope, a one-undeclared-field 422 naming the field, an
`additionalProperties: false` assertion on the published body, and a nested-map round trip
(`config`, `definition`, filters/settings, a stored `DashboardRead`). Unknown-key rejection
is documented in the dashboard API page (B18) because no release-notes artifact exists.

---

## E. Risk register and mitigation

| # | Risk | Trigger | Mitigation | Block |
| --- | --- | --- | --- | --- |
| R1 | Legacy stored dashboard names break unrelated edits | a stored name shorter than 3 or longer than 100 code points | The edit flow omits an unchanged name and validates the request projection; route tests cover a legacy row; no data migration and stored values read unchanged. Stored rows were never inspected, so this is validated by test construction, not by data sampling. | B09 |
| R2 | Explicit `null` reaching a NOT NULL column | client or test sends `name: null` on update | Before-validator refuses a provided `None` with a field-level 422 before the service runs; a route test asserts the 422 and the field name. | B09 |
| R3 | Formatter and import fixer fight | running `ruff format` before sorting imports | Order is fixed: `ruff check --select I --fix`, then `ruff format`; `preview = true` at ruff 0.15.17 may change output, so the full gate is re-run in the same commit and rules are never relaxed to settle a diff. | B17 |
| R4 | mypy is red mid-commit | removing the db.models override before the fixes | One atomic commit: fix the four return expressions and delete the two stale comments in the same change as both override removals; `mkobi.interfaces.*` produces zero diagnostics, so it can be dropped safely. | B13 |
| R5 | Two blocks edit `tests/conftest.py` in overlapping regions | TST-006/007/001/004 | Strict sequence B01 → B02 → B03 → B04, each with its own commit and gate; no block edits a region owned by another (B01 the auth patch, B02 the role seeds, B03 `MockRedis`/`MockPipeline`, B04 the session hooks). | B01–B04 |
| R6 | Redis fake redesign breaks 15+ consumers | changed construction, private state or pipeline conventions | Zero-argument construction, `_data` direct-write-as-persistent, `_ttls` retained as the recorded duration, additive command surface, and the full consumer rollout set in the block's gates. | B03 |
| R7 | Windows CI cost / reliability | new required Windows job | 25-minute timeout; a local equivalence run is recorded first; the job fails fast on a missing pwsh/git; the POSIX-recorder port is documented as the fallback rather than the default. | B07 |
| R8 | Windows path length blocks git worktrees | `test_makefile_worktree_isolation` on the runner | Contingency: a job-step `git config --system core.longpaths true`; applied only if the runner actually fails. | B07 |
| R9 | Docker image build needed for contract regeneration | DTO changes in B09/B10/B11 | Build `test-app` once per session, run the documented export command, then the host generate/check steps; all three bumps record the same sequence. | B09–B11 |
| R10 | `data_worker` extraction changes behaviour | 269-line body reshaped | **Resolved after the feat/react sync**: B15 landed with a persistence-free preparation unit, typed `CsvValidationFailure` preservation, one-way import via re-export, and 14 parity modules; test-all 4575 passed. | B15 (done) |
| R11 | QLT-009 acceptance cannot be met | plan 05 absent | **Closed**: plan 05 landed and the durable-row test (ee682b4e) proves VALIDATION_ERROR plus the resolver detail through a real worker run. | B08 + ee682b4e |
| R12 | TST-003 PG18/PG19 acceptance cannot be met | plan 10 absent | **Closed**: plan 10 landed the `ci-postgresql18-parity` lane, parity compose, and pins; the paired run reproduced PG18 180006 / PG19 190000 at the same alembic head with a clean teardown. | B06 + plan 10 |
| R13 | Testing guide exceeds the 1,000-line hard split and is parsed by installed-release tests | B18 edits it | Update in place, add no `bash` fence containing the release module and `docker run`, record the pre-existing length violation as doc debt, and run the installed-release contract module as a gate. | B18 |
| R14 | Contract drift after a DTO bump | forgetting one of the two projections | The regeneration order is mandatory and includes both `config-check --offline` (which compares the Python projection) and `npm --prefix frontend run check`; the container fixture assertion also guards the expected export set. | B09–B11 |
| R15 | Cross-plan edit collision | plans 12/13/16 land in the same files | Rebase before editing, touch only the symbols named in the brief, re-run projections and record the rebase. | B09, B10, B14 |
| R16 | Offline lane becomes "unavailable" in the test-app image | a Node or subprocess dependency sneaks into the parity guard | Pure-Python `ast` reader only; the single-process assertion stays in the test suite. | B12 |
| R17 | Host/interpreter divergence in evidence | host Python 3.13.14 vs CI 3.12 | Every evidence entry records the interpreter and tool versions; container runs are the acceptance authority for suite-wide claims. | all |
| R18 | Container fixture cannot copy the route source | `test-app` does not mount `frontend/`, so `_build_offline_fixture` raises `FileNotFoundError` | B12 adds a read-only mount of `../frontend/src/app` (or `../frontend/src`) to the `test-app` service and keeps `tests/test_config.py` as a container gate. | B12 |
| R19 | A forgot-to-tighten form resolver blocks legacy edits | edit dialog still bound to `updateDashboardSchema` | B09 names the swap to `updateDashboardSchema` → `updateDashboardFormSchema` explicitly, and a UI test asserts a legacy-name edit sends no name. | B09 |

---

## F. Execution log scaffold

Append one row per block. `commit` is the short hash; `evidence` is a one-line pointer to
the recorded command outputs in the block's notes.

| Block | Findings | Status | Commit | Evidence | Notes |
| --- | --- | --- | --- | --- | --- |
| B01 | TST-006 | done | 15e5bdf9 | 30 + 52 container tests passed; lint green; pre/post grep clean | only tests/conftest.py |
| B02 | TST-007 | done | 7dd56ade | 54 + 62 container tests passed; 8 seed sites; lint green | conftest + rate limiting |
| B03 | TST-001 | done | f440c15f | host 30 passed; container 50+53+25 passed; fake semantics 15 tests | shared fake, no production change |
| B04 | TST-004 | done | 3650a39f | 375 + 62 container tests; 18 staging tests; own root removed, siblings survive | guard + visible log |
| B05 | TST-002 | done | 63208e1f | test-all 3869 passed 85.55%; test 3869 passed 85.56%; partial floor 24.78% fails; opt-in passes | single config authority |
| B06 | TST-003 (partial) | done | d0a22677 | focused smoke passed; test-all collected+passed smoke; floor 85.55% | pre-existing batch-recovery flake; PG18/PG19 CLOSED by plan 10 + parity run |
| B07 | TST-008 (+ VAL-09-001 evidence) | done | 5fe16e11 | Windows job; local 84/84 executed 0 skipped; YAML parsed; negative proof exit 1 | per-module split 14/24/31/15; ruleset action pending (external) |
| B08 | QLT-009 (partial) | done | 92000fb1, ee682b4e | 40 + 8 + 109 tests; invalid agg → VALIDATION_ERROR + validation_error; durable-row proof | typed classification CLOSED by plan 05 landing + ee682b4e |
| B09 | QLT-001 | done | c754cdb3 | 50 model; 102 frontend; 379+23 container; projections agree; offline+check clean | shared annotation; explicit null refused; lenient edit form |
| B10 | EXT-015 / VAL-07-006 | done | 810e3e67 | 79+55 tests; 422 field naming; additionalProperties asserted; contracts clean | 6 envelopes strict incl UserCreateRequest; producers clean |
| B11 | QLT-012 | done | 6e100d62 | 71 tests; enum-derived examples; offline+check clean; no avg/success status | 3 TypedDicts removed |
| B12 | QLT-006 | done | 175a450d | 19 host + 377 container; 4 negative proofs; offline clean 8 checks | pure-Python guard; includes the `test-app` frontend mount |
| B13 | QLT-004 + QLT-010 | done | bc9e5cba | mypy clean 152 files host+container; negative proof exit 1; 46 tests | both overrides removed; TYPE_CHECKING refs |
| B14 | QLT-005 + QLT-011 | done | 63ecd107 | 24 host + 97 + 34 container; lint/typecheck green; no dead refs | validate_user_role; plan-12 rebase: file had no plan-12 work |
| B15 | QLT-008 | done | b28190f1, f44766f7, b90230fd | 14 parity modules 508/505/1; test-all 4575 passed 86.64%; typed codes unchanged; 9 preparation tests | executed after the feat/react sync; docs refs + contracts regenerated |
| B16 | QLT-007 | done | 6a9c0ffd | check pass lists fe-build; negative proof fails check; 1976 fe tests | aggregate gate includes production build |
| B17 | QLT-002 + QLT-003 | done | 21d18cb6 | 303 files (124 src / 172 tests / 5 alembic + 2 intent); final gate green; AST+string parity | import/format only; negative proofs for I001 and format |
| B18 | TST-005 + doc debt | done | 1f21f06c | inventory 160 (103/55/1/1); 280 installed-release + 5 filter tests; docs updated | testing.md length pre-existing debt; follow-up fixes F1–F4 below |

Follow-up fixes found during final validation (each a scoped commit):

| Follow-up | Finding | Commit | Evidence |
| --- | --- | --- | --- |
| F1 | B17 formatter wrapped `SPA_TOP_LEVEL_SEGMENTS`; two route-parity fixtures matched the old one-line spelling | f4e8c2f7 | route_parity 7 passed; offline 18 passed; container `test_config.py` green |
| F2 | B16 added `Invoke-FeBuild`; the aggregate-composition contract still pinned five gates | 3237f103 | exact six-gate assertion; host 357 passed, container 358 passed |
| F3 | B18 left the obsolete "run npm build separately" workaround in the testing guide | 7bb4ddd3 | check now documents lint, typecheck, fe-lint, fe-test, fe-build, migration-check; installed-release 280 passed |
| F4 | B17 formatter wrapped the oracle's vocabulary imports; a source-text assertion failed (final-validation BLK-1) | 0f85e797 | structural ast exact-set assertion; oracle 34 passed; full `test-all` 3891 passed, 85.52%, exit 0 |

Post-sync integration and unblocked work (feat/react tip `6f0a6b78`; plans 05/06/10):

| Work | Commit(s) | Evidence |
| --- | --- | --- |
| Sync merge of feat/react | 98fa0129 (merge), 925e3981 (formatter reapply), 785e0788, 8f85ed39 (merge repairs) | 58 conflicting files resolved; 10 dropped imports repaired; typed worker mapping, raw metric_agg, role validator, SPA guard, strict envelopes, coverage/format gates verified; full suite 4565 passed at 8f85ed39 |
| B15 extraction on the typed worker | b28190f1, f44766f7 | preparation persistence-free; CsvValidationFailure(VALIDATION_ERROR/detail) only-arm catch + bare raise; loader injection; helpers re-exported; unlink/legacy/DP-212 untouched; parity 508/505/1; test-all 4575 passed 86.64% |
| QLT-009 durable classification | ee682b4e | real worker run; durable row FAILED, error_code VALIDATION_ERROR ≠ PROCESSING_FAILED, resolver detail; negative proof on the old fallback returns PROCESSING_FAILED |
| B15 doc references + regenerated contracts | b90230fd | `csv_preparation.py::prepare_csv_frame` referenced from models/types.py and transformations.py; OpenAPI/TS regenerated |
| TST-003 closure evidence | feat/react 1639b4f9 (plan 10) | `ci-postgresql18-parity` + `docker-compose.parity.yml`; PG18 180006/100/3/head 000000000008; PG19 190000/100/head 000000000008; asyncpg 0.32.0; clean teardown |

Final validation evidence (`§I`, validator verdict **PASS-WITH-NOTES**):

```
command: .\Makefile.ps1 test-all
observed: 3891 passed, 105 skipped, 1 deselected, 85.52% vs fail_under 65, exit 0 (24:28)
note: attempt 1 reproduced the pre-existing load-sensitive test_batch_recovery timeout flake;
      the module passes 24/24 in isolation; attempts 2 and 3 were fully green.
command: .\Makefile.ps1 check
observed: check passed: lint, typecheck, fe-lint, fe-test, fe-build, migration-check; exit 0
command: config-check --offline / --contracts
observed: clean (8 offline checks incl. spa-route-segments; contracts current); exit 0
command: test-select tests/test_services_integration.py -k FilterServiceIntegration
observed: 5 passed (source 08 acceptance criterion 4); exit 0
command: host sets + npm --prefix frontend run check
observed: test_validators/pydantic/redis-fake/temp-password 104 passed + 1 documented Redis skip;
          test_config -k "offline or route_parity" 18 passed; frontend contract current; exit 0
environment: python 3.13.14 | ruff 0.15.17 | mypy 2.1.0 | node 24.15.0 | pwsh 7 | docker 29.9.2
scope note: container for suite-wide claims; host for pure modules
```

Post-sync final validation evidence (validator verdict **PASS-WITH-NOTES**, no blocking
findings; HEAD b90230fd):

```
test-all: 4575 passed, 132 skipped, 1 deselected, 86.64% vs fail_under 65, exit 0 (28:44)
check: lint (370 formatted), typecheck (158 files), fe-lint/fe-test (1999), fe-build,
       migration-check clean, exit 0
config-check --offline: clean, 8 checks incl. spa-route-segments (6 segments)
config-check --contracts: OpenAPI export + TS projection current
worker modules (test_data_worker + test_processing_config_boundary): 141 passed, 1 skipped
filter integration: 5 passed; host split (offline or route_parity): 18 passed
frontend contract: both generated modules current
host-only libmagic limitation: 6 CORS-guard cases fail on the host and pass in the container
```

B15 completion record (previously blocked; executed after the feat/react sync):

```
block: B15 (QLT-008)
unblock evidence: plans 05, 06 and 10 landed on feat/react; sync merge 98fa0129
  integrated feat/react tip 6f0a6b78
delivered: b28190f1 (typed CSV preparation), f44766f7 (mechanical format),
  b90230fd (doc references + regenerated contracts)
re-validation: 14 parity modules 508 collected / 505 passed / 1 skipped;
  test-all 4575 passed, 132 skipped, 86.64% vs floor 65, exit 0; check,
  config-check --offline and --contracts clean
typed-code proof: CsvValidationFailure(VALIDATION_ERROR, resolver detail) is written
  to the durable FAILED row unchanged; only that type is caught; pydantic
  ValidationError passes through untyped
```

External prerequisites (not solvable in the repository):

| Prerequisite | Owner | Record |
| --- | --- | --- |
| `ci-host-contracts` marked required | repository ruleset / branch protection | pending; include `ci-postgresql18-parity` in the same ruleset decision |
| `test-app` image built for this worktree | executor | done for this worktree (used for every contract regeneration) |

Evidence format per entry (append under the table or in the notes column):

```
command: <exact command>
observed: <summary line, counts, exit code>
environment: python <x.y.z> | ruff <x.y.z> | mypy <x.y.z> | node <x.y.z> | pwsh <x.y> | docker <x.y.z>
scope note: host | container
```

Gated / blocked acceptance ledger (closed by the feat/react sync and the follow-up work):

| Finding | Acceptance clause | Status | Evidence / owner |
| --- | --- | --- | --- |
| QLT-009 | "An invalid stored metric aggregation receives the typed classification defined by plan 05" | **CLOSED** | ee682b4e: real worker run + durable FAILED row with error_code VALIDATION_ERROR (not PROCESSING_FAILED) and the resolver detail; negative proof on the old fallback returns PROCESSING_FAILED |
| QLT-008 | "A known CSV yields identical aggregation and payload results before and after extraction" and the whole extraction | **CLOSED** | b28190f1 + f44766f7 + b90230fd: extraction with prepersistence-free preparation, typed codes unchanged, 14 parity modules 508/505/1, test-all 4575 passed |
| TST-003 | PG18 **and** PG19 paired compatibility parity, image/driver pin decisions, and the native crash mechanism | **CLOSED** | plan 10 landed: 1639b4f9 `ci-postgresql18-parity` + `docker-compose.parity.yml`; local parity PG18 180006 / PG19 190000 at alembic head 000000000008; asyncpg 0.32.0; clean teardown |
| VAL-09-001 | pasted execution fences in the phase report | EVIDENCE SUPPLIED by B07 | report owner copies the 84/84 host-lane run |

Doc-debt ledger (deliberately not closed here):

| Item | Reason | Owner |
| --- | --- | --- |
| `docs/06-backend/testing.md` above the 1,000-line hard split (2,087 lines) | pre-existing; splitting would disturb the installed-release contract and is out of scope | documentation owner |
| Pre-existing load-sensitive `tests/dashboard_packages/test_batch_recovery.py` timeout off-by-one | reproduces only under full-suite load; passes 24/24 in isolation; unrelated to this batch | dashboard-packages owner |
| Accumulated empty `mkobi_test_uploads_*` roots from killed runs | this run's root is now removed; historical roots need scoped manual recovery (no reliable liveness signal) | harness owner |
| `ci-host-contracts` marked required | repository ruleset / branch-protection action outside the workflow file; include `ci-postgresql18-parity` in the same decision | repository owner |
| feat/react advanced by docs-only `a9fd9075` after the sync (finish command/guide) | docs/tooling only; no acceptance impact; a follow-up sync is trivial | integration owner |
| Stale test docstring `tests/test_data_transformations.py` naming `data_worker._run_with_transaction` as the post-aggregation limit site | the limit now lives in `csv_preparation.py::prepare_csv_frame`; cosmetic docstring only | worker owner |
| Host `libmagic` absence fails the six `TestCreateAppCorsGuard` cases on the host | container is the authority and passes them; documented host limitation | harness owner |
| Advisories: worker imports `aggregation_service._resolve_metric_agg` (plan 05 DP-212); no test pins the untyped `pydantic.ValidationError` pass-through arm; `CsvPreparationResult.validation` is currently unused in production | plan 05 owns the resolver; parity arms are covered indirectly | plan 05 / worker owner |
| mypy scope, formatter and coverage-floor documentation | CLOSED by B18 | B18 |
| unknown-key rejection and name policy announcement | CLOSED by B18 (dashboard API page; no release-notes artifact exists) | B18 |

Signed findings (validator appends; do not sign a block whose gates were not re-run):

```
[x] B01 verified — container 30 + 52 passed, lint green — pass (15e5bdf9)
[x] B02 verified — 54 + 62 passed, 8 seed sites, lint green — pass (7dd56ade)
[x] B03 verified — host 30 passed, container 50 + 53 + 25, lint green — pass (f440c15f)
[x] B04 verified — 375 + 62 passed, 18 staging tests, removal proof — pass (3650a39f)
[x] B05 verified — test-all 3869 passed 85.55%, test 3869 passed 85.56%, floor authority — pass (63208e1f)
[x] B06 verified — focused smoke, test-all collected+passed it, floor reached — pass with pre-existing flake noted (d0a22677)
[x] B07 verified — Windows job, 84/84 executed 0 skipped, YAML parsed, negative proof — pass (5fe16e11)
[x] B08 verified — 40 + 8 + 109 passed, typecheck/lint, VALIDATION_ERROR evidence — pass (92000fb1)
[x] B09 verified — 50 model, 102 frontend, 379 + 23 container, contracts agree — pass (c754cdb3)
[x] B10 verified — 79 + 55 passed, 422 field naming, additionalProperties — pass (810e3e67)
[x] B11 verified — 71 passed, enum examples, contracts clean — pass (6e100d62)
[x] B12 verified — 19 host + 377 container, 4 negative proofs — pass (175a450d)
[x] B13 verified — mypy clean 152 files, negative proof exit 1 — pass (bc9e5cba)
[x] B14 verified — 24 host + 97 + 34 container, no dead refs — pass (63ecd107)
[x] B16 verified — check lists fe-build, negative proof fails check — pass (6a9c0ffd)
[x] B17 verified — 303 files, AST/string parity, final gate green — pass (21d18cb6)
[x] B18 verified — inventory 160, installed-release 280, filter 5 — pass (1f21f06c)
[x] F1–F4 verified — focused proofs green; full test-all 3891 passed, 85.52%, exit 0 — pass (f4e8c2f7, 3237f103, 7bb4ddd3, 0f85e797)
[x] Sync merge verified — feat/react tip 6f0a6b78; parents ab218c26 + 6f0a6b78; 10 dropped imports repaired; formatter reapply AST-identical; full suite 4565 passed — pass (98fa0129, 925e3981, 785e0788, 8f85ed39)
[x] B15 verified — persistence-free typed preparation, only CsvValidationFailure caught with the unchanged pre-raise write and bare raise, helpers re-exported, unlink/legacy/DP-212 untouched, 14 parity modules 508/505/1, test-all 4575 passed 86.64% — pass (b28190f1, f44766f7, b90230fd)
[x] QLT-009 verified — real worker run + durable row with VALIDATION_ERROR and the resolver detail; negative proof on the old fallback returns PROCESSING_FAILED — CLOSED (ee682b4e)
[x] TST-003 verified — plan 10 lane and pins; PG18 180006 / PG19 190000 at alembic head 000000000008; clean teardown — CLOSED (plan 10, 1639b4f9)
[x] Final validation (all blocks, §I) — test-all, check, config-check --offline,
    config-check --contracts, filter integration module, host set, frontend check —
    verdict: PASS-WITH-NOTES (first pass)
[x] Post-sync final validation — test-all 4575 passed 86.64%, check, offline, contracts,
    worker modules 141/1, filter integration 5, host split 18, frontend check — verdict:
    PASS-WITH-NOTES (independent validator; no blocking findings, ledger text only)
```

---

## G. Ordering rationale

1. **Plan 09's fixture work first (B01–B04).** The post-audit integration order says to land
   the reusable Redis fixture work early for plans 07 and 15, and it says to coordinate
   `tests/conftest.py` churn in one window. TST-006 and TST-007 are the smallest, least
   coupled fixture edits and they settle the file before the two that rewrite machinery
   (the fake, then the session hooks). Each is a separate commit so a later bisect can
   attribute conftest churn.
2. **Coverage entry points and CI evidence next (B05–B07).** TST-002 must be settled before
   the harness smoke (B06) can claim a documented covered path, and the host lane (B07) has
   to be real before the testing guide describes it (B18). B07 also produces the fresh host
   execution evidence that VAL-09-001 asks for.
3. **QLT-009 immediately after the plan 09 infrastructure (B08).** It is a focused,
   independent commit and the integration order requires it to be available before plan 05
   consumes DP-212. Landing it early also keeps it out of the DTO and formatter churn.
4. **Contract-bearing blocks in dependency order (B09 → B10 → B11).** Name first because it
   changes three DTOs and the projection mechanism; strictness second because it changes the
   same DTOs and must not be bundled with a published-field change; examples last because
   they only republish. Each regenerates contracts inside its own commit, so no commit is
   ever drift-free by luck.
5. **Route parity (B12) after the projection work.** It shares `tests/test_config.py` and
   `config_check.py` with B09's projection changes, so it lands once those are stable and
   the fixture lists exist in one shape.
6. **Atomic type gate (B13), then role validation (B14).** mypy is independent but cheap to
   park between two contract blocks; role validation is independent and needs a plan-12
   rebase. **B15 was deferred in the first pass** because plans 05/06 were absent: reshaping
   the transaction body before those plans landed would have forced a second reshape. After
   they landed on feat/react, the sync merge (98fa0129) brought them in and B15 was executed
   with the updated typed design (b28190f1, f44766f7, b90230fd): persistence-free
   preparation, `CsvValidationFailure` with plan 05's code/detail, one-way import via
   re-export, and 14 parity modules.
7. **Frontend build gate (B16), then the mechanical sweep last (B17).** B17 depends on B16
   only; the formatting commit was the last mechanical change of the first pass, and the
   feat/react sync re-applied the formatter in 925e3981 so the merged tree stays formatted
   without rewriting the original sweep.
8. **Documentation last (B18), one commit, docs specialist.** It could only be truthful once
   the host lane executed, the coverage behaviour was final, the fixtures were stable and the
   DTO policy was published. The first-pass docs described the worker extraction as upstream
   work; after the sync, B15's own references and regenerated contracts landed in b90230fd.
   Holding every doc edit to one commit honours the "no cosmetic commentary" rule and keeps
   the debt ledger honest.
9. **Final validation (§I) after B18.** One sweep re-runs the full gates and the filter
   extension point so the batch closes on evidence, not on per-block green runs alone.

---

## H. Global definitions used by every block

- **Contract regeneration order (mandatory when a DTO changes):**
  1. edit the Python DTOs;
  2. `docker compose -p mkobi-test -f docker/docker-compose.test.yml run --rm --no-deps -v "<repo>/.ai/context:/app/.ai/context" test-app python /app/.ai/tools/export_openapi.py`
     (build `test-app` first if missing; the host cannot import `libmagic`);
  3. `npm --prefix frontend run generate`;
  4. `.venv\Scripts\python.exe .ai\tools\config_check.py --offline`;
  5. `npm --prefix frontend run check`.
- **Host unit runs** need `JWT__SECRET_KEY` (≥ 32 characters) — the repo `.env` provides it.
- **Container runs** need Docker Desktop, the `mkobi-test` project up (`.\Makefile.ps1 test-up`)
  and, for a cold worktree, `test-migrate`/`test-app` built.
- **Definition of green:** every gate listed in the block's `verification` passes, the tree
  is clean after the commit, and the execution log row is complete.
- **Never** weaken an acceptance criterion. A criterion that cannot be met on this baseline
  is recorded as gated with its owning plan (see §F).

---

## I. Final validation (one sweep, after B18)

Per-block gates prove each commit. This sweep proves the batch as a whole and is recorded as
a single evidence entry plus a validator signature in §F. It is a validation activity, not a
block: no commit, no source change. Run it with the batch fully merged on the branch, the
`test-app` image built, and the test stack up.

1. `.\Makefile.ps1 test-all` — full suite, the live 65 % floor from
   `[tool.coverage.report] fail_under`, ordinary pytest summary.
2. `.\Makefile.ps1 check` — aggregate: lint (check + format check), typecheck, fe-lint,
   fe-test, fe-build, migration-check; the accumulator reports an empty failure list.
3. `.venv\Scripts\python.exe .ai\tools\config_check.py --offline` — catalog/ENV references,
   OpenAPI artifact, both constraint projections, generated-module headers, compose
   projection, batch DTO bounds, UI limits, and the new `offline.spa-route-segments` guard.
4. `.\Makefile.ps1 config-check --contracts` — OpenAPI export in the pinned image and the
   host TypeScript projection: no drift in either direction.
5. `.\Makefile.ps1 test-select tests/test_services_integration.py -q` — the historical filter
   extension point's integration tests (source 08 acceptance criterion 4). Record the node
   ids and the pass count.
6. `uv run --no-sync pytest -q --no-cov` on the host-only set that must stay runnable without
   Docker: `tests/test_time_utils.py`, `tests/test_validators.py`, `tests/test_pydantic_models.py`,
   `tests/test_graph_service.py`, `tests/test_layout_service.py` (the `test-fast` set) plus
   `tests/core/test_temp_password_store.py` and the new fake-semantics module.
7. Confirm the working tree is clean, the execution log has every row (B15 done via the
   feat/react sync), and the gated/blocked ledger matches what was actually delivered.

Pass criteria: all seven steps succeed; a failure returns the offending block to rework
rather than being recorded as a batch-level exception.

Validator signature block:

```
final validation — commands above re-run on <date> at <commit>
test-all: <passed>/<skipped>/<duration>   coverage: <percent>   floor: 65
check: clean   config-check --offline: clean   config-check --contracts: clean
filter integration: <selected node ids> — <passed> passed
host set: <passed> passed
verdict: <accept | return B<nn> to rework>   signed: <validator>
```
