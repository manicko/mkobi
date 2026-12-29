---
id: testing
domain: backend
tags:
  - pytest
  - async-testing
  - fixtures
  - test-database
  - coverage
  - mocking
related:
  - backend-architecture
  - configuration
  - logging
---

# Testing

## Purpose

This document describes how the mkobi test suite is structured and run: the
pytest configuration, the `tests/` layout, the shared fixtures in `conftest.py`,
the test database model and the coverage areas. It is the reference for adding
tests and for understanding what the fixtures guarantee and what they do not.

## Overview

The project uses **pytest** as its testing framework with async support via `pytest-asyncio`. Tests cover API endpoints, business logic services, data processing, authentication, configuration, and Pydantic model validation.

**Test directory:** `tests/`

## Test Structure

Snapshot on 2026-12-07 at `21d18cb6`: the suite holds **160 test modules** — 103
at the root of `tests/`, 55 in `tests/dashboard_packages/`, one in `tests/api/`
and one in `tests/core/` — plus the shared `tests/conftest.py`. Treat the counts
as a dated snapshot rather than a contract and re-derive them from the checkout:

```powershell
Get-ChildItem tests -Recurse -Filter 'test_*.py' |
  Group-Object { $_.Directory.Name } |
  Sort-Object Name |
  Select-Object Name, Count
(Get-ChildItem tests -Recurse -Filter 'test_*.py').Count
```

The command printed 103 / 55 / 1 / 1 and a total of 160 for this snapshot.
`tests/api/` and `tests/core/` group modules that mirror the corresponding
`src/mkobi/` subpackages. The tree below is the full root inventory;
`tests/dashboard_packages/` is not expanded here — besides its API,
service and package suites it carries the headless harness and operator modules
(`theiss_v2_live_fixture.py`, `theiss_v2_live_checks.py`,
`theiss_installed_release_check.py`, `theiss_measure_sources.py`,
`theiss_sizing_cli.py`, `theiss_prepare_capacity.py`, the five
`theiss_v2_browser_*` modules, the two `theiss_v2_managed_batch_rehearsal*`
modules, the two `theiss_v2_package_rollback*` modules and
`theiss_v2_value_oracle.py`), catalogued in
[API capability inventory → Verification harnesses](../99-reference/api-capability-inventory.md#verification-harnesses-without-an-http-client).

The agent-first guards live beside the code they police. The meta-test
`tests/test_agent_entry_documentation.py` (select with `-k agent_entry`) fails
when a path referenced from the agent entry docs is missing or when a mounted
`APIRoute` is absent from `.ai/context/api-inventory.json`; it also asserts that
the tracked generator `.ai/tools/generate_api_inventory.py` reproduces the
committed document in-process. Regenerate with `.\Makefile.ps1 api-inventory`
and verify with `.\Makefile.ps1 api-inventory -Check`.
`tests/dashboard_packages/test_agent_parity_scenarios.py` drives the whole
authenticated request chain against the live app as an ordinary JWT client.

```
tests/
├── conftest.py                          # Shared fixtures (DB, auth, Redis mock)
├── api/
│   └── test_temp_password_retrieval.py  # TempPasswordStore retrieval over the API
├── core/
│   └── test_temp_password_store.py      # TempPasswordStore unit tests
├── test_access_grant_conflict.py        # Concurrent access-grant conflict handling
├── test_accessible_dashboard_filter.py  # Access-filtered dashboard listing
├── test_admin_user_management.py        # Admin user-management API
├── test_advisory_lock.py                # PostgreSQL advisory-lock helper
├── test_agent_entry_documentation.py    # Meta-test: agent entry docs and API inventory coverage
├── test_aggregate_row_caps.py           # Aggregate row-cap enforcement
├── test_aggregated_read_path.py         # Aggregated-data read path
├── test_aggregation_service.py          # AggregationService unit tests
├── test_api_layering.py                 # Meta-test: routes hold no raw SQL/business logic
├── test_app_lifespan.py                 # Application lifespan startup/shutdown
├── test_app_role_grants_artefact.py     # app-role grants on the upload artefact
├── test_auth_api.py                     # Auth API endpoints
├── test_auth_service.py                 # AuthService unit tests
├── test_auth.py                         # Auth flow tests
├── test_client_errors.py                # Client-facing error shapes
├── test_collection_route_bounds.py      # Collection-route pagination/bounds
├── test_config.py                       # Configuration loading tests
├── test_cors.py                         # CORS configuration tests
├── test_dashboard_access.py             # Dashboard access control
├── test_dashboard_deletion_retention.py # Dashboard deletion retention policy
├── test_dashboard_scope_access_sweep.py # Meta-test: dashboard scope access sweep
├── test_dashboards_access_api.py        # Dashboard access API
├── test_dashboards_api.py               # Dashboard API endpoints
├── test_data_csv_loader.py              # CSVLoader tests
├── test_data_service.py                 # DataService unit tests
├── test_data_transformations.py         # Polars transformations
├── test_data_validator.py               # Upload data validation
├── test_data_worker.py                  # Background data worker
├── test_db_pool.py                      # Connection-pool behaviour
├── test_dependency_scan.py              # Trivy dependency-scan wrapper contract
├── test_deps.py                         # FastAPI dependency wiring
├── test_dev_seeders.py                  # Development seeders
├── test_enum_db_consistency.py          # Enum/DB consistency
├── test_error_code_vocabulary_guards.py # Meta-test: ErrorCode vocabulary guards
├── test_error_response_format.py        # RFC 9457 error format
├── test_file_cleanup.py                 # Stale temp-file sweep
├── test_filter_persistence.py           # Filter persistence
├── test_filter_values_consistency.py    # Filter-value consistency
├── test_force_password_change_backend.py
├── test_force_password_change_enforcement.py
├── test_graph_name_boundary.py          # Graph-name boundary validation
├── test_graph_service.py                # GraphService unit tests
├── test_harness_smoke.py                # Infrastructure smoke for the covered entry point
├── test_health.py                       # Health endpoint
├── test_layout_service.py               # LayoutService unit tests
├── test_makefile_cleanup_isolation.py   # Makefile env-independent cleanup (host contract)
├── test_makefile_dev_env_guard.py       # Makefile dev-env guard (host contract)
├── test_makefile_test_shadow.py         # Makefile test-shadow plan (host contract)
├── test_makefile_worktree_finish_gate.py # Makefile worktree-finish gate (host contract)
├── test_makefile_worktree_isolation.py  # Makefile worktree isolation (host contract)
├── test_makefile_worktree_provisioning.py # Makefile worktree provisioning (host contract)
├── test_managed_import_env.py           # Managed-import Compose wiring
├── test_migration_index_policy.py       # Migration index policy
├── test_migration_lock.py               # Migration lock
├── test_mime_admission_contract.py      # MIME-admission contract
├── test_mime_validation.py              # MIME validation
├── test_nginx_edge_listener.py          # Nginx edge listener contract
├── test_no_pandas.py                    # Meta-test: no test imports pandas
├── test_openapi.py                      # OpenAPI schema
├── test_permissions.py                  # Permission model
├── test_processing_config_boundary.py   # Processing-config boundary
├── test_processing_logs.py              # Processing-log tests
├── test_pydantic_models.py              # Pydantic model validation
├── test_rate_limiting.py                # Rate limiting
├── test_redis_client_bound.py           # Redis client bound
├── test_redis_client_sharing.py         # Redis client sharing
├── test_redis_fake_semantics.py         # Redis double expiry semantics
├── test_refusal_code_normalisation.py   # Refusal-code normalisation
├── test_registration_flow.py            # Registration flow
├── test_repositories.py                 # Repository layer tests
├── test_request_boundary_extra_forbid.py
├── test_resource_access_control.py      # Resource access control
├── test_revocation_store_outage.py      # Revocation store outage
├── test_route_error_detail_vocabulary.py
├── test_route_response_shapes.py        # Route response shape contracts
├── test_router_declarations.py          # Router declarations
├── test_rq_worker.py                    # RQ worker
├── test_security_headers_500.py         # Security headers on 500
├── test_security.py                     # Security utility tests
├── test_services_integration.py         # Service integration
├── test_slash_routing.py                # Slash routing
├── test_starter.py                      # Database starter
├── test_starter_recreate_lock.py        # Starter recreation lock
├── test_startup_dependency_gate.py      # Startup dependency gate
├── test_static_bundle.py                # Static bundle serving
├── test_storage_manager.py              # File storage tests
├── test_storage_set_based_write.py      # Set-based storage write
├── test_task_queue.py                   # Task-queue tests
├── test_time_utils.py                   # Time utilities
├── test_token_revocation.py             # Token revocation
├── test_user_service.py                 # UserService unit tests
├── test_user_token_revocation_marker.py # User token-revocation marker
├── test_users_api.py                    # User management API
├── test_validation_password_echo.py     # Password-echo validation
├── test_validation_warning_logging.py   # Validation warning logging
└── test_validators.py                   # Validator helpers
```

## Test Categories

### API Tests

Test HTTP endpoints using `httpx.AsyncClient` with FastAPI's `ASGITransport`:

- **Fixtures:** `async_client` provides an in-memory HTTP client; `authenticated_client` adds JWT auth headers
- **Database:** Uses the same test session. Its SAVEPOINT rollback isolates only work that stayed inside the SAVEPOINT — see [Database Isolation](#database-isolation)
- **Coverage:** Request validation, authentication, authorization, response schemas, error handling

### Service Tests

Test business logic in isolation using mocked repositories:

- **Pattern:** `unittest.mock.AsyncMock` for all repository dependencies
- **Coverage:** Business rules, data transformation, error conditions, edge cases
- **Examples:** `test_auth_service.py`, `test_data_service.py`, `test_graph_service.py`

### Configuration Tests

Test the multi-source configuration loading:

- Environment variable parsing
- Docker secrets (`_FILE` suffix)
- `.env` file loading
- YAML config loading
- Source priority validation
- Production credential enforcement

### Model Tests

Test Pydantic model validation:

- Field constraints and validators
- StrEnum value serialization
- Custom validators (e.g., CORS origins, admin credentials)

## Test Fixtures

Defined in `conftest.py`:

| Fixture              | Scope     | Description                                      |
| -------------------- | --------- | ------------------------------------------------ |
| `_reset_config_cache` | function  | Autouse; clears the settings singleton before each test and rebuilds it after teardown |
| `_auto_mock_redis`   | function  | Autouse; patches `get_async_redis_client`/`get_redis_client` to one shared in-memory `MockRedis`. The fake models absolute deadlines against an injectable `time.monotonic` clock, honours the `-1` persistent / `-2` missing TTL sentinels and prunes on reads and mutations. It patches nothing in `AuthService` and does **not** bypass rate limiting (SECB-2) |
| `mock_redis`         | function  | Opt-in; patches `get_async_redis_client` to a fresh in-memory `MockRedis` with the same deadline semantics. Does **not** bypass rate limiting and installs no `AuthService` stand-in |
| `strict_redis`       | function  | Opt-in; stateful in-memory `MockRedis` over `get_async_redis_client` and nothing else: the service and its per-request limiter are constructed by their real code paths, so counting runs against the fake rather than a patched initialiser |
| `pytest_sessionstart` / `pytest_sessionfinish` | session | Announce this process's owned upload staging root at session start and remove exactly that root on graceful exit; see [The Upload Staging Root Is Owned](#the-upload-staging-root-is-owned) |
| `setup_test_database` | session  | Recreates, migrates and finally drops **this run's** test database. **Not autouse** — declared by name, see [The Fixture Is Declared, Not Forced](#the-fixture-is-declared-not-forced) |
| `async_test_engine`  | session   | Async SQLAlchemy engine with NullPool            |
| `async_session_maker` | session  | Async session factory                            |
| `async_db_session`   | function  | Per-test session; rolls back its SAVEPOINT, but not rows a test commits |
| `baseline_data`      | session   | Placeholder session fixture that ensures the test database is initialised before reference data is needed |
| `async_client`       | function  | httpx AsyncClient with overridden DB dependency  |
| `authenticated_client` | function | HTTP client with JWT auth headers               |
| `test_user`          | function  | Creates a test user and returns token            |
| `auth_headers`       | function  | Returns `{"Authorization": "Bearer <token>"}`    |
| `mock_db`            | function  | `AsyncMock(spec=AsyncSession)` for unit tests that never touch a real database |
| `valid_csv_content`  | function  | CSV bytes large enough for libmagic to detect as `text/csv`, for upload tests |

## Test Database

Every pytest process resolves **its own** database name, so two runs on one machine
never share a database and cannot destroy each other's work.

| Property       | Value                                                                                 |
| -------------- | ------------------------------------------------------------------------------------- |
| Name           | `bidb_test_<run token><worker id>`, resolved once per process                          |
| Run token      | `MKOBI_TEST_RUN_ID` when the caller sets it, otherwise `uuid4().hex[:8]`              |
| Worker id      | The pytest-xdist worker id (`gw0`, …) with its leading underscore stripped and **concatenated into the same token** |
| Created        | When `setup_test_database` runs: terminate this name's backends, drop, create, apply the Alembic chain |
| Dropped        | At session end, guarded so that only a process which created the database can drop it |
| Connection     | `localhost:15434` by default (`TEST_DB_HOST_PORT`) — the `test-db` container's published host port |
| Engine         | `NullPool`, to prevent connection pooling issues in tests                              |
| Server         | The test compose still provisions a bare `bidb_test` as `POSTGRES_DB`. That is what `test-migrate` targets, not what a test run uses |

### Where the Name Comes From

`_compute_test_db_name()` in `tests/conftest.py` runs at **module import, before any
`mkobi` module is imported**. The ordering is load-bearing: `TEST_ASYNC_DB_URL` is a
module-level constant built from the memoised `get_config()` singleton, so
`DATABASE__DBNAME` and `DATABASE__TEST_DBNAME` must already be in `os.environ` when the
first `mkobi` import happens. `pytest_load_initial_conftests` then re-applies the same
values; it reuses the name resolved at import, because recomputing would mint a second
token and silently break per-run isolation.

Most variables the test process needs are applied with `os.environ.setdefault`, so
Compose values still win inside the container. Two exceptions are assigned
**unconditionally** because a caller-supplied value must not win:

- The **two database names**, overriding the `bidb_test` that
  `docker/docker-compose.test.yml` hardcodes on `test-app`. A `setdefault` there
  would always lose and every run would land on the same database. Both are set
  because the database URL the health tests use is built from `DATABASE__DBNAME`.
- **`UPLOAD__TEMP_DIR`**, forced to a process-owned staging directory under the system
  temp dir. The dev compose ships an upload temp dir to `app`/`rq-worker`, and a
  pre-set value here would otherwise point the session-end sweep at a real
  staging directory. The sweep reads two bases under that root: the flat
  compatibility base (the configured directory itself) and the per-user
  residence (`<config>/users`). The session-end sweep resolves both paths and
  requires each to lie within the resolved root. This rejects sibling
  directories that share its prefix and links outside it.

### The Worker Segment

`pytest-xdist` is a declared dev dependency. The standard commands stay serial.
In an explicit xdist run the controller keeps the unsuffixed paths. Workers with
local xdist identifiers such as `gw0` add their identifier to the database, staging
and queue names, even when all processes inherit one `MKOBI_TEST_RUN_ID`. The
database concatenates the identifier into its single suffix segment to satisfy
the database starter's name guard. Staging uses
`mkobi_test_uploads_<staging token>_<worker id>` and the queue uses
`mkobi_test_<run token>_<worker id>`. Staging keeps lowercase tokens unchanged
and encodes tokens with uppercase letters as an underscore followed by their
ASCII hex bytes. This keeps paths distinct on case-insensitive filesystems.

The measured pilot ran `--dist loadfile` over four files on an isolated test stack:

- `tests/dashboard_packages/test_batch_repository.py`
- `tests/dashboard_packages/test_dashboard_query_calculations.py`
- `tests/dashboard_packages/test_dashboard_query_options.py`
- `tests/dashboard_packages/test_dashboard_query_entity_scope.py`

The four files collect 170 tests and are independent. `test_batch_repository.py` is
DB-backed through its `package_env` fixture, which depends on `setup_test_database`.
The other three declare `pytestmark = pytest.mark.usefixtures("setup_test_database")`.
No file needs a sibling in the set to run first. Every worker database was removed at
session end in every configuration measured.

Three samples per setting gave these means (whole `docker compose run`, wall time):

| Setting | Mean | Spread | Relative |
|---|---|---|---|
| serial | 78.26 s | 1.1% | baseline |
| `-n 2` | 53.30 s | 0.3% | 31.9% faster |
| `-n 4` | 57.96 s | 2.3% | 25.9% faster |

All three settings produced `170 passed` with the same test IDs. Two workers is the
fastest setting measured for this scope; four is slower because the test database
service is capped at one CPU and reaches that ceiling. The evidence covers these four
files only. It does not extend to the complete suite or the real-broker lane, which
still run serially by default, and it changes no `addopts`, CI, or compose setting.
The full record is `.ai/plans/codex/51-tq03-postgresql-worker-evidence.md`.

Earlier, task 106 ran a narrower two-worker pilot over `test_batch_repository.py` and
`test_dashboard_query_calculations.py`; that pair is recorded in
`.ai/tasks/done/106-isolate-explicit-token-worker-staging_DONE.yaml` and is superseded
here by the four-file run.

### The Upload Staging Root Is Owned

Every pytest process creates one upload staging root,
`mkobi_test_uploads_<staging token>[_<worker id>]`, as a direct child of the system
temp directory. At session start the process **announces** it through the terminal
reporter (the only channel visible on a passing run) and through a `logger.info` line
that names the run token, the worker suffix or `controller`, and the resolved path:

```text
Test run <run token> (worker <worker suffix | controller>) owns upload staging root <path>
```

On a graceful exit the process removes exactly its own root, after the sweep
confinement check and the CSV sweep. The removal is guarded: it is refused when the
staging base or the root resolves to a different path (a link or redirection), when
the root is not a direct child of the base, or when the root's name is not this
process's computed name. Sibling roots, another worktree's roots and redirected roots
therefore survive, and a removal error is logged without suppressing the database drop.
A hard kill — a crash, a `SIGKILL`, a closed terminal — skips
`pytest_sessionfinish`, so that run's root remains and is manual-recovery debt.

To recover, list the candidates and remove only the root the killed run announced;
never delete every `mkobi_test_uploads_*` directory, because concurrent runs and other
worktrees own theirs:

```powershell
Get-ChildItem $env:TEMP -Directory -Filter 'mkobi_test_uploads_*' |
  Sort-Object LastWriteTime -Descending |
  Select-Object -First 10 FullName, LastWriteTime
Remove-Item -LiteralPath '<the announced root>' -Recurse -Force
```

### The Real-Broker Queue Is Per-Run

The queue tests use this process's broker queue, `mkobi_test_<run token>` plus the
worker segment when present (`TEST_RUN_QUEUE_NAME` in `tests/conftest.py`).
`test_rq_worker.py` mocks the connection and `test_data_worker.py` uses an in-memory
`FakeAsyncRedis`.

The queue name is the ownership channel. The real-broker lane enqueues only on
its own queue, drains only the job ids it created (never the queue's length, and
never `rpop`, which would take whatever another process pushed last), and runs a
worker over that queue alone. The production `DEFAULT_QUEUE_NAME` is never
drained, so a concurrent run's job on it survives. Queue names differ across run
tokens and across workers in one run.

The drain is not a broker wipe, but a run leaves no key of its own.
Removing the job ids deletes each job's hash (`rq:job:<id>`) and its per-job
result stream (`rq:results:<id>`). RQ additionally records every completed
job in a **queue-scoped** registry sorted set, `rq:finished:<queue>` (here
`rq:finished:mkobi_test_<run token>`, one key per queue). RQ writes it without an
expiry, scores the member ahead of the current time, and prunes it only through
`FinishedJobRegistry.cleanup()`, which no worker calls — and that score-based
prune would not remove the member anyway. The drain therefore removes the owned
id from the owned registry by member, then deletes the now-empty owned key. A
neighbour queue's `rq:finished:<queue>` key is never touched, so a
`redis-cli --scan` after a run finds no `rq:finished:mkobi_test_<run token>` of
that run's own.

### Recreation and the Session-End Drop

`setup_test_database` requests `recreate_test_database()` against this run's name. The
starter terminates connections to that name, drops it, recreates it and applies the
Alembic chain. A PostgreSQL session advisory lock keyed by the test database name
guards the entire sequence. The admin connection holds it across `_apply_migrations`
so two xdist workers resolving the same name cannot interleave drop/create/migrate.
See `db/test_database_lock.py::acquire_test_database_recreate_lock`. Because the
name is per-run, the sequence cannot
terminate another process's connections or drop another process's database — which is
precisely what it used to do when every process resolved the same `bidb_test`.

#### The startup reset is explicit (`RECREATE_TEST_DB`), not tier-driven

`DatabaseStarter.startup()` resets the database **only** when `recreate_test_db`
(env `RECREATE_TEST_DB`) is true. `ENV=test` alone preserves data: two test-tier
API startups with the flag unset keep every row and keep the seeded admin. Before
task 089 the condition was `env == TEST or recreate_test_db`, so the flag was
decorative under pytest and any second test-tier `startup()` dropped the database —
including the admin the same startup had just seeded.

The reset also moved **ahead of** the admin seed: a startup that requests a reset
drops and recreates the database and then seeds the configured admin into the new
one, so the admin survives the reset it was ordered before. The pytest fixture above
and the explicit CLI (`python -m mkobi.db.starter --recreate-test-db`) call
`recreate_test_database()` **directly** and are unaffected by this flag; the
environment gate and the `^bidb_test(_[A-Za-z0-9]+)?$` name gate inside that method
still refuse before any destructive statement.

After successful recreation, `setup_test_database` provides its database URL to
the main test engine and the browser-stage loopback server. It also registers the creating
starter's guarded `drop_test_database` method for `pytest_sessionfinish`. The drop uses
the original database and admin connection settings. A pytest-xdist controller or
session that never created a live database has no registered drop. The harness logs a
drop failure and preserves the session result.

### Explicit `MKOBI_TEST_RUN_ID` Values

Leave the variable unset to generate a fresh eight-digit hexadecimal token. Set it
only when a run needs predictable resource names. Give separate concurrent runs
distinct values. If two runs reuse one value, the first to finish can drop the
database the second is still using.

Explicit tokens must contain ASCII letters and digits. A suffix such as `gw0`
or `GW42` is reserved, so a serial run cannot claim a worker's database name.
The complete name, including `bidb_test_` and any worker identifier, must fit
PostgreSQL's 63-byte limit. The harness checks these rules before creating staging
paths or configuring the database. The database starter also applies its own
test-database name guard. See [Architecture](architecture.md) for the startup
sequence.

### Isolation and Migrations

- **SAVEPOINT pattern** — the fixture rolls back its nested transaction when the test
  ends, which undoes only work that stayed inside it. `Session.commit()` commits the
  session's **root** transaction, so rows a test commits survive the rollback and stay
  visible to later tests; cross-test cleanup is the test's own responsibility (see
  [Database Isolation](#database-isolation))
- **Migrations** - the Alembic chain is applied to this run's database during session
  setup, by `conftest`, not by the `test-migrate` service (see
  [Docker Guide](../11-guides/docker.md#testing))
- **Pairing cache** - `package_batch._pairing` is a process-global memo, and the root
  `tests/conftest.py` declares the autouse `_clear_pairing_cache`, which clears it
  before and after every test. The invariant: *the pairing cache is cleared around
  every test that asserts it is cold, in any session shape*. It is declared at the
  root rather than in `tests/dashboard_packages/conftest.py` because pytest registers
  a directory conftest's autouse fixtures against the directory node that loaded
  that conftest, and a mixed session that collects a module from
  `tests/dashboard_packages`, then a module elsewhere under `tests/`, then another
  module from `tests/dashboard_packages` builds a second node for that path; the
  conftest is already imported by path, so nothing registers for the second node and
  its items silently lose the fixture. Measured at `ee0b35da`: in that session
  `test_preparation_resolves_each_distinct_chart_measure_tuple_once` ran with only
  `_auto_mock_redis`/`_reset_config_cache` in its closure, read 0/1 because the cache
  was warm, and passed the moment it ran alone. The regression check is

  ```powershell
  .\Makefile.ps1 test-select tests/dashboard_packages/test_theiss_grain_parity.py tests/test_aggregate_row_caps.py tests/dashboard_packages/test_batch_preparation.py --setup-show -k "pairing_resolution or resolves_each_distinct or grain_parity_per_scope or shared_graph"
  ```

  and the `--setup-show` closure must list `_clear_pairing_cache` on every selected
  item. The earlier workaround ("run those modules inside the package or alone") is
  no longer required.
- **The complete gate is bounded by the test-app container's memory.** The covered
  full run (`test-fresh`) dies at the container's 1 GiB limit, not in this suite's
  isolation: run `383-full` on 2026-12-13 exited `137` with `OOMKilled=true` and
  `memory.peak` 1,073,741,824 B (exactly `1G`), after 62 min 06 s and 3,247 passed /
  6 failed / 10 skipped, mid-test at
  `tests/test_data_worker.py::TestReconcilerLoop::test_shutdown_waits_for_the_offloaded_sweep_before_the_lease_is_released`,
  with no pytest summary. The limit is `docker/docker-compose.test.yml`
  (`test-app` -> `deploy.resources.limits.memory: 1G`); raising it is task `381`'s
  scope, not a test-isolation change.

### The Fixture Is Declared, Not Forced

`setup_test_database` is **not** `autouse`. The modules and fixtures that need a live
database request it by name, and nothing else pays for it. A pure-unit selection
therefore creates no database at all: `uv run pytest tests/test_validators.py` emits no
database-creation log line and never opens a connection. `tests/test_health.py` requests
the fixture explicitly because `/health` reports a database component whose status it
asserts.

## Running Tests

### Verification levels

The suite answers three different questions. Pick the level a criterion needs
before picking a command: a green lower level never answers the higher question.

| Level | What it proves | Entry point in this repository |
| --- | --- | --- |
| Unit (component) | Correctness of an individual component | `.\Makefile.ps1 test`, `test-all`, `test-select` |
| Integration | Correctness of the interaction between components | the same three targets, with the API driven in process |
| Production acceptance | A specific scenario works under real production constraints | `.\Makefile.ps1 test-acceptance <module-or-node-id>` or `--scenario <name>` |

Unit and integration both run through `.\Makefile.ps1 test`,
`.\Makefile.ps1 test-all` and `.\Makefile.ps1 test-select`. The API half is
exercised **in process**: the `async_client` fixture drives the app through
`ASGITransport(app=app)` (`tests/conftest.py:1207`), so neither lane traverses
the edge, the read-only root filesystem or the real storage volumes. They answer
questions about the code under test, not about the deployment that fronts it.

Production acceptance is the only lane that reaches those constraints. It runs
`.\Makefile.ps1 test-acceptance <module-or-node-id>` or
`.\Makefile.ps1 test-acceptance --scenario <name>` on the base production
compose: `ENV=production`, the `prod` images, a non-root user, `read_only` root
filesystems and the real nginx edge terminating TLS. Its composition,
prerequisites and cleanup are in the
[Docker Guide · Production acceptance lane](../11-guides/docker.md#production-acceptance-lane).

**The rule.** Do not run every test through the heavy production environment.
But a criterion that concerns any of the following **must** be evidenced at the
production acceptance level; a component test with substituted dependencies may
support it as regression coverage and never substitutes for it:

- **Real filesystem limits** — a genuine `ENOSPC`, or a bounded staging volume
  rather than a mocked capacity probe.
- **Network interaction** — a request that must pass through the ingress.
- **Resource consumption** — for example parser-slot saturation.
- **The full worker processing lifecycle.**

Two instruments carry these criteria:

- `tests/test_constrained_volume_acceptance.py` runs a bounded shared staging
  volume through the lane, asserts both real refusals on it and proves that
  freeing space restores uploads without manual repair. The volume itself is
  documented under
  [Docker Guide · Constrained-volume acceptance](../11-guides/docker.md#constrained-volume-acceptance-staging).
- `tests/test_live_joint_upload_acceptance.py` runs the live joint scenarios
  through the edge, in **two configurations** selected by scenario name:
  - `.\Makefile.ps1 test-acceptance --scenario joint-ingestion` (or the module
    path) runs against host-backed staging on the base reserve. It proves a
    managed member upload below and above the multipart rollover, the real
    worker lifecycle with its expected persisted results,
    parser-slot saturation with `peak_in_use == slots`, the
    `503 UPLOAD_STORAGE_UNAVAILABLE` + `Retry-After` refusal of excess
    admission, and slot and temporary-resource release after success and after a
    cancelled request. The legacy upload route is retired.
  - `.\Makefile.ps1 test-acceptance --scenario joint-ingestion-constrained` runs
    on the bounded staging volume from task 458. It proves the known-size and
    streamed refusals as separate paths, the absence of rows, members and
    partials after each, recovery once capacity returns, and that the constrained
    filesystem is the one the admission capacity check inspects and is shared by
    the app and the worker.

  Two runs rather than one, because a successful managed upload makes the worker
  preflight `max_intermediate_bytes` (128 MiB) above the bound-derived reserve,
  which cannot fit inside a small bounded volume; a refused upload never reaches
  the worker, so the rejection scenarios do not need that headroom. Both
  configurations derive the rollover from
  `starlette.formparsers.MultiPartParser.spool_max_size` — `1,048,576` bytes —
  rather than hardcoding it. The lane is documented under
  [Docker Guide · Joint upload acceptance](../11-guides/docker.md#joint-upload-acceptance-live-and-constrained).

### Template compliance gate

`.\Makefile.ps1 template-compliance` is the mandatory bounded template package
compliance gate. It runs one fixed pytest selection in the `test-app` container with
`--no-cov` (no long corpus replay): registry-admitted admission for every release,
shared resource/declaration contracts, managed publication, query, options and
date-mode overlap paths, and unbound-provisioning guards. The selected compliance
module's session fixture builds the real project wheel once offline from a
temporary copy and probes Theiss and Demo from an isolated installed location,
including import origin, declared resources and a bounded missing-resource failure
control; the lock supplies the build backend and no network or operator wheelhouse
is needed. The same command is the `Template compliance` step of the
`ci-backend-tests` CI job, before `Backend test suite (test-all)`. The
operator-gated offline wheelhouse release harness remains blocked on the operator
inputs (`B2`) and is separate from this gate. `--negative-control <class>` injects
a deliberate in-memory or temporary fault for `missing-resource`,
`malformed-resource`, `unsupported-capability`, `rejected-hook`,
`forbidden-dependency` or `unbound-provisioning`: a control run exits `1`, an invalid
argument prints the allowed classes and exits `2` before any Docker preflight, and
the bare target exits `0` when compliant. See
[ADR-009](../90-adr/adr-009-dashboard-template-package.md#delivered-mandatory-template-compliance-entry-point-task-493).

**Registry-wide structural witness (every registered template).**
`test_template_compliance.py` parameterizes the structural preparation
witness over `REGISTERED_KEYS` (currently `theiss` and `demo`): one source row is
built from each package's own `processing.json` declaration, the package
preprocessor must produce exactly the declared canonical columns (including its
declared derived fields) and every chart dimension/measure must resolve into
that frame, and `prepare_batch` must execute the canonical transformation once
per member while producing one stored-graph template per distinct
`stored_graph_key`. The helper checks carry negative controls
(`_derived_coverage_problems`, `_single_pass_problems` and a replayed-plan
counter fixture) and no Theiss-only semantics are assumed for Demo. The
forbidden-package import tuple and the shared-preparation leaf guard have one
owner in `test_template_compliance.py`
(`assert_no_forbidden_package_imports`,
`assert_shared_preparation_imports_only_shared_package_leaves`);
`tests/dashboard_packages/test_resource_contracts.py` delegates both tests to
that owner instead of repeating the tuple or the direct scan, and the
`forbidden-dependency` control still fails the gate.

### Architecture and static-quality gates

These deterministic guards run without importing `mkobi` (no `libmagic` needed)
and are collected by `test-all`; the bounded host entry point is:

```powershell
uv run --no-sync pytest -q --no-cov tests/test_api_layering.py tests/test_architecture_hygiene.py
```

The canonical host entry point is `.\Makefile.ps1 static-quality` (task 516), which
runs these pure-AST modules, then knip and jscpd, and compares the frontend tool
reports with the single manifest; see [PR assurance gates](#pr-assurance-gates-task-516).
`test-fast` also includes both pure-AST modules for edit-loop feedback. This
section documents the callable checks and the manifest contract.

**Backend direct layer direction (`tests/test_api_layering.py`).** The module
resolves `src/mkobi` and the route/services/repository directories from
`Path(__file__)` and imports no `mkobi` module. It keeps the route raw-SQL call
and SQLAlchemy-constructor bans, the request-boundary `await db.commit()` check
and the anti-vacuity floor, and adds direct-only rules:

| Rule | Forbidden direct imports |
| --- | --- |
| `route-imports-db` | `src/mkobi/api/routes/*.py` must not import `mkobi.db` |
| `service-imports-api-or-fastapi` | `src/mkobi/services/*.py` must not import `mkobi.api` or `fastapi` |
| `repository-imports-services-or-api` | `src/mkobi/db/repositories/*.py` must not import `mkobi.services` or `mkobi.api` |

Only direct imports are checked; a path through `api/deps.py` or a helper is not
a violation. The two accepted route-to-repository debts
(`api/routes/admin.py`, `api/routes/auth.py`), the `api/deps.py` DI composition
root and the documented lazy enqueue/seeding boundaries
(`services/file_processing.py` → workers, `db/seeders/demo_dashboard.py` →
services, `utils/staging_capacity.py` → services, `utils/exceptions.py` →
FastAPI, `models/auth.py` → core security) are recorded in the manifest; an
unlisted edge fails and an entry that no longer matches an observed edge fails
as stale.

**Hygiene census (`tests/test_architecture_hygiene.py`).** Pure `ast` plus
`tomllib` over the repository:

- **Unimported modules:** every `src/mkobi/**/*.py` module must be imported
  (statically or through a dynamic reference), an entrypoint, or an owned
  manifest exception. Reviewed baseline: two unimported docstring-only
  placeholders — `mkobi.api.routes.filters` (not in the app routers) and
  `mkobi.data.processing.registry` (left after the dead DataPipeline removal;
  the 513 leaf-name text filter masked it because another test mentions
  `registry.py`). Both are retained and recorded rather than deleted here.
- **Zero-reference top-level symbols:** undecorated top-level functions/classes
  in `src/mkobi` with no identifier occurrence outside their definition across
  `src/`, `tests/`, `alembic/` and `.ai/tools/`. Reviewed baseline: 16
  individually reviewed signals (`theiss/preprocessing.py:metrics_definition`,
  `db/repositories/dashboard_query_repo.py:_measure_text`,
  `interfaces/service_interfaces.py:IDashboardQueryService`,
  `models/dashboard_query.py:QueryChartSelection`, eight vocabulary models in
  `models/types.py`, `services/file_processing.py:get_and_validate_processing_log`
  and three exception subclasses in `utils/exceptions.py`). These are signals,
  not proof of behavioral deadness; each has its own rationale and re-entry.
- **Declared dependencies:** `[project].dependencies` from `pyproject.toml`
  compared with top-level imports in production source using an explicit
  distribution-to-import map (`python-jose`→`jose`,
  `python-multipart`→`multipart`, `python-magic`→`magic`,
  `email-validator`→`email_validator`, `pydantic-settings`→`pydantic_settings`).
  Reviewed baseline: **0** unused Python dependencies; the four implicit runtime
  uses (`uvicorn`, `aiofiles`, `email-validator`, `python-multipart`) are owned
  exceptions. Missing-distribution (`DEP001`-style) noise is not gated.

**One exception manifest and the shrink-only ratchet.**
`tests/fixtures/static_quality_exceptions.json` is the single committed
machine-readable manifest for every static-quality gate
(`backend-layering`, `architecture-hygiene`, `dependency-declaration-census`,
`frontend-static-quality`). Every entry carries `gate`, `rule`, its exact
target identity (`path`, `module`, `target`, or the normalized clone
`fingerprint` with `paths`), `owner`, `rationale` and `reentry`
(`condition` + ISO `expires` date). The checkers fail on an unlisted finding, a
stale or unmatched entry, missing metadata, duplicate entries, malformed
targets/fingerprints, or an expired `reentry`. There are no blanket
suppressions and no line-count targets. The checked-in baseline may only
shrink: removing a fixed finding requires removing its stale entry, while
growing the baseline requires an explicit manifest change with owner,
rationale, re-entry metadata and independent review (see the batch rules in
[development process](../00-overview/development-process.md#execution-batches)).
Backend layering matching lives in `test_api_layering.py`, Python census
matching and manifest schema/expiry validation in
`test_architecture_hygiene.py`, and frontend tool entries are compared by the
canonical static-quality command that runs knip and jscpd.

**Negative controls.** Each guard proves its failure mechanism without
mutating production artifacts:

- pure `tmp_path` mini-trees build a violating route/service/repository import,
  an unimported module, a zero-reference symbol, a stale/expired/missing-field
  manifest entry or an unused declared dependency and assert the exact failure;
- the existing off-by-default `MKOBI_TEMPLATE_COMPLIANCE_CONTROL` seam injects
  the six template compliance fault classes; `forbidden-dependency` still fails
  the gate after the single-owner consolidation;
- knip and jscpd run against a tiny isolated fixture directory with a
  deliberate unused file/dependency or clone and fail non-zero, never by editing
  production files; the normal repository run is the positive control.

**Frontend static quality (PO-approved 2026-12-21).** Two pinned dev
dependencies are declared in `frontend/package.json` and
`frontend/package-lock.json`:

- **knip `6.57.0`** — config `frontend/knip.json`; blocking issue types are
  `files`, `dependencies` and `devDependencies` (`error`), while `exports` and
  `types` are advisory (`warn`) so the 83-entry export/type baseline cannot fail
  the gate. Generated API (`src/shared/api/generated`) and dynamic test fixture
  sources (`src/test`) are ignored. Canonical command:
  `npm --prefix frontend run static:knip`. Reviewed baseline: 1 unused file
  (`frontend/src/shared/hooks/useApiError.ts`), 0 unused dependencies/devDependencies.
- **jscpd `5.4.4`** — config `frontend/.jscpd.json`; `minLines: 20`,
  `minTokens: 100`, scans `src/mkobi` and `frontend/src`, ignores generated and
  test paths. Canonical command: `npm --prefix frontend run static:jscpd`.
  Reviewed baseline: 3 clone pairs recorded by normalized jscpd fingerprint in
  the manifest — two admin dialogs (`RegistrationRequests.tsx` ↔
  `UserManagement.tsx`), an intra-file pair in `src/mkobi/core/security.py`, and
  an intra-file pair in `src/mkobi/db/repositories/ingestion_batch_repo.py`.

Clone signals are **not** proven behavioral duplicates: any new pair requires
human/agent semantic review before it may be accepted or refactored, and the
three reviewed pairs remain explicit baseline entries. The rejected tools
(`import-linter`, `vulture`, `deptry`, `pylint duplicate-code`, custom ESLint
layer rules) are not adopted. Root `package.json` toolchain
(`ts-morph`, `ts-node`, `tsx`, `js-yaml`) is outside this scope and remains the
pending tech-lead decision `R513-ROOT-NODE-TOOLCHAIN`; it is neither deleted nor
given a manifest exception.

### Fast local checks

Run `.\Makefile.ps1 uv-sync` once to install the locked Python dependencies and
`.\Makefile.ps1 fe-install` once to install frontend dependencies. Run the commands
below for edit-loop feedback without Docker, PostgreSQL, Redis or coverage.

```powershell
.\Makefile.ps1 test-fast
.\Makefile.ps1 fe-test-fast
.\Makefile.ps1 fe-test-fast src/shared/types/__tests__/enums.test.ts
```

`test-fast` runs the reviewed files for time utilities, validators, Pydantic models,
graph services and layout services, plus the pure-AST architecture/hygiene guards
(`tests/test_api_layering.py`, `tests/test_architecture_hygiene.py`).
`fe-test-fast` defaults to the shared enum tests
and accepts Vitest filename filters. An unmatched selection fails.
For changed API, database or worker contracts, start the test stack with
`.\Makefile.ps1 test-up` and use `.\Makefile.ps1 test-select <pytest-args>`.

### Advisory changed-path plan

`.\Makefile.ps1 test-shadow` converts the paths a branch changed into a small,
reviewed **selection** and prints the exact command for each one. It is advisory:
it never changes the default suite scope, and the complete gate (`test` /
`test-all`) stays a separate command the plan only names. The target's SSOT entry —
flags, selection route and the reviewed map — lives in
[`commands.md`](../../.kilo/rules/commands.md); this section covers what an
operator needs to know before trusting a run.

```powershell
.\Makefile.ps1 test-shadow --plan           # print the plan, run nothing
.\Makefile.ps1 test-shadow --base main --paths tests/test_validators.py --plan
.\Makefile.ps1 test-shadow --candidate HEAD --base origin/main
```

The first two invocations print the plan only. The last one prints the plan and
then runs each selection, stopping at the first non-zero exit and propagating that
selection's own exit code.

The plan records the candidate and its resolved **commit**, the merge base, the
changed paths (a rename contributes **both** its old and new path), the mapped
selection, the escalation reasons and the complete commands. Each selection names
its runner: `host` uses `uv run --no-sync pytest`, `container` uses the same one-shot
`test-select` invokes. The container route exists because the Windows host has no
`libmagic`: a selection whose import graph reaches `services/file_processing.py`
must run in `test-app`. Each selection also records its `env` overrides: a host
selection carries `COVERAGE_FILE` pointing at a temporary file, so a shadow run
never writes the repository's own coverage data.

#### Execution is bound to this checkout

Every Git call the plan makes runs as `git -C $PSScriptRoot`, so the plan describes,
and an executing run grades, the repository that holds `Makefile.ps1` — the shell's
current directory does not matter. The plan JSON records those inputs:
`checkout_root` (that repository), `checkout_head` (its `HEAD` commit),
`candidate_commit` (the candidate ref's commit in that repository) and
`selection_source` (`explicit` for a `--paths` plan, `reviewed-map` otherwise). A ref
name can move between the plan and the run, so the **commit**, not the ref string, is
the binding key.

`--plan` may inspect **any** ref in that checkout; it runs nothing, so it never
refuses. An executing run (without `--plan`) proves it is testing the revision it
claims before any selection starts. It refuses with **exit 3** and prints
`shadow:binding=refused`, running nothing, when:

- the directory holding `Makefile.ps1` is not inside a Git repository, or its `HEAD`
  (or the candidate) does not resolve to a commit;
- the checkout `HEAD` is not the candidate commit — a `--candidate` that names an
  older commit than `HEAD` is refused, and so is a `HEAD` that moved after the plan;
- the working tree has staged, unstaged or untracked changes outside the Git ignore
  rules. The message lists every offending path, tagged with its kind, so a refusal
  names exactly what to commit or stash.

**Operational consequence: one clean checkout, one participant.** The refusal is
checked against the whole checkout, so uncommitted work by anyone in it — a peer's
in-progress edit as much as your own, documentation included — makes `test-shadow`
refuse the entire checkout, covering every selection, not just those touching the
changed files. Treat the target as a single-participant tool: commit or stash all
work, run it alone, then resume. The refusal is deliberate — a selection grading a
tree that was never committed would report on a revision that does not exist.

The published `command` is the exact run. A host selection's line is replayable
verbatim in PowerShell: `COVERAGE_FILE` is assigned first
(`${env:COVERAGE_FILE}='…'; uv run …`) and every argument is quoted for that shell.
It carries the same `env` and `argv` the runner applies, so the printed line and the
executed one cannot drift. The former POSIX `KEY=value cmd` form is not a PowerShell
command and is no longer published.

An unresolved scope returns **`full-required`** and exits `2`, running nothing:
an unknown path, a missing merge base, an empty changed-path set, or a
cross-cutting change (`tests/conftest.py`, `tests/test_config.py`, the root
`pyproject.toml`, `uv.lock`, `Makefile.ps1` and `alembic.ini`, the root
`package.json` and `package-lock.json`, or anything under `docker/**`,
`src/mkobi/**`, `alembic/**`, `frontend/**`). Add a reviewed entry to
`$ShadowSelections` in `Makefile.ps1` when a new module earns a lane.

The exit codes are therefore: **0** the plan was printed (and, without `--plan`,
every selection succeeded), **2** unresolved scope, **3** checkout-binding refusal,
otherwise the first failing selection's own non-zero code. Hosted adoption and
representative paired outcomes are not yet evidenced, and the plan's
`evidence_status` says so.

### Complete and integration checks

Run individual selections on the host when the selected tests' prerequisites are met.

```bash
# Full suite
uv run pytest tests/

# Specific test file
uv run pytest tests/test_auth_service.py

# Verbose output
uv run pytest tests/ -v

# Specific test class
uv run pytest tests/test_auth_service.py::TestAuthService
```

The same selections go inside the container through `.\Makefile.ps1 test-select <args>`,
which forwards every argument after the target name to `pytest` unchanged.

#### Production acceptance lane

When a module needs production-equivalent runtime conditions rather than the
hermetic test stack, run it through `.\Makefile.ps1 test-acceptance <args>`. The
selection contract is the same as `test-select` (module path or pytest node id,
forwarded verbatim, no new marker), but the services are the base production
compose under the production profile: PostgreSQL 18, Redis 7.4 with
authentication, `ENV: production`, read-only root filesystems, non-root `app`
images built from the `prod` target, and the real nginx edge terminating TLS. The
runner is still the Dockerfile `test` stage; pytest is never installed into the
production image.

The lane derives a worktree-specific project, image tag and edge subnet, mints a
per-run self-signed certificate with the Git-bundled OpenSSL, publishes the edge
on Docker-assigned loopback ports, preflights the host envelope and the external
build inputs, and tears the project down after a green or a failed run. See
[Docker Guide · Production acceptance lane](../11-guides/docker.md#production-acceptance-lane)
for the composition, the prerequisites and the cleanup behaviour.

What the lane can and cannot carry is a property of the module, not of the lane:

- A module that patches configuration in process is not live-service evidence
  merely because it ran against production-shaped services.
  `tests/test_staging_capacity.py` replaces `shutil.disk_usage` with a fixed
  value, so it proves the guard's arithmetic against a constrained filesystem it
  does not actually have; it never travels through nginx or TLS.
- A module that talks to the running services through their real addresses, and
  reaches the edge by service name or by the assigned loopback port, is the shape
  the lane adds. `--scenario edge-tls` is that shape in its smallest form: an
  HTTPS request through the real ingress and a plain-HTTP redirect check.

The lane now runs the joint upload scenarios: the managed member route below and
above the multipart rollover, parser-slot saturation, the known-size and streamed
rejections on the bounded volume, and release and recovery. It runs them as
`tests/test_live_joint_upload_acceptance.py`, in the `joint-ingestion` and
`joint-ingestion-constrained` scenarios registered for it; which configuration
proves what is set out in [Verification levels](#verification-levels). What
remains task 282's own acceptance is the joint release gate, not the scenarios:
it assembles the evidence from all four of its verification steps, records the
fixture identity, the revisions, the reserve value and the receipts, and passes
the gate.

The canonical gate is `.\Makefile.ps1 test`, and it runs the suite inside the
`test-app` container. That service bind-mounts `src/`, `tests/` and `docker/` from
the working tree — so the gate grades the files you just edited and a test-side change
is graded without an image rebuild. The mounts are writes-through: any stray artefact a
test leaves behind in `src/` or `tests/` can appear on the host. Beside those, the
service mounts the committed `.ai`, `.agents`, `.github` and `.kilo` trees read-only,
because the planning suites execute
`.agents/skills/implement-multiple-tasks/scripts/check_task_move.py` through the
container's interpreter, the in-container roadmap check grades Markdown links into
`.github/workflows/ci.yml` and `.kilo/rules/commands.md`, and `.dockerignore` excludes
all four trees; the agent-entry documentation check also strips a Markdown target's
`#fragment` before it resolves the path, so an anchored link such as
`docs/00-overview/development-process.md#objective-lifecycle` resolves to the file the
anchor names. See [Docker Guide](../11-guides/docker.md#testing) for the stack.

The managed-batch delivery tests pin one timing rule: the broker `job_timeout` a batch
is delivered with is its admitted execution duration as an exact whole second, clamped
to the batch's remaining persisted lifetime and never a second longer. A reader who
changes `_deliver`'s conversion keeps that rule — truncating shortens an admitted
`2400` s to `2399` s, and a bare ceiling lengthens it to `2401` s when the monotonic
sum rounds up.

Both full-suite entry points measure the same thing. `.\Makefile.ps1 test` and
`.\Makefile.ps1 test-all` run the complete suite with
`--cov=src/mkobi --cov-report=term-missing`; the threshold is the single
`[tool.coverage.report] fail_under = 65` in `pyproject.toml`. No `--cov-fail-under`
option sits in `addopts`, so configuration is the only authority and both targets pass
or fail against the same population. Coverage data lives under `/tmp` in the one-shot
container, and `test-fresh` inherits the same covered run through `test`.

The partial entry points stay uncovered unless the caller asks. `test-fast` passes
`--no-cov`; `test-select` forwards every argument verbatim and collects no coverage
unless the caller supplies `--cov`. A selected report is opt-in and must disable the
floor, because one module cannot reach 65 percent:

```powershell
.\Makefile.ps1 test-select tests/test_time_utils.py --cov=src/mkobi --cov-report=term-missing --cov-fail-under=0
```

The explicit `0` disables the floor for that partial population; the run is a report,
not a gate. A focused `--cov` invocation without `--cov-fail-under=0` is expected to
fail the floor and is not a passing check.

`tests/test_harness_smoke.py` is the infrastructure smoke for the documented covered
path: it exercises session setup, the migrated schema and one query under
`--cov=src/mkobi` and asserts nothing about production behaviour. Module-only
instrumentation (`--cov=mkobi.<module>`) is a diagnostic, not a supported mode: its
native mechanism is unverified and no gate uses it.

For complete candidate verification, the reviewer records the exact revision,
commands, results and skips. Run `.\Makefile.ps1 check` for lint, typecheck, frontend
lint and tests, the production frontend build (`tsc -b && vite build`) and migration
drift; it covers the build itself, so no separate `npm --prefix frontend run build`
step is needed. Run separate platform or release checks when the candidate requires
them. Theiss task 059 retains its own candidate-specific evidence.

`check` deliberately excludes the full Python suite: `.\Makefile.ps1 test` and
`test-all` are the covered complete-suite entry points, and the two are separate
gates. The `worktree-finish` gate runs both `check` and the full Python `test`
on the rebased tip. On the default-branch path (pull-request preparation) it
fetches `origin`, rebases onto the fetched remote default branch, runs the gate
on the rebased tip, records readiness evidence outside the worktree
(`refs/mkobi/ready/*`, `.ai/tmp/worktree-readiness-evidence/`) and keeps the
worktree and its stacks; no local branch moves, and the Product Owner pushes
the branch and opens the pull request (`D-17-2`). After the pull request
merged, the explicit `worktree-close` step fetches `origin`, proves the source
tip is contained in the fetched remote default branch (`merge-proof`, exit 17)
and only then runs the guarded `fullclean` (exit 15, retry once); its `handoff`
stage queries the remote branch with `git ls-remote` and fails the `handoff`
stage with exit 18 when that query fails, without claiming it absent. On the
local-target path the gate still runs before the local target fast-forwards
(`D-17-1`). The gate takes ~30+ minutes and a cut-off run is not a pass. An
already-contained source on the default-branch path skips the gate and readiness
record and names `worktree-close`; an already-ancestor source on the local-target
path does not move the target and skips the gate.

### Windows host-contract lane

Six Makefile contract modules are host-native: `tests/test_makefile_cleanup_isolation.py`,
`tests/test_makefile_dev_env_guard.py`, `tests/test_makefile_test_shadow.py`,
`tests/test_makefile_worktree_finish_gate.py`,
`tests/test_makefile_worktree_isolation.py` and
`tests/test_makefile_worktree_provisioning.py`. They need pwsh 7 and a real git
checkout; the shadow module writes a Windows `.cmd` uv recorder, the cleanup and
finish-gate modules put recording fake `docker`/`git-wt`/`pwsh` `.cmd` wrappers ahead
of the real tools, and the `test-app` image has neither pwsh nor `.git`, so inside the
container they report skips and exit zero. The CI job `ci-host-contracts` runs on
`windows-latest` with job-level `shell: pwsh` and the locked uv environment. It
computes the expected count with `--collect-only`, then requires
`passed == collected > 0` and refuses any skip; the baseline split is
21 (cleanup) / 16 (dev-env guard) / 24 (shadow) / 44 (finish gate) /
46 (worktree isolation) / 15 (provisioning), 166 in total.

The job is required by the live `in-required-ci` ruleset (`30135882`), a
repository ruleset setting outside the workflow file: a workflow-only change
can make the job exist and fail honestly, not block merges. The container suite
remains the backend product gate; this job is the host contract gate. Run the
same six modules locally with `uv run --no-sync pytest -q --no-cov <six modules>`
when a change touches `Makefile.ps1`, the worktree helpers or the shadow plan.

**Frontend concurrency is bounded to fit memory-constrained hosts.**
`frontend/vite.config.ts` sets `test.maxWorkers` to
`Number(process.env.VITEST_MAX_WORKERS) || 4`. Vitest 4 defaults to `pool: 'forks'` with
`maxWorkers = availableParallelism - 1`, so an unmodified run puts one fork worker per
spare CPU (15 on this 16-CPU host), each a separate Node process with its own jsdom and
module graph (~250 MB at four workers, extrapolating to ~3.3-3.9 GB at fifteen). That
peak exceeds the free RAM of a host whose Docker VM is capped near 4 GB, so an
unbounded run is the largest **latent memory risk** for the pre-merge `fe-test`
gate. (The gate failure actually observed during task 253 was a separate,
deterministic Poppler `PATH` flake — Git's Xpdf `pdftotext` — fixed by task 255,
not memory pressure.) Pinning the pool to four keeps the full coverage gate well
inside an estimated ~1-2 GB. The bound is **concurrency-only**: it changes no
assertion, no coverage threshold and no per-case timeout. Export `VITEST_MAX_WORKERS` to
raise (or lower) it when the host has more (or less) headroom; the value is read at config
load, so it applies to `npm test`, `npm run test:watch` and every Makefile path that runs
Vitest.

**Frontend test timeouts are layered, with no global default.** `frontend/vite.config.ts`
deliberately sets no `testTimeout`: a global default would shadow the per-case values and
make the effective budget unreadable. Each budget lives at its own site:

- **Per case** — the numeric last argument of `it`/`test` (or the `{ timeout }` option of
  `it.each`): `80_000` (`CONTENDED_INTERACTION_TIMEOUT_MS`) for the CPU-contended
  managed-dashboard view interactions, and `15_000` (`CALENDAR_INTERACTION_TIMEOUT_MS`)
  for the dashboard filter calendar. A per-case value **overrides** the enclosing
  `describe` budget, so a case may carry a longer or a shorter one.
- **Per file** — `const SUITE_TIMEOUT_MS` passed as `describe('…', { timeout: … })`. It
  is additive only as a raise: the file default applies to every case that carries no
  value of its own, and a case value still wins. Budget the files measured as slow in the
  parallel gate (`8_000` where the in-gate maximum is ~3.6× the standalone one).
- **No global default** — Vitest's own 5 s applies to everything else. A case that can
  realistically exceed 5 s gets a measured budget at its site: measure it in the full
  `fe-test` gate (73 files in parallel, roughly 3× single-file contention), not in
  isolation, and record the measurement beside the constant.

A host-side `uv run pytest` is no longer excluded for safety reasons: each process
owns its own test database, so a host run and a container run — or two host runs — can
no longer drop each other's database. It is still not the gate, and it is not available
for every module:

- For service-backed tests, bring up the test stack (`.\Makefile.ps1 test-up`). `tests/conftest.py`
  points a host run at the `test-db` container's published port,
  `localhost:${TEST_DB_HOST_PORT:-15434}`. An explicit `DATABASE__PORT` always
  wins over that resolution.
- The test image installs `libmagic1`, which the Windows host does not have, so any
  module whose import graph reaches `src/mkobi/services/file_processing.py` (which
  imports `magic`) fails at collection with
  `ImportError: failed to find libmagic`. Modules that do not reach it run on the host,
  database-backed ones included.
- `libmagic1` is one reason the **installed-release harness** is a Linux-only path: it
  runs in the documented Linux shell and test container, never on the Windows host.
  Ordinary test selection (`.\Makefile.ps1 test`, `.\Makefile.ps1 test-select`) never
  runs it, because `addopts` deselects the `release` marker; only the explicit,
  opt-in offline release run below does. See
  [Installed release acceptance is explicit](#installed-release-acceptance-is-explicit).

## PostgreSQL 18 production-parity lane

The suite and every `test-*` target run on the PostgreSQL 19 test stack. The
production database coordinate is graded separately by `ci-postgresql18-parity`,
which uses `docker/docker-compose.parity.yml`:

- The database image is the **production digest**,
  `postgres:18-bookworm@sha256:3725f4e2499eef5134592b3b4ab79a543ed7f8e533b05b5b637af926630f6650`,
  with the production `command` (`max_connections=100`,
  `superuser_reserved_connections=3`) and the production init scripts.
- Its cluster is a **tmpfs mount**, not a named volume. The lane cannot reuse
  `postgres_data`, `test_postgres19_data` or any other existing volume, and the
  teardown leaves no data behind.
- The job reads both settings back from the running server, proves the server is
  the 18 major, runs `alembic upgrade head` with the same command as the
  production `migrate` service, and then connects with the **locked** asyncpg
  driver to run a basic query and read `alembic_version`.
- It does not start the application or publish a port; the migration carrier
  reaches the database over the project's private network.

Run the same lane locally (it builds the `test` stage as the migration carrier,
because that stage installs the frozen lock):

```bash
# 1. Start the disposable PostgreSQL 18 cluster and wait for healthy.
docker compose -p mkobi-pg18-parity -f docker/docker-compose.parity.yml \
  up -d --wait --wait-timeout 120 parity-db

# 2. Read the two ceiling values from the server.
docker compose -p mkobi-pg18-parity -f docker/docker-compose.parity.yml \
  exec -T parity-db psql -U postgres -d bidb -tAc "SHOW max_connections"
docker compose -p mkobi-pg18-parity -f docker/docker-compose.parity.yml \
  exec -T parity-db psql -U postgres -d bidb -tAc "SHOW superuser_reserved_connections"

# 3. Apply the Alembic chain, then run the locked asyncpg smoke.
docker compose -p mkobi-pg18-parity -f docker/docker-compose.parity.yml \
  run --rm --no-deps parity-migrate
docker compose -p mkobi-pg18-parity -f docker/docker-compose.parity.yml \
  run --rm --no-deps -T parity-migrate python - <<'PY'
import asyncio
import os

import asyncpg


async def main() -> None:
    connection = await asyncpg.connect(
        host=os.environ["DATABASE__HOST"],
        port=int(os.environ["DATABASE__PORT"]),
        user=os.environ["DATABASE__USER"],
        password=os.environ["DATABASE__PASSWORD"],
        database=os.environ["DATABASE__DBNAME"],
        timeout=15,
    )
    try:
        revision = await connection.fetchval("SELECT version_num FROM alembic_version")
        print(f"asyncpg {asyncpg.__version__} alembic={revision}")
        assert await connection.fetchval("SHOW max_connections") == "100"
        assert revision
    finally:
        await connection.close()


asyncio.run(main())
PY

# 4. Remove containers, network and the tmpfs cluster.
docker compose -p mkobi-pg18-parity -f docker/docker-compose.parity.yml \
  down -v --remove-orphans
```

The lane is evidence, not a second suite: it changes no test selection, no
coverage floor and no image pin. `asyncpg` stays at the `uv.lock` resolution
(0.32.0), and changing the asyncpg or image pin remains gated on the scoped
smoke in plan 09.

## Hosted performance qualification lane

PERF-03 / OBJ-032 and PERF-04 / OBJ-033 have one Product Owner-owned
qualification lane. The binding authority and scope are the
[519 PO decision](../../.ai/research/519-po-capacity-decision.md) and its
2026-12-20 correction for the manual lane (task 520), and the Product Owner
final decision of 2026-12-21 (`R513-SCHEDULE-AUTHORITY`, task 522) for the
approved scheduled/release authority: the **corrected revision alone** runs on
a standard GitHub-hosted `ubuntu-24.04` runner after a short suitability check,
started through manual `workflow_dispatch` on an approved revision (pre-release
check) or the approved weekly schedule (Monday **06:17 UTC**, cron
`17 6 * * 1`). There is no push, pull request or release trigger, no automatic
expensive run, no dedicated/self-hosted runner, no workflow dispatch through
`GH_READ_TOKEN` and no retry loop. Agents never push, dispatch or rerun hosted
jobs; read-only evidence retrieval belongs to task 521 and the
[agent verification playbook](../99-reference/agent-verification-playbook.md).

The lane is deliberately small and reusable by task 515: the regression
comparison suite owns multi-revision comparison, not this workflow. Task 520
provides the lane and its bounded synthetic suitability smoke; task 522 adds
the approved scheduled/release trigger without a new workflow file; task 510
owns the approved 60-90 minute first-stage campaign and harness. Full-matrix
and 10x/30 s capacity claims remain unauthorized, and an unmet target is
reported, never tuned away. The 200 ms p95 filter target, OBJ-011/C1 10x/30 s
requirement, OBJ-011/C2 exact cardinality refusal and task 362's block are
unchanged.

### Scheduled/release qualification versus the PR lane

The scheduled/release lane (task 522, `performance-qualification.yml`) and the
bounded PR assurance gates (task 516, `ci.yml`) share the single callable
runner [`.ai/tools/qualification_runner.py`](../../.ai/tools/qualification_runner.py),
the approved manifest and the protected reference (`PERF-R15`); there is no
separate periodic-testing framework.

| Lane | Trigger | Scope/envelope | Budget | Retention |
| --- | --- | --- | --- | --- |
| Bounded PR assurance (`ci-assurance-performance`) | `pull_request` (+ `workflow_dispatch`) | `pr_bounded`: `baseline_1x`/`read_3x` matched base+candidate arms, at most 1 confirmation rerun | 15-minute job, scratch <= 3 GiB | 7 days |
| Scheduled/release qualification (`performance-qualification`) | Weekly Monday 06:17 UTC schedule + manual `workflow_dispatch` on an approved revision | Only the five previously approved first-stage scenarios (`baseline_1x`, `read_3x`, `fresh`, `append`, `concurrent_load`) on the approved manifest, standard `ubuntu-24.04` hosted runner | 120-minute workflow timeout, measurement at most 90 minutes (5400 s manifest budget) | 30 days for small sanitized reports, 7 days for bulky artifacts (the approved lane produces no bulky artifact today) |

The scheduled/release lane keeps the existing testing mechanism and the
reliable protected baseline: it does not create a separate framework, expand
the matrix, run heavier cells without explicit Product Owner approval or
update the baseline automatically; the PR-lane 7-day retention is unchanged.
An unavailable, inconclusive, missed, skipped, failed, cancelled or wrong-SHA
run is never a pass. GitHub automatically disables a schedule after 60 days of
repository inactivity on public repositories; this repository is public.

**Owner, notification and re-entry.** The owner is the **Maintainer**, with
verification that they actually receive the failure notifications; a missed
notification is an owned gap, not a pass. Periodic and manual failures are
re-entered by the Maintainer/Product Owner through a documented manual
`workflow_dispatch` on an approved revision with the exact `revision_sha` and
`manifest_path`, followed by read-only 521 evidence retrieval at the matching
repository, workflow, event, exact SHA, run ID, attempt and artifact digest.
Hosted scheduled/manual runs exist only after the Product Owner merges the
reviewed workflow to the default branch and acts on `R513-HOSTED-ACTIONS`;
until then the absence of hosted scheduled/manual evidence is a visible
acceptance blocker and is never substituted by local tests or claimed as
hosted success.

### Workflow, trigger and inputs

The workflow is [performance-qualification.yml](../../.github/workflows/performance-qualification.yml):

- **Trigger:** the preserved manual `workflow_dispatch` and the approved weekly
  `schedule` (Monday 06:17 UTC, cron `17 6 * * 1`; the 17-minute offset avoids
  the GitHub Actions top-of-hour load warning). Manual inputs are `mode`
  (`smoke` by default, or `first-stage`), an exact 40-character lowercase
  `revision_sha` that must equal the dispatched `GITHUB_SHA`, and
  `manifest_path` (repo-relative, first-stage only; empty for smoke). The
  scheduled run accepts no inputs and always runs `first-stage` on the
  approved manifest
  `tests/dashboard_packages/fixtures/qualification-first-stage.manifest.yml`
  from the default-branch ref `refs/heads/main` at `GITHUB_SHA`. Invalid
  event, mode, SHA, ref or manifest shape is rejected before checkout or tool
  setup. Raw dispatch inputs are read from the workflow event payload inside
  the validator, never interpolated into step environment or commands; only
  validated values (including the declared `manual_dispatch` or `schedule`
  lane identity and lane ref) are emitted as step outputs and consumed by
  checkout, suitability, run, cleanup and artifact naming. The validator also
  generates a fresh 64-hex per-invocation random token and emits it as a
  validated output passed to `suitability`, `run` and `cleanup`; the uploaded
  `dispatch.json` then carries only bounded error codes/messages, boolean
  validation checks and the generated token, never rejected raw input values.
  For `first-stage`, the validated manifest path is passed to both
  `suitability` and `run`.
- **Runner and permissions:** `ubuntu-24.04`, workflow-level
  `permissions: contents: read`, pinned action SHAs copied from `ci.yml`,
  `persist-credentials: false` on every checkout, a bounded `concurrency`
  group with no cancellation (serialized heavyweight measurements) and a
  120-minute job timeout with the measurement itself at most 90 minutes
  (5400 s manifest budget) plus setup and cleanup overhead.
- **Revision identity:** separate checkouts provide the workflow runner, a
  disposable candidate origin pinned to the validated `revision_sha`, and (on
  first-stage) a disposable base origin pinned to the immutable baseline
  revision recorded in the verified protected reference provenance
  (`measured_reference.candidate_revision`; currently
  `20d87c24c1514b983c980ddde2b84096f77176e6`). No operator input selects or
  guesses the base. Each origin HEAD is verified against its requested SHA
  before any process starts, and the first-stage run invokes the shared 515
  comparison with `first_stage_approved` rather than a single-revision check.
  The protected reference identity, content digest, recorded provenance and
  linked manifest digest are verified; the binding records base/candidate/
  workflow SHAs, lane/event/ref, manifest path+digest and run/attempt. Missing,
  mismatched or unverifiable provenance/base/manifest/arm binding fails closed
  before a pass. A first-stage manifest path is resolved in each exact
  checkout; the manifest does **not** embed its own commit SHA, and run
  evidence binds the checked-out revision SHA, `manifest_path` and the
  manifest file's SHA-256 digest. `mode=smoke` keeps its existing
  single-revision suitability smoke with no comparison. No deploy side effect
  or production mutation exists.
- **Artifacts and outcomes:** a single always-uploaded artifact holds only the
  sanitized small reports `dispatch.json`, `reference-binding.json` (first-stage),
  `suitability.json`, `result.json` and per-namespace `cleanup*.json`, retained
  **30 days** on this scheduled/release lane; bulky artifacts (none produced by
  the approved lane today) stay within the **7-day** cap. First-stage
  `result.json` is the combined `mkobi.performance-regression-report/v1` with
  distinct top-level `regression_verdict` and `target_verdict`, the bound
  `reference_binding`, and `qualification_evidence` retaining each arm's
  per-cell `metrics.targets`, exact oracles, noise/uncertainty and cleanup
  proof; the shared runner-result schema remains for smoke. No credential, raw
  response body, private dataset or `.env` file enters an artifact. Every arm
  namespace is cleaned on every exit path and a failed cleanup proof or
  unproved evidence fails the run.

### Canonical runner and exit contract

[qualification_runner.py](../../.ai/tools/qualification_runner.py) is the one
canonical callable runner used by the workflow and local reproduction. It has
three subcommands: `suitability`, `run` and `cleanup`. Its exit codes are `0`
passed, `1` cell/oracle/cleanup/noise failure, `2` unavailable or unsuitable
(prerequisites, envelope, runner policy, revision identity or production
parity refused), `3` usage/manifest validation error and `4` blocked on a
specific missing input owned by another task (for example a 510-owned
first-stage scenario).

When the workflow supplies the saved suitability report to `run --suitability`,
the run path does not trust it implicitly: before either the smoke or
first-stage executor starts, it applies the same live hosted-runner and
dispatch eligibility checks as fresh suitability (runner class/environment,
OS/architecture/image, workflow, event, run identity, repository and ref,
including rejecting a live self-hosted runner), re-verifies the current
dispatch SHA (`GITHUB_SHA`) against the exact requested revision, and checks
that each supplied checkout path is its own Git checkout/worktree root
(`git rev-parse --show-toplevel` must equal that path, so a nested plain
directory cannot inherit its parent repository's HEAD) before comparing both
checkout heads. The report's workflow revision, runner policy/class, workflow
name, run ID, run attempt, event, ref, SHA and repository must also match the
current run. A stale, mismatched or malformed report fails closed with exit
`2` and a structured unavailable result before any executor or manifest loader
runs. Rejected identity evidence is sanitized to fixed check labels, booleans
and failure codes without embedding the supplied report or raw identity
values; fresh Git HEAD/identity diagnostics are likewise fixed-label, fresh
`run` refusals omit raw suitability content, and standalone suitability
refusals keep only fixed check labels/booleans, budget/resource numbers and
static failure details (no raw env, Compose parity or rejected values).
Report loading reads at most 2 MiB + 1 byte before rejecting an oversized
report, enforces a 64-level depth bound, a 512-decimal-digit integer bound
(below Python's minimum configurable 640-digit int-string limit, including
sign margin) and expanded-byte/node budgets on the full retained document
(including extra fields) before identity checks or execution, and stores
bounded static `error_code` values for missing, unreadable, over-size,
too-deep, invalid-UTF-8, invalid or non-finite JSON (including decoder
recursion and integer-conversion-limit failures), non-object and schema
failures. Every nested mapping that execution consumes (`resources.disk`
probes and memory/CPU, budgets, production-parity limits/deviations/declared
image and limit mappings, runner, github, revisions, tools, checks and
failures) is type-validated first; declared image entries are strings,
declared service limits are finite `cpus` numbers with integer `memory_bytes`,
and unknown keys in those maps are refused. Schema and validation diagnostics
use fixed field labels/indices and never echo rejected report, manifest or
scenario keys or values; parity parser diagnostics are static as well.
First-stage manifests are read at most 512 KiB + 1, parsed with
non-finite/overflow rejection, the same depth/integer/expanded-size bounds and
metadata-error handling, and restricted to a strict JSON-compatible YAML
subset: anchors, aliases and any merge tag/plain merge key (`<<`) on any
scalar, sequence, mapping or key are rejected from the event stream before
construction, so expansion bombs cannot form. Retained manifest contribution
is prechecked against a bounded pretty-serialized size, and the result writer
streams rendering against the strict encoded-byte cap (including final newline
and line-ending translation) instead of producing a full oversized pretty
document. An oversized/unserializable result falls back to a bounded compact
artifact preserving all cell statuses and detailed cleanup/evidence categories
(database, Compose, filesystem, disk history and owned-scratch accounting)
with deterministic `truncated_fields` labeling; non-string writer keys are
converted to bounded static labels before sorting that field list, just as
retained values are sanitized, so mixed key types cannot abort the fallback.
Non-finite parsed timing and metric samples are converted to typed unavailable
labels at ingestion, and the compact fallback JSON-sanitizes preserved
evidence (replacing non-finite or unsupported values with typed labels and
marking the affected fields) so no evidence category is silently dropped. All
parsed numeric metrics and settings (PostgreSQL execution timing, settings
and correctness counters, Docker inspect CPU/memory limits, resident-memory
stats, disposable database size, Redis queue depth, disk counters, Compose
memory/CPU declarations and host memory/proc-stat counters) validate types,
signs, exact integer values and bounded magnitudes before conversion.
Compose memory declarations parse exact integer bytes from decimal/unit text
without float rounding (a fractional byte value such as
`1073741824.00000001B` is rejected), resident-memory rejects negative or
negative-zero values such as `-1e-320B`, and timing samples are bounded by the
declared one-hour `MAX_TIMING_SAMPLE_MS` maximum so excess finite samples are
labeled `timing_sample_out_of_range` rather than accepted. Disk counters must
be internally consistent (positive total, free/used not above total and
free+used not above total) or become typed unavailable samples. Non-finite,
negative, fractional where an integer is expected and out-of-range values
become typed unavailable reasons with labels, no value is silently truncated,
and an unavailable disk reading still records its failing disk sample before
failing closed and running cleanup. Derived timing statistics/drift are
guarded against overflow and non-finite values so remaining stages and the
final disk sample still run with explicit reason labels. All JSON serialization
forbids raw `NaN`/`Infinity`. Owned-scratch accounting traverses directories
with propagating `os.scandir` enumeration and direct stat checks; any
enumeration or metadata failure is typed unavailable and fails the disk
allowance sample closed at that stage while retaining prior samples, teardown
evidence and cleanup proof.
Both modes track per-path ownership at each exclusive acquisition and remove
only paths actually acquired by the invocation: a pre-existing run/secret/env
namespace fails structured without using or removing pre-existing paths, while
competing directories appearing between the absence check and exclusive
`mkdir` are left untouched. Each acquired namespace directory (`run_dir`,
`staging_dir`, `secret_dir`) receives its own ownership marker carrying the
run key, run id/attempt, workflow SHA, per-invocation token and owner token at
acquisition. Every removal path - smoke finalizer, first-stage partial-setup
cleanup, project cleanup and the fallback cleanup command - calls the same
marker-checked removal primitive, which re-verifies the current path marker
against the current invocation token immediately before deleting any contents
or marker. A path replaced by another invocation/token (during Compose teardown
or partial-setup cleanup) is preserved and reported in `kept_paths`,
`ownership_checks` and `ownership_conflicts`; smoke cleanup fails closed rather
than reporting passed, and the competitor sentinel is never deleted. If an
owned parent has an unowned child path (such as a competing `staging`
directory that failed exclusive acquisition), the parent is left in place
rather than recursively removed, the conflict is reported and the competitor
survives. Partial setup failures remove only invocation-owned paths even when
Docker absence probes are unavailable. A scenario-start flag is set only after
the context file is written and every pre-launch operation including the start
clock read; a confirmed pre-spawn launch failure (`FileNotFoundError`) is
distinguished from ambiguous outcomes such as timeout or post-spawn `OSError`,
so confirmed launch failure uses local ownership cleanup with no Docker
cleanup calls while ambiguous outcomes retain the existing Docker/retention
path. The fallback cleanup command verifies markers against the current
invocation and re-verifies each path at removal time, and its stdout summary
reports the same final ownership value as the artifact after rechecks. The
workflow cleanup step enters only when a non-empty token and marker are
present. A marker is unlinked only after all non-marker contents
(env/secret/scratch) are confirmed removed; if any such removal fails the
marker is left untouched and present, and results report
`ownership_marker_present` and whether retry proof actually survived. Owned
path removal failures with matching markers (including owned `staging_dir`
unlink failures) remain retryable: they are recorded as failures and block
parent removal but are not `ownership_conflicts`, report
`preserved_for_cleanup_retry: true` with the marker-retained retry reason, and
a retry succeeds. Genuine ownership conflicts (mismatch/unowned/not-owned or
metadata unavailable) remain conflicts with false retry proof and are
preserved untouched. A normal run whose Compose teardown or scratch removal
was unproved retains retry proof with the env/secret state and the fallback
retry still works; a second invocation with the same run id/attempt but a
different token is refused.
Scenario result files are read at most 1 MiB + 1, parsed with non-finite
rejection and the same depth/integer/expanded bounds before any payload is
accepted; payload keys are ignored unless schema, cell and status checks
match. Metadata access, cleanup/teardown metadata and subprocess output
decoding use structured results (bytes are captured and decoded strictly in
the parent); a malformed manifest returns structured invalid evidence while a
malformed scenario result fails the cell with cleanup evidence. Output-path
resolution failures emit `output_path_unresolved`; parser/bootstrap default
path errors emit bounded static failures without traceback; parser errors emit
fixed static diagnostics without echoing unknown options; remaining unexpected
filesystem or handler exceptions have a top-level structured boundary
(`filesystem_error`/`unexpected_error`) using a guarded direct failure emitter
independent of the shared result writer, with bounded artifact and nonzero
exit. First-stage local setup runs inside cleanup `try/finally` so partial
setup failures remove created files/dirs and retain cleanup evidence. The
standalone suitability summary reports `output_written: false` for writer
failure. Result, manifest and context JSON serialization forbids non-finite
tokens. Dispatch validation and the runner share the same raw input length
bounds (mode 64, revision 4096, manifest 4096 raw / 1024 trimmed, invocation
token 1024 raw with a strict 64-character lowercase hex value) applied before
trimming; an explicit invocation-token argument is validated raw before any
trim or environment fallback, so oversized or whitespace-only explicit values
are invalid rather than silently falling back. Both also share one
manifest-path rule: a bounded relative POSIX
`.json`/`.yaml`/`.yml` path with ordinary non-hidden segments and a non-empty
filename stem; paths such as `manifests/.yaml` are rejected by both.

The suitability step records, before any service runs:

- runner image/class (`RUNNER_ENVIRONMENT`, `ImageOS`, `ImageVersion`, OS,
  architecture), CPU count and total/available memory;
- **observed usable disk after setup** on both the scratch filesystem and the
  Docker data-root filesystem (from `docker info --format
  '{{.DockerRootDir}}'`), and the derived scratch budget. The runner reserves
  6 GiB free on each measured filesystem, requires 1 GiB minimum scratch and
  caps scratch at 3 GiB, with the effective budget
  `min(3 GiB, measured free floor - 6 GiB)`. It fails closed with the measured
  and required values when either filesystem cannot fit or the hosted Docker
  data-root probe is unavailable; unavailable values are typed, never
  invented. The rejected 20 GiB free-space floor and 10 GiB temporary storage
  proposal are not used;
- Docker server and Compose versions, Git, Python and (when present) uv;
- the exact revision, workflow SHA, `github.workflow`, `github.run_id`,
  `github.run_attempt`, event, ref and repository;
- production parity: the production PostgreSQL 18 image digest
  (`postgres:18-bookworm@sha256:3725f4e2…`), Redis 7.4 digest
  (`redis:7.4-alpine@sha256:858f009f…`) and the declared db/app/rq-worker/redis
  limits (db 1 CPU / 1 GiB, app 1 CPU / 1 GiB, worker 0.5 CPU / 512 MiB,
  Redis 0.5 CPU / 256 MiB) parsed from
  [docker-compose.yml](../../docker/docker-compose.yml). The disposable
  [docker-compose.qualification.yml](../../docker/docker-compose.qualification.yml)
  override only redirects secret mounts to a run-scoped synthetic directory
  and adds ownership labels; it never changes an image pin, build target or
  resource limit. On `manual_dispatch` and same-revision runs the origin's
  `docker/docker-compose.yml` must match the workflow checkout byte for byte.
  On a declared matched cross-revision `pull_request` lane (where the arm's
  declared revision differs from the workflow-checkout revision, for example
  the base arm origin at the PR base revision while the workflow checkout is
  the PR merge revision) the origin compose is verified independently against
  the same approved image pins and declared db/app/rq-worker/redis limits, and
  the origin's `docker/docker-compose.qualification.yml` must preserve image,
  build, deploy, `mem_limit` and `memswap_limit` keys; non-pin environment
  entries such as `APP__REVISION` may differ from the workflow checkout on that
  lane. Missing or unparseable origin compose or override fails closed with a
  typed static reason, and any changed approved image pin or resource limit on
  either side fails closed on every lane.

### Bounded smoke

`--mode smoke` is a bounded synthetic suitability smoke, not a capacity
measurement. It opens one run-scoped namespace per run
(`mkobi-qual-<run_key>`, database `qual_<run_key>`, queue `qual_<run_key>`,
owned staging and synthetic secret directories), starts only the pinned
production `db` and `redis` services with their production limits, and
records the honest deviation that `app`, `migrate`, `rq-worker`,
`queue-metrics` and `nginx` are not started (their production limits are
verified from compose). It:

1. verifies PostgreSQL reports the 18 major, `max_connections=100` and
   `superuser_reserved_connections=3`, and that both containers' observed
   CPU/memory limits equal production;
2. creates and seeds a 2,000-row synthetic table, checks the exact count/sum
   correctness oracle, and runs refusal controls (PostgreSQL division-by-zero
   and wrong Redis authentication) that must be refused;
3. records 2 warm-up and 7 measured `EXPLAIN (ANALYZE, FORMAT JSON)` execution
   samples with nearest-rank p95, median, spread and half-to-half A/A drift;
4. applies the declared noise-rejection rule from the 519 decision: a
   comparison is rejected when A/A median or host duty-cycle drift exceeds
   **5 %**. A two-window host duty-cycle probe is recorded when `/proc/stat`
   is available; a shared runner is never assumed quiet, and smoke timings are
   never capacity evidence;
5. samples both filesystems before pulls, after image pulls, after services
   start, after the seed and at the end; records post-pull free space,
   minimum free bytes, peak used bytes, owned-scratch high-water and the
   effective scratch budget incrementally in `metrics.storage`, so a failed
   smoke keeps every sample, allowance and reserve value measured up to the
   abort beside its failure reason. It stops before starting services when a
   measured filesystem falls below the 6 GiB reserve, headroom falls below the
   1 GiB minimum, or owned scratch exceeds the measured allowance, and records
   the exact failure; unavailable values are typed, never invented;
6. records queue depth, disposable database size, one-shot `docker stats`
   residency and scratch bytes; unavailable values are typed, never invented;
7. drops the disposable database, runs `docker compose down -v
   --remove-orphans`, proves by project-label filters that no container,
   volume or network remains, removes the run scratch and synthetic secret
   directory, and fails the run if any cleanup proof fails. If Compose absence
   is unproved, the runner retains the run-scoped env file, synthetic secret
   directory and invocation ownership marker so the workflow's always-cleanup
   step - entering only when a non-empty invocation token and marker are
   present - can verify ownership for this invocation, make another teardown
   attempt and prove absence instead of skipping missing state; an unowned,
   mismatched or differently tokened namespace is refused without touching
   pre-existing resources. The ownership marker is unlinked only after all
   owned env/secret/scratch contents are confirmed removed; a partial removal
   failure leaves the marker untouched and reports whether retry proof
   survived, and per-path ownership is re-verified at each removal so a
   competing directory that appears during teardown is preserved.

Synthetic credentials are generated per run and written only to run-scoped
files; the result JSON and stdout never contain their values. The host secret
directory is private (`0700`); the two read-only Redis bind-mount files
(`redis.conf` and `redis_password`) are written container-readable (`0644`)
because the Redis 7.4 Alpine entrypoint drops to the `redis` user and the
non-root app/worker identity reads the mounted raw password.

### First-stage mode contract (task 510)

`--mode first-stage` validates a pinned manifest from the disposable origin
before running any cell. The manifest uses
`schema_version: mkobi.qualification-manifest/v1`, `mode: first-stage`,
`budget_seconds` in the approved **3600-5400** second range, a non-empty
`recipe` with a full SHA-256, and exactly the five approved cells with their
kinds: `baseline_1x` (read), `read_3x` (read), `fresh` (publication),
`append` (publication) and `concurrent_load` (concurrency). Any extra cell
(such as 10x, soak, export or a Cartesian matrix), an unapproved budget or an
embedded `revision_sha` field is refused with exit `3`: a committed manifest
cannot carry its own final commit ID. Run evidence instead binds the exact
checked-out revision SHA, `manifest_path` and the manifest file SHA-256.

The validated first-stage manifest path is passed to the suitability step and
the run step, so suitability reaches its probes instead of failing request
validation; the run step validates the manifest contract before executing a
cell. A cell may declare a bounded `scenario` command (argv list and optional
`timeout_seconds`). The runner supplies a run-scoped context that includes the
manifest path/digest and the **derived disk allowance** (reserve, minimum and
maximum scratch, measured free floor, scratch budget and measured filesystem
probes) plus matching context-bound environment variables, enforces the
remaining wall budget, validates the sanitized `mkobi.qualification-cell/v1`
result and proves cleanup. Task 510 enforces the measured disk allowance
inside its cells. A valid manifest whose cells have no scenario command
reports each cell as a specific `blocked` entry (exit `4`, owner `510`); a
missing manifest is likewise a `manifest_missing` blocker for 510. Task 520
does not implement or run a campaign, does not use retired legacy routes, and
makes no 10x/30 s claim.

### First-stage implementation (task 510)

Task 510 supplies the durable first-stage artifacts and the injectable scenario
harness. They are test fixtures, not production code:

- **Manifest:** `tests/dashboard_packages/fixtures/qualification-first-stage.manifest.yml`
  (`schema_version: mkobi.qualification-manifest/v1`, `mode: first-stage`,
  `budget_seconds: 5400`, recipe name `theiss-first-stage-synthetic-v1` and
  recipe SHA-256 `6152abea9430d3004ab086fd8bc02cab5024addc23074ceb038a863465767af6`).
  It declares exactly the five approved cells and their scenario commands:
  `baseline_1x` (read, 30 samples, timeout 1500 s), `read_3x` (read, 30,
  720 s), `fresh` (publication, 1, 900 s), `append` (publication, 1, 900 s)
  and `concurrent_load` (concurrency, 1, 780 s). The timeouts sum to 4800 s
  inside the approved 5400 s budget. It embeds no `revision_sha`.
- **Reference:** `tests/dashboard_packages/fixtures/qualification-first-stage.reference.json`
  (`schema_version: mkobi.qualification-reference/v1`, `capacity_claim: none`).
  It pins the canonical recipe document/digest, deterministic member digests
  and counts, exact oracle hashes, batch/stored-row/overlap expectations,
  concurrency snapshots, refusal policy, protocol, parity pins and unmeasured
  axes. `reference_status` is `completed` and `measured_reference` is populated
  from the hosted attempt-2 result (identity, artifact/file hashes, runner,
  environment, disk and budgets, per-cell summaries/resources/storage/queue/SQL
  deltas/noise/targets, attempt-1 caveat and limitations; every value carries
  `capacity_claim: none`).
- **Pure fixture/oracle module:**
  `tests/dashboard_packages/qualification_first_stage_fixture.py` generates the
  deterministic CSV bytes and independently computes the exact expected batch,
  chart, option and stored-row oracles, statistics and the sanitized cell
  result. It imports no production service, repository, data or API module.
- **Scenario CLI:**
  `tests/dashboard_packages/qualification_first_stage_scenario.py`
  (`--cell <name>`) is the manifest scenario command.
- **Tests:** `tests/dashboard_packages/test_qualification_first_stage_reference.py`
  and `tests/dashboard_packages/test_qualification_first_stage_scenario.py` are
  host-native pure tests (fake process/HTTP/disk/time seams; no Docker stack and
  no hosted Actions).

#### Hosted first-stage reference evidence (task 510)

The only source of `measured_reference` is the Product Owner's manual hosted
run: workflow `performance-qualification`, run `50674529338` attempt `2` at
revision `20d87c24c1514b983c980ddde2b84096f77176e6` (`workflow_dispatch`,
`conclusion: success`). The sanitized artifact
`performance-qualification-first-stage-50674529338-2` (id `17411017977`, API
digest `sha256:8a82...`) binds `dispatch.json`, `result.json` (`status: passed`,
exit `0`, empty failures/blockers) and `suitability.json` by SHA-256 in the
reference. All five cells passed exact-oracle correctness and cleanup, and the
runner cleanup proof passed. The runner was a standard GitHub-hosted
`ubuntu-24.04` image (`20261129.29.1`, 4 CPUs, ~15.6 GiB RAM, ~84.2 GiB free
disk; Python 3.12.3, Docker 28.0.4, Compose v2.38.2); production-parity
services were `db redis migrate app rq-worker` only (`nginx` and
`queue-metrics` not started), with stock `bidb`/`default` names inside the
isolated Compose project.

Key measured reference points are 1x/3x full-dashboard median/p95
`151.091/253.972` ms and `272.832/369.070` ms, options-only
`30.855/32.967` ms and `41.324/46.356` ms; single-observation fresh/append
cells report no percentile; the bounded 4-client concurrent window served 34
requests in 7.503 s (4.531 req/s, aggregate p95 `766.930` ms, revisions 3/31,
zero errors, no mixed generation). Under the 519 five-percent noise rule
`baseline_1x`, `read_3x`, `fresh` and `append` are `rejected` and
`concurrent_load` is `stable`; `comparison_permitted` is `false` everywhere.
DIA 200 ms p95 is `met` on this bounded fixture only (not the 269,892-row
shape); OBJ-011/C1 10x/30 s and OBJ-011/C2 exact cardinality refusal remain
`unmeasured` with unchanged caps; task 362 remains `blocked`; no capacity
extrapolation is permitted. Same-run attempt 1 (artifact `17387216440`, result
SHA-256
`3400f63c51f7932b7f09468ecc62608c90a515c1447d0f5cba3625c1348fb857`) failed at
`read_3x` `stack:up_app` (`app/rq-worker failed to become healthy`) while its
other four cells passed; it is recorded only as a residual hosted-harness
transient caveat, no attempt-1 value is used and no root cause is claimed. The
full operating envelope and limitations are in
[Deployment · Measured operating envelope](../10-deployment/deployment.md#measured-operating-envelope-first-stage-reference);
local reproduction output stays local only and never enters this evidence.

#### Deterministic fixture recipe and axes

The recipe publishes the packaged Theiss 2.0.0 source CSV (semicolon-delimited
UTF-8 with the package's real headers and comma decimals) split into two
declared members by audience: `member-a.csv` (`A1`) and `member-b.csv` (`A2`).
Raw CSV bytes are **not committed**; the reference stores only constants,
digests and counts, and the scenario generates the bytes in memory/owned
scratch. All facts are eligible (`Competitor="YES"`), observe all four rating
measures (`RtgPerSum=10`, `StandRtgPerSum=5`, `SalesRtgPerSum=20`,
`StandSalesRtgPerSum=8`, `QuantitySum=1`) with a valid nonzero duration, and
cycle fixed segment value sets by `(date_index, audience_index, brand_index)`:
durations `10..50`, `ad_type` `T1..T4`, `distribution` `D1..D3`,
`prime_status` `Prime/Unknown`, `position` `P1..P4`, channel `C1..C4` (source
`tvCompanyName` variants that fold to those channels).

- **1x base:** dates `2025-01-01..2025-03-31` and `2026-01-01..2026-03-31`
  (180 dates), audiences `A1,A2`, brands `B01..B08`, categories `C1..C4`
  cycling by brand, advertisers `Adv1/Adv2` by brand parity. One fact per
  `(date, audience, brand)` gives **2,880 facts** and **2,880 stored rows per
  graph x 8 stored graphs = 23,040 rows** (each member 1,440 source rows /
  11,520 aggregate rows). Distinct cardinalities: 180 dates, 2 audiences,
  4 categories, 2 advertisers, 8 brands, segment cardinalities
  `5/4/3/2/4/4`.
- **3x read:** three category variants per brand at fixed distinct cardinality
  (`((brand_index - 1 + k) % 4) + 1`, `k=0,1,2`). Facts and stored rows triple
  exactly (**8,640 facts**, **69,120 stored rows**) while every distinct
  dimension/segment cardinality is unchanged. This is **row/fact volume at fixed
  cardinality**, never 10x and never cardinality or period growth.
- **Disjoint APPEND:** 90 new dates in 2024 (`2024-01-01..2024-03-30`
  inclusive) with the same dimensions/segments: **1,440 facts**, **11,520
  stored rows**. 2024 is a leap year and Q1 has 91 calendar days; the approved
  90-date cardinality is preserved with this disjoint window so the declared
  1,440 facts and equal 90-day year totals hold. Post-append state has
  **4,320 rows per graph / 34,560 total**, revision `2`, and
  `overlap.level="none"`, `confirmation_required=false`, no confirmation.
- **Scope limit:** only 1x/3x read, fresh 1x, disjoint append 1x and one bounded
  concurrent-load scenario are authorized. 10x, distinct-cardinality/period
  growth, overlap confirmation, repeated APPEND, soak, export/render/Apply and
  the full matrix remain explicitly unmeasured; **no capacity extrapolation** is
  permitted and every cell carries `capacity_claim: "none"`.

#### Exact oracles and target/refusal policy

The reference pins exact normalized full-dashboard and options-only responses
for the pinned bodies (`full_dashboard`: all 11 charts, `audience="A1"`,
`measure="RtgPerSum"`, `profile_year=2026`, entity scope `brand` with
`B01,B02`; `options_only`: `chart_ids: []`, the 7 controls, same audience/
measure/profile year and empty entity selection). Expected values are derived
independently from the recipe arithmetic (and cross-checked in tests with the
historical value oracle for annual totals), never snapshotted from production
output. Response comparison is exact after dropping **only**
`context.reference_date`; wall-clock independence is asserted by comparing
oracles under different reference dates. Notable pinned expectations include
annual B01/B02=`900` and pooled others=`5,400` per year, shares
`0.125/0.125/0.75`, comparative YTD cutoff `2026-03-31`, 84 weekly rows for 1x
(123 post-append), profile-year coverage `720` facts for 1x (`2,160` for 3x),
scatter AWW `900/14` and centres `14.0 / 7200/112`, and the options pages:
category `C1..C4`, audience candidate `A2` with selected `A1` valid (the
product excludes a control's own selection from candidates), 8 brands, profile
years `2025,2026`, period bounds `2025-01-01..2026-03-31`, static rating page
and dimension modes `brand,advertiser`. The reference pins canonical SHA-256
hashes of these responses under the canonical test dashboard id; the scenario
rebuilds the same exact expected responses with the run-scoped dashboard id.

- **Exact cardinality refusal is unmeasured.** The fixture stays below the
  unchanged production caps (`max_rows_per_graph=2000`,
  `max_rows_total=20000`, `max_graphs_per_dashboard=50`, managed-query timeout
  30 s, teardown grace 3.0 s); no cap is relaxed. Reference/result record
  `refusal_status: "unmeasured"` with that reason, so OBJ-011/C2 remains
  unverified.
- **DIA 200 ms p95** is computed only from a 30-sample isolated options-only
  read in the read cells (`baseline_1x`, `read_3x`) using nearest-rank
  `values[ceil(0.95*n)-1]`; each selected read cell keeps its own absolute
  observation, sample eligibility (`n`, method, `p95_valid`), scope and
  `met`/`miss`/`unmeasured` outcome in
  `target_verdict.dia_200ms_p95.per_read`. Non-read cells report
  `not_applicable` (single observation or concurrency window) and never invent
  a percentile when `n < 15`. The summary `dia_200ms_p95` is the worst read
  outcome: any eligible miss is `miss` regardless of cell order, `met` only
  when every selected read cell is measured and within the unchanged 200 ms
  target, and `unmeasured` when a selected read cell is missing, insufficient
  or ineligible (such observations stay explicit and are never silently
  `met`). The summary `observed_p95_ms`/`source_cell` names the worst eligible
  read observation. The target is reported **on this bounded fixture only**,
  is not comparable to the documented 269,892-row shape, is never a capacity
  claim, and keeps `affects_gate: false`.
- **OBJ-011/C1 10x/30 s** is `unmeasured`, **task 362** stays `blocked`, and
  every cell records the unmeasured axes explicitly.
- **Live SQL statement counts are unavailable** (the HTTP path exposes no
  per-statement counter and no production instrumentation was added). Cells
  record typed `unavailable` plus measured PostgreSQL `pg_stat_database`
  counter deltas, stored-row structural counts and response structural counts.

#### Sampling, noise, scenario lifecycle and parity

Read cells publish through the live Managed routes first, then use one
persistent client for each pinned shape: 3 discarded warmups and 30 measured
samples timed only around the client request/response (oracle comparison runs
outside the timed span). Every response status is checked and every payload is
compared exactly against the pinned oracle. Statistics report raw samples, `n`,
median, min/max, spread and nearest-rank p95 on a sorted copy (only when
`n >= 15`). A/A drift is **not** derived from sorted dispersion: percentiles use
a sorted copy only, while the decision drift is a chronological and
consecutive-duplicate-pair interleaved A/A probe (`aa_method:
chronological_half_and_duplicate_pair_interleaved_aa`) that detects temporal
trend without treating bounded alternating jitter as drift. Single-observation
cells report one sample and no percentile. `concurrent_load` seeds fresh 1x,
then starts 4 reader clients (at most 30 requests each) while the append batch
is prepared/published; the window ends when the append reaches terminal plus
2 s, and every response must be HTTP 200 and exactly match the pinned
revision-1 or revision-2 response (no mixed or partial generation). A 5% noise
rule from decision 519 is recorded from that A/A probe and a two-window host
duty-cycle probe (`/proc/stat`) bracketing the cell. This is an initial
reference: `comparison_permitted` stays `false`, and a noise rejection is
recorded honestly as `noise.status="rejected"`/uncertainty without changing the
exact-oracle correctness of the cell; missing values are typed `unavailable`,
never invented.

Resource usage is sampled during the workload, not just at-rest: one
`docker stats --no-stream` call reads all four persistent services in a
background thread (`asyncio.to_thread`) at a stage start/end and periodically
during publication upload/finalize, worker polling, each read shape loop and
the concurrency window. Per-service `peak_cpu_percent`/`peak_memory_mib`,
`peak_*_stage`, `samples_by_stage`, unavailable counts and the overall sampling
method/stage call counts are recorded; only the client `perf_counter` around
each HTTP request/response is timed, so sampling never enters a timed span.
Blocking Redis/psql queue and counter probes also run through the background
call seam rather than blocking the asyncio request loop during concurrency.
Each cell performs exactly **one** login attempt (token reused across all
phases and queries in that cell) with no retry; the five approved cells
therefore perform five attempts in total, exactly the auth identifier bound of
5 per 300 s, so any HTTP 429 fails the cell honestly. There is no margin for a
retry.

For each cell the scenario:

1. **Preflight:** validates the runner context, manifest digest, recipe/
   reference schema and canonical oracle hashes. Missing/mismatched structural
   input writes a well-formed `blocked` result (exit `0`, owner `510`); it
   enforces the runner-supplied disk allowance (reserve on the scratch and
   Docker data-root filesystems and owned scratch bytes <= scratch budget) and
   records storage samples.
2. **Stack:** renders a scratch-only override in the cell output directory that
   only publishes `app` on an ephemeral `127.0.0.1` port; starts only
   `db redis migrate app rq-worker` from the origin's production Compose file +
   qualification override with `--project-directory` on the workflow checkout's
   `docker/` directory so the runner-owned secret bind mounts resolve there
   (never `nginx` or `queue-metrics`); builds the
   production-target images once under the runner `IMAGE_TAG`, runs migrations,
   waits for health and the app `/health` 200. It verifies actual images against
   the production pins/tag, cgroup CPU/memory limits against the production
   limits, PostgreSQL major 18 and `max_connections=100` /
   `superuser_reserved_connections=3`, and records the API capabilities. Stock
   names `DATABASE__DBNAME=bidb` and RQ queue `default` are used inside the
   isolated `mkobi-qual-<run_key>` project (runner context database/queue names
   are not wired into production compose; recorded as a parity note).
3. **Auth/publication:** reads the synthetic admin credentials only from
   `MKOBI_QUALIFICATION_ENV_FILE` (never logged or stored), logs in, applies the
   Theiss package and publishes deterministic members through the live Managed
   batch routes (`create -> upload -> finalize`, consumed by the real
   `rq-worker` container). It verifies completed status, member completion,
   exact counts, published revision, silent `none` overlap report, and stored
   SQL rows per graph.
4. **Teardown/result:** in `try/finally` always runs `docker compose down -v
   --remove-orphans`, proves containers/volumes/networks absent by project-label
   filters, removes owned scratch and writes one sanitized
   `mkobi.qualification-cell/v1` result (<=1 MiB, finite JSON, allowed keys)
   atomically to `MKOBI_QUALIFICATION_OUTPUT`. A valid `passed`/`failed`/
   `blocked` result exits `0`; nonzero exit happens only when the result cannot
   be written. It never touches pre-existing projects/resources; the runner's
   final cleanup remains the authoritative backup. Cold production image
   build/startup is bounded by the first cell timeout and the scenario's 1,200 s
   build timeout. The hosted first-stage run measured the cold build at
   101,900.646 ms in `baseline_1x` (`migrate_ms` 7,705.373,
   `stack_ready_ms` 27,077.807); later cells reused the built image
   (`image_build_ms` 363.831–391.962 ms). See
   [Hosted first-stage reference evidence](#hosted-first-stage-reference-evidence-task-510).

#### First-stage local, non-hosted reproduction

The pure tests are the default host-native validation (no Docker stack, no
hosted Actions):

```powershell
uv run --no-sync pytest tests/dashboard_packages/test_qualification_first_stage_reference.py tests/dashboard_packages/test_qualification_first_stage_scenario.py -q --no-cov
```

An optional live local reproduction is **local only, never hosted evidence**.
Prepare a disposable origin at the exact revision (for example a separate
`git worktree add --detach`), keep the workflow checkout as `--repo-root`, and
pass `--runner-policy local`, a shared 64-hex invocation token and the pinned
manifest. The manifest scenario command uses bare `python`; on Windows
PowerShell put the project venv first on `PATH` before invoking the runner
(`$env:PATH = "$PWD\.venv\Scripts;$env:PATH"`) so the child resolves the venv
with `httpx` installed instead of the base interpreter. On the hosted Ubuntu
runner `uv run --no-sync` already prepends `.venv/bin` and this caveat does not
apply.

```powershell
uv run --no-sync python .ai/tools/qualification_runner.py suitability `
  --mode first-stage --revision-sha <40-hex-revision> `
  --manifest tests/dashboard_packages/fixtures/qualification-first-stage.manifest.yml `
  --invocation-token 0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef `
  --origin <disposable-origin> --runner-policy local --repo-root . `
  --scratch-root .ai/tmp/qualification-local --run-key local-first-stage `
  --output .ai/tmp/qualification-local/suitability.json

uv run --no-sync python .ai/tools/qualification_runner.py run `
  --mode first-stage --revision-sha <40-hex-revision> `
  --manifest tests/dashboard_packages/fixtures/qualification-first-stage.manifest.yml `
  --invocation-token 0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef `
  --origin <disposable-origin> --runner-policy local --repo-root . `
  --scratch-root .ai/tmp/qualification-local --run-key local-first-stage `
  --suitability .ai/tmp/qualification-local/suitability.json `
  --output .ai/tmp/qualification-local/result.json
```

Local output is labelled with the host runner class and must never be copied
into the hosted `measured_reference`. Do not run the full matrix, 10x or a
multi-hour campaign locally. Hosted evidence comes only from the PO's manual
`workflow_dispatch` (`mode=first-stage`, exact `revision_sha`, `manifest_path`
above) followed by task 521 read-only evidence retrieval; the reference
`measured_reference` and the deployment operating envelope are now populated
from attempt 2 of run `50674529338` (see
[Hosted first-stage reference evidence](#hosted-first-stage-reference-evidence-task-510)).
Local reproduction remains local only.

### Local reproduction

Tests for the workflow policy, compose override and runner are host-native and
need no Docker or hosted Actions:

```powershell
uv run --no-sync pytest tests/test_performance_qualification_workflow.py tests/test_qualification_runner.py -q --no-cov
```

The runner can also be invoked directly for an explicit **local, non-hosted**
reproduction. Prepare a disposable origin at the exact revision (for example a
separate `git worktree add --detach` or clone) and keep the workflow checkout
as `--repo-root`; pass `--runner-policy local`:

Local reproduction also requires one 64-hex invocation token shared by
`suitability`, `run` and any fallback `cleanup` call (for example via
`--invocation-token` or `QUALIFICATION_INVOCATION_TOKEN`):

```powershell
uv run --no-sync python .ai/tools/qualification_runner.py suitability `
  --mode smoke --revision-sha <40-hex-revision> `
  --invocation-token 0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef `
  --origin <disposable-origin> --runner-policy local `
  --repo-root . --scratch-root .ai/tmp/qualification-local `
  --run-key local-smoke --output .ai/tmp/qualification-local/suitability.json

uv run --no-sync python .ai/tools/qualification_runner.py run `
  --mode smoke --revision-sha <40-hex-revision> `
  --invocation-token 0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef `
  --origin <disposable-origin> --runner-policy local `
  --repo-root . --scratch-root .ai/tmp/qualification-local `
  --run-key local-smoke --suitability .ai/tmp/qualification-local/suitability.json `
  --output .ai/tmp/qualification-local/result.json
```

Local output is labelled `runner.class: local` (or the host's actual class)
and is never hosted evidence. The Product Owner start and revision-pinned
handoff are in the
[agent verification playbook](../99-reference/agent-verification-playbook.md).

## Matched performance regression gate (task 515)

This is the continuous comparison layer for PERF-04 / OBJ-033. It consumes the
immutable 510 first-stage reference, manifest, deterministic fixture and exact
oracles, and reuses `.ai/tools/qualification_runner.py` as the single
single-revision executor (called **once per revision** per attempt, base arm
then candidate arm, never in parallel). It does **not** build on the retired
`.ai/tools/load_profile.py`, whose request shapes target retired routes, and it
does not fork a parallel benchmark framework. The comparison module is
`.ai/tools/performance_regression.py`; its deterministic controls are
`tests/test_performance_regression.py`.

### Callable runner, report and exit contract

```powershell
uv run --no-sync python .ai/tools/performance_regression.py route --base-sha <40-hex> --head-sha <40-hex> --changed-paths <path>...
uv run --no-sync python .ai/tools/performance_regression.py compare --candidate-result <json> --base-result <json> --candidate-sha <40-hex> --base-sha <40-hex> [--output <json>]
uv run --no-sync python .ai/tools/performance_regression.py run --candidate-sha <40-hex> --base-sha <40-hex> --origin-base <origin> --origin-candidate <origin> --scratch-root <dir> --run-key <key> --invocation-token <64-hex> --lane <lane> [--manifest <path>] ... [--output <json>]
uv run --no-sync python .ai/tools/performance_regression.py reference-binding --manifest <path> [--output <json>]
```

`compare` evaluates existing runner results offline; `run` invokes the
qualification runner once for the base revision and once for the candidate
revision and then evaluates. For the approved first-stage lanes (`schedule`,
`manual_dispatch`, `release` with `--envelope first_stage_approved`) the base
arm, candidate arm, workflow SHA, lane/event/ref and manifest must match the
verified protected reference provenance; `reference-binding` emits the
verified baseline revision, reference content digest, recorded provenance and
linked manifest path/digest for the workflow's base checkout. An arbitrary or
unbound base SHA, mismatched workflow/candidate/manifest or missing/unverifiable
reference provenance fails closed with a typed `reference_binding_*` reason and
no runner invocation; a mismatched arm result (revision, workflow, lane,
manifest, event, ref or run/attempt) fails closed after reading both arms. The
typed report is `mkobi.performance-regression-report/v1`; a routing decision is
`mkobi.impact-routing/v1`. Exit codes reuse the qualification-runner vocabulary
shape: `0` pass, `1` fail (regression, bad correctness, missing required
evidence, invalid reference, invalid routing, resource/cleanup failure,
timeout/budget overrun, binding mismatch), `2` inconclusive/unavailable after
the bounded confirmation rerun (never a pass), `3` usage/validation error. A
serialized report is bounded (<= 16 MiB), sanitized (no credentials, no raw
samples, no absolute host paths), written atomically and never written over the
protected reference or manifest. On the bound first-stage comparison the report
also carries `reference_binding` and `qualification_evidence`: per-arm,
per-cell `metrics.targets`, exact `oracles`, `noise`/uncertainty and `cleanup`
proofs retained beside the separate verdicts, always with `capacity_claim:
none`.

`run` validates the declared lane identity with the qualification runner's own
validator before any runner arm starts; invalid lane input is a usage error
(exit `3`) with no process launched. `--runner-policy` is forwarded to every
runner invocation. Runner invocation failures become typed reports instead of
exceptions: runner usage exit `3` maps to usage exit `3`
(`runner_usage_error`), runner unavailable (`2`) and blocked (`4`) map to
typed `unavailable` (`2`) (`runner_unavailable`/`runner_blocked`), other
non-zero exits map to typed `fail` (`runner_failed`, never
`missing_required_measurement`), a runner timeout maps to `fail` /
`runner_timeout` (`1`), and wall-budget overrun maps to `fail` /
`wall_budget_exhausted` (`1`), preserving whatever cleanup evidence was read.
The report records the normalized lane identity (`manual_dispatch` included)
matching the runner's `revisions.lane_identity`.

For any non-zero runner arm exit the comparison retains the captured runner
stdout/stderr and the readable arm result document and records bounded,
sanitized failure attribution under `runner_invocation_failure`: at minimum
`arm`, `returncode` and `classification`, plus any parseable `failures` /
`error_code` values from the runner stdout JSON and/or the arm result document
and an optional bounded stderr excerpt. When the arm result document carries
`cells`, the attribution also collects per-cell failure entries under
`runner_invocation_failure.cell_failures`: for each cell the cell name with
each entry of its `failures` list (for example `read_3x:scenario_exit:1`) and
each failing `oracles.correctness.checks` entry (`passed: false`) by its name
plus a bounded sanitized `detail` excerpt (for example
`read_3x:failure:oracle_mismatch: ...`), bounded to the same attribution
entry/character limits (`FAILURE_ATTRIBUTION_MAX_ENTRIES`,
`FAILURE_ATTRIBUTION_MAX_TEXT_CHARS`) with a deterministic order and the same
sanitizer. The attribution never contains secrets, raw measurement data or
absolute host paths; the bounded sanitized artifact and byte caps still apply.
The CLI gate output prints a concise runner-failure summary (including the
per-cell failure attribution) beside the typed JSON document, while the
verdict status, reason code and exit-code mapping for every existing failure
class are unchanged.

**Two independent verdict objects.** Every report emits:

- `regression_verdict`: `pass | regression | inconclusive | unavailable |
  skip_non_impact | invalid_reference | fail`, with reason code, noise
  evidence, revisions, reference identity, gate flag and exit code. It reports
  per-cell/per-scenario p95 deltas, median deltas, correctness, CPU/memory/
  storage/SQL/queue counters, publication stage deltas, confidence/spread and
  cold/warm (warm-ups vs measured samples), environment drift and typed missing
  measurements (for example `sql.statement_counts` and `queue.oldest_wait_ms`
  are recorded typed unavailable, never zero).
- `target_verdict`: `dia_200ms_p95` (`met`/`miss`/`unmeasured` summary plus
  each selected read's independent `per_read` entry with scope, sample
  eligibility, observation and outcome, `bounded_fixture_only: true` and the
  269,892-row caveat), `obj_011_c1_10x_30s`
  (`unmeasured`), `obj_011_c2_refusal` (`unmeasured`, caps unchanged) and
  `task_362` (`blocked`), with `affects_gate: false`. A known baseline target
  miss stays a miss in its owning requirement; it is never converted into a
  regression pass or a reason for an initial speedup. A regression never
  alters a target verdict; a pre-existing target miss never fails the
  regression gate by itself. Every report keeps `capacity_claim: none`.

The overall gate fails on a real regression, bad correctness, missing/
inconclusive/unavailable required evidence, invalid reference, unauthorized
skip or resource/cleanup failure — not on the existence of a pre-existing
target miss.

**Fixed-reference gating and the bounded exception (task 528; Product Owner
decision, 2026-12-21).** While the verified protected reference does not permit
comparison (the initial, noise-rejected 510 reference, `comparison_permitted:
false` in every cell, so `_reference_noise_permitted_by_reference` returns
`reference_comparison_not_permitted`), the fixed-reference comparison is still
evaluated and recorded `inconclusive` with its typed per-cell reason and
evidence, but it is **advisory and non-gating**: it does not by itself make the
overall `regression_verdict` non-pass. In that state the overall verdict is
composed from the matched base/candidate comparison (exact
oracles/correctness, cleanup, resource bounds, the approved +10 % slowdown
boundary, the approved envelope-aware noise-rejection rule (15 % on the
bounded PR lane, 5 % elsewhere), missing required evidence,
invalid reference, invalid routing/unauthorised skip) and the deterministic
guards; the relative `regression_verdict` and absolute `target_verdict` stay
separate. **Every active regression check stays enabled**: a real
matched-base regression still fails, matched inconclusive/unavailable/
noise-rejected/missing-evidence is still no-pass, and an invalid or failed
reference, correctness or cleanup failure still fails closed — nothing is
disabled, weakened or made advisory by the exception. The comparison report
records the exception next to the unchanged fixed-reference section
(`comparisons.fixed_reference.gating: false` and
`comparisons.fixed_reference.advisory_exception` with typed `status:
advisory`, `reason_code: reference_comparison_not_permitted`, `gating: false`,
accountable owner `tech-lead`, authorization authority `product-owner` and the
re-entry condition), and the printed gate summary names the advisory
fixed-reference comparison — never a silent pass. The gating state is a pure
function of the verified protected reference state: no flag, CLI argument,
environment variable, module constant or manifest enables or disables the
exception. The **Tech Lead** is the accountable owner for the re-entry
condition (organises and runs the next agreed hosted first-stage qualification
and prepares the independently reviewed reference reseed proposal); the
**Product Owner** is the authorization authority for the hosted load test and
the reseed (`PERF-R12`/`PERF-R17`/`PERF-R18`). **Automatic re-entry:** as soon
as the protected reference is reseeded with `comparison_permitted: true` after
an independently reviewed qualification, the fixed-reference comparison becomes
gating again automatically (a fixed-reference regression fails, a
fixed-reference inconclusive/unavailable is no-pass) with no code toggle; when
the reference permits comparison the advisory record is absent and `gating` is
`true`.

### Event-neutral callable entry point

`.ai/tools/qualification_runner.py` accepts an explicit caller-supplied lane
and event identity, so task 516 (bounded PR) and task 522 (scheduled/release)
call the same runner without a second harness:

| `--lane` | Identity fields | Live hosted event/ref checks |
| --- | --- | --- |
| `manual_dispatch` (default) | none | Unchanged original manual lane: `workflow_dispatch`, workflow `performance-qualification`, numeric run/attempt, repository and ref present. Every existing check and pin is preserved. |
| `pull_request` | `--head-sha`, `--base-sha`, `--lane-ref refs/pull/<n>/merge`, optional `--merge-sha` | Event `pull_request`, `GITHUB_REF` equals the declared merge ref, `GITHUB_SHA` equals the declared merge SHA when present, and `--revision-sha` is one of the declared base/head/merge SHAs. |
| `schedule` | `--lane-ref refs/heads/<branch>` | Event `schedule`, `GITHUB_REF` equals the declared scheduled ref, `--revision-sha` equals `GITHUB_SHA` for the candidate arm (or the verified protected-reference baseline for a reference-bound base arm). |
| `release` | `--lane-ref refs/tags/<name>` or `refs/heads/<name>` | Event `release` (or manual `workflow_dispatch` on an approved release ref), `GITHUB_REF` equals the declared release ref, with the same candidate/reference-bound-base revision rule. |

Invalid lane identities or identity fields supplied to the wrong lane are
refused with exit `3` before any process runs. The comparison CLI builds and
validates this identity per lane: only `pull_request` carries
`--base-sha`/`--head-sha`/`--merge-sha`; `schedule` and `release` carry only
the declared ref/event; `manual_dispatch` carries no identity fields. The
narrow first-stage base-arm exception is not a lane identity field and does not
accept an arbitrary SHA: `--reference-base-sha` and `--reference-sha256` must
exactly match the verified protected reference identity and its recorded
baseline revision, and both are rejected for smoke mode, the PR lane or any
mismatched manifest. The lane identity is recorded in
`suitability.json`/`result.json` (`revisions.lane_identity`) and a reused
suitability report is bound to the same lane (`report_lane_identity`).
`--scenario-group read_options` selects the bounded read/options cells
(`baseline_1x`, `read_3x`) from the unchanged approved manifest: the other
three approved cells are reported `not_selected` with the selection recorded,
not executed and not treated as blocked; `--scenario-group all` (default)
keeps the full five-cell first-stage contract. Unknown groups are refused
before any process.

### Sample policy and thresholds

- p95 is reported only where valid: at least `15` measured samples with the
  510 nearest-rank convention `nearest_rank_ceil_0.95n`; any other method
  (such as `load_profile.py`'s linear interpolation) is refused as missing
  required evidence. Below 15 samples on a distribution cell no percentile is
  invented and the comparison is `inconclusive` (`insufficient_samples`),
  never a pass. The single-observation publication/concurrency cells
  (`fresh`, `append`, `concurrent_load`) record `n == 1` with p95 not
  computed; that is not missing evidence. Their recorded median and stage
  values are compared under the same approved +10 % rule when the comparison
  is noise-stable and stay inconclusive per the noise rule when not.
- Reported confidence/spread: sample count, warm-ups vs measured samples,
  median, spread and spread fraction, temporal A/A median drift. Improvements
  are reported as observed deltas; they never fail the regression gate and are
  never claimed as an effect or a capacity statement.
- The noise-rejection threshold is **envelope-aware** (Tech Lead design
  calibration under the Product Owner regression-detection requirement,
  2026-12-22; `PERF-R19`/`PERF-R20`, confirmed by the User): **15 %** A/A
  median and host duty-cycle drift (including cross-arm duty drift) on the
  bounded PR envelope (`pr_bounded`) only, and the unchanged **5 %** rule
  (`NOISE_MAX_DRIFT_FRACTION = 0.05`) on every other envelope
  (`first_stage_approved`) and for the reference/qualification rule. Noise is
  re-evaluated per comparison from the observed raw cell noise components (the
  A/A probe median drift and the host duty-cycle / cross-arm busy drift)
  against the active envelope's approved threshold
  (`Envelope.noise_max_drift_fraction`); the qualification runner's
  `NOISE_MAX_DRIFT_FRACTION = 0.05`, `evaluate_noise` default and the 510
  first-stage reference semantics are unchanged. On the bounded PR envelope
  (effective threshold 15 % differs from the runner/qualification 5 % rule) the
  scenario's recorded 5%-rule rejection status is **not** honoured as a
  rejection: the raw components are re-evaluated against the declared 15 %
  threshold, while the recorded status (`recorded_status`,
  `recorded_rejected`), `raw_components_available` and `re_evaluation_basis`
  (`raw_components_at_envelope_threshold`) stay recorded in the report for
  auditability.
  Non-PR envelopes keep the unchanged 5 % rule, where the recorded rejection
  equals the rule and is honoured. Raw A/A median or host/cross-arm duty drift
  above the effective threshold (more than 15 % on `pr_bounded`, more than 5 %
  on other envelopes) still rejects the comparison -> `inconclusive` ->
  no-pass (exit `2`) with the existing bounded confirmation rerun; recorded
  `unavailable` or missing raw noise evidence stays fail-closed (never treated
  as stable, never a pass). The reference comparison semantics are unchanged:
  `_reference_noise_permitted_by_reference` keeps the protected reference's
  recorded status / `comparison_permitted: false` advisory under task
  528/`PERF-R18`, and a permitted (reseeded) reference keeps its gating
  comparison. A verdict is never derived from a rejected comparison.
  Hosted run `51055443359` attempt 2 (head `cb453015`, artifact
  `assurance-performance-51055443359-2` id `17548504220`) is the evidence: the
  `read_3x` base cell recorded noise status `rejected` with
  `aa_median_drift_fraction` 0.050634 (5.06 % > the 510 scenario's 5 % rule)
  and busy 0.005 while `baseline_1x` already passed (medians -1.87 % / -0.40 %,
  p95 -4.5 % / -6.2 %); under the 15 % envelope threshold the comparison is
  permitted (shape medians +1.36 % / +5.79 % within +10 %, p95 +1.14 % /
  -5.17 % reported only, no counter exceeded, publication stages advisory) and
  the fixed-reference comparison stayed advisory (PERF-R18) -> matched PASS
  exit 0.
- On a noise-stable comparison, a slowdown **greater than +10 %**
  (`REGRESSION_MAX_SLOWDOWN_FRACTION = 0.10`, strictly greater; exactly +10 %
  passes) against the matched base or the fixed reference is a regression.
  The shape timing verdict is **median-gated**: it is derived from the MEDIAN
  delta at the unchanged +10 % boundary, while `p95_delta`, `p95_valid` and
  `p95_regression` remain reported as supporting evidence and no longer gate
  the regression verdict (n=30 on shared runners). The absolute
  `dia_200ms_p95` target verdict keeps computing from each selected read
  cell's candidate p95 (reported independently in `per_read` and summarized
  without hiding a miss), unchanged and separate (`affects_gate: false`).
  The same approved +10 % relative boundary applies to required work/resource
  counters (SQL `pg_delta`, storage scratch peak, resource peaks, queue depth,
  database bytes), to noise-stable single-observation medians and to
  noise-stable publication/stage timing deltas; no separate numeric threshold
  is invented. **CPU-percent counters** (`resource_peaks.<service>.
  peak_cpu_percent`, unit `percent`) exceed the boundary only when **BOTH**
  the relative > +10 % boundary **AND** an absolute increase strictly greater
  than **5.0 percentage points** hold; **memory counters**
  (`resource_peaks.<service>.peak_memory_mib`, unit `MiB`) exceed the boundary
  only when **BOTH** the relative > +10 % boundary **AND** an absolute increase
  strictly greater than **32 MiB** hold (4.4 -> 5.5 MiB, +1.1 MiB / +25 %, does
  not exceed; 100 -> 140 MiB, +40 MiB / +40 %, does). Every other counter
  (storage/database bytes, SQL `pg_delta` counts, queue depth, milliseconds)
  keeps the relative-only boundary. The CPU-percent and memory delta records
  state the applied `boundary_rule`, the absolute floor
  (`absolute_floor_percentage_points` / `absolute_floor_mib`) and both
  `relative_boundary_exceeded` / `absolute_floor_exceeded` flags. Publication
  timings normalize both producer shapes to the same
  stage names: the flat `fresh_1x` publication of `baseline_1x`/`read_3x`/
  `fresh` and the nested `fresh_1x`/`append` publication of `append`/
  `concurrent_load`. On the bounded PR envelope (`pr_bounded`) single-observation
  publication-stage deltas remain recorded unchanged (`base`, `candidate`,
  `delta`, `relative_delta_fraction`, `observed_boundary_exceeded`,
  `comparison_permitted`) but are **advisory and non-gating** (`advisory: true`,
  `advisory_status: "advisory"`, `advisory_source`, `gating: false`): a delta
  above the unchanged +10 % boundary no longer makes the cell `regression` or
  appears as a gating publication failure. Multi-observation shape medians,
  required counters, exact oracles/correctness, cleanup, resource bounds and
  noise rejection keep gating; the `first_stage_approved` envelope keeps
  publication-stage gating unchanged. When the comparison is rejected,
  unavailable or noise-unstable, stage deltas are `reported_only`
  (`regression_boundary_exceeded: false`) and never drive a pass or
  regression.
- The effective calibration is recorded in the report: every cell `noise.rule`
  carries the effective `max_drift_fraction`, `envelope`, `basis`
  (`envelope:pr_bounded` / `envelope:first_stage_approved` / `reference_rule`)
  and `source` (`PERF-R19/PERF-R20 / Tech Lead PR-lane calibration decision
  under the Product Owner regression-detection requirement`); the report
  `policy` block carries `noise_thresholds` (application envelope, effective and
  reference thresholds, basis and source), `shape_timing_boundary`,
  `resource_counter_boundary`, `cpu_percent_absolute_floor_percentage_points`,
  `memory_mib_absolute_floor_mib`, `publication_stage_boundary`,
  `publication_stage_advisory` and `publication_stage_advisory_source`; the
  printed gate summary emits a `policy_calibration` line naming those effective
  thresholds and the source rather than a single 5 % figure. The report also
  carries the typed bounded `harness_retry` record beside `confirmation_rerun`,
  including a bounded per-attempt/arm `records` list/count (one entry per retry
  event) beside the latest-event fields; the printed summary surfaces every
  retry event.
- Live queue counters normalize `resource.queue.depth_samples` to
  `queue.max_depth` (an explicit `max_depth` is accepted when present; with
  neither shape the counter is typed unavailable,
  `queue_depth_unavailable`/`queue_depth_samples_empty`). `queue.oldest_wait_ms`
  stays typed unavailable `oldest_job_read_unavailable` when the producer
  cannot read it.
- Required missing evidence (`missing_required_measurement`, including a
  missing `queue.max_depth`) is evaluated before noise rejection, so missing
  required evidence is fail-closed and never rerun-eligible even when the
  comparison is also noise-rejected.
- Environment drift between the compared arms (runner image, database version,
  limits, parity deviations, fixture/batch counts) makes the comparison
  inconclusive.
- Noise drift above the envelope's effective threshold (15 % on `pr_bounded`,
  5 % on other envelopes and the reference rule) or insufficient samples is
  `inconclusive`: at most **one** bounded confirmation rerun within the
  approved wall budget, then no-pass (`exit 2`). A third attempt is never
  made; a noise/inconclusive rerun is never attempted for a regression, invalid
  reference, correctness/resource failure or a reference that does not permit
  comparison. A matched-base boundary regression on `pr_bounded` may instead
  use the single bounded **counterbalanced confirmation** attempt described in
  [Counterbalanced bounded regression confirmation](#counterbalanced-bounded-regression-confirmation-perf-r22);
  a run uses at most one of the two rerun kinds and never more than two
  attempts total.

#### PR-lane design calibrations (tasks 529/530; Tech Lead design decisions under the Product Owner regression-detection requirement, 2026-12-22; PERF-R19/PERF-R20)

Attribution (corrected by the appended `PERF-R20` row): the Product Owner
clarified that regression-gate design, statistics and thresholds are the Tech
Lead's responsibility; the Product Owner owns the requirement (detect
regressions, do not disable active regression checks, no thresholds from an
unreliable baseline). The User confirmed the Tech Lead's recommendations, so
the calibration values recorded for task 529 (`PERF-R19`) and the 2026-12-22
pack-6 calibrations (`PERF-R20`) are **Tech Lead design decisions under the
Product Owner regression-detection requirement**, not Product Owner decisions.
The earlier "Product Owner PR-lane calibration decision" label on `PERF-R19`
is corrected by the appended `PERF-R20` row without rewriting any existing
register row or closed task record.

Hosted attempt 2 of run `50866171266` (head `1ab5b02c338a4d63532a5488af09f3572dac1b2c`,
attempt 2, artifact `assurance-performance-50866171266-2`) completed both arms
but returned `inconclusive`/`noise_rejected`: on `baseline_1x` the only flagged
delta was `resource_peaks.app.peak_cpu_percent` 2.68 % -> 3.13 % (+0.45
percentage points, +16.79 %) and on `read_3x` the candidate A/A drift was
8.2761 % (> 5 % -> comparison not permitted), while medians were +0.9-1.5 %
against p95 deltas of -1.1 % to +13.3 % at n=30 on a shared runner (observed
CPU-percent counters `read_3x`: app 18.88 -> 23.91, +5.03 pp, +26.6 %; db
36.67 -> 42.2, +5.53 pp, +15.1 %; redis 4.33 -> 6.45, +2.12 pp, +49 %).
Attempt 3 failed on the known transient hosted stack flake
(`read_3x:stack:up_app`). The task 529 design decision (`.ai/tmp/batch-512/
po-decisions-5.md`, recorded as `PERF-R19` in the
[decision register](../00-overview/decision-register.md)) calibrated three
bounded boundaries from that evidence:

1. **CPU-percent counter floor:** `resource_peaks.<service>.peak_cpu_percent`
   (unit `percent`) stays gating but exceeds only when BOTH relative > +10 %
   AND absolute increase > 5.0 percentage points. 2.68 -> 3.13 and 4.33 -> 6.45
   do not exceed; 18.88 -> 23.91 and 36.67 -> 42.2 still exceed (the real
   `read_3x` regression remains flagged). Storage/database/SQL/queue/bytes
   counters keep the relative-only boundary.
2. **Median-gated timing verdict:** the shape regression verdict follows the
   median delta at the unchanged +10 % boundary; p95 stays reported and
   supporting; the absolute `dia_200ms_p95` target verdict stays computed from
   each read cell's p95 independently and separate (`affects_gate: false`).
3. **Envelope-aware noise threshold (superseded for `pr_bounded` by 15 %
   below):** originally 10 % A/A median and host duty-cycle drift on
   `pr_bounded`, 5 % on every other envelope and for the reference/qualification
   rule. The 5 % reference/qualification rule and `first_stage_approved`
   envelope remain unchanged.

Hosted run `51024102254` (head `8bea2074d435af69a590562d6ad8731e6f67657b`)
supplied the second calibration evidence: attempt 1 (artifact
`assurance-performance-51024102254-1`, id `17530524867`) and attempt 2
(artifact id `17535082335`) failed on the transient hosted-harness
`stack:up_app` health flake (`runner_failed`, no container logs captured);
attempt 3 (artifact `assurance-performance-51024102254-3`, id `17540146966`)
completed both arms (correctness/cleanup passed) but returned overall
`inconclusive`/`noise_rejected` (exit 2) for three noise-driven reasons:
`baseline_1x` noise was stable (A/A 2.77 % / 1.70 %) with shape medians
-1.17 % / -4.56 % and p95 flat, yet single-observation publication stages
gated the cell (`fresh_1x.publish_ms` 2996.446 -> 4169.028 ms, +39.13 %;
`fresh_1x.queue_wait_ms` +39.13 %, +1.17 s worker scheduling wait);
`resource_peaks.db.peak_cpu_percent` 18.35 -> 23.16 (+4.81 pp) was correctly
not flagged below the 5.0 pp floor; `read_3x` candidate A/A drift 11.82 %
exceeded the 10 % PR-lane threshold while medians were flat (+0.47 % / -0.10 %);
and `resource_peaks.redis.peak_memory_mib` 4.4 -> 5.5 MiB (+1.1 MiB, +25 %)
was flagged because memory counters had no absolute floor. The fixed-reference
advisory exception (`PERF-R18`) worked as recorded. The task 530 Tech Lead
design decisions (`.ai/tmp/batch-512/po-decisions-6.md` — Tech Lead design
decisions, confirmed by the User; recorded as `PERF-R20`) are:

1. **Advisory publication stages on `pr_bounded`:** single-observation
   publication stage timings (`create_ms`, `finalize_ms`, `publish_ms`,
   `queue_wait_ms`, `upload_ms`) remain recorded unchanged
   (`observed_boundary_exceeded`, `comparison_permitted`) but are
   advisory/non-gating on `pr_bounded` (n=1 scheduling noise). Multi-observation
   shape medians, required counters, exact oracles/correctness, cleanup,
   resource bounds and noise rejection keep gating; `first_stage_approved`
   keeps publication-stage gating unchanged. The advisory state derives only
   from the declared envelope (no toggle, flag, argument, environment variable
   or enable/disable constant).
2. **Memory counter floor:** `resource_peaks.<service>.peak_memory_mib` (unit
   `MiB`) exceeds only when BOTH relative > +10 % AND an absolute increase
   strictly greater than **32 MiB** hold; 4.4 -> 5.5 MiB does not exceed and
   100 -> 140 MiB (+40 MiB, +40 %) does. The CPU-percent 5.0 pp floor is
   unchanged; storage/database bytes, SQL counts, queue depth and milliseconds
   keep the relative-only boundary; missing required counters stay fail-closed.
3. **PR-lane noise threshold 15 %:** `pr_bounded` uses 15 %
   (`PR_ENVELOPE_NOISE_MAX_DRIFT_FRACTION = 0.15`) for A/A median drift and
   host/cross-arm duty-cycle drift; the observed 11.82 % is admitted while
   drift > 15 % is still rejected -> inconclusive -> no-pass (exit 2) with at
   most one bounded confirmation rerun. `NOISE_MAX_DRIFT_FRACTION = 0.05`, the
   qualification runner and the 510 first-stage reference semantics are
   unchanged. `noise.rule.source`, the policy block and the printed summary
   carry the Tech Lead design source (`PERF-R19/PERF-R20 / Tech Lead PR-lane
   calibration decision under the Product Owner regression-detection
   requirement`).
4. **Bounded sanitized stack-up diagnostics:** when `stack:up_app` fails the
   scenario captures `docker compose ps` status/state/health/exit summaries
   and capped `docker compose logs --tail N` excerpts for `app` and
   `rq-worker` (bounded line/character caps, short timeouts, bounded command
   count) into the failed `stack:up_app` check detail, so the cell result and
   per-cell runner failure attribution surface them. The detail is sanitized
   (shadow-secret redaction plus absolute host path, bearer token, credential
   assignment and JWT/API-token scrubbing) so no secrets, tokens, raw data or
   absolute host paths appear. Diagnostic command failures are swallowed and
   never mask the original failure; no diagnostic command runs and no result
   field changes on success. **Honest base-arm limitation:** the 530
   diagnostics live in the measured origin's scenario
   (`tests/dashboard_packages/qualification_first_stage_scenario.py`); the base
   arm runs the base revision, whose scenario predates them, so base-arm
   `stack:up_app` failures cannot show the diagnostics until the base includes
   the scenario change (after merge). The candidate side and the transient
   retry cover the lane (this limitation is documented only; the scenario
   behaviour is not changed).
5. **D5 bounded automatic harness retry (per comparison attempt; task 531
   correction):** when an arm's runner result is a runner failure
   (`runner_failed` or otherwise unavailable) and the bounded
   attribution/`cell_failures` identifies the transient hosted-harness
   `stack:up_app` health failure (`stack:up_app: app/rq-worker failed to become
   healthy`), `execute_comparison` retries that arm once per arm per comparison
   attempt on `pr_bounded` within the remaining envelope wall budget. The
   per-arm transient retry allowance resets for each comparison attempt (the
   initial attempt and the bounded confirmation rerun), still at most 1 retry
   per arm per attempt; the envelope wall budget (`max_wall_seconds` 900 s) is
   unchanged and never extended or reset, so insufficient remaining budget
   records a skip marker and fails with the existing typed reason on whichever
   attempt. No retry occurs on any attempt for correctness/oracle mismatch,
   regression-boundary, invalid-reference, missing-evidence, deterministic
   guard, usage/blocked or any other failure; the successful arm's already-read
   result is kept. The report records the typed bounded `harness_retry` object
   with a bounded `records` list/count of per-attempt/arm events (attempt, arm,
   reason/transient reason, `attempted`, `attempts`, performed/skipped and skip
   reason, outcome, remaining budget and the unchanged `max_wall_seconds`)
   instead of one overwritten record, beside the latest-event fields, and the
   printed summary/failure path surfaces every retry event. The verdict rules
   and exit mapping are unchanged; `first_stage_approved` keeps
   single-invocation-per-arm behaviour. Evidence: hosted run `51055443359`
   attempt 1 (artifact `assurance-performance-51055443359-1` id `17546118530`)
   had the first base-arm transient `stack:up_app` retry succeed (outcome
   `succeeded`, 732.848 s remaining wall budget), then the bounded confirmation
   rerun hit the transient again and refused it as `retry_limit_reached` because
   the old allowance was job-scoped (defect fixed by 531); the second transient
   on the rerun is now retried once for that arm in that attempt.

All active checks stay enabled: matched base/candidate comparison, exact
oracles/correctness, cleanup, resource bounds, noise rejection, missing
required evidence, invalid reference, invalid routing, unauthorised
skip/envelope, the fixed-reference bounded exception of task 528 (`PERF-R18`)
and the no-pass rules. No other threshold, pin, limit, protected reference,
manifest, dependency or CI wiring is changed; the effective thresholds are
reported in `noise.rule` and the report `policy` block/printed summary.

#### Counterbalanced bounded regression confirmation (PERF-R22)

Hosted run `51108263066` (head `9529416e`, job `ci-assurance-performance` id
`157821397396`, artifact `assurance-performance-51108263066-1`) returned a
false `regression_boundary_exceeded` on runtime-identical code: `src/` and
`.ai/tools/` were byte-identical to the passing run `51073570970` at
`ff4f1b7c` (attempt 2 passed with medians -3.4 %/-3.5 % on `baseline_1x` and
-2.5 %/+0.2 % on `read_3x`), while run `51108263066` measured every candidate
shape 21-49 % slower with identical SQL work in `baseline_1x` (706,592 vs
706,600 tuples) and lower candidate app CPU. The sequential base-then-candidate
arms on a shared hosted runner can shift host speed between arms; within-arm
A/A drift and the duty-cycle/utilization probes cannot see that cross-arm
level shift. The Tech Lead design ruling (`PERF-R22`, tasks 539) adds **one
bounded counterbalanced confirmation** on the `pr_bounded` matched-base
comparison only:

- **PERF-R27 re-entry ruling (2026-12-29).** The re-entry condition recorded in
  the `PERF-R22` register row is met: on PR #9 run `52360506946` at head
  `3ca4f403` attempts 1 and 2 could not fit a second full attempt in the
  unchanged 900 s envelope (`attempt_1_elapsed` 457.294 s / 451.715 s,
  `remaining` 442.706 s / 448.285 s, `required` 487.294 s / 481.715 s,
  `confirmation_wall_budget_insufficient`, exit 2). The Tech Lead `PERF-R27`
  re-entry ruling (append-only row in
  [`decision-register.md`](../00-overview/decision-register.md)) makes the
  confirmation executable within `pr_bounded` without weakening a gate: (1)
  overhead that does not change the measured work is reduced and the run wall
  time is decomposed report-only; (2) when a full attempt 2 still cannot fit,
  attempt 2 is narrowed to the cells that exceeded in attempt 1 in
  `[candidate, base]` order on fresh isolated stacks with the same comparators,
  thresholds, sample counts and warmups and the unchanged adjudication; (3)
  thresholds, noise rules, floors, the protected reference, the 30 s reserve,
  the workflow and the mandatory check stay unchanged.
- **Time decomposition evidence (run `52360506946` at `3ca4f403`).** Hosted job
  durations were 478 s / 473 s / 638 s (attempts 1-3). The report retained the
  comparison attempt wall clock (`attempt_1_elapsed_wall_seconds` 457.294 s /
  451.715 s / 342.659 s; attempt-3 attempt 2: 271.987 s) and the per-shape
  medians. Client-side read measurement wall (4 arm-cells x 2 shapes x
  (30 samples + 3 warmups) x median, source
  `comparisons.matched_base.cells.<cell>.shapes.<shape>.{base,candidate}.median_ms`)
  is only 32.998 s / 34.721 s / 21.012 s; the remaining 424.296 s / 416.994 s /
  321.647 s (attempt-3 attempt 2: 250.975 s) is per-arm-cell overhead across
  four fresh stacks (about 106 / 104 / 80 / 63 s per stack: image build, stack
  start/readiness, migration, fixture publication, probes and cleanup), and
  20.706 s / 21.285 s / 23.354 s is job overhead outside the timed comparison.
  The `pr_bounded` report at `3ca4f403` did not retain the arm-result
  `timings.setup.image_build_ms` / `stack_ready_ms` / `migrate_ms` or
  `command.duration_ms`; every future report carries the bounded, sanitized,
  report-only decomposition described below (gating false).
- **Overhead reduction (validity-preserving).** Only overhead that does not
  change the measured work is reduced: the narrowed attempt 2 re-measures only
  the cells that exceeded in attempt 1, so a single-cell confirmation needs two
  fresh isolated stacks instead of four. Fresh isolated stacks per arm and per
  attempt, the same cells/scenarios/shapes, the same sample counts and
  warmups, the same scenario/fixture measurement semantics and comparators are
  preserved; stacks are never shared between arms or attempts, and the
  scenario/fixture modules, manifest, protected reference, `Makefile.ps1` and
  `.github/workflows/ci.yml` are not changed.
- **Trigger and bounds.** Attempt 1 is unchanged (base then candidate). Attempt
  2 is triggered only when attempt 1's overall verdict is `regression` from a
  matched-base boundary exceedance (shape median boundary and/or gated counter
  boundary) with noise stable and every hard check passing (correctness/oracles,
  cleanup, missing evidence, invalid reference/routing, unauthorized
  skip/envelope, environment comparison), and only within the remaining
  **900 s** envelope wall budget. The guard first tries the full reversed
  attempt 2 (estimate `attempt-1 elapsed + 30 s`); when that cannot fit it
  narrows attempt 2 to the cells that exceeded in attempt 1 and estimates
  `attempt-1 elapsed x (narrowed cells / attempt-1 cells)`, rounded up to the
  millisecond, **plus the unchanged 30 s safety margin**. When attempt 1
  exceeded in both cells, attempt 2 measures both cells (no narrowing). Never
  more than **two** attempts total; a run uses at most one rerun kind (the
  existing noise/inconclusive confirmation rerun stays unchanged). A pass makes
  no second attempt. If the budget cannot cover confirmation (full or narrowed)
  the gate fails closed with typed no-pass reason
  `confirmation_wall_budget_insufficient` (`inconclusive`, exit `2`) — never a
  pass, never a third attempt, and the budget is never reset or extended.
- **Reversed arm order and narrowed scope.** Attempt 2 runs `[candidate, base]`
  (candidate arm first, base second) on fresh stacks with the same revisions,
  same comparisons, policy and thresholds; attempt 2 uses distinct run keys and
  records its arm order, scenario group and measured cells. A full attempt 2
  keeps the bounded `read_options` suite; the narrowed attempt 2 re-measures
  only the cells that exceeded in attempt 1, through the bounded single-cell
  runner groups `read_options_baseline_1x` / `read_options_read_3x` (subsets of
  the approved cells; manifest and mode budgets unchanged). Within a
  re-measured cell the scenario still measures every shape and required gated
  counter of that cell with the unchanged adjudication; only attempt-1
  exceedances are confirmation targets (see Adjudication below). Non-exceeded
  cells are not re-measured and are recorded as such, with their attempt-1
  disposition standing (attempt-1 within-boundary results unchanged). The
  per-arm transient retry allowance resets per attempt; the wall budget does
  not.
- **Adjudication.** For each cell/shape combine the two within-attempt relative
  median deltas `r1`, `r2` as
  `combined_ratio = sqrt((1+r1)*(1+r2))` and compare exactly in `Decimal`
  against the **unchanged strict `> +10 %` boundary** (exactly +10 % is within;
  the boundary itself is unchanged). p95 stays reported/non-gating and the
  absolute `dia_200ms_p95` target stays separate. For gated counters (CPU
  percent with the unchanged 5.0 percentage-point floor, memory MiB with the
  unchanged 32 MiB floor, relative-only counters) a regression is confirmed
  only when the same counter exceeds its unchanged boundary in **both**
  attempts; a single-attempt counter flag is not confirmed. Under the narrowed
  attempt 2 only attempt-1 exceedances are confirmation targets: a shape or
  gated counter that was within its unchanged boundary in attempt 1 keeps its
  attempt-1 disposition standing (`within_boundary`,
  `attempt_1_disposition_standing: true`) and is not re-adjudicated. Any
  confirmed shape or counter yields `regression` (exit `1`); if every
  attempt-1 exceedance is rescinded by attempt 2 with no confirmed exceedance
  and both attempts pass all hard checks, the verdict is `pass` (exit `0`)
  with the rescission recorded. An invalid, noise-rejected, unavailable,
  missing-evidence, environment-drift, invalid-routing, budget-insufficient or
  otherwise hard-check-failing attempt 2 is a typed no-pass (`inconclusive`,
  exit `2`) and is never rescued; hard failures on attempt 1 never trigger
  confirmation. `first_stage_approved` keeps its exact prior behaviour (no
  regression confirmation; pure function of the declared envelope, no toggle).
- **Typed bounded confirmation report.** The report carries
  `regression_confirmation` beside the unchanged `confirmation_rerun` field:
  `allowed`, `envelope`, `source`, `trigger`, `triggered`, `attempted`,
  `outcome`, `reason`, `no_pass_reason`, `max_attempts`, `budget` (900 s maximum,
  30 s margin, attempt-1 elapsed/remaining and sufficiency, the adopted scope
  `attempt_1_cells` / `attempt_2_cells` / `attempt_2_narrowed` /
  `attempt_2_scenario_group`, `scope_fraction`,
  `full_attempt_2_required_seconds`, `full_attempt_2_sufficient` and
  `estimate_basis`), `attempts` (at most two: attempt number, `arm_order`,
  `scenario_group`, `measured_cells`, elapsed wall seconds, remaining wall
  seconds, verdict/reason, noise status and per-cell noise statuses, and
  report-only host probe summary), `shapes` (per cell/shape: each attempt's
  relative delta and boundary flag, combined ratio, combined boundary flag,
  disposition `confirmed_regression` / `rescinded` / `within_boundary`,
  `re_measured` and `attempt_1_disposition_standing`), `counters` (per gated
  cell/counter: each attempt's relative/absolute delta and boundary flag,
  `boundary_exceeded_in_both`, disposition, `re_measured`,
  `attempt_1_disposition_standing`) and `adjudication` summary
  (confirmed/rescinded lists, attempt-2 validity and invalid reason, and the
  narrowed scope `attempt_2_narrowed` / `attempt_2_cells` /
  `attempt_2_scenario_group` / `not_remeasured_cells`). No raw per-sample
  arrays (`raw_ms`), secrets or absolute host paths are emitted; the artifact
  stays bounded and sanitized (`find_sanitization_problems == []`).
- **Report-only diagnostics.** The confirmation record carries a non-gating
  `diagnostics` block (`gating: false`, `report_only: true`) with arm order,
  scenario group, measured cells and attempt elapsed wall time, a small
  host-side throughput probe measured symmetrically by the qualification runner
  around each cell scenario (`host_probe.before`/`after`: `available`,
  `unavailable_reason`, `method`, `iterations`, `elapsed_ms`,
  `ops_per_second`, `gating: false`, `report_only: true`) and the
  `time_decomposition` record (`gating: false`, `report_only: true`): per
  attempt the observed `build_seconds` (image build), `stack_start_seconds`
  (stack readiness excluding migration), `data_preparation_seconds` (migration
  plus fixture publication stage timings), `measurement_seconds` (measured
  sample totals without raw arrays) and `cleanup_seconds` (bounded residual of
  the cell scenario wall, source `command.duration_ms`), per arm and cell,
  plus the unattributed comparison overhead. The probe is cheap and bounded
  (50,000-iteration integer loop plus a `/proc/stat` sanity read); a
  missing/malformed `/proc/stat` or any probe failure becomes a typed
  unavailable record and never fails the cell, gates a comparison, changes the
  runner's 5 % reference/qualification rule or changes the scenario/fixture
  modules. The probe is stored on clean cell results only, preserving
  failed-cell artifact size bounds; the time decomposition is report-only and
  never gates a verdict.
- **Unchanged invariants.** The +10 % boundary, 15 % `pr_bounded` noise rule,
  5 % reference/qualification rule and qualification runner semantics, CPU 5.0
  pp floor, memory 32 MiB floor, relative-only counters, publication-stage
  advisory, `PERF-R18` fixed-reference bounded exception and gating state
  (protected reference unchanged), `first_stage_approved` behaviour,
  `542` fixed-reference veto, `543` per-read absolute target reporting,
  routing/envelope/no-pass rules, workflow handles/triggers/permissions/action
  pins/retention, the 15-minute `ci-assurance-performance` timeout and the
  mandatory check are unchanged by the `PERF-R27` re-entry; no dependency or
  service is added and active regression checks stay enabled.
  `regression_confirmation` is recorded on every report (default
  `not_triggered` when the confirmation does not apply); the policy block
  carries its source (`PERF-R22`, re-entered by `PERF-R27`) and unchanged
  threshold/arm-order contract, and the printed policy line names `PERF-R22`
  and `PERF-R27`.

### Reference identity and digest protection

The protected reference identity tuple is pinned in both the deterministic
guard test (`tests/dashboard_packages/test_qualification_first_stage_reference.py`)
and the runtime module: path, content SHA-256, schema, `fixture_id`, recipe
name/SHA-256, canonical oracle digest, fixture/oracle module digest, linked
manifest path/SHA-256/schema/recipe, and the recorded hosted provenance
(revision `20d87c24…`, workflow `performance-qualification`, run `50674529338`
attempt `2`, attempt-1 caveat, `reference_status: completed`,
`capacity_claim: none`).

Digests are **canonical-LF** (`bytes.replace(b"\r\n", b"\n")`): on a Windows
checkout with `core.autocrlf=true` the working-tree manifest and reference are
CRLF while the recorded manifest digest (and the git blob) is the LF digest
`780cab45…`. Canonical-LF hashing makes the identity independent of checkout
line endings; the recorded reference and manifest values are never changed.
The runtime verifies the tuple at run start for both arms and fails closed with
a typed `invalid_reference` (exit `1`) before any runner process when the
reference or manifest is missing, malformed or mismatched; reading/verifying
never writes the reference. Both matched and fixed-reference cell comparisons
share the same measurement core and apply the same correctness/cleanup checks
to their baseline side; a reference-side failure is a typed `invalid_reference`.
The 510 reference is **initial and
noise-rejected** (`comparison_permitted: false` everywhere, 4 of 5 cells
rejected, raw samples absent): noise is re-evaluated per comparison and the
fixed-reference comparison returns `inconclusive` while comparison is not
permitted. Under the Product Owner bounded exception of 2026-12-21 (`PERF-R18`,
task 528; see *Fixed-reference gating and the bounded exception* above) that
inconclusive fixed-reference comparison is **advisory and non-gating** while
the reference does not permit comparison: the overall verdict is driven by the
matched base/candidate comparison and the deterministic guards, every active
regression check stays enabled, and the report and printed gate summary record
the exception (`gating: false`, typed advisory status/reason, accountable owner
Tech Lead, authorization authority Product Owner, re-entry condition). The
fixed-reference comparison becomes **gating again automatically** once an
independently reviewed reseed records `comparison_permitted: true` (no code
toggle). The reference's recorded values are never treated as calibrated
thresholds. Reseeding or adding a scale reference requires an attributed
Product Owner decision, independent review and a recorded new identity/digest
(`PERF-R12`); no agent or CI may rewrite, regenerate, ratchet or auto-update
the reference or lower a threshold to obtain a green check.

### Conservative impact routing

`route_impact(base_sha, candidate_sha, changed_paths, envelope)` is the pure
callable selector for task 516; `validate_routing_document` validates a
serialized decision and fails closed (`invalid_routing`) on a malformed or
missing shape. Deterministic architecture/quality guards run on **every PR**
regardless (`deterministic_checks: "required"`), and `test-shadow` stays
advisory and unchanged (`test_shadow: "advisory_unchanged"`).

- `runtime_required`: a performance-relevant change (`src/mkobi/**`,
  `alembic/**`, dependencies/configuration/limits, frontend runtime, generated
  API contracts, assurance tooling/reference/selector itself) or any
  shared/cross-cutting/unknown/empty/missing/unresolvable scope. A path may
  match more than one class and the selector takes the **union** of all
  matching classes, so a specific class such as `ingestion-publication-path`
  is never shadowed by a broader prefix (`query-read-path`, `backend-runtime`).
  In the full first-stage envelope ingestion service/repository/worker changes
  therefore select all five cells including `fresh`, `append` and
  `concurrent_load`. Empty, missing, unknown or unresolvable scope escalates
  to **all bounded relevant scenarios** rather than skipping.
- `runtime_skip_non_impact`: only when every changed path matches the reviewed
  non-impact allowlist (documentation `docs/**` and root `*.md`, planning
  metadata under `.ai/`), with the rule id, owner, rationale and re-entry
  recorded. A mixed path set containing any performance-relevant or unknown
  path is never skipped. The allowlist is disjoint from the performance
  classes (guarded by tests). A skip never skips deterministic guards: a
  failed deterministic check turns it into `fail`.
- `invalid_routing`: invalid or missing revision identities (`--base-sha`/
  `--head-sha` must be validated 40-hex SHAs), a `changed_paths` value that is
  not a list/tuple (`invalid_changed_paths_shape`) or an invalid selector
  output shape; the gate fails closed. `validate_routing_document` fails
  closed: a `runtime_required` document must carry a non-empty scenario set,
  and the escalation reason codes (`missing_scope_escalated`,
  `empty_scope_escalated`, `unmapped_or_cross_cutting`, `unresolvable_path`)
  must carry every bounded envelope scenario. An unauthorised envelope
  selection fails closed (`envelope_not_authorized`, exit `2`).

No GitHub `paths:` filter and no job-level `if` may replace the selector for a
required gate (task 516 wiring).

### Bounded PR envelope, coverage and retention

The approved bounded PR envelope (`BOUNDED_PR_ENVELOPE`) is a maximum
**15-minute** job (`900 s`), matched base+candidate arms on the bounded
read/options scenario group (`baseline_1x`, `read_3x`), at most **1**
confirmation rerun within budget, scratch **<= 3 GiB**, and **7-day** sanitized
artifact retention (bounded size, no credentials, no raw samples, no absolute
host paths). Coverage is API-first and reuses the 510 scenario/fixture:

| Surface | Bounded PR coverage |
| --- | --- |
| Ingestion/FRESH publication | `baseline_1x` (fresh_1x publication inside the read cell) |
| Ingestion/APPEND publication | `append` in the full approved first-stage lane; typed not-selected in the bounded PR envelope |
| Full-dashboard read | `baseline_1x`, `read_3x` (30-sample nearest-rank p95) |
| Options read | `baseline_1x`, `read_3x` (200 ms target caveat below) |
| Contractual counters | exact-oracle correctness, SQL `pg_delta`, storage, resource peaks, queue depth, database bytes |
| Apply/render/export (browser) | **unmeasured** — the 510 reference records it unmeasured; re-entry requires a separately authorized scenario |
| 10x, cardinality/period growth, concurrency/sustained | **unmeasured** — requires a separately PO-authorized envelope; missing authorization is not capacity proof |

Heavier scale/cardinality/concurrency/sustained coverage runs only within a
separately PO-authorized envelope (`first_stage_approved` is refused for the
bounded PR lane without that decision). The existing 10×/30 s OBJ-011/C1
target, the exact-cardinality refusal target, the 200 ms p95 options target and
the `capacity_claim: none`/bounded-fixture caveat remain unchanged. Local
Windows timings (and any local `--runner-policy local` output) are
**non-capacity** and never substitute for hosted evidence.

Tests:

```powershell
uv run --no-sync pytest -q --no-cov tests/test_performance_regression.py tests/test_qualification_runner.py
uv run --no-sync pytest tests/dashboard_packages/test_qualification_first_stage_reference.py tests/dashboard_packages/test_qualification_first_stage_scenario.py -q --no-cov
```

## PR assurance gates (task 516)

`.github/workflows/ci.yml` runs two always-reporting PR assurance jobs beside the
six preserved job handles (`ci-static-and-frontend`, `ci-backend-tests`,
`ci-postgresql18-parity`, `ci-config`, `ci-deployable-images`,
`ci-host-contracts`):

- **`ci-assurance-static`** runs the canonical deterministic static-quality entry
  `.\Makefile.ps1 static-quality` on every `pull_request` (and
  `workflow_dispatch`), plus the contract tests
  `tests/test_ci_assurance_workflow.py`. The existing jobs keep their canonical
  entries for template compliance, frontend lint/tests and the full backend
  suite.
- **`ci-assurance-performance`** runs the canonical bounded performance entry
  `.\Makefile.ps1 performance-gate` with the approved PR envelope. Its job
  timeout is at most 15 minutes; the runner uses an isolated
  `mkobi-qual-<run_key>` Compose project and run-scoped scratch, cleans up with
  `if: always()`, and uploads sanitized artifacts retained 7 days.

The live `in-required-ci` ruleset (`30135882`, observed read-only on 2026-12-27)
requires nine contexts with the strict up-to-date policy:

- `ci-static-and-frontend`
- `ci-backend-tests`
- `ci-postgresql18-parity`
- `ci-config`
- `ci-deployable-images`
- `ci-host-contracts`
- `ci-assurance-static`
- `ci-assurance-performance`
- `agent-review`

The first eight required checks are pinned to their source GitHub Actions
(`integration_id` 15368); `agent-review` is pinned to GitHub App
(`integration_id` 6375994) and is the independent reviewer verdict mechanism,
never a GitHub approval review, and a commit status with the same context never
substitutes for the App check. The live `pull_request` rule requires zero
approving reviews and no code-owner review, does not dismiss stale reviews on
push, does not require approval of the most recent push, requires
`require_extra_approval_for_unattributed_changes: true`, sets
`required_review_thread_resolution: false` and allows merge commits only
(`allowed_merge_methods: ["merge"]`); `.github/CODEOWNERS` on `main` remains
`* @mkobot` but is not a required approval. The ruleset sets the strict
up-to-date policy: a pull request whose base moved must be updated and its
required checks must pass again before it can merge. The reviewer verifies the
other eight required checks are `success` on the exact head SHA, re-reads the
head immediately before publishing, and publishes the SHA-pinned `agent-review`
check run through the GitHub Checks API with the operation-local
`GH_REVIEW_TOKEN` minted on demand by the shared trusted review command; the
procedure is the
[PR review lane reference](../../.agents/skills/validate-implementation/references/pr-review-lane.md)
and
[agent-verification-playbook Recipe 18](../99-reference/agent-verification-playbook.md#recipe-18--revision-pinned-pr-review-with-the-process-local-gh_review_token).
The ruleset, `.github/CODEOWNERS` and every GitHub setting are unchanged by this
documentation. The six existing handles, triggers (`pull_request`,
`workflow_dispatch`), `contents: read` permission, concurrency group, pinned
action SHAs and per-job timeouts are unchanged; there is no `push` trigger, no
workflow `paths:` filter and no job-level `if` skip for a required gate.

### Canonical static-quality entry

```powershell
.\Makefile.ps1 static-quality
```

`.\Makefile.ps1 static-quality` is host-only and accumulates failures: it runs
`tests/test_api_layering.py` and `tests/test_architecture_hygiene.py` (pure-AST
guards, no `mkobi` import), then `npm --prefix frontend run --silent static:knip
-- --reporter json` (blocking `files`, `dependencies` and `devDependencies`;
`exports`/`types` counted as advisory; generated API and test fixtures ignored
by `frontend/knip.json`) and `npm --prefix frontend run --silent static:jscpd --
--reporters json` (20 lines / 100 tokens via `frontend/.jscpd.json`). Tool
reports go to a temporary directory that is removed on exit; no production file
is mutated. The temporary reports are compared with the single manifest
`tests/fixtures/static_quality_exceptions.json` by
`.ai/tools/static_quality_gate.py`, which reuses the 514 manifest
schema/expiry metadata validation.

- **Matching:** knip unused files are matched by repository-relative path
  (`frontend/...`); jscpd clone pairs are matched by the normalized sorted set
  of involved repository-relative paths (stable under line drift, with the
  entry's fingerprint and owner/rationale/re-entry metadata validated). Any
  unused dependency/devDependency is an unlisted violation because the reviewed
  baseline is zero.
- **Ratchet:** an observed blocking finding absent from the manifest, a manifest
  entry with no observed finding (stale), missing metadata, an expired re-entry,
  or a malformed/missing tool report fails non-zero. Exit codes are `0` clean,
  `1` findings, `2` unavailable/invalid tool report, `3` usage.
- **Controls:** the committed repository is the positive control when its
  reviewed baseline matches the tool reports; isolated `tmp_path` fixtures run
  the real pinned knip and jscpd tools with a deliberate unused file/dependency
  or clone and assert the unlisted failure. The pure-AST manifest negative
  controls remain in `tests/test_architecture_hygiene.py`.

`tests/test_ci_assurance_workflow.py` pins the workflow contract (six preserved
handles and their pre-516 shape, triggers, permissions, pinned actions,
always-reporting jobs, cleanup, 7-day artifacts) and the selection logic below.

### Canonical bounded performance entry

```powershell
.\Makefile.ps1 performance-gate --route-only --base-sha <40-hex> --candidate-sha <40-hex> --changed-paths-file <json>
.\Makefile.ps1 performance-gate    # reads the PERF_* environment from the CI job
```

`.\Makefile.ps1 performance-gate` never measures anything itself: it calls
`.ai/tools/performance_regression.py route` (typed `mkobi.impact-routing/v1`
decision written to `routing.json`) and then `run` (matched base/candidate plus
fixed reference comparison, written to `report.json`), reusing
`.ai/tools/qualification_runner.py` as the single-revision executor. It
materializes disposable base/candidate origin worktrees (`git worktree add
--detach`) only when the typed decision is `runtime_required`, and removes them
with `git worktree remove --force` in a `finally` block. `--route-only` writes
only the routing decision for local evidence.

The CI job passes `github.event.pull_request.base.sha` and
`github.event.pull_request.head.sha` as `PERF_BASE_SHA`/`PERF_CANDIDATE_SHA`,
the merge commit `github.sha` as `PERF_MERGE_SHA` (and `--workflow-sha`), and
`github.ref` as `PERF_LANE_REF`; the job checkout uses `fetch-depth: 0` only for
this lane so both PR revisions are available for the origin worktrees. The
bounded envelope (`pr_bounded`) is the approved maximum 15-minute wall,
`baseline_1x`/`read_3x` read/options cells, at most 1 confirmation rerun,
scratch <= 3 GiB and 7-day sanitized artifact retention. Artifacts are
`assurance-performance-<run_id>-<run_attempt>` containing `event.json`,
`routing.json`, `report.json` and `cleanup.json`; a verification step fails the
job if a required file is absent or above the 16 MiB bound, and cleanup/upload
run with `if: always()`.

Selection is 515's conservative typed decision: deterministic checks always run
on every PR; runtime comparison is `runtime_required` for performance-relevant
changes and for shared/cross-cutting/unknown/empty/missing scope (all bounded
relevant scenarios); only the reviewed non-impact allowlist (for example
documentation-only or planning metadata) records `runtime_skip_non_impact` with
a reason, never skipping deterministic checks; invalid routing fails.
Detected regression (median-gated greater than +10 % slowdown on a
noise-stable comparison, with the approved CPU-percent 5.0 pp floor, memory
32 MiB floor, advisory single-observation publication stages on `pr_bounded`
and the envelope-aware noise threshold of 15 % on `pr_bounded` and 5 %
elsewhere; `PERF-R19`/`PERF-R20`), missing/inconclusive/unavailable required
evidence, invalid reference, invalid routing, an unauthorized skip or a
resource/cleanup failure fails the gate non-zero (`1` fail/regression/invalid
reference, `2` inconclusive/unavailable no-pass, `3` usage). Hosted PR evidence
is read-only via the 521 protocol after the Product Owner pushes the branch and
opens the PR; no agent pushes or dispatches.

## Coverage Areas

| Area          | Description                                              |
| ------------- | -------------------------------------------------------- |
| **API**       | All endpoint handlers, request validation, auth, errors  |
| **Processing**| Data upload, parsing (Polars), transformation, aggregation |
| **Auth**      | Login, registration, JWT creation/verification, password change |
| **Config**    | Settings loading from all sources, priority, validation  |
| **Security**  | Password hashing, token creation, rate limiting          |
| **Models**    | Pydantic model validation, StrEnum serialization         |
| **Repositories** | Data access layer, query correctness                  |

**Worker frame preparation is still inline.** `src/mkobi/workers/data_worker.py`
keeps its CSV frame preparation inside the processing transaction body. A typed
extraction into a separate preparation module (QLT-008) is pending plans 05 (typed
worker errors) and 06 (artifact lifecycle) on the integrated branch, so no
`csv_preparation` module and no focused preparation tests exist on this baseline.
`tests/test_data_worker.py` stays the behaviour gate for the inline path; when the
extraction lands, it needs its own focused tests rather than a rewrite of the existing
ones.

## Key Patterns

### Async Tests

All async tests use `pytest.mark.asyncio`:

```python
@pytest.mark.asyncio
class TestAuthService:
    async def test_login_success(self, auth_service):
        result = await auth_service.login("user@example.com", "password")
        assert result is not None
```

### Mocking

Repositories and external services are mocked at the service layer:

```python
@pytest.fixture
def mock_user_repo():
    mock = AsyncMock()
    mock.get_by_email.return_value = None
    return mock
```

### Settings Cache

`mkobi.config` memoises `Settings` in a module-level `_settings`, and
`clear_config_cache()` is its only reset. The autouse `_reset_config_cache`
fixture clears that cache before every test and rebuilds it after the test's
environment changes have been undone, so a test that mutates `os.environ` cannot
leak its configuration — including a foreign `JWT__SECRET_KEY` — into the next
one, whatever the execution order.

The harness value is restored by the fixture that branches it, not by a global
teardown hook. `TestSettingsBase.clean_env` raises
`UPLOAD__DATA_VOLUME_BUDGET_BYTES` to the guarded-tier value through
`monkeypatch`, so its undo runs in the fixture's own ordered teardown. A raw
`os.environ` write there would be reinstalled by a later `monkeypatch` undo after
`_reset_config_cache` had restored the canonical value, and the next module's
reconciler would take the aggregate-budget sweep branch against doubles that do
not accept it. The ordered pair in `tests/test_config.py` pins the contract, and
`tests/test_data_worker.py` asserts the post-condition after earlier modules.

The manual `clear_config_cache()` calls inside tests are load-bearing, not
redundant: a test that changes the environment and then reads configuration
mid-test needs the cache cleared *before* that read, and teardown runs after it.

### Database Isolation

Tests that need database access use the `async_db_session` fixture, which opens a
nested transaction (SAVEPOINT) and rolls it back when the test ends:

```python
async def test_create_user(async_db_session, test_user):
    # test_user is created inside the fixture's SAVEPOINT
    assert test_user["email"].endswith("@example.com")
```

**This is not full per-test isolation.** `Session.commit()` inside a test commits
the session's *root* transaction, and the fixture's SAVEPOINT rollback does not
undo it. A committed row persists in the test database and is visible to every
later test. A test that commits rows is therefore responsible for deleting them
before it ends: the compensating `delete(...)` blocks shipped in such tests are
load-bearing, not redundant, and must not be removed.

A test that needs to observe or shape **global** state scopes its reads and writes to
the rows it owns instead of clearing a shared table, because a committed delete is a
row the rest of the session can no longer find. `tests/test_users_api.py::TestDeleteAccount::test_admin_cannot_delete_self`
is the reference: the production guard reads the whole `users` table, so the test
deletes only *foreign* `ADMIN` rows and deliberately does **not** commit them — the
request shares the session, so the guard sees the pending deletes, and the fixture's
SAVEPOINT rollback restores those rows for every later test. It asserts its own state
by selecting the uuid-suffixed addresses it created, never a global row count.

**Fixture-owned rows are the fixture's to delete.** The rule above is per test, and it
binds fixtures just as hard: a fixture that commits rows per test deletes them in its own
`finally`, keyed to the ids it created in that test, so no later module sees a population
it did not create. `tests/dashboard_packages/test_theiss_v2_browser_targets.py` is the
example: its `prepared` fixture yields and, in `finally`, deletes exactly the three
dashboards it created (graph and layout removal is the production cascade, not a broad
delete). The package-scoped browser-stage server owns its database session for the same
reason — a module-scoped fixture outlives every function-scoped session fixture. That is
not a licence to leave rows behind: the teardown above is what removes them.

A test that reads a **paginated** collection whose order the production query does not
define (no `ORDER BY`) walks every page and asserts over the whole collection; asserting
over page one alone makes the result depend on what earlier tests committed.
`tests/test_accessible_dashboard_filter.py::TestGraphsListAccessScope` is the reference:
its admin and non-admin graph and layout assertions traverse every page and still assert
the exact set (or superset) over the whole collection — tightened, not weakened.

**A shared read-only observation is detached, and the mutation lane stays independent.**
`tests/dashboard_packages/test_theiss_v2_managed_batch_rehearsal.py` runs one real
rehearsal per module for its read-only cases: a function-scoped `provisioned` fixture
caches the result on the module, and `shared_observation` hands each case its own clone
of a snapshot taken after the chain retired its batches. The clone is rebuilt field by
field (not `deepcopy`), because per-chart row counts must be detached per chart; a case
that mutates its copy cannot change what a sibling reads. A case selected alone still
runs the rehearsal it needs. The two cases that measure reconciler cleanup keep the
function-scoped `rehearsed` fixture and never share the observation.

## Historically known deliberate red signals

No non-green signal is expected on this repository today. One bound was once
expected to stay non-green and is recorded below so a future maintainer does
not read its history as a random failure, a flake, or a broken branch. It was
not "fixed" by making a test pass.

| Signal | Where it appears | Status | Tracking |
|---|---|---|---|
| Task 028 bound (historical) | no code or test change; the task lives at `.ai/tasks/done/028-apply-approved-import-bounds_DONE.yaml` with `status: done` | **Resolved** — accepted as a historical carry-forward (`codex_acceptance_recovery_20261124`; approved candidate `19038507`, bounds application `6268c023`) against the approved bounds manifest `.ai/plans/codex/29-theiss-b07-approved-bounds.json`; it was once blocked on the Codex-owned `G-SIZING` sizing manifest | [Sizing gate](../../.ai/plans/codex/29-theiss-b07-sizing-gate.md), [roadmap](../../.ai/plans/codex/theiss-roadmap.md) |

Consequences for a targeted run:

- `.\Makefile.ps1 test-select tests/dashboard_packages -q` has no expected
  failure. The installed-release module is green: the wheel it builds and
  installs carries every package, the handlers and all six Theiss resources
  (below).
- The 028 bound produced no failing test while it was blocked. Its only evidence
  commit was a coherence check of the existing limits (`tests/test_config.py`),
  and the sizing manifest it needed was a human/Codex decision, not an
  implementable change. It was resolved later as the historical carry-forward
  recorded in the row above (`codex_acceptance_recovery_20261124`, approved
  candidate `19038507`, bounds application `6268c023`).
- The default suite makes **no network request** for installed acceptance: the
  installed-release module is selected deterministically, and the one test that
  really builds and installs a wheel is marked `release` and deselected by
  `addopts = "… -m 'not release'"`. See
  [Installed release acceptance is explicit](#installed-release-acceptance-is-explicit).

### Closed defect — the built wheel ships the package

**Symptom (fixed).** `pip wheel` of this repository used to produce a wheel of
about 3.9 KB containing the `dist-info` directory and nothing else: zero `.py`
files and zero `.json` resources. Installed into a clean environment that wheel
could not import `mkobi`, and `mkobi.dashboard_packages.theiss` (and its six JSON
files) was absent, so a packaged deployment could not load the trusted Theiss
resource.

**Cause.** `pyproject.toml` declared

```toml
[tool.setuptools.packages.find]
where = ["src"]
include = ["mkobi", "mkobi.*"]
namespaces = false
```

while `src/mkobi/` has **no** `__init__.py` (`src/mkobi/settings/` and
`src/mkobi/workers/` likewise have none). With `namespaces = false`, setuptools
discovered only regular packages — directories with an `__init__.py` — and found
no top-level `mkobi` package, so nothing under `src/mkobi/` was shipped.

**Fix.** `[tool.setuptools.packages.find]` now sets `namespaces = true`, so the
implicit namespace root and its subpackages are discovered. The layout itself is
unchanged and `[tool.setuptools.package-data] "mkobi.dashboard_packages.theiss" =
["*.json"]` is untouched.

**Observed result.** At the time of measurement, `uv build --offline --wheel`
produced `mkobi-1.0.8-py3-none-any.whl` with 154 members, of which 143 were
`.py` files and 6 were `.json` resources, and the member list included
`mkobi/app.py`, `mkobi/main.py`,
`mkobi/workers/ingestion_batch_worker.py` and
`mkobi/dashboard_packages/theiss/preprocessing.py`. That count is an
**observation, not a contract**: it depends on the tree at the moment of
measurement, so it may drift as files are added or removed. The verifier below
asserts package and resource **membership**, not member counts. The same result
was observed from a synthetic copy of the candidate through `pip wheel`.

**Where the contract lives.** `tests/dashboard_packages/test_theiss_installed_release_check.py`
asserts it at two levels. In the **default** suite,
`test_built_wheel_ships_every_package_and_declared_resource` composes the member
list a correct `namespaces = true` finder produces from the source layout and
checks the runtime entry points and all six resources; the empty-artefact and
missing-worker cases are `test_empty_wheel_fails_the_same_membership_contract`
and `test_a_wheel_without_the_runtime_entry_point_is_rejected`, so a regression
to a metadata-only wheel fails instead of silently passing. In the **explicit
release invocation** (below) the real wheel is built, installed into a fresh
virtual environment outside the checkout, and asked to load its own resources.

### Installed release acceptance is explicit

Building a real wheel and installing it needs a build toolchain and the locked
dependencies. The default suite therefore never does it: `addopts` deselects the
`release` marker, so `.\Makefile.ps1 test` and every `test-select` selection stay
deterministic and offline. The harness module is still a normal importable module
and its report, preflight and command contract are covered by the default suite.

The explicit run is a **release gate**, not an ordinary test. It needs an
operator-supplied offline wheelhouse that holds every wheel `uv.lock` pins for
the release interpreter, and it refuses to start — before copying or building
anything — when a wheel is missing, the wheelhouse is absent, or a wheel's
digest disagrees with the lock. Missing wheels are reported as one bounded
preflight error in lock order.

**What runs the check (task 086).** The harness imports its project dependencies
(`mkobi`, FastAPI, Starlette) at import time and its build stage invokes `uv`, so a
plain `python:3.12-bookworm` container cannot run it: the import fails before the
preflight is ever reached. The documented entry is therefore the repository's own
derived `tools` image, built by `docker/docker-compose.override.yml` from the `dev`
stage of `docker/Dockerfile` (which starts at the `base` stage: `uv`, `libmagic1`,
then a locked `/app/.venv`).

The **upstream `python` base digest is not that image**: `python:3.12-slim-bookworm@sha256:54c85f3c…`
is the Dockerfile's `FROM` line and carries no `/app/.venv`, so a command that pins it
cannot execute `/app/.venv/bin/python` — it fails at OCI process creation before any
wheelhouse check runs. The documented command therefore pins the **derived** image's
recorded immutable identity, not the base digest and not the mutable `mkobi-tools:latest`
tag:

```text
mkobi-tools@sha256:b73389d3cdaa2eccdbb0d088b924514f1c5c84b4468525a496648ec624c1be86
```

That identity is the local content id of the build on this host; a build with no registry
`RepoDigest` is recorded by content id (`sha256:<64 hex>`). Reprint it before using the
command on another host:

```bash
# 0. Build the derived tools image and record its immutable identity. A pushed
#    build reports a RepoDigest; a local-only build reports a content id instead.
#    Neither the upstream FROM digest nor the mutable tag is an identity here.
docker compose -f docker/docker-compose.override.yml build tools
docker image inspect --format '{{index .RepoDigests 0}}' mkobi-tools:latest  # registry form
docker image inspect --format '{{.Id}}' mkobi-tools:latest                    # local content id
```

```bash
# 1. Provide the approved wheelhouse. The preparation list is the verifier's own
#    callable result, not a hand-rolled filename filter: the locked wheels the
#    pinned interpreter's tag set selects, plus the two pinned build tools
#    (setuptools==84.2.1, wheel==0.48.0). See "Prepare the wheelhouse" below for
#    the exact command that prints it.
WHEELHOUSE=/opt/mkobi-wheelhouse        # operator-owned, outside the checkout
ARTIFACT_ID="mkobi-1.0.8-$(git rev-parse --short HEAD)"
IMAGE=mkobi-tools@sha256:b73389d3cdaa2eccdbb0d088b924514f1c5c84b4468525a496648ec624c1be86
# One name per invocation, derived from the artifact id and this run's token:
# mkobi-release-bootstrap-<artifact id, unsafe characters replaced by '-'>.inv-<8 hex>,
# truncated so the whole name fits Docker's 128-character limit (prefix, slug,
# separator and 8 hex; the slug takes whatever is left — 91 characters for this
# 24-character prefix). --rm cannot remove
# the container once the client is signalled, so this name is what the settle in
# step 3 settles — and it settles only a container carrying this token's labels.
INVOCATION="$(openssl rand -hex 4)"
BOOT_NAME="mkobi-release-bootstrap-$ARTIFACT_ID.inv-$INVOCATION"
# 2. A writable, owned evidence directory. `mkdir -m 700` makes it owned by the
#    operator, whose uid:gid the container runs as below, so Docker never creates
#    it as root and the container never writes into the read-only checkout.
EVIDENCE="$PWD/evidence" && mkdir -p -m 700 "$EVIDENCE"

# 3. Run with networking disabled. The check itself is index-free
#    (pip --no-index --find-links, uv offline with a cache seeded from the
#    wheelhouse); the network namespace is the outer guarantee.
#    --workdir is the read-only checkout: it is the import root, and PYTHONPATH
#    names it explicitly so nothing is installed and nothing is written there.
#    PYTHONDONTWRITEBYTECODE keeps the interpreter from writing __pycache__ into
#    that read-only tree; PYTHONUNBUFFERED keeps the document from being lost past
#    the process exit.
#    The invocation token is written as the container's ownership labels, so the
#    settle can tell this run's container from a same-named one that is not.
#    The bound is TWO steps, because either alone is not a deadline:
#      (a) `timeout` is the run's own WALL DEADLINE for the docker client: TERM at
#          1800 s, and --kill-after SIGKILLs a client that ignores it. It exits
#          124 on TERM and 137 when it had to SIGKILL; both mean "deadline fired".
#      (b) a settle that proves ownership before it removes: it reads the name's
#          ownership labels, removes only a container that carries this
#          invocation's, and preserves an unproved removal's nonzero exit.
#          A name conflict created nothing, so the holder is left alone.
#          It is a no-op on a normal early exit.
#    `--stop-timeout` is NOT a deadline — it is shutdown grace — so it is unused.
#    `rc=$?` keeps the bound's code; the settle keeps it too when it succeeds.
timeout --foreground --signal=TERM --kill-after=30s 1800 \
  docker run --rm --name "$BOOT_NAME" \
    --label "mkobi.bootstrap.ownership=mkobi-release-bootstrap" \
    --label "mkobi.bootstrap.invocation=$INVOCATION" \
    --network none --read-only --tmpfs /tmp:rw,exec \
    --user "$(id -u):$(id -g)" \
    --workdir /opt/mkobi --entrypoint /app/.venv/bin/python \
    --mount "type=bind,source=$PWD,target=/opt/mkobi,readonly=true" \
    --mount "type=bind,source=$WHEELHOUSE,target=/opt/wheelhouse,readonly=true" \
    --mount "type=bind,source=$EVIDENCE,target=/opt/evidence" \
    -e "PYTHONPATH=/opt/mkobi" \
    -e "PYTHONDONTWRITEBYTECODE=1" \
    -e "PYTHONUNBUFFERED=1" \
    -e "MKOBI_RELEASE_WHEELHOUSE=/opt/wheelhouse" \
    -e "MKOBI_RELEASE_ARTIFACT_ID=$ARTIFACT_ID" \
    "$IMAGE" \
    -c "import runpy; runpy.run_module('tests.dashboard_packages.theiss_installed_release_check', run_name='__main__')" \
    --json --artifact-id "$ARTIFACT_ID" > "$EVIDENCE/installed-release.json"
rc=$?
owned=$(docker inspect --format '[{{index .Config.Labels "mkobi.bootstrap.invocation"}}|{{index .Config.Labels "mkobi.bootstrap.ownership"}}]' "$BOOT_NAME" 2>/dev/null)
if [ "$owned" != "[$INVOCATION|mkobi-release-bootstrap]" ]; then
  echo "no container created by this invocation: leaving $BOOT_NAME untouched" >&2
  exit "$rc"
fi
if settle_output=$(docker rm -f "$BOOT_NAME" 2>&1 >/dev/null); then
  exit "$rc"
else
  settle=$?
fi
# Absence is matched case-insensitively: Docker clients capitalise the same
# message differently ("error: no such object" vs "Error: No such object"), so a
# case-sensitive test would call a container that is gone "unproved".
if printf '%s\n' "$settle_output" | grep -qi -e "no such object" -e "no such container"; then
  exit "$rc"
fi
printf '%s\n' "$settle_output" >&2
exit "$settle"
```


**The scratch mount is executable.** Docker mounts a `--tmpfs` **`noexec`** by
default, so an isolated build/probe that writes a script or a seed interpreter
under `/tmp` and runs it fails with "Permission denied" unless the mount carries
`exec`. Both documented blocks therefore use `--tmpfs /tmp:rw,exec`: the mount is
writable **and** executable. Nothing else about the invocation changes — the
read-only root (`--read-only`), `--network none`, the read-only source and
wheelhouse mounts, the non-root `--user`, the `timeout` wall deadline and the
ownership settle are all unchanged.

`tests.dashboard_packages.theiss_installed_release_check.bootstrap_command`
builds exactly this `docker run` argv from the checkout, the wheelhouse, the evidence
root, the caller's uid/gid and the recorded identity; `bootstrap_shell_command` wraps
it in the bounded `timeout` statement with the owned container name (the
`bootstrap_container_name` slug plus the invocation token — not the raw artifact id
— is what `--name` and the settle both use), and the settle is
`bootstrap_settle_script`, which proves the container carries this invocation's
ownership labels before it removes it. A name conflict therefore leaves the holder
untouched, an unproved removal is reported as a failure, and a parallel run of
the same artifact never shares the name, so neither can settle the other's
container. The three mounts are written in the builder's own `--mount` form
rather than `-v`, so a host path containing `:` cannot be mis-split. The argv itself
is asserted by `test_bootstrap_command_is_the_documented_offline_invocation` and
`test_bootstrap_command_is_a_bounded_docker_run_with_a_running_deadline`; the
documented blocks above are checked against it, token for token, by
`test_the_documented_bootstrap_matches_the_command_builder` (both the full check and
the dry run; `test_the_documented_bootstrap_forms_are_both_present_and_distinct` keeps
the one-block-per-form selection honest). Because the image's `sh` is `dash`,
`test_the_documented_settle_is_posix_sh` extracts the settle **tail** (from `rc=$?`
to the end of the block) and parses that alone with `dash -n`. Parsing the whole block
instead would let an unterminated construct in the tail be absorbed by the block's own
`if … fi`; the tail-only parse rejects the bashisms `dash` refuses — process
substitution, herestrings, array assignment and an unterminated branch — so a bashism
fails the suite instead of failing the operator after the check has already run. (It
skips only when `dash` is not installed at all; this repo's test image has it at
`/usr/bin/dash`.) The command is
index-free twice over: `--network none` is the outer guarantee, and the preflight runs
before any copy or build.

**The settle checks ownership and reports the cleanup outcome.** It runs after every
bound exit. It first reads the container's ownership and invocation labels, then
attempts removal if both match this invocation. A successful removal and a daemon
response confirming the container is already absent both preserve the bound's exit
code; absence is recognised case-insensitively — the daemon prints `No such object`
on one client and `no such object` on another — so a client's casing cannot turn a
removed container into an unproved one. A connectivity or permission error is not
absence: it keeps the removal's own nonzero exit code. The script builder also
emits a cleanup marker for its caller.

| Outcome | Meaning | Exit code |
|---|---|---|
| `not_owned` | The ownership labels do not match or cannot be read, so the settle leaves the name untouched | the bound's own code (`$rc`) |
| `removed` | this invocation's container was removed | the bound's own code (`$rc`) |
| `absent` | The daemon's absence phrase (`no such object`/`no such container`, matched case-insensitively) reported the container already gone | the bound's own code (`$rc`) |
| `unproved` | the removal failed for any reason other than a reported absence, so the container may survive | the removal's own non-zero code — **never** `$rc` |

So a run whose check passed but whose cleanup could not be proved fails, and a timed-out
run (`124`/`137`) stays a timeout — the deadline code is not overwritten by a successful
settle. In the in-process fallback (`run_bootstrap` when the statement reports no settle
verdict of its own), the inspect is argv-only through the `DockerClient`: a failed inspect
maps to the typed `unproved` verdict, never to an assumed absence, and `BootstrapRun.ok`
is `false` for anything outside `removed`/`not_owned`/`absent`/`not_applicable` (the last
being a statement run without ownership, which claims nothing either way). Two parallel invocations
of one artifact differ in the `.inv-` token, so neither can settle the other's container.
The ownership contract is pinned by tests beside the command parity:
`test_a_name_conflict_leaves_the_pre_existing_container_untouched`,
`test_parallel_invocations_cannot_settle_each_other`,
`test_a_timed_out_run_settles_only_its_own_container`,
`test_a_failed_removal_is_a_failing_result_not_the_bound` and
`test_an_absence_that_cannot_be_proved_is_a_failing_result`.

The document-parity comparison is deliberately **structural, by decision**: the argv is
compared token for token (with the invocation token pinned on both sides, because the
documented block computes it at run time), while the settle is compared by the decisions
it makes — owned/not-owned × removal succeeded/failed — not by its shell spelling, whose
shape is the doc's readable form and the builder's literal script respectively.
`test_the_settle_comparison_rejects_a_degraded_documented_statement` pins the comparison
itself with three mutations: no ownership pre-check, a removal before the read, and a
suppressed removal (`|| true`) each fail it, so the parity test cannot pass on the very
defects 095 removed.

**The dry run (task 086).** Add `--dry-run` to stop after the lock and digest
preflight. It prints one versioned document
(`mkobi.release-dry-run/v1`), acquires nothing — no build, no install, no `uv`, no
process — and exits `0` when the wheelhouse is complete and every digest matches,
`2` when it is refused. It is the same bounded `docker run` line as step 3, with
`--dry-run` appended to its arguments after `--json --artifact-id <id>`:

```bash
timeout --foreground --signal=TERM --kill-after=30s 1800 \
  docker run --rm --name "$BOOT_NAME" \
    --label "mkobi.bootstrap.ownership=mkobi-release-bootstrap" \
    --label "mkobi.bootstrap.invocation=$INVOCATION" \
    --network none --read-only --tmpfs /tmp:rw,exec \
    --user "$(id -u):$(id -g)" \
    --workdir /opt/mkobi --entrypoint /app/.venv/bin/python \
    --mount "type=bind,source=$PWD,target=/opt/mkobi,readonly=true" \
    --mount "type=bind,source=$WHEELHOUSE,target=/opt/wheelhouse,readonly=true" \
    --mount "type=bind,source=$EVIDENCE,target=/opt/evidence" \
    -e "PYTHONPATH=/opt/mkobi" \
    -e "PYTHONDONTWRITEBYTECODE=1" \
    -e "PYTHONUNBUFFERED=1" \
    -e "MKOBI_RELEASE_WHEELHOUSE=/opt/wheelhouse" \
    -e "MKOBI_RELEASE_ARTIFACT_ID=$ARTIFACT_ID" \
    "$IMAGE" \
    -c "import runpy; runpy.run_module('tests.dashboard_packages.theiss_installed_release_check', run_name='__main__')" \
    --json --artifact-id "$ARTIFACT_ID" --dry-run > "$EVIDENCE/dry-run.json"
rc=$?
owned=$(docker inspect --format '[{{index .Config.Labels "mkobi.bootstrap.invocation"}}|{{index .Config.Labels "mkobi.bootstrap.ownership"}}]' "$BOOT_NAME" 2>/dev/null)
if [ "$owned" != "[$INVOCATION|mkobi-release-bootstrap]" ]; then
  echo "no container created by this invocation: leaving $BOOT_NAME untouched" >&2
  exit "$rc"
fi
if settle_output=$(docker rm -f "$BOOT_NAME" 2>&1 >/dev/null); then
  exit "$rc"
else
  settle=$?
fi
# Absence is matched case-insensitively: Docker clients capitalise the same
# message differently ("error: no such object" vs "Error: No such object"), so a
# case-sensitive test would call a container that is gone "unproved".
if printf '%s\n' "$settle_output" | grep -qi -e "no such object" -e "no such container"; then
  exit "$rc"
fi
printf '%s\n' "$settle_output" >&2
exit "$settle"
```

The document carries `schema_version`, `verdict` (`ok`/`refused`), `ok`,
`codes` (stable `DryRunPreflight` codes: `wheelhouse_unset`, `wheelhouse_absent`,
`lock_unusable`, `wheels_missing`, `wheels_mismatched`), `locked_wheels`,
`missing_wheels`, `mismatched_wheels`, `build` (always `not_attempted`),
`network` (always `none`) and `wheelhouse` (always `<release-wheelhouse>`). Wheels
are named by **file name**, so no local path and no credential enters the
document, and `passing`/`identity` stay `false`/`null`: a preflight is not an
artefact identity. Because the document is refused with a non-zero exit, a
caller reads `codes` rather than parsing the message:

```json
{ "verdict": "refused", "ok": false, "codes": ["wheels_mismatched"],
  "mismatched_wheels": ["beta_dependency-2.0-py3-none-any.whl"],
  "missing_wheels": [], "build": "not_attempted", "network": "none" }
```

A **rehearsal** of this command needs no registry: build a synthetic lock and a
disposable wheelhouse beside it, and name the lock explicitly with
`MKOBI_RELEASE_LOCK=/opt/wheelhouse-lock/uv.lock` (mounted read-only). The
documented commands above leave that variable unset, so the release run always
reads the checkout's own `uv.lock`; a rehearsal sets it so a synthetic cache can
be proved `ok`, `wheels_missing` and `wheels_mismatched` without acquiring any
package.

**Prepare the wheelhouse.** The preparation list is the verifier's own
compatibility result, not a hand-rolled filename filter. The module prints it as
one JSON document (`mkobi.wheelhouse-plan/v1`) and acquires nothing:

```bash
# The preparation list is the verifier's own compatibility result: the locked wheels
# selected by the pinned interpreter's tag set, plus the two pinned build tools. The
# preflight and the digest check consume the same result, so they cannot disagree.
uv run python -m tests.dashboard_packages.theiss_installed_release_check --wheelhouse-plan
```

The chosen interpreter's tag set is what decides the list, so run the plan with the
**verifier interpreter** — the tools image's `/app/.venv/bin/python`, not whatever
`uv run` resolves on the host. A host interpreter (for example Python 3.14 on a
developer machine) has a different `sys_tags()` and would publish a different list
than the one the offline check actually consumes.

The document's `requirements` are exactly `locked_wheels + toolchain`: the locked
wheels the pinned `cp312` interpreter can install (the same selection
`preflight_wheelhouse` and `verify_wheelhouse_digests` consume through
`parse_lock_wheels`), followed by the two pinned build tools **`setuptools==84.2.1`**
and **`wheel==0.48.0`** (the project's `build-system.requires`, pinned here because
they are not candidate distributions in `uv.lock`). A wheelhouse prepared from
`requirements` holds every wheel the offline run needs: the locked-wheel selection,
which is exactly what `preflight_wheelhouse` and `verify_wheelhouse_digests` consume
through `parse_lock_wheels`, plus the two build tools the isolated build installs
from the same wheelhouse. Preparation and verification therefore read one
compatibility result and cannot disagree about the locked wheels. When the lock is
missing or selects no wheel, the command emits a refused document with
`"codes": ["lock_unusable"]` and exits `2`; it spawns no subprocess and touches no
wheelhouse.

The command prints the sanitised report through the module logger and exits `0`
only when every stage is `ok`; `2` means the configuration was refused (no
wheelhouse, no artifact id, an unusable lock) and `1` means the artefact failed a
stage. The same check runs through pytest when the operator names it:

```bash
MKOBI_RELEASE_WHEELHOUSE=/wheelhouse MKOBI_RELEASE_ARTIFACT_ID=mkobi-1.0.8-abc1234 \
  uv run pytest tests/dashboard_packages/test_theiss_installed_release_check.py -m release -q
```

**Machine-readable capture (task 045).** Add `--json` to write one versioned
document to **stdout** while every operator line stays on **stderr**, so a caller
can redirect stdout straight into evidence without filtering logs:

```bash
MKOBI_RELEASE_WHEELHOUSE=/wheelhouse MKOBI_RELEASE_ARTIFACT_ID=mkobi-1.0.8-abc1234 \
  /app/.venv/bin/python -m tests.dashboard_packages.theiss_installed_release_check --json \
  > /evidence/installed-release.json
```

The document carries `schema_version`
(`mkobi.installed-release-evidence/v1`), `verdict`, `passing`, an `identity` block
(artifact id, actual wheel SHA-256, distribution and the trusted resource hashes
from the completed installed stage) and the full sanitised `report`. Exit codes
are unchanged. A run that is refused (`exit 2`) or fails a stage (`exit 1`) emits
the document with `"passing": false` and `"identity": null` — it can never emit a
passing identity, so 045 must treat only `"passing": true` as a pass and must
distinguish a `"refused"` verdict from a stage failure.

`identity.resource_sha256` names **every** pinned resource role, including the
package's own `manifest.json` (the installed probe hashes it like the declared
resource files, and the role probe reports it in the same map as its
`manifest_sha256`). The role preflight requires exactly that set: a missing
`manifest.json` or any other pinned resource, an extra entry, a non-SHA-256 digest
and any verdict/identity contradiction are refused before a probe starts, and the
manifest digest is bound into the comparison rather than left optional.

Either way the answer for the **G-INSTALLED** gate is the artifact identity the
report carries: `artifact_id`, the wheel `sha256`, the wheel `version`, and the
`distribution` (`mkobi==1.0.8`). The report names the wheelhouse by the fixed
`<release-wheelhouse>` marker, so no operator path enters the evidence.

**API and worker role parity.** The wheel stages answer what the artefact
carries, not whether the deployed API and worker images run the same candidate.
The same harness exposes that as a **separate** invocation —
`collect_role_evidence` probes one role per image (no checkout mount) and
`compare_role_reports` refuses a source-shadowed role or a disagreeing artefact,
processor, queue, migration head or staging handoff. It is not run by the wheel
check above; the live image run is operator-owned, and the harness ships the
ready commands and the parity logic covered by the default suite.

**The 045 → 046 handoff.** `run_role_parity` (task 067) is the one operator
command that wires an accepted 045 capture into the 046 parity check:

1. It reads the **accepted** `mkobi.installed-release-evidence/v1` document —
   the `--json` stdout of the installed release check above — and the explicit
   G-B07 candidate inputs.
2. Before starting any probe it refuses, with a distinct `preflight_refused`
   outcome, an unreadable or non-passing document, a verdict that contradicts a
   passing identity, a candidate id that differs from the document's, a wheel or
   resource digest that is not a full SHA-256, a resource map that does not name
   exactly the pinned roles (including `manifest.json`), a role image that is not
   a whole `name@sha256:`-pinned reference, a missing owned network, incomplete or
   malformed database coordinates, a missing or non-UUID staging run id, a
   non-finite timeout and an env file that carries any key other than the
   approved credential (or repeats it, leaves it empty or omits its value). A
   refused run invokes no container at all.
3. It binds both role commands to the same validated contract — the same
   digest-pinned images, owned network, database **coordinates** (`DATABASE__HOST`,
   `PORT`, `DBNAME`, `USER`) and shared staging volume — so no digest map is typed
   by hand and both probes receive identical evidence.
4. It starts both role probes **before** awaiting either — the API's staging
   handshake cannot finish until the worker answers — and bounds the pair with
   one finite deadline, the request's own timeout. It then reports
   `parity_ok` or `parity_failed` with the comparator's stable reason codes, and a
   pair that did not settle inside the deadline as the distinct `parity_timeout`.
   On every exit path it removes only this run's own `handshake/challenge` and
   `handshake/response` (through the `BatchStaging` guard, and only when the
   staging source is an absolute host path — a named volume is left to the
   containers); the per-run namespace and any unrelated staging data survive,
   including when a probe overran the deadline — a late probe clears this run's
   pair once more when it finally returns, so no stale handshake is left behind.

**Owned role containers are stopped at the deadline.** A `docker run` client
timeout kills the *client*, not the container it created, and `--rm` removes a
container only when the daemon itself sees it stop — so a probe killed at its
bound can leave its container running. Both role commands therefore carry a
unique, run-scoped `--name` (`mkobi-role-probe-<run-uuid>-<role>`) and ownership
`--label`s (`mkobi.probe.ownership`, `mkobi.probe.run` = the validated run UUID,
`mkobi.probe.role`), all derived from the request's validated staging run UUID.
Once the shared deadline is reached, `ContainerLifecycle.settle` inspects each of
the run's own containers, proves ownership from those labels, stops **only** the
ones it proved (`docker stop -t 5`), and polls `docker inspect` until each is
terminal or the finite `cleanup_timeout_s` allowance (15 s) runs out. Its verdict
per role is recorded in the comparison document as `container_cleanup`
(`not_present`, `terminal`, `stopped` or `unproved`). A container that is absent
was already removed by its own probe; a same-named container without this run's
labels is **never** stopped, and any container whose state cannot be proved is
`unproved`. An unproved cleanup adds the `container_cleanup_unproved` reason and
forces `parity_failed` (or keeps a timed-out pair a `parity_timeout`), so failed
cleanup can never yield `parity_ok`. The credential snapshot is removed only
after both probes *and* their owned containers have settled. A probe that returns
after the deadline keeps its `probe_timeout` verdict: its late client error is not
reinterpreted as a refusal.

**Failed handshakes are cleared on an owned named volume too.** An absolute bind
staging path is reachable from the host, so the run clears its own
`handshake/challenge` and `handshake/response` there through the existing
`BatchStaging` guard with the exact run UUID. A Docker **named volume** is
reachable only inside a container, so `NamedVolumeHandshakeCleaner` starts **one**
bounded, offline cleanup container: it mounts exactly that volume at the staging
root (`type=volume,source=<volume>,target=<staging_root>,readonly=false`), joins
no network, runs the `--entrypoint` role interpreter of the digest-pinned API
image (`RoleTransport.cleanup_image`) against the installed distribution, and is
identified like a role container (`mkobi-role-probe-<run-uuid>-cleanup`, same
ownership labels). It passes only the run UUID and the two fixed references, and
executes `BatchStaging.remove` — never a recursive delete — so an unrelated
namespace and every other file on the shared volume survive. The container prints
one marker line with a boolean per reference; the run reports `cleaned` only when
it ran cleanly **and** both references are absent. Any other result — a missing
cleanup image, a refused argv, a crashed or silent container, or a surviving
reference — is the typed `handshake_cleanup_failed` reason in the comparison
document, and it forces `parity_failed` (never `parity_ok`). The volume itself is
never removed: `docker volume rm` is not part of this path, and a per-run
namespace directory is left in place. `handshake_cleanup` records `cleaned`,
`not_required` or `failed` in the comparison document. The cleanup container is
owned and named like a role container, so it is settled through the same
`ContainerLifecycle` as the role containers: a `docker run` client killed during
the cleanup cannot leave it running, and a cleanup container that cannot be proved
gone makes the cleanup `failed`. An injected collector or lifecycle owns its own
staging, so the cleanup container runs only for the real collector unless a
cleaner is supplied explicitly.

**Credentials never appear in argv.** A database password is *not* forwarded as a
`--env` pair, which is visible in `ps`. The operator instead supplies an
`--env-file`: `ParityRequest.env_file` names it, and the command validates that
the file exists, is mode `0600` and does not live inside the evidence tree before
any probe starts. It then **parses** the file: only the approved credential keys
(currently `DATABASE__PASSWORD`) may appear, each exactly once with a non-empty
`KEY=VALUE` value, so a database override, a shell/runtime variable, a duplicate
credential, a bare inherited key or any unrelated entry is refused before Docker
ever sees the file. Blank lines and `#` comment lines are ignored. A value that
itself contains `=` is refused by design — including a `"quoted"` value — so there
is exactly one unambiguous `KEY=VALUE` parse and no quoting rule to get wrong; a
password that genuinely contains `=` must be changed rather than quoted. A file
that names none of the approved keys is refused too. Only the **path** is later
handed to Docker, and a path is not a secret. Both role commands carry
`--env-file <path>` — the *path* only. Docker
reads the values itself, so no secret value reaches argv, the comparison document
or the logs; a credential offered as a value is refused
(`credential_must_be_file`), and an unusable file is refused
(`credential_file_invalid`).

**The validated bytes are what Docker consumes.** After the preflight, the command
copies the parsed credential into a **private per-run snapshot** — a directory
outside the operator's tree, mode `0700`, file mode `0600` — and hands that
snapshot to *both* role commands, so validation and Docker consumption refer to
the same bytes and a later edit of the operator's file cannot change what a probe
reads. The snapshot is written by re-reading and re-validating the operator's file
once more, so the bytes Docker consumes are bytes that passed the same parse;
because it is a copy, an operator edit made after the preflight has no effect on
the run. It is removed once both probes and their owned containers have settled,
on success and on every failure path; only its own directory is deleted, never
the operator's file.

Candidate provisioning and authorization remain with Codex; this command
verifies only what an operator supplies.

### Verifier and candidate identities

The offline wheel preflight, the bootstrap command and the candidate it grades are
**separate** identities. They are recorded separately here and never confused: the
verifier is the harness that does the checking, the candidate is the release under
check.

**Verifier (infrastructure).** The **verifier revision** is the revision of the
checkout that **ships this check** — the commit that contains
`tests/dashboard_packages/theiss_installed_release_check.py` with the
tag-intersection predicate and the executable scratch mount. It is resolved at run
time (`git rev-parse HEAD` in the verifier checkout) and recorded in that run's
evidence; this document does **not** pin a revision number, because a revision is
a property of one run, not of the recipe. Do not read a repair-record commit id
(nor any other id that predates this check) as the verifier revision.

The tools image is the derived build the invocation pins; the upstream `python`
base digest is not it (it carries no `/app/.venv`).

| Verifier identity | How it is recorded |
|---|---|
| Verifier revision | `git rev-parse HEAD` in the verifier checkout; written to the run record |
| Tools image (content id) | `docker image inspect --format '{{.Id}}'`; the value the bootstrap pins |
| Tools interpreter | `python -V` and `platform.machine()` inside the tools image |
| Tools base `FROM` | the image's Dockerfile `FROM` line — the base only, **not** the verifier |
| Build toolchain versions and hashes | the two pinned tools and their wheel SHA-256 (table below), written to the run record |
| Compatible wheelhouse manifest | one `filename` + `sha256` entry per wheel, written to the run record |

**Candidate.** The pinned release the verifier grades. Its lock digest is the
contract the wheelhouse preparation and the preflight both read.

| Candidate identity | Value |
|---|---|
| Candidate id | `theiss-b07-d28dc1a3` |
| Candidate revision | `d28dc1a3232f5c4c43e93eb0d916d0b3f4e48742` |
| Lock | `uv.lock` sha256 `3fe1a9ffef47f69d17de3882af9df98ce5851dcf00fc323634dd7d8a91485171` |

**Build toolchain.** The two build tools the isolated build installs from the
wheelhouse (the project's `build-system.requires`, pinned because they are not
candidate distributions in `uv.lock`). `BUILD_TOOLCHAIN` in the module is the one
source for the versions; the hashes below are the registry digests the wheelhouse
preparation records.

| Tool | Version | Wheel sha256 |
|---|---|---|
| `setuptools` | `84.2.1` | `ca140b45d5325a9478f880e351484f62fef15f336462e449ca0c03c873d589c2` |
| `wheel` | `0.48.0` | `3217dcc807155e45db462d7ef2431f5ddda0d7273b700d05a67b271ceb1287ab` |

**The compatible wheelhouse.** It must be prepared from the module's own
preparation list (`--wheelhouse-plan`) and recorded as a **manifest**: one entry per
wheel, `filename` plus `sha256`. A wheelhouse prepared from `requirements` is
complete by construction, so the preflight, the digest check and the preparation
list consume one compatibility result and cannot disagree.

**Where each identity is recorded.** The evidence document
(`mkobi.installed-release-evidence/v1`) carries the **candidate** identity only —
`identity.artifact_id`, `identity.wheel_sha256`, `identity.version`,
`identity.distribution` and `identity.resource_sha256`. Its schema is unchanged: it
is a statement about the artefact under check, and adding verifier fields to it
would let a consumer mistake infrastructure for the candidate.

The **verifier** identity travels beside it, in the run record under the evidence
root of the invocation (`.ai/tmp/theiss-b07/<candidate-id>/<new-invocation-dir>/`):
the verifier revision, the tools image content id, the build-toolchain versions and
hashes, and the compatible-wheelhouse manifest. The record is written by the
operator from the commands in the table above; the check never emits it, because
the running process cannot know the image it was started in.

**The rerun procedure.** A rerun stages an **owned** checkout of `d28dc1a3`, overlays
**only** the verifier files under `tests/` from the accepted repair, and verifies
that the packaged build inputs (`pyproject.toml`, `README.md`, `src/mkobi`,
`uv.lock`) are **byte-identical** to `d28dc1a3`. Both prior evidence directories are
preserved; a shared path is never recursively deleted. The rerun result is recorded
after the run; it is not asserted here.

### Worker sizing run is a bounded, manifest-validated CLI

`tests/dashboard_packages/theiss_sizing_cli.py` measures the **worker
preparation path** — the production `prepare_batch` call, once per complete
inventory — without publishing anything. It is the same shape as the installed
release acceptance above: an operator-owned, isolated Linux process, not part of
the default suite. Its adapter is `tests/dashboard_packages/theiss_prepare_capacity.py`;
the CLI only validates a manifest, stages and delegates.

The manifest is a **closed** Pydantic model (`schema_version` `1`): extra fields
are refused, every bound must be finite, and each input is an ordered relative
path with its compressed size and SHA-256. The CLI resolves each input inside the
approved read-only source root, refuses `..`, absolute paths, backslashes and
symlink escapes, and compares size and digest **before** preparation. The scratch
and report roots must be outside the input tree and must not overlap it.

The exit code is the contract: **`0`** complete, **`1`** stopped (a production
refusal, a cooperative stop, or an exception raised inside the run's own call
stack — safe partial evidence, never approval), **`2`** refused preflight (no
preparation and no publication). A **hard kill from outside** is not exit `1`: it
is reported by the runner's own status, see "Capture an outer stop" below.

**What evidence exists at every moment.** The tool writes a **started** document
(`sizing-started.json`, `state: "started"`, `approved: false`, no `exit_code`
field) atomically **before** preparation begins, and replaces it atomically with
the final document (`sizing-evidence.json`) when the run completes, stops or is
refused. A hard kill — `SIGKILL`, a default `SIGTERM` with no handler installed,
or the kernel OOM killer — runs no Python code at all, so it can never replace
the document: the report directory then holds **only** the started document. That
document proves a run began; it is not a result and can never be read as
approval.

```bash
# From an isolated Linux container. The pinned candidate worker runtime owns the
# interpreter, the inventory is mounted read-only, scratch and report live in
# owned directories outside the checkout, and only the probe modules are copied
# in — never the whole checkout.
WORK=/tmp/b07-sizing                       # operator-owned, owned by this run only
mkdir -p "$WORK"/{inputs,scratch,evidence,probe/tests/dashboard_packages}
cp /authorized/inventory/*.csv.gz "$WORK/inputs/"   # the authorized ordered inventory
# The modules import each other as `tests.dashboard_packages.*`, so they keep that
# nested layout under the staged probe root. The repository ships no
# `tests/__init__.py` (pytest runs with `--import-mode=importlib`), so create the
# empty package marker that `python -m` needs.
: > "$WORK/probe/tests/__init__.py"
cp tests/dashboard_packages/theiss_sizing_cli.py \
   tests/dashboard_packages/theiss_prepare_capacity.py \
   tests/dashboard_packages/theiss_measure_sources.py \
   "$WORK/probe/tests/dashboard_packages/"

docker run --rm \
  --network none \
  --read-only \
  --cpus "$CPU_QUOTA" \
  --memory "$MEMORY_CAP" --memory-swap "$MEMORY_SWAP_TOTAL" \
  --pids-limit 256 \
  --ulimit nofile=4096 \
  --tmpfs /tmp:size=1g,exec \
  --tmpfs /scratch:size="$SCRATCH_QUOTA",exec \
  -v "$WORK/inputs:/inputs:ro" \
  -v "$WORK/probe:/probe:ro" \
  -v "$WORK/evidence:/report" \
  -v /approved/manifest.json:/manifest.json:ro \
  -e PYTHONPATH=/probe \
  -w /tmp \
  "$PINNED_WORKER_IMAGE" \
  bash -lc 'PATH=/app/.venv/bin:$PATH; timeout --signal=KILL '"$HARD_TIMEOUT"' \
    python -m tests.dashboard_packages.theiss_sizing_cli \
      --manifest /manifest.json \
      --source-root /inputs \
      --scratch-root /scratch \
      --output-dir /report \
      --envelope-bound'
```

This is `operator_command(manifest, manifest_path=/approved/manifest.json, work="$WORK")`
expanded: it mounts only the approved inputs (read-only), the probe copy
(read-only), the writable evidence directory and the approved manifest, and it
turns networking off and makes the root filesystem read-only.

Every variable above is **required**; the recipe fails closed without it:

| Variable | Meaning | Derivation |
|---|---|---|
| `CPU_QUOTA` | `--cpus` quota | `cpu_quota` from the envelope |
| `MEMORY_CAP` | `--memory` | the approved RSS ceiling (`memory_bytes`) |
| `MEMORY_SWAP_TOTAL` | `--memory-swap` | `memory_bytes + swap_bytes` from the envelope; equal to `MEMORY_CAP` means swap off |
| `SCRATCH_QUOTA` | the `size=` of the dedicated `/scratch` tmpfs | `scratch_bytes` from the envelope, never a default |
| `HARD_TIMEOUT` | `timeout --signal=KILL` | **derived from the manifest**, see below |
| `PINNED_WORKER_IMAGE` | the candidate worker image as `name@sha256:<64>` | the envelope's `worker_image` (its digest must equal `worker_image_digest`) |

`--memory-swap` is therefore the allowance **total**, never the allowance itself.
The examples in "Demonstrated synthetic run" below use `--memory 2g --memory-swap
2g`, which is the `swap_bytes: 0` case (swap off); a run with a non-zero
`swap_bytes` must raise `MEMORY_SWAP_TOTAL` by exactly that many bytes.

`--envelope-bound` makes the CLI itself fail closed, and it checks far more than
the wall deadline. The manifest's **`envelope`** section is a closed model that
binds every outer bound of a real run:

| Field | Container flag | Observed as |
|---|---|---|
| `worker_image_digest` | the image digest | must equal the manifest's `worker_image_digest` |
| `worker_image` | the `docker run` image token | a pullable `name@sha256:<64>`; optional in the model, **required** under `--envelope-bound`, and its digest must equal `worker_image_digest` — a tag is refused because it is mutable, and a bare digest cannot be pulled |
| `cpu_quota` | `--cpus` | `cpu.max` (`quota period`) as a processor count |
| `memory_bytes` | `--memory` | `memory.max` |
| `swap_bytes` | `--memory-swap` **minus** `--memory` | `memory.swap.max` |
| `scratch_bytes` | `--tmpfs /scratch:size=` | `statvfs` capacity of the scratch root |

`swap_bytes` is the **swap allowance**, not the `--memory-swap` total, because
that is what the cgroup exposes. On engine 29.9.2 `--memory-swap` is memory plus
swap, so `--memory-swap` equal to `--memory` reports `memory.swap.max == 0`
(swap off) and `swap_bytes: 0`; `--memory 2g --memory-swap 3g` reports 1 GiB and
`swap_bytes: 1073741824`.

With the flag, an incomplete envelope is refused as `envelope_incomplete`, exit
`2`, naming every missing bound one by one. An absent `envelope` section names
`worker_image`, `cpu_quota`, `memory_bytes`, `swap_bytes` and `scratch_bytes`.

Two distinct names cover the image, and they must not be confused:

- `worker_image` is the pullable `name@sha256:<64>` reference itself. It is
  required under `--envelope-bound`, and a missing `envelope` section is refused
  naming it alongside the other bounds.
- `worker_image_reference` is the problem code for a **missing** reference, i.e. an
  envelope that states only `worker_image_digest`, because a bare digest cannot be
  pulled. Such a run therefore refuses with `envelope_incomplete` naming
  `worker_image_reference`, never a bare `worker_image`.

`worker_image_digest` is neither of those: it is the model field the reference must
agree with. A stated reference whose digest disagrees with it never reaches this
check at all — the envelope model refuses to parse it.

A complete one is then **verified against the running container before a single
source byte is hashed**: the CLI reads the process's own cgroup v2 files and the
scratch mount and refuses

- `envelope_unknown` (exit `2`) when a bound cannot be observed at all — a
  missing file or `max` is not a pass;
- `envelope_bound_exceeded` (exit `2`) when an observed bound is **looser** than
  approved; naming the offending fields in `error`. Tighter bounds are accepted;
- `envelope_scratch_backing` (exit `2`) when the scratch mount is not the
  quota-bounded tmpfs the recipe requires.

The approved and observed values are both written to `sizing-evidence.json` under
`envelope.approved` / `envelope.observed`, and `scratch_backing` records
`tmpfs` or `disk` so a memory-backed scratch (whose pages count toward RSS) is
never confused with a disk-backed one. A synthetic invocation omits the section
and writes `envelope: null` — it is explicitly not a real run. The compressed
ceiling is not checked here because `ManagedBatchSettings` already declares it
`gt=0`.

#### The container's own high-water, read after the run

The observed envelope above is the **caps** read, and it happens **before** any
source byte is hashed. The run also records what the container actually reached:
a second, **post-run** read of the owned process cgroup's `memory.peak` and
`memory.swap.peak`, written to `sizing-evidence.json` under **`cgroup`**:

```json
"cgroup": {
  "memory_peak": {"counter": "memory.peak",      "value_bytes": 71032832, "unavailable": null},
  "swap_peak":   {"counter": "memory.swap.peak", "value_bytes": 0,        "unavailable": null}
}
```

`cgroup` is a **fourth, independent** number, not a rename of an existing one.
The evidence carries each charge in its own place, and they must not be
conflated:

| Charge | Where it is recorded | What it measures |
|---|---|---|
| process RSS peak | `adapter.resource.rss_peak_bytes` | the worker **process's** resident set |
| scratch tree high-water | `adapter.resource.scratch_high_water_bytes` | the largest scratch tree the adapter wrote |
| container memory peak | `cgroup.memory_peak` | everything charged to the **container's cgroup**, including tmpfs scratch pages that never enter the process RSS |
| approved/observed caps | `envelope.approved` / `envelope.observed` | the **limits**, not a measurement |

The distinction matters because `scratch_backing` is `tmpfs` in a real run: those
pages are charged to the cgroup while the Python process's RSS never sees them,
so `rss_peak_bytes` alone under-reports the real footprint. On the demonstrated
run below the three numbers were `71,032,832` (cgroup), `33,316,864` (RSS) and
`133,814` (scratch) — each different, and only the first bounds total memory.

**Absence is typed, never a number.** A counter the kernel does not publish is
recorded as `value_bytes: null` plus an `unavailable` reason, and the reason is
part of the contract:

| `unavailable` | Meaning |
|---|---|
| `cgroup_v1` | no `0::` cgroup v2 hierarchy line (`/proc/self/cgroup`), so no v2 file can be addressed |
| `file_missing` | the hierarchy exists but this container's counter file is absent |
| `unparseable` | the file exists but is not an unsigned integer (e.g. the `max` cap sentinel) |

The model guarantees exactly one of `value_bytes` or `unavailable`. A missing
counter is **not** `0` and is **not** a pass: it says the run could not be
measured, not that it was cheap. The started document (`sizing-started.json`)
carries `cgroup: null`, because a peak only exists once preparation has run.

**The high-water never approves anything.** It is recorded for every outcome — a
stopped or resource-exhausted run peaked just as much as a complete one — and it
never enters `_observed_problems()`. `approved` is always `false`; the exit code
and `envelope.observed` alone decide whether the container was within its
approved bounds. A generous peak cannot rescue a failed envelope check, and an
absent peak cannot fail a passing one.

**How Codex uses it for headroom.** Reading one `sizing-evidence.json`:

1. take `cgroup.memory_peak.value_bytes` as the container's real peak memory and
   `envelope.observed.memory_bytes` (`memory.max`) as the cap it ran under;
2. headroom is `memory_bytes - memory_peak`; a peak at or near the cap (or a run
   whose `envelope.observed.scratch_backing` is `tmpfs` and whose
   `rss_peak_bytes` is far below `cgroup.memory_peak`) means the tmpfs scratch is
   competing for the same charge, so the RSS figure alone would have under-sized
   the container;
3. size the approved `memory_bytes` from `cgroup.memory_peak`, **not** from
   `rss_peak_bytes`, and add the swap headroom from `cgroup.swap_peak` when the
   envelope grants `swap_bytes > 0`;
4. if `cgroup.memory_peak.unavailable` is set, treat the run as **unmeasured**
   for memory sizing — the caps were still verified, but no peak exists to
   reconcile, so re-run on a cgroup v2 host (or record the absence explicitly)
   rather than inferring a size from RSS.

The disposable proof below recorded a real peak; the cgroup v1 case is what the
typed `cgroup_v1` reason is for.

`operator_command(manifest, manifest_path=..., work=...)` returns the same
`docker run` argv as a list, with the CPU, memory, swap, scratch and image values
read from the approved envelope and the hard `timeout` derived from the manifest,
so no operator types a bound that disagrees with the approval. Its image token is
the envelope's `worker_image` — a full `name@sha256:<64>` reference, i.e. the
recipe's `$PINNED_WORKER_IMAGE` — and it refuses with `envelope_incomplete` rather
than fall back to an unpullable bare digest when the envelope states only
`worker_image_digest`. Its mounts are exactly the four authorized locations
(`inputs:ro`, `probe:ro`, the writable `evidence` directory and
`manifest.json:ro`, all under `work` plus the manifest path), it sets
`--network none` and `--read-only`, and its inner `timeout --signal=KILL` is
`outer_hard_timeout(manifest)` — the manifest's `max_elapsed_seconds` plus the
CLI's fixed grace period, never a hand-typed wall limit.

**The wall deadline is enforced twice, on purpose.** The manifest's
`max_elapsed_seconds` is a *cooperative* ceiling: the CLI passes a hook to the
adapter that raises `CapacityCancelled` once it has elapsed, and that same hook
runs in preflight, in the staging loop and at the production callback. The outer
`timeout --signal=KILL` is the *hard* ceiling, derived from the same number with
a fixed grace period, never typed by hand:

```bash
HARD_TIMEOUT="$(python -c "import json,math; \
  print(math.ceil(json.load(open('/approved/manifest.json'))['max_elapsed_seconds'] + 60))")s"
```

Function `outer_hard_timeout()` in the CLI computes the identical value, so the
recipe and the tool cannot disagree. The two stops stay distinct in the evidence:
a cooperative stop is exit `1` with `stop_reason: cancelled`; a hard kill is the
runner's own `124`/`137` with only `sizing-started.json` left behind.

**The scratch mount is the disk bound, and it is mandatory.** The run stages
into `/scratch`, which is a **finite tmpfs** sized to the approved quota. When it
fills, the run stops with `stop_reason: resource_exhausted` (exit `1`) — a typed
resource stop, not an unexplained failure. A real run uses the same pattern with
its own quota-bounded mount; there is no writable host directory left unbounded.

Three details of the invocation are load-bearing:

- **The nested probe layout and `PYTHONPATH=/probe`.** The CLI imports its
  adapter as `tests.dashboard_packages.theiss_prepare_capacity`, which imports
  `tests.dashboard_packages.theiss_measure_sources`; copying the three files flat
  into `/probe` makes the module unresolvable (`ModuleNotFoundError: No module
  named 'tests'`). `/probe` must also be **mounted read-only**, or the
  `PYTHONPATH` entry points at a path that does not exist in the container.
- **The pinned image's own interpreter.** The candidate images install the
  project editable, so their virtual environment's `python` (here
  `/app/.venv/bin/python`) is the one that resolves `mkobi`, `polars` and the rest
  of the runtime; `/usr/local/bin/python` inside the same image does not. The
  `PATH` line therefore means the same thing whether the image's default
  `PATH` already starts with its venv or not. Run the command with its working
  directory outside the image checkout (`-w /tmp`) so nothing is imported from
  the image's source tree by accident.
- **Only the probe modules are staged.** Never mount the checkout.

The inputs are mounted **read-only**, the evidence directory is the only writable
location besides the two tmpfs mounts, and the container has **no network**.

Hard memory (`--memory`/`--memory-swap`), CPU (`--cpus`), wall (the derived
`timeout`), scratch (the finite `/scratch` tmpfs) and PID limits are set
**outside Python**; the tool *also* enforces the wall and scratch bounds
cooperatively from the same manifest values, as described above.

#### Prove the interpreter before the run

The run must assert that `mkobi` resolves from the **pinned image's own
environment**, not from a mounted checkout. The images install the project
editable, so `mkobi.__file__` is `None` (it is a namespace package); the
checkable fact is the module search path plus importing the runtime the tool
needs:

```bash
docker run --rm --network none --read-only --tmpfs /tmp:size=1g \
  -e PYTHONPATH=/probe \
  "$PINNED_WORKER_IMAGE" bash -lc 'PATH=/app/.venv/bin:$PATH; cd /tmp && \
    python -c "import polars; print(polars.__version__)" && \
    python -c "import mkobi; print(list(mkobi.__path__))"'
```

It must print the pinned Polars version and a path **inside the image**. Our
verified output (see "Demonstrated synthetic run" below) was:

```
polars 1.41.2
mkobi_ns ['/app/src/mkobi']
```

with the process's working directory outside `/app`, i.e. the namespace path is
the one the editable install registered, not a checkout on `PYTHONPATH`.

## Capture an outer timeout or OOM

The tool's exit `1` is the **cooperative** stop: `CapacityCancelled` from the
adapter's `check_cancelled` hook, or an exception raised inside the run. A hard
kill is different, and the difference is honest:

| Stop | Who reports it | Exit status | Report directory holds |
|---|---|---|---|
| Complete inventory | the tool | `0` | `sizing-evidence.json` (`state: complete`) |
| Production refusal / cooperative stop | the tool | `1` | `sizing-evidence.json` (`state: stopped`) |
| Refused preflight | the tool | `2` | `sizing-evidence.json` (`state: refused`) |
| `timeout --signal=KILL` (or a `SIGKILL` from any source) | the runner (`timeout`) | `124` | only `sizing-started.json` |
| Kernel OOM kill (`SIGKILL`) | the kernel / `docker run` | `137` | only `sizing-started.json` |

A hard kill cannot be turned into exit `1` by the tool — `SIGKILL` is
uncatchable and a default `SIGTERM` terminates Python without running a handler.
With the documented `timeout --signal=KILL`, the exit status is therefore `124`
from `timeout` (or `137` when `docker run` itself is killed, e.g. by the OOM
killer). Neither is approval. When that happens:

1. read the report directory as-is — a truncated or missing final document never
   appears, because both documents are written atomically (temp file +
   `Path.replace`) and the final one simply was never written;
2. record the runner's exit status next to the started document;
3. clean up **only** the owned run, including any `mkobi-measure-*` child the
   killed process left in `/scratch`:

```bash
rm -rf "$WORK"        # this run's scratch, probe copy, inputs copy and report only
```

Requesting a cooperative stop is `CapacityCancelled` from the adapter's
`check_cancelled` hook; the tool turns it into exit `1` with
`stop_reason: cancelled`. Evidence carries the candidate identity
(`artifact_id`, `worker_image_digest`, `wheel_sha256`), the ordered inventory
digest, the adapter's counters and a recomputable `report_sha256`. Raw inputs,
rows, entity names and host paths never enter it.

### Demonstrated synthetic run

The recipe above was executed end to end on a **synthetic** inventory (two
gzip members; 650 rows; scaled-down `ManagedBatchSettings`), **not** real data,
with the image the repository already builds:

- Image: the project's own application image, `mkobi/app:local`, digest
  `sha256:cf5fe375acba6caf9607df82171026e0978a35d0ab7bf47ba788ee51c1287c5d`. It
  is the mandated one: it already carries the full runtime (`mkobi`, `polars`,
  `pydantic`) in its own virtual environment. The project **test** image is not
  suitable — it has no runtime dependencies installed and resolves `mkobi` from
  its own `/app/src` tree. A real run substitutes the pinned candidate worker
  image at the same place in the command.
- Isolation: `--network none --read-only`, inputs and probe mounted `:ro`,
  evidence as the only writable bind mount, **explicit** `--cpus 2`,
  `--memory 2g --memory-swap 2g`, `--pids-limit 256`, `--ulimit nofile=4096`,
  a finite `--tmpfs /scratch:size=1g,exec`, `--tmpfs /tmp:size=256m,exec`,
  `--envelope-bound`, working directory `/tmp`.
- Request command, exactly as above (with `HARD_TIMEOUT` derived from the
  manifest's `max_elapsed_seconds: 600`).

Result: **docker exit code `0`**. The run directory held exactly one file,
`sizing-evidence.json` with `state: complete`, `approved: false`,
`cleanup: complete`, the candidate identity, the ordered inventory digest, the
adapter's counters (2 members, 56 eligible rows) and a recomputable
`report_sha256`.

**Bounded resource stop, on the same host.** The identical command with a
64 KiB `/scratch` tmpfs (`--tmpfs /scratch:size=64k,exec`) and `--cpus 1
--memory 512m --memory-swap 512m` filled the scratch mount during preparation and
returned **docker exit code `1`** with `state: stopped`, `approved: false` and
`stop_reason: resource_exhausted` — a typed resource stop, not an unexplained
in-process failure. The disk bound is therefore demonstrably enforced.

**Observed envelope, on the same host.** The same synthetic inventory was re-run
with an approved `envelope` (`cpu_quota: 2`, `memory_bytes: 2147483648`,
`scratch_bytes: 1073741824`) and `--envelope-bound`, with `worker_image` set to
the pinned `name@sha256:<64>` reference and `swap_bytes: 0`. Because
`swap_bytes` is `0`, the `--memory-swap` total equals `--memory` in every command
below; a non-zero allowance would set `--memory-swap` to
`memory_bytes + swap_bytes`.

- matching container (`--cpus 2 --memory 2g --memory-swap 2g
  --tmpfs /scratch:size=1g`): **docker exit code `0`**, `state: complete`, and
  `envelope.observed` = `cpu_quota 2.0`, `memory_bytes 2147483648`,
  `swap_bytes 0`, `scratch_bytes 1073741824`, `scratch_backing tmpfs`;
- looser container (`--cpus 4 --memory 4g --memory-swap 4g
  --tmpfs /scratch:size=2g`): **docker exit code `2`**,
  `refusal: envelope_bound_exceeded`, `error` naming `cpu_quota`,
  `memory_bytes`, `scratch_bytes`;
- no `envelope` section: **docker exit code `2`**, `refusal:
  envelope_incomplete` naming `worker_image`, `cpu_quota`, `memory_bytes`,
  `swap_bytes` and `scratch_bytes` — before any source byte is hashed;
- an `envelope` that states only `worker_image_digest` and no `worker_image`:
  **docker exit code `2`**, `refusal: envelope_incomplete` naming
  `worker_image_reference` — also before any source byte is hashed;
- the 64 KiB scratch command above: `stop_reason: resource_exhausted` with
  `envelope.observed.scratch_bytes 65536`, `scratch_backing tmpfs`.

The tightest matching bound wins: a container with `--cpus 1 --memory 512m`
against the same 2 CPU / 2 GiB approval completes, because tighter is not looser.

**Container high-water, on the same host (cgroup v2, engine 29.9.2).** The
matching synthetic inventory was run once more with the documented recipe and
`--envelope-bound`. The run completed and `sizing-evidence.json` recorded
`state: complete`, `approved: false`, and:

| Field | Value |
|---|---|
| `cgroup.memory_peak` | `{"counter": "memory.peak", "value_bytes": 71032832, "unavailable": null}` |
| `cgroup.swap_peak` | `{"counter": "memory.swap.peak", "value_bytes": 0, "unavailable": null}` (swap off) |
| `adapter.resource.rss_peak_bytes` | `33316864` |
| `adapter.resource.scratch_high_water_bytes` | `133814` |
| `envelope.observed` | `memory_bytes 2147483648`, `scratch_bytes 1073741824`, `scratch_backing tmpfs` |

The cgroup peak (`71,032,832`) is more than twice the process RSS
(`33,316,864`) and unrelated to the scratch high-water (`133,814`): with a
`tmpfs` scratch, the pages the adapter writes are charged to the container's
cgroup and never appear in the process RSS, which is exactly why the peak is
recorded as its own field. `memory.peak` is present for a container cgroup on
this engine and resets per container, so the value is this run's own high-water.
A disposable container on the same host that simulates a cgroup v1 process (no
`0::` line in `/proc/self/cgroup`) records `{"counter": "memory.peak",
"value_bytes": null, "unavailable": "cgroup_v1"}` for both counters instead of
a number — typed absence, never `0` and never a pass.

The earlier hard-kill demonstration (`timeout --signal=KILL` below the run's
duration) remains valid: it returned docker exit code **`137`** and left only
`sizing-started.json`. The harness-side proof of the same contract is
`test_a_hard_kill_before_completion_leaves_only_the_started_document`, which
sends a real `SIGKILL` to a child process.

The synthetic inventory was produced under the git-ignored `.ai/tmp/` tree by a
throw-away fixture script that reuses the repository's own synthetic source row;
neither it nor its work directory is part of the project.

#### Generating the private inventory draft

The manifest's **ordered input portion** can be produced before an approved
candidate exists. `python -m tests.dashboard_packages.theiss_sizing_cli` is the
sizing run; the inventory generator is `inventory_main` in the same module, and
it is purely read-only:

```bash
python -m tests.dashboard_packages.theiss_sizing_cli.inventory_main \
  --source-root /authorized/inventory \
  --draft  ./private/sizing-inventory-draft.json \
  --brief  ./shared/sizing-inventory-brief.json \
  --max-member-bytes "$MEMBER_CEILING" --max-total-bytes "$TOTAL_CEILING" \
  --max-elapsed-seconds "$DEADLINE" \
  --input first.csv.gz --input second.csv.gz
```

Each `--input` is a relative path under `--source-root`; `--input` order **is**
the inventory order and is never sorted or expanded. The generator refuses an
empty list, an absolute/dotted/backslashed path, a path that resolves outside the
root (including through a symlink), two paths that resolve to one file, a member
over the member ceiling and an inventory over the total ceiling. All three bounds
are **required, finite and positive** — there is no "unlimited" default — and an
expired deadline refuses the run. It reads each source once, in bounded chunks,
and never writes or decompresses a source byte.

Two documents result, and only one may leave the private tree:

| Document | Contents | Sharing |
|---|---|---|
| `--draft` | the ordered `ManifestInput` entries (paths, sizes, SHA-256) plus both ordered digests and the effort | **private** — never shared |
| `--brief` | `member_count`, `total_compressed_bytes`, the ordered digests and the deadline — no path, no setting | safe to share |

Exit `0` means both documents were written; exit `2` means the run was refused
and **neither** exists. Candidate identity, the final `settings` and approval are
**not** produced here: `build_manifest(draft, draft_path, assembly)` fills only
the `inputs` of the assembly the caller already owns, refuses a draft that does
not reproduce its own digests, and refuses an approved deadline or ceiling too
tight for the drafted bytes. The result validates as a normal `SizingRunManifest`
and is verified by the existing `verify_inputs`, so the draft round-trips through
the same staged-byte check the sizing run uses.

**Why it was masked.** The development and test images install the project
**editable** (the `uv`/`pyproject.toml` source layout puts `src/` on the import
path), so `import mkobi` succeeds from the working tree and the container never
exercises the built wheel. Only the installed-release harness, which builds the
wheel from a copy and installs it into a fresh virtual environment outside the
checkout, observes the real artifact. That harness is still the required
**installed release gate** — see
[Deployment → Package artefact](../10-deployment/deployment.md#package-artefact-installed-release-gate).

### DV2 live probe (two isolated origins)

`tests/dashboard_packages/theiss_v2_live_checks.py` is a headless probe over the
public batch and query routes. Its default-suite tests drive it through an injected
client (no socket); the module also has an operator entry point,
`python -m tests.dashboard_packages.theiss_v2_live_checks --base-url … --dashboard-id
… --manifest … --csv …`, which builds the real bounded HTTPX transport via
`probe_from_environment`. The run is bound to dashboards the caller owns. Budget
isolation needs a **second, separately configured** API, so the probe takes two
origins from the environment — the `MKOBI_DV2_` names are the single declaration
site (module docstring):

| Variable | Role |
|---|---|
| `MKOBI_DV2_BASE_URL`, `MKOBI_DV2_USERNAME`, `MKOBI_DV2_PASSWORD` | Primary isolated API and its credentials |
| `MKOBI_DV2_DASHBOARD_ID`, `MKOBI_DV2_V1_DASHBOARD_ID` | The dashboard this run provisions/publishes, and a retained V1 dashboard, on the primary origin |
| `MKOBI_DV2_LOW_BUDGET_BASE_URL`, `MKOBI_DV2_LOW_BUDGET_USERNAME`, `MKOBI_DV2_LOW_BUDGET_PASSWORD` | A **different** isolated API with a small server-wide per-request budget, and its own credentials |
| `MKOBI_DV2_LOW_BUDGET_DASHBOARD_ID` | A dashboard that already publishes the fixture on the second origin |

An aliased low-budget origin (the same origin as the primary, with or without a
trailing slash, or the same host and port) is refused before any request, and a
non-loopback/non-container origin is refused as not isolated. The second phase is
read-only. A dropped connection or an expired deadline ends the run as a typed
**verdict**, not a raised error: the adapter re-raises every network failure as
`ProbeTransportFailure`, so only the failure class and the operation reach the
evidence. The fixture CSV is checked
against the manifest SHA-256 before authentication, and option pages are validated
against the packaged fixture. The real two-origin run is operator-owned; the
default suite covers the request construction and the refusal paths.

**Re-staging the fixture handoff.** That two-origin run needs four prepared
surfaces — a retained published V1 binding, an **empty** V2 primary target, and
a published V2 low-budget target on the second origin — and the older browser
recipe predates them. `theiss_v2_live_fixture.prepare_presentation_fixture`
stages all of it offline in an operator-owned workspace and writes nothing
outside it:

```powershell
$env:MKOBI_GENERATION = '{"published_revision":1,"reset_epoch":0,"definition_revision":1,"fingerprint":"<64 hex>"}'
python -m tests.dashboard_packages.theiss_v2_live_fixture `
  --workspace /abs/owned/workspace --frozen-v1 /abs/frozen-v1.zip
```

The workspace then holds `v1_resource/` (the frozen V1 resource at
`95a1152d25fef2819058d146630e1d0f428d959e`, exported by
`git archive 95a1152d src/mkobi/dashboard_packages/theiss` — a directory or a zip
of one — or copied from the committed
`tests/dashboard_packages/fixtures/theiss_frozen_v1/`, which is what the stage
driver uses when no `--frozen-v1` is supplied), `v2_resource/` (the
shipped packaged resource), `fixture/` (the generated fixture directory: the CSV,
`expected.json` and the four `overrides/`), `expected.json` (the published copy —
the 002 fixture manifest byte for byte), `probe.manifest.json` (the same manifest
bound to the recorded generation), `probe_preconditions.json` (the before-write
checks), `handoff.json` (the repeatable manifest) and `RUNBOOK.md`. Preparation
fails closed
unless all of the following hold: `--workspace` is an absolute operator-owned path
that is neither the repository nor one of its parents; `--frozen-v1` is not the
shipped packaged resource; the V1 and V2 **retained-data** fingerprints agree; the
V1 and V2 **definition** fingerprints differ; and the generated overrides
reproduce the shipped V2 definition. A frozen-V1 source that is not V1, a missing
resource file or an unsupported archive shape is refused rather than filled from
the worktree. `probe_preconditions.json` records the two distinct origins, the
three role environments, the generation and the row-budget interval read from the
fixture manifest (`DATA__MAX_ROWS_TOTAL` / `DATA__MAX_ROWS_PER_GRAPH`), so the
low-budget origin is configured from that interval instead of a guessed cap. The
secondary publishes before the probe; the primary stays empty for the probe's
own publication. Credentials stay in the environment (the handoff names the
`MKOBI_DV2_*` variables, never values), and live browser acceptance is Codex's.

**The proxy-free browser stage (082).** The two-origin handoff above is for the
budget probe and stages no browsable origin of its own. A browser target is staged
separately by `theiss_v2_browser_stage_driver`, which renders one disposable Compose
project, copies the candidate bundle into it, seeds and publishes the three
dashboards in-process against the staged data, supports the retained and
frozen-V1 dashboards plus a binding-less route (which exercises the fail-closed
`DASHBOARD_UNBOUND_MESSAGE` state), and **retains** the target for a recorded lifetime until a
reader writes the consumption sidecar. Recipe 14 of the
[agent verification playbook](../99-reference/agent-verification-playbook.md#recipe-14--staged-browser-acceptance-target-populated-v2-retained-v1-unmanaged)
carries the commands, the five routes, the lifetime and the teardown. Like the DV2
probe, it needs a Docker-capable host shell: `test-app` has no Docker CLI.

The harness tests run on the host and inside the container; the disposable
Compose check renders a project named `mkobi-handoff-*` and only consumes
`docker compose config`, so the running `mkobi` / `mkobi-test` stacks and their
volumes are never touched. It renders and validates the project — it never starts
a container — and it is skipped where the `docker` CLI is unavailable (as in the
test container), so the default in-container run proves the rendered handoff, not
a running one.

**Row-budget calibration (task 077).** The row-budget interval in
`handoff.json`, `probe_preconditions.json` and the published manifest is **derived
from observed scoped rows**, never from the packaged `DataSettings` defaults.
`theiss_v2_live_fixture.derive_row_budget` reads the three public API results the
probe sends to the secondary origin — the market scope, the structure scope and
the combined scope — validates that the exact probe chart sets came back with
positive integer `returned_row_count`s under the fixture's one generation and a
properly-limited combined read, then sets `max_rows_total` to **at least the larger scoped
total and below the combined total** and `max_rows_per_graph` to the observed
largest chart. The server enforces the budget as a **running total across charts**,
so a limited combined read returns the rows it accumulated before the limit
(`0 ≤ total_returned_rows < complete combined total`), not zero:
`derive_row_budget` accepts that prefix and refuses a combined read that reports
the complete set (`total_returned_rows ≥ complete combined total`), which never
tripped the limit. `prepare_presentation_fixture(..., budget_inputs=…)` refuses with
`RowBudgetRefused` when no interval exists (a scoped total already covers the
combined total), when the capture is partial, stale, duplicated or wrong-context,
or when the capture does not pass `theiss_v2_live_checks.recheck_independent_budgets`
— which drives the probe's own `_budget_body` requests through a synthetic client
offline, so no live server is contacted by the default suite. For the shipped
fixture's own chart shape the deterministic capture (7 market entities × 4 charts,
2 geometry points × 7 charts) derives `max_rows_total=28`, `max_rows_per_graph=7`
and a low-budget total of `27`; a real secondary capture typically derives larger
bounds. The runbook records the measured bounds and the exact
`DATA__MAX_ROWS_TOTAL` / `DATA__MAX_ROWS_PER_GRAPH` values plus the
`docker compose -p <owned-project> restart app` step needed to re-read them.

**Role generation binding (task 078).** The presentation handoff records the
three dashboard roles' generations **separately** in `role_generations`
(`handoff.json` and `probe_preconditions.json`), and the probe manifest carries
`generation` (the primary's expected first publication), `secondary_generation`
(the low-budget origin's own published V2 generation) and `v1_generation` (the
retained V1 dashboard's published generation). The probe's budget and calibration
requests (`_budget_body` / `_filter_context`) carry the **secondary's** generation,
never the primary's; `_probe_v1` requires usable chart rows (`charts` non-empty and
at least one `complete` chart with `returned_row_count > 0`), refuses any V2-only
field and verifies the answer belongs to `v1_generation`.
`prepare_presentation_fixture(..., role_generations=…)` refuses with `ValueError`
**before the fixture is generated** on an empty V1 dashboard, a V2 fingerprint in
the V1 role, a republished V1 binding (a different definition revision) or an
explicitly aliased secondary, so an unsafe handoff never reaches a write. The
runbook renders the probe invocation from the accepted handoff via
`probe_invocation()` — a single `shlex`-quoted `argv` naming the probe module and
the staged manifest/CSV, so it is executable as written. Everything stays
synthetic: the tests drive captured answers through the real probe with a fake
client, so no live server is contacted.

## Cross-References

- [Backend Architecture](architecture.md) — System architecture and layer responsibilities
- [Configuration](configuration.md) — Test configuration via environment variables
- [Logging](logging.md) — Log output during test runs
- [Database Schema](../09-database/schema-core.md) — Test database structure and migrations
- [API capability inventory](../99-reference/api-capability-inventory.md) — operation → gate → verifying test, plus the client-side capabilities and the Python verification harnesses
- [Deployment → Packaging](../10-deployment/deployment.md) — the wheel/image build the installed-release harness grades
