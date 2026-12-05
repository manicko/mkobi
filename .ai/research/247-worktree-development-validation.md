# 247 - Worktrunk rollout checklist on Windows

Use committed revision `874086eb` as the rollout baseline. The project uses
OpenCode Desktop 2.4.3, Worktrunk 0.83.0, and `feat/react` as its local Worktrunk
base. Run Docker operations one at a time. Use a disposable repository or branch
for merge and removal cases, and record the protected container, volume and
network inventory before starting.

## Toolchain and project entry points

| Check | Expected result |
| --- | --- |
| Git, PowerShell 7, OpenCode Desktop and `git-wt --version` | Tools are available in the environment inherited by OpenCode. The global plugin is loaded and `git-wt config approvals list` shows the three reviewed mkobi hooks. |
| `node --version`, `npm --version`, `Makefile.ps1 fe-install` | Locked npm dependencies install inside the worktree. |
| `Makefile.ps1 fe-lint`, `fe-test`, `fe-build` | ESLint, full Vitest with coverage, TypeScript and the Vite production build pass. |
| `uv --version`, `Makefile.ps1 uv-sync`, `test-fast` | The locked Python environment installs inside the worktree, and host smoke tests pass. |
| `Makefile.ps1 lint`, `typecheck`, `migration-check` | Ruff, mypy and Alembic checks pass through the project entry points. Record host tool checks separately from containerized checks. |
| `docker version`, `docker compose version`, `Makefile.ps1 test-up`, `test` | The engine and Compose are available, isolated services become healthy, and the Docker test suite passes. Record any scoped substitute or skipped case. |

## Desktop and lifecycle

- [ ] Create two fresh worktrees from OpenCode Desktop. Confirm both paths are under `.worktrees`, both have named branches, and their starting commit matches the intended `feat/react` tip.
- [ ] Verify the first command runs in the correct directory after `pre-start` finishes. Run `Makefile.ps1 stack-info --json` in each worktree. Check generated `.env`, checkout-local dependencies, distinct Compose projects and distinct ports. Confirm `.env` is ignored without displaying its contents.
- [ ] Re-run `init` and verify it preserves local values and reuses installed dependencies. In a disposable checkout, induce a provisioning failure and verify the error, retained branch and successful retry through `git-wt hook pre-start`.
- [ ] Start each disposable stack in sequence. Check published ports, containers, volumes, networks, images and read-only fixture access. Keep an independent stack and data marker as controls.
- [ ] Commit from a disposable agent worktree. Run `git-wt merge <disposable-target>` and verify the resulting commit, hook order and refresh in OpenCode. Verify that a failing check and a rebase conflict preserve the source worktree and prevent an update to the target.
- [ ] Exercise standalone removal via Desktop and, separately, `git-wt remove --foreground <disposable-branch>`. Verify that dirty or unmerged work is protected. For a clean integrated worktree, confirm `pre-remove` runs before the directory and branch disappear. Repeat with a malformed synthetic `.env`.
- [ ] Compare `git worktree list`, Git branch refs and the Docker inventory before and after. Owned resources must be gone. The original `mkobi` and `mkobi-test` resources, the neighboring worktree and its marker must survive.

Record the exact command or Desktop action, revision, elapsed time, exit code or
visible outcome, and evidence path. Mark each item Pass, Fail or Blocked.

## Rollout evidence

The private OpenCode API replay against `874086eb` used the installed Worktrunk
binary and global plugin file. Two Worktrunk requests returned HTTP 200 with a
named branch and a provisioned environment. The probe skipped dependency setup.
Direct Desktop controls are covered by the checklist above.
The [API results](../tmp/247-rollout/integrated-20261205-142829-221/evidence.json)
include timing, resource identities and Git inventories.

A separate disposable Worktrunk CLI run confirmed a successful merge and that
`pre-remove` runs before the branch and directory are removed. A synthetic
`pre-merge` check that exited 9 prevented the target from moving and retained
its source worktree. This tested hook ordering without Docker or the full
`check` target. See the [merge results](../tmp/247-rollout/merge-143135276/evidence.json).

### Automated toolchain checks

Two DeepSeek sessions ran independently on Git archives of `874086eb`. The
frontend session used the host toolchain. The backend session had the sole
Docker slot and used the checkout's derived Compose project names. The
archive ZIP comment matches the full source commit hash. The agent directories
have independent Git metadata and contain no copy of the source history.

| Check | Observed result |
| --- | --- |
| Locked npm install, ESLint, TypeScript and Vite | Passed. Vite reported the existing chunk-size warning. |
| Full Vitest with coverage | 99 files and 1,958 tests passed. |
| Locked uv install, host Ruff and mypy | Passed. Mypy checked 151 source files. |
| Python smoke and worktree regression tests | 139 and 27 tests passed, respectively. |
| Docker engine, Compose and `test-up` | The isolated PostgreSQL and Redis services became healthy. |
| Focused Docker pytest | All 40 query-structure tests passed through `test-select`. |
| Full Docker pytest | The orchestrator stopped the run after 641 passing tests out of 3,927 selected. No failure was logged before the intentional stop. |
| `migration-check` on a fresh test stack | Failed with `Target database is not up to date`. After `test-migrate` applied `alembic upgrade head` to the same disposable test database, `migration-check` passed and found no new upgrade operations. |
| Cleanup | The disposable test containers, volumes and networks were removed. The original `mkobi` and `mkobi-test` inventories matched across the cleanup check. |

The frontend run reported 24 npm audit findings during the locked install.
The install, build and tests exited successfully. The first `fe-lint` after
`fe-install` installed dependencies again because `fe-install` does not write
the dependency stamp used by subsequent targets.

The [frontend agent report](../tmp/247-rollout/frontend/.ai/tmp/247-agent-report.md),
[frontend logs](../tmp/247-rollout/frontend/.ai/tmp/247-logs) and
[backend logs](../tmp/247-rollout/backend/.ai/tmp/247-logs) contain raw output.
See also the [migration rerun](../tmp/247-rollout/backend/.ai/tmp/247-logs/migration-probe-result.json)
and [cleanup inventory](../tmp/247-rollout/backend/.ai/tmp/247-logs/backend-final.json).

The Worktrunk `pre-merge` hook delegates to `Makefile.ps1 check`. Because `check`
calls `migration-check`, the first merge on a fresh worktree can be blocked if
its isolated test database has not been migrated. The synthetic hook-order
probe passed independently of this production gate.
