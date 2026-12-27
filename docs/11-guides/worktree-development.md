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
| Review, commit, pre-merge checks and integration | Git, Worktrunk CLI and the Product Owner. Delivery goes through a pull request: `worktree-finish <default-branch>` (also `origin/<name>` or `refs/remotes/origin/<name>`) runs the explicit stages `fetch` (`git fetch origin`) → `rebase` (`git-wt step rebase -- <fetched remote default branch>`, no hooks, no local branch moved) → `check` → full Python `test` on the rebased tip → `evidence` (readiness evidence outside the worktree) → `handoff`, keeps the worktree and its stacks and prints the Product Owner's push and pull-request commands; the Product Owner pushes, opens and merges the pull request, and agents never push. After the pull request merged, the explicit closing step `worktree-close` runs `fetch` → `merge-proof` → `fullclean` → `handoff`. The local-target path for an existing local branch such as `feat/react` keeps `rebase` (`git-wt step rebase -- <target>`, no hooks, target unchanged) → `check` → `test` → `push` (`git-wt step push -- <target>`, fast-forward local target) → `evidence` → `fullclean`, and refuses the default branch and every protected branch except `feat/react`. The pull-request merge is a merge commit, so the source branch's individual commits are preserved; no path creates a squash merge. There are no `pre-start` or `pre-remove` hooks. A manual `git-wt merge --no-commit --no-squash --no-remove -- <target>` still runs the single `pre-merge` hook (`Makefile.ps1 check`). Use an explicit target and keep the worktree. |
| Runtime cleanup | Operator, explicitly before removal; native Desktop removal runs no Makefile cleanup and no repository guard. Cleanup is env-independent and uses the declarative lifecycle engine (`.ai/tools/docker_resource_lifecycle.ps1` with `docker/resource-lifecycle.json`): `down`, `clean`, `fullclean`, `worktree-finish` and `worktree-close` first stop the dev project's project-scoped Compose Watch host process (both `docker.exe` wrapper and `docker-compose.exe` child) through a stateless process lookup even when no Docker resource remains; `clean` removes containers and networks for the checkout's dev, test and acceptance projects through the scoped Compose down plan and keeps every volume (including the external acceptance staging volume); `fullclean --yes --worktree-only` checks ownership and integration and removes containers, networks, project-labeled images through `down --rmi local` plus the explicit owned-tag fallback, and all declared project-owned volumes of an isolated checkout (PostgreSQL, Redis, app data, caches and staging) after project-label verification, while unclassified, foreign and unlabelled volumes are preserved and the label-guarded external acceptance staging volume follows its own guard; it never passes `-v` or `--rmi all` and runs no global or build-cache prune. Primary-checkout protected persistent volumes remain protected in primary/default scope. `worktree-purge` deletes the branch after removal. |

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
   ref. After a fetch, select `origin/main` explicitly until the primary
   checkout's local `main` is synchronized with it: the local branch may lag,
   and the remote-tracking ref is the up-to-date start for a pull-request
   delivery. Desktop runs `git worktree add --detach`, so the new checkout
   starts DETACHED at that commit and has no branch until `worktree-init`
   attaches one. The selected commit must contain the Makefile target. After
   `worktree-init`, check the resulting path, branch and environment with
   `Makefile.ps1 stack-info --json`. Rerun `worktree-init` from the existing
   worktree after a recoverable failure.
4. Commit the intended changes. Step 1 prepares the pull request with
   `/finish main` or the equivalent shell command
   `Makefile.ps1 worktree-finish <default-branch>`. The target names the remote
   default branch exactly as the symbolic ref `refs/remotes/origin/HEAD`
   resolves it: its short branch name (`main`), its remote-tracking ref
   `refs/remotes/origin/main`, or the shorthand `origin/main`. The command
   requires a linked worktree, an attached source branch, a clean tree, a source
   branch other than the default branch and a resolvable
   `refs/remotes/origin/HEAD`; when it does not resolve, every target is refused
   at `precondition` (exit `1`) and the refusal names
   `git remote set-head origin --auto`. It resolves Worktrunk from
   `$env:WORKTRUNK_BIN` or `git-wt` on PATH; both `wt` and `git-wt` v0.83.0 are
   currently on PATH. The stages are explicit and each prints a named
   `worktree-finish stage=<stage> result=<result> exit=<code>` line:

   - `fetch`: `git fetch origin` updates remote-tracking refs only. A failed
     fetch stops the step at `fetch` (exit `16`) with nothing else run: no
     rebase, gate, evidence or cleanup. The step cannot run offline; fetch
     from a host with network and retry.
   - `rebase`: `git-wt step rebase -- <fetched remote default branch>` rebases
     the source onto the fetched remote default branch with no hooks and moves
     no local branch. A conflict leaves the rebase open for the operator.
   - `check`: `Makefile.ps1 check` runs on the rebased tip as a child process
     from the source worktree (top-level preflight applies). An isolated check
     provisions its test Redis secrets and migrates its test database before
     checking schema drift.
   - `test`: the full Python suite (`Makefile.ps1 test`) runs on the rebased
     tip. Together `check` + `test` take ~30+ minutes; a cut-off run is not a
     pass.
   - `evidence`: re-reads HEAD and refuses to record anything when it no longer
     equals the verified rebased tip (exit `14`), then records readiness
     evidence outside the worktree: the ref `refs/mkobi/ready/<key>` and the
     JSON record `<primary>/.ai/tmp/worktree-readiness-evidence/<key>.json`
     naming the source branch, the verified source tip, the base ref and its
     tip, the gate results and the time.
   - `handoff`: prints the verified source tip, keeps the worktree and its
     stacks, and prints the Product Owner's push command
     (`git push -u origin <source-branch>`) and pull-request creation command
     (`gh pr create --base <default-branch> --head <source-branch>`). It
     performs no remote write itself; the Product Owner pushes the branch and
     opens the pull request, and the agent never pushes, merges or deletes a
     remote branch.

   **Readiness is not integration.** A readiness ref or record never satisfies
   the cleanup guard, the resume-only `fullclean --yes --worktree-only`,
   `worktree-purge` or the lifecycle audit, and it lives outside
   `refs/mkobi/integrated/`. The step moves, creates and deletes no local
   branch, runs no `fullclean`, removes nothing and keeps the worktree and its
   stacks, because review findings may need them again.

   Exit codes map to the stage: `0` success (`handoff` reached), `1`
   precondition refusal, `10` rebase failed/conflict (source left in rebase; no
   local branch moved; no gate, readiness evidence or cleanup), `11` `check`
   failed on the rebased tip (source left rebased; no local branch moved; no
   readiness evidence or cleanup; stacks may remain), `12` `test` failed on the
   rebased tip (same), `14` `evidence` recording failed, `16` `fetch` failed
   (nothing else ran). `13` push and `15` fullclean never run on this path and
   keep their meaning on the local-target path.

   **Fetch permissions.** The git permission rows govern only a direct
   `git fetch` command an agent runs; the `git fetch` that `worktree-finish` and
   `worktree-close` run as a child process of a Makefile invocation is not gated
   by them and remains governed by the permission on the Makefile command.

   When the source tip is already contained in the fetched remote default
   branch, nothing is prepared: the command prints that the pull request has
   merged and names the closing step, skips the gate and the readiness record,
   and reports `handoff` `already-contained` with exit `0`. A hook-approval
   refusal belongs to a manual `git-wt merge` (which runs the `pre-merge` hook)
   and must never be bypassed with `--no-hooks`; `worktree-finish` uses `step
   rebase` (and `step push` on the local-target path) and invokes no hooks.

   **A target never moves onto an unverified integration.** On the default
   branch no local branch moves at all: delivery reaches `main` only through a
   pull request merged on GitHub, and the hosted required checks on the merge
   result are the verification that lets `main` move (`D-17-2`). The local gate
   (`check` **and** the full Python `test` suite on the rebased tip) stays
   mandatory before the handoff and has no skip flag. On the local-target path
   the gate is `check` **and** the full Python `test` suite, and both run on the
   rebased tip *before* the target fast-forwards; a red result keeps the target
   where it was. Observed instance: the target was moved to the integrated tip
   before its check set completed, and the check set then found 14 inherited
   failures and 5 roadmap prefix collisions. "No new regressions" and "the gate
   passed" are different claims, and only the second licenses a move. `D-17-1`
   and `D-17-2` in the decision register record these rulings.

   **Local-target path.** Any other existing local branch that is not the
   default branch, for example the integration branch `feat/react`, keeps the
   local-target path of `C4`: `Makefile.ps1 worktree-finish feat/react`. The
   target must exist locally, differ from the source branch and be neither the
   default branch nor a protected branch other than `feat/react`; its stages
   are `rebase` → `check` → `test` → `push` (fast-forward the local target) →
   `evidence` → `fullclean`, with exit codes `10`–`15`. When the source tip is
   already an ancestor of the target, nothing is being integrated: the command
   prints that explicit statement, skips the rebase, `check`, `test` and `push`,
   and proceeds to evidence + `fullclean` with the unchanged target.
   `feat/react` remains a protected branch and is never purged.

   `/finish` wraps steps 4, 5 and 6 and asks the user to confirm the
   destination and the removal only after `worktree-close` succeeded.
5. After the Product Owner reports that the pull request merged, run step 2:
   `/finish` or `Makefile.ps1 worktree-close`. The command requires a linked
   worktree, an attached source branch, a clean tree and a resolvable
   `refs/remotes/origin/HEAD`, and prints
   `worktree-close stage=<stage> result=<result> exit=<code>`:

   - `fetch`: `git fetch origin`. A failed fetch stops the step at `fetch`
     (exit `16`) with nothing else run: no merge proof and no cleanup.
   - `merge-proof`: proves the source tip is an ancestor of the fetched remote
     default branch. A source tip that is not contained, an unresolvable source
     tip or an ancestry error fails the stage with exit `17`, and nothing is
     cleaned, removed or deleted; a pull request closed without merging keeps
     its environment and `--allow-unmerged` remains the abandonment path.
   - `fullclean`: only after the proof passes does the step run
     `fullclean --yes --worktree-only`, whose own guard passes through the same
     proof. Exit `15` applies the retry-once rule: retry
     `fullclean --yes --worktree-only` once, then stop.
   - `handoff`: queries the remote branch read-only first with
     `git ls-remote --heads origin refs/heads/<source-branch>`. An exit 0
     response with a matching head prints the Product Owner's command that
     deletes the remote branch (`git push origin --delete <source-branch>`); an
     empty exit 0 response reports that the remote branch is already gone. A
     non-zero `git ls-remote` exit fails the stage with exit `18`: the
     remote-branch state is reported as undetermined, no absence is claimed and
     no removal, purge or deletion is authorised. On both exit 0 paths the stage
     reports that worktree removal and branch purge are now allowed, removes no
     worktree and purges no branch. The Product Owner executes the printed
     deletion command; the step performs no remote write.

   Only the success of `worktree-close` (`handoff`, exit `0`) allows removal and
   purge; a `handoff` failure (exit `18`) claims no absence and allows no
   removal.
6. Move the session to the target checkout and close terminals using the source
   path. Wait for the session move to take effect before removing the worktree
   through OpenCode without force. Confirm both facts: `git worktree list` no
   longer shows the worktree, and `git branch --list 'worktree/<slug>-<hash8>'`
   still shows the branch. If the branch is unexpectedly gone after a
   local-target finish, restore it with
   `git branch <name> $(git rev-parse refs/mkobi/integrated/<key>)`, because the
   integration evidence ref keeps the tip reachable; after a pull-request
   delivery the merged commits are already in the fetched remote default
   branch. After removal, run `Makefile.ps1 worktree-purge <source-branch>`;
   purge resolves the primary checkout itself, so any checkout of this
   repository works. It deletes the branch only when the recorded integration
   evidence still matches the exact tip or the branch tip is contained in the
   fetched remote default branch (resolved from `refs/remotes/origin/HEAD`, read
   without fetching), and a refusal leaves the branch available. If the source
   branch name was lost, recover it with `git branch --list 'worktree/*'`.

`/finish` deliberately uses a second turn or a separate Desktop action for
removal, and it asks removal questions only in the closing step after the
merge proof. Native removal is an explicit operation that runs no
`Makefile.ps1` cleanup and no repository guard. Either complete step 1 and,
after the Product Owner reports the pull request merged, step 2
(`worktree-close`, which proves containment and runs `fullclean`), or, for an
abandoned worktree, review the Git state and run
`fullclean --yes --worktree-only --allow-unmerged` -- with an explicit operator
cancellation decision, and never counting as integration -- before removing it
through Desktop. The root `.env` is private to that checkout. Share individual
ignored fixture files only with a reviewed allowlist.

The operator drives the lifecycle; provisioning itself is automatic. Desktop
create (detached) triggers the project startup command (`worktree-init`) -> work
-> commit -> `worktree-finish <default-branch>` (prepare the pull request:
`fetch` -> `rebase` onto the fetched remote default branch -> `check` +
full `test` -> `evidence` -> `handoff`) -> Product Owner pushes the branch,
opens and merges the pull request -> `worktree-close` (`fetch` -> `merge-proof`
-> `fullclean` -> `handoff`: its remote-branch query distinguishes an empty
exit 0 response (`already gone`) from a matching head (printed deletion
command), and a failed query exits `18` with no absence claim) -> remove via
Desktop -> `worktree-purge <source-branch>` -> Product Owner executes the
printed remote-branch deletion command. The local-target path
(`worktree-finish feat/react`: `rebase` -> `check` + full `test` ->
fast-forward local target -> `evidence` -> `fullclean`) and
`fullclean --yes --worktree-only` for an abandoned worktree keep working as
before.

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
.\Makefile.ps1 test-acceptance tests/test_staging_capacity.py
.\Makefile.ps1 test-acceptance --scenario edge-tls
.\Makefile.ps1 check
.\Makefile.ps1 down
.\Makefile.ps1 test-down
.\Makefile.ps1 worktree-finish main        # prepare a PR: fetch -> rebase -> check -> test -> evidence -> handoff
.\Makefile.ps1 worktree-finish feat/react  # local-target path: rebase -> check -> test -> push -> evidence -> fullclean
.\Makefile.ps1 worktree-close              # after the PR merged: fetch -> merge-proof -> fullclean -> handoff
.\Makefile.ps1 fullclean --yes --worktree-only
.\Makefile.ps1 fullclean --yes --worktree-only --allow-unmerged   # explicit cancellation/abandonment
.\Makefile.ps1 worktree-purge <source-branch>   # after removal; works from any checkout
.\Makefile.ps1 docker-lifecycle audit [--json]  # read-only five-surface working-environment audit
.\Makefile.ps1 docker-lifecycle disk-budget [--json]
.\Makefile.ps1 docker-lifecycle cleanup-environments --environment <key> --preflight
.\Makefile.ps1 docker-lifecycle legacy-cleanup --preflight
```

Both `worktree-finish` paths and `worktree-close` keep their explicit stage
names and exit codes; the cleanup stage is scoped to this checkout's projects:
`docker compose down --rmi local
--remove-orphans` with the declared profiles, the explicit owned-tag fallback,
and project-owned volumes according to the declared scope disposition. For an
isolated linked or derived checkout, terminal cleanup removes all declared
project-owned volumes (PostgreSQL, Redis, app data, caches and staging) after
project-label verification; primary/default scope keeps protected persistent
volumes, and foreign, unlabelled and unclassified volumes are always preserved. It
never passes `-v` or `--rmi all`, and never runs a daemon-global or build-cache
prune. The generic engine is `.ai/tools/docker_resource_lifecycle.ps1`; MKOBI's
declarations and defaults live in `docker/resource-lifecycle.json` (schema
contract in [Docker Guide](docker.md#declarative-resource-lifecycle-configuration)).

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

The declarative resource policy (`docker/resource-lifecycle.json`) records the
ownership patterns this identity relies on: image tag patterns `local-*` and
`acceptance-*`, the primary and isolated project-name templates, and the Compose
project/service/working-directory labels. Scoped cleanup uses the explicit
project, compose files and clean Compose environment with `docker compose down
--rmi local --remove-orphans`; it removes project-labeled non-dangling images for
enabled services including explicit and side/custom tags that share the project
and service label. It never uses `--rmi all` (which would remove explicit
base/named images such as postgres and redis) and never removes build cache.
`tools` is profile `ci` and `nginx`/`queue-metrics` are profile `production`, so
ordinary dev cleanup does not accidentally include production resources; cleanup
passes the declared profiles or removes those exact owned tags through the
explicit fallback. `frontend`, `test-migrate` and `test-app` use generated
`<project>-service` image names. Rulings `DRL-7` and `DRL-8` are cited by id in
[the decision register](../00-overview/decision-register.md#process-and-toolchain).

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
(Compose v5.8.1): networks, volumes and images carry only the project/service
labels and no `working_dir` label, so ownership attributes a collision through
containers, the declarative project identity, and the container/image label
pre-flight; resource-only collisions are not detected universally. The
acceptance staging volume adds its own `com.mkobi.acceptance.worktree=<project>`
label check before removal. The generic lifecycle engine is
`.ai/tools/docker_resource_lifecycle.ps1`; MKOBI's compose files, profiles,
ownership labels, cleanup services, image/tag classes, budgets and protected
data are declared in `docker/resource-lifecycle.json`. The engine contains no
MKOBI literals and coordinates native Compose, BuildKit, Git, Worktrunk and
OpenCode mechanisms rather than duplicating them (ruling `DRL-6`, `DRL-7`).

`test-acceptance` carries the same ownership pre-flight for the acceptance
project before it creates anything, and `clean` / `fullclean` carry the same
acceptance ownership protection: all three checkout-owned projects (`dev`,
`test` and `acceptance`) are checked before any mutation, and Docker being
unavailable refuses instead of reporting success. The acceptance lane also tears
its own ephemeral project down (containers, networks and project volumes) when
the run finishes, after a green run and after a failed one alike, and it never
touches the development stack, the test stack, a sibling worktree or the live
production checkout.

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
- Model selection uses the explicit project, compose files and declared profiles:
  dev cleanup passes `--profile ci` (so `tools` is in scope and production
  resources are not), test cleanup adds no profile, and acceptance teardown passes
  both `--profile production` and `--profile acceptance` (production alone
  excludes `acceptance-runner`).
- A read-only, label-based resource probe runs per project (`ps -a`, `network
  ls`, `volume ls`, `image ls` by `com.docker.compose.project`, plus the acceptance
  staging volume by exact derived name). A non-zero Docker exit or error is
  `probe-failed`, never "absent". A project with no resources is skipped and
  reported `nothing to remove`; a failed probe fails that project.
- Scoped image cleanup uses `docker compose down --rmi local --remove-orphans`
  for `fullclean` and never `--rmi all`. Compose removes project-labeled
  non-dangling images for enabled services, including explicit and side/custom
  tags that share the project and service label, with no force. Because
  profile-disabled and build-only images are not reliably named by Compose, the
  explicit owned-tag fallback resolves exact refs from `docker compose config
  --images` with the same project identity and profiles, verifies expected
  project/service labels and the declared service set, runs exact `docker image
  rm <ref>` without force, treats absence as idempotent success, and treats
  conflict/in-use as preserved with a warning. Protected image classes (base,
  builder, third-party and declared protected images) are never touched.
- Volume policy is declarative and is an intentional change from the previous
  `-v` behavior: `clean` never passes `-v` and never removes the external
  acceptance staging volume; `fullclean` also omits `-v`, removes project-owned
  volumes only after verifying their `com.docker.compose.project` label, and
  additionally removes the external acceptance staging volume through its
  label-guarded helper when it exists. `docker/resource-lifecycle.json` declares
  the disposition per scope in `persistent_data.scope_volume_dispositions`:
  `primary` uses pattern classification (protected patterns `*_postgres*_data`,
  `*postgres*`, `*_app_data`, `*_redis*_data`, `buildx_buildkit_*_state` and
  unclassified volumes are preserved; disposable patterns are `*_vite_cache` and
  `*_acceptance_live_staging`); `isolated` treats all declared project volume
  patterns (both lists) as environment-owned disposable resources because each
  isolated checkout's dev, test and acceptance projects and volumes are unique to
  that worktree. Unclassified, foreign and unlabelled volumes remain protected in
  both scopes, so primary-checkout persistent data stays protected by default
  (ruling `DRL-1`, corrected for isolated scope by `DRL-14`). If
  the derived staging volume exists but its label is absent/different or
  inspection fails, it is preserved and the acceptance project is reported failed
  (non-zero) with a refusal naming the volume and label. A foreign volume is never
  removed.
- Cleanup runs under the existing per-checkout OS file-lock idiom
  (`Invoke-WithLifecycleLock`, `.ai/tmp/init` lock directory and the declared
  timeout); no new lease, heartbeat or state registry exists. A failed probe
  refuses rather than treating resources as absent.
- The aggregate attempts `dev`, `test` and `acceptance` independently (no early
  return), prints one named result line per project (`dev: removed`,
  `test: failed (exit 1)`, `acceptance: nothing to remove`), and exits `0` only
  when all three succeeded, `1` naming the failed project(s) otherwise.
- If `.env.example` is missing while a dev (or test) teardown is actually
  needed, that project fails (non-zero) rather than reporting success.
- The dev project's Compose Watch client (`docker compose ... watch --no-up
  frontend`) is a project-scoped host process with a `docker.exe` wrapper and a
  `docker-compose.exe` child and owns no Docker resource. `down`, `clean`,
  `fullclean`, `worktree-finish` and `worktree-close` stop both by stateless `Win32_Process`
  command-line matching (`compose`, `-p <project>` and `watch`) before the
  existing teardown, even when only an abandoned client remains. No registry,
  PID file, lease or Worktrunk hook is added; `worktree-init` still never
  starts Docker, and `.config/wt.toml` keeps only its existing `pre-merge`
  hook.

Task completion and cleanup completion are strictly separate gates (ruling
`DRL-9`, superseded in part by `D-17-2`). On the default-branch path
`worktree-finish` prepares the pull request and keeps the worktree and its
stacks; a second explicit step, `worktree-close`, proves containment in the
fetched remote default branch before any cleanup, removal or purge. On the
local-target path `worktree-finish` preserves its stage names, exit codes and
gate; a failed `check`, `test` or `push` (exit `11`–`13`) or an interrupted run
never authorises terminal environment deletion and leaves stacks, images, build
cache and volumes in place. A failed `merge-proof` (exit `17`) or a failed
`fetch` (exit `16`) cleans nothing either. A failed `handoff` (exit `18`, the
remote-branch query failed) claims no absence and removes, purges and deletes
nothing. Cleanup is authorised only after the
gate recorded success plus containment in the fetched remote default branch
(`D-17-2`), after recorded success through integration evidence on the
local-target path, or after explicit task cancellation. Resume-only cleanup
after recorded success is `fullclean --yes --worktree-only`; explicit
cancellation/abandonment is `fullclean --yes --worktree-only --allow-unmerged`
and never counts as integration. Both are explicit entry paths that never
re-run or bypass the mandatory stages. The integration evidence record
`<primary>/.ai/tmp/worktree-integration/<key>.json`, the
`refs/mkobi/integrated/*` refs, the readiness evidence record
`<primary>/.ai/tmp/worktree-readiness-evidence/<key>.json`, the
`refs/mkobi/ready/*` refs, active task/session evidence and research,
validation and audit evidence under `.ai/tmp` are protected from
temporary-artifact deletion by the declared protected patterns.

Before deleting a worktree, call `fullclean --yes --worktree-only` once and
require exit `0` (the guard passed with `--check`, or the teardown succeeded).
Exit `1` means it refused (uncommitted changes, unmerged worktree, primary
checkout, `--worktree-only` outside a linked worktree, failed ownership, or a
failed project); exit `2` is misuse (`--check` without `--worktree-only`, or an
unknown argument). The guard runs before any Docker query, so a refusal appears
without touching Docker, and it rejects the primary checkout before that query.
It checks all three project owners before taking any stack down. `clean` removes
containers and networks and keeps every volume (including the external staging
volume); `fullclean` removes scoped containers, networks, project-labeled images
and all declared project-owned volumes for this isolated checkout (PostgreSQL,
Redis, app data, caches and staging) after project-label verification, preserves
foreign, unlabelled and unclassified volumes, and removes the external acceptance
staging volume under its label guard. Primary-checkout protected persistent
volumes remain protected by default. `--check` behavior and its output are
unchanged.

The cleanup guard, `worktree-purge` and the lifecycle audit accept containment
in the fetched remote default branch as integration proof beside recorded
evidence and local-target ancestry. The remote default branch is resolved from
the symbolic ref `refs/remotes/origin/HEAD` to its remote-tracking ref and is
read without fetching; when the symbolic ref does not resolve, the proof is not
granted and the refusal names `git remote set-head origin --auto`. A source tip
equal to the fetched remote default branch tip is contained and therefore
integrated. The remote-tracking ref alone is authoritative for this proof: no
local branch name is guessed and no fetch is performed by the guard, purge or
audit.

The same command also refuses a clean but unmerged or dirty linked worktree
before any Docker query. It proceeds only when the source tip is an ancestor of
`feat/react`, is contained in the fetched remote default branch, or matches
recorded integration evidence; the readiness record and the `refs/mkobi/ready/*`
ref are not integration evidence and never satisfy the guard.
`--allow-unmerged` is the explicit override for intentionally abandoning a
worktree and never writes integration evidence. `worktree-finish` records
integration evidence automatically on the local-target path; `worktree-close`
runs the guarded cleanup only after the merge proof passes, and its refusal
names `worktree-close` and `--allow-unmerged`.

## Working-environment lifecycle, audit and batch cleanup

Branch, worktree, agent session, Docker resources and temporary artifacts form
one working environment with a shared lifecycle (rulings `DRL-10` and `DRL-11`).
The working environment is reported per owner/worktree/session and spans the Git
branch; worktree registration and directory; native OpenCode session state;
Docker containers, networks, volumes and images for the environment's declared
projects plus the shared build-cache disposition (native BuildKit GC; not
environment-owned); and temporary artifacts including `.ai/tmp` and declared
ephemeral paths (`.venv`, `frontend/node_modules`, `frontend/dist` as declared
rebuildable paths, with `.env`, `.opencode/plugins/worktrunk.ts`,
`docker/secrets`, `backups/`, `data/tmp_uploads/` and the protected evidence
patterns kept protected). Unmanaged persistent data and foreign or unlabelled
volumes remain protected and excluded. The mechanism consumes native Git, Worktrunk, OpenCode, Docker and
filesystem facts and adds no custom session tracker, heartbeats, lease or second
environment registry; native OpenCode `busy` and `suspended` states (both active;
`idle` inactive) plus Docker running state determine active-session protection,
and directory absence or session age is never proof of inactivity.

The read-only working-environment audit is:

```powershell
.\Makefile.ps1 docker-lifecycle audit [--json]
```

It is strictly read-only and report-only across all five surfaces, grouped by
owner/worktree/session, and never reports only Docker or only Git. It never
deletes, prunes, fetches, switches, rebases or mutates state, sets no secrets
exposed and routes destructive recommendations to explicit operator approval and
a fresh preflight. Its per-environment classification is `KEEP_ACTIVE`,
`CANDIDATE_REVIEW` or `RETAIN_FOR_PHASE_2`; a candidate is never a confirmed
orphan. The transformed skill
[`.agents/skills/audit-worktrees/SKILL.md`](../../.agents/skills/audit-worktrees/SKILL.md)
(renamed from the former Git-only skill, whose old path is removed) consumes this
single read-only audit mechanism for inventory and classification and owns only
tech-lead orchestration, strict read-only safety boundaries, independent
validator review of every destructive recommendation, the >=95 confidence
threshold and Phase 2 retention, and report presentation. It does not reimplement
the inventory.

Whole-environment batch cleanup is a separate explicit operator-authorised action:

```powershell
.\Makefile.ps1 docker-lifecycle cleanup-environments --environment <key> --preflight
.\Makefile.ps1 docker-lifecycle cleanup-environments --environment <key> --yes
```

It requires preflight and confirmation, refuses a current checkout, primary
environment, active session (native OpenCode `busy` or `suspended` state),
running container, non-`CANDIDATE_REVIEW` classification or present protected
persistent-data path, protects reuse/active environments and persistent data, and
is idempotent (absent resources are success). It verifies complete removal of the
whole environment across its environment-owned surfaces — branch, worktree
registration and directory, session ownership evidence, Docker
containers/networks/volumes/images for the environment's declared projects,
including all declared project-owned persistent volumes of the confirmed orphaned
isolated environment after project-label verification, and temporary artifacts —
using the native Git/Worktrunk/OpenCode/Compose mechanisms. Foreign, unlabelled,
unmanaged and primary/shared persistent volumes stay protected; a protected
project-labelled volume that remains is reported as a residual rather than a
complete removal.
The shared BuildKit build cache is reported with its structured disposition
(`Ownership: shared`, `Manager: native-buildkit-gc`, `Disposition:
native-gc-managed-retained`, `Retained: true`, `Removed: false`, `GlobalPrune:
false`) and the cleanup result's `Completeness` names `Scope:
environment-owned-surfaces`, `SharedBuildCacheRetained: true` and
`SharedBuildCacheDisposition: native-gc-managed-retained`. Batch cleanup does not
remove it, and its retention is neither a residual nor a false completeness
claim, because it is not an environment-owned surface. Incomplete cleanup, any
residual environment-owned surface or a refusal is reported non-zero, never as
success while a surface remains; it never runs a global prune or `--rmi all`.

### Shared build-cache budgets

Shared build cache is managed by native BuildKit GC with declarative budgets on
the dedicated `docker-container` builder and generated `buildkitd.toml` policy;
the observed `docker` driver cannot accept BuildKit configuration and a
fixed-policy limitation is not an accepted substitute for configurable budgets
(rulings `DRL-3` and `DRL-13`). No custom cache manager exists, and no global
`docker system prune`, `docker builder prune` or build-cache removal runs on
`finish`, `fullclean` or successful integration. Acceptance is bounded cache
growth with retained build efficiency, not absolute cache invariance; the
declared keys, defaults and units are in [Docker Guide](docker.md#declarative-resource-lifecycle-configuration)
and the measured before/after layer and cache results are in
[Docker Internals](docker.md#native-buildkit-cache-and-build-efficiency).
The audit reports the shared cache with its structured disposition (`Ownership:
shared`, `Manager: native-buildkit-gc`, `Disposition:
native-gc-managed-retained`, `Retained: true`, `Removed: false`, declared
builder/driver, `GlobalPrune: false`); it does not measure observed cache usage,
and whole-environment completeness never claims its removal.

### One-time legacy cleanup

Previously accumulated resources without owner labels are handled once by the
explicit operator-authorised, allowlisted, idempotent procedure declared in
`docker/resource-lifecycle.json`:

```powershell
.\Makefile.ps1 docker-lifecycle legacy-cleanup --preflight
.\Makefile.ps1 docker-lifecycle legacy-cleanup --yes
```

The exact shipped allowlist is the images `mkobi-frontend:node24-q`,
`mkobi-frontend-dev:node24-q`, `mkobi/codex-gate:6728938`,
`mkobi/nginx:plotly4-q`, `mkobi/nginx:node24-q` and the unlabeled zero-container
networks `mkobi-b07-d28dc1a3_default` and `mkobi-b07-d28dc1a3-parity_default`.
Preflight verifies the recorded image ID, expected legacy label set, absence of a
Compose project label and no referencing container (or foreign labels/attached
containers for networks); absent entries are already-clean success, mutated labels
or in-use resources are blocked or preserved. Execution is only exact `docker
image rm <tag>` / `docker network rm <name>` without force, verified absent, and a
second run performs zero mutations. Base/third-party images, the BuildKit builder
state, persistent volumes, `backups/`, active-session environments and unmanaged
persistent data are never candidates, and no global prune is called (ruling `DRL-2`).

### Host disk budget and VHDX boundary

The declared Docker VM and physical host free-space minimum budgets, their units,
the read-only `docker-lifecycle disk-budget [--json]` report, measured provenance
and named refusal outcomes are documented in
[Import Capacity and Container Resources](docker-capacity.md#docker-vm-host-and-vhdx-disk-budgets).
Only the explicit `docker-lifecycle disk-budget` command evaluates and refuses on
those budgets; build, rebuild, `worktree-finish`, `worktree-close` and lifecycle
cleanup targets do not invoke it automatically.
The Docker WSL data VHDX host path is configurable and its file size is reported
separately from the free-space thresholds. VHDX compaction or shrinking is a
separate host-level operation with its own trigger, preflight and operator
authorisation; finish and lifecycle cleanup never compact, move, resize or delete
the VHDX, and unmanaged persistent data is never measured or targeted (ruling
`DRL-4`).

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

Pre-removal, delivery goes through a pull request and cleanup closes it in two
explicit steps:

- Step 1, preparation: `Makefile.ps1 worktree-finish <default-branch>` fetches
  the remote, rebases the committed work onto the fetched remote default branch,
  runs `check` and the full Python `test` suite on the rebased tip, records
  readiness evidence outside the worktree and keeps the worktree and its stacks.
  Stage exit codes are `10`, `11`, `12`, `14` and `16` as documented in step 4.
  The Product Owner pushes the branch and opens the pull request; the agent
  never pushes, merges or deletes a remote branch. An already-contained source
  skips the gate and readiness record and names `worktree-close`.
- Step 2, closing: only after the Product Owner reports that the pull request
  merged, `Makefile.ps1 worktree-close` fetches the remote, proves the source
  tip is an ancestor of the fetched remote default branch (exit `17` on
  failure; nothing cleaned, removed or deleted) and only then runs the guarded
  `fullclean --yes --worktree-only` (exit `15`, retry once). Its `handoff`
  queries the remote branch with `git ls-remote --heads origin
  refs/heads/<source-branch>` and reports that removal and purge are allowed
  and prints the Product Owner's `git push origin --delete <source-branch>`
  command, which the Product Owner executes, or reports that the remote branch
  is already gone only on an empty exit 0 response. A failed query fails
  `handoff` with exit `18`, claims no absence and authorises no removal or
  purge. Only its success allows the removal questions, the native worktree
  removal and `worktree-purge`.
- The local-target path, for an existing local branch such as `feat/react`,
  keeps `Makefile.ps1 worktree-finish <target>`: rebase, `check` and full `test`
  on the rebased tip, fast-forward the local target only on a green result,
  evidence and the scoped `fullclean`; stage exit codes `10`–`15`.
- `Makefile.ps1 fullclean --yes --worktree-only` is the resume-only cleanup path
  after recorded success; it refuses a dirty or unmerged worktree and proceeds
  only with recorded evidence, ancestry of `feat/react`, or containment in the
  fetched remote default branch (resolved from `refs/remotes/origin/HEAD`, read
  without fetching). The readiness record and `refs/mkobi/ready/*` are never
  integration evidence.
  `Makefile.ps1 fullclean --yes --worktree-only --allow-unmerged` is the explicit
  cancellation/abandonment path, unchanged; it needs an explicit operator
  cancellation decision and never counts as integration. Neither entry path
  re-runs or bypasses the mandatory stages, and neither reports success while a
  project or protected-data check fails.

Post-removal, `Makefile.ps1 worktree-purge <branch>` runs after the directory is
gone; it resolves the primary checkout itself, so any checkout of the repository
works. It refuses protected branches, branches still checked out in any worktree,
and any branch whose tip changed since integration was recorded. It accepts
recorded evidence or containment in the fetched remote default branch
(resolved from `refs/remotes/origin/HEAD`, read without fetching), and prefers
`git branch -d`. It prints a `Justification:` line and falls back to
`git branch -D` in three cases: ancestry into the recorded target is proven but
`git branch -d` refuses because it checks the primary checkout's HEAD/upstream;
the recorded source branch is contained in the fetched remote default branch but
`git branch -d` refuses for the same reason; or ancestry fails after a squash or
rebase while the content proof holds. That
content proof is exact: the tree id of the recorded `source_tip`
(`git rev-parse <source_tip>^{tree}`) must appear in the history of the recorded
`target_after` (`git log --format=%T <target_after>`). A squash or rebase that
keeps the source content therefore purges; a target rewritten without that
content is refused and the branch is preserved, because recorded target movement
alone says nothing about what the rewritten target holds. The evidence ref keeps
the tip recoverable, and task 259 replaced this heuristic with the tree-based
proof above. A branch that is already gone is a successful no-op, so the command
is retryable.

Integration evidence, readiness evidence and the remote-ancestry proof live
outside the worktree; the readiness evidence is never an integration proof:

| Artifact | Location |
| --- | --- |
| Durable integration Git ref | `refs/mkobi/integrated/<sanitized-branch>` |
| Integration JSON record | `<primary-checkout>/.ai/tmp/worktree-integration/<sanitized-branch>.json` |
| Durable readiness Git ref (never an integration proof) | `refs/mkobi/ready/<sanitized-branch>` |
| Readiness JSON record (never an integration proof) | `<primary-checkout>/.ai/tmp/worktree-readiness-evidence/<sanitized-branch>.json` |
| Remote default branch ancestry | remote-tracking ref named by `refs/remotes/origin/HEAD` (read only, never fetched; unresolvable means no proof) |

`<sanitized-branch>` replaces `/` with `-`. The integration JSON record carries
`branch`, `source_tip`, `target`, `target_before`, `target_after` and
`recorded_at`; the readiness JSON record carries `branch`, `source_tip`,
`base_ref`, `base_tip`, `check`, `test` and `recorded_at`. Protected branches
(`feat/react`, `main`, `codex/*` and the preserved evidence branch
`worktree/mkobi-lucky-circuit-68f39df0`) are never purged: `feat/react` stays
protected for purge and for the lifecycle engine. Never force-delete a branch on
the mere absence or cleanliness of its worktree. If a branch or commit is lost,
recover it with `git reflog` or by resetting to the tips recorded above.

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
| `docker/resource-lifecycle.json` | MKOBI declarative resource, cleanup, retention, budget and legacy declarations |
| `.ai/tools/docker_resource_lifecycle.ps1` | Generic reusable lifecycle, audit and batch-cleanup mechanism |
| `docker/init-scripts/` | Read-only Postgres initialization |
| `uv.lock`, `pyproject.toml`, `frontend/package-lock.json` | Locked dependency inputs |
| `frontend/package.json` | Host Node scripts, including the production build |

Local-only (ignored) state:

| Path | Purpose |
| --- | --- |
| `.env` | Generated/edited local development values |
| `.venv/`, `frontend/node_modules/` | Host dependency trees |
| `.ai/tmp/` | Dependency stamps and scratch evidence; executable integration records under `.ai/tmp/worktree-integration/`, readiness records under `.ai/tmp/worktree-readiness-evidence/`, active task/session evidence and research/validation evidence are protected completion evidence |
| `backups/`, `data/tmp_uploads/` | Mutable local data; protected from generic cleanup |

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
  does not invoke hooks (`step rebase`/`step push` run none), and
  `worktree-close` invokes none either. The OpenCode project startup command
  (`worktree-init`) provides provisioning, and the explicit `worktree-finish`,
  `worktree-close` or `fullclean --yes --worktree-only` steps own cleanup; there
  are no `pre-start` or `pre-remove` hooks.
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
- The local-target lifecycle (finish on a local target → session move → removal
  → purge) has been exercised end to end by the task 286 acceptance run (record:
  `.ai/tasks/done/286-run-worktree-lifecycle-acceptance_DONE.yaml`). With Docker
  unavailable the command stops at the post-rebase `check` stage (exit `11`,
  the compose ownership pre-flight inside `check`), so the source branch is left
  already rebased while no local branch moved; a "Docker stopped" attempt cannot
  reach the evidence or cleanup stages. The pull-request delivery adds
  `worktree-close` after the Product Owner reports the merge.
