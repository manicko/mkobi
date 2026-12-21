---
id: configuration
domain: backend
tags:
  - configuration
  - pydantic-settings
  - secrets
  - environment-variables
  - docker-secrets
  - production-security
related:
  - backend-architecture
  - logging
  - security-overview
  - deployment
---

# Configuration

The approved [Configuration Management Standard](configuration-management-standard.md)
defines project-wide ownership and synchronization. The approved implementation
tasks track enforcement. This document describes current loading behavior.

## Purpose

This document describes how the application loads configuration: the multi-source
priority order exposed by `Settings`, the environment-variable contract, Docker
secrets support, production credential enforcement and the settings singleton. It
is the reference for adding or changing a setting and for understanding startup
validation.

## Overview

The application uses **pydantic-settings** for configuration management with a multi-source priority system. All configuration is loaded into a singleton `Settings` instance via `get_config()`.

**Implementation:** `src/mkobi/config.py`

See [Backend Architecture](architecture.md) for the startup lifecycle and how configuration is loaded during initialization. See [Deployment](../10-deployment/deployment.md) for Docker secrets and production environment setup.

## Config Source Priority

Settings are loaded from multiple sources. The first matching value wins:

| Priority | Source                                      | Description                                    |
| -------- | ------------------------------------------- | ---------------------------------------------- |
| 1 (highest) | **Environment variables**                | `DATABASE__PASSWORD`, `JWT__SECRET_KEY`, etc.  |
| 2        | **Docker secrets files** (`_FILE` suffix)   | `DATABASE__PASSWORD_FILE=/run/secrets/db_password` |
| 3        | **`.env` file**                             | Development convenience via pydantic-settings  |
| 4        | **`app.yaml`**                              | Intentional overrides only. The packaged document currently declares **no** values, so no setting in this page is supplied by it: every effective default is owned by the Python definitions in `src/mkobi/config.py`, and `app.version` by the installed distribution. A value is added here only when a deployment-independent override must outrank the code default without being an environment variable or a secret. |
| 5 (lowest) | **Code defaults**                         | Field defaults in `Settings` class             |

This is implemented via `Settings.settings_customise_sources()` which returns sources in priority order.

Constructor keyword arguments (`Settings(**data)`) rank below every source above:
`init_settings` is the last element of the source tuple, so a value supplied by
the environment, a `_FILE` secret, `.env`, or `app.yaml` overrides a constructor
kwarg. Configuration is therefore not overridable through the constructor in the
current source order.

`app.yaml` supplies no CORS origins: the `cors_origins` field default is an empty
list, and no YAML layer contributes a value. It supplies no `app.name` either:
the field default `mkobi` is the only authority, and `APP__NAME` overrides it.

The YAML source still ranks above the code default, so an entry added here would
take effect. It is **not** the owner of the application's version. `app.version` has exactly one
source: the installed distribution's declared version, resolved by
`config.py::distribution_version()` and overridable through `APP__VERSION`. The
`app.yaml` file deliberately carries **no** `version` key, because a YAML value
outranks the code default and would pin the advertised version independently of the
distribution — the exact drift that left the published document seven patch releases
behind `pyproject.toml`.

It carries **no key that sets the environment tier**. The lowercase `env` key it used
to carry resolved to nothing, and the reason is not case-sensitivity:
`Settings.environment` declares `alias="ENV"` while `model_config` does **not** set
`populate_by_name`, so `env` is not an accepted name for the field at all. The key
was passed through unrenamed and dropped by `extra="ignore"`.
`Settings.model_config["case_sensitive"]` is `False`, and that flag governs the
environment-variable and `.env` sources, not the YAML one. An uppercase `ENV` key in
`app.yaml` **would** in fact take effect, but the YAML source ranks below the
environment and `.env` sources, so the supported way to select the tier is the `ENV`
environment variable.

## Environment Variables

All environment variables use the double-underscore (`__`) delimiter for nesting:

| Variable                      | Nested Path              | Default        | Description                     |
| ----------------------------- | ------------------------ | -------------- | ------------------------------- |
| `ENV`                         | `environment`            | `development`  | Application environment         |
| `APP__NAME`                   | `app.name`               | `mkobi`        | The application's displayed name, transferred to the FastAPI title. The code default is the only authority; `app.yaml` declares no value. |
| `APP__VERSION`                | `app.version`            | the installed distribution's declared version | The advertised API version, transferred to the FastAPI version and published as the schema document's `info.version`. The default is **not** a literal: it is resolved from the installed distribution's metadata (`config.py::distribution_version()`), so the document and `pyproject.toml` cannot drift — the seven-patch-releases-stale `1.0.0` is exactly the staleness this removes. Setting the variable overrides the derived value, which the settings precedence guarantees and a test proves. `app.yaml` deliberately carries **no** `version` key: a YAML literal would outrank this default and leave the document stale again. If the distribution is not installed, resolution raises rather than falling back to a literal, because a fallback would re-create the hand-written value. |
| `APP__REVISION`               | `app.revision`           | `local`        | One bounded deployment identity (image tag or git SHA, `1..128` characters from `[A-Za-z0-9._:+-]`) exposed on admin `GET /health/detailed` as `revision`, on every structured JSON log record as `deployed_revision` and on the internal `mkobi_build_info{revision="..."}` gauge. Compose projects it from `IMAGE_TAG` (`${IMAGE_TAG:-local}`) to app, rq-worker and queue-metrics, so the running image coordinate and the telemetry revision cannot disagree. It is not a secret and never a per-request label. |
| `DATABASE__HOST`              | `database.host`          | `localhost`    | PostgreSQL host                 |
| `DATABASE__PORT`              | `database.port`          | `5432`         | PostgreSQL port                 |
| `DATABASE__DBNAME`            | `database.dbname`        | `bidb`         | Main database name              |
| `DATABASE__USER`              | `database.user`          | `mkobi_app`    | Database user                   |
| `DATABASE__PASSWORD`          | `database.password`      | `None`         | Database password (secret)      |
| `DATABASE__TEST_DBNAME`       | `database.test_dbname`   | `bidb_test`    | Test database name              |
| `DATABASE__LOCK_TIMEOUT_MS`   | `database.lock_timeout_ms` | `180000`     | Bound on the aggregate-rebuild advisory-lock wait (ms). `0` means **unbounded** (PostgreSQL's own sentinel — a wedged holder then holds a pooled connection indefinitely). PostgreSQL has no per-lock timeout, so the bound applies to **every lock wait in the worker's transaction**, not only the advisory one; keep it well below `STALE_PROCESSING_TIMEOUT_MINUTES`. Applied per transaction with `set_config(…, true)`, so it does not survive the commit on a pooled connection. See [Architecture](architecture.md#aggregate-rebuild-exclusion). |
| `DATABASE__POOL_SIZE`         | `database.pool_size`     | `10`           | Application engine pool size. `0` is SQLAlchemy's unbounded sentinel and is refused — it removes the cap **and discards `max_overflow`**; use `NullPool` for no pooling. |
| `DATABASE__MAX_OVERFLOW`      | `database.max_overflow`  | `20`           | Extra connections above `pool_size`. `0` is legitimate (a strict cap) and is **not** refused. |
| `DATABASE__POOL_TIMEOUT`      | `database.pool_timeout`  | `30`           | Seconds to wait for a pooled connection. `0` means **fail immediately, never queue** — not "wait forever" — so it is refused; every burst would become an instant 500. |
| `DATABASE__POOL_RECYCLE`      | `database.pool_recycle`  | `-1`           | Connection recycle age in seconds. `-1` means **no recycle**. Recommended production value is `300` (see [Architecture](architecture.md)); the sizing decision is not yet taken. |
| `DATABASE__APPLICATION_NAME`  | `database.application_name` | `mkobi-app` | The PostgreSQL `application_name` attached to every pool connection, so per-application `pg_stat_activity` breakdowns attribute connections. |
| `DATA__MAX_ROWS_PER_GRAPH`    | `data.max_rows_per_graph` | `2000` | Per-chart cap for one managed chart result / bounded aggregate response. The read is set-based: no aggregate ORM entity is materialised, so the bound is the cap itself, not a per-row memory curve. The legacy all-graphs read and its measured derivation were retired with the Generic dashboard paths; see [Managed Dashboard Query API](../02-dashboards/dashboards-managed-query-api.md#measured-read-envelope). `ge=0`. |
| `DATA__MAX_ROWS_TOTAL`        | `data.max_rows_total`   | `20000` | Aggregate row budget across a bounded dashboard response. **Derivation (measured):** 10 charts × 2,000 rows = 20,000 rows → ~1.0 MiB served JSON; 20 concurrent reads plus an 8-request upload burst held the app container at 430.7 MiB resident with a PostgreSQL connection high-water of 6. Truncation is visible: the true counts travel alongside the bounded rows. Re-measure before raising; keep the value. The legacy all-graphs read page was retired; see [Managed Dashboard Query API](../02-dashboards/dashboards-managed-query-api.md#measured-read-envelope). `ge=0`. |
| `DATA__MAX_FILTER_DIM_VALUES` | `data.max_filter_dim_values` | `10000` | Per-dimension ceiling on the bounded `APPEND`-branch filter-value rebuild (`StorageManager.get_distinct_dim_values`). The APPEND rebuild reads each filter dimension's distinct `dims ->> key` values instead of scanning the full accumulated `aggregated_data` history, so a single pathological dimension cannot read an unbounded value list. Intentionally far above real filter cardinality, so it caps a runaway without truncating a genuine value set. `ge=1`. |
| `DATA__MANAGED_QUERY_TIMEOUT_SECONDS` | `data.managed_query_timeout_seconds` | `30` | Integer work budget in seconds for a managed query, from connection acquisition through authorization, all chart/option/coverage work, cooperative assembly, and normal session exit. Also sets the transaction-local per-statement PostgreSQL `statement_timeout`; this SQL guard alone does not bound cumulative work. Owned expiry returns `503 SERVICE_UNAVAILABLE` without partial results. `gt=0`. See [Managed Dashboard Query](../02-dashboards/dashboards-managed-query-api.md#33-calculate-managed-dashboard-charts-and-contextual-options) for the lifecycle contract. |
| `DATA__MANAGED_QUERY_TEARDOWN_GRACE_SECONDS` | `data.managed_query_teardown_grace_seconds` | `3.0` | One shared absolute rollback/close/drain grace in seconds, never restarted per cleanup step. Float, `gt=2`, `le=30`; finite values only. Supported cooperative paths have a work-plus-grace ceiling; arbitrary cancellation-suppressing coroutines and remote failure modes outside those paths have no universal finite-completion guarantee. See the [managed-query lifecycle](../02-dashboards/dashboards-managed-query-api.md#33-calculate-managed-dashboard-charts-and-contextual-options). |
| `JWT__SECRET_KEY`             | `jwt.secret_key`         | `None`         | JWT signing key (secret)        |
| `JWT__ALGORITHM`              | `jwt.algorithm`          | `HS256`        | JWT signing algorithm           |
| `JWT__ACCESS_TOKEN_EXPIRE_MINUTES` | `jwt.access_token_expire_minutes` | `15` | Token TTL      |
| `REDIS__HOST`                 | `redis.host`             | `localhost`    | Redis host                      |
| `REDIS__PORT`                 | `redis.port`             | `6379`         | Redis port                      |
| `REDIS__DB`                   | `redis.db`               | `0`            | Redis logical database index. Honoured in `.env.example` and compose; `settings/app.yaml` declares no value after the redundant-default removal. This row closes a pre-existing documentation gap and is not part of the transport bound below. |
| `REDIS__SOCKET_TIMEOUT_SECONDS` | `redis.socket_timeout_seconds` | `1.0` | Bound in seconds on a single socket *read*. Without it the transport inherits the library's undeclared default — `socket_timeout=5` with a ten-retry backoff, i.e. eleven 5-second attempts, roughly 59 s, per request during an outage. `1.0 s` sits strictly below the reconciler lease's existing `2.0 s` `asyncio.wait_for` ceiling, so this inner socket bound is the one that fires, and it is far above normal in-subnet latency, so ordinary load is not reported as an outage. `gt=0`, `le=60`. |
| `REDIS__SOCKET_CONNECT_TIMEOUT_SECONDS` | `redis.socket_connect_timeout_seconds` | `1.0` | Bound in seconds on a single socket *connect*. Set independently of the read bound: a value of `None` would silently inherit `socket_timeout`, coupling the two into one number, so both are always passed explicitly. `gt=0`, `le=60`. |
| `ADMIN_USERNAME`              | `admin_username`         | `admin@example.com` | Bootstrap administrator's sign-in email (must be a valid email address) |
| `ADMIN_PASSWORD`              | `admin_password`         | `CHANGE_ME_ADMIN_PASSWORD` | Admin user password (secret)    |
| `AUTO_MIGRATE`                | `auto_migrate`           | `false`        | Auto-apply Alembic migrations   |
| `RECREATE_TEST_DB`            | `recreate_test_db`       | `false`        | The sole startup request to recreate the test database. `ENV=test` alone never resets. Still refused outside the test tier and for a non-`bidb_test…` name. |
| `STALE_FILE_THRESHOLD_HOURS`  | `stale_file_threshold_hours` | `24`      | Temp file cleanup threshold     |
| `STALE_PROCESSING_TIMEOUT_MINUTES` | `stale_processing_timeout_minutes` | `30` | **The one stale horizon.** Ages a processing log past which "this job is stuck" is asserted, shared by the boot-time `UPLOADED` marker and the periodic `PROCESSING` sweep. It bounds time to *first report*, not job lifetime: a legitimately long rebuild can be flipped to `FAILED` at the horizon and later overwritten back to `COMPLETED` by the worker's own commit. See [Architecture](architecture.md#stale-processing-log-cleanup). |
| `RATE_LIMITER_FAIL_CLOSED`    | `rate_limiter_fail_closed` | `true`      | Fail-closed on Redis outage     |
| `CORS_ORIGINS`                | `cors_origins`           | `[]`           | Allowed CORS origins. Defaults to the empty list; no YAML layer supplies origins, so a Compose run's only default origin is the base compose `environment:` default `${CORS_ORIGINS:-["http://localhost:5173"]}` |
| `TEMP_PASSWORD_TTL_SECONDS`   | `temp_password_ttl_seconds` | `86400`     | Temp password Redis TTL (min 60s) |
| `FRONTEND__DIST_DIR`          | `frontend.dist_dir`    | `frontend/dist` | Location of the built SPA bundle. The **single** configured source for both the post-routing SPA fallback and the `static_files` component of `/health/detailed`: it is resolved to an absolute path once, and both read the one availability predicate, so the route table and the health verdict cannot disagree. The bundle counts as available only when the directory exists **and** carries an `index.html` — a `dist` directory without one is reported `unavailable` and installs no fallback. Container `HEALTHCHECK` is unchanged. |

> **Reserved: `CHARTS__*` is not operator guidance.** The `charts` group
> (`CHARTS__DEFAULT_COLORS`, `CHARTS__LAYOUT__*`, `CHARTS__YOY__*`) is retained
> as reserved/unused compatibility data. The fields still parse so a legacy key
> is accepted, but no runtime consumer reads them: chart rendering moved to the
> SPA, so changing a palette, Year-over-Year line style or Plotly template has
> **no effect**. The generated catalog marks the group `reserved, unused` and it
> is not part of the live control surface.

> **Hand-over `HO-9` — two Redis transport paths are still undeclared (owned by phase 01).** The
> socket bounds above are declared on `RedisSettings` and are applied by the shared factories in
> `core/redis_client.py`. They do **not** reach the two places that build their own client instead
> of using those factories, so "the Redis transport is bounded" is true of the shared factories only:
>
> - `src/mkobi/rq_worker_wrapper.py` constructs clients with `redis.Redis.from_url(...)` at three
>   sites — `check_redis_connection`, `check_worker_registered` and `start_rq_worker`'s `rq.Queue` —
>   with no `socket_timeout` and no pinned retry. It therefore inherits the library default *and*
>   wraps it in its own `MAX_RETRIES = 3` loop, so its worst case is roughly 165 s, not the ~59 s the
>   undeclared default produces on its own. Its **failure direction** is declared (3 attempts, then
>   `ConnectionError` and exit); its **transport bound** is not.
> - `src/mkobi/core/task_queue.py::get_rq_queue` is `functools.cache`d, has live callers on the
>   upload enqueue path, and now **passes the bounded transport** (`socket_timeout`,
>   `socket_connect_timeout`, and `_NO_RETRY`) explicitly — see TXN-107.
>
> The remaining `rq_worker_wrapper.py` sites are phase 01's surface
> (the rq-worker topology), so neither bound reaches them there. Any statement elsewhere
> that a Redis operation is bounded must be read as bounded **through `core/redis_client.py`**
> **or** `core/task_queue.py::get_rq_queue` — not through the worker wrapper.

## Deployment and Managed Batch Keys

A value reaches a container only through an explicit Compose entry; it is never
imported from the host environment wholesale. The matrix below lists every setting
Compose projects into a service environment, including the managed-batch
admission limits that the table above does not carry. Defaults mirror
`src/mkobi/config.py`, and a projected value is a container-creation setting:
change it in the env file and recreate the service (restart does not re-read the
environment). Units, ranges, classification and dependencies for the same keys
are in the [Configuration Reference](../99-reference/configuration-reference.md).

<!-- BEGIN GENERATED: configuration-deployment-matrix -->
<!-- Generated by .ai/tools/generate_config_catalog.py from src/mkobi/config.py. Do not edit: configuration-deployment-matrix. -->

| Variable | Setting | Default | Unit | Restart | Forwarded to |
| --- | --- | --- | --- | --- | --- |
| `ADMIN_PASSWORD` | `admin_password` | [redacted] | secret | service | app, migrate, queue-metrics, rq-worker, test-app, test-migr… |
| `ADMIN_USERNAME` | `admin_username` | [redacted] | identity | service | app, migrate, queue-metrics, rq-worker, test-app, test-migr… |
| `APP__COOKIE_SECURE` | `app.cookie_secure` | `true` | boolean | service | app |
| `APP__REVISION` | `app.revision` | `local` | identifier | service | app, queue-metrics, rq-worker |
| `AUTO_MIGRATE` | `auto_migrate` | `false` | boolean | service | app, rq-worker |
| `CORS_ORIGINS` | `cors_origins` | `[]` | origin | service | app, migrate, queue-metrics, rq-worker |
| `DATA__MANAGED_QUERY_TEARDOWN_GRACE_SECONDS` | `data.managed_query_teardown_grace_seconds` | `3.0` | seconds | service | app |
| `DATA__MANAGED_QUERY_TIMEOUT_SECONDS` | `data.managed_query_timeout_seconds` | `30` | seconds | service | app |
| `DATA__MAX_FILTER_DIM_VALUES` | `data.max_filter_dim_values` | `10000` | values | service | rq-worker |
| `DATA__MAX_GRAPHS_PER_DASHBOARD` | `data.max_graphs_per_dashboard` | `50` | charts | service | app |
| `DATA__MAX_ROWS_PER_GRAPH` | `data.max_rows_per_graph` | `2000` | rows | service | app |
| `DATA__MAX_ROWS_TOTAL` | `data.max_rows_total` | `20000` | rows | service | app |
| `DATABASE__ADMIN_PASSWORD` | `database.admin_password` | [redacted] | secret | service | app, rq-worker, test-app, test-migrate |
| `DATABASE__ADMIN_USER` | `database.admin_user` | [redacted] | role | service | app, rq-worker, test-app, test-migrate |
| `DATABASE__APPLICATION_NAME` | `database.application_name` | `mkobi-app` | label | service | app, rq-worker |
| `DATABASE__DBNAME` | `database.dbname` | `bidb` | identifier | service | app, migrate, rq-worker, test-app, test-migrate |
| `DATABASE__HOST` | `database.host` | `localhost` | host | service | app, migrate, rq-worker, test-app, test-migrate |
| `DATABASE__LOCK_TIMEOUT_MS` | `database.lock_timeout_ms` | `180000` | milliseconds | service | app, rq-worker |
| `DATABASE__MAX_OVERFLOW` | `database.max_overflow` | `20` | connections | service | app, rq-worker |
| `DATABASE__PASSWORD` | `database.password` | [redacted] | secret | service | app, migrate, rq-worker, test-app, test-migrate |
| `DATABASE__POOL_RECYCLE` | `database.pool_recycle` | `-1` | seconds | service | app, rq-worker |
| `DATABASE__POOL_SIZE` | `database.pool_size` | `10` | connections | service | app, rq-worker |
| `DATABASE__POOL_TIMEOUT` | `database.pool_timeout` | `30` | seconds | service | app, rq-worker |
| `DATABASE__PORT` | `database.port` | `5432` | port | service | app, migrate, rq-worker, test-app, test-migrate |
| `DATABASE__TEST_DBNAME` | `database.test_dbname` | `bidb_test` | identifier | service | app, migrate, rq-worker, test-app, test-migrate |
| `DATABASE__USER` | `database.user` | `mkobi_app` | role | service | app, migrate, rq-worker, test-app, test-migrate |
| `ENV` | `environment` | `development` | tier | service | app, migrate, queue-metrics, rq-worker, test-app, test-migr… |
| `JWT__ALGORITHM` | `jwt.algorithm` | `HS256` | algorithm | service | app, migrate, queue-metrics, rq-worker, test-app, test-migr… |
| `JWT__SECRET_KEY` | `jwt.secret_key` | [redacted] | secret | service | app, migrate, queue-metrics, rq-worker, test-app, test-migr… |
| `LOGGING__FILE_BACKUP_COUNT` | `logging.file_backup_count` | `5` | files | service | app, queue-metrics, rq-worker |
| `LOGGING__FILE_MAX_BYTES` | `logging.file_max_bytes` | `10485760` | bytes | service | app, queue-metrics, rq-worker |
| `LOGGING__JSON_LOGGING` | `logging.json_logging` | `true` | boolean | service | app, migrate, queue-metrics, rq-worker |
| `LOGGING__LEVEL` | `logging.level` | `INFO` | level | service | app, migrate, queue-metrics, rq-worker, test-app |
| `LOGGING__LOG_FILE` | `logging.log_file` | `null` | path | service | app |
| `MANAGED_BATCH__ADMISSION_TIMEOUT_SECONDS` | `managed_batch.admission_timeout_seconds` | `120` | seconds | service | app, rq-worker |
| `MANAGED_BATCH__CHUNK_ROWS` | `managed_batch.chunk_rows` | `2000` | rows | service | app, rq-worker |
| `MANAGED_BATCH__DB_LOCK_TIMEOUT_SECONDS` | `managed_batch.db_lock_timeout_seconds` | `5` | seconds | service | app, rq-worker |
| `MANAGED_BATCH__DB_STATEMENT_TIMEOUT_SECONDS` | `managed_batch.db_statement_timeout_seconds` | `30` | seconds | service | app, rq-worker |
| `MANAGED_BATCH__EXECUTION_LEASE_SECONDS` | `managed_batch.execution_lease_seconds` | `120` | seconds | service | app, rq-worker |
| `MANAGED_BATCH__HEARTBEAT_SECONDS` | `managed_batch.heartbeat_seconds` | `20` | seconds | service | app, rq-worker |
| `MANAGED_BATCH__JOB_TIMEOUT_SECONDS` | `managed_batch.job_timeout_seconds` | `900` | seconds | service | app, queue-metrics, rq-worker |
| `MANAGED_BATCH__LEASE_SAFETY_MARGIN_SECONDS` | `managed_batch.lease_safety_margin_seconds` | `10` | seconds | service | app, rq-worker |
| `MANAGED_BATCH__LIFETIME_SECONDS` | `managed_batch.lifetime_seconds` | `86400` | seconds | service | app, rq-worker |
| `MANAGED_BATCH__MAX_AGGREGATE_ROWS` | `managed_batch.max_aggregate_rows` | `250000` | rows the batch publishes | service | app, rq-worker |
| `MANAGED_BATCH__MAX_ATTEMPTS` | `managed_batch.max_attempts` | `3` | attempts | service | app, rq-worker |
| `MANAGED_BATCH__MAX_INTERMEDIATE_BYTES` | `managed_batch.max_intermediate_bytes` | `134217728` | bytes | service | app, rq-worker |
| `MANAGED_BATCH__MAX_MEMBER_COMPRESSED_BYTES` | `managed_batch.max_member_compressed_bytes` | `104857600` | bytes | service | app, rq-worker |
| `MANAGED_BATCH__MAX_MEMBER_EXPANDED_BYTES` | `managed_batch.max_member_expanded_bytes` | `104857600` | bytes | service | app, rq-worker |
| `MANAGED_BATCH__MAX_MEMBERS` | `managed_batch.max_members` | `64` | count | service | app, rq-worker |
| `MANAGED_BATCH__MAX_TOTAL_COMPRESSED_BYTES` | `managed_batch.max_total_compressed_bytes` | `536870912` | bytes | service | app, rq-worker |
| `MANAGED_BATCH__MAX_TOTAL_EXPANDED_BYTES` | `managed_batch.max_total_expanded_bytes` | `104857600` | bytes | service | app, rq-worker |
| `QUEUE__PERMIT_TTL_SECONDS` | `queue.permit_ttl_seconds` | `60` | seconds | service | app, rq-worker |
| `QUEUE__RETRY_AFTER_SECONDS` | `queue.retry_after_seconds` | `30` | seconds | service | app, rq-worker |
| `QUEUE__WAITING_BUDGET_SECONDS` | `queue.waiting_budget_seconds` | `3600` | seconds | service | app, queue-metrics, rq-worker |
| `RATE_LIMITER_FAIL_CLOSED` | `rate_limiter_fail_closed` | `true` | boolean | service | app, rq-worker |
| `RECREATE_TEST_DB` | `recreate_test_db` | `false` | boolean | process | test-app |
| `REDIS__DB` | `redis.db` | `0` | index | service | migrate, queue-metrics, rq-worker, test-migrate |
| `REDIS__HOST` | `redis.host` | `localhost` | host | service | app, migrate, queue-metrics, rq-worker, test-app, test-migr… |
| `REDIS__PORT` | `redis.port` | `6379` | port | service | app, migrate, queue-metrics, rq-worker, test-app, test-migr… |
| `UPLOAD__ALLOWED_EXTENSIONS` | `upload.allowed_extensions` | `["csv.gz", "csv"]` | extension | service | app |
| `UPLOAD__DATA_VOLUME_BUDGET_BYTES` | `upload.data_volume_budget_bytes` | `53687091200` | bytes | service | app, rq-worker |
| `UPLOAD__DATA_VOLUME_RESERVE_BYTES` | `upload.data_volume_reserve_bytes` | `4294967296` | bytes | service | app |
| `UPLOAD__LAZY_THRESHOLD_MB` | `upload.lazy_threshold_mb` | `10.0` | MiB | service | rq-worker |
| `UPLOAD__LEGACY_DELIVERY_COHORT_STARTED_AT` | `upload.legacy_delivery_cohort_started_at` | `null` | timestamp | service | app |
| `UPLOAD__MAX_FILE_SIZE_MB` | `upload.max_file_size_mb` | `100` | MiB | service | app, rq-worker |
| `UPLOAD__SPOOL_CAPACITY_BYTES` | `upload.spool_capacity_bytes` | `268435456` | bytes | service | app |
| `UPLOAD__SPOOL_DIR` | `upload.spool_dir` | `null` | path | service | app |
| `UPLOAD__SPOOL_PARSER_SLOTS` | `upload.spool_parser_slots` | `2` | slots | service | app |
| `UPLOAD__TEMP_DIR` | `upload.temp_dir` | derived (see the configuration reference) | path | service | app, migrate, queue-metrics, rq-worker |
<!-- END GENERATED: configuration-deployment-matrix -->

### Upload reserve in a deployed tier

`UPLOAD__DATA_VOLUME_RESERVE_BYTES` (`upload.data_volume_reserve_bytes`, default
`4294967296`, i.e. 4 GiB) keeps a free-space floor on the data volume. Plan 06
requires a **positive** lower reserve in a deployed tier, so a `Settings`
constructed with `ENV=production` or `ENV=staging` and this value at `0` is
refused at startup; the message names the variable, the plan-06 rule and the
resolved tier. The field itself keeps `ge=0` because `0` is the documented escape
for the hermetic harness, which runs under `ENV=test` (a non-guarded tier) and
pins the reserve to `0` so the suite never depends on host free space. The
non-guarded tiers (`development`, `test`) still accept `0`, and every tier
accepts a positive value. `docker/docker-compose.yml` expands the key to the
4 GiB default, so a deployment that does not override it is accepted; only an
explicit `0` is refused in a guarded tier.

### Multipart parser slots in a deployed tier

`UPLOAD__SPOOL_PARSER_SLOTS` (`upload.spool_parser_slots`, default `2`) is
enforced at admission, not merely declared. One process-wide limiter is created
by the application factory (`create_app`, published on the application state as
`app.state.multipart_spool_slots`) and the managed member upload
(`PUT /api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}/members/{member_id}`)
takes a slot from it. The legacy upload route was retired.

The slot is acquired before FastAPI reads the multipart body and released only
when the request handler returns, so a spooled part is never resident without a
slot. Two consequences follow:

- At most `UPLOAD__SPOOL_PARSER_SLOTS` managed member admissions are in
  flight at once. That caps their throughput at the slot count (2 by default);
  it does not affect any other route.
- The `(N+1)`th concurrent admission is refused immediately rather than queued.
  The refusal is the published retryable capacity problem: RFC 9457
  `UPLOAD_STORAGE_UNAVAILABLE` (HTTP 503) with `Retry-After: 30`. It is emitted
  before the body is parsed, so a refusal leaves no staged file behind and is
  never reported as an `ENOSPC` or another spool write failure. It is built by
  the same constructor as a volume-capacity refusal, so it increments the
  process-wide `refusal_count` published on `/health/detailed`; a slot refusal
  is therefore not by itself evidence that the volume lacks free space.

`UPLOAD__SPOOL_CAPACITY_BYTES` and this count are one number in two roles. The
startup check (`UploadSettings.validate_spool_capacity`) requires the declared
capacity to hold `spool_parser_slots x (UPLOAD__MAX_FILE_SIZE_MB + 1 MiB of
multipart framing)` -- 202 MiB for the shipped 100 MiB per-file ceiling -- and
the runtime limiter admits exactly that many concurrent parsers, so the mount
the check proved sufficient can never be asked to spool more parts at once.

This is a **concurrency bound only**. There is no pre-parse byte ceiling in the
application: one multipart body larger than the spool can still fail mid-request
with a spool write error regardless of the slot count. The per-body limit is the
edge's `client_max_body_size` (`512m` in `docker/docker-compose.yml`) and the
streaming multipart limits owned by plan 10, which is where that ceiling ships.

## Configuration and Contract Checks

`.\Makefile.ps1 config-check` is a standalone drift check. It is deliberately
**not** part of the `check` aggregate, whose composition is frozen, and it adds
no required development variable. The lanes share the exit contract of `scan`
and `verify_deployment_config.py`.

Run every command from the repository root. The Makefile wrapper calls
`uv run --no-sync python .ai/tools/config_check.py` for the offline and contracts
lanes, and `uv run --no-sync python .ai/tools/verify_deployment_config.py
guarded` for `--guarded`; the product — lane semantics, guard inventory and exit
codes — lives in those host-runnable tools.

| Lane | Command | Environment | Proves |
| --- | --- | --- | --- |
| Offline | `.\Makefile.ps1 config-check --offline` | Host only: no Docker, no services, no `.env`. Needs Python with the locked dependencies (the worktree `.venv`) and a full checkout. | Task 229's catalog/ENV-reference `--check`, the committed `.ai/context/openapi.json` (canonical form and projected bounds), the committed `constraints.ts` projection, generated-module headers, the `MANAGED_BATCH__*` consumer projection in `docker/docker-compose.yml`, the batch DTO member bound, and the known hardcoded upload limits. |
| Contracts | `.\Makefile.ps1 config-check --contracts` | Docker engine plus the pinned `test-app` image; host Node 24 / npm 11 with the frontend dependencies installed (`.\Makefile.ps1 fe-install`). | `.ai/context/openapi.json` equals the live application (export check inside `test-app`), and `frontend/src/shared/api/generated/api.ts` plus `constraints.ts` equal what the committed document generates (`npm --prefix frontend run check`). The `test-app` image carries no Node runtime, so the export half runs in the image and the projection half runs on the host Node toolchain. |
| Guarded | `.\Makefile.ps1 config-check --guarded` | A Python environment where the application imports, including its hard `libmagic` dependency (the `test-app` image in CI; the mode reports `2`, never a pass, when the dependency is absent). | The real `Settings` projection and the application factory decide the production and staging tiers: sanitized strong synthetic credentials, an explicit origin list and a positive upload reserve are accepted, while empty origins, a weak database password, shipped placeholder secrets and a zero upload reserve are refused. Each case runs in a clean subprocess with a temporary upload directory; no secret or resolved value is recorded. |

Guards are scoped to the policy copies and projections made configurable by
tasks 217–235; there is no blanket numeric-literal ban. Documented exceptions:
historical migrations (`alembic/versions/**`), frozen fixtures and approved
oracles (`docker/docker-compose.b07.override.yml`, `.ai/plans/codex/*.json`),
test oracles under `tests/` and `**/__tests__/**`, design tokens, the derived
admission envelope (`DERIVED_MAX_DESCRIPTOR_COUNT`), and the server filename
bound (`BATCH_FILENAME_MAX_CHARS`). The dev override, the B07 overlay and the
`.env.*` templates may carry a subset of keys with different values; only the
base deployment file is a required consumer projection.

| Exit code | Meaning |
| --- | --- |
| `0` | Every requested check completed and found no drift. |
| `1` | Every requested check completed and at least one drift/finding was reported. |
| `2` | Unavailable: a required check could not be performed, so the result is never clean. Includes a missing Docker engine, missing image, missing host Node/`frontend/node_modules`, or a partial checkout for the offline lane. |
| `3` | Usage error (no lane, conflicting lanes, or an unknown argument). |

Precedence is `2 -> 1 -> 0`. The tool has no "skipped" status: a lane that
cannot run is `2`, and a skipped required step is never counted as a pass.

### Handoff for hosted qualification (tasks 210 and 234)

Every lane is read-only. The offline and contracts lanes publish their verdict
on stdout, one line per check, followed by
`verdict: <clean|findings|unavailable> (exit <code>)`; the guarded lane publishes
the deployment verifier's sanitized JSON report.

- **Commands and working directory.** Run `.\Makefile.ps1 config-check --offline`,
  `.\Makefile.ps1 config-check --contracts` and
  `.\Makefile.ps1 config-check --guarded` from the repository root. The
  equivalent direct forms are
  `uv run --no-sync python .ai/tools/config_check.py <lane>` for the first two and
  `uv run --no-sync python .ai/tools/verify_deployment_config.py guarded`.
- **Required tools.** Offline: the repository `.venv` (locked dependencies,
  including `PyYAML`) and a full checkout. Contracts: the Docker engine, the
  pinned `test-app` image built from `docker/docker-compose.test.yml`, Node 24 /
  npm 11 and `frontend/node_modules`. Guarded: a Python environment that can
  import the application, including its hard `libmagic` dependency (the
  `test-app` image in CI).
- **Lane split.** Offline needs no Docker. Contracts requires Docker and is `2`
  when the engine is unavailable; the OpenAPI export must run in `test-app`
  because the Windows host cannot import `mkobi.main` (no `libmagic`). Guarded is
  the only lane that constructs real `Settings` and the app factory; without
  `libmagic` it is `2`, never a pass.
- **Outcome vocabulary for CI receipts.** `1` is a genuine drift/finding with
  actionable output; `2` is an environment or input problem (never a clean
  result); `3` is a caller error. There is no skip/pass conflation: do not treat
  an unavailable lane as a green check.

## Secrets Management

### Docker Secrets Support

The application supports Docker secrets through the `_FILE` suffix pattern:

```bash
# Instead of passing the secret directly:
DATABASE__PASSWORD=supersecret

# Point to a file containing the secret:
DATABASE__PASSWORD_FILE=/run/secrets/db_password
```

The custom `SecretsFileSource` class honours a `*_FILE` variable **only when the base
name — the part before the suffix — is a declared secret-bearing field**. The honoured
set is derived from `SECRET_FIELD_REGISTRY` in `config.py` rather than hard-coded, and
is exactly these five names:

| Honoured variable          | Field it populates      |
| -------------------------- | ----------------------- |
| `DATABASE__PASSWORD_FILE`  | `database.password`     |
| `DATABASE__ADMIN_USER_FILE` | `database.admin_user`  |
| `DATABASE__ADMIN_PASSWORD_FILE` | `database.admin_password` |
| `JWT__SECRET_KEY_FILE`     | `jwt.secret_key`        |
| `REDIS__PASSWORD_FILE`     | `redis.password`        |

Every other `*_FILE` variable is skipped without the file being read. A name that
resolves to a real but non-secret field is **ignored with a warning** naming the
variable and the field (never the value); a name that resolves to no field at all —
`LOGGING__LOG_FILE`, which strips to `LOGGING__LOG`, addressing nothing — is skipped
at debug level. So a path-valued or list-valued setting is not read as a secret
pointer.

A **recognised** secret pointer that is configured but cannot supply a value —
the file is missing, names a directory, or is otherwise unreadable — is reported
with a warning that names the configured variable and the condition. The warning
never carries the path or the file contents; the field then resolves from the next
source in the priority order (for example `.env` or the code default), and the
warning is what makes that fall-through visible instead of silent. A pointer that
does resolve still supplies the field and outranks `.env` and `app.yaml`, exactly
as the [Config Source Priority](#config-source-priority) table states; its
successful load is logged at debug level.

> **Per-process log file default removed.** No compose service sets
> `LOGGING__LOG_FILE` anymore. It used to be set for `app` and `rq-worker`, so
> each container opened its own rotating handler against the same file at the
> then-fixed 10 MiB x 6 files (60 MiB per writer). The path key is **not projected
> into the containers**: the dev override blanks it, so a `.env` value is used for
> interpolation only. Enable a file log with an explicit compose `environment:`
> entry (or `docker compose run -e`), for **one writer per path**. The
> rotation shape itself is now configurable: `LOGGING__FILE_MAX_BYTES` and
> `LOGGING__FILE_BACKUP_COUNT` are projected to `app`, `rq-worker` and
> `queue-metrics` with the Python defaults, so a `.env` change reaches the
> handler in every logging process and takes effect when the service is
> recreated. The family ceiling is
> `file_max_bytes x (file_backup_count + 1)` — 60 MiB at the defaults — and is
> reserved, not measured, in the aggregate storage budget. See
> [Logging](logging.md) for the rotation arithmetic.

> **Behaviour change.** Only the five names in the table above are honoured. A
> `*_FILE` variable naming a real but non-secret field, for example
> `DATABASE__USER_FILE`, used to be applied and is now ignored with a warning. The
> risk this removes is silent fallback: where no `DATABASE__USER` environment
> variable is supplied, the field would have fallen through to the next source
> down, which was the `postgres` **superuser** role the old `app.yaml` supplied,
> so a mis-set `*_FILE` could quietly downgrade the runtime connection.

Note the **double underscore** in the last row. `redis` is a nested model, so the
single-underscore spelling `REDIS_PASSWORD_FILE` addresses no field and has never been
honoured.

### Secrets in Code

- Secrets are **never logged** — the `_log_initialization()` method logs only non-sensitive settings
- Secrets are **never stored in `app.yaml`** — the YAML file contains only non-sensitive configuration
- The `extra="ignore"` model config prevents unknown fields from being stored

## Production and Staging Credential Enforcement

The application **refuses to start in production and staging** if known-weak
credentials are detected. Every guard below is gated on the resolved tier being
`production` or `staging` (see `requires_production_guards` in `config.py`); outside
those tiers the same values are permitted and only a warning is logged.

The base compose file (`docker/docker-compose.yml`) pins `ENV: production` as a
literal for `migrate`, `app` and `rq-worker`, so an env file cannot downgrade the tier
and these guards cannot be switched off that way. Only the development override
(`docker/docker-compose.override.yml`) declares a different tier.

### Admin Credentials

`Settings.validate_admin_credentials()` refuses an admin username or password that is:

- an **exact, case-insensitive member** of `WEAK_USERNAMES` / `WEAK_PASSWORDS`;
- carrying the **case-insensitive `change_me` prefix** — the shape every shipped
  `CHANGE_ME_*` template value takes, which exact membership alone misses;
- **empty or whitespace-only**;
- a password **shorter than 8 characters**;
- an **admin username that is not a valid email address** — the bootstrap identity
  is the address the administrator signs in with, so it is validated with the same
  `EmailStr` predicate the JSON login request model applies. A bare username or a
  special-use domain such as `.local` is refused here, before any provisioning
  runs, instead of producing an account no login operation can express.

The predicates live in `config.py` as `is_weak_admin_username()` and
`is_weak_admin_password()`, and the bootstrap path in
`DatabaseStarter.ensure_admin_user()` now calls the same two functions, so the two
copies cannot drift apart. They do **not** behave identically, by design: the config-level
guard uses `requires_production_guards()` (both `PRODUCTION` and `STAGING`), while the
starter guard checks `== EnvironmentEnum.PRODUCTION` directly, so only the config-level
guard raises in staging; the starter's defense-in-depth raise fires only in production.

| Value | `Settings.validate_admin_credentials()` | `DatabaseStarter.ensure_admin_user()` |
| --- | --- | --- |
| Weak **password**, production or staging tier | **Raises** `ValueError` | Warns (only **raises** in `PRODUCTION`) |
| Weak password, any other tier (development, test) | Warns (exact weak member only) | Warns (full predicate) |
| Weak **username**, production or staging tier | **Raises** `ValueError` | Warns and proceeds |
| Weak username, any other tier (development, test) | Warns (exact weak member only) | Warns (full predicate) |

The username asymmetry is deliberate: the configuration guard has already refused an
unusable username by the time the starter runs, so the starter's check is a backstop
that must never be the thing that stops a legitimate bootstrap. The password is
re-raised at the point of use because the hash is written there. Outside production and staging (i.e. development and test)
the two differ only in breadth, not in severity — the settings guard's warning covers exact weak members, while the starter applies the full composite
predicate and so also warns on a `change_me` prefix, an empty value or a short one.

The messages below come from `Settings.validate_admin_credentials`. Neither
interpolates the rejected value:

| Value | Message |
| --- | --- |
| Username is an exact weak member | `Admin username is too common. Please choose a more secure username.` |
| Username is a placeholder or empty | `Admin username is unset or still a shipped placeholder value. Set ADMIN_USERNAME to the administrator's email address.` |
| Username is not a valid email address | `Admin username must be a valid email address so the administrator can sign in. Set ADMIN_USERNAME to the administrator's email address (for example admin@your-domain.example).` |
| Password is an exact weak member | `Admin password is too common. Please choose a more secure password.` |
| Password carries the `change_me` prefix | `Admin password is a known placeholder value. Set ADMIN_PASSWORD to a strong, unique password.` |
| Password is empty after strip | `Admin password must not be empty. Set ADMIN_PASSWORD to a strong, unique password.` |
| Password is shorter than 8 characters | `Admin password is too short. Please choose a stronger password.` |

**Required in production and staging:**
- `ADMIN_USERNAME` must be explicitly set to a valid email address outside
  `WEAK_USERNAMES`, with no `change_me` prefix and not empty
- `ADMIN_PASSWORD` must be explicitly set to a value at least 8 characters long that
  is neither a known weak value nor a `change_me` placeholder

In development and test, default credentials are permitted but a warning is logged.

### JWT Secret Key

- `JWT__SECRET_KEY` must be explicitly set in production; `JWTSettings.validate_secret_key`
  refuses any value shorter than 32 characters, and refuses an exact, case-insensitive
  member of `JWTSettings.WEAK_SECRETS`.
- `JWTSettings.WEAK_SECRETS` lists only the values long enough to reach its membership
  test: `change_me_use_openssl_rand_hex_32` and `dev-secret-key-for-local-development`.
  The 32-character length guard owns short values — `password`, `secret`, `admin`,
  `123456`, `change_me`, `default` and `change_me_in_production` are all below the
  guard and are refused for their length rather than their membership. The list is not
  a general weak-word list; a maintainer must not re-add short spellings, because they
  cannot be reached.
- `Settings.validate_production_credentials()` adds a refusal for a
  `change_me` prefix on the same field in production **and staging** (both are
  covered by `requires_production_guards`).
- The base compose file uses `${JWT__SECRET_KEY:?...}`, which aborts interpolation when
  the variable is absent.

### Database Password

- `DATABASE__PASSWORD` must be explicitly set in production and staging.
  `Settings.DATABASE_URL`
  raises when it is unset in production and staging.
- `Settings.validate_production_credentials()` refuses an exact, case-insensitive member
  of `WEAK_PASSWORDS` and a `change_me` prefix. Outside production and staging both are
  permitted and a warning is logged, which is what allows a convenient development database.
- `DATABASE__ADMIN_PASSWORD` is the superuser credential used by `db/starter.py`
  to recreate the test database. It is supplied **only** in the development
  override and the test stack; the production base file does not set it. When it
  is configured at the production or staging tier it is held to the **same**
  predicate as the database password: an exact, case-insensitive member of
  `WEAK_PASSWORDS`, a `change_me` prefix, empty or whitespace-only, or shorter
  than 8 characters. The two password rows are symmetric; before this guard the
  admin field checked only the placeholder prefix and emptiness, so the bare
  weak member `postgres` and a too-short value passed unexamined.
- **`DATABASE__PASSWORD` carries two roles in the base compose file.** In the
  `db` service it initialises the PostgreSQL **superuser** password
  (`POSTGRES_PASSWORD`, interpolated from `DATABASE__PASSWORD`); in the `migrate`
  service it is the migration connection password (`DATABASE__PASSWORD`). The
  least-privilege `mkobi_app` role's password is supplied as `MKOBI_APP_PASSWORD`
  and mapped onto `DATABASE__PASSWORD` for `app` and `rq-worker` only.
  `DATABASE__ADMIN_USER` and `DATABASE__ADMIN_PASSWORD` are **not** part of the
  production definition: they appear only in the development override and the
  test stack. See
  [Docker Guide](../11-guides/docker.md#required-variables).
- `${DATABASE__PASSWORD:?...}` is required by `db` and `migrate`; `app` and `rq-worker`
  require `${MKOBI_APP_PASSWORD:?...}` instead.
- **Where `mkobi_app`'s privileges come from depends on the tier.** The main
  (development and production) database is granted its schema, table and sequence
  privileges by the Docker init scripts under `docker/init-scripts/`, which run
  once when the PostgreSQL data volume is first initialised; nothing in the
  application grants them. The test database recreated by
  `db/starter.py::recreate_test_database` does not go through those scripts, so
  that function grants `mkobi_app` the equivalent set itself — the five grants are
  applied inside one explicit transaction, so a partial grant set cannot survive.
  The two sources are deliberately separate: init scripts own the main database,
  the starter owns the recreated test database, and neither grants on the other's
  behalf.

### CORS Origins

- `CORS_ORIGINS` must be explicitly configured in production or staging
- The application validates CORS configuration at startup and raises an error if origins are not set in production or staging mode
- `Settings.validate_cors_origins` refuses a `"*"` wildcard outright in production and staging, naming the wildcard and how to remove it; in every other tier the
  wildcard and any non-`http(s)` entry are dropped with a warning
- `Settings.validate_cors_origins_not_placeholder` additionally refuses the known
  placeholder origins — the `CorsOriginsPlaceholder` vocabulary (`http://localhost:3000`,
  `http://localhost:5173`, `https://example.com`, `https://your-domain.com`) — in
  production **and staging**. No YAML layer supplies origins, so an unconfigured
  production or staging start surfaces only the Compose-supplied default
  `http://localhost:5173`; an explicitly supplied placeholder is still refused.

### Temp Password TTL

- `TEMP_PASSWORD_TTL_SECONDS` bounds an outstanding temporary credential (default: `86400` = 24 hours)
- A Pydantic `field_validator` enforces a minimum value of `60` seconds
- The plaintext lives only in the issuing process's bounded holder; Redis holds an opaque `temp_pwd_locator:{token}` marker, and both expire after the configured TTL
- This setting affects both admin password reset and registration approval flows
- Retrieval claims the locator atomically (`GETDEL`) and removes the local entry, so the handle is single-use; process exit invalidates outstanding handles earlier

## YAML Configuration

The packaged `app.yaml` (at `src/mkobi/settings/app.yaml`) is an **override
document, not a defaults document**. It currently declares no values at all: it
is comment-only, and every effective default is owned by the Python definitions
in `src/mkobi/config.py` (and, for the advertised version, by the installed
distribution's metadata). A value is added only when a deployment-independent
override must outrank the code default without being an environment variable or a
secret, so there is exactly one authority per setting.

It is loaded via pydantic-settings `YamlConfigSettingsSource` and has lower
priority than environment variables, Docker secrets, and `.env` files; it still
outranks a constructor keyword argument and the code default. Keeping the file
present (even comment-only) preserves the existing source behaviour — deleting it
would make the YAML source behave like a missing file.

The migration tree location is governed by `script_location` in `alembic.ini`, resolved
relative to the ini file via `%(here)s`; no application setting carries it. In particular
`app.yaml` supplies no role for the database connection: `settings/app.yaml` deliberately
omits a `database.user` key, so a deployment that omits `DATABASE__USER` falls back to the
code default `DatabaseSettings.user` (`mkobi_app`, the least-privileged role) rather than
the `postgres` superuser.

The complete list of configurable concepts — with classification, ownership,
visibility, ranges, dependencies and the Compose projection — is the
[Configuration Reference](../99-reference/configuration-reference.md).

## Settings Singleton

Configuration is accessed through a module-level singleton:

```python
from mkobi.config import get_config

config = get_config()
```

The `get_config()` function uses a cached global `_settings` instance, ensuring a single configuration source throughout the application.

`clear_config_cache()` is that cache's only reset. In the test suite the autouse
`_reset_config_cache` fixture calls it around every test, so a test that mutates
`os.environ` cannot leave its configuration — or its `JWT__SECRET_KEY` — cached
for the next one; see [Settings Cache](testing.md#settings-cache).

## Key Properties

The `Settings` class exposes convenient properties that map to nested config values:

| Property              | Source Path                   | Description                    |
| --------------------- | ----------------------------- | ------------------------------ |
| `DATABASE_URL`        | `database.database_url`       | Full asyncpg connection URL    |
| `TEST_DATABASE_URL`   | `database.test_database_url`  | Test database connection URL   |
| `upload_temp_dir`     | `upload.temp_dir`             | Temp file directory            |
| `max_file_size`       | `upload.max_file_size_mb`     | Max upload size in bytes       |
| `allowed_file_types`  | `upload.allowed_extensions`   | Allowed file extensions        |
| `log_level`           | `logging.level`               | Logging level                  |

> `allowed_mime_types` was **removed** from this table and from `config.py`. The
> admitted MIME set is now declared in exactly one place — the three `MimeTypeEnum`
> members — with no configuration key able to widen or narrow it. The detector behind
> it (libmagic) is a hard startup dependency enforced by `main.check_dependencies` from
> the **app-required** set: `magic` is certified because the API entrypoint imports
> `mkobi.services.file_processing`, which imports it at boot. The verdict is therefore
> the image's rather than the host's. See
> [Processing API](../03-processing/processing-api.md) for what that changed.

## Cross-References

- [Backend Architecture](architecture.md) — System architecture and startup lifecycle
- [Logging](logging.md) — Logging configuration and standards
- [Security](../08-security/) — Security configuration details
- [Deployment](../10-deployment/deployment.md) — Production deployment and Docker Compose
- [Security Overview](../08-security/security-overview.md) — Production credential enforcement and secrets management
