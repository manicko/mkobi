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

- **Two separate control planes.** The nine `MANAGED_BATCH__*` keys are
  application admission limits validated by `Settings().managed_batch`. The six
  resource variables are Compose container limits. They are independent operator
  settings, not a bytes-to-RAM formula.
- **`--env-file` is interpolation, not injection.** A value reaches a container
  only through an explicit `${KEY:-default}` entry. The base file declares the
  same nine entries for `app` and `rq-worker`; the development override inherits
  them by key merge and does not mask them.
- **Unset is conservative.** With no variables set, the Compose defaults equal
  the application defaults and the previously implicit container limits.
- **Application validation is final.** Invalid or incoherent values raise a
  validation error at settings construction; nothing clamps, falls back to a
  permissive value or disables a bound. An out-of-envelope value (for example
  `MANAGED_BATCH__MAX_MEMBERS=500`) makes `app` and `rq-worker` restart-loop at
  startup; `.\Makefile.ps1 up` reports this as a startup crash and
  `.\Makefile.ps1 logs rq-worker` shows the cause.

## Managed Batch Keys

Byte counts are raw integers; there is no `MiB`/`GB` suffix. Defaults mirror
`src/mkobi/config.py`.

| Variable | Field | Default | Meaning |
| --- | --- | ---: | --- |
| `MANAGED_BATCH__MAX_MEMBERS` | `max_members` | 64 | Members per batch. Hard application cap: **64** |
| `MANAGED_BATCH__MAX_MEMBER_COMPRESSED_BYTES` | `max_member_compressed_bytes` | 104857600 | Compressed bytes per member (100 MiB) |
| `MANAGED_BATCH__MAX_TOTAL_COMPRESSED_BYTES` | `max_total_compressed_bytes` | 536870912 | Compressed bytes per batch (512 MiB) |
| `MANAGED_BATCH__MAX_MEMBER_EXPANDED_BYTES` | `max_member_expanded_bytes` | 104857600 | Expanded bytes per member (100 MiB). The existing CSV loader enforces the **1073741824 bytes (1 GiB)** per-file ceiling, and both the API and the worker refuse a larger per-member value when settings are constructed at startup, before any job is admitted |
| `MANAGED_BATCH__MAX_TOTAL_EXPANDED_BYTES` | `max_total_expanded_bytes` | 104857600 | Expanded bytes per batch (100 MiB) |
| `MANAGED_BATCH__MAX_INTERMEDIATE_BYTES` | `max_intermediate_bytes` | 134217728 | Cumulative intermediate bytes (128 MiB) |
| `MANAGED_BATCH__MAX_AGGREGATE_ROWS` | `max_aggregate_rows` | 250000 | Cumulative aggregate rows |
| `MANAGED_BATCH__CHUNK_ROWS` | `chunk_rows` | 2000 | Reader chunk rows (must not exceed the row ceiling) |
| `MANAGED_BATCH__JOB_TIMEOUT_SECONDS` | `job_timeout_seconds` | 900 | Managed deadline in seconds |

The 1 GiB ceiling applies **per file only**. `MANAGED_BATCH__MAX_TOTAL_EXPANDED_BYTES`
is not capped by it, so the approved 5 GiB batch total remains valid.

The approved full-import example below is the copyable operational block; the
B07 numeric table itself stays in
[Deployment → B07 managed-import profile](../10-deployment/deployment.md#b07-managed-import-profile)
and is not copied here.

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

## Where the Values Come From

| Environment | File | Interpolation |
| --- | --- | --- |
| Development | repository `.env` | `.\Makefile.ps1 up` passes `--env-file .env`; `config` renders the same file |
| Production | `docker/.env.production` | `docker compose --env-file docker/.env.production -f docker/docker-compose.yml ...` |

A variable exported in the invoking shell takes precedence over the env file for
interpolation. Both tracked templates carry the capacity/resource names as
**commented** documentation, plus one delimited approved full-import example, so
"unset" continues to use the single conservative defaults.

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

## Free-Space Preflight

Before a full data run, confirm **at least 4 GiB free** on the disk-backed
`app_data` volume. Nothing enforces this; it is an operator check. See
[Deployment → B07 managed-import profile](../10-deployment/deployment.md#b07-managed-import-profile)
for the approved precondition.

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

- **Members are capped at 64.** Arbitrary coherent values work within the
  validation constraints; member count is not unbounded.
- **An out-of-envelope value crashes the stack at startup.** For example,
  `MANAGED_BATCH__MAX_MEMBERS=500` exceeds the 64 cap, so `app` and `rq-worker`
  fail while `Settings()` is constructed and restart. `.\Makefile.ps1 up` reports
  that a service crashed at startup (non-zero exit) or is restarting, rather than
  a slow start; read the cause with `.\Makefile.ps1 logs rq-worker`.
- **Do not change only `UPLOAD__MAX_FILE_SIZE_MB`.** The managed envelope binds
  a full import: member/batch compressed and expanded bytes, intermediate bytes,
  cumulative rows and the managed deadline. Raising the legacy upload size alone
  does not widen those bounds.
- A batch that failed and was cleaned up is **terminal**. Its member transfer
  cannot be resumed or replayed; apply the settings, then create a new batch and
  transfer the files again.
- The application never raises limits automatically and never bypasses a check.

## Related

- [Docker Guide](docker.md) — compose projects, services, ports and profiles
- [Deployment](../10-deployment/deployment.md) — production operations and the B07 numeric table
- [Create Dashboard](create-dashboard.md) — dashboard creation and upload workflow
