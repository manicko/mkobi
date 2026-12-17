---
id: docker-capacity
domain: guides
tags:
  - docker
  - managed-import
  - capacity
  - configuration
related:
  - docker-guide
  - deployment
  - create-dashboard
---

# Import Capacity and Container Resources

## Purpose

Operators set managed-import admission limits and the `rq-worker`/`db` container
resources through the same environment files Compose already uses. This guide
defines the units, where each value is read from, how to verify the resolved
configuration without printing secrets, and how to recover a failed batch.

There is no new command, settings API, profile selector or capacity preset:
`.\Makefile.ps1 up` (development) and the documented production
`docker compose --env-file docker/.env.production ... --profile production`
invocation remain the entry points.

## Main Concepts

- **Two separate control planes.** The seventeen `MANAGED_BATCH__*` keys are
  application admission limits validated by `Settings().managed_batch`. The six
  resource variables are Compose container limits. They are independent operator
  settings, not a bytes-to-RAM formula.
- **`--env-file` is interpolation, not injection.** A value reaches a container
  only through an explicit `${KEY:-default}` entry. The base file declares the
  same seventeen entries for `app` and `rq-worker`; the development override
  inherits them by key merge and does not mask them.
- **Unset is conservative.** With no variables set, the Compose defaults equal
  the application defaults and the previously implicit container limits.
- **Application validation is final.** Invalid or incoherent values raise a
  validation error at settings construction; nothing clamps, falls back to a
  permissive value or disables a bound. An out-of-envelope value (for example
  `MANAGED_BATCH__MAX_MEMBERS=700`, above the **657** declaration ceiling) makes
  `app` and `rq-worker` restart at startup; `.\Makefile.ps1 up` reports this as a
  startup crash and `.\Makefile.ps1 logs rq-worker` shows the cause.

## Managed Batch Keys

Byte counts are raw integers; there is no `MiB`/`GB` suffix. Defaults mirror
`src/mkobi/config.py`.

| Variable | Field | Default | Meaning |
| --- | --- | ---: | --- |
| `MANAGED_BATCH__MAX_MEMBERS` | `max_members` | 64 | Members per batch. Default **64**. The 2 MiB admission JSON envelope gives a declaration ceiling of **657**. End-to-end qualification at **500** is pending. |
| `MANAGED_BATCH__MAX_MEMBER_COMPRESSED_BYTES` | `max_member_compressed_bytes` | 104857600 | Compressed bytes per member (100 MiB) |
| `MANAGED_BATCH__MAX_TOTAL_COMPRESSED_BYTES` | `max_total_compressed_bytes` | 536870912 | Compressed bytes per batch (512 MiB) |
| `MANAGED_BATCH__MAX_MEMBER_EXPANDED_BYTES` | `max_member_expanded_bytes` | 104857600 | Expanded bytes per member (100 MiB). The existing CSV loader enforces the **1073741824 bytes (1 GiB)** per-file ceiling, and both the API and the worker refuse a larger per-member value when settings are constructed at startup, before any job is admitted |
| `MANAGED_BATCH__MAX_TOTAL_EXPANDED_BYTES` | `max_total_expanded_bytes` | 104857600 | Expanded bytes per batch (100 MiB) |
| `MANAGED_BATCH__MAX_INTERMEDIATE_BYTES` | `max_intermediate_bytes` | 134217728 | Cumulative intermediate bytes (128 MiB) |
| `MANAGED_BATCH__MAX_AGGREGATE_ROWS` | `max_aggregate_rows` | 250000 | Rows the batch publishes: the merged rows stored. The same admitted value also caps the live read and publication chunk size |
| `MANAGED_BATCH__CHUNK_ROWS` | `chunk_rows` | 2000 | Reader chunk rows (must not exceed the row ceiling) |
| `MANAGED_BATCH__JOB_TIMEOUT_SECONDS` | `job_timeout_seconds` | 900 | Managed deadline in seconds. Must stay below `LIFETIME_SECONDS` |
| `MANAGED_BATCH__ADMISSION_TIMEOUT_SECONDS` | `admission_timeout_seconds` | 120 | Admission window; must not exceed the batch lifetime |
| `MANAGED_BATCH__EXECUTION_LEASE_SECONDS` | `execution_lease_seconds` | 120 | Execution lease renewed by the worker heartbeat and the cleaner |
| `MANAGED_BATCH__HEARTBEAT_SECONDS` | `heartbeat_seconds` | 20 | Worker heartbeat interval; shorter than the execution lease |
| `MANAGED_BATCH__LIFETIME_SECONDS` | `lifetime_seconds` | 86400 | Batch expiry horizon; longer than the lease and the job timeout |
| `MANAGED_BATCH__MAX_ATTEMPTS` | `max_attempts` | 3 | Recovery redeliveries before the batch is settled as terminal |
| `MANAGED_BATCH__DB_STATEMENT_TIMEOUT_SECONDS` | `db_statement_timeout_seconds` | 30 | Per-transaction PostgreSQL `statement_timeout` |
| `MANAGED_BATCH__DB_LOCK_TIMEOUT_SECONDS` | `db_lock_timeout_seconds` | 5 | Per-transaction PostgreSQL `lock_timeout`; no larger than the statement timeout |
| `MANAGED_BATCH__LEASE_SAFETY_MARGIN_SECONDS` | `lease_safety_margin_seconds` | 10 | Margin by which a statement plus heartbeat wait must fit inside the lease |

The eight operational timing keys are one shared policy, forwarded verbatim to
both `app` and `rq-worker`. `Settings().managed_batch` rejects an incoherent
combination at startup in either process: heartbeat must be shorter than the
execution lease, the lease shorter than the lifetime, the job timeout shorter
than the lifetime, the lock wait no larger than the statement wait, and the
statement/heartbeat waits plus the safety margin must fit inside the lease.
These values are read at runtime by the worker heartbeat, the admission and
recovery path, the cleaner and the transaction timeout installer; changing one
requires recreating the service (below), not a restart.

The five reconciliation and cleanup knobs
(`reconciliation_page_size`, `recovery_candidates_per_tick`,
`cleanup_candidates_per_tick`, `cleanup_entries_per_pass`,
`cleanup_pass_seconds`) stay internal: they are loop-tuning bounds of the
built-in cleaner, not operator capacity controls, and are not forwarded.

The 1 GiB ceiling applies **per file only**. `MANAGED_BATCH__MAX_TOTAL_EXPANDED_BYTES`
is not capped by it, so the approved 5 GiB batch total remains valid.

## Frozen Per Batch vs Live

An accepted batch freezes its workload budget in the
`ingestion_batches.accepted_execution_policy` JSONB column: a versioned, closed
snapshot written in the same transaction as the admission deadlines. Upload,
preparation, publication and the worker read those bounds from the snapshot, so
changing a key only affects batches accepted afterwards.

The snapshot carries the version that states how its per-member compressed bound
is read:

- **Version 2** is what a new admission writes. Its member bound is the
  *effective* bound at admission: `min(UPLOAD__MAX_FILE_SIZE_MB at admission,
  MAX_MEMBER_COMPRESSED_BYTES)`. Upload and preparation use that stored value as
  is, so moving `UPLOAD__MAX_FILE_SIZE_MB` never narrows an accepted batch.
- **Version 1** rows (accepted before the effective snapshot) store the managed
  bound alone and keep the explicit legacy resolution
  `min(live UPLOAD__MAX_FILE_SIZE_MB, stored bound)`.
- A row accepted before the snapshot existed (column `NULL`) follows the
  documented legacy path and keeps tracking the live managed values under the
  live upload cap for its remaining lifetime.

**Rollback consequence: the version 2 snapshot is forward-only.** A `version: 2`
accepted-policy row can only be read by code that understands version 2. An older
release that knows only `version: 1` treats the stored version as unknown and
refuses the batch as corrupt. Rolling the application image back therefore
requires draining the accepted `version: 2` batches — let each reach a terminal
state, or cancel/clear it — before selecting the older image; it is the same
one-way pattern the [Migration Index-DDL
Policy](../09-database/migration-index-policy.md#63-the-one-way-consequence)
records for a schema/version rollback. New code reads version 1 and `NULL` rows;
old code cannot read version 2.

| Key | Per batch | Read by |
| --- | --- | --- |
| `MAX_MEMBER_COMPRESSED_BYTES` | snapshotted: version 2 as the effective bound, version 1 as the managed bound | upload and preparation; version 2 uses the stored value, version 1 applies `min(UPLOAD__MAX_FILE_SIZE_MB, stored)` |
| `MAX_TOTAL_COMPRESSED_BYTES` | snapshotted | upload and preparation |
| `MAX_MEMBER_EXPANDED_BYTES` | snapshotted | preparation |
| `MAX_TOTAL_EXPANDED_BYTES` | snapshotted | preparation |
| `MAX_INTERMEDIATE_BYTES` | snapshotted | preparation |
| `MAX_AGGREGATE_ROWS` | snapshotted | the published-row ceiling (compared with the rows the batch stores) and the read/publication chunk cap |
| `JOB_TIMEOUT_SECONDS` | snapshotted as the execution duration | worker execution bound and the status observation hint |
| `MAX_MEMBERS` | applied at admission, not stored | admission gate and the managed upload quota |
| `CHUNK_ROWS` | live, capped by the admitted row budget | preparation and publication |
| `ADMISSION_TIMEOUT_SECONDS`, `LIFETIME_SECONDS`, `MAX_ATTEMPTS`, `EXECUTION_LEASE_SECONDS`, `HEARTBEAT_SECONDS`, `LEASE_SAFETY_MARGIN_SECONDS`, `DB_STATEMENT_TIMEOUT_SECONDS`, `DB_LOCK_TIMEOUT_SECONDS` | live | admission, worker and database waits |

`UPLOAD__MAX_FILE_SIZE_MB` is not a managed-batch key. It is operator policy for
**new** admissions: the current value is folded into a new version 2 member bound
at admission, and it is not re-read for an accepted version 2 batch. Version 1
and `NULL` rows keep it as a live minimum. Capabilities advertise exactly the
bound a new admission would freeze.

## Database and Read-Side Controls

These supported controls are forwarded to their real consumers with defaults
equal to `src/mkobi/config.py`. They are process-creation settings: changing one
requires recreating the service, not restarting or rebuilding it.

| Variable | Field | Default | Forwarded to | Read by |
| --- | --- | ---: | --- | --- |
| `DATABASE__LOCK_TIMEOUT_MS` | `database.lock_timeout_ms` | 180000 | `app`, `rq-worker` | `db/advisory_lock.py` rebuild lock wait (`0` means unbounded and is refused on the aggregate-rebuild path) |
| `DATABASE__POOL_SIZE` | `database.pool_size` | 10 | `app`, `rq-worker` | `db/session.py` engine pool |
| `DATABASE__MAX_OVERFLOW` | `database.max_overflow` | 20 | `app`, `rq-worker` | `db/session.py` engine pool |
| `DATABASE__POOL_TIMEOUT` | `database.pool_timeout` | 30 | `app`, `rq-worker` | `db/session.py` engine pool |
| `DATABASE__POOL_RECYCLE` | `database.pool_recycle` | -1 | `app`, `rq-worker` | `db/session.py` engine pool |
| `DATABASE__APPLICATION_NAME` | `database.application_name` | mkobi-app | `app`, `rq-worker` | `db/session.py` PostgreSQL `application_name` |
| `DATA__MAX_ROWS_PER_GRAPH` | `data.max_rows_per_graph` | 2000 | `app` | managed-query response budget |
| `DATA__MAX_ROWS_TOTAL` | `data.max_rows_total` | 20000 | `app` | managed-query response budget |
| `DATA__MAX_FILTER_DIM_VALUES` | `data.max_filter_dim_values` | 10000 | `rq-worker` | worker aggregate rebuild and managed preparation |
| `DATA__MANAGED_QUERY_TIMEOUT_SECONDS` | `data.managed_query_timeout_seconds` | 30 | `app` | managed-query work budget and `statement_timeout` |
| `DATA__MANAGED_QUERY_TEARDOWN_GRACE_SECONDS` | `data.managed_query_teardown_grace_seconds` | 3.0 | `app` | managed-query teardown grace |
| `UPLOAD__ALLOWED_EXTENSIONS` | `upload.allowed_extensions` | `["csv.gz", "csv"]` | `app` | legacy upload admission |
| `UPLOAD__LAZY_THRESHOLD_MB` | `upload.lazy_threshold_mb` | 10.0 | `rq-worker` | CSV loader builder selection |
| `UPLOAD__DATA_VOLUME_RESERVE_BYTES` | `upload.data_volume_reserve_bytes` | 4294967296 | `app` | upload free-space preflight (`utils/staging_capacity.py`); a guarded tier refuses `0`, which only a non-guarded tier such as `ENV=test` may use |
| `UPLOAD__DATA_VOLUME_BUDGET_BYTES` | `upload.data_volume_budget_bytes` | 53687091200 | `app`, `rq-worker` | aggregate artefact-and-log budget (`utils/staging_capacity.py`, `DP-10-7-v2`); `0` disables it and is allowed only outside a guarded tier, and a positive value must fit one managed batch |

No service receives all host environment variables: a value crosses the boundary
only through these explicit `${KEY:-default}` entries. The `migrate` service keeps
its own `NullPool` engine and is not forwarded the application pool controls.

The approved full-import example below is the copyable operational block; the
B07 numeric table itself stays in
[Deployment → B07 managed-import profile](../10-deployment/deployment.md#b07-managed-import-profile)
and is not copied here.

## PostgreSQL Connection Ceiling and Budget

The database service declares its connection ceiling explicitly instead of
inheriting the image default:

```yaml
# docker/docker-compose.yml, db service
command:
  - "postgres"
  - "-c"
  - "max_connections=100"
  - "-c"
  - "superuser_reserved_connections=3"
```

`max_connections` is the store ceiling; `superuser_reserved_connections` is a
slice reserved **inside** it for a superuser repair session, so the application
capacity is `100 - 3 = 97`. Both are start-up arguments, not init-script
changes, so they apply to an existing `postgres_data` volume on the next
database container start. The development override does not redeclare the
command, so the PG 19 development database inherits the same ceiling; the
standalone test stack runs the same `100 / 3` values from its own image.

The production coordinate is read back, not assumed: the CI job
`ci-postgresql18-parity` starts the production PostgreSQL 18 digest with this
same command on a disposable tmpfs cluster and asserts the running server
reports `max_connections=100` and `superuser_reserved_connections=3` before it
runs migrations. The PostgreSQL 19 suite remains the primary gate; the parity
lane is evidence for the production ceiling, not a second suite. See
[Testing → PostgreSQL 18 production-parity
lane](../06-backend/testing.md#postgresql-18-production-parity-lane).

The deployable budget in `.ai/tools/verify_deployment_config.py`
(`ConnectionBudget`) is additive and uses declared counts only:

```
required  = (app processes + work horses) × (pool_size + max_overflow)
          + app processes × 1 starter connection
          + 1 migration connection
          + operator headroom
available = max_connections - superuser_reserved_connections
```

- **App processes.** One per app container: the production image starts a single
  Uvicorn process and the base service sets `restart: "no"`, so a stale
  `--workers` fan-out or operator process flag is not accepted as a multiplier.
- **Work horses.** One per worker container: `rq.Worker([queue])` is constructed
  without a `concurrency` argument. Use `-WorkerHorses` only when a deployment
  changes that construction.
- **Steady pools plus overflow.** `DATABASE__POOL_SIZE` + `DATABASE__MAX_OVERFLOW`
  per process, counted at its full size because a saturated pool is exactly when
  the ceiling matters.
- **Startup and migration.** One starter connection per app process (its five
  `DatabaseStarter` call sites run sequentially) plus one for `alembic upgrade
  head`, which can overlap a rolling redeploy.
- **Operator headroom.** Ten connections by default (`-OperatorHeadroom`),
  reserved for a `psql` repair, a backup client, a restore rehearsal and slack.

With the shipped one-app/one-worker topology (`10 + 20 = 30` per process) the
budget is `60` steady + `2` startup/migration + `10` headroom = **72 required**
against **97 available**, leaving **25 spare**. A topology over `available` is a
finding (exit `1`) that names the arithmetic and the fix; nothing is clamped.

```powershell
# Shipped topology from the tracked files (declares and checks the ceiling).
uv run --no-sync python .ai/tools/verify_deployment_config.py rendered

# A running owned project: replica counts are the operator's input, both server
# settings are read from the container.
uv run --no-sync python .ai/tools/verify_deployment_config.py runtime `
  -Project mkobi-config-verify -AppReplicas 1 -WorkerReplicas 1
```

## Container Resource Keys

`mem_limit` and `deploy.resources.limits.memory` carry the same expression, so
Compose cannot reject them as divergent. Memory values are raw bytes; CPU is a
decimal number of cores.

| Variable | Service | Attribute(s) | Default |
| --- | --- | --- | ---: |
| `WORKER_MEMORY_BYTES` | `rq-worker` | `mem_limit`, `deploy.resources.limits.memory` | 536870912 |
| `WORKER_MEMORY_SWAP_BYTES` | `rq-worker` | `memswap_limit` | 1073741824 |
| `WORKER_CPUS` | `rq-worker` | `deploy.resources.limits.cpus` | 0.5 |
| `DB_MEMORY_BYTES` | `db` | `mem_limit`, `deploy.resources.limits.memory` | 1073741824 |
| `DB_MEMORY_SWAP_BYTES` | `db` | `memswap_limit` | 2147483648 |
| `DB_CPUS` | `db` | `deploy.resources.limits.cpus` | 1.0 |

`*_MEMORY_SWAP_BYTES` is the **combined memory-plus-swap** ceiling, not an extra
swap allowance. Set memory and swap together, keep `swap >= memory`, and note
that equal values disable swap. Raising only memory above the shipped swap value
fails at container create (`Minimum memoryswap limit should be larger than memory
limit`). Reservations, ports, mounts, health checks, `app` limits and `redis`
limits are unchanged.

## Limit-versus-VM Capacity Incoherence

The container memory limits are **ceilings, not reservations**: an idle container
does not consume its limit. The sum of the declared ceilings can still exceed the
memory available to the whole Docker VM, and then the limits can never all be
reached at once. On this development host that is already true:

| Source | Declared memory limits |
| --- | ---: |
| Main `.env` (approved B07-style full-import envelope): `db` 2 GiB + `rq-worker` 3 GiB + `app` 1 GiB + `redis` 256 MiB | **6.25 GiB** |
| Worktree default (`.env.example`): `db` 1 GiB + `rq-worker` 512 MiB + `app` 1 GiB + `redis` 256 MiB | **2.75 GiB** |
| Configured WSL2 / Docker VM cap (`.wslconfig memory=4GB`; `docker info` reports 3.82 GiB) | **~4 GiB** |

The main `.env` therefore declares about 1.6x more memory than the VM can hold, and
the frozen `docker/docker-compose.b07.override.yml` pins
`WORKER_MEMORY_BYTES=5368709120` (5 GiB) to `rq-worker` alone, which is larger than
the entire 3.82 GiB VM. That envelope is therefore **unsatisfiable on this host**: the
container can never receive its declared limit, and a full-import acceptance run would
need a temporarily larger VM (`.wslconfig memory=8GB` plus a WSL restart) rather than a
silent config edit.

The safe response is to keep the VM cap and bound what the host side consumes: the
frontend gate caps Vitest workers (see
[Testing → Frontend concurrency](../06-backend/testing.md#running-tests)), and heavy
Docker-backed gates run serialized with the other lane's stack stopped. Do **not**
"fix" this by quietly raising the WSL/Docker VM cap — the host has only a few GB spare,
so a larger VM starves Windows and the very gate it is meant to pass. Nor by shrinking
the approved B07 envelope inside a worktree: worktrees already run at the smallest
defaults, and lowering the approved values would change a product acceptance bound.

## Where the Values Come From

| Environment | File | Interpolation |
| --- | --- | --- |
| Development | repository `.env` | `.\Makefile.ps1 up` passes `--env-file .env`; `config` renders the same file |
| Production | `docker/.env.production` | `docker compose --env-file docker/.env.production -f docker/docker-compose.yml ...` |

A variable exported in the invoking shell takes precedence over the env file for
interpolation. All four tracked templates (`.env.example`,
`docker/.env.example`, `docker/.env.development`, `docker/.env.production.example`)
carry the supported capacity, timing and connection names as **commented**
documentation, plus one delimited approved full-import example in the two
deployment templates, so "unset" continues to use the single conservative
defaults. The tracked `docker/.env.production.example` is copied to the
git-ignored live `docker/.env.production`, which is the file an operator edits.

**Frozen B07 overlay.** `docker/docker-compose.b07.override.yml` remains an
acceptance fixture. If an operator explicitly adds it as the **last** `-f` file,
its literals pin the B07 values and win over the env-configurable base entries.
Do not use the overlay and env capacity as competing sources for the same run.

## Apply Changes by Recreating

Environment and resource edits are container-creation settings:

- `restart` does **not** re-read the environment and does not apply new limits.
- `up -d --wait` recreates services whose configuration changed; add
  `--force-recreate` if an unchanged service must be replaced.
- No image rebuild is needed for env-only changes.
- Recreating applies the environment/resource change only. It does **not**
  upgrade an existing image: the expanded-limit refusal detail added by task 205
  appears only when the worker runs an image built from that code. Recreating an
  old worker image keeps the old behaviour, so deploy the new application image
  separately.

```powershell
# Development: edit .env, then recreate.
.\Makefile.ps1 up
```

```powershell
# Production: edit docker/.env.production, then recreate the full stack with the
# nginx edge. The explicit production env file is required.
docker compose -p mkobi --env-file docker/.env.production -f docker/docker-compose.yml --profile production up -d --wait
```

For a deliberately API-only production stack without the edge, omit
`--profile production` and keep the same explicit env file:

```powershell
docker compose -p mkobi --env-file docker/.env.production -f docker/docker-compose.yml up -d --wait
```

Capacity-only changes and image deployment are separate operations: changing an
env file never pulls or builds an image, and deploying a new image does not
require a capacity edit.

## Verify Effective Capacity (Sanitized)

Never dump the full resolved configuration: `docker compose config` prints
interpolated credentials. Filter to the capacity names only.

For a repeatable, mode-based check use
[Verify Configuration Across Deployment Layers](#verify-configuration-across-deployment-layers-read-only)
below, which parses the render and never prints it.

```powershell
docker compose -p mkobi --env-file .env -f docker/docker-compose.yml -f docker/docker-compose.override.yml config --format json |
  ConvertFrom-Json |
  ForEach-Object {
    $_.services.app.environment.PSObject.Properties |
      Where-Object { $_.Name -like 'MANAGED_BATCH__*' } |
      ForEach-Object { '{0}={1}' -f $_.Name, $_.Value }
  }
```

```powershell
# Actual runtime limits of the running worker.
docker inspect mkobi-rq-worker-1 --format 'Memory={{.HostConfig.Memory}} MemorySwap={{.HostConfig.MemorySwap}} NanoCpus={{.HostConfig.NanoCpus}}'

# Effective application settings (no credentials are printed).
docker compose -p mkobi --env-file .env -f docker/docker-compose.yml -f docker/docker-compose.override.yml exec app /app/.venv/bin/python -c "from mkobi.config import Settings; print(Settings().managed_batch.model_dump())"
```

### Multipart spool slot occupancy (admin)

`/health/detailed` publishes the multipart parser-slot numbers this replica
enforces, as the `multipart_spool` sub-record of the existing
`stale_processing_reconciler` component (no separate endpoint or exporter):

| Field | Meaning |
| --- | --- |
| `slots` | The configured `UPLOAD__SPOOL_PARSER_SLOTS` count |
| `in_use` | Slots held right now; `in_use == slots` means the next multipart upload is refused |
| `refusals` | Multipart admissions refused for lack of a slot, cumulative since process start |
| `peak_in_use` | Whole-run high-water mark of `in_use`, advanced on every acquisition and never above `slots` |

```powershell
# The record is read with the same admin credentials as any /health/detailed call
# (see the Health API guide); filter to the slot record and print nothing else.
# 8010 is the dev stack's published app port; use the deployment's own port.
$health = Invoke-RestMethod -Uri http://127.0.0.1:8010/health/detailed -Headers @{ Authorization = "Bearer $env:MKOBI_ADMIN_TOKEN" }
$health.components.stale_processing_reconciler.multipart_spool
```

The record measures **parser-slot occupancy**, not spool byte utilization: it
counts admitted multipart parsers, not the bytes they wrote. Do not try to
derive byte usage by walking the spool directory: Starlette spools a part into
an already-unlinked POSIX temporary file, so an in-flight part has no directory
entry and a walk is blind to it (S13 in
`.ai/research/353-log-and-temporary-file-retention.md`). Spool capacity is
sized at startup instead: `spool_parser_slots × (max upload size + framing)`
must fit `UPLOAD__SPOOL_CAPACITY_BYTES`, and the physical `tmpfs` is sized by
`SPOOL_TMPFS_SIZE_BYTES`.

All four fields are per-process in-memory state: they reset when the process
restarts (`slots` re-read from configuration, the others to `0`), and the record
is a last-value snapshot, not an event history. Under the shipped single-process
topology this is the whole deployment; if the service is scaled out, each
replica reports its own slot usage because each enforces its own bound.
`refusals` and `peak_in_use` never decrease while the process lives.

## Verify Configuration Across Deployment Layers (Read-Only)

`.ai/tools/verify_deployment_config.py` is the single verification entry point.
It has four modes, one exit contract and no write path: a render is parsed and
discarded, guarded mode builds settings and the app factory only inside
temporary subprocesses, and runtime mode only reads container metadata and the
store's `max_connections` / `superuser_reserved_connections`. It never mutates
Compose state.

| Mode | Runs on | Inspects |
| --- | --- | --- |
| `local` | host (or any Python env where `mkobi` is importable) | the selected `MANAGED_BATCH__*`/`DATABASE__*`/`DATA__*`/`UPLOAD__*` values from the process environment and `.env`, the pinned migration head, the migration-vs-ORM CHECK targets, and the broker delivery-grace relation |
| `rendered` | host with the Docker Compose CLI (no daemon) | the base, base+dev and base+production renders with synthetic interpolation values and an empty `--env-file`: API/worker policy agreement, the derived member envelope, container resource bindings, the declared store connection ceiling and shipped connection budget, and the same schema targets |
| `guarded` | host or container **with libmagic** | the real `Settings` projection and the application factory for production and staging, each case in a clean subprocess with synthetic credentials, an explicit origin list and a temporary upload directory. Positive cases must be accepted; intentional negative cases must be refused. A missing dependency is `2`, never a pass |
| `runtime` | **host only**, against one owned disposable project | that project's actual containers: resource limits, projected policy, and the full PostgreSQL connection budget against the store's declared `max_connections` and `superuser_reserved_connections` when replica inputs are supplied |

```powershell
uv run --no-sync python .ai/tools/verify_deployment_config.py local
uv run --no-sync python .ai/tools/verify_deployment_config.py rendered
uv run --no-sync python .ai/tools/verify_deployment_config.py guarded
uv run --no-sync python .ai/tools/verify_deployment_config.py runtime `
  -Project mkobi-config-verify -Service rq-worker `
  -ExpectedMemoryBytes 536870912 -ExpectedMemorySwapBytes 1073741824 -ExpectedCpus 0.5
```

On a host without libmagic (for example the Windows development host) the
guarded mode reports `2` (unavailable) for every case that must construct the
application; the CI `ci-config` job runs it in the pinned `test-app` image, where
the dependency is present.

Exit codes are the scan contract: `0` every requested check passed, `1` at least
one finding, `2` unavailable (a required check could not run, so the result is
never clean), `3` usage. A skipped check is never a pass: an unrendered form or a
project with no containers is `2`.

Rendering is **not** deployed proof — the rendered report says so, and only
`runtime` mode inspects a real deployment. Runtime mode refuses the shared
`mkobi` and `mkobi-test` projects, never runs inside the credential-free `tools`
container (it has `network_mode: none` and no Docker socket), and compares the
containers against expectations you supply (the rendered report's sanitized
policy, the B07 table, or `-ExpectedEnv KEY=VALUE`).

Redaction: `local`, `rendered` and `runtime` compare or report only
`MANAGED_BATCH__*`, `DATA__*` and the six `DATABASE__` connection controls.
`guarded` records only each case's decision, the stage that made it and the
tier. No secret, no digest of a secret, no synthetic or resolved value, no
rendered document body and no capacity derived from a RAM ratio is recorded.

## Docker VM, Host and VHDX Disk Budgets

The development environment's Docker VM and physical Windows disk pressure are
declared separately from application storage budgets such as the `app_data`
reserve and aggregate artefact budget. `docker/resource-lifecycle.json` (schema
contract in [Docker Guide](docker.md#declarative-resource-lifecycle-configuration))
is the single MKOBI declaration home, and the generic engine
`.ai/tools/docker_resource_lifecycle.ps1` enforces it; neither measures or
targets unmanaged persistent data, and neither changes product behaviour. Ruling `DRL-4` records
the separate VM/host budget and host-level VHDX boundary.

| Scope | Declarative key | Shipped threshold | Unit / probe | Refusal behavior |
| --- | --- | --- | --- | --- |
| Docker VM filesystem | `disk.docker_vm.minimum_free` | `10 GiB` | `{value, unit}`: positive number plus `B`, `KiB`, `MiB`, `GiB`, `TiB`, `PiB` or decimal `KB`, `MB`, `GB`, `TB`, `PB`, case-insensitive; probed by `docker run --rm --network none` with `probe_image: alpine:3.20` and `probe_command: [/bin/df, -Pk, /]` | Free bytes below threshold: `refusal: disk-pressure:docker-vm` (exit 1); probe failure: `refusal: disk-probe-failed:docker-vm` |
| Physical host drives | `disk.host.minimum_free` + `disk.host.drives` | `20 GiB` per drive, drives `[C, D]` | Same `{value, unit}` byte budget; each listed drive checked separately through host drive free-space query | Free bytes below threshold: `refusal: disk-pressure:host:<drive>` (exit 1); probe failure: `refusal: disk-probe-failed:host:<drive>` |
| Host VHDX reporting | `disk.vhdx.path` + `disk.vhdx.maintenance` | `D:\00-Docker\DockerDesktopWSL\disk\docker_data.vhdx`; `maintenance: separate-host-operation` | Configurable host file path; report includes `Exists` and file-length `SizeBytes` only when present; not a free-space threshold | Reported separately from budget checks; finish/lifecycle cleanup never compacts, moves, resizes or deletes it |

The explicit read-only report is:

```powershell
.\Makefile.ps1 docker-lifecycle disk-budget [--json]
```

It prints each scope's free bytes, minimum-free bytes and `ok` state, then the
VHDX path, existence, size and maintenance disposition; any pressure or probe
failure sets the named refusal and exit code `1`, otherwise exit `0`. No command
in this report mutates Docker, host disks or the VHDX. This explicit command is
the only check that evaluates the declared budgets: build, rebuild,
`worktree-finish` and lifecycle cleanup targets do not invoke it automatically.

**Measured provenance, not thresholds.** The `disk.observations` block records
the research baseline from revision `c237c2b0025794e19b4a829c29d50108f65c7ed8`:
Docker VM overlay free `879.0 GiB`, host C free `246.37 GiB`, host D free
`230.43 GiB` and `docker_data.vhdx` `159,784,108,032 B` (`159.78 GB` decimal /
`148.81 GiB`). These are historical observations retained for provenance; the
configurable refusal thresholds are the separate `minimum_free` budgets above and
the recorded live readings are not acceptance targets.

**Host VHDX maintenance boundary.** The Docker WSL data VHDX is a dynamic, sparse
host file that does not shrink when Docker deletes images or volumes. Compaction
or shrinking is a separate host-level operation with its own explicit trigger,
preflight, free-space check and operator authorisation, outside
`worktree-finish`, `fullclean`, `docker-lifecycle audit` and `disk-budget`. The
host path is configuration (`disk.vhdx.path`), so another host supplies its own
path; VHDX size reporting stays separate from the free-space threshold budgets
and is never compared as a minimum-free rule. The explicit
`docker-lifecycle disk-budget` check fails closed with a named refusal on pressure
or probe failure; build and cleanup targets do not call it automatically, so run
it explicitly before disk-heavy work. No step silently prunes Docker resources to
recover space.

## Free-Space Preflight

Before a full data run, confirm **at least 4 GiB free** on the disk-backed
`app_data` volume. This is the sizing target for the approved full import
(`minimum_free_bytes_before_live_run = 4294967296`), derived by plan 10's volume
budget; it is a pre-run check on the *sizing*, not the only guard.

Admission itself is enforced. When `UPLOAD__DATA_VOLUME_RESERVE_BYTES`
(`upload.data_volume_reserve_bytes`, default `4294967296`, i.e. 4 GiB; a deployed
tier refuses `0`) is positive, the staging writers refuse work the volume cannot hold
while leaving that reserve free: the legacy upload route before its partial
exists, every managed member before its own partial, and the managed worker
before it prepares intermediates. The same decision enforces the aggregate
artefact-and-log budget (`UPLOAD__DATA_VOLUME_BUDGET_BYTES`, default
`53687091200`, i.e. 50 GiB; `DP-10-7-v2`), evaluated in the same critical section
as `counter + R * C_attempt + L + required <= B`. A refusal is the retryable `503`
`UPLOAD_STORAGE_UNAVAILABLE` problem with a finite `Retry-After`, it leaves no
retained partial, no accepted row and no accepted member, and a retry after space
is freed needs no manual repair. `/health/detailed` publishes the last decision's
observed free bytes, required bytes, effective reserve and cumulative refusal
count under the existing `stale_processing_reconciler` component, together with
the budget counters (`staged_bytes`, `budget_bytes`, `budget_reserved_bytes`,
`budget_refusal_count`, `budget_probe_failures`); a budget refusal advances only
`budget_refusal_count`, so pressure is visible without a metrics exporter (see
[Health API](../05-health/health-api.md#the-capacity-observation)).
The sibling `multipart_spool` record on the same component publishes the
multipart parser-slot occupancy (`slots`, `in_use`, `refusals`, `peak_in_use`);
it is slot pressure, not byte pressure, and is described under
[Multipart spool slot occupancy](#multipart-spool-slot-occupancy-admin).
Capacity refusal is owned by plan 06 (this worktree); the volume sizing and the
reserve derivation remain plan 10's. The final production reserve number is gated
on plan 06 (artifact ceiling) and plan 11 (measured amplification). The aggregate
budget's derivation, correcting walk and reclamation bound are in
[Temp File Cleanup → The Aggregate Budget](../03-processing/file-cleanup.md#the-aggregate-budget-dp-10-7-v2).

**What the preflight does not guard.** FastAPI/Starlette parses and spools the
multipart body to `TMPDIR` **before** the route function runs, so by the time
`staging_capacity.require_capacity` measures free space the body is already on
disk (in the base tier, the bounded `/run/mkobi-upload-spool` tmpfs; under the B07
overlay, `/app/data/tmp_uploads`). The reserve decides whether the accepted file
is admitted into the application upload directory; it does **not** prevent a
request body from filling the spool. Until plan 07's streamed ASGI request-body
ceiling lands, a full spool surfaces as `ENOSPC` mid-request rather than an early
`413` (see [Deployment → Multipart spool and request-body temp
files](../10-deployment/deployment.md#multipart-spool-and-request-body-temp-files)).

See [Deployment → B07 managed-import profile](../10-deployment/deployment.md#b07-managed-import-profile)
for the approved precondition and [Artefact and log volume
budget](../10-deployment/deployment.md#artefact-and-log-volume-budget) for the
50 GiB operating budget, which is enforced at admission as the aggregate budget
above — with the bounded walk, the accepted `W` transient and the external sinks
stated in [Temp File Cleanup → The Aggregate Budget](../03-processing/file-cleanup.md#the-aggregate-budget-dp-10-7-v2).

```powershell
docker compose -p mkobi --env-file .env -f docker/docker-compose.yml -f docker/docker-compose.override.yml exec app df -h /app/data
docker system df
```

## Approved Full-Import Example

The values follow plan 76 and the frozen B07 overlay; the tracked templates carry
this block between stable markers, and a test parses it so documentation and
configuration cannot drift. The sizing manifest
(`.ai/plans/codex/29-theiss-b07-approved-bounds.json`) records the same managed
bounds except the deadline: it keeps `job_timeout_seconds` at 1800 s, derived
from preparation time alone, while plan 76 and the overlay approve 2400 s for the
full import. `CHUNK_ROWS=2000` equals the shipped default: it exercises the key
path and changes nothing.

```dotenv
MANAGED_BATCH__MAX_MEMBERS=35
MANAGED_BATCH__MAX_MEMBER_COMPRESSED_BYTES=16777216
MANAGED_BATCH__MAX_TOTAL_COMPRESSED_BYTES=402653184
MANAGED_BATCH__MAX_MEMBER_EXPANDED_BYTES=268435456
MANAGED_BATCH__MAX_TOTAL_EXPANDED_BYTES=5368709120
MANAGED_BATCH__MAX_INTERMEDIATE_BYTES=2147483648
MANAGED_BATCH__MAX_AGGREGATE_ROWS=20000000
MANAGED_BATCH__CHUNK_ROWS=2000
MANAGED_BATCH__JOB_TIMEOUT_SECONDS=2400
WORKER_MEMORY_BYTES=5368709120
WORKER_MEMORY_SWAP_BYTES=5368709120
WORKER_CPUS=4.0
DB_MEMORY_BYTES=2147483648
DB_MEMORY_SWAP_BYTES=2147483648
DB_CPUS=2.0
```

## Limits and Recovery

- **Member declarations default to 64 and are bounded by the admission JSON
  envelope.** The managed member-transfer quota is per actor and per sliding
  hour, and it allows
  `max(100, MANAGED_BATCH__MAX_MEMBERS, the persisted expected_members of this batch)`
  attempts. The managed counter lives in its own `managed-upload:{actor}`
  namespace, so it never consumes the legacy route's counter. A full batch
  therefore needs a **fresh window**: an actor that already spent part of its
  hour on another batch can still be refused mid-transfer with HTTP 429 and
  `Retry-After`. The floor of 100 and the 3600-second window are internal
  technical bounds owned by the code - the floor in
  `src/mkobi/models/ingestion_batch.py`, the window at the managed upload call
  site - and neither is a deployment setting. The legacy single-file upload
  route keeps its own separate `upload:{actor}` 100-per-hour quota and shares no
  counter with a managed batch.
- **An out-of-envelope value crashes the stack at startup.** For example,
  `MANAGED_BATCH__MAX_MEMBERS=700` exceeds the **657** declaration ceiling, so
  `app` and `rq-worker` fail while `Settings()` is constructed and restart.
  `.\Makefile.ps1 up` reports that a service crashed at startup (non-zero exit)
  or is restarting, rather than a slow start; read the cause with
  `.\Makefile.ps1 logs rq-worker`.
- **Do not change only `UPLOAD__MAX_FILE_SIZE_MB`.** For a new admission the cap
  also becomes its version 2 per-member bound, but the managed envelope still
  binds a full import: member/batch compressed and expanded bytes, intermediate
  bytes, the published-row ceiling and the managed deadline. Raising the legacy
  upload size alone does not widen those bounds, and it never widens an accepted
  batch.
- A batch that failed and was cleaned up is **terminal**. Its member transfer
  cannot be resumed or replayed; apply the settings, then create a new batch and
  transfer the files again.
- The application never raises limits automatically and never bypasses a check.

## Related

- [Docker Guide](docker.md) — compose projects, services, ports and profiles
- [Deployment](../10-deployment/deployment.md) — production operations and the B07 numeric table
- [Create Dashboard](create-dashboard.md) — dashboard creation and upload workflow
