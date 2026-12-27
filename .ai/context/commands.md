# Project Commands

**Env:** Windows 11 · `uv` (Python) · PostgreSQL 18 in Docker · Vue/React frontend (npm)

> **`C:\py_dev\mkobi\.kilo\rules\commands.md` is the canonical command reference
> (SSOT). This file mirrors it; when the two disagree, the SSOT wins.** One-off raw
> Compose aliases (with explicit `-p mkobi` / `-p mkobi-test` project names) live in
> the SSOT and are deliberately not repeated here.

`.\Makefile.ps1 <target>` (PowerShell 7+) is the canonical entry point. Every
invocation drives Compose against an explicit project name (`-p mkobi` for dev,
`-p mkobi-test` for the test stack) — the script never mutates
`$env:COMPOSE_PROJECT_NAME`. There is no GNU `Makefile` and no `make` wrapper in
this repo.

The `.env` file and the files under `docker/` are resolved against the directory
that holds the script (`$PSScriptRoot`), not the current working directory, so the
script behaves the same from the repo root (`C:\py_dev\mkobi`) or a shell rooted
elsewhere. Run it from the repo root by convention.

---

## Quick start

**This environment is Windows 11** — use `.\Makefile.ps1` in PowerShell 7+.

| Task | Command |
|---|---|
| Dev up (app :8010 + Vite :5173) | `.\Makefile.ps1 up` |
| Stop dev stack | `.\Makefile.ps1 down` |
| Start test services (test-db :15434, test-redis :6381) | `.\Makefile.ps1 test-up` |
| Fast backend smoke checks without services or coverage | `.\Makefile.ps1 test-fast` |
| Full test suite | `.\Makefile.ps1 test` |
| Full suite with live coverage gate | `.\Makefile.ps1 test-all` |
| Fresh test schema (after migration changes) | `.\Makefile.ps1 test-fresh` |
| Stop test stack | `.\Makefile.ps1 test-down` |

`head` and `tail` commands are not working in PowerShell.

## Python (local, PowerShell)

| Task | Command |
|---|---|
| Lint | `uv run ruff check <path>` |
| Auto-fix (incl. import sorting, I001) | `uv run ruff check --fix <path>` |
| Typecheck | `uv run mypy <path>` |
| Add dep | `uv add <pkg>` / `uv add --dev <pkg>` |

> `ruff check --fix` handles import sorting (I001). `ruff format` only reformats
> (line wraps, quotes) and does **NOT** sort imports — `.\Makefile.ps1 format`
> runs `ruff check --fix src/ tests/`, not `ruff format`.

## Tests

Start with `.\Makefile.ps1 test-fast` after `.\Makefile.ps1 uv-sync`. It runs the
reviewed host-native Python smoke selection without coverage or services. Use
`test-select` for the tests that exercise the changed contract. Start the test stack
first when that selection requires PostgreSQL or Redis.

`.\Makefile.ps1 test` — the canonical gate — runs the suite through the `test-app`
service of the `mkobi-test` Compose project (`docker/docker-compose.test.yml`,
PostgreSQL on host port 15434).

A host-side `uv run pytest` is **not** excluded any more. Every pytest process
resolves its own test database name, `bidb_test_<run token>`, so a host run and a
container run — or two host runs — can no longer drop each other's database. Two
limits are left, and both are real:

- For service-backed tests, bring up the test stack (`.\Makefile.ps1 test-up`). `tests/conftest.py`
  points a host run at the `test-db` container's published port, `localhost:${TEST_DB_HOST_PORT:-15434}`.
- The image installs `libmagic1`; the Windows host does not have it. Any module whose
  import graph reaches `src/mkobi/services/file_processing.py` therefore fails to
  collect on the host with `ImportError: failed to find libmagic`. Modules that do
  not reach it run on the host, database-backed ones included.

`docs/06-backend/testing.md` is the SSOT for the per-run database.

**Canonical path:**

```powershell
.\Makefile.ps1 test                 # full suite, schema recreated by conftest
.\Makefile.ps1 test-all             # full suite with the 65% coverage floor
.\Makefile.ps1 test-select -k some_test -v   # forward args to pytest verbatim
.\Makefile.ps1 test-shell           # interactive bash inside the test image
```

The `test-select` target forwards every argument after the target name to
`pytest` unchanged.

**Advisory changed-path plan — `test-shadow`.** `.\Makefile.ps1 test-shadow`
turns the paths a branch changed into a small, reviewed selection and prints the
exact command for each one. It is advisory only: the default suite scope and the
complete gate (`test` / `test-all`) are unchanged and stay separate. Hosted
adoption and representative paired outcomes are not yet evidenced.

```powershell
.\Makefile.ps1 test-shadow --plan            # print the plan only
.\Makefile.ps1 test-shadow --base main --paths tests/test_validators.py --plan
.\Makefile.ps1 test-shadow --base origin/main --candidate HEAD
```

Flags: `--plan` (print only), `--base <ref>` (default `origin/main`, then
`main`), `--candidate <ref>` (default `HEAD`), `--paths <p1,p2>` (explicit
changed paths; the merge base is still computed). The plan records the
candidate, merge base, changed paths (a rename contributes both its old and new
path), the mapped selection, escalation reasons and the complete commands. Each
selection names its runner: `host` (`uv run --no-sync pytest`) or `container`
(the one-shot `test-select` uses), because a selection reaching
`services/file_processing.py` cannot run on the Windows host without
`libmagic`. An unresolved scope (unknown path, missing base, empty set,
cross-cutting change) prints `full-required`, exits `2` and runs nothing. A
scoped plan exits `0`; without `--plan` a failing selection stops the run and
the target exits with **that selection's** code, never `0`.

The plan is resolved from the repository that holds `Makefile.ps1`, not the
shell's current directory. `--plan` may inspect any ref and records the
candidate **commit** beside the checkout `HEAD`. Execution is bound to the
checkout: without `--plan`, a run whose `HEAD` is not the candidate commit, or
whose tree has staged, unstaged or untracked changes outside the ignore rules,
is refused with exit `3` and runs no test command. A `--paths` plan is labelled
`selection source: explicit` and stays advisory. The published host `Command`
applies the same `Env` and `Argv` the runner executes and is replayable verbatim
in PowerShell.

The runner's own contract test, `tests/test_makefile_test_shadow.py`, drives the
shipping `Makefile.ps1` under `pwsh` against scratch git repositories, so it runs
on the **host** (`uv run --no-sync pytest tests/test_makefile_test_shadow.py`)
and skips inside the container gate, which has no `pwsh`.

For complete candidate verification, record the revision and results for `test-all`,
`check` and the production frontend build. Keep any applicable platform or release
checks separate. Theiss task 059 retains its own verification record.

**How the schema is created.** `tests/conftest.py` recreates and migrates the test
database itself (session-scoped `setup_test_database` fixture), so there is no
separate migrate step on the test path. The database it recreates is **this run's own**
`bidb_test_<run token>` — the token is `MKOBI_TEST_RUN_ID` when set, otherwise
`uuid4().hex[:8]` — and the session-end teardown drops it again, so the run leaves no
database behind. Never pass the same `MKOBI_TEST_RUN_ID` to two concurrent runs: they
would share one database and the first to finish would drop it out from under the
second. `setup_test_database` is **not** autouse; only the modules and fixtures that
need a live database request it, so a pure-unit selection creates no database at all.
The `mkobi_app` role must pre-exist — it is created by
`docker/init-scripts/01-create-app-role.sh` on first `test-db` volume initialisation.
If pytest reports `role "mkobi_app" does not exist`, run `.\Makefile.ps1 test-reset`
once to rebuild the volume.

## Dev stack

```powershell
.\Makefile.ps1 up         # rm -sf migrate, then up -d --wait
.\Makefile.ps1 ps
.\Makefile.ps1 logs app
.\Makefile.ps1 shell      # throwaway bash in the app image
.\Makefile.ps1 restart
```

The dev services are `db`, `migrate`, `app`, `redis`, `rq-worker`, `frontend`;
`nginx` is production-only (`--profile production`) and is not part of the dev
stack. Migrations are **Alembic** (`.\Makefile.ps1 migrate`,
`migration-new`, `migration-status`) — this is not a Django project, so there is
no ORM migration command and no Django admin bootstrap. The admin user is
bootstrapped from `ADMIN_USERNAME` / `ADMIN_PASSWORD` at application startup.

> **Important:** Use `.env` for development. For production deployments, copy the
> tracked `docker/.env.production.example` to the git-ignored live
> docker/.env.production path and fill in real values there — never commit it.
> Both `.env` and the live production env file are gitignored. Use `Get-Content`
> to read `.env` files.

## Database and backup

| Task | Command |
|---|---|
| Apply migrations | `.\Makefile.ps1 migrate` |
| Autogenerate a revision | `.\Makefile.ps1 migration-new "message"` |
| Show current vs head | `.\Makefile.ps1 migration-status` |
| Interactive psql | `.\Makefile.ps1 psql` |
| One-shot SQL | `.\Makefile.ps1 psql-c "SELECT 1"` |
| Backup | `.\Makefile.ps1 backup` |
| Restore | `.\Makefile.ps1 restore .\backups\bidb-<stamp>.dump` |
| Prune old backups | `.\Makefile.ps1 prune-backups` |

Never redirect `pg_dump` stdout to a host file — PowerShell corrupts binary
output. `backup` writes the dump inside the container and copies it out itself.

## Quality gates

| Task | Command |
|---|---|
| Lint (ruff) | `.\Makefile.ps1 lint` |
| Auto-fix (ruff) | `.\Makefile.ps1 format` |
| Typecheck (mypy) | `.\Makefile.ps1 typecheck` |
| Frontend lint (eslint) | `.\Makefile.ps1 fe-lint` |
| Focused frontend tests without coverage | `.\Makefile.ps1 fe-test-fast [file-filter ...]` |
| Frontend tests (vitest) | `.\Makefile.ps1 fe-test` |
| Aggregate lint, typecheck, full frontend coverage and migration drift | `.\Makefile.ps1 check` |
| Verify the roadmap registry, task milestone references and Now block (host Python) | `.\Makefile.ps1 roadmap-check` |
| Detect model/schema migration drift (test stack) | `.\Makefile.ps1 migration-check` |
| Regenerate the API capability inventory | `.\Makefile.ps1 api-inventory` |
| Verify the committed inventory without writing | `.\Makefile.ps1 api-inventory -Check` |
| Production frontend build | `npm --prefix frontend run build` |
| Generate TypeScript API contracts from the backend | `npm --prefix frontend run generate` |
| Verify generated TypeScript API contracts without writing | `npm --prefix frontend run check` |
| Verify configuration and contract drift offline (no Docker) | `.\Makefile.ps1 config-check --offline` |
| Verify OpenAPI-to-TypeScript drift (pinned test-app + host Node) | `.\Makefile.ps1 config-check --contracts` |
| Resolve guarded-tier settings and the app factory (needs libmagic) | `.\Makefile.ps1 config-check --guarded` |
| Mandatory template package compliance gate (test stack) | `.\Makefile.ps1 template-compliance` |

The frontend commands are host-native and require `.\Makefile.ps1 fe-install` once.
`fe-test-fast` defaults to the shared enum tests and fails when no file matches the
supplied filters.

`roadmap-check` runs on host Python only (`.ai/tools/roadmap.py` `check`): no Docker
and no services. It verifies `.ai/roadmap.yaml`, task milestone references and the
generated Now block in `docs/ROADMAP.md`. It exits `0` when nothing FAILs (warnings
are printed and tolerated), `1` on a FAIL and `2` on a usage or environment error.

`migration-check` runs `alembic check` in the `test-migrate` service of the
`mkobi-test` stack, so it requires the test stack (`.\Makefile.ps1 test-up`) and
checks the test database, never the dev database. The check runs `env.py` online
and takes the same migration advisory lock as `upgrade` and `migration-status`;
a lock refusal prints "refusing to migrate", which is a lock verdict, not a drift
verdict. `.\Makefile.ps1 check` includes `migration-check` as one lane of its
aggregate; the aggregate does not name the target itself.

Browser evidence (rendered checks, not a gate) — see `docs/99-reference/browser-evidence-guide.md`.

`template-compliance` runs the bounded package compliance selection in the
`test-app` container (`--no-cov`): every release the trusted registry admits, the
shared resource/declaration contracts, the managed publication, query, options and
date-mode overlap paths, and the unbound-provisioning guards. The same command is
the `Template compliance` step of `ci-backend-tests` before
`Backend test suite (test-all)`. `--negative-control <class>` injects a deliberate
in-memory or temporary fault for `missing-resource`, `malformed-resource`,
`unsupported-capability`, `rejected-hook`, `forbidden-dependency` or
`unbound-provisioning`; a control run exits `1`, an invalid option prints the
allowed classes and exits `2` before any Docker preflight, and no arguments is the
gate (exit `0` when compliant). It builds and fetches no wheel and needs no network;
real isolated-wheel evidence remains blocked on the operator wheelhouse inputs
(`B2`, see [Testing](../../docs/06-backend/testing.md)).

`api-inventory` runs `.ai/tools/generate_api_inventory.py` inside the `test-app`
image and writes `.ai/context/api-inventory.json`; `-Check` compares the generated
document with the committed one instead of writing. The `check` aggregate does not
run it.

### API contract generation (two lanes)

The client contract is generated in two lanes. The backend OpenAPI document is
exported in the container; the TypeScript module is generated from it on the host.

1. **Export the OpenAPI document (container).** `.ai/tools/export_openapi.py` wraps
   `src/mkobi/api/openapi_document.py`, which renders the document with a stable key
   order and no timestamp. It must run in the pinned `test-app` image because the
   Windows host has no `libmagic` and cannot import `mkobi.main`:

   ```powershell
   docker compose -p mkobi-test -f docker/docker-compose.test.yml run --rm --no-deps `
     -v "$PWD/.ai/context:/app/.ai/context" test-app `
     python /app/.ai/tools/export_openapi.py
   ```

   Append `--check` to compare the committed `.ai/context/openapi.json` with the live
   app without writing, or pass `--output <path>` to write somewhere else.

2. **Generate the TypeScript module (host).** `./frontend/scripts/generate-api-types.mjs`
   reads the committed document and runs the lockfile-pinned `openapi-typescript`
   (types-only) to produce the single module
   `./frontend/src/shared/api/generated/api.ts`:

   ```powershell
   npm --prefix frontend run generate
   npm --prefix frontend run check
   ```

   `run check` regenerates into a temporary directory and diffs against the committed
   module without touching the tree; a stale artifact fails it. Both
   `.ai/context/openapi.json` and `./frontend/src/shared/api/generated/` are generated
   artifacts and must never be hand-edited. The generated path is excluded from eslint
   and coverage, but it is still typechecked by `npm --prefix frontend run build`.

### Configuration and contract checks (three lanes)

`.\Makefile.ps1 config-check` is a standalone drift check, not part of `check`.
All lanes share the `scan` exit contract: `0` clean, `1` drift, `2` unavailable
(never clean), `3` usage.

- `.\Makefile.ps1 config-check --offline` runs on the host with no Docker and no
  services. It calls task 229's catalog/ENV-reference `--check`, compares
  `.ai/context/openapi.json` and the committed `constraints.ts` projection, and
  enforces the managed-batch consumer projection plus the known hardcoded upload
  limits. It needs a full checkout and the worktree `.venv`.
- `.\Makefile.ps1 config-check --contracts` compares `.ai/context/openapi.json`
  with the live app in the pinned `test-app` image, then runs
  `npm --prefix frontend run check` for the generated modules. It requires the
  Docker engine, the `test-app` image and host Node 24 / npm 11 with the
  installed frontend dependencies.
- `.\Makefile.ps1 config-check --guarded` forwards to
  `.ai/tools/verify_deployment_config.py` with the `guarded` mode. It constructs
  the real `Settings` object and the application factory for production and
  staging in clean per-case subprocesses. A Python environment that can import
  the application (including `libmagic`) is required; without it the lane is `2`,
  never a pass.

The products live in `.ai/tools/config_check.py` and
`.ai/tools/verify_deployment_config.py`; the lane split, guard exceptions and
the 210/234 handoff are documented in `docs/06-backend/configuration.md`.

## Diagnostics and cleanup

| Task | Command |
|---|---|
| Resolved dev config | `.\Makefile.ps1 config` |
| Resolved test config | `.\Makefile.ps1 config-test` |
| Versions + service lists | `.\Makefile.ps1 doctor` |
| Remove containers/networks, keep volumes | `.\Makefile.ps1 clean` |
| Remove owned images and project-owned volumes (prompts) | `.\Makefile.ps1 fullclean` |
| Prepare pull-request delivery (fetch -> rebase onto fetched remote default branch -> check -> test -> evidence -> handoff; keeps the worktree, Product Owner pushes and opens the PR) | `.\Makefile.ps1 worktree-finish <default-branch>` |
| Close after the pull request merged (fetch -> merge-proof -> fullclean -> handoff) | `.\Makefile.ps1 worktree-close` |
| Finish a linked worktree into a local target (local-target path: rebase -> check -> test -> push -> evidence -> fullclean) | `.\Makefile.ps1 worktree-finish feat/react` |
| Resume-only cleanup after recorded success | `.\Makefile.ps1 fullclean --yes --worktree-only` |
| Explicit cancellation cleanup | `.\Makefile.ps1 fullclean --yes --worktree-only --allow-unmerged` |
| Read-only five-surface working-environment audit | `.\Makefile.ps1 docker-lifecycle audit [--json]` |
| Docker VM/host free-space budget report (VHDX reported separately) | `.\Makefile.ps1 docker-lifecycle disk-budget [--json]` |
| Whole-environment cleanup preflight / confirmed action | `.\Makefile.ps1 docker-lifecycle cleanup-environments --environment <key> --preflight` / `--yes` |
| One-time allowlisted legacy cleanup preflight / confirmed action | `.\Makefile.ps1 docker-lifecycle legacy-cleanup --preflight` / `--yes` |
| Materialise the declared BuildKit GC builder | `.\Makefile.ps1 docker-lifecycle buildkit-bootstrap` |

`config` and `config-test` print resolved secrets. Do not paste their output into
a shared channel. `clean` and `fullclean` are scoped to this checkout's
development, test and acceptance projects (`mkobi`, `mkobi-test` and
`mkobi-acceptance` in the primary checkout, with derived names elsewhere) and
never run a daemon-global prune. `clean` keeps every volume; `fullclean` uses
`docker compose down --rmi local --remove-orphans` with the declared profiles,
the explicit owned-tag fallback and scope-based project-volume disposition
(isolated checkout terminal cleanup removes all declared project-owned volumes —
PostgreSQL, Redis, app data, caches and staging — after project-label verification,
while primary/default scope keeps protected persistent volumes, foreign,
unlabelled and unclassified volumes are preserved, and unmanaged persistent data
is never targeted), never passes `-v` or `--rmi all`, and prompts before removing. The generic engine is
`.ai/tools/docker_resource_lifecycle.ps1` with MKOBI declarations in
`docker/resource-lifecycle.json`; `audit` is read-only/report-only across all five
surfaces and is consumed by the `audit-worktrees` skill, and whole-environment
cleanup is separate, explicit operator-authorised, preflight/confirmation
protected, verifies removal of environment-owned surfaces (branch, worktree,
session ownership evidence, Docker containers/networks/volumes/images and
temporary artifacts) and reports incomplete removal non-zero. The shared BuildKit
build cache is reported with `Disposition: native-gc-managed-retained`,
`Ownership: shared`, `Retained: true`, `Removed: false` and cleanup `Completeness`
`Scope: environment-owned-surfaces`; cleanup does not remove it.
`docker-lifecycle disk-budget` is the explicit free-space check; build, finish
and cleanup targets do not call it automatically. `worktree-finish` stages and
the resume/cancellation paths never re-run or bypass mandatory stages; on the
default-branch path cleanup runs only in `worktree-close` after the merge proof,
and agents never push, merge or delete a remote branch. The
lifecycle command rows in this mirror and the `.kilo` SSOT agree; pre-existing
differences elsewhere in the two files are untouched. See
`docs/11-guides/worktree-development.md`, `docs/11-guides/docker.md` and
`docs/11-guides/docker-capacity.md`.

---

## Database tips

- **Database (Development):** PostgreSQL at `localhost:15432` by default
  (`DEV_DB_HOST_PORT`), database `bidb`, user `mkobi_app`.
- **Database (Testing):** PostgreSQL at `localhost:15434` by default (`TEST_DB_HOST_PORT`), user `mkobi_app`.
  - The server provisions `bidb_test`, but every pytest run creates, migrates and then
    drops its own `bidb_test_<run token>` (`MKOBI_TEST_RUN_ID` when set, otherwise
    `uuid4().hex[:8]`). Two runs therefore cannot collide. Never pass the same
    `MKOBI_TEST_RUN_ID` to two concurrent runs — they would share one database and the
    first to finish would drop it out from under the second.
  - Default (app role) password: `test_app_password` (`mkobi_app` user)
  - Superuser password: `test_password` (`postgres` user)

---

## Important

- **BEFORE starting any task:** audit → research → plan → implement.
