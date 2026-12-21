---
id: logging
domain: backend
tags:
  - logging
  - json-logging
  - log-levels
  - structured-logging
  - python-logging
  - log-output
related:
  - backend-architecture
  - configuration
  - testing
---

# Logging

## Overview

The application uses Python's standard `logging` module with structured JSON output. All log messages and code comments are in **English only** — Russian or other languages are not permitted in logs or code.

**Implementation:** `src/mkobi/core/logging_config.py`

## Log Levels

| Level   | Usage                                           |
| ------- | ----------------------------------------------- |
| `INFO`  | Normal operations: uploads, processing, access events |
| `WARNING` | Recoverable issues: default credentials, stale files |
| `ERROR` | Failures: database connection errors, processing failures, rate limiter issues |

## Structured JSON Logging

By default, the application uses JSON formatting for machine-readable logs:

```json
{
  "timestamp": "2026-01-15 10:30:00",
  "level": "INFO",
  "service": "mkobi",
  "logger": "mkobi.db.starter",
  "message": "Admin user created: admin@example.com",
  "module": "starter",
  "function": "ensure_admin_user"
}
```

`ensure_admin_user` distinguishes the two outcomes of its `INSERT ... ON
CONFLICT DO NOTHING`. A row that was created logs `Admin user created: <email>`;
a row that the conflict clause matched logs `Admin user already existed:
<email> (id=<id>, role=<role>)`, naming the occupant's id and role and never a
credential:

```json
{
  "timestamp": "2026-01-15 10:30:01",
  "level": "INFO",
  "service": "mkobi",
  "logger": "mkobi.db.starter",
  "message": "Admin user already existed: admin@example.com (id=3f..., role=admin)",
  "module": "starter",
  "function": "ensure_admin_user"
}
```

If the address is occupied by a **non-admin** user, a different message is used — one that names
the collision rather than reporting an ordinary pre-existing admin — and the outcome is
environment-scoped: `WARNING` in development, and a `ValueError` that aborts startup in
production. `ON CONFLICT DO NOTHING` silently declines to promote anyone, so a production tier
whose configured admin address is held by a viewer would otherwise start up "successfully" with no
admin at all. The message shape matches the one above, and again no credential appears:

```json
{
  "timestamp": "2026-01-15 10:30:02",
  "level": "WARNING",
  "service": "mkobi",
  "logger": "mkobi.db.starter",
  "message": "Admin address is occupied by a non-admin user: admin@example.com (id=3f..., role=viewer)",
  "module": "starter",
  "function": "ensure_admin_user"
}
```

### JSON Formatter Fields

| Field       | Description                                      |
| ----------- | ------------------------------------------------ |
| `timestamp` | Formatted as `YYYY-MM-DD HH:MM:SS`               |
| `level`     | Log level name (INFO, WARNING, ERROR)            |
| `service`   | `"mkobi"` for the API and RQ worker, `"migrate"` for the deployed migration CLI |
| `deployed_revision` | Bounded deployment revision identity (`APP__REVISION`, for example the image tag or commit SHA) written on every JSON event by the deployed processes; the migration CLI omits it. It is constant context, never a per-request identifier. |
| `logger`    | Logger name, for example `mkobi.db.starter` or `alembic.runtime.migration` |
| `message`   | The log message                                  |
| `module`    | Python module name                               |
| `function`  | Function name where the log was emitted          |
| `exception` | Exception traceback (present only on errors)     |

Extra fields can be added via the `extra` parameter:
```python
logger.info("Upload complete", extra={"file_size": 1024, "dashboard_id": "..."})
```

## Logger Hierarchy

Loggers follow the `mkobi.*` namespace hierarchy:

| Logger              | Scope                           |
| ------------------- | ------------------------------- |
| `mkobi`             | Root application logger         |
| `mkobi.api`         | API route handlers              |
| `mkobi.data`        | Data processing (Polars)        |
| `mkobi.db`          | Database operations             |
| `mkobi.services`    | Business logic services         |
| `mkobi.core`        | Security, permissions, config   |
| `mkobi.workers`     | Background task processing      |
| `uvicorn`           | ASGI server                     |
| `uvicorn.error`     | ASGI server errors              |
| `uvicorn.access`    | HTTP access logs                |

## Usage Pattern

Every module creates its own logger at the top of the file:

```python
import logging

logger = logging.getLogger(__name__)
```

**The `print()` function is forbidden.** Always use the module-level logger.

### Getting a Logger

For modules outside the `mkobi.*` namespace, use the `get_logger()` helper which ensures the correct prefix:

```python
from mkobi.core.logging_config import get_logger

logger = get_logger(__name__)
```

## What Is Logged

The following events are logged:

| Event Type        | Level   | Example                                      |
| ----------------- | ------- | -------------------------------------------- |
| File upload       | INFO    | "File uploaded: sales_data.csv (5.2 MB)"     |
| Processing start  | INFO    | "Processing started for dashboard abc-123"   |
| Processing result | INFO    | "Processing completed: 1500 rows aggregated" |
| Processing failure| ERROR   | "Processing failed: invalid CSV format"      |
| Access events     | INFO    | "User admin@example.com accessed dashboard"  |
| Auth events       | INFO    | "Login successful: user@example.com"         |
| Auth failures     | WARNING | "Failed login attempt: unknown@example.com"  |
| Rate limit        | WARNING | "Rate limit exceeded for IP 192.168.1.1"    |
| Startup           | INFO    | "Database initialization completed"          |
| Shutdown          | INFO    | "Database engines disposed"                  |
| Config loading    | INFO    | "Configuration loaded: env=development"      |

## Managed Batch Stage Events

The managed upload path publishes one structured record per stage boundary on the
existing sink. There is **no new sink, table, middleware or header**, and the
records reuse the ordinary `extra` mechanism documented above:

```json
{
  "timestamp": "2026-12-10 18:29:02",
  "level": "INFO",
  "service": "mkobi",
  "logger": "mkobi.db.repositories.ingestion_batch_repo",
  "message": "managed_batch_stage",
  "module": "ingestion_batch_repo",
  "function": "_stage_event",
  "stage": "member_prepared",
  "batch_id": "0b0f5a5e-...",
  "generation": 1,
  "attempt": 1,
  "execution_token": "6f1c0f6e-...",
  "ordinal": 0,
  "source_rows": 1,
  "eligible_rows": 1,
  "aggregate_rows": 8,
  "expanded_bytes": 596,
  "intermediate_bytes": 82389,
  "duration_ms": 293.886
}
```

The message is always the literal `managed_batch_stage`; the `stage` field is the
event name, so filtering the stream is one predicate. `extra` values are
JSON-native (instants become strings, identifiers become UUID text) and `None`
fields are omitted, so a record stays bounded whatever the batch size. The
same seam also observes `duration_ms` into the bounded
`mkobi_batch_stage_duration_seconds{stage}` histogram when the event carries
it; events without a duration observe nothing and the emitted record fields are
unchanged.

| `stage` | Emitted by | Fields beside the correlation keys |
| --- | --- | --- |
| `member_uploaded` | `IngestionBatchService.upload_member`, after the member write commits | `member_id`, `ordinal`, `compressed_bytes`, `duration_ms` |
| `queued` | `accept_admission`, `confirm_load`, `revoke_and_redeliver` | — |
| `claimed` | `claim_execution` | `execution_token`, `queued_wait_ms` |
| `member_prepared` | `record_prepared_member` | `execution_token`, `ordinal`, `source_rows`, `eligible_rows`, `aggregate_rows`, `expanded_bytes`, `intermediate_bytes`, `duration_ms` |
| `preparation_completed` | the worker's per-member progress callback, after the last member commits | `execution_token`, `prepared_members`, totals, `duration_ms` |
| `confirmation_required` | `await_confirmation` | `execution_token`, `revision`, `overlap_level`, `incoming`, `matching`, `identical` |
| `confirmed` | `confirm_load` | `revision`, `overlap_level`, `incoming`, `matching`, `identical` |
| `finalizing_started` | the worker, immediately after the best-effort finalization marker | `execution_token`, `prepared_members` |
| `publication_committed` | the worker, after the one atomic publication commit | `execution_token`, `revision`, row counts, `overlap_ms`, `store_ms`, `options_ms` |
| `settled` | every terminal writer (`fail`, `cancel`, `expire`, deadline settlement, redelivery refusal) | `execution_token`, `status`, `error_code`, `duration_ms` |

### Correlation

There is **no request id in the API tier** — no middleware mints one and no header
carries one — so nothing here invents one. The batch identity that already exists is
the correlation key:

* `batch_id` + `generation` identify one logical run (a Load confirmation or a
  reconciler redelivery advances `generation`).
* `attempt` is the claim counter of that run, and `execution_token` identifies the
  exact execution that owns the transitions. Both are present on every
  execution-scoped record; `member_uploaded` and `queued` precede the first claim and
  carry `attempt: 0` with no token.

To read one batch's ordered evidence, filter the stream and sort by timestamp:

```bash
docker compose logs app rq-worker \
  | jq -c 'select(.message == "managed_batch_stage")' \
  | jq -c 'select(.batch_id == "<batch-id>" and .generation == 1)' \
  | sort
```

Adding `.attempt == 2` (or `.execution_token == "<token>"`) narrows the same output to
one execution of a retried batch; a retry reads as the settled attempt followed by
`queued` under the new generation and a fresh `claimed`. `confirmed` closes the paused
generation and carries that generation's number; the `queued` immediately after it
opens the new one. An operator therefore
retrieves stage starts, completions, durations, outcomes and reasons in order without
knowing any identifier the batch row does not already publish.

### Transition versus commit

The seam records divide into two classes, and the distinction is what an operator
reads when an attempt rolls back:

* **Transition markers** — `queued`, `claimed`, `member_prepared` and
  `confirmation_required` (with `confirmed` its binding counterpart) are logged at
  the repository seam, after the fenced compare-and-set matched and before the
  caller commits. They name a transition this process won.
* **Commit markers** — `member_uploaded`, `preparation_completed` and
  `publication_committed` are logged only after their own commit has landed, so
  they name a durable outcome.

A rollback therefore leaves a transition with no commit marker — a start with no
outcome. That is by design, not a lost record: it is exactly how an operator tells
a rolled-back attempt from a committed one.

### Volume and cost

An execution attempt emits **at most `2 + member count` structural records**
(`queued`, `claimed` and one `member_prepared` per member) plus the bounded
boundary/terminal evidence (`preparation_completed`, `finalizing_started` *or*
`confirmation_required`, `publication_committed` *or* `settled`) — so 13 + up to 3,
i.e. at most 16 records for an 11-file attempt. The admission lane is bounded
separately by **one `member_uploaded` per accepted member** (at most 11 for the
same batch), because it runs before any attempt exists; the attempt totals above
exclude it. An 11-file batch therefore produces roughly `11 + 16` records, and each
retry adds one more bounded attempt set. It never logs per row, **never from the
status path** (a client may
poll hundreds of times per run) and **never on heartbeat lease renewal**. Durations
come from `time.perf_counter()` at the seam, or from the instants the same statement
already wrote; none is reconstructed from a second database read, and no record adds
a statement or a read (pinned in
`tests/dashboard_packages/test_batch_stage_events.py`).

## Log Output

The API process and the RQ worker write their events to **stdout**. The deployed
migration CLI writes them to **stderr** (see [Migrator Logging](#migrator-logging)),
so an offline `alembic upgrade --sql` run keeps stdout consumable as rendered SQL.

An optional rotating file handler can be configured for the API process, the
RQ worker and the queue-metrics exporter:

- **Max file size:** `LOGGING__FILE_MAX_BYTES` (`logging.file_max_bytes`),
  default `10 485 760` (10 MiB), minimum 1 MiB
- **Backup count:** `LOGGING__FILE_BACKUP_COUNT` (`logging.file_backup_count`),
  default `5`, range 1..50
- **Encoding:** UTF-8

The two rotation values are passed as keyword arguments to `build_logging_config` and
`setup_logging` by **all three** process call sites — `app.py`,
`rq_worker_wrapper.py` and `queue_exporter.py` — so a configured value reaches the
live handler in every process that configures logging, not only the API. Compose
projects both keys to `app`, `rq-worker` and `queue-metrics` with the defaults above,
so a `.env` value reaches the container and a change requires recreating the service
(`restart: service`). The derived family ceiling is
`file_max_bytes * (file_backup_count + 1)` = **62 914 560 B (60 MiB)** at the
defaults. That figure is *reserved* as `L` in the aggregate storage budget and is
never measured into the artefact counter, so a rotation mid-admission cannot change a
storage decision.

`L` is defined for **one writer per path**. A deployment that enables
`LOGGING__LOG_FILE` on two processes writing the same file exceeds the family ceiling
by up to one family and interleaves rotations; the single-writer rule is therefore a
deployment precondition, not a supported shape.

File output is enabled by setting the `log_file` configuration property
(`LOGGING__LOG_FILE`). That *path* key is **not projected into `app` or
`rq-worker` by either compose file** (unlike the two rotation keys above): the dev
override blanks it (`LOGGING__LOG_FILE: ""`), and the base file only comments on it.
A value in `.env` is therefore used for interpolation only and does not reach the
container; the supported way to enable a file log is an explicit compose `environment:`
entry (or `docker compose run -e LOGGING__LOG_FILE=...`). With the per-process default
removed the file ceiling is **zero** by default — one process owns the file only when a
deployment supplies the path explicitly. The deployed migration CLI never installs a
file handler: `setup_migrator_logging` passes `log_file=None`, so its events stay on
stderr even when a deployment supplies `LOGGING__LOG_FILE` for the app and worker.

Container stdout is the other sink. The base compose file declares
`logging: {driver: local, max-size: 10m, max-file: 3}` on `db`, `migrate`, `app`,
`redis`, `rq-worker`, `queue-metrics` and `nginx`, and the dev override adds it to
`frontend`, so each service's daemon-owned log store is bounded at 30 MiB. It is a
hardcoded deployment constant (the daemon default is host-owned and unbounded with
the stock `json-file` driver), not a new ENV key.

## Credential Path Redaction

Every handler built by `setup_logging` carries `CredentialPathRedactionFilter`. The
filter rewrites the temporary-password handle segment of the credential-shaped
route family - `/temp-passwords/<handle>` - to the fixed marker `[redacted]`,
keeping the client address, method, path prefix, query string, HTTP version and
status code around it intact. It is applied before formatting, so the JSON and
the standard formats and the console and rotating-file handlers all observe the
same redacted text, and `uvicorn.access` (attached to the console handler) is
covered too. The filter is retained as **defence in depth**: the
credential-bearing `GET /api/v1/admin/temp-passwords/{retrieval_token}` operation
was retired (task 287) and the handle now travels only in a POST body, so the rule
has no producing route - which is why it must not be deleted on the grounds that
it never fires.

Credential delivery adds no log content of its own: the temporary password is
never logged, and no record carries the retrieval handle - not the whole value
and not a prefix of it. Service and route paths log only the affected user or
administrator identifier and an outcome token. On the store side, a publication
or claim fault logs the exception **type only**, so a driver message cannot carry
handle or credential material into a record.

The rule is scoped to the route family, not to a value shape: it does not treat
every UUID or number in a path as a secret, and it redacts a request for the
retired path exactly like one for a served handle, so the record for a `404` is
redacted too. The pure rewrite is `redact_credential_paths()`;
`build_logging_config()` exposes the installed mapping without mutating process
state. Edge-proxy log redaction is not part of this module - the nginx template
carries its own `map $uri $loggable_uri`; see
[Deployment](../10-deployment/deployment.md).

## Code Comments

**All code comments must be in English.** This applies to:

- Python code (backend)
- TypeScript/JavaScript code (frontend)
- Docstrings (Google style recommended)
- Inline comments

This requirement exists to ensure consistency across the codebase and to prevent mixed-language code that is difficult to maintain.

## RQ Worker Logging

The RQ worker (`src/mkobi/rq_worker_wrapper.py`) installs the application's logging
configuration at startup, before any validation or connection check:

```python
config = get_config()
setup_logging(
    log_level=config.log_level,
    log_file=config.log_file,
    json_logging=config.logging.json_logging,
    file_max_bytes=config.logging.file_max_bytes,
    file_backup_count=config.logging.file_backup_count,
)
```

This ensures the worker's startup retry and failure paths log through the configured
handler (JSON or plain) rather than Python's bare `lastResort` handler. RQ's own
`setup_loghandlers` short-circuits on the resulting root handler, so no idempotence
guard is needed. `LOGGING__LEVEL` and `LOGGING__JSON_LOGGING` therefore govern the
worker identically to the application tier.

`setup_logging` has **three** process call sites — `app.py`,
`rq_worker_wrapper.py` and `queue_exporter.py` — and each passes the two rotation
values, so the API process, the worker and the metrics exporter resolve log format
and rotation from the same `Settings` fields.

## Migrator Logging

The deployed `migrate` service routes its existing INFO/error output through the
same structured configuration. `alembic/env.py` opts in through an explicit
marker, because the `LOGGING__*` values alone cannot distinguish the migrate CLI
from an in-process migration run inside the app or worker:

- `docker/docker-compose.yml` sets `MKOBI_MIGRATE_STRUCTURED_LOGGING: "true"` on
  the `migrate` service only. Without the marker, `alembic/env.py` keeps the
  `alembic.ini` logging it has always used, so a host `alembic` command is
  unchanged.
- With the marker, `setup_migrator_logging()` installs the application's
  handlers. It reads **only** `LOGGING__LEVEL` and `LOGGING__JSON_LOGGING`
  directly from the environment: constructing `Settings` would create the upload
  directory and validate settings the migration run does not own.
- Events are written to **stderr** as JSON records tagged `"service": "migrate"`,
  each carrying `timestamp`, `logger`, `level` and `message`. Alembic's own
  (`alembic.runtime.migration`) and `alembic/env.py`'s events become exactly one
  record each, in place of the previous plain-text lines.
- No file handler is installed, matching the app and worker defaults. The SQL of
  `alembic upgrade head --sql` stays on **stdout**, so an offline run remains
  pipeable and is not mixed with log records.

`DatabaseStarter` runs `alembic upgrade` in-process (`alembic.command`) inside
the app and worker, which are already configured and never set the marker, so a
programmatic migration never reconfigures logging.

## Cross-References

- [Backend Architecture](architecture.md) — System architecture and layer responsibilities
- [Configuration](configuration.md) — Logging configuration settings
- [Testing](testing.md) — Testing strategy and coverage areas
- [Deployment](../10-deployment/deployment.md) — Log output in Docker and production
