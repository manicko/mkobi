# Worktree development environment (Windows)

Worktrunk is the mkobi worktree workflow on Windows. OpenCode 2 can use the
Worktrunk plugin to create and remove worktrees. `Makefile.ps1` owns provisioning,
checks and cleanup for the primary checkout and linked Git worktrees.

## One-time Windows setup

1. Install Worktrunk if `git-wt --version` is unavailable. This workflow was
   developed with Worktrunk `0.83.0` and the CLI bundled with OpenCode Desktop
   `2.4.3`. The `git-wt` executable avoids the Windows Terminal alias.

   ```powershell
   winget install --id max-sixty.worktrunk --exact --version 0.83.0
   git-wt --version
   ```

   The [0.83.0 release](https://github.com/max-sixty/worktrunk/releases/tag/v0.83.0)
   also provides a Windows ZIP and checksum if the version is unavailable in
   the local Winget source.

2. In `%APPDATA%\worktrunk\config.toml`, add the repo-specific path below.
   Preserve existing settings and add the key to the existing table if present.
   `git-wt config show` reports the project identifier and config path. Use the
   identifier it reports if your primary remote differs.

   ```toml
   [projects."github.com/manicko/mkobi"]
   worktree-path = "{{ repo_path }}/.worktrees/{{ branch | sanitize }}"
   ```

3. Install the official plugin into mkobi's `.opencode` directory. Run this in
   the primary checkout that contains `.config/wt.toml`.

   ```powershell
   $previousOpenCodeConfig = $env:OPENCODE_CONFIG_DIR
   try {
       $env:OPENCODE_CONFIG_DIR = (Resolve-Path -LiteralPath .opencode).Path
       git-wt config plugins opencode install
   }
   finally {
       if ($null -eq $previousOpenCodeConfig) {
           Remove-Item Env:OPENCODE_CONFIG_DIR -ErrorAction SilentlyContinue
       }
       else {
           $env:OPENCODE_CONFIG_DIR = $previousOpenCodeConfig
       }
   }
   git-wt config approvals add
   git-wt config state default-branch set feat/react
   ```

   The last command sets the default for Worktrunk in this repository. It
   lets OpenCode create new worktrees from `feat/react` when the request has
   no explicit starting branch. The GitHub default branch remains `main`.

4. Restart OpenCode after installation and open the primary checkout. The
   starting commit must contain the project hooks and Makefile. If the project
   already has a native startup command that calls `init`, remove that duplicate
   when switching to the Worktrunk hook. Create a disposable worktree first,
   verify its path with `git worktree list`, and check its readiness with
   `Makefile.ps1 stack-info --json`.

The repository hooks in `.config/wt.toml` call `init` on creation, `check` before
a Worktrunk merge and `fullclean --yes --worktree-only` before removal. Worktrunk
asks for approval again after a hook command changes.

## Routine workflow

Create worktrees in OpenCode or with
`git-wt switch --create <branch> --base feat/react --no-cd`.
The foreground `pre-start` hook completes `init` before creation returns. Run
`git-wt hook pre-start` from a worktree to retry provisioning after a failure.

Review `git status --short` and commit the changes you intend to merge. From
that worktree, use `git-wt merge feat/react` while `feat/react` is the mkobi
integration branch. Pass the intended target explicitly to make the destination
evident before merging.
The `pre-merge` hook runs the existing Makefile checks. A failing check stops
the merge. Use `git-wt remove --foreground <branch>` for standalone removal so
the cleanup hook completes before the worktree disappears.

With the project-local plugin absent, OpenCode uses its native Git worktree
strategy. Run `init` at the start and `fullclean --yes --worktree-only` before
removal when using that workflow. Use the Worktrunk CLI for a merge that must
run the Worktrunk hook. Direct Desktop merge behavior is covered by task 247.

References: [Worktrunk installation](https://github.com/max-sixty/worktrunk#install),
[configuration](https://worktrunk.dev/config/),
[OpenCode plugin](https://worktrunk.dev/claude-code/#opencode) and
[merge options](https://worktrunk.dev/merge/).

## Why the Makefile detects the checkout

Managers create worktrees in different locations (often `.worktrees/` inside the
repository or a sibling directory). Every worktree must get its own Compose
project, volumes, images and host ports; otherwise `down`, `clean` or `up` in one
worktree can stop or replace another worktree's stack.

`Makefile.ps1` resolves its own directory (`$PSScriptRoot`) and never trusts the
caller's working directory. It classifies the checkout without needing Docker:

| Shape | Detection | Projects |
| --- | --- | --- |
| Normal Git checkout | `.git` is a directory, no ancestor checkout | `mkobi`, `mkobi-test` |
| Linked worktree | `.git` is a file (`gitdir:` pointer) | `mkobi-<slug>-<hash8>`, `mkobi-test-<slug>-<hash8>` |
| Nested disposable clone | an ancestor directory has `.git` | isolated names |
| Copy outside Git | no `.git` marker | isolated names |
| Explicit suffix | `MKOBI_STACK_NAMESPACE` | isolated names plus normalized suffix |

`<hash8>` is derived from the canonical checkout path, so the same worktree gets
the same names on every run. Only a real Git checkout may use the protected
`mkobi` / `mkobi-test` names.

## Commands

Run from the worktree root or with an absolute script path:

```powershell
.\Makefile.ps1 init              # provision .env, install locked deps, verify ports
.\Makefile.ps1 stack-info        # human-readable identity and readiness
.\Makefile.ps1 stack-info --json # one-line machine record for manager hooks
.\Makefile.ps1 up
.\Makefile.ps1 test
.\Makefile.ps1 check
.\Makefile.ps1 down
.\Makefile.ps1 test-down
.\Makefile.ps1 fullclean --yes --worktree-only
```

`init` never starts Docker. It is safe to re-run:

- an existing `.env` is never rewritten; only absent required keys are appended;
- dependency installs are skipped when the lockfile stamp is unchanged;
- each checkout serializes environment writes and dependency installs;
- a failed run exits `1` and never reports ready.

Use `init --env-only` when only the environment file is needed. `--skip-deps`
and `--skip-ports` skip one part each.

## Environment file

`init` creates the ignored `<worktree>/.env` from the tracked `.env.example`:

- the five required development passwords and keys are generated with a cryptographic RNG;
- `ADMIN_USERNAME` defaults to `admin@mkobi.local`;
- an isolated checkout writes its derived `APP_HOST_PORT`,
  `DEV_DB_HOST_PORT` and `FRONTEND_HOST_PORT`;
- existing values (including inherited values copied from main) are preserved.

Validation prints key names only, never values. `CHANGE_ME*` values are a
warning in the development tier; missing or empty values are a hard failure.
Isolated development targets use credentials from the worktree's `.env` and
ignore inherited values for the required keys. The isolated `config` target
shows the Compose model with variable references intact.
Compose reads `.env` for development. The isolated test stack explicitly reads
the tracked `.env.example` to keep developer values out of the test stack. The
Makefile passes all six derived host ports to Compose in its environment.

## Ports and image tags

Main keeps the documented defaults: app `8010`, dev DB `15432`, frontend `5173`,
test DB `15434`, test Redis `6381`, test app `8001`, and `IMAGE_TAG` defaulting to
`local`.

An isolated checkout selects a six-port block in `20000–34999` (app, dev DB,
frontend, test DB, test Redis, test app). Two paths can select the same block.
`MKOBI_STACK_PORT_BASE` overrides the base for a contended range. Before `init`
(full mode) or a stack start, the Makefile probes each port. A port is acceptable
only when it is free or already published by this checkout's Compose project; a
sibling listener is never stopped. Isolated builds are tagged
`local-<dev-project>`, so a rebuild cannot retag a sibling's images.

## Ownership and cleanup

`down`, `clean`, `fullclean`, `test-down` and `test-reset` first inspect existing
containers for the project. Every container must carry
`com.docker.compose.project.working_dir` equal to this checkout root or its
`docker/` compose directory (Compose records the first compose file's directory
by default). A mismatch refuses the operation and prints both paths. This protects the live `mkobi`
stack when a disposable clone runs the main-path regression.

Before deleting a worktree, call `fullclean --yes --worktree-only` once and
require exit `0`. The flag rejects the primary checkout before querying Docker.
It checks both project owners before taking either stack down and removes their
containers, networks and volumes. Isolated cleanup reads `.env.example` so it
also works after a failed initialization or an invalid `.env`.

## Tracked configuration and local-only paths

Tracked inputs the Makefile reads:

| Path | Purpose |
| --- | --- |
| `Makefile.ps1` | Target definitions, identity and provisioning |
| `.env.example` | Development template copied into `.env` |
| `docker/docker-compose.yml`, `docker/docker-compose.override.yml`, `docker/docker-compose.test.yml` | Stack definitions; ports are host-overridable |
| `docker/init-scripts/` | Read-only Postgres initialization |
| `uv.lock`, `pyproject.toml`, `frontend/package-lock.json` | Locked dependency inputs |
| `frontend/package.json` | Host Node scripts, including the production build |

Local-only (ignored) state:

| Path | Purpose |
| --- | --- |
| `.env` | Generated/edited local development values |
| `.venv/`, `frontend/node_modules/` | Host dependency trees |
| `.ai/tmp/` | Dependency stamps and scratch evidence |
| `backups/`, `data/tmp_uploads/` | Mutable local data |

The test container mounts `src/`, `tests/`, `docker/`, `docs/`, `alembic/`,
`Makefile.ps1`, `AGENTS.md` and `.ai/` from the current worktree, so each
worktree tests its own files. `.ai/` is mounted read-only. No secret path is
mounted into a container beyond the environment file Compose already reads.

## Manager and integration lookup paths

- **OpenCode Desktop**: owns `.worktrees` placement and branch lifecycle. The
  Makefile does not read Desktop configuration; run it with the absolute path of
  the worktree's `Makefile.ps1`.
- **Worktrunk**: runs the project hooks for `init`, `check` and
  `fullclean --yes --worktree-only` at the appropriate lifecycle points.
- **Both**: use `stack-info --json` as the identity/readiness record. Do not set
  `COMPOSE_PROJECT_NAME`, `COMPOSE_FILE`, `-p`, ports or `IMAGE_TAG` in a hook.
- `MKOBI_STACK_NAMESPACE` and `MKOBI_STACK_PORT_BASE` are the only tooling
  environment inputs. Application settings remain in `.env` and the normal
  settings layer.

## Current limitations

- The bundled OpenCode CLI and Worktrunk passed the two-stack Docker probe.
  Direct Desktop UI behavior, the full development-stack matrix and THEISS
  are tracked in [task 247](../../.ai/tasks/todo/247-validate-worktree-development-environment.yaml).
- Main keeps its historical project names by design. A second primary clone that
  is not nested inside the live checkout must set `MKOBI_STACK_NAMESPACE` or be
  placed under the live checkout to avoid identity collision; the ownership
  pre-flight refuses to operate on a stack created from another path.
