# Validation report — MAINT-03 / OBJ-031: Frontend development container idle CPU and Vite watch bounds

- **Validator:** independent Validator session (subagent lane), not an implementor of tasks 495–498
- **Date:** 2026-12-18
- **Milestone / objective:** `MAINT-03` / `OBJ-031`
- **Pinned validation revision:** `7eea20bc07f9f11553fba1c8b0eaa307e778adc9` (`HEAD`, branch `feat/react`, clean tree)
- **Delivery revisions:** `eded8685` (495 polling implementation), `7a3a87d8` (496 research authoring), `a6e619f7` (497 Compose Watch candidate lane), `253554e477ce74acc1da80abba0bbc9641e12f92` (498 cutover and polling removal); closure commits `da6be984`, `06c9d643`, `7665e64c`, `7eea20bc`
- **Plan:** `.ai/plans/110-frontend-dev-container-idle-cpu.md` (owner ruling 2026-12-17, task set 495–498)
- **Verdict:** **ACCEPTED WITH ADVISORIES** — every `MAINT-03` `accepts_when` item and every mandatory `OBJ-031` criterion is **PROVEN** against the effective amended text; one minor closure-shape defect found and repaired at the gate (M-1).

## 1. Effective acceptance text

The admitted `C3` and `C5` texts are superseded by the approved replacements appended on 2026-12-17 (owner ruling option (1), Docker Compose Watch lane) and remain inspectable in `.ai/objectives.yaml`. Effective fingerprints computed by `planning_state.criterion_fingerprint`:

| Criterion | Effective? | Fingerprint |
| --- | --- | --- |
| `OBJ-031/C1` | unchanged (mean < 5 %, P95 < 10 % over 120 s; same method before and after) | 46b9ecb68c40fef1 |
| `OBJ-031/C2` | unchanged (HMR <= 1.5 s in >= 95 %, create/delete/rename, parallel isolated worktrees with summed load) | 87956927cc9d5b47 |
| `OBJ-031/C3` | **amended** (`strengthens`, `mandatory-scope-expansion`): one native Docker Compose Watch source, polling path removed at cutover, no third-party/custom sync or permanent second process, authorised Makefile.ps1/Worktrunk changes within the ruling | 2e51c09a063d223e |
| `OBJ-031/C4` | unchanged (non-reactive artifacts excluded, coverage out of build context, configuration reference/catalog/generator in sync) | 601ed8b24c80f576 |
| `OBJ-031/C5` | **amended** (`weakens`, `obligation-removal`): tests/docs/gates with the forbidden areas unchanged; Makefile.ps1/Worktrunk changes only as the 2026-12-17 ruling authorises, with its limits and the cutover-after-measurement condition | da84e02cde575025 |

## 2. Evidence rows — `MAINT-03` `accepts_when` items

| Item | Criterion | Verdict | Evidence at the pinned revision |
| --- | --- | --- | --- |
| `C1 · OBJ-031/C1 - idle CPU within mean 5 % and P95 10 % over 120 s` | `OBJ-031/C1` | **PROVEN** | Validator re-derived from raw series: `.ai/tmp/498/cgroup-cutover.txt` (61 samples, 60 consecutive ~2 s intervals, 120.24 s) gives mean 0.71 %, P95 2.85 %, min 0.16 %, max 3.37 %; recorded polling baseline `.ai/tmp/495/cgroup-after.txt` gives 8.63 % / 11.59 %; original 100 ms baseline `.ai/tmp/495/cgroup-before.txt` gives 62.23 % / 65.70 %. Method: cgroup v2 `/sys/fs/cgroup/cpu.stat` `usage_usec` delta over `/proc/uptime` delta, not a single `docker stats`. Cutover at `253554e4` satisfies mean < 5 % and P95 < 10 %. |
| `C2 · OBJ-031/C2 - HMR events and parallel worktrees verified` | `OBJ-031/C2` | **PROVEN** | `.ai/tmp/498/hmr-results.json` re-checked: 20/20 full-reloads at <= 1.5 s (min 518.8 ms, max 526.3 ms, mean 521.1 ms, P95 525.1 ms); create/delete/rename verified over HTTP and inotify in `freshness-probe.json`; two isolated worktrees (`primary` and `mkobi-mkobi-wt498-d411cb1b`) both HTTP 200, parallel raw cgroup series re-derived 0.64 % / 0.70 % mean and summed load 1.34 % mean / 5.07 % P95 over 60 aligned intervals; worktree edit produced exclusively the worktree HMR client; automatic up/start, restart, dev-watch, down and abandoned-watch `fullclean` evidenced in `restart-operability.json`, `down-operability.json`, `devwatch-probe.json`, `abandoned-before-cleanup.json`, `abandoned-after-cleanup.json`; image/volume/container inventory shows no accumulation and no leftover worktree project. |
| `C3 · OBJ-031/C3 - one polling source at 1000 ms and WATCHPACK_POLLING removed` | **Effective amended `OBJ-031/C3`** | **PROVEN** | Current tree and delivery diff `253554e4`: `docker/docker-compose.override.yml` `services.frontend` declares the narrow `develop.watch` `sync`/`sync+restart`/`rebuild` rules, has no `environment` block and no polling variable; `docker/Dockerfile.frontend.dev` declares no polling `ENV`; `frontend/vite.config.ts` `server.watch` declares only `ignored` (no `interval`, `binaryInterval`, `usePolling`); `.config/wt.toml` unchanged (only `pre-merge` check); `Makefile.ps1` drives one stateless project-scoped native `docker compose watch --no-up frontend` client behind unchanged `up`/`down`/`restart`/`dev-watch` names, stops both `docker.exe` wrapper and `docker-compose.exe` child, and adds no registry/lease/PID store; no dependency, custom sync mechanism or permanent second process (`frontend/package.json`, `package-lock.json`, `pyproject.toml`, `uv.lock` unchanged). `tests/test_config.py` pins the amended contract. |
| `C4 · OBJ-031/C4 - watched surface and build context exclude non-reactive artifacts` | `OBJ-031/C4` | **PROVEN** | `frontend/vite.config.ts` `server.watch.ignored = ['**/coverage/**', '**/dist/**', '**/.ai/**']` while configuration/Vite inputs remain watched/synced; `develop.watch` directory rules carry the same ignores and configuration inputs are explicit `sync`/`sync+restart` rules; `.dockerignore` adds `frontend/coverage/` and keeps `frontend/dist/`, lockfiles and Compose files unexcluded; `.ai/tools/generate_config_catalog.py` removes the polling variables and the regenerated `.ai/context/config-catalog.json` and `docs/99-reference/configuration-reference.md` match; `pwsh -NoProfile -NonInteractive -File ./Makefile.ps1 config-check --offline` -> exit 0, verdict clean. |
| `C5 · OBJ-031/C5 - tests and documentation updated with no forbidden change` | **Effective amended `OBJ-031/C5`** | **PROVEN** | Tests updated: `tests/test_docker_build_efficiency.py`, `tests/test_config.py::TestFrontendDevWatchAndPollingPolicy`, `tests/test_makefile_dev_env_guard.py`, `tests/test_makefile_worktree_isolation.py`; documentation updated: `docs/11-guides/docker.md` (Hot Reload, frontend dev image, SIGBUS troubleshooting), `docs/11-guides/worktree-development.md` (Runtime cleanup, ownership/cleanup), regenerated configuration reference; `docs/SPEC.md` row 3.11 assessed as a date-stamped historical Version History row and left untouched. Diff `d7838902..HEAD` confirms no change to `frontend/src`, `frontend/package.json`, `frontend/package-lock.json`, `pyproject.toml`, `uv.lock`, CORS/proxy/healthcheck, container CPU limits or host-side Vite; the only Makefile/Worktrunk-hook change is the authorised Compose Watch lifecycle and its cleanup, with command names/semantics and tool responsibility zones unchanged. |

## 3. Evidence rows — mandatory `OBJ-031` criteria

| Criterion | Effective fingerprint | Verdict | Evidence |
| --- | --- | --- | --- |
| `OBJ-031/C1` | unchanged; `46b9ecb68c40fef1` | **PROVEN** | Same as `MAINT-03 C1`: raw 61-sample cgroup series re-derived at `253554e4` (cutover mean 0.71 %, P95 2.85 %; polling baseline 8.63 % / 11.59 %; original 62.23 % / 65.70 %); target mean < 5 % / P95 < 10 % met. |
| `OBJ-031/C2` | unchanged; `87956927cc9d5b47` | **PROVEN** | Same as `MAINT-03 C2`: HMR 20/20 <= 1.5 s, create/delete/rename, parallel isolated worktrees summed load 1.34 % mean / 5.07 % P95, automatic lifecycle, freshness, abandoned-watch cleanup, no accumulation. |
| `OBJ-031/C3` | amended; `2e51c09a063d223e` | **PROVEN** | Same as `MAINT-03 C3` against the effective amended text: one native Compose Watch source, polling path removed, no third-party/custom sync or permanent second process, authorised Makefile.ps1/Worktrunk changes within the 2026-12-17 owner ruling limits. |
| `OBJ-031/C4` | unchanged; `601ed8b24c80f576` | **PROVEN** | Same as `MAINT-03 C4`: `server.watch.ignored` and `develop.watch` ignores exclude coverage/dist/.ai, configuration inputs stay watched/synced, `.dockerignore` excludes `frontend/coverage/`, configuration reference/catalog/generator in sync (`config-check --offline` exit 0). |
| `OBJ-031/C5` | amended; `da84e02cde575025` | **PROVEN** | Same as `MAINT-03 C5` against the effective amended text: tests/docs updated, repository checks pass, forbidden areas unchanged, Makefile/Worktrunk changes only within the authorised limits, and the cutover occurred only after the candidate measurement confirmed the improvement and operability. |

## 4. Independent checks performed at `7eea20bc`

| # | Check | Exit | Result |
| --- | --- | ---: | --- |
| 1 | `git status --short`; `git rev-parse HEAD` | 0 | clean tree; `7eea20bc07f9f11553fba1c8b0eaa307e778adc9` |
| 2 | `uv run --no-sync python .ai/tools/roadmap.py check` | 0 | `verdict: 0 fail, 50 warn` (pre-existing warnings; `MAINT-03` milestone-continuation warning is expected before acceptance) |
| 3 | `pwsh -NoProfile -NonInteractive -File ./Makefile.ps1 config-check --offline` | 0 | `verdict: clean`; configuration catalog and generated blocks current |
| 4 | `uv run --no-sync pytest -q --no-cov tests/test_config.py::TestFrontendDevWatchAndPollingPolicy tests/test_docker_build_efficiency.py` | 0 | 29 passed |
| 5 | `uv run --no-sync pytest -q --no-cov tests/test_makefile_cleanup_isolation.py tests/test_makefile_dev_env_guard.py tests/test_makefile_test_shadow.py tests/test_makefile_worktree_finish_gate.py tests/test_makefile_worktree_isolation.py tests/test_makefile_worktree_provisioning.py` | 0 | 118 passed |
| 6 | `uv run --no-sync python .ai/tools/roadmap.py docs-audit --due` | 0 | `verdict: current` |
| 7 | `uv run --no-sync pytest tests/test_roadmap_render.py -q --no-cov` (at the gate pin before acceptance) | 0 | 41 passed |
| 8 | Raw-sample re-derivation of `cgroup-before.txt`, `cgroup-after.txt`, `cgroup-candidate.txt`, `cgroup-cutover.txt`, parallel primary/worktree series and HMR results | 0 | All reported means, P95s, ranges and pass counts reproduce from the raw files |
| 9 | Diff/scope inspection of `d7838902..HEAD`, `eded8685`, `a6e619f7`, `253554e4`, `a6e619f7..253554e4` | 0 | No forbidden path changed; Makefile.ps1 unchanged between 497 and 498; `.config/wt.toml`, `docker/resource-lifecycle.json`, `.ai/tools/docker_resource_lifecycle.ps1`, `docker/Dockerfile.frontend.dev` and `.dockerignore` unchanged after their authorised edits; unrelated commits `6827a0fd` and `334d4a92` in the branch range touch no MAINT-03 surface |
| 10 | Live-grep for polling declarations/switches/timers and Compose Watch exclusivity across `frontend/vite.config.ts`, `docker/docker-compose.override.yml`, `docker/Dockerfile.frontend.dev`, `Makefile.ps1` | 0 | No `CHOKIDAR_USEPOLLING`, `WATCHPACK_POLLING`, `MKOBI_FRONTEND_CHOKIDAR_USEPOLLING`, `interval`/`binaryInterval`/`usePolling` remain in the dev configuration; historical mentions survive only in `docs/SPEC.md` row 3.11 and absence assertions in tests |
| 11 | `uv run --no-sync python .ai/tools/roadmap.py milestone accept-check MAINT-03` before the gate repairs | 1 | Refused by `OBJ-031` active/unproven evidence (expected before achievement) and by `undisposed-finding` for task 496 residual items `F4-worktree-hooks` and `F5-hygiene-and-no-accumulation` (missing `owner`); the latter is finding M-1 below |

## 5. Findings

### Major

None.

### Minor

- **M-1 — Task 496 advisory residual dispositions lacked a named owner (repaired at the gate).** `roadmap.py milestone accept-check MAINT-03` reported `[undisposed-finding]` for `F4-worktree-hooks` and `F5-hygiene-and-no-accumulation`: both records use `disposition: verified_no_change` with evidence and revision in `detail`, but carry no `owner`, and `planning_acceptance._classify_residual` treats an unattributed advisory disposition as gated. Repair: added `owner: "tech-lead"` to those two `residual_items` entries of task 496 — a closure-field-only mutation permitted by the Closure contract; requirement fields, closure evidence and the rest of the record are byte-identical. Re-running the gate after the repair and after OBJ-031 achievement returned no finding for them.

### Advisories

- **A-1 — Unrelated commits in the branch range.** `d7838902..HEAD` also contains `6827a0fd` (cancel redundant PERF-02 migration) and `334d4a92` (hide closed tasks from active diagrams). Verified neither touches an `OBJ-031` delivery file; they are excluded from MAINT-03 scope and leave no residue in its acceptance set.
- **A-2 — Process deviation `P-01` (already acknowledged in the plan).** Task 497 was dispatched before the independent review of its 496 amendments returned `accept-with-required-changes`; the Tech Lead acknowledged the deviation and routed the delivery through R-01–R-04. The delivered `Makefile.ps1`, tests, compose and docs satisfy the amended requirement text (verified above); no acceptance rests on superseded requirement text.
- **A-3 — Raw scratch is deleted at acceptance.** The measured raw series under `.ai/tmp/495`–`.ai/tmp/498` are untracked scratch; the durable outcome is preserved in this report and in the objective record's per-criterion evidence at pinned revisions. No durable fact depends on the scratch after acceptance.
- **A-4 — `docs/SPEC.md` row 3.11 is historical.** The date-stamped Version History row records the 2026-09-30 remediation and was assessed and left untouched; it is not live guidance.

## 6. Disposition

All five `MAINT-03` `accepts_when` items and all five mandatory `OBJ-031` criteria are proven at `7eea20bc`, with delivery evidence pinned to `253554e4`. Acceptance proceeds: milestone `MAINT-03` moves to `accepted`; archive row and receipts are written through the sanctioned retention writer with the pre-deletion revision; the plan, research, `done/` records 495–498, validation report and scratch are purged; `OBJ-031` is recorded `achieved` through the objective writer with one pinned evidence row per mandatory criterion (effective fingerprints on amended C3 and C5); and the decision register carries the new `DEV-1` ruling for the Compose Watch lane and its rejected alternatives.
