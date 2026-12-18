---
id: run-guide
domain: reference
tags:
  - setup
  - configuration
  - deployment
  - database
  - migrations
  - testing
  - troubleshooting
related:
  - swagger-guide
  - system-overview
  - deployment
  - configuration
  - backend-architecture
---

# Application Run Guide

## Prerequisites

- PostgreSQL installed and running
- Python 3.12+
- uv (package manager)

## Configuration Sources

Every effective default is owned by the typed settings definitions in
`src/mkobi/config.py` (and, for the advertised version, by the installed
distribution's metadata). Deployment-varying values come from environment
variables, or from Docker secret files for the five secret-bearing names. The
resolved source priority is: environment variables, Docker secret files, the
`.env` file, the packaged YAML document, constructor arguments, then the code
defaults (`Settings.settings_customise_sources`).

The packaged `src/mkobi/settings/app.yaml` is **comment-only**: it declares no
values and exists only to carry deployment-independent overrides. Adding
`auto_migrate: true` or a `database:` block there has no effect today. Use the
`<GROUP>__<FIELD>` environment names instead (`AUTO_MIGRATE`, `DATABASE__*`,
`JWT__*`, `UPLOAD__*`, `REDIS__*`, and so on).

- [Configuration](../06-backend/configuration.md) — source priority, secrets and
  production guards.
- [Configuration Reference](configuration-reference.md) — every setting, its
  owner, type, range and Compose projection.

## Creating the Database

```bash
# Via psql
set "PGPASSWORD=1234" & psql -h localhost -p 5432 -U postgres -c "CREATE DATABASE bidb;"
```

**Note:** Use Alembic migrations for schema setup:
```bash
uv run alembic upgrade head
```

## Running the Application

### Quick Start (Development)

```bash
uv run uvicorn src.mkobi.main:app --reload
```

The application will be available at: http://127.0.0.1:8010

### Logs on Successful Startup

```
INFO:     Will watch for changes in these directories: ['C:\\py_dev\\mkobi']
INFO:     Uvicorn running on http://127.0.0.1:8010 (Press CTRL+C to quit)
INFO:     Started reloader process [21368] using StatReload
Configuring CORS with allowed origins: [...]
Starting database initialization for ENV=development
Database exists and is accessible
Database initialization completed
```

## Accessing the Application

After starting, the React SPA will be available at:
- **Root/Login**: http://localhost:8010/
- **Dashboards list**: http://localhost:8010/dashboards
- **Specific dashboard**: http://localhost:8010/dashboard/{dashboard_id}
- **Admin panel**: http://localhost:8010/admin
- **Profile**: http://localhost:8010/profile

> In development, the React dev server runs separately on http://localhost:5173 and proxies API requests to FastAPI over the Docker network at container port 8000. The Docker dev app is published on host port **8010** (`${APP_HOST_PORT:-8010}`). See [Deployment](../10-deployment/deployment.md) for details.

> **Development Login:** Sign in with the `ADMIN_USERNAME` / `ADMIN_PASSWORD` values of the checkout's `.env`; the admin identity is the account's email address, so `ADMIN_USERNAME` must be a valid email. A checkout provisioned by `Makefile.ps1 init` uses `admin@example.com` with a generated password — the password is never the email address. See [Worktree Development → Environment file](../11-guides/worktree-development.md#environment-file). Weak passwords are allowed in development mode only; production rejects known weak and placeholder values.

## Health Checks

### API Endpoints

```bash
# Health check
curl http://localhost:8010/health

# API Documentation
# Swagger UI: http://localhost:8010/docs
# ReDoc: http://localhost:8010/redoc
```

### Testing

`.\Makefile.ps1` is the authority for every gate command. The suite runs inside
the `mkobi-test` Compose project and is not a host command; the `lint` and
`typecheck` targets run in the dev `app` container. The commands below are the
gates the project actually executes, and each was run to confirm it behaves as
documented.

```bash
# Full suite with the coverage floor (configuration is the only authority)
.\Makefile.ps1 test

# Same full suite, same coverage authority and floor
.\Makefile.ps1 test-all

# Forward arguments to pytest verbatim (run `.\Makefile.ps1 test-up` first)
.\Makefile.ps1 test-select tests/test_dashboards_api.py -v

# Mandatory template package compliance gate (test stack; same command as CI)
.\Makefile.ps1 template-compliance

# Code style check (Invoke-Lint: ruff check, then ruff format --check)
.\Makefile.ps1 lint

# Auto-fix and format (Invoke-Format: ruff check --fix, then ruff format)
.\Makefile.ps1 format

# Type checking (Invoke-Typecheck: mypy src/ alembic/env.py)
.\Makefile.ps1 typecheck

# Aggregate gate (Invoke-Check): lint + typecheck + fe-lint + fe-test + fe-build + migration-check;
# accumulates (does NOT stop at the first failure) and exits non-zero if any gate failed.
# Requires the test stack — migration-check runs against mkobi-test; start it with `test-up`.
.\Makefile.ps1 check
```

The bare-host spellings these targets wrap are:

- lint → `uv run ruff check src/ tests/ alembic/env.py alembic/versions/` then
  `uv run ruff format --check src/ tests/ alembic/env.py alembic/versions/`
- format → `uv run ruff check --fix src/ tests/ alembic/env.py alembic/versions/` then
  `uv run ruff format src/ tests/ alembic/env.py alembic/versions/`
- typecheck → `uv run mypy src/ alembic/env.py`

Both scopes matter and neither may be narrowed. The lint gate (`Invoke-Lint`) is a
**check-only** pass over `src/ tests/ alembic/env.py alembic/versions/`: `ruff check`
now includes `I001`, so an unsorted import fails, and `ruff format --check` fails an
unformatted file. Auto-fix is reserved for `Invoke-Format`, which runs `ruff check
--fix` (import sorting included) and then `ruff format` over the identical path set, so
`alembic/versions/` is **in** both gates. `E501` remains an explicit formatter policy:
long string literals and comments are ignored by lint because the formatter cannot
reflow them. `Black` and `isort` are not configured.

The mypy scope is unchanged: it type-checks `src/` and `alembic/env.py` only, and
`exclude = ["alembic/"]` in `pyproject.toml` leaves `alembic/versions/` and the rest of
`alembic/` **untype-checked by mypy**, so the Ruff gates are the only static checks that
reach that directory.

#### Coverage floor

The floor is **live on both `test` and `test-all`**. Each target passes
`--cov=src/mkobi --cov-report=term-missing` at its own call site; the threshold is the
single `[tool.coverage.report] fail_under = 65`, and `[tool.coverage.run] source =
["src/mkobi"]` declares what is measured. There is **no** `--cov-fail-under` in
`[tool.pytest.ini_options] addopts`, so the plugin reads configuration instead of the
CLI option and no duplicate authority exists. `test-fresh` delegates to `test` and
inherits the same covered run.

`test-fast` is deliberately `--no-cov`. `test-select` forwards its arguments verbatim
and collects no coverage unless the caller supplies `--cov`; a selected coverage report
is opt-in and must disable the floor, because a partial population cannot reach 65
percent:

```bash
.\Makefile.ps1 test-select tests/test_time_utils.py --cov=src/mkobi --cov-report=term-missing --cov-fail-under=0
```

The explicit `0` makes that invocation a report rather than a gate. A focused `--cov`
run without it is expected to fail the floor.

#### mypy scope note

mypy is scoped to `src/` and `alembic/env.py` (the `typecheck` target above); `tests/`
is never type-checked. The stale `[[tool.mypy.overrides]] module = ["tests.*"]` entry
was removed because `warn_unused_configs = true` printed `note: unused section(s)` for
it. The `mkobi.db.models.*` and `mkobi.interfaces.*` overrides have also been removed,
so the normal gate now type-checks those packages like the rest of `src/`. The only
remaining override is `mkobi.*` (`ignore_missing_imports = false`), which keys real
modules under `src/` and therefore does not print an unused-section notice.

## Troubleshooting

### PostgreSQL Connection Error

**Solution**: Check that PostgreSQL is running:
```bash
pg_isready -h localhost -p 5432
```

### Error: "database 'bidb' does not exist"

**Solution**: Create the database (see "Creating the Database" section).

### Migration Error

**Solution**: Set `AUTO_MIGRATE=true` for the process that starts the application,
or run migrations manually:
```bash
uv run alembic upgrade head
```

## Configuration Structure

Configuration is resolved by pydantic-settings from the sources listed under
[Configuration Sources](#configuration-sources). The typed definitions in
`src/mkobi/config.py` own every default; the packaged YAML document is the
lowest-priority file source and currently declares no values. For sensitive data
(passwords), use environment variables or Docker secrets, which override every
file source.

## Additional Commands

### Database Migrations (Manual)

```bash
# Apply migrations
uv run alembic upgrade head

# Create new migration
uv run alembic revision --autogenerate -m "description"

# Rollback migration
# The single-step rollback stays valid. A rollback that crosses revision
# 000000000001 is refused while any graphs.type = 'scatter' row exists
# (IncompatibleDowngradeRefused; PostgreSQL cannot remove the enum label in
# place), so delete or retype those graphs first if a deeper reset is intended.
uv run alembic downgrade -1

# Detect schema drift (recommended path: hermetic test DB, not the dev DB)
.\Makefile.ps1 migration-check

# The equivalent bare-host invocation is NOT equivalent: with no sqlalchemy.url
# in alembic.ini it resolves to the dev database (bidb), and it can create
# alembic_version and then falsely pass against an unmigrated database.
# uv run alembic check
```

### Recreating Test Database

Set for the test process:
```bash
DATABASE__TEST_DBNAME=bidb_test
RECREATE_TEST_DB=true
```

`RECREATE_TEST_DB` is the sole startup reset request. It is honoured only when
the configured environment is `test` and the target name matches
`bidb_test(_<token>)?`; outside that tier, or for any other name, the reset is
refused before a statement reaches the database. The test URL itself is derived
from `database.user`, `database.password`, `database.host`, `database.port` and
`database.test_dbname`, so there is no `test_database_url` field to set.

Then run:
```bash
uv run python -m mkobi.db.starter --recreate-test-db
```
