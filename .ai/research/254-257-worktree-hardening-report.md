# 254-257 — Worktree lifecycle hardening: implementation report

- **Integration:** `feat/react` (fast-forward; linear, no merge commit). Lane branch
  `worktree/mkobi-kind-engine-f571c067` merged.
- **Tasks:** 254 (guarded removal + safe branch purge), 255 (Poppler hook flake),
  256 (automatic worktree initialization), 257 (Vitest memory bound; enabler).
- **Batch Validator verdict:** ACCEPT-WITH-NOTES — no code blocker. `validate_gate`
  remains `pending` (`verification_owner: Codex`).

## Commits

| Commit | Task | Summary |
|---|---|---|
| `35ba5063` | 257 | Bound Vitest workers (`maxWorkers: 4`, `VITEST_MAX_WORKERS` override); docs |
| `c789cd3d` | 255 | Directory-coherent Poppler resolver; test gate reuses it; docs |
| `8eec219e` | 256 | Guide: startup command is `Project.commands.start` (not config); cold path verified |
| `bf1fa31c` | 254 | Integration evidence + `fullclean --worktree-only` guard + `worktree-purge`; guide/`finish.md` |
| `471ff951` | — | Review fixes: guard `--check`, `-d`→`-D` under proven ancestry, evidence/status, doc accuracy |
| `e73505f8` | — | Evidence-detail corrections in the four `_DONE.yaml` |

## Per-task

### 257 — Vitest memory bound (enabler)

Root cause of the OOM: Vitest 4 defaults to `pool: 'forks'` with
`maxWorkers = availableParallelism - 1` — 15 fork workers on this 16-CPU host,
measured ~1 GB at 4 workers and ~3.3-3.9 GB at 15 — against a 4 GB Docker-VM cap.
The `.env` worktree-copy hypothesis was investigated and is **false**: each
worktree `.env` is generated from `.env.example` (`Makefile.ps1` `init`),
`rq-worker` has no concurrency knob (default 1), and the `*_MEMORY_BYTES` keys
are cgroup limits, not allocations.

Change is concurrency-only: `frontend/vite.config.ts`
`maxWorkers: Number(process.env.VITEST_MAX_WORKERS) || 4`. No assertion, coverage
threshold, or per-case timeout changed. Evidence: full `npm run test` exit 0,
100 files / **1962 tests**, 114.7 s; coverage thresholds met
(`.ai/tmp/fe-test-gate.log`). Recorded at this point: the observed task-253 hook
failure was the deterministic Poppler PATH flake (255), not memory; the worker
bound removes the latent memory pressure.

### 255 — Coherent Poppler toolchain under the Worktrunk hook

Deterministic root cause (not a flake): Worktrunk runs hooks through Git Bash,
which prepends `C:\Program Files\Git\mingw64\bin`. That directory ships a single
Xpdf-derived `pdftotext` 4.00 (no `-bbox-layout`, exit 99) and no
`pdfinfo`/`pdffonts`, while scoop provides Poppler 26.09. A per-tool first-PATH-hit
lookup mixed the two builds → `tool_failed` on the 6 real-toolchain tests.

Fix: `pdfToolchain.ts` resolves a **directory-coherent** toolchain — `MKOBI_POPPLER_BIN`
authoritative when set; otherwise the first `PATH` directory carrying all three
tools; per-tool fallback only when no single directory has the whole set. The test
gate `completeToolchainInstalled()` reuses the same resolver, so the gate and the
CLI cannot disagree. Existing PDF assertions are unchanged.

Evidence: the real `wt hook pre-merge project:check` passed — exit 0, ~178 s,
`fe-test` **1962/1962**, the 6 previously failing PDF tests green,
`migration-check` clean (`.git/wt/logs/commands.jsonl`, `dur_ms=177554`).

Verified at the task 286 acceptance: a real `worktree-finish` ran end to end,
the `pre-merge` hook passed, and the integration was linear.

### 256 — Automatic worktree initialization

The mechanism already exists: the OpenCode project record carries
`commands.start = "pwsh -NoProfile -NonInteractive -File ./Makefile.ps1 worktree-init"`,
applied via `PATCH /api/project/{id}` — it is **not** in `.opencode/opencode.jsonc`
(which has no `commands` key). Task 253's "no `commands.start` / manual
provisioning" was mis-scoped and is superseded in `.ai/research/253-…md`.

Change: documentation only (guide startup section + exact apply call + cold-path
note). Evidence: an operator-created Desktop worktree (`clever-mountain`)
cold-installed (`uv sync` + `npm ci`; `venv` 21:24:49, `node_modules` 21:25:04),
ready in ~2 minutes (synchronous; the first command waited). Representative gates
in that worktree: `fe-lint`, `fe-build` (2190 modules), `typecheck` (151 files),
`test-fast` (139), `test-select` (40). `test-down` removes containers + network but
retains volumes by design.

### 254 — Guarded removal + safe branch purge

`worktree-finish` records integration evidence before teardown — a git ref
`refs/mkobi/integrated/<branch>` plus a JSON record under the primary checkout's
`.ai/tmp/worktree-integration/` — so the proof survives removal. `fullclean
--worktree-only` now refuses an unmerged or dirty worktree **before any Docker
query** (override `--allow-unmerged` for abandonment). New `worktree-purge
<branch>` deletes a temporary branch only after the worktree is gone: it refuses
protected refs, checked-out branches, and changed tips; uses `git branch -d` on
proven ancestry and evidence-gated `git branch -D` only when the recorded target
moved (squash/rebase); missing branch is a retryable no-op.

Evidence: 46 host tests (31 isolation + 15 provisioning); a guard-only
`fullclean --check` mode proves allow/refuse decisions without Docker.

Verified at the task 286 acceptance
(`.ai/tasks/done/286-run-worktree-lifecycle-acceptance_DONE.yaml`): native
Desktop removal, post-removal `worktree-purge`, and removal of a
clean-but-unmerged worktree via Desktop were exercised. The Desktop removal keeps
the branch, and its dialog wording is inaccurate.

## Verified

- **Verified:** full frontend gate 1962/1962 (257); real pre-merge hook 1962/1962
  (255); 46 host tests (254); resolver unit tests 4/4 (255).
- **Verified by the task 286 acceptance run**
  (`.ai/tasks/done/286-run-worktree-lifecycle-acceptance_DONE.yaml`): native
  Desktop removal + post-removal purge E2E and clean-but-unmerged Desktop
  removal (254); full `worktree-finish` E2E with a passing pre-merge hook, linear
  integration (255); the lifecycle finish → session move → removal → purge as one
  chain.

No item in this report remains open.

## Validator

ACCEPT-WITH-NOTES, no code blocker. The end-to-end items are closed by the task
286 acceptance. Remaining no-blocker items: LOW follow-ups — PATHEXT lookup
duplication between the CLI and the test gate (kept in sync by comment),
evidence filename key-collision for `/`→`-`, and an existence-only Poppler
availability gate.

## Evidence paths

`.ai/tmp/audit-254-256.md`, `.ai/tmp/memory-investigation.md`,
`.ai/tmp/validator-254-257.md`; `.git/wt/logs/commands.jsonl` (255);
`.ai/tmp/fe-test-gate.log` (257); evidence blocks in
`.ai/tasks/done/{254,255,256,257}-*_DONE.yaml`.
