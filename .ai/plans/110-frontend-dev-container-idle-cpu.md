# 110 - Frontend development container idle CPU and Vite watch bounds

| Item | Value |
| --- | --- |
| Operation | `plan-tasks` `PLAN` re-entry for the explicit admission request (owner `tech-lead`) |
| State of this plan | **Delivered; owner decision open.** `MAINT-03` is `in-progress`, `OBJ-031` is `active`, and its single implementation task `495` is closed `done` (delivery `eded8685`, closure `da6be984`) with `OBJ-031/C1` **not met** (measured mean 8.63 % / P95 11.59 % over 120 s against the admitted mean 5 % / P95 10 %). `OBJ-031`'s stored `continuation` is a `pending_decision` owned by `maintainer`. No task is open and none is authored; nothing is accepted or closed. The earlier `Authored` state of this row and the earlier handoffs are preserved verbatim under [Measurement outcome and pending decision](#measurement-outcome-and-pending-decision-2026-12-17-reconcile), [Handoff history](#handoff-history-bounded-resolved-on-re-entry) and [Handoff history (dispatch)](#handoff-history-dispatch-superseded-on-task-495-closure). |
| Milestone | `MAINT-03` on track `maint`, recorded in `.ai/roadmap.yaml` by the maintainer at `status: planned`; the first dispatch transition moved it to `status: in-progress`, `owner: tech-lead`, `review_by: 2027-01-15`. It has no open task and no acceptance; the `## MAINT-03` navigation section stays in `docs/roadmap/r-06-maintenance-quality.md` |
| Objective | `OBJ-031` (admitted `active` on the 2026-12-17 re-entry, bound to `MAINT-03`) |
| Task | `495` - [`.ai/tasks/done/495-bound-frontend-dev-watch-and-idle-cpu_DONE.yaml`](../../.ai/tasks/done/495-bound-frontend-dev-watch-and-idle-cpu_DONE.yaml): `implementation`, `done`, `priority: high`, `risk: medium`, `depends_on: []`, closed by `implementor` at `da6be984` with evidence revision `eded8685`. It was authored at `.ai/tasks/todo/495-bound-frontend-dev-watch-and-idle-cpu.yaml` on the re-entry and the closing commit moved it to `done/`. |
| Baseline revision | `d7838902567afbfd856768bc9b49004e9131ff64` (`feat/react`, clean tree at the first run). At the re-entry `HEAD` was still this revision and the working tree carried the maintainer's recording of `MAINT-03`, the navigation section, the regenerated roadmap and the earlier re-pin. At this RECONCILE `HEAD` is `da6be984` (task `495` closed `done` after delivery `eded8685`) and the working tree carries this run's `OBJ-031` continuation, the regenerated roadmap and this plan. |
| Baseline validation | First run: `render` current; `check` reported `0 fail, 48 warn (exit 0)`. Re-entry: `render` regenerated the regions and `check` reports `0 fail, 48 warn (exit 0)` (no new warning or failure). With the new open task the live `roadmap-tree` region digest moved to `ae628cd926a843d98a56907f10f693ae789199b81f93eb6c0a7c6a8adf581e8a`, so the landing commit re-pins `tests/test_roadmap_render.py` `LIVE_REGION_SHA256` to that measured value. |
| Contract | [Plan authoring](../../docs/00-overview/development-process.md#plan-authoring), [Objective lifecycle](../../docs/00-overview/development-process.md#objective-lifecycle), [Milestone lifecycle](../../docs/00-overview/development-process.md#milestone-lifecycle) |
| Current validation (RECONCILE, 2026-12-17) | `render` regenerated the live `roadmap-tree` region after the `OBJ-031` continuation change; `check` reports `0 fail, 49 warn (exit 0)`, the same 49 warnings as the `da6be984` state it started from and one above the 48-warn pre-closure baseline. The single new warning is `milestone-continuation` for `MAINT-03`. `LIVE_REGION_SHA256` for the Tech Lead's landing commit is `41355d138f6efd5bbe462c9bcfdfa22842d0dc26a6901acec5cb3cc5347a3425` (it was `719485c6f66b40b940ce54e45d95f8f08f246d7d8a0ee425e1ba11e0c81c61e1` at `da6be984`). |

## Verbatim approved requirement (admission source)

> Frontend dev container at idle consumes ~60–70 % CPU because the Vite polling watcher polls its watched tree every 100 ms through Docker Desktop's Windows FUSE mount. This is long-standing behavior and does not affect "does not load". Approved solution, minimal and without new dependencies: (1) raise the Vite poll interval to 1000 ms via `server.watch` in `frontend/vite.config.ts`, setting `interval` and `binaryInterval` both to 1000; (2) exclude `coverage` from `.dockerignore` as its own build-cleanliness fix; (3) remove the unused `WATCHPACK_POLLING` environment variable; (4) eliminate the env duplication between `docker/Dockerfile.frontend.dev` and `docker/docker-compose.override.yml` so polling policy has one source; (5) additionally audit Vite's watched surface and exclude artifacts whose changes can never require a dev-server reaction, including coverage (e.g. `server.watch.ignored` `**/coverage/**`), without excluding configuration files or other resources Vite needs; (6) update tests and documentation. Operator additions: measure CPU before/after over 120 seconds (not a single `docker stats`), target mean idle CPU < 5 % and P95 < 10 %; verify HMR on existing-file edit (≤ 1.5 s in 95 % of checks), and on creation, deletion and rename; verify correct operation of several isolated worktrees in parallel (frontend container load sums across worktrees); do not change environment lifecycle, the Makefile or Worktrunk; add zero dependencies. Rejected and not to be done: frontend container CPU limit, running Vite on the host. Docker Compose Watch is a reserve architectural option only if the targets are not met; no task for it now. Operator caveat recorded: the approver verified external Vite 8.0.10 docs and Chokidar 3.6.0 source but not the repository directly; measured load, watched-file counts and achievability of the thresholds must be confirmed by measurement.

## Milestone resolution: `MAINT-02` is out of scope; propose `MAINT-03`

`MAINT-02` is registered (`planned`) and is the only plausible development-infrastructure milestone, but it does not own this work:

- `OBJ-026`'s statement is "Investigate and remediate uncontrolled Docker storage growth in the development infrastructure." Its criteria `C1`–`C11` cover Docker storage accounting, reusable lifecycle mechanisms, completion-vs-cleanup, owned and legacy removal, build-layer growth, VM/host disk pressure and the unified five-surface audit. No criterion measures container CPU, dev-server polling or HMR.
- `OBJ-026`'s admitted scope explicitly does not absorb "application code under `src/` or `frontend/`"; this work edits `frontend/vite.config.ts` and the frontend development container's watch configuration.
- The approved requirement explicitly excludes changing "environment lifecycle, the Makefile or Worktrunk", which is the subject of the delivered `MAINT-02` mechanism.
- `MAINT-01` owns the test harness (full-gate container limitation, test isolation, options decision, command reference and census field), not the dev server.
- The `maint` track carries defects in the development environment and in the queue, not product behaviour, so the work belongs on the `maint` track at a new milestone boundary rather than as an expansion of `MAINT-02`.

The next free `maint` milestone id is `MAINT-03` and the next free durable objective id is `OBJ-031` (highest existing objective is `OBJ-030`; neither id appears in the registry, the ledger or the archive receipts; re-verify both at re-entry).

### Milestone-row proposal for the maintainer to record

The planner writes no `.ai/roadmap.yaml` row. The maintainer records the following row (or refuses it and returns the reason):

```yaml
  - id: MAINT-03
    track: maint
    title: Frontend development container idle CPU and Vite watch bounds
    status: planned
    owner: tech-lead
    plan: .ai/plans/110-frontend-dev-container-idle-cpu.md
    accepts_when:
      - "C1 · OBJ-031/C1 - idle CPU within mean 5 % and P95 10 % over 120 s"
      - "C2 · OBJ-031/C2 - HMR events and parallel worktrees verified"
      - "C3 · OBJ-031/C3 - one polling source at 1000 ms and WATCHPACK_POLLING removed"
      - "C4 · OBJ-031/C4 - watched surface and build context exclude non-reactive artifacts"
      - "C5 · OBJ-031/C5 - tests and documentation updated with no forbidden change"
```

`review_by` is set by whoever performs the first dispatch transition. Because the generated milestone link resolves `<track document>#maint-03`, the same maintainer write (or a docs lane it delegates to) must add the `## MAINT-03` navigation section to [`docs/roadmap/r-06-maintenance-quality.md`](../../docs/roadmap/r-06-maintenance-quality.md) with a heading slug of `maint-03`; a row without that heading leaves the generated link broken. The claims reference `OBJ-031/C1`–`C5`, so the objective is admitted on the next `PLAN` re-entry immediately after the row exists.

**Recorded on the 2026-12-17 re-entry.** The maintainer recorded the `MAINT-03` row exactly as proposed (`track: maint`, `status: planned`, `owner: tech-lead`, `plan: .ai/plans/110-frontend-dev-container-idle-cpu.md`, `accepts_when` C1–C5 referencing `OBJ-031`, no `review_by` yet; that field is set by whoever performs the first dispatch transition), added the `## MAINT-03` navigation section to [`docs/roadmap/r-06-maintenance-quality.md`](../../docs/roadmap/r-06-maintenance-quality.md), regenerated `docs/ROADMAP.md` and re-pinned `LIVE_REGION_SHA256` to `89504708a603d613dcd7738228d87e93ecda369369669e6134764c81798b1311`. The re-entry then re-verified the ids: the highest objective in the ledger is `OBJ-030` with `OBJ-031` free and no retired `OBJ-031` receipt, so `OBJ-031` is the next free objective; the highest task id in `todo/` and `done/` is `494` with no `495` anywhere, so `495` is the next free task id. The earlier proposal and handoff text above stays as the recorded history.

## Objective admission (executed on re-entry)

History: admission was deferred in the first run so no objective named a milestone the registry did not hold, and the draft admission the next `PLAN` would apply was recorded here. On the 2026-12-17 re-entry the `PLAN` procedure verified the id and admitted `OBJ-031` through `.ai/tools/roadmap.py objective admit --apply` (transaction `20261217T171917Z-4e8bfbec`), with the drafted record below as the admitted text verbatim; the admitted record in [`../objectives.yaml`](../objectives.yaml) also carries the stored continuation to the `MAINT-03` acceptance gate after task `495` closes. The draft admission as recorded at the first run follows:

```yaml
id: OBJ-031
statement: <the verbatim approved requirement above>
owner: tech-lead
milestone: MAINT-03
kind: maintenance
maintenance_justification: >-
  Development-infrastructure maintenance that removes avoidable idle CPU consumption of the
  frontend development container caused by Vite polling through Docker Desktop's Windows FUSE
  mount; it preserves product behaviour and changes no runtime contract.
scope: >-
  The frontend development container's watch and polling configuration and the development
  build context: `frontend/vite.config.ts`, `.dockerignore`, `docker/Dockerfile.frontend.dev`,
  `docker/docker-compose.override.yml`, the tests and owning documentation that pin them, and
  measurement of idle CPU, HMR and parallel worktrees. It does not absorb environment lifecycle,
  `Makefile.ps1`, Worktrunk, CORS/proxy/healthcheck behaviour, frontend application code, vitest
  or build behaviour, dependency manifests, container CPU limits, host-side Vite or Docker
  Compose Watch.
state: active
criteria:
  - id: C1
    statement: >-
      Measured at a pinned revision over 120 seconds, the frontend development container's idle
      CPU satisfies mean < 5 % and P95 < 10 %, with before and after measurements recorded
      under the same method rather than a single `docker stats` snapshot.
  - id: C2
    statement: >-
      HMR on an existing-file edit is verified at <= 1.5 s in at least 95 % of checks, and
      creation, deletion and rename events are verified; several isolated worktrees run in
      parallel correctly with the frontend container load summed across worktrees.
  - id: C3
    statement: >-
      Vite's polling policy has one source: `frontend/vite.config.ts` sets `server.watch.interval`
      and `server.watch.binaryInterval` to 1000 ms, the unused `WATCHPACK_POLLING` variable is
      removed, `CHOKIDAR_USEPOLLING` is declared in exactly one of `docker/Dockerfile.frontend.dev`
      and `docker/docker-compose.override.yml`, and no dependency is added.
  - id: C4
    statement: >-
      Vite's watched surface excludes artifacts whose changes can never require a dev-server
      reaction, including coverage (`**/coverage/**`), without excluding configuration files or
      resources Vite needs; `.dockerignore` excludes coverage from the build context; the
      configuration reference, catalog and generator text stay in sync.
  - id: C5
    statement: >-
      Tests and the owning documentation are updated and repository checks pass at a pinned
      revision, with no change to environment lifecycle, `Makefile.ps1`, Worktrunk,
      CORS/proxy/healthcheck behaviour, frontend application code, vitest/build behaviour,
      dependency manifests, container CPU limits or host-side Vite.
sources:
  - source: .ai/plans/110-frontend-dev-container-idle-cpu.md
    section: Verbatim approved requirement (admission source)
    findings: []
  - source: .ai/roadmap.yaml
    section: milestones.MAINT-03.accepts_when
    findings: []
amendments: []
```

No numbered findings attach at admission; this is an admission request, not a finding set. `maintenance_justification` satisfies the `kind: maintenance` admission rule.

## Evidence re-verified at `d7838902` (planner, read-only)

- [`frontend/vite.config.ts`](../../frontend/vite.config.ts) `defineConfig` `server` object declares `host`, `port` and the `/api` proxy to `http://app:8000`; it declares no `watch` options. `optimizeDeps`, `build` and `test` configurations are present and must remain unchanged.
- [`docker/docker-compose.override.yml`](../../docker/docker-compose.override.yml) `services.frontend` sets `CHOKIDAR_USEPOLLING: "true"` and `WATCHPACK_POLLING: "true"` in `environment`, mounts individual `frontend` paths plus `frontend_vite_cache:/app/node_modules/.vite`, binds `127.0.0.1:${FRONTEND_HOST_PORT:-5173}:5173` and probes `http://127.0.0.1:5173/` with `wget`. Those mounts, the port binding and the healthcheck are outside the change and must remain.
- [`docker/Dockerfile.frontend.dev`](../../docker/Dockerfile.frontend.dev) has one unnamed stage from the pinned `node:24-alpine@sha256:...` digest, copies `frontend/package*.json`, runs `npm ci` with a `/root/.npm` cache mount, copies `frontend/`, exposes `5173`, sets `ENV CHOKIDAR_USEPOLLING=true` and `ENV WATCHPACK_POLLING=true`, and runs `npm run dev -- --host 0.0.0.0`.
- [`.dockerignore`](../../.dockerignore) excludes `frontend/node_modules/`, `frontend/build/` and `frontend/.eslintcache` but contains no coverage exclusion; `frontend/coverage/` exists on this working copy with 181 files (count is an observation, not a target; the implementation task re-measures).
- [`tests/test_docker_build_efficiency.py`](../../tests/test_docker_build_efficiency.py): `TestFrontendDependencyCaching::test_frontend_dev_image_contract_and_cache_mount` asserts both polling `ENV` lines in the parsed frontend dev stage; `TestDockerignoreContextHygiene` asserts the required `.dockerignore` entries and the forbidden lockfile/compose exclusions.
- Deployment-config gates also read these files: `tests/test_config.py` (Compose/Dockerfile structural contracts, including the configuration catalog generator tests) and `.ai/tools/verify_deployment_config.py`. The implementation task must run the gates that cover the edited files, not assume one test reads them.
- Owning documentation: [`docs/11-guides/docker.md`](../../docs/11-guides/docker.md) `## Development Workflow` → `### Hot Reload` frontend bullet and the `frontend dev image` description; [`docs/99-reference/configuration-reference.md`](../../docs/99-reference/configuration-reference.md) `## Excluded Concepts` generated block lists `CHOKIDAR_USEPOLLING` and `WATCHPACK_POLLING`; [`.ai/tools/generate_config_catalog.py`](../../.ai/tools/generate_config_catalog.py) owns that exclusion row's text. The generated block must be regenerated by the generator, never hand-edited. [`docs/SPEC.md`](../../docs/SPEC.md) row 3.11 is a date-stamped historical log; assess it and leave historical log rows untouched unless it is live guidance (the implementation task records that decision).
- Installed frontend dependencies: `frontend/package.json` declares `vite ^8.0.10`. The approver's Vite 8.0.10 / Chokidar 3.6.0 findings are external and are not repository evidence; the implementation task must re-verify the installed Vite/Chokidar behaviour (`server.watch` pass-through, default `interval`/`binaryInterval`, env and ignored semantics) and measure the actual watched file counts, CPU and HMR at the tested revision.
- Reopen-before-create search over `.ai/tasks/todo/` and `.ai/tasks/done/` (path, symbol and title search for Vite polling, `CHOKIDAR`, `WATCHPACK`, `server.watch`, dev container CPU and coverage in `.dockerignore`) found no existing task covering this work.

## Single execution unit and task 495

Classification: one **independently executable unit**. The approved changes share one decision (the Vite watch/polling policy and the dev build-context exclusion) and one measured oracle (idle CPU, HMR and parallel worktrees), so a split would create separate acceptance oracles for one outcome and would allow the config change to be accepted without the measurement. No decision cycle or batch exists: the design and its rejected alternatives are already approved; the remaining work is implementation, tests, documentation and measurement. No second task is authored.

On the 2026-12-17 re-entry the single implementation task was authored as task [`495`](../../.ai/tasks/todo/495-bound-frontend-dev-watch-and-idle-cpu.yaml) at the next free id (`494` was the highest existing id; `495` was free in `todo/`, `done/` and the archive receipts). It carries `type: implementation`, `status: pending`, `priority: high`, `risk: medium`, `roadmap_milestone: MAINT-03`, `objective: OBJ-031`, `depends_on: []`, `source_reference: .ai/plans/110-frontend-dev-container-idle-cpu.md`, `source_section: Single execution unit and task 495`, the semantic `files`/`changes` targets below, `tests_to_run` drawn from `.ai/context/commands.md`, `acceptance_criteria` mapped one-to-one to `OBJ-031/C1`-`C5`, `acceptance_evidence`, `out_of_scope` naming the forbidden changes and `documentation_impact.affected`. Its semantic requirements are:

- **Type / lane:** `type: implementation`; `priority: high`; `risk: medium`. The change is confined to development tooling configuration, tests and docs; no product surface, data, lifecycle or dependency changes. The tests that pin the replaced env lines are intentionally updated by the same task. No separate research gate: the approved option set is fixed and the open measurement is acceptance evidence; if the thresholds cannot be met, the task records the measurement and does not silently enable `Docker Compose Watch`.
- **Milestone / objective:** `roadmap_milestone: MAINT-03`, `objective: OBJ-031`, `depends_on: []`.
- **Source:** `source_reference: .ai/plans/110-frontend-dev-container-idle-cpu.md`, `source_section: Single execution unit and task specification`.
- **Files and semantic targets:**
  - `frontend/vite.config.ts` — the `server` configuration's `watch` contract: set `interval` and `binaryInterval` to 1000; add `ignored` entries for artifacts that can never trigger a dev-server reaction, including `**/coverage/**`; keep `host`, `port`, the `/api` proxy, `optimizeDeps`, `build` and `test` configurations intact.
  - `docker/Dockerfile.frontend.dev` — the dev image's build/runtime contract: remove the duplicated polling `ENV` lines and remove `WATCHPACK_POLLING`; keep the pinned base digest, stage ordering, npm cache mount, port exposure and dev command.
  - `docker/docker-compose.override.yml` — `services.frontend.environment`: keep the single authoritative polling switch (`CHOKIDAR_USEPOLLING`) here or in exactly one of the two files as chosen and recorded; remove `WATCHPACK_POLLING`; keep mounts, port binding, log options, cache volume and healthcheck unchanged. **Planned decision:** the dev service environment in the override is the single source for the polling enable switch; the Dockerfile carries no polling `ENV`. A different single source is acceptable only if the task records why and still leaves exactly one declaration.
  - `.dockerignore` — the frontend artifact exclusion list: exclude coverage (for example `frontend/coverage/`) without changing the required lockfile/compose inclusions.
  - `tests/test_docker_build_efficiency.py` — update the frontend dev image contract test from the old duplicated `ENV` assertions to the single-source/no-`WATCHPACK_POLLING` contract and assert the coverage exclusion; keep the `TestDockerignoreContextHygiene` lockfile/compose protections.
  - `tests/test_config.py` and `.ai/tools/verify_deployment_config.py` — update any structural assertion the edited Compose/Dockerfile files invalidate, and add focused regression proof only where existing coverage does not read the new contract.
  - `docs/11-guides/docker.md` — `### Hot Reload` frontend paragraph and the `frontend dev image` description: state the single polling source, the 1000 ms Vite watch interval and the watched-surface exclusions.
  - `docs/99-reference/configuration-reference.md` and `.ai/tools/generate_config_catalog.py` — remove `WATCHPACK_POLLING` from the owned exclusion text and regenerate the generated block; keep `CHOKIDAR_USEPOLLING` only if it remains a live variable. Record the decision on the historical `docs/SPEC.md` 3.11 row and leave it untouched when it is historical.
- **Changes:** implement the approved solution `(1)`–`(5)`; no dependency manifest edit; no frontend application code inside `frontend/src`; no vitest/build behaviour change; no environment lifecycle, `Makefile.ps1`, Worktrunk, CORS/proxy/healthcheck or container resource-limit change; no Docker Compose Watch configuration.
- **Acceptance criteria:** correspond one-to-one to `OBJ-031/C1`–`C5` above, including before/after 120-second CPU measurement with mean < 5 % and P95 < 10 %, HMR on existing-file edit <= 1.5 s in at least 95 % of checks plus creation/deletion/rename, several isolated worktrees in parallel with summed frontend load, measured watched-surface audit (watched files/roots and exclusions confirmed, config files still watched, coverage excluded from the build context), and updated tests/docs with gates passing.
- **Acceptance evidence:** recorded command transcripts and raw measurement data for the before/after 120-second CPU samples (method, sample count, mean, P95), HMR timings per event class, parallel-worktree procedure and summed container load, watched-file counts before/after, test selection and configuration-check exit codes, generated-catalog `--check` result, and the doc diff. Unrun or blocked items are reported with owner and re-entry, never reported as passed.
- **Tests to run (from `.ai/context/commands.md`):** `.\Makefile.ps1 test-select tests/test_docker_build_efficiency.py tests/test_config.py`; `.\Makefile.ps1 config-check --offline` (regenerates/checks the configuration catalog and reference blocks); `.\Makefile.ps1 check` for the aggregate lint/typecheck/frontend/migration gates; plus the specific host measurement and HMR commands recorded by the implementor. `docs-audit --due` or `roadmap-check` is only needed if the implementation changes planning state; it does not.
- **Documentation impact:** `affected`: `docs/11-guides/docker.md` (update), `docs/99-reference/configuration-reference.md` (update generated block), `.ai/tools/generate_config_catalog.py` (update owning text when it enumerates the removed variable). No other documentation changes.

## Documentation obligations (objective and task)

**Recorded on the 2026-12-17 re-entry.** Task `495` declares `documentation_impact.affected` for three paths, and the objective-level obligation is recorded here with the same paths because the ledger's shape declares it in the plan that serves it:

| Path | Action |
| --- | --- |
| `docs/11-guides/docker.md` | Update: `## Development Workflow` -> `### Hot Reload` frontend guidance and the `frontend dev image` description state the single polling source, the 1000 ms Vite watch interval and the watched-surface exclusions. |
| `docs/99-reference/configuration-reference.md` | Regenerate: the generated block is regenerated through `.ai/tools/generate_config_catalog.py`, never hand-edited. |
| `.ai/tools/generate_config_catalog.py` | Update: remove `WATCHPACK_POLLING` from the owned exclusion text and keep `CHOKIDAR_USEPOLLING` only if it remains a live variable. |

The historical [`docs/SPEC.md`](../../docs/SPEC.md) row 3.11 is assessed by the task and left untouched when it is historical; the task records that decision. A task with neither `affected` nor a `no_impact_reason` is refused.

History: at the first run, because the milestone row was not yet registered and no objective or task was authored, no documentation obligation was recorded in the ledger or a task file yet. The obligation the re-entry carries is the one named above: once `OBJ-031` and its single task exist, the task declares `documentation_impact.affected` for `docs/11-guides/docker.md`, `docs/99-reference/configuration-reference.md` and `.ai/tools/generate_config_catalog.py`, and the objective-level obligation is recorded in this plan with the same paths. A task with neither `affected` nor a `no_impact_reason` is refused.

**Discharged on task 495 delivery.** Delivery commit `eded8685` changed all three declared paths — `docs/11-guides/docker.md`, `docs/99-reference/configuration-reference.md` (regenerated, not hand-edited), `.ai/tools/generate_config_catalog.py` — together with the generated `.ai/context/config-catalog.json` its generator owns, and the task closure records the `config-check --offline` clean verdict. The objective-level obligation table above stands as recorded and is not restated or weakened by the RECONCILE. The pending owner decision recorded in [Measurement outcome and pending decision](#measurement-outcome-and-pending-decision-2026-12-17-reconcile) authorises no documentation change in either option: option (a) would carry its own task and its own `documentation_impact`, and option (b) is an owner-authorised criterion amendment that this procedure may not write.

## Gates, measurements and limits

- The operator's measurements (120-second CPU mean/P95, HMR timing and event coverage, parallel-worktree isolation) are acceptance evidence in the single implementation task and a gate at `MAINT-03` acceptance; they are not a separate task under the one-task session limit. If the targets are not met, the task records the measured result; `Docker Compose Watch` remains a reserved architectural fallback with no task now.
- No new dependency is added. Rejected alternatives (frontend container CPU limit, host-side Vite) are not authored.
- When the maintainer records `MAINT-03`, `roadmap render` will move the live `roadmap-tree` region, so the landing commit must run `uv run --no-sync python .ai/tools/roadmap.py render` and re-pin `LIVE_REGION_SHA256` in `tests/test_roadmap_render.py` to the renderer's digest (the planner may not edit `.py` files). `roadmap.py check` must remain at `0 fail` against the baseline `48 warn`.
- **Measured on the 2026-12-17 re-entry.** `uv run --no-sync python .ai/tools/roadmap.py render` regenerated the regions after the authored state; `uv run --no-sync python .ai/tools/roadmap.py check` reports `0 fail, 48 warn (exit 0)` (unchanged from the baseline, no new failure). The live region digest measured for the current corpus (with `MAINT-03`, `OBJ-031` and open task `495`) is `LIVE_REGION_SHA256 = ae628cd926a843d98a56907f10f693ae789199b81f93eb6c0a7c6a8adf581e8a`; the Tech Lead's landing commit re-pins `tests/test_roadmap_render.py` to this exact value (the planner edits no `.py` file).
- **Measured on the 2026-12-17 RECONCILE.** `uv run --no-sync python .ai/tools/roadmap.py render` regenerated the live region after the `OBJ-031` continuation change and `uv run --no-sync python .ai/tools/roadmap.py check` reports `0 fail, 49 warn (exit 0)`. The same run against the restored `da6be984` working state reported the same 49 warnings, so this procedure's writes added no warning and removed none; against the earlier 48-warn baseline exactly one warning is new, `milestone-continuation` for `MAINT-03` (`is in-progress with no open task ...`). The live region digest for the Tech Lead's landing commit is `LIVE_REGION_SHA256 = 41355d138f6efd5bbe462c9bcfdfa22842d0dc26a6901acec5cb3cc5347a3425`; the pinned value at `da6be984` was `719485c6f66b40b940ce54e45d95f8f08f246d7d8a0ee425e1ba11e0c81c61e1`, and the planner edits no `.py` file.

## Handoff history (bounded, resolved on re-entry)

History: this handoff was resolved on the 2026-12-17 re-entry, when the maintainer had recorded `MAINT-03` with its `## MAINT-03` navigation section and the `PLAN` re-entry admitted `OBJ-031` and authored task `495`. The original bounded handoff is preserved verbatim below.

- **Pending operation:** `plan-tasks` `PLAN` re-entry on the admission request once the milestone row exists.
- **Pending decision / blocker:** maintainer accepts and records `MAINT-03` in `.ai/roadmap.yaml` and adds the `## MAINT-03` section to `docs/roadmap/r-06-maintenance-quality.md`.
- **Next action and owner:** maintainer records the row (`priority: high`); then tech-lead re-enters `PLAN`, which admits `OBJ-031`, authors the single task (`495` at baseline) and updates this plan with the task id, graph and acceptance mapping, then run `roadmap.py render` and re-pin `LIVE_REGION_SHA256` in the landing commit.
- **Trigger / date:** the maintainer's recording of the row; if not recorded, re-raise at the `MAINT` track review cadence or when the operator next confirms the proposal (review date to be set at first dispatch transition).

## Dependency graph and acceptance mapping

One task, no inter-task dependency and no external prerequisite gate: `495` is ready as soon as it is dispatched, and its measurements are acceptance evidence inside the task rather than a separate gate task.

```mermaid
flowchart LR
    T["495 · implementor · pending"]
```

Batch graph for the return payload: the single node above (no `depends_on` edge; the milestone and the objective are not prerequisites).

| Objective criterion | Task 495 acceptance criterion | Evidence the task must record |
| --- | --- | --- |
| `OBJ-031/C1` idle CPU mean < 5 %, P95 < 10 % over 120 s | `C1`: before/after 120 s measurement under one recorded method with raw samples, not a single `docker stats` snapshot | Raw measurement data with method, sample count, mean and P95 at the recording revision |
| `OBJ-031/C2` HMR and parallel worktrees | `C2`: existing-file edit <= 1.5 s in >= 95 % of checks, creation/deletion/rename verified, parallel isolated worktrees with summed load | HMR timing table per event class; parallel-worktree procedure and summed frontend load |
| `OBJ-031/C3` one polling source at 1000 ms, `WATCHPACK_POLLING` removed, no dependency | `C3`: `server.watch.interval`/`binaryInterval` = 1000 ms, single `CHOKIDAR_USEPOLLING` declaration, no dependency added | Config diff, parsed image/Compose contract, dependency manifest unchanged |
| `OBJ-031/C4` watched surface and build context exclude non-reactive artifacts | `C4`: measured watched-surface audit, `**/coverage/**` ignored with config files still watched, `.dockerignore` excludes coverage, reference/catalog/generator in sync | Watched roots and file counts before/after; `config-check --offline` result; `.dockerignore` diff; regenerated reference block |
| `OBJ-031/C5` tests and documentation updated, no forbidden change | `C5`: updated tests and owning documentation, gates pass, forbidden paths untouched, `docs/SPEC.md` row 3.11 assessed | Selected test transcript, `config-check --offline`, `check` exit code, documentation diff, scope statement, recorded SPEC decision |

## Handoff history (dispatch, superseded on task 495 closure)

History: this handoff was superseded when task `495` was implemented at `eded8685` and closed `done` at `da6be984`; the re-read on 2026-12-17 found `OBJ-031/C1` not met and recorded the pending decision below. The original text is preserved verbatim.

- **Pending operation:** none for planning: the `PLAN` re-entry completed on the 2026-12-17 admission request. The next lifecycle work is execution and, after task `495` closes, the `MAINT-03` acceptance gate.
- **Pending decision:** none blocking dispatch. The approved decisions in the verbatim requirement are fixed and may not be reopened; `Docker Compose Watch` stays a reserved architectural fallback with no task now, and if the measurement targets cannot be met the task records the measured result and a pending decision rather than enabling it.
- **Next action and owner:** Tech Lead dispatches task [`495`](../../.ai/tasks/todo/495-bound-frontend-dev-watch-and-idle-cpu.yaml) (single implementation task, `depends_on: []`, `executor: implementor`). In the same landing pass the Tech Lead runs `uv run --no-sync python .ai/tools/roadmap.py render` and re-pins `tests/test_roadmap_render.py` `LIVE_REGION_SHA256` to `ae628cd926a843d98a56907f10f693ae789199b81f93eb6c0a7c6a8adf581e8a` (the planner edits no `.py` file); `roadmap.py check` stays `0 fail` at `48 warn`; the first dispatch transition sets `MAINT-03` `status: in-progress`, `review_by` and the plan link.
- **On task 495 closure (owner: Tech Lead / validator):** the objective's stored `acceptance_gate` continuation comes due: file `.ai/tasks/validation/maint-03-verification.md` and prove `OBJ-031/C1`-`C5` and the five `MAINT-03` `accepts_when` items at a pinned revision from the task's recorded evidence; only a validator or the maintainer writes the milestone acceptance and the objective's achieved state.
- **Trigger / date:** dispatch when the Tech Lead next runs the queue; if `495` is not dispatched, re-raise at the `MAINT` track review cadence. The `MAINT-03` `review_by` date is set at the first dispatch transition.

## Refusals recorded in this run

- `MAINT-02` as the milestone home is refused: out of scope for `OBJ-026` by statement, criteria, excluded `frontend/` path and the delivery plan's lifecycle boundary.
- A task authored without a registered milestone is refused: `roadmap.py check` would fail `task-milestone`.
- A routine-maintenance task with no objective and no milestone is refused: the obligation has durable criteria, measured thresholds and an acceptance gate, and an unbound task would create a second home for maintenance policy and no gate.
- Frontend container CPU limit, host-side Vite and Docker Compose Watch tasks are refused: the approved requirement rejects the first two and reserves Compose Watch as a fallback with no task now.
- Re-entry: a split of task `495` into a configuration task and a measurement task is refused (one independently executable unit with one oracle; the approved split rationale in the decomposition section above), and a separate verification task is refused (single-task session limit; verification lives inside `495` with the operator's measurements as acceptance evidence and the `MAINT-03` acceptance gate after closure).
- Re-entry: the planner editing `tests/test_roadmap_render.py` or any other `.py` file to re-pin `LIVE_REGION_SHA256` is refused by the session limit; the measured digest is reported to the Tech Lead for the landing commit. No milestone status is written and no objective or task is accepted here.

## Measurement outcome and pending decision (2026-12-17 RECONCILE)

Task [`495`](../../.ai/tasks/done/495-bound-frontend-dev-watch-and-idle-cpu_DONE.yaml) was implemented at `eded8685ab6d0c7be92d1630ce48a7aa79398c58` and closed `done` by `implementor` at `da6be984`. Its closure records `OBJ-031/C2`-`C5` met and `OBJ-031/C1` **not met**; the measured outcome, which is the state of this plan:

| Item | Measured result | Admitted target |
| --- | --- | --- |
| Idle frontend CPU over 120 s, one method, 60 intervals before and 60 after (`/sys/fs/cgroup/cpu.stat` `usage_usec` against `/proc/uptime`) | mean **8.63 %**, P95 **11.59 %**, min 7.07 %, max 13.35 % | mean < 5 %, P95 < 10 % |
| Baseline under the same method (468 watched files) | mean 62.23 %, P95 65.7 %, min 45.46 %, max 66.77 % | — |
| Reduction | **7.2x** on the mean | — |
| Supporting isolation in the same container (Node `process.cpuUsage`, 20 s each) | polling on at 1000 ms 8.87 % (system 7.65 %), polling off 0.46 %, polling at 2000 ms 4.53 % (system 3.39 %) | — |
| HMR, existing-file edit, 20 checks at the 1000 ms interval | 20/20 at <= 1.5 s; mean 930 ms, P95 951 ms | >= 95 % of checks at <= 1.5 s |
| Watched surface | 468 files / 100 directories before, 287 files / 61 directories after; `coverage` no longer watched or in the build context | non-reactive artifacts excluded, Vite inputs kept |

The measured bound is the answer to the operator's caveat that the thresholds had to be confirmed by measurement: at the 1000 ms interval the poll cost on Docker Desktop's Windows FUSE mount is non-linear with the 100 ms baseline and does not reach the admitted target, and a poll slow enough to reach mean 5 % would exceed the HMR target — polling at 2000 ms measures 4.53 % but HMR is already 20/20 at <= 1.5 s only at 1000 ms. The approver's requirement states `Docker Compose Watch` is the reserved standard architectural fallback if the targets are not met and that no separate task for it exists until then; no Compose Watch configuration is enabled and no task for it is authored.

`OBJ-031`'s stored `continuation` was recorded as a `pending_decision` owned by `maintainer`:

- **Question for the owner:** choose between (a) authoring the reserved `Docker Compose Watch` lane, which removes Vite file polling altogether and requires revisiting the approved requirement constraint that environment lifecycle, the Makefile and Worktrunk are not changed, and (b) accepting the measured result as `accepted_as_bound` (mean 8.63 % / P95 11.59 %, 7.2x reduction), which needs an owner-authorised amendment of `OBJ-031/C1`.
- **What the answer unblocks:** the `MAINT-03` acceptance gate and the `OBJ-031/C1` criterion. Nothing is authored, amended, accepted or closed against it, and `OBJ-031`'s criteria, statement, scope and sources are unchanged.
- **Review date:** `2027-01-15`, the `MAINT-03` `review_by` date; the continuity check reports the continuation as overdue after that date, so a silent deferral is visible in `roadmap.py check`.

## Handoff (current)

- **Pending operation:** `plan-tasks` `RECONCILE` (this run) repaired the stale planning state after task `495` closed: it replaced `OBJ-031`'s superseded `acceptance_gate` continuation with the `pending_decision` continuation, retitled and preserved the superseded handoffs, and appended this section. The target of the next planning operation is the objective `OBJ-031` of whichever option the owner rules.
- **Pending decision:** whether to author the reserved `Docker Compose Watch` lane (option a) or to accept the measured bound as `accepted_as_bound` (option b, mean 8.63 % / P95 11.59 %, 7.2x reduction). Owner: `maintainer`. It is recorded verbatim in [Measurement outcome and pending decision](#measurement-outcome-and-pending-decision-2026-12-17-reconcile) and in `OBJ-031`'s `continuation.decision_request`.
- **Exact next action and owner:** `maintainer` rules the pending decision. On option (a) the Tech Lead re-enters `plan-tasks` `EXTEND` or `PLAN` to author the Compose Watch lane under a new objective or an amended `OBJ-031` scope, because the approved requirement's "do not change environment lifecycle, the Makefile or Worktrunk" constraint has to be revisited first; on option (b) the maintainer records an owner-authorised `OBJ-031/C1` amendment of class `weakens` (the authority matrix requires maintainer approval for a weakening), after which the `MAINT-03` acceptance gate is the next stage and a validator or the maintainer files `.ai/tasks/validation/maint-03-verification.md` and proves `OBJ-031/C1`-`C5`.
- **Milestone next stage (owner: `maintainer`):** `MAINT-03` is `in-progress` with no open task, and the `milestone-continuation` warning stays until the milestone row or the task set changes: the check reports it for any `in-progress` milestone with zero open members and does not read an objective continuation, so recording `OBJ-031`'s `pending_decision` does not clear it. The planner writes no milestone status and no milestone row. The maintainer either records the next stage on the `MAINT-03` row (a `status: blocked` with `blocked_by` naming the pending decision) or performs acceptance at the gate; no task is authored merely to silence the warning.
- **Trigger / date:** the owner's ruling; if the ruling has not arrived, re-raise at the `MAINT-03` `review_by` date `2027-01-15`. No runtime scheduler exists, so the owner and this trigger are the handoff.
- **Landing commit (owner: Tech Lead):** re-pin `tests/test_roadmap_render.py` `LIVE_REGION_SHA256` to `41355d138f6efd5bbe462c9bcfdfa22842d0dc26a6901acec5cb3cc5347a3425` in the commit that lands these planning artifacts; `roadmap.py check` stays `0 fail, 49 warn (exit 0)`.

## Refusals recorded on the 2026-12-17 RECONCILE

- Authoring a `Docker Compose Watch` task is refused in this run: the approved requirement reserves Compose Watch with no task until the targets are measured as not met and the owner chooses it; the choice is the recorded `pending_decision`, so nothing is authored against it.
- Amending `OBJ-031/C1` (or any criterion, statement, scope or source) is refused: the ledger accepts a criterion change only as an appended attributed amendment, a weakening needs maintainer approval, and this run is authorised to write the objective `continuation` and this plan only.
- Accepting the measured bound as `accepted_as_bound` is refused: that disposition requires the owner, the exact accepted wording and the report, so it is the content of the pending decision and not a planner write.
- Changing the `MAINT-03` milestone row (`status`, `blocked_by`, `review_by`) or accepting the milestone is refused: the planner writes no milestone status, and acceptance belongs to a validator or the maintainer at a gate.
- Editing tests, code or documentation to re-pin `LIVE_REGION_SHA256` or to record the outcome is refused: the planner edits no `.py` file and no product file; the measured digest is reported to the Tech Lead for the landing commit.
- Re-authoring or reopening task `495` is refused: its closure carries the completed work and its recorded `OBJ-031/C1` shortfall; the remaining work is an owner decision, not a defect in the delivered task.
