---
id: health-api
domain: health
tags:
  - health-check
  - monitoring
  - database
  - kubernetes
  - load-balancer
  - uptime
related:
  - system-overview
  - data-flow
  - deployment
  - backend-architecture
---

# Health Check API

## Overview

The health check API provides endpoints for monitoring application availability and component status. These endpoints are intended for load balancers, container orchestrators (e.g., Kubernetes liveness/readiness probes), and monitoring systems.

**Base path:** `/`

**Auth level:** Public for `/health`. `/health/detailed` **requires an administrator** (`D-15-G` / `SECB-4`): an unauthenticated caller receives `401` and an authenticated non-admin receives `403`, both via the RFC 9457 error path.

---

## Endpoints

### 1. Basic Health Check

Returns the overall application status and database connectivity state.

| Attribute      | Value                          |
| -------------- | ------------------------------ |
| **Method**     | `GET`                          |
| **Path**       | `/health`                      |
| **Auth level** | Public                         |

**Response** (`200 OK`):

```json
{
  "status": "healthy",
  "database": "connected"
}
```

**Response** (`503 Service Unavailable`):

Returned when the database is not reachable. The body is RFC 9457 Problem
Details, served with the `application/problem+json` media type, matching every
other error the API emits (see [Error Format](../08-security/error-format.md));
the `code` is `SERVICE_UNAVAILABLE`.

```json
{
  "type": "https://api.mkobi.com/errors/service_unavailable",
  "title": "Service unavailable",
  "status": 503,
  "detail": "Database is not reachable",
  "code": "SERVICE_UNAVAILABLE"
}
```

**Behavior:**
- Executes a `SELECT 1` query against the PostgreSQL database to verify connectivity
- Returns `200` with `"status": "healthy"` if the query succeeds
- Returns `503` with an RFC 9457 Problem Details body if the query fails (database unreachable or connection error)
- Logs the error at `ERROR` level on failure

---

### 2. Detailed Health Check

Returns the overall application status along with per-component health information.

| Attribute      | Value                                             |
| -------------- | ------------------------------------------------- |
| **Method**     | `GET`                                             |
| **Path**       | `/health/detailed`                                |
| **Auth level** | Administrator only (`D-15-G` / `SECB-4`); `401` unauthenticated, `403` non-admin |

> **Reduced body (`D-15-H` / `SECB-4`).** The response no longer discloses the absolute filesystem path of the client bundle or any raw database/Redis driver exception text, because that text can carry a host, port or connection string. The component structure and the operationally useful signals (component name, status, timings, counters, lease state) are kept.

**Response** (`200 OK`):

```json
{
  "status": "healthy",
  "components": {
    "database": {
      "status": "connected",
      "type": "postgresql"
    },
    "static_files": {
      "status": "available"
    },
    "redis": {
      "status": "connected",
      "type": "redis"
    },
    "stale_processing_reconciler": {
      "status": "ok",
      "lease_state": "holder",
      "last_success_at": "2026-10-01T07:05:00+00:00",
      "last_swept_count": 0,
      "last_failed_count": 0,
      "sweep_count": 1,
      "unprotected_ticks": 0,
      "settled_count": 0,
      "terminal_count": 0,
      "busy_count": 0,
      "unsafe_count": 0,
      "locks_reclaimed_count": 0,
      "locks_busy_count": 0,
      "locks_unsafe_count": 0,
      "capacity": {
        "observed_free_bytes": 42949672960,
        "last_required_bytes": 1048576,
        "effective_reserve_bytes": 536870912,
        "refusal_count": 0,
        "staged_bytes": 1073741824,
        "budget_bytes": 53687091200,
        "budget_reserved_bytes": 402653184,
        "budget_refusal_count": 0,
        "budget_probe_failures": 0
      },
      "multipart_spool": {
        "slots": 2,
        "in_use": 0,
        "refusals": 0,
        "peak_in_use": 1
      }
    },
    "reconciler_heartbeat": {
      "status": "live",
      "holder_id": "3f1c2e9a7b4d4f6a8c0e1d2b3a4f5e6d",
      "written_at": "2026-10-01T07:05:00+00:00",
      "age_seconds": 4.2,
      "last_tick_at": "2026-10-01T07:05:00+00:00",
      "last_success_at": "2026-10-01T07:05:00+00:00",
      "operations": {
        "cleanup_stale_processing_logs": {
          "ok": true,
          "count": 0,
          "failed_count": 0,
          "observed_at": "2026-10-01T07:05:00+00:00",
          "error_category": null
        },
        "mark_orphaned_uploaded_logs_failed": {
          "ok": true,
          "count": 0,
          "failed_count": 0,
          "observed_at": "2026-10-01T07:05:00+00:00",
          "error_category": null
        },
        "settle_abandoned_legacy_deliveries": {
          "ok": true,
          "count": 0,
          "failed_count": 0,
          "observed_at": "2026-10-01T07:05:00+00:00",
          "error_category": null
        },
        "cleanup_stale_temp_files": {
          "ok": true,
          "count": 0,
          "failed_count": 0,
          "observed_at": "2026-10-01T07:05:00+00:00",
          "error_category": null
        },
        "reconcile_managed_batches": {
          "ok": true,
          "count": 0,
          "failed_count": 0,
          "observed_at": "2026-10-01T07:05:00+00:00",
          "error_category": null
        }
      }
    }
  }
}
```

**Response** (`200 OK` with unhealthy status):

Returned when one or more components are unavailable. The overall `status` field is computed from the `database` component only, so a failing non-database component never changes it.

```json
{
  "status": "unhealthy",
  "components": {
    "database": {
      "status": "disconnected",
      "type": "postgresql"
    },
    "static_files": {
      "status": "unavailable"
    }
  }
}
```

**Components checked:**

| Component      | Check                                                      | Type        |
| -------------- | ---------------------------------------------------------- | ----------- |
| `database`     | Executes `SELECT 1` against PostgreSQL                     | Critical    |
| `static_files` | Verifies the resolved bundle directory exists **and** carries `index.html` | Non-critical|
| `redis`        | Sends a `PING` on the process-wide shared client from `get_async_redis_client()` (cached, not closed by the probe) | Non-critical (reported only) |
| `stale_processing_reconciler` | Reports **this replica's** lease state and last completed sweep | Observability only |
| `reconciler_heartbeat` | Reads the deployment-wide aggregate heartbeat from Redis and binds it to the replica that currently owns the lease | Observability only |

**Behavior:**
- Database check: same connectivity test as the basic endpoint; the driver exception is logged server-side and is **not** echoed in the response
- Static files check: verifies the configured bundle directory (default `frontend/dist`, populated by `npm run build`) exists **and** contains an `index.html`; reports `"available"` only for that predicate, otherwise `"unavailable"`. The absolute path is **not** disclosed. A `dist` directory without an `index.html` is reported `"unavailable"` because the same helper gates the post-routing SPA fallback: with no `index.html` the fallback is not installed, the router keeps its built-in 404 handler, and SPA paths answer `404`. The health verdict and the route table therefore cannot disagree
- Redis check: sends a `PING` on the process-wide shared client from `get_async_redis_client()` (the `@functools.cache`d client in `core/redis_client.py`), mirrors the `database` component's vocabulary (`"connected"` / `"disconnected"`, with `type: "redis"`); the driver exception is logged server-side and is **not** echoed in the response. The client is **not closed** by the probe: closing it here would evict the pooled connections every later request depends on; it is closed once at lifespan teardown instead, so a health poll cannot leak a connection pool. The transport is bounded (see the [Configuration](../06-backend/configuration.md) note on the Redis socket timeouts), so a blackholed Redis reports the outage in roughly one second rather than blocking for a minute
- The overall `status` is computed from the `database` component only: it is `"unhealthy"` if and only if the database check fails. `static_files`, `redis` and both reconciler components never change it, and `/health/detailed` always returns `200`
- Neither reconciler component changes the overall `status` — see [below](#24-health-is-deliberately-unchanged)
- Redis never changes the overall `status` either: a degraded Redis is reported as `"disconnected"` while the overall `status` stays `"healthy"`. This is the `DP-1` ruling (2026-10-03): Redis is a *detailed* component that never moves liveness

#### 2.1 The `stale_processing_reconciler` Component

The production image runs a **single** uvicorn process (the `prod` CMD has no `--workers`), so by default exactly one reconciler runs. The lease still matters if the deployment is scaled to several application replicas: every process would otherwise start its own copy of the periodic reconciler. A Redis-backed lease elects exactly one holder; this component makes **this replica's** side of that election observable.

It is **observability only**. It is not a readiness or correctness signal, and it never contributes to the overall `status` field.

**Fields:**

| Field | Meaning |
| ----- | ------- |
| `status` | `not_started` before the lifespan has published any state; otherwise `starting` until the first sweep completes, then `ok` |
| `lease_state` | `unknown`, `holder`, `not_holder` or `unprotected` |
| `last_success_at` | ISO-8601 UTC timestamp of the last **completed** sweep, or `null`. It advances even on a tick that marked zero rows, so a frozen value means the loop has died rather than that it had nothing to do |
| `last_swept_count` | Work items the last completed tick disposed of (may be `0`): processing rows moved to a terminal state **plus** stale temp files removed on the same tick. It is **not** a count of failed rows alone -- a value of `137` may mean 0 rows and 137 files |
| `last_failed_count` | Stale temp files the last completed tick **failed** to remove -- a genuine `OSError` other than `FileNotFoundError` (`CleanupResult.failed`), possibly `0`. Kept **apart** from `last_swept_count` and **never** summed into it: `record_success` is called as `record_success(swept, failed)`, so `failed` is published as its own field, never folded into the swept total; a failed removal is retried on the next tick, not counted as disposed-of |
| `sweep_count` | Completed ticks since the process started |
| `unprotected_ticks` | Completed ticks that ran without holding the lease because Redis was unreachable |
| `settled_count` | Legacy-delivery rows this replica has moved from `queued` to `failed` because the background job they were waiting for can never run (the broker conclusively has no such job, or it already finished unsuccessfully). Cumulative since the process started. It is **not** part of `last_swept_count` and never increments `sweep_count` |
| `terminal_count` | The subset of `settled_count` whose job was found already in a terminal RQ state (`finished`, `failed`, `stopped`, `canceled`) rather than missing |
| `busy_count` | Candidates the settlement sweep left untouched because their job still exists and may run (`queued`, `deferred`, `scheduled`, `rate_limited`, `ready_to_enqueue`, `started`). Cumulative |
| `unsafe_count` | Candidates the settlement sweep left untouched because the delivery could not be verified: the broker was unreachable, an RQ status was unrecognised, the job id carries another identity, or the row names no dashboard. Unverifiable is never read as absence, so nothing is settled. Cumulative |
| `locks_reclaimed_count` | Managed-batch per-batch mutex files unlinked after terminal durable cleanup `COMPLETED` (cleanup-pass retirement plus the bounded historical pass). Cumulative, separate from the delivery counters |
| `locks_busy_count` | Per-batch lock entries preserved because a holder owns the mutex or its locator stripe. A contending holder always wins over retirement. Cumulative |
| `locks_unsafe_count` | Per-batch lock entries preserved because retirement eligibility or lock identity could not be proved (database proof failed/timed out, unsafe path). Unverifiable is never read as reclaimable. A mutex retained for a still-active batch is not counted here. Cumulative |
| `capacity` | A nested record describing the staging volume's last admission decision — see [The capacity observation](#the-capacity-observation) below. It is **not** a delivery or lock counter |
| `multipart_spool` | A nested record of the multipart parser-slot occupancy this replica enforces — see [The multipart spool slot observation](#the-multipart-spool-slot-observation) below. It is **not** a byte or delivery counter |

`lease_state` values:

| Value | Meaning |
| ----- | ------- |
| `holder` | This replica won the lease and is the one sweeping |
| `not_holder` | Redis was reached and the lease belongs to another replica; this replica does not sweep |
| `unprotected` | Redis could not be reached. The lease **fails open**: this replica sweeps anyway, because the sweep is a monotone, idempotent update and skipping it during an outage would leave nobody sweeping |
| `unknown` | No state published yet |

The lease is a load-and-observability optimisation, never a correctness gate: only `not_holder` (proof that a live holder exists) suppresses a sweep.

**The settlement counters.** On the same tick, and only on the lease holder, the loop settles abandoned legacy uploads: rows accepted after `UPLOAD__LEGACY_DELIVERY_COHORT_STARTED_AT` whose background job is conclusively missing or already terminal are moved to `failed`. A job that still exists (waiting or running) and an unverifiable delivery are left alone. The four counters above report that work in their own fields; they are cumulative, independent of `sweep_count`, and never part of `last_swept_count`. When the cohort setting is unset or empty -- the default -- the sweep is inert: it does not read the database and does not open a broker client, and all four counters stay at `0`. A value must be an ISO-8601 timestamp with an explicit timezone offset, because the candidate window compares it against a timezone-aware `started_at`.

**The lock-retirement counters.** The same reconciler retires managed-batch per-batch mutexes after durable terminal cleanup and reclaims crash leftovers in a bounded historical pass. `locks_reclaimed_count`, `locks_busy_count` and `locks_unsafe_count` report that work on this same component, in their own fields. They are cumulative and independent of `sweep_count` and `last_swept_count`: unlinking a mutex is a filesystem lifecycle event, not a work item the age sweep disposed of. The eligibility, busy-holder precedence, cursor bound and coordinated-pause procedure are documented in [Temp File Cleanup → Batch Lock Lifecycle and Retirement](../03-processing/file-cleanup.md#batch-lock-lifecycle-and-retirement).

#### The capacity observation

`capacity` reports the staging volume's most recent admission decision, so an operator can tell capacity pressure from a hard failure without a metrics exporter. It is written by the request path itself: every managed-member admission and every worker intermediate preflight updates it, under a process-wide lock, and this endpoint reads it. The component set is deliberately unchanged - the record nests inside `stale_processing_reconciler` rather than adding a fifth component.

| Field | Meaning |
| ----- | ------- |
| `observed_free_bytes` | Free bytes on the staging volume that the last admission decision observed, or `null` before the first decision in this process |
| `last_required_bytes` | Bytes that decision reserved (the declared size, the per-file ceiling or the managed bound), or `null` |
| `effective_reserve_bytes` | The `UPLOAD__DATA_VOLUME_RESERVE_BYTES` reserve that decision applied, or `null`. `0` means enforcement is disabled and only the raw free space bounded the write |
| `refusal_count` | Free-space capacity refusals this process has raised, cumulative. A refusal is the retryable `503` `UPLOAD_STORAGE_UNAVAILABLE` problem and never resets |
| `staged_bytes` | The shared artefact-byte counter's value at the last budget decision, or `null` before the first measurement. It is **artefact bytes only**; the file-log family is reserved, not counted |
| `budget_bytes` | The configured `UPLOAD__DATA_VOLUME_BUDGET_BYTES`; `0` means the aggregate budget is disabled |
| `budget_reserved_bytes` | The reservation held by the last **decision** (`R * C_attempt + L`); a startup/tick measurement updates `staged_bytes` and `budget_bytes` but preserves this value. An operator adds it to `staged_bytes` to read the whole |
| `budget_refusal_count` | Aggregate-budget refusals this process has raised, cumulative and kept apart from `refusal_count` |
| `budget_probe_failures` | Counter, row-count or measurement failures. A probe failure degrades the additive guard to the free-space reserve; it is not a refusal |

A growing `refusal_count` beside a shrinking `observed_free_bytes` is free-space pressure: the volume cannot hold the requested bytes above the reserve. A refusal with ample `observed_free_bytes` and a healthy volume instead points at a busy volume lock or a filesystem-reported exhaustion (`ENOSPC`); those share the refusal count but do not overwrite the byte accounting, which still describes the last probe. A growing `budget_refusal_count` with `staged_bytes + budget_reserved_bytes` near `budget_bytes` is aggregate pressure: the artefact-and-log budget cannot hold the new block plus the in-flight preparation reservation. These fields are **not** the delivery counters (`settled_count`, `terminal_count`, `busy_count`, `unsafe_count`) or the lock-retirement counters above: those count settlement and retirement events, while `capacity` describes one admission decision. The record is the **API process's** view of the shared counter: the tick rewrite runs in the API process, so a worker-only pressure period becomes visible at the next rewrite. The guards themselves, their `503` + `Retry-After` contract and each writer's guarantee that a refusal leaves no partial are documented in [Temp File Cleanup → The Aggregate Budget](../03-processing/file-cleanup.md#the-aggregate-budget-dp-10-7-v2).

#### The multipart spool slot observation

`multipart_spool` reports how much of this replica's **parser-slot** capacity the multipart admission guard is using, so an operator can tell slot pressure from a byte or database fault. The managed ingestion-batch member upload route carries `MultipartSpoolSlotRoute` (`api/multipart_spool_slots.py`); the legacy upload route was retired. One slot is taken before the request body is parsed (the point where Starlette spools an oversized part into `TMPDIR`) and returned when the handler exits. A full slot set is refused immediately with the retryable `503` `UPLOAD_STORAGE_UNAVAILABLE` problem and a finite `Retry-After`; nothing queues. The record is read from the very limiter the routes admit through (`limiter_for`/`app.state`), so a published count can never disagree with the enforced one, and the component set is unchanged — it nests inside `stale_processing_reconciler` beside `capacity`.

| Field | Meaning |
| ----- | ------- |
| `slots` | The configured `UPLOAD__SPOOL_PARSER_SLOTS` count: the maximum number of multipart admissions that may hold a spooled body at once in this process |
| `in_use` | Slots held right now. Equal to `slots` means the next multipart admission is refused |
| `refusals` | Multipart admissions this process has refused because every slot was held, cumulative. A successful admission never resets it |
| `peak_in_use` | The largest `in_use` any admission has produced in this process — a whole-run high-water mark. It is advanced inside each acquisition, not sampled periodically, so a burst between two polls is never missed, and it can never exceed `slots` |

**Scope and lifetime.** These fields are **parser-slot occupancy**, not spool filesystem byte utilization: they count the admissions the guard allows, never the bytes those admissions have written. The spool's byte usage is bounded at startup by `spool_parser_slots × (max upload size + framing)` against `UPLOAD__SPOOL_CAPACITY_BYTES`, but it is not published here, and a directory walk of the spool directory cannot measure it: the spooled part is an unlinked POSIX temporary file, so an in-flight part has no directory entry to count. All four fields are per-process, in-memory state: they reset to `slots`/`0`/`0`/`0` when the process restarts, and the record is a last-value snapshot, not an event stream. With the shipped single-process topology that is the whole deployment; if the service is scaled out, each replica reports its own slot use, because each replica enforces its own bound. `refusals` and `peak_in_use` are non-decreasing for the lifetime of the process.

The occupancy record is written on the event loop thread by the acquire/release step of the upload guard, so reading it never blocks and never performs I/O. A busy `in_use` with `slots` reached, `peak_in_use == slots` and a growing `refusals` is slot pressure: concurrent multipart uploads exceed the configured parser count. `capacity.refusal_count` moving at the same time instead points at the staging volume; the two are independent, and a request can be refused for either reason.

**Example** (a replica that holds the lease and has completed one tick):

```json
{
  "status": "healthy",
  "components": {
    "database": { "status": "connected", "type": "postgresql" },
    "static_files": { "status": "available" },
    "redis": { "status": "connected", "type": "redis" },
    "stale_processing_reconciler": {
      "status": "ok",
      "lease_state": "holder",
      "last_success_at": "2026-10-01T07:05:00+00:00",
      "last_swept_count": 0,
      "last_failed_count": 0,
      "sweep_count": 1,
      "unprotected_ticks": 0,
      "settled_count": 0,
      "terminal_count": 0,
      "busy_count": 0,
      "unsafe_count": 0,
      "locks_reclaimed_count": 0,
      "locks_busy_count": 0,
      "locks_unsafe_count": 0,
      "capacity": {
        "observed_free_bytes": 42949672960,
        "last_required_bytes": 1048576,
        "effective_reserve_bytes": 536870912,
        "refusal_count": 0,
        "staged_bytes": 1073741824,
        "budget_bytes": 53687091200,
        "budget_reserved_bytes": 402653184,
        "budget_refusal_count": 0,
        "budget_probe_failures": 0
      },
      "multipart_spool": {
        "slots": 2,
        "in_use": 0,
        "refusals": 0,
        "peak_in_use": 2
      }
    }
  }
}
```

**Reading this on one replica.** This component reports **this process's** state. With the shipped single-process topology that is the whole story. If the deployment is scaled out, a request may land on a replica reporting `not_holder`; that is the expected steady state, not a fault. To judge the reconciler across the deployment, read the holder-bound aggregate in [§2.2](#22-the-reconciler_heartbeat-aggregate) instead of this per-replica component.

**Before the lifespan runs** (for example in an ASGI test harness that never starts it) the component reports `not_started` with `lease_state: unknown` and `last_success_at: null` — never a guessed state. The `capacity` and `multipart_spool` records are still published there: both are request-path state, not reconciler state, so they are readable before the first tick.

#### 2.2 The `reconciler_heartbeat` Aggregate

The per-replica component above cannot answer "is the reconciler alive somewhere in the deployment?" when a request lands on a non-holder. The `reconciler_heartbeat` component answers that from a single Redis record that only the **current lease holder** writes.

**Key and ownership binding (no credential is published).** The heartbeat lives under its own short-TTL Redis key, beside a separate **holder-identity** key that carries a random, non-secret UUID for the replica that currently owns the lease. The holder id is never the lease token and cannot renew or release the lease. Both the holder key and the heartbeat key are written when the lease is won, renewed with the same TTL as the lease, and deleted when the lease is released. The heartbeat write is **owner-checked on the server**: a replica whose holder id is no longer the current owner writes nothing. A read is reported `live` only when the record's holder id equals the current owner, so an expired or previous holder's data can never look live.

**Fields:**

| Field | Meaning |
| ----- | ------- |
| `status` | `live`, `stale`, `unknown` or `unavailable` (see below) |
| `holder_id` | The non-secret identity of the replica that owns the lease (or of the last owner). Never the lease token |
| `written_at` | ISO-8601 UTC time the record was last written by the current holder |
| `age_seconds` | Seconds since `written_at`, or `null`. Grows while the holder is idle between ticks, so compare it with the sweep interval |
| `last_tick_at` | The holder's last **attempted** tick, including a partial one |
| `last_success_at` | The holder's last **fully successful** tick (every operation succeeded). A partial tick advances `last_tick_at` but leaves this untouched |
| `operations` | Per-operation outcome for the most recent attempt, keyed by operation name: `ok`, `count`, `failed_count`, `observed_at` and, on failure, a value-free `error_category` (the exception class name, never its text) |

`status` values:

| Value | Meaning |
| ----- | ------- |
| `live` | The record is bound to the replica that currently owns the lease |
| `stale` | A record exists but belongs to a previous holder (or is unreadable). Its timing fields are withheld: it is **not** a live signal |
| `unknown` | No record has been published yet (for example a fresh holder that has not ticked) |
| `unavailable` | Redis could not be reached to read the record. The per-replica `stale_processing_reconciler` component above is still published, so local diagnostics are retained rather than replaced |

A partial sweep is visible here as a fresh `last_tick_at` with `last_success_at` unchanged and one or more `operations[*].ok` set to `false`. It never looks like full success.

#### 2.3 Alerting on Reconciler Health

Alert on the **aggregate**, not on any single replica's `last_success_at`:

- **Stalled reconciler:** `reconciler_heartbeat.status == "live"` but `age_seconds` exceeds a threshold comfortably above the sweep interval (the interval defaults to 300s), or `last_success_at` is frozen while `last_tick_at` keeps advancing (the loop is running but an operation keeps failing). A frozen per-replica `last_success_at` on a `not_holder` replica is expected and is **not** an alert.
- **Ownership churn / no holder:** `status` flips to `stale` or `unknown` and stays there, which means the lease changed hands and the new holder is not publishing.
- **Redis outage:** `status == "unavailable"` alongside `redis.status == "disconnected"`.
- **Unprotected sweeping:** a rising `unprotected_ticks` on the per-replica component means a replica is sweeping without a lease (fail-open), which is worth a warning, not a page.

None of these change the overall `status` or the `200` code of `/health/detailed`.

#### 2.4 `/health` Is Deliberately Unchanged

`/health` still returns exactly `{"status": "healthy", "database": "connected"}` on success; its `503` failure body is the RFC 9457 Problem Details document above rather than the former two-key `unhealthy` object (CQ-107). It was **not** widened to include the reconciler, and the split is intentional.

`/health` is what the container healthcheck curls and what `nginx` gates on via `depends_on: app: condition: service_healthy`. If reconciler or lease state fed that endpoint, then during any Redis blip a scaled-out deployment would report unhealthy and the reverse proxy would refuse to start — turning a degraded background sweep into a total outage of the API. `/health` therefore keeps meaning one thing only: *the database is reachable*. Redis is deliberately **not** a key on `/health` either, even though every authenticated request depends on it (revocation reads fail closed, so a Redis outage is what makes `GET /api/v1/auth/me` answer `503`). Everything else belongs on `/health/detailed`, which returns `200` regardless and never withholds a component.

**An unauthenticated external monitor must poll `/health` or authenticate.** `/health/detailed` now requires an administrator (`D-15-G` / `SECB-4`): an unauthenticated caller receives `401` and a non-admin `403`. `/health` remains the only endpoint that is unconditionally anonymous.

**The gate is Redis-dependent — a known, accepted consequence (`SECB-4`).** The gate is `api/deps.py::require_admin_role` (not `require_dashboard_admin_access`, which requires a `dashboard_id` path parameter this endpoint has no way to supply). That dependency resolves the current user, which reads the revocation store from Redis: `require_admin_role` → `get_current_user_dependency` → `get_redis_client_dependency` → `RevocationStoreUnavailableError` → `503`. The gate therefore answers **`503` during a full Redis outage** — while `/health` keeps answering `200`. The chosen implementation accepts that 503 rather than authenticating without a Redis revocation read: weakening revocation to keep one probe usable is the larger risk, and `/health` already covers liveness.

**On the nginx layer.** The health `location` block forwards to the application and overrides only the `Host` header, so an application-level gate on `/health/detailed` **is** effective through nginx; there is no separate nginx access control to change. nginx's own comment near that block states which endpoint is anonymous (`/health`) and which is admin-gated (`/health/detailed`), and it no longer describes both as auth-free.

---

### 3. Root Endpoint

Returns basic API identification information.

| Attribute      | Value                          |
| -------------- | ------------------------------ |
| **Method**     | `GET`                          |
| **Path**       | `/`                            |
| **Auth level** | Public                         |

**Response** (`200 OK`):

```json
{
  "message": "BI Dashboard API",
  "status": "active",
  "version": "<the installed distribution's declared version>"
}
```

The `version` value is **not a literal**: it is resolved from the installed distribution's metadata (`pyproject.toml` declares `1.0.8`) and is overridable through `APP__VERSION`. See [Configuration](../06-backend/configuration.md) for the precedence chain. The same value is published as the schema document's `info.version`.

---

## Database Connectivity Check

Both `/health` and `/health/detailed` verify database connectivity by executing a lightweight `SELECT 1` query through the SQLAlchemy async session. This confirms:

1. The database server is reachable over the network
2. The connection pool can acquire a connection
3. The database is in a state that accepts queries

**Failure modes:**

| Condition               | HTTP Status | `/health/detailed` `database.status` |
| ----------------------- | ----------- | ------------------------------------ |
| Database unreachable    | 503         | `disconnected`        |
| Connection pool exhausted | 503       | `disconnected`        |
| Database does not exist | 503         | `disconnected`        |
| Normal operation        | 200         | `connected`           |

On `/health` a failure answers `503` with the RFC 9457 Problem Details body; on
`/health/detailed` the `database` component reports `disconnected`. In both
cases the exception is logged server-side at `ERROR` level and the raw driver
text is **not** included in the response.

---

## Monitoring Integration

These endpoints are designed for integration with:

- **Kubernetes:** Configure as `livenessProbe` and `readinessProbe` targets
- **Load balancers:** Use `/health` for health check pings to determine instance availability
- **Uptime monitors:** Poll `/health` at regular intervals; alert on non-200 responses
- **Admin dashboards:** Use `/health/detailed` for a component-level status overview. It requires an administrator (`D-15-G` / `SECB-4`); an anonymous uptime monitor must poll `/health` or authenticate (see [above](#24-health-is-deliberately-unchanged))
- **Reconciler alerting:** On `/health/detailed`, alert on `reconciler_heartbeat` aggregate age/holder state (see [§2.3](#23-alerting-on-reconciler-health)), never on a single replica's `last_success_at`

**Recommended polling interval:** 10–30 seconds for `/health`.

---

## Cross-References

- [System Overview](../00-overview/overview.md) — Technology stack and architecture summary
- [Data Flow](../00-overview/data-flow.md) — End-to-end data processing pipeline
- [API Capability Inventory](../99-reference/api-capability-inventory.md) — Complete endpoint listing with its authorization gates
- [Database Schema](../09-database/schema-core.md) — PostgreSQL table definitions and indexes
- [Deployment](../10-deployment/deployment.md) — Production deployment and container orchestration
- [Configuration](../06-backend/configuration.md) — Health check configuration and environment variables
