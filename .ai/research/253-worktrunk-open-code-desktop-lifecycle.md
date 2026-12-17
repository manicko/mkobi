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
A later operator-run follow-up (2026-12-05) created two Desktop worktrees and
recorded the lifecycle results in "Operator-run Desktop lifecycle" below.

> **Superseded note (task 256, 2026-12-05):** the case-1 and case-3 findings
> below — "no startup command" and "provisioning is the manual `worktree-init`"
> — are superseded. The mechanism is a per-project `Project.commands.start`
> record (not an `.opencode` config key), applied with
> `opencode api patch`; new worktrees are then provisioned automatically and
> synchronously. The historical results below are preserved as observed for
> task 253.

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

**Operator-run follow-up:** the Desktop lifecycle was exercised at `33db4242` (the `feat/react`
tip at the time, a descendant of `5e924263`).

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
| 2 | Two Desktop-created worktrees: `.worktrees` paths, native creation, attached branches, starting revisions | **PASS** (operator-run) | Two UI-created worktrees at `33db4242` under `.worktrees`, branches attached; detached-at-create not separately captured. |
| 3 | First command after `worktree-init` / working directory readiness | **PASS (by design)** | No `commands.start`; manual `worktree-init` then `stack-info --json` ready. |
| 4 | `stack-info --json`: `.env`, deps, distinct project names, distinct ports | **PASS** | `stack-info.json` |
| 5 | `init` idempotency (rerun → unchanged) | **PASS** | hash identical |
| 6 | Controlled provisioning failure + successful retry | **PASS** | exit 1 then exit 0 |
| 7 | Locked provisioning: `uv-sync`; `fe-install` | **PASS** (uv-sync 78); **SKIPPED** (fe-install, node_modules present) | logs |
| 8 | `fe-lint`, `fe-test`, `fe-build`, `test-fast`, Ruff, mypy | **PASS** | counts below |
| 9 | Representative Docker `test-select` | **PASS** (40) | `step7-test-select.txt` |
| 10 | `migration-check` on fresh isolated DB | **PASS as reproduction** — KNOWN_FRESH_DB (exit 255), not repaired | `step8-migration-check.txt` |
| 11 | `worktree-finish` merge gate / Desktop refresh / failing-check + rebase-conflict preservation / removal / dirty-unmerged protection / cleanup-before-removal / before-after inventories | **PARTIAL** | Gate BLOCKED-by-environment (hook Poppler flake); merge+clean mechanics, failing-check preservation, cleanup PASS; **removal protection FAIL** (unmerged removed without prompt, branch preserved). |
| 12 | Two disposable stacks live in parallel + sibling data marker + read-only fixture inspection | **PASS** (operator-run) | Two isolated stacks live simultaneously; distinct projects/ports/containers/networks/volumes; marker survived. |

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
  `mkobi-test-backend-a066e32e` running(3), `code_base` running(1) and a foreign service, `buildx` up. `oc-probe`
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

## Operator-run Desktop lifecycle (2026-12-05)

This section supersedes the BLOCKED/partial verdicts for cases 2, 3, 11 and 12 above. It was
executed at `33db4242` (`feat/react` tip, descendant of `5e924263`): two worktrees were created
through OpenCode Desktop (auto-named `lucky-circuit`, `mighty-squid`) and driven by agents inside
each worktree.

| Case | Result | Detail |
|------|--------|--------|
| Desktop creation (2) | PASS | Both checkouts under `.worktrees`, HEAD `33db4242`; branches `worktree/mkobi-lucky-circuit-68f39df0` / `worktree/mkobi-mighty-squid-f6399a2d` attached; `.env` ready; deps present. The detached-at-create moment was not separately captured. |
| First command (3) | PASS (by design) | No `commands.start`; provisioning is the manual `worktree-init`, after which `stack-info --json` reports ready. |
| Two live stacks (12) | PASS | `mkobi-test-lucky-circuit-…` and `mkobi-test-mighty-squid-…` ran simultaneously: distinct projects, ports (24827/24828 vs 32615/32616), containers, networks, volumes; shared digest-pinned base images by design. Sibling marker `_253-ui-marker.txt` survived. |
| Migration (10) | PASS | `test-reset` + `migration-check` → exit 255 "Target database is not up to date"; a later `check` reported `No new upgrade operations detected` (post-upgrade pass). |
| Merge gate (11) | BLOCKED-by-environment | `worktree-finish` failed twice (≈2 GB and 4.6 GB free) with `check failed: fe-test`; the same 6 Poppler/pdf tests (`pdftotext tool_failed`) failed only under the Worktrunk hook. `check` standalone passed 1958/1958. The flake is hook-context, not memory or product. |
| Merge + clean mechanics | PASS (labeled bypass) | `git-wt merge --no-hooks --no-commit --no-remove` moved `253-merge-bypass` `33db4242→1641b669`; `fullclean` removed the stacks. The gate itself was not proven. |
| Failing-check preservation | PASS | A committed Ruff `F401` made `worktree-finish` exit 1 (`check failed: lint, fe-test`); target `253-merge-fail` stayed `33db4242`; source worktree and failing commit preserved (no `MERGE_HEAD`). |
| Cleanup before removal | PASS | `fullclean --yes --worktree-only` exited 0 for both a normal and a malformed `.env`; `.env` restored bit-for-bit. |
| Desktop removal (11) | FAIL (protection) | Both worktrees were removed through Desktop with **no protection prompt**. The clean-but-unmerged `lucky-circuit` (`5f6616f3`, not merged into `feat/react`) was removed too. The branch and commit were **preserved** (`worktree/mkobi-lucky-circuit-68f39df0` still points at `5f6616f3`), so no work was lost. |
| Protected resources | PASS | `mkobi` (4), a foreign service, `buildx` intact; no leaked containers/volumes; sibling marker survived. |

**Findings:**

- **R13 — removal protection gap:** Native Desktop removal (with the project's `-worktrunk` mask)
  removes a clean-but-unmerged worktree without a dialog. The branch is kept, so the commit is
  recoverable, but the "unmerged worktrees will be kept" protection does not trigger. Use `wt remove`
  (Worktrunk) for that guard, or document that a clean unmerged worktree can be removed and its
  branch must be preserved manually.
- **R14 — hook-context Poppler flake:** `check` passes standalone (1958/1958) but the same `check`
  invoked by the Worktrunk `pre-merge` hook fails on 6 Poppler/pdf tests (`pdftotext tool_failed`)
  at both 2 GB and 4.6 GB free. The gate is not deterministic in the hook environment; likely a
  PATH or concurrency difference. Separate follow-up.
- **Evidence note:** agent evidence was written under each worktree's `.ai/tmp/253-ui/*` and was
  removed with the worktree. The results above are preserved in the agent RETURN reports and
  `kind-engine/.ai/tmp/253-ui/removal-baseline-*`.

## CLI/Makefile vs Desktop observations

- **Directly evidenced here (CLI/Makefile, reproducible):** config surface, approvals, `stack-info`,
  `init` idempotency and controlled failure, all lint/type/test/build gates, `test-select`,
  `migration-check`, Docker inventories.
- **Observed by the operator (Desktop UI), 2026-12-05:** native worktree create/remove,
  attached-branch confirmation, first-command behavior (manual `worktree-init`), and
  clean-but-unmerged removal. Removal protection **failed** (R13); the `worktree-finish` refresh
  was not re-observed in Desktop but its mechanics were proven with a labeled hook bypass.

## Residuals and cleanup

- `fe-install` skipped (node_modules pre-present) → no cold-cache `npm ci` evidence.
- This worktree's own test stack was stopped with `test-down` (containers + network removed,
  **volumes kept**, worktree-scoped project `mkobi-test-calm-falcon-cf2b0cb9`).
- Protected projects verified intact after cleanup: `mkobi` running(4),
  `mkobi-test-backend-a066e32e` running(3), `code_base` and a foreign service, `buildx` — untouched.
- Tracked working tree clean; only ignored artefacts (`.ai/tmp/`, `.env`, `.venv/`,
  `frontend/node_modules/`, `frontend/dist`, `__pycache__`) present.

## Evidence index (`.ai/tmp/253-env/20261205-174105/`)

`preflight.txt`, `step1-config.txt`, `step2-docker-before.txt`, `step3-stack-info.json`,
`step4-init-run1.txt`, `step4-init-run2.txt`, `step4-controlled-failure.txt`, `step4-restore.txt`,
`step5-fe-lint.txt`, `step5-fe-test.txt`, `step5-fe-build.txt`, `step6-uv-sync.txt`,
`step6-lint.txt`, `step6-typecheck.txt`, `step6-test-fast.txt`, `step7-test-select.txt`,
`step8-test-up.txt`, `step8-migration-check.txt`, `step9-after.txt`, `summary.json`, `summary.md`,
`env.before` (redacted snapshot).
