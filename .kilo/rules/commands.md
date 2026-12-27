# Subagents
Max allowed parallel subagents = 2
Only 1 implementor agent is allowed at a time.
Do not launch agents in background.
If stop or break prefer resume old session not launching new agent.

# Project Commands

**Env:** Windows 11 · `uv` (Python) · PostgreSQL 18 in Docker · Vue/React frontend (npm)

`.\Makefile.ps1 <target>` (PowerShell 7+) is the canonical entry point. Every
invocation runs `docker compose` against an explicit project name (`-p mkobi` for
dev, `-p mkobi-test` for the test stack) — the script never mutates
`$env:COMPOSE_PROJECT_NAME`. There is no GNU `Makefile` and no `make` wrapper in
this repo.

The compose file paths and `--env-file` are resolved against the directory that
holds the script (`$PSScriptRoot`), not the current working directory, so the
script behaves the same from the repo root or a shell rooted elsewhere. Run it
from the repo root by convention (`.\Makefile.ps1 <target>`); `$BackupDir` and
`frontend` npm targets still use paths relative to the working directory.

## Quick start

**This environment is Windows 11** — use `.\Makefile.ps1` in PowerShell 7+.

| Task | Command |
|---|---|
| Dev up (app :8010 + Vite :5173) | `.\Makefile.ps1 up` |
| Stop dev stack | `.\Makefile.ps1 down` |
| Start test services (test-db :15434, test-redis :6381) | `.\Makefile.ps1 test-up` |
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

`.\Makefile.ps1 test` — the canonical gate — runs the suite through the `test-app`
service of the `mkobi-test` Compose project (`docker/docker-compose.test.yml`,
PostgreSQL on host port 15434).

A host-side `uv run pytest` is **not** excluded any more. Every pytest process
resolves its own test database name, `bidb_test_<run token>`, so a host run and a
container run — or two host runs — can no longer drop each other's database. Two
limits are left, and both are real:

- The test stack must be up (`.\Makefile.ps1 test-up`), because `tests/conftest.py`
  points a host run at the `test-db` container's published port, `localhost:${TEST_DB_HOST_PORT:-15434}`.
- The image installs `libmagic1`; the Windows host does not have it. Any module whose
  import graph reaches `src/mkobi/services/file_processing.py` therefore fails to
  collect on the host with `ImportError: failed to find libmagic`. Modules that do
  not reach it run on the host, database-backed ones included.

`docs/06-backend/testing.md` is the SSOT for the per-run database.

**Canonical path:**

```powershell
.\Makefile.ps1 test                 # full suite, schema recreated by conftest
.\Makefile.ps1 test-select -k some_test -v   # forward args to pytest verbatim
.\Makefile.ps1 test-shell           # interactive bash inside the test image
```

The `test-select` target forwards every argument after the target name to
`pytest` unchanged.

`test-shadow` is an **advisory** changed-path plan: merge base → changed paths
(both rename sides) → reviewed selection → per-selection runner → commands. It
never changes the default scope or the complete gate. Flags: `--plan`,
`--base <ref>`, `--candidate <ref>`, `--paths <p1,p2>`. An unresolved scope
prints `full-required`, exits `2`, runs nothing. Selections reaching
`services/file_processing.py` route to the container (`test-select`'s one-shot).
Hosted adoption is not yet evidenced.

The plan is resolved from the repository that holds `Makefile.ps1`, never from
the shell's current directory, so it behaves the same when launched from
elsewhere. `--plan` may inspect any ref; it records the candidate **commit** and
the checkout `HEAD` side by side. Execution is bound to that checkout: without
`--plan`, a run whose `HEAD` is not the candidate commit, or whose tree has
staged, unstaged or untracked changes outside the ignore rules, is refused with
exit `3` and **runs no test command**. A `--paths` plan is labelled
`selection source: explicit` and stays advisory. The published host `Command`
applies the same `Env` and `Argv` the runner executes and is replayable verbatim
in PowerShell (`${env:COVERAGE_FILE}='…'; uv run …`).

**Raw alias (one-off overrides only):**

```powershell
$dc = 'docker compose -p mkobi-test -f docker/docker-compose.test.yml'
```

No `--env-file` is needed: the test compose is hermetic (all credentials are
hard-coded literals). Pass `--project-directory` **never** — it resolves the
services' `build.context: ..` to the repo's parent directory.

| Task | Command | When |
|---|---|---|
| Start test services | `$dc up -d --wait test-db test-redis` | Once per session |
| Full suite | `$dc run --rm --no-deps test-app pytest` | Default |
| Stop | `$dc down` | Done (preserves named volumes) |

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
output. `backup` writes the dump inside the container and copies it out with
`docker compose cp`.

## Quality gates

| Task | Command |
|---|---|
| Lint (ruff) | `.\Makefile.ps1 lint` |
| Auto-fix (ruff) | `.\Makefile.ps1 format` |
| Typecheck (mypy) | `.\Makefile.ps1 typecheck` |
| Frontend lint (eslint) | `.\Makefile.ps1 fe-lint` |
| Frontend tests (vitest) | `.\Makefile.ps1 fe-test` |
| All of the above | `.\Makefile.ps1 check` |
| Roadmap registry, task milestone references and Now-block check (host Python) | `.\Makefile.ps1 roadmap-check` |
| Migration drift check (test stack) | `.\Makefile.ps1 migration-check` |
| Mandatory template package compliance gate (test stack) | `.\Makefile.ps1 template-compliance` |

`template-compliance` runs the fixed bounded package compliance selection in the
`test-app` container with `--no-cov`. The same command is the `Template compliance`
step of the `ci-backend-tests` CI job, before `Backend test suite (test-all)`.
`--negative-control <class>` injects a deliberate in-memory/temporary fault for
`missing-resource`, `malformed-resource`, `unsupported-capability`,
`rejected-hook`, `forbidden-dependency` or `unbound-provisioning`; a control run
exits `1`, an invalid option prints the allowed classes and exits `2` before any
Docker preflight, and no arguments is the gate (exit `0` when compliant). It builds
and fetches no wheel and needs no network; real isolated-wheel evidence remains
blocked on the operator wheelhouse inputs (`B2`, see [Testing](../../docs/06-backend/testing.md)).

`fe-lint` and `fe-test` are host-native and require `.\Makefile.ps1 fe-install`
to have been run once.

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

This file is the command-reference SSOT; `.ai/context/commands.md` mirrors it and
the lifecycle command rows are aligned between the two. Pre-existing differences
elsewhere in the mirror are untouched.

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
and agents never push, merge or delete a remote branch. See
`docs/11-guides/worktree-development.md`, `docs/11-guides/docker.md` and
`docs/11-guides/docker-capacity.md`.
