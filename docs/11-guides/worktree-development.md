---
id: worktree-development
domain: guides
tags:
  - worktree
  - opencode
  - worktrunk
  - docker
related:
  - docker-guide
  - run-guide
---

# Worktree development environment (Windows)

| Responsibility | Owner |
| --- | --- |
| Worktree creation, registration, list refresh and removal | Native OpenCode. Project configuration selects `.worktrees` and disables the `worktrunk` strategy plugin. |
| Session location and terminal state | OpenCode. Move the session at a turn boundary and close terminals using the source directory before removal. |
| Branch attachment and local environment | Native OpenCode. Desktop runs `git worktree add --detach <dir> <ref>`, so the checkout starts detached. The project startup command (`commands.start`) then runs `Makefile.ps1 worktree-init` in that worktree; it attaches a branch only when the checkout is detached, then provisions local `.env` and locked dependencies. |
| Review, commit, pre-merge checks and integration | Git and Worktrunk CLI. `worktree-finish` runs the explicit stages `rebase` (`git-wt step rebase -- <target>`, no hooks, target unchanged) → `check` → full Python `test` on the rebased tip → `push` (`git-wt step push -- <target>`, fast-forward) → `evidence` → `fullclean`. It creates no merge commit or squash (the source branch's individual commits are preserved) and keeps the worktree. There are no `pre-start` or `pre-remove` hooks. A manual `git-wt merge --no-commit --no-squash --no-remove -- <target>` still runs the single `pre-merge` hook (`Makefile.ps1 check`). Use an explicit target and keep the worktree. |
| Runtime cleanup | Operator, explicitly before removal; native Desktop removal runs no Makefile cleanup and no repository guard. Cleanup is env-independent: `clean` removes containers and networks for the dev, test and acceptance projects and keeps every volume (including the external acceptance staging volume); `fullclean --yes --worktree-only` checks ownership and integration, passes `-v`, and removes project volumes plus the label-guarded external acceptance staging volume; `worktree-purge` deletes the branch after removal. |

## OpenCode setup and routine workflow

1. In the primary mkobi checkout, keep the project-level `-worktrunk` entry in
   `.opencode/opencode.jsonc`. The global plugin can serve other repositories.
   `git-wt.exe` remains available for mkobi Git operations.
2. The project's startup command owns provisioning, and it lives in the OpenCode
   project record rather than a tracked file. `.opencode/opencode.jsonc` has no
   `commands` key. Native OpenCode runs the project's `commands.start` when it
   creates a workspace or worktree; for mkobi it is the single line below. It
   runs synchronously and fails closed, so an invalid start command returns
   HTTP 400 and creates no session, and a failed worktree is never presented as
   ready.

   ```powershell
   pwsh -NoProfile -NonInteractive -File ./Makefile.ps1 worktree-init
   ```

3. Create a worktree in Desktop and explicitly select the intended starting
   ref. Desktop runs `git worktree add --detach`, so the new checkout starts
   DETACHED at that commit and has no branch until `worktree-init` attaches one.
   The selected commit must contain the Makefile target. After `worktree-init`,
   check the resulting path, branch and environment with
   `Makefile.ps1 stack-info --json`. Rerun `worktree-init` from the existing
   worktree after a recoverable failure.
4. Commit the intended changes. Invoke `/finish feat/react` for the current
   integration branch, or supply another explicit local target. The equivalent
   shell command is `Makefile.ps1 worktree-finish feat/react`. The command
   requires a linked worktree, an attached source branch, a clean tree, and an
   existing local target that differs from the source. It resolves Worktrunk
   from `$env:WORKTRUNK_BIN` or `git-wt` on PATH; both `wt` and `git-wt` v0.83.0
   are currently on PATH. The stages are explicit and each prints a named
   `worktree-finish stage=<stage> result=<result> exit=<code>` line:

   - `rebase`: `git-wt step rebase -- <target>` rebases the source onto the
     target with no hooks and leaves the target unmoved. A conflict leaves the
     rebase open for the operator.
   - `check`: `Makefile.ps1 check` runs on the rebased tip as a child process
     from the source worktree (top-level preflight applies). An isolated check
     provisions its test Redis secrets and migrates its test database before
     checking schema drift.
   - `test`: the full Python suite (`Makefile.ps1 test`) runs on the rebased
     tip. Together `check` + `test` take ~30+ minutes; a cut-off run is not a
     pass.
   - `push`: re-verifies HEAD is still the rebased tip (the gate must not
     commit), then `git-wt step push -- <target>` fast-forwards the target
     without hooks and verifies the target tip equals the rebased tip.
   - `evidence`: records `refs/mkobi/integrated/<key>` and the JSON record for
     the verified tips.
   - `fullclean`: `fullclean --yes --worktree-only` cleans this worktree's
     Docker stacks.

   Exit codes map to the stage: `0` success, `1` precondition refusal, `10`
   rebase failed/conflict (source left in rebase; target unchanged; no gate,
   evidence or fullclean), `11` `check` failed on the rebased tip (source left
   rebased; target unchanged; no evidence/fullclean; stacks may remain), `12`
   `test` failed on the rebased tip (same), `13` push refused/failed (target
   moved, HEAD changed, or push error; target untouched), `14` evidence failed
   after the push (rerun recovers through the already-ancestor path), `15`
   `fullclean` failed after integration and evidence (retry
   `fullclean --yes --worktree-only` once, then stop). The retry-once rule
   applies only to exit `15`.

   When the source tip is already an ancestor of the target, nothing is being
   integrated: the command prints that explicit statement, skips the rebase,
   `check`, `test` and `push`, and proceeds to evidence + `fullclean` with the
   unchanged target. A hook-approval refusal belongs to a manual `git-wt merge`
   (which runs the `pre-merge` hook) and must never be bypassed with
   `--no-hooks`; `worktree-finish` uses `step rebase`/`step push` and invokes no
   hooks.

   **The target must not move onto an unverified integrated result.** The gate
   is `check` **and** the full Python `test` suite, and both run on the rebased
   tip *before* the target fast-forwards; a red result keeps the target where
   it was. Observed instance: the target was moved to the integrated tip before
   its check set completed, and the check set then found 14 inherited failures
   and 5 roadmap prefix collisions. "No new regressions" and "the gate passed"
   are different claims, and only the second licenses a move. `D-17-1` in the
   decision register records this ruling.

   `/finish` wraps
   steps 4 and 5 and asks the user to confirm the destination and the removal
   before anything is deleted.
5. Move the session to the target checkout and close terminals using the source
   path. Wait for the session move to take effect before removing the worktree
   through OpenCode without force. Confirm both facts: `git worktree list` no
   longer shows the worktree, and `git branch --list 'worktree/<slug>-<hash8>'`
   still shows the branch. If the branch is unexpectedly gone, restore it with
   `git branch <name> $(git rev-parse refs/mkobi/integrated/<key>)`, because the
   evidence ref keeps the tip reachable. After removal, run
   `Makefile.ps1 worktree-purge <source-branch>`; purge resolves the primary
   checkout itself, so any checkout of this repository works. It deletes the
   branch only when the recorded integration evidence still matches the exact
   tip, and a refusal leaves the branch available. If the source branch name was
   lost, recover it with `git branch --list 'worktree/*'`.

`/finish` deliberately uses a second turn or a separate Desktop action for
removal. Native removal is an explicit operation that runs no `Makefile.ps1`
cleanup and no repository guard. Either complete `worktree-finish`, which
records integration evidence and runs `fullclean` after integration, or, for an
abandoned worktree, review the Git state and run
`fullclean --yes --worktree-only --allow-unmerged` before removing it through
Desktop. The root `.env` is private to that checkout. Share individual ignored
fixture files only with a reviewed allowlist.

The operator drives the lifecycle; provisioning itself is automatic. Desktop
create (detached) triggers the project startup command (`worktree-init`) -> work
-> `worktree-finish` (`rebase` -> `check` + full `test` on the rebased tip ->
fast-forward target -> evidence -> `fullclean`) or `fullclean --yes
--worktree-only` -> remove via Desktop -> `worktree-purge <source-branch>`.

See the [OpenCode plugin controls](https://opencode.ai/docs/plugins/#control),
[worktree and session tools](https://opencode.ai/docs/tools/) and
[Worktrunk merge options](https://worktrunk.dev/merge/).

### Startup command provisioning

The startup command belongs to the OpenCode project record, keyed by the
project's canonical path, so it is not reproduced from Git. Read the current
projects and the mkobi project id first (the record whose `canonical` is the
primary checkout):

```powershell
opencode api get /api/project
```

Apply the command to that project id. Keep it repo-relative, because it runs
with the new worktree as the working directory:

```powershell
opencode api patch /api/project/<project-id> -d '{ "commands": { "start": "pwsh -NoProfile -NonInteractive -File ./Makefile.ps1 worktree-init" } }'
```

Re-verify with the same `GET`. A fresh project id, or re-registering the
canonical path, drops the setting, so re-apply and re-verify after either
change. This is the only provisioning entry point; do not add a second one.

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
.\Makefile.ps1 test-acceptance tests/test_container_legacy_upload_residence.py
.\Makefile.ps1 test-acceptance --scenario edge-tls
.\Makefile.ps1 check
.\Makefile.ps1 down
.\Makefile.ps1 test-down
.\Makefile.ps1 worktree-finish feat/react
.\Makefile.ps1 fullclean --yes --worktree-only
.\Makefile.ps1 worktree-purge <source-branch>   # after removal; works from any checkout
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
- `ADMIN_USERNAME` defaults to `admin@example.com` — a valid email address, because
  the administrator signs in with it through the login email predicate;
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

The production acceptance lane (`test-acceptance`) adds a third, independent
identity derived from the same checkout path:

| Resource | Value | Why it cannot collide |
| --- | --- | --- |
| Compose project | `mkobi-acceptance-<suffix>` | distinct from `mkobi-<suffix>` and `mkobi-test-<suffix>` |
| Image tag | `acceptance-<dev-project>` | distinct from `local-<dev-project>`, so an acceptance build cannot overwrite a development image |
| Edge subnet | `172.31.<seed % 250>.0/24` | derived from the path seed, outside the production default `172.30.0.0/24` |
| nginx address | `172.31.<seed % 250>.10` | the address `FORWARDED_ALLOW_IPS` carries |
| nginx host ports | Docker-assigned loopback ports | no seventh slot is taken from the six-wide block |

The six-wide block is fully consumed and six-aligned, so the next two integers
already belong to a neighbouring checkout; the acceptance edge therefore
publishes `127.0.0.1::80` and `127.0.0.1::443` and the lane reads the assigned
ports back with `docker compose port`. `Assert-PortAllocation` keeps its six
entries unchanged. `ACCEPTANCE_EDGE_SUBNET` and `NGINX_EDGE_IP` override the
derived subnet and address; a preflight refuses to start when the derived block
overlaps an existing Docker network.

## Ownership and cleanup

`down`, `clean`, `fullclean`, `test-down` and `test-reset` first inspect existing
containers for the project. Every container must carry
`com.docker.compose.project.working_dir` equal to this checkout root or its
`docker/` compose directory (Compose records the first compose file's directory
by default). A mismatch refuses the operation and prints both paths. This protects the live `mkobi`
stack when a disposable clone runs the main-path regression. Measured limitation
(Compose v5.6.1): networks and volumes carry no `working_dir` label, so ownership
attributes a collision through containers only; resource-only collisions are not
detected universally. The acceptance staging volume adds its own
`com.mkobi.acceptance.worktree=<project>` label check before removal.

`test-acceptance` carries the same ownership pre-flight for the acceptance
project before it creates anything, and `clean` / `fullclean` now carry the same
acceptance ownership protection: all three checkout-owned projects (`dev`,
`test` and `acceptance`) are checked before any mutation, and Docker being
unavailable refuses instead of reporting success. The acceptance lane also tears
its own project down (containers, networks and volumes) when the run finishes,
after a green run and after a failed one alike, and it never touches the
development stack, the test stack, a sibling worktree or the live production
checkout.

Cleanup across the three projects is env-independent:

- Rendering uses explicit tracked inputs: dev and test cleanup name the tracked
  `.env.example` in every checkout, and acceptance teardown supplies derived
  non-secret staging coordinates plus fixed dummy credentials for the exact
  `${VAR:?}` names in the two acceptance compose files through a temporary env
  file outside `docker/secrets/` (deleted in `finally`) and a cleared Compose
  environment. No cleanup path reads, creates, validates or modifies
  `docker/secrets/acceptance.env`. A corrupt or partial `.env` / `acceptance.env`
  cannot block cleanup and is left unchanged. `down` uses the same
  env-independent dev cleanup model.
- Model selection uses the explicit project and compose files. Acceptance
  teardown passes both `--profile production` and `--profile acceptance`
  (production alone excludes `acceptance-runner`).
- A read-only, label-based resource probe runs per project (`ps -a`, `network
  ls`, `volume ls` by `com.docker.compose.project`, plus the acceptance staging
  volume by exact derived name). A non-zero Docker exit or error is
  `probe-failed`, never "absent". A project with no resources is skipped and
  reported `nothing to remove`; a failed probe fails that project.
- Volume policy: `clean` never passes `-v` and never removes the external
  acceptance staging volume; `fullclean` passes `-v --remove-orphans` for each
  present project and additionally removes the staging volume through the
  label-guarded helper when it exists. If the derived staging volume exists but
  its label is absent/different or inspection fails, it is preserved and the
  acceptance project is reported failed (non-zero) with a refusal naming the
  volume and label. A foreign volume is never removed.
- The aggregate attempts `dev`, `test` and `acceptance` independently (no early
  return), prints one named result line per project (`dev: removed`,
  `test: failed (exit 1)`, `acceptance: nothing to remove`), and exits `0` only
  when all three succeeded, `1` naming the failed project(s) otherwise.
- If `.env.example` is missing while a dev (or test) teardown is actually
  needed, that project fails (non-zero) rather than reporting success.

Before deleting a worktree, call `fullclean --yes --worktree-only` once and
require exit `0` (the guard passed with `--check`, or the teardown succeeded).
Exit `1` means it refused (uncommitted changes, unmerged worktree, primary
checkout, `--worktree-only` outside a linked worktree, failed ownership, or a
failed project); exit `2` is misuse (`--check` without `--worktree-only`, or an
unknown argument). The guard runs before any Docker query, so a refusal appears
without touching Docker, and it rejects the primary checkout before that query.
It checks all three project owners before taking any stack down. `clean` removes
containers and networks and keeps every volume (including the external staging
volume); `fullclean` removes project volumes as well and removes the external
acceptance staging volume under its label guard. `--check` behavior and its
output are unchanged.

The same command also refuses a clean but unmerged or dirty linked worktree
before any Docker query. It proceeds only when the source tip is an ancestor of
`feat/react` or matches recorded integration evidence; `--allow-unmerged` is the
explicit override for intentionally abandoning a worktree. `worktree-finish`
records that evidence automatically.

## Removing a worktree safely

OpenCode Desktop removal runs `git worktree remove` and adds `--force` only
after a second confirmation about file changes. It never deletes the branch: the
removal API carries only `{projectID, directory, force}`, and the bundled
opencode-cli 2.4.6 contains no `branch -d`/`-D`, `update-ref -d` or equivalent.
Three separate removals during the task 286 acceptance kept their branches. The
confirmation dialog reads `Delete "<name>"?`, `This permanently deletes the
worktree and its branch.` and `Unmerged changes will be lost.`, with a single
`Cancel` / `Delete worktree` choice and no force option. The first body sentence
is false, and the second reflects a dirty working tree, not unmerged commits.
Native removal remains unguarded with respect to integration; the Makefile
workflow is the safe path because it proves integration before teardown and
records the proof outside the worktree.

Pre-removal, choose one path:

- `Makefile.ps1 worktree-finish <target>` rebases the committed work onto the
  target, runs `check` and the full Python `test` suite on the rebased tip,
  fast-forwards the target only on a green result, records evidence and then
  runs the scoped `fullclean`. Stage exit codes are `10`–`15` as documented in
  step 4; the already-ancestor path skips the gate and exits `0` after evidence
  and `fullclean`.
- `Makefile.ps1 fullclean --yes --worktree-only` refuses a dirty or unmerged
  worktree. It proceeds only with recorded evidence, ancestry of `feat/react`,
  or the explicit `--allow-unmerged` override.

Post-removal, `Makefile.ps1 worktree-purge <branch>` runs after the directory is
gone; it resolves the primary checkout itself, so any checkout of the repository
works. It refuses protected branches, branches still checked out in any worktree,
and any branch whose tip changed since integration was recorded. It prefers
`git branch -d`. It prints a `Justification:` line and falls back to
`git branch -D` in two cases: ancestry into the recorded target is proven but
`git branch -d` refuses because it checks the primary checkout's HEAD/upstream;
or ancestry fails after a squash or rebase while the content proof holds. That
content proof is exact: the tree id of the recorded `source_tip`
(`git rev-parse <source_tip>^{tree}`) must appear in the history of the recorded
`target_after` (`git log --format=%T <target_after>`). A squash or rebase that
keeps the source content therefore purges; a target rewritten without that
content is refused and the branch is preserved, because recorded target movement
alone says nothing about what the rewritten target holds. The evidence ref keeps
the tip recoverable, and task 259 replaced this heuristic with the tree-based
proof above. A branch that is already gone is a successful no-op, so the command
is retryable.

Integration evidence lives in two places, both outside the worktree:

| Artifact | Location |
| --- | --- |
| Durable Git ref | `refs/mkobi/integrated/<sanitized-branch>` |
| JSON record | `<primary-checkout>/.ai/tmp/worktree-integration/<sanitized-branch>.json` |

`<sanitized-branch>` replaces `/` with `-`. The JSON record carries `branch`,
`source_tip`, `target`, `target_before`, `target_after` and `recorded_at`. Protected
branches (`feat/react`, `main`, `codex/*` and the preserved evidence branch
`worktree/mkobi-lucky-circuit-68f39df0`) are never purged. Never force-delete a
branch on the mere absence or cleanliness of its worktree. If a branch or commit
is lost, recover it with `git reflog` or by resetting to the tips recorded above.

Native Desktop removal has no repository guard: treat every removal through the
Desktop menu as a manual step outside these controls, and use the Makefile path
when preserving unmerged work matters.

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

- **OpenCode Desktop**: owns `.worktrees` placement and worktree creation and
  removal; it never deletes the branch. The Makefile does not read Desktop
  configuration; run it with the absolute path of the worktree's `Makefile.ps1`.
- **Worktrunk**: the single `pre-merge` `check` hook remains for a manual
  `git-wt merge`; the `worktree-finish` post-rebase gate (`check` + full `test`)
  does not invoke hooks (`step rebase`/`step push` run none). The OpenCode
  project startup command (`worktree-init`) provides provisioning, and the
  explicit `worktree-finish` or `fullclean --yes --worktree-only` steps own
  cleanup; there are no `pre-start` or `pre-remove` hooks.
- **Both**: use `stack-info --json` as the identity/readiness record. Do not set
  `COMPOSE_PROJECT_NAME`, `COMPOSE_FILE`, `-p`, ports or `IMAGE_TAG` in a hook.
- `MKOBI_STACK_NAMESPACE` and `MKOBI_STACK_PORT_BASE` are the only tooling
  environment inputs. Application settings remain in `.env` and the normal
  settings layer.

## Current limitations

- The bundled OpenCode CLI and Worktrunk passed the two-stack Docker probe.
  The operator creates worktrees and manages sessions in Desktop. Agents
  verify their environment and Git state from the checkout assigned to them.
  The [task 253 report](../../.ai/research/253-worktrunk-open-code-desktop-lifecycle.md)
  records agent-side verification and operator observations.
- The startup command's cold path was observed by the operator on a fresh
  worktree created through OpenCode Desktop with no `frontend/node_modules` or
  `.venv`: the start command ran a cold `npm ci` and `uv sync --frozen`, and the
  session was ready in about two minutes (**operator-observed, not inferred**).
  Provisioning is synchronous, so the first command waited for it rather than
  racing it, and `stack-info --json` then reported both `python` and `frontend`
  dependencies ready on an isolated stack.
- Main keeps its historical project names by design. A second primary clone that
  is not nested inside the live checkout must set `MKOBI_STACK_NAMESPACE` or be
  placed under the live checkout to avoid identity collision; the ownership
  pre-flight refuses to operate on a stack created from another path.
- The full lifecycle (finish → session move → removal → purge) has been exercised
  end to end by the task 286 acceptance run (record:
  `.ai/tasks/done/286-run-worktree-lifecycle-acceptance_DONE.yaml`). With Docker
  unavailable the command now stops at the post-rebase `check` stage (exit `11`,
  the compose ownership pre-flight inside `check`), so the source branch is left
  already rebased while the target stays unchanged; a "Docker stopped" attempt
  cannot reach the push, evidence or cleanup stages.
