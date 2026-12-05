# Task 253 — Verify native OpenCode worktrees with Worktrunk integration on Windows

- **Task:** 253 (verification) — verifies 245, 246
- **Branch:** `worktree/mkobi-calm-falcon-cf2b0cb9`
- **Evidence root:** `.ai/tmp/253-env/20261205-174105/`
- **Report date:** 2026-12-05

The operator starts agents in new OpenCode Desktop worktrees and reports that
branches are created in the normal workflow. Desktop session creation, movement
and removal are operator actions. This archived task records checks an agent
can perform in an existing worktree. The Desktop cases below record the limits
of the original run. They do not require another Desktop verification agent.

## Revision and environment

**Revision under test:** `5e9242635a9440d7fc57c8023ebd7e096c6fbae0` — "merge: report dev-stack
startup crashes instead of a slow start".

Lineage (from `git log 72edee72..5e924263`): this revision is a **descendant of `72edee72`** with
**3 intervening dev-stack commits**:

```
5e924263 merge: report dev-stack startup crashes instead of a slow start
e3367918 fix(dev-stack): classify startup failures without a false timeout claim
6b92808c fix(dev-stack): report startup crash loops instead of a slow start
```

**Lineage note (accuracy):** the checkout branch tip is `5e924263`, but `feat/react` currently
resolves to `aee2f01a` (`docs(ai): archive worktree evaluation tasks 244-247`), i.e. `feat/react`
is **one commit ahead** of this checkout. `5e924263` is an ancestor of `feat/react`
(`git merge-base --is-ancestor 5e924263 feat/react` → exit 0). That extra commit is the
pre-existing `244-247` task divergence intentionally left unstaged during commit.

### Host / toolchain

| Tool | Version |
|------|---------|
| PowerShell (`pwsh`) | 7.6.10 |
| git | 2.51.1.windows.1 |
| node | v24.15.0 |
| npm | 11.12.1 |
| uv | 0.11.28 |
| Docker server | 29.9.2 |
| Docker Compose | 5.6.1 |
| Worktrunk (`git-wt`) | wt v0.83.0 |
| Worktrunk binary | `%LOCALAPPDATA%\Microsoft\WinGet\Packages\max-sixty.worktrunk_Microsoft.Winget.Source_8wekyb3d8bbwe\git-wt.exe` |

Evidence: `preflight.txt`, `step1-config.txt`, `step3-stack-info.json`.

## Verdict summary

| # | Case (task item / acceptance) | Verdict | Basis |
|---|-------------------------------|---------|-------|
| 1 | Versions, Worktrunk plugin mask `["-worktrunk"]`, `worktree.directory=.worktrees`, pre-merge hook approval | **PASS** | CLI/Makefile evidence. The project startup setting was not inspected. |
| 2 | Two Desktop-created worktrees: `.worktrees` paths, native creation, attached branches, starting revisions | **BLOCKED** | Desktop UI not driveable by agent |
| 3 | First command after `worktree-init` / working directory readiness | **NOT OBSERVED** | The agent joined an existing worktree. |
| 4 | `stack-info --json`: `.env`, deps, distinct project names, distinct ports | **PASS** | `stack-info.json` |
| 5 | `init` idempotency (rerun → unchanged) | **PASS** | hash identical |
| 6 | Controlled provisioning failure + successful retry | **PASS** | exit 1 then exit 0 |
| 7 | Locked provisioning: `uv-sync`; `fe-install` | **PASS** (uv-sync 78); **SKIPPED** (fe-install, node_modules present) | logs |
| 8 | `fe-lint`, `fe-test`, `fe-build`, `test-fast`, Ruff, mypy | **PASS** | counts below |
| 9 | Representative Docker `test-select` | **PASS** (40) | `step7-test-select.txt` |
| 10 | `migration-check` on fresh isolated DB | **PASS as reproduction** — KNOWN_FRESH_DB (exit 255), not repaired | `step8-migration-check.txt` |
| 11 | `worktree-finish` merge gate / Desktop refresh / failing-check + rebase-conflict preservation / removal / dirty-unmerged protection / cleanup-before-removal / before-after inventories | **BLOCKED** | Worktrunk CLI + Desktop lifecycle out of scope for this lane |
| 12 | Two disposable stacks live in parallel + sibling data marker + read-only fixture inspection | **BLOCKED** (partial: one retained stack observed) | tied to Desktop worktree creation |

## Case detail

### 1. Versions, plugin mask, worktree directory, startup command, pre-merge hook — PASS
- `.opencode/opencode.jsonc` contains `"plugins": ["-worktrunk"]` and `"worktree": { "directory": ".worktrees" }`.
- There is **no** `commands` key and **no** `start` key in the config (confirmed by grep) → no
  OpenCode startup command is configured.
- `git-wt config approvals list` → **APPROVED**: `pwsh -NoProfile -NonInteractive -File ./Makefile.ps1 check`
  (pre-merge check). Two stale approvals (`init`, `fullclean --worktree-only`) are flagged as
  no-longer-in-config but do not affect the approved gate.
- `worktree-path = "{{ repo_path }}/.worktrees/{{ branch | sanitize }}"` in
  `%APPDATA%\worktrunk\config.toml`.
- Protected inventory recorded before mutation (`step2-docker-before.txt`): `mkobi` running(4),
  `mkobi-test-backend-a066e32e` running(3), `code_base` running(1)/qdrant, `buildx` up. `oc-probe`
  was not present.

### 2. Two Desktop-created worktrees — BLOCKED
Native OpenCode Desktop worktree creation, attached-branch verification and starting revisions
require direct Desktop UI interaction, which an agent cannot drive (see task instruction: "If the
controller cannot operate Desktop controls, provide the operator with the exact UI action and keep
the case Blocked until the direct result is observed"). Note from evidence: native Desktop create
produces a **detached HEAD**; a branch is attached only by subsequently running
`pwsh -NoProfile -NonInteractive -File ./Makefile.ps1 worktree-init` in that directory.

**Operator steps — Create:**
1. New session → workspace selector ("Select where to run session") → **"New worktree"**
   ("Creates isolated copy from current checkout") → enter a name → confirm.
2. Expect the path under `.worktrees` and a **DETACHED HEAD**.
3. In that directory run `pwsh -NoProfile -NonInteractive -File ./Makefile.ps1 worktree-init` to
   attach a branch and provision.

### 3. First command after `worktree-init` / cwd - NOT OBSERVED
The agent entered an existing worktree. It verified the working directory and
readiness with `stack-info --json`. That confirms the state of this checkout at
the time of the check. The run contains no observation of the first command or
the timing of the workspace startup hook.

### 4. `stack-info --json` — PASS
`step3-stack-info.json`:
- `isolated: true`, `linked_worktree: true`
- `dev_project: mkobi-calm-falcon-cf2b0cb9`, `test_project: mkobi-test-calm-falcon-cf2b0cb9` (distinct names)
- ports: app 20642, dev_db 20643, frontend 20644, test_db 20645, test_redis 20646, test_app 20647 (distinct, non-default)
- `env.exists: true`, `env.ready: true`, missing/empty/placeholders all empty (ignored local `.env` present)
- dependencies: `python: true`, `frontend: true`

### 5. `init` idempotency — PASS
`init --skip-deps` run twice (`step4-init-run1.txt`, `step4-init-run2.txt`): both exit 0 (~2.2 s
each); `.env` SHA-256 identical across both runs and identical to the `env.before` snapshot
(`91775A55…C57B`) → idempotent.

### 6. Controlled provisioning failure + successful retry — PASS
`step4-controlled-failure.txt`, `step4-restore.txt`:
- Synthetic malformed `.env` (blanked required `ADMIN_USERNAME`) → `init --skip-deps` **exit 1** with
  `has empty required variable(s): ADMIN_USERNAME`.
- Restored `env.before` bit-for-bit (SHA-256 identical) → `init --skip-deps` **exit 0** (retry succeeded).
- Note: because `--env-only` skips port validation and no `DEV_APP_PORT` key exists, the readiness
  gate was exercised instead of a synthetic port value.

### 7. Locked provisioning — PASS (uv-sync) / SKIPPED (fe-install)
- `uv-sync` (`step6-uv-sync.txt`): exit 0, 1.4 s, "Checked **78 packages**".
- `fe-install` (npm ci): **SKIPPED** — `frontend/node_modules` already present (462 entries); no install
  performed. This is an explicit coverage gap for a cold-cache `npm ci`.

### 8. Quality gates — PASS
| Gate | Command (via `./Makefile.ps1`) | Exit | Time | Counts |
|------|-------------------------------|------|------|--------|
| Frontend lint | `fe-lint` | 0 | 32.3 s | 0 warnings |
| **Frontend tests (full)** | `fe-test` | 0 | 143.2 s | **1958 / 1958 passed, 99 files** |
| Frontend build | `fe-build` | 0 | 17.8 s | vite built in 4.98 s |
| Backend lint | `lint` (Ruff) | 0 | 4.7 s | "All checks passed!" |
| Backend types | `typecheck` (mypy) | 0 | 10.6 s | **151 source files**, no issues |
| **Backend fast tests (focused)** | `test-fast` | 0 | 10.6 s | **139 passed** |

Definitions: **full suite** = `fe-test` (entire frontend Vitest suite). **Focused** = `test-fast`
(a bounded smoke subset) and `test-select` (one module). Backend full suite (`test`, ~3927) and the
aggregate `check` were intentionally **not** run in this lane.

### 9. Representative Docker `test-select` — PASS
`pwsh -NoProfile -NonInteractive -File ./Makefile.ps1 test-select tests/dashboard_packages/test_dashboard_query_structure.py -q`
(`step7-test-select.txt`): exit 0, 76.3 s wall (image build + `test-up` + run), **40 passed**;
auto-started this worktree's test stack (project `mkobi-test-calm-falcon-cf2b0cb9`).

### 10. `migration-check` on fresh isolated DB — PASS as reproduction (KNOWN_FRESH_DB)
`step8-migration-check.txt`: `test-up` then `migration-check` → **exit 255**,
`FAILED: Target database is not up to date.` Reproduced on the fresh isolated test database and
labeled **KNOWN_FRESH_DB** per instructions. Not repaired; the existing `test-migrate` upgrade-head
step and the post-upgrade retry were **not** performed in this lane (see case 11).

### 11. Worktrunk finish / Desktop refresh / removal lifecycle — BLOCKED
`worktree-finish` (merge gate, `--no-remove` refresh, failing-check and rebase-conflict preservation,
Desktop removal, dirty/unmerged protection, cleanup-before-removal, before/after inventory diff) is
the Worktrunk CLI + Desktop lifecycle surface. It is out of scope for the ENVIRONMENT+TESTS+LINTS
verification lane and requires direct Desktop observation; recorded **BLOCKED** with operator steps.

**Operator steps — Refresh after finish:** open the location menu, trigger refresh; the worktree
remains (finish uses `--no-remove`); confirm the target branch moved.

**Operator steps — Remove:** close terminals using the path → Settings → Workspaces → select target
→ **"Delete worktrees"** → confirm; observe **"active worktree cannot be deleted"** and
**"worktrees with unmerged changes … will be kept"**; do **not** force-discard.

### 12. Two live disposable stacks + sibling marker + read-only fixture — BLOCKED (partial)
Bringing up **two** Desktop-created worktree stacks simultaneously, a sibling data marker, and
read-only fixture inspection depend on case 2 (Desktop creation). Only one disposable stack (this
retained worktree) was exercised; for that stack the distinct project name, ports, containers,
network, volumes and image tags were observed (`step7-test-select.txt`, `step9-after.txt`).
Recorded **BLOCKED** for the two-stack/marker portion.

## CLI/Makefile vs Desktop observations

- **Directly evidenced here (CLI/Makefile, reproducible):** config surface, approvals, `stack-info`,
  `init` idempotency and controlled failure, all lint/type/test/build gates, `test-select`,
  `migration-check`, Docker inventories.
- **Not directly observed (Desktop UI):** native worktree create/remove, attached-branch and
  starting-revision confirmation, first-command behavior, `worktree-finish` refresh, dirty/unmerged
  removal protection. These are **BLOCKED**, pending operator observation.

## Residuals and cleanup

- `fe-install` skipped (node_modules pre-present) → no cold-cache `npm ci` evidence.
- This worktree's own test stack was stopped with `test-down` (containers + network removed,
  **volumes kept**, worktree-scoped project `mkobi-test-calm-falcon-cf2b0cb9`).
- Protected projects verified intact after cleanup: `mkobi` running(4),
  `mkobi-test-backend-a066e32e` running(3), `code_base`/`qdrant`, `buildx` — untouched.
- Tracked working tree clean; only ignored artefacts (`.ai/tmp/`, `.env`, `.venv/`,
  `frontend/node_modules/`, `frontend/dist`, `__pycache__`) present.

## Evidence index (`.ai/tmp/253-env/20261205-174105/`)

`preflight.txt`, `step1-config.txt`, `step2-docker-before.txt`, `step3-stack-info.json`,
`step4-init-run1.txt`, `step4-init-run2.txt`, `step4-controlled-failure.txt`, `step4-restore.txt`,
`step5-fe-lint.txt`, `step5-fe-test.txt`, `step5-fe-build.txt`, `step6-uv-sync.txt`,
`step6-lint.txt`, `step6-typecheck.txt`, `step6-test-fast.txt`, `step7-test-select.txt`,
`step8-test-up.txt`, `step8-migration-check.txt`, `step9-after.txt`, `summary.json`, `summary.md`,
`env.before` (redacted snapshot).
