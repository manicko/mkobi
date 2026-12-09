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

## Log Output

The API process and the RQ worker write their events to **stdout**. The deployed
migration CLI writes them to **stderr** (see [Migrator Logging](#migrator-logging)),
so an offline `alembic upgrade --sql` run keeps stdout consumable as rendered SQL.

An optional rotating file handler can be configured for the API process and the
RQ worker:

- **Max file size:** 10 MB per file
- **Backup count:** 5 rotated files
- **Encoding:** UTF-8

File output is enabled by setting the `log_file` configuration property
(`LOGGING__LOG_FILE`). It is **not set by any compose service by default**: the
docker services previously set it for `app` and `rq-worker`, which made four
processes (app, rq-worker, migrate and the dev worker) each open one
`RotatingFileHandler` against the same file. The rotation ceiling was therefore
`4 writers x 6 files x 10 MB ~= 240 MB`, not the `~150 MB` a single writer would
give. With the per-process default removed the ceiling is **zero** by default —
one process owns the file only when an operator sets the key explicitly in
`.env`. The setting itself is unchanged; it is simply no longer set for everyone.
The deployed migration CLI never installs a file handler: `setup_migrator_logging`
passes `log_file=None`, so its events stay on stderr even when `.env` sets
`LOGGING__LOG_FILE` for the app and worker.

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
)
```

This ensures the worker's startup retry and failure paths log through the configured
handler (JSON or plain) rather than Python's bare `lastResort` handler. RQ's own
`setup_loghandlers` short-circuits on the resulting root handler, so no idempotence
guard is needed. `LOGGING__LEVEL` and `LOGGING__JSON_LOGGING` therefore govern the
worker identically to the application tier.

The same `setup_logging` function is the application's sole call site
(`app.py`), so both the API process and the worker resolve log format from the
same `Settings` fields.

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
