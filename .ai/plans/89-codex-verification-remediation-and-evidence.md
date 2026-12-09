# 89 — Codex verification remediation and runtime evidence completion

## Header

| Field | Value |
| --- | --- |
| Plan | 89 |
| Worktree / revision | `C:\py_dev\mkobi\.worktrees\clever-nebula` · `worktree/mkobi-clever-nebula-42238540` · base revision **`4748faca`** (clean tree at authoring; one pre-existing untracked probe, see B8) |
| Milestone | **None.** This is **not milestone work**: it adds no `.ai/roadmap.yaml` row, claims no `accepts_when`, and serves no registered track. It repairs the evidence and metadata layer that the six Codex verification tasks stand on. |
| Scope owner | Tech Lead (this batch); the six tasks' acceptance stays with Codex `verification_owner` |
| Inputs (read, not restated) | `.ai/tmp/89-audit.md` (D1–D14, runtime prerequisites, risks) · `.ai/tasks/validation/codex-verification-prep-2026-12-09.md` · `.ai/tasks/todo/{210,216,309,314,315,316}-*.yaml` · `.ai/tasks/todo/318-cover-container-upload-residence.yaml` · `.ai/tasks/todo/282-validate-joint-ingestion-release.yaml` · `.ai/plans/85-multi-task-batch-210-252.md` · `.ai/plans/codex/78-dependency-upgrade-roadmap.md` · `.ai/research/{216,307,313}-*.md` |
| Authoring contract | [development-process.md › Plan authoring](../../docs/00-overview/development-process.md#plan-authoring) |

This plan carries no task status and no milestone state. Task state lives only in the task files; milestone state only in `.ai/roadmap.yaml`. The log in §6 records **block execution events and commits**, never per-task status.

## 0. What this plan does and does not do

**Does.** Fixes every confirmed defect from the 89 audit that is fixable inside this worktree, and completes every runtime evidence gap that the owned live stack can actually produce. Rendered and exported captures are taken through the live SPA (`http://127.0.0.1:26870`, bundle `assets/index-BanS2nhd.js`) driven by `agent-browser` / the in-app browser.

**Does not.**

- **D6 is rejected as speculative and out of scope.** The `package_only` seeding mode in `tests/dashboard_packages/theiss_v2_browser_targets.py` (`_prepare`/`populate`), the non-optional `Targets.v1`, and the frozen `presentation-handoff/v1` `retained_v1` field stay untouched. The audit's own risk row calls it high risk; a wrong edit makes the stage assert a V1 dashboard that does not exist. No rendered evidence in this plan depends on the theiss_v2 browser stage.
- **Task 210's hosted pilot stays maintainer-owned.** No block may weaken, simulate, or claim a hosted run receipt.
- **Plan 11 capacity evidence stays external.** Task 282's joint-stack gate is not weakened.
- **No acceptance criterion of 210, 216, 309, 314, 315, 316, 318 or 282 is changed.** Only `prepared_evidence` content and factual metadata are corrected.
- **D3 (48 done-queue files with `status: pending`) is dispositioned, not swept.** The convention may be intentional (implementation delivered, verification pending). B7 records that vocabulary explicitly; no status sweep is authorised here. `roadmap-check`'s 48 warnings stay tolerated at exit 0.

## 1. Runtime facts this plan relies on (verified at `4748faca`)

| Fact | Value |
| --- | --- |
| Live target | project `mkobi-codex-6728938-live`; `app`/`rq-worker` `mkobi/{app,rq-worker}:head-c3fd81b9` healthy, `db` `postgres:19-bookworm`, `redis` `redis:8.2-alpine`; loopback `26870`/`26871` |
| Re-provision | bind mounts repointed to **this** worktree's `frontend/dist` and to `…\.ai\tmp\validate-impl\6728938-codex-queue\live.redis.password`; SPA restored (`/login` 200, `assets/index-BanS2nhd.js`) |
| Login | `POST /api/v1/auth/login` requires `email` (not `username`); 5 attempts per identifier per 300 s, a success consumes one → **a cached token is mandatory** |
| Fixture | dashboard `c99367a3-46d2-40b7-9642-a679a4a5170b`, batch `f6bc5419-b7c5-45dc-af23-7e3a471eb451` `completed` 7/7, 1,523,149 `aggregated_data` rows, 11 graphs, package `theiss 2.0.0` rev 1, `alembic 000000000009`; vocabulary audience 7 / category 6 / period 428 / profile-year 2024–2026 |
| 308 index | `idx_aggregated_data_dashboard_graph_date` on `aggregated_data (dashboard_id, graph_id, (dims ->> 'date'))` |
| Worktree gates already re-run | `.ai/tmp/evidence-89/gates.log` (314 → 199/2, 316 → 221/3, lint 0, 315 → 186/3), `.ai/tmp/evidence-89/backend-gates.log` (309 selection 66 passed) |
| Existing evidence inputs | `.ai/tmp/evidence-89/`: `314-palettes.json`, `315-structure-2025.json`, `mkobi-g11-2025.png` + `mkobi-g11-2025.snapshot.json`, `extract-png-itxt.mjs`, `probe-options.ps1`, `probe-structure.ps1`, `.token`, `live.override.yml` — a snapshot at authoring; capture was already underway, so any newer file in that directory is an input too (index it, do not re-capture) |
| `roadmap-check` | `0 fail, 48 warn (exit 0)` |

`.ai/tmp/**` is git-ignored. It is regeneration material for a verifier, never committed evidence.

## 2. Block graph and dispatch order

```
B1 ─┬─ B2 ─┐
    ├─ B3 ─┤
    ├─ B4 ─┼─ B7 ── B8
    ├─ B5 ─┤
    └─ B6 ─┘
```

| Forced serialisation | Why |
| --- | --- |
| B1 before B7 | Both edit the six task files' `prepared_evidence`. B1 corrects facts (`local_prerequisites`, `remaining_verification`, `runtime_target.note`, `runner`), B7 appends the evidence index and rewrites the report. One owner at a time on the same keys. |
| B4, B5, B6 strictly sequential | One live stack, one database, one login budget, one measurement slot. They must never run concurrently (see R2). |
| B5 last among the evidence blocks | It dumps and clones the live database; running it while B4/B6 hammer the same DB contaminates both the timings and the dump. |
| B7 after B4–B6 | It may index only files that exist. |

Dispatch order: **B1 → B2 → B3 → B4 → B6 → B5 → B7 → B8**. B2/B3 are independent of the runtime lane and may run while B4 waits for a slot, but never in the same commit.

## 3. Blocks

### B1 — Plan 78 and task-metadata reconciliation (D1, D2, D4, D5, D8, D9, D11, D12, D13)

**Objective.** Remove every dead path and every refuted number from the dependency roadmap, the six `prepared_evidence` blocks, and the draft report, without relaxing a single acceptance criterion.

**Files / units.**

1. `.ai/plans/codex/78-dependency-upgrade-roadmap.md` — 13 relative links resolve to nothing at `4748faca` (verified by resolving each `](../../…)` target). Repair each by symbol, not by line:

| Link subject | Target today | Disposition |
| --- | --- | --- |
| M02 207 row | `tasks/done/207-…_DONE.yaml` | repoint to `../../research/207-dependency-and-toolchain-compatibility.md` (exists) |
| M02 169 row | `tasks/done/169-…_DONE.yaml` | unlink; name commit `28ad617c` as the proving deletion |
| M03 234 row | `tasks/done/234-…_DONE.yaml` | repoint to `../85-multi-task-batch-210-252.md` (234 acceptance row, `7220a69e`) |
| M03 251 row | `tasks/todo/251-…yaml` | repoint to `../../tasks/done/251-…_DONE.yaml`; replace "Reopened, ready for DeepSeek" with the accepted-at-`233d619c` fact |
| M04 236 row | `tasks/done/236-…_DONE.yaml` | repoint to `../../research/236-nginx-edge-qualification/qualification.md` |
| M04 237 row | `tasks/todo/237-…yaml` | unlink; name commit `c923065c` (its own implementing commit deleted the file) |
| M05 239 row | `tasks/done/239-…_DONE.yaml` | repoint to `../../research/249-polars-2-2-0-adoption.md` |
| M05 249 row | `tasks/done/249-…_DONE.yaml` | repoint to `../../research/249-polars-2-2-0-adoption.md` |
| M06 240/241/242/243 rows | four `tasks/done/…_DONE.yaml` | unlink each; name commit `28ad617c` |
| M06 250 row | `tasks/todo/250-…yaml` | unlink; name `49e0f6cc` and plan 85's 250 acceptance entry |

Keep the acceptance prose intact — the claims were never wrong, only the pointers.

2. `.ai/tasks/todo/216-…yaml` — rewrite `remaining_verification.reason` to the current state (populated 7-archive PG19 dashboard exists; republishing is not the first step; the matched campaign is open). Keep the "11 aggregate rows / no populated dashboard" fact as a **dated historical note**, not a live claim. Fold `prepared_evidence.supersedes` into it. Add one line to `prepared_evidence` naming `.ai/research/216-theiss-dashboard-read-and-filter-verification.md` and its `f60425aa` resolution, so no verifier re-opens the already-fixed search defect (D11). Note that `f60425aa` is a docs commit recording the 215 acceptance, not the implementation commit.

3. `.ai/tasks/todo/210-…yaml` — `local_prerequisites`: cite the surviving 234 acceptance record (plan 85's 234 row, commit `7220a69e`, check name `ci / ci-config`) instead of the missing done file. `workflow_under_test.runner`: "ubuntu-24.04 for 5 jobs; `ci-host-contracts` runs on `windows-latest`" (D8; the other five job facts check out). Leave `blockers.hosted_ci_inputs` and both acceptance criteria byte-identical.

4. `.ai/tasks/todo/316-…yaml` — replace the "55 rows / 55 ISO weeks" claim in `runtime_target.note` with the reproducible measurement: `weekly-brand-comparison` returns `complete`, `true_row_count 334`, 32 groups, **39 distinct ISO weeks** for the first audience, and **43** is the audience maximum over the 7 audiences; 130 weeks remain unobtainable from this fixture.

5. `.ai/tasks/todo/{314,315,316}-…yaml` — `fe-test-fast` reference range corrected from `Makefile.ps1:2186-2226` to the function `Invoke-FeTestFast` (`Makefile.ps1:2202-2218`) plus its dispatch entry (`:4272`) (D13).

6. `.ai/tasks/validation/codex-verification-prep-2026-12-09.md` — minimal factual corrections so no commit leaves a refuted claim standing: header worktree/identity corrected to this worktree and `mkobi-clever-nebula-42238540`; §9 line count corrected from "320" to **340 task-file lines** (+238 report = 578 total, 0 deleted; `git show --stat 4748faca`); §5's per-arm table (`168/135` rows, `4.164 s/3.863 s`, "ratio weeks 27/9") removed and replaced by "method only, campaign owned by B4"; §10 replaced by a statement that the `lucky-otter` artefacts are unrecoverable (`.gitignore:273` is `.ai/tmp/*`, no worktree, no volume) and that §8's commands reproduce here.

**Constraints.** Docs and YAML values only. No task file changes `status`, `validate_gate`, `depends_on`, `blocked_by`, `acceptance_criteria`, `pass_criteria` or `failure_action`. No link may be repointed to a file that does not exist at `4748faca`. Do not re-derive 234's acceptance from `ci.yml`.

**Mode.** Evidence-first: prove each repaired link resolves with a scripted check over the file's `](../../…)` targets, and record the pre-fix list (13 targets) beside the post-fix list (0).

**Acceptance gate.** Every relative link in plan 78 resolves to an existing file, or is unlinked with the proving commit named; `roadmap-check` exits 0 with no new FAIL; the 13 pre-fix targets are listed in the commit body or the block note; `git diff` touches only the seven named files.

**Owner.** docs-specialist.

**Rollback.** `git revert <commit>`; nothing else depends on it.

---

### B2 — `Initialize-RedisSecrets` file-vs-directory guard (D7)

**Objective.** A directory where `docker/secrets/{,test_}redis_password` or `docker/secrets/{,test-}redis.conf` is expected must produce a precise, actionable failure instead of `UnauthorizedAccessException: Access to the path … is denied`, and must never be silently deleted.

**Files / units.**

- `Makefile.ps1` · `Initialize-RedisSecrets` (target `dev`|`test`). Behaviour:
  - password path missing **or** present as an empty/whitespace regular file → generate via `New-StackSecret` and write (unchanged);
  - password path present as a **regular file** with content → reuse the trimmed value (unchanged);
  - password path present as a **container** → fail with a message naming the full path and the remedy (the bind-mount source is missing and Docker materialised a directory; remove the directory and re-run), and write nothing;
  - config path present as a **container** → same class of precise failure before `WriteAllText`.
  - No `Remove-Item` anywhere in this function.
- New `tests/test_makefile_redis_secrets.py` following `tests/test_makefile_env_provisioning.py`: its own `_slice_block`/`_run_pwsh`, a harness that pins `$CheckoutRoot` to a `tmp_path` and slices `New-StackSecret` and `Initialize-RedisSecrets` by function boundary (`("function New-StackSecret", "\nfunction Initialize-RedisSecrets")`, `("function Initialize-RedisSecrets", "\n# Run a redis-cli subcommand")`), with the same `pytest.mark.skipif(shutil.which("pwsh") is None, …)` guard.

**Constraints.** `-PathType Leaf` is already the house pattern in this script; use it rather than new abstractions. Do not change the secret format, the generated `redis.conf` body, the `ValidateSet`, or any caller. Do not add Pester.

**Mode.** Tests-first. Four cases: (a) missing → secret generated, 64 lowercase hex chars, config carries `requirepass <secret>`; (b) empty file → same; (c) **directory at the password path** → non-zero exit, message names the path, no file written, the directory still exists; (d) regular file → value reused verbatim. Case (c) must be **red before the fix** — today it exits on `UnauthorizedAccessException` with "Access to the path … is denied", so the test asserts the precise message and fails first. Record the red run, then green.

**Acceptance gate.** Red recorded for case (c) with the pre-fix error text; green for all four after; `tests/test_makefile_{env_provisioning,dev_env_guard,backup_sets,backup_target,test_shadow,worktree_isolation,worktree_provisioning}.py` still pass in the container lane; no directory is ever deleted by the function.

**Owner.** implementor.

**Rollback.** `git revert <commit>` — one function body plus one new test module; no data or config shape changes.

---

### B3 — Task 318 test-only module (D14)

**Objective.** Author `tests/test_container_legacy_upload_residence.py` and prove it can fail, satisfying task 318's six acceptance criteria without touching production code or the harness.

**Files / units.** `tests/test_container_legacy_upload_residence.py` only, with the five symbols the task names: `configured_container_root` (fixture), `test_legacy_upload_resolves_under_the_configured_users_segment`, `test_api_final_path_is_readable_by_the_rq_worker`, `test_platformdirs_user_cache_dir_is_never_called`, `test_residence_leaves_the_platformdirs_cache_base_untouched`.

- Fixture mirrors `tests/test_file_utils.py::configured_root`: `monkeypatch.setattr("mkobi.config.get_config", lambda: settings)` with `settings.upload.temp_dir` a per-test directory. No session-wide mask, no `tests/conftest.py` edit.
- Residence equality expressed through `resolve_user_temp_dir`, `USERS_SEGMENT` and `get_user_temp_dir` — never a repeated path literal.
- Worker readability: a separate open of the recorded final path resolved from the configured root, bytes equal to the payload; the non-root assumption recorded as a comment.
- platformdirs independence: a per-test patch makes `platformdirs.user_cache_dir` raise; containment asserted against the session mask's base (`TEST_RUN_ROOT / "cache"`); a before/after snapshot of `platformdirs.user_cache_dir("mkobi", appauthor=False)` shows no new entry.

**Constraints.** Test-only. No production file, no new pytest marker, no `tests/conftest.py` change. The host lane cannot collect the module (import graph reaches libmagic) — run it through `test-select`, never host pytest. If the residence does not hold in the container shape, stop and report it as a defect of task 279 rather than weakening the assertion.

**Mode.** Tests-first, red then green. Red run: a one-off patch repointing `mkobi.utils.file_utils._configured_users_root` at the legacy platformdirs base, `.\Makefile.ps1 test-select tests/test_container_legacy_upload_residence.py -q`, record the failing assertion (residence, not import/fixture), then **revert the patch**.

**Acceptance gate.** Criteria 1–6 of task 318, with the artefacts the task names: the `test-select` tail with exit 0 and the passed count; the two assertion bodies; clause-by-clause criterion 4 evidence including both snapshots; the red-run command, wrong residence and failing assertion; `git show --stat` listing only the module.

**Owner.** implementor.

**Rollback.** `git revert <commit>`; the module is additive and collected only by the container lane.

---

### B4 — Runtime evidence for task 216 (browser scenarios + matched timing campaign)

**Objective.** Produce the browser and timing evidence task 216 still lacks, on the owned live stack, and record explicitly what cannot be produced.

**Files / units.** All artefacts under `.ai/tmp/evidence-89/216-*` (JSON/PNG/log + a short `216-scenarios.md`). Inputs reused, not re-derived: `.token`, `probe-options.ps1`, `probe-structure.ps1`, `live.override.yml`.

Scenarios, each with the exact steps, the observed result, and a screenshot or JSON capture:

1. **Multi-select categories and brands** — ≥2 checked options in each control, stable labels, search and paging through the vocabulary (100-value pages, true count in `total_values`), `pkg.<dashboard_id>.<control>` naming.
2. **Single-audience prompt** — the fixture has 7 audiences, so this criterion is **not satisfiable here**. Record it as blocked with the reason and the exact fixture needed. Do not simulate it.
3. **Saved audience** — valid saved selection opens automatically; invalid/stale saved selection waits for an explicit choice and Apply. If no saved selection can be created on this target without mutating shared state, record blocked.
4. **Empty state** — create a disposable dashboard with no publication on the owned target and capture the empty state; if the target refuses, record blocked with the response.
5. **Controlled chart failure + Retry** — prefer a live fault (stop/deny one upstream for the duration); if none can be induced without destabilising the stack, take the capture from the focused test surface and label it **reproduced, not measured**.
6. **Export/summary consistency** — summary totals and the exported artifact agree with the accepted package-query response for the same snapshot.
7. **Request-count reconciliation** — rapid edits, repeated Apply, stale responses: count actual requests per interaction sequence and compare against the 215 test expectations. The pre-215 "before" arm **cannot be executed at HEAD** without reverting 215; use the task 214 timings as explicitly labelled historical context and say so. Never fabricate a before arm.

**Timing campaign.** One fixture, one cache condition, three samples per scenario, sequential: record request count, first-chart time, full-dashboard time, **median and range** per scenario. State the cache condition and whether the run was warm or cold. The single warm samples in the current report (`4.164 s / 3.863 s`) are replaced by this campaign.

**Constraints.** Login budget: reuse `.ai/tmp/evidence-89/.token`; clearing `login:*` in the owned Redis is permitted only if recorded. Never stop, rebuild or reuse the shared `mkobi` / `mkobi-test` projects. Do not re-upload the 35-archive inventory (a 7-archive fixture is the available one).

**Mode.** Evidence-first. Each scenario is `measured` / `reproduced` / `blocked` — never "assumed".

**Acceptance gate.** Every scenario above has an artefact or a blocked record naming the missing fixture; the campaign has three samples per reported scenario with median and range; request counts are stated per interaction; `216-scenarios.md` indexes every file it cites and every file it cites exists.

**Owner.** implementor (browser via `agent-browser`).

**Rollback.** `.ai/tmp` is git-ignored: delete the artefacts and revert the B7 report/task-file references. No target mutation is committed; the disposable dashboard created for the empty state is deleted and its id recorded.

---

### B5 — Paired arms for task 309 (storage grain threshold)

**Objective.** Measure the task 307 §8 threshold on a disposable PostgreSQL 19 baseline that differs from the live target only by the task 308 index, without mutating the live target.

**Files / units.** `.ai/tmp/evidence-89/309-*` (`dump.log`, `arms.json`, `explain-*.json`, `migration.log`, `309-arms.md`).

1. **Baseline target.** `pg_dump` (read-only, custom format) from `mkobi-codex-6728938-live-db-1`, restore into a disposable project (`mkobi-309-baseline`, `postgres:19-bookworm`) — or copy the volume if the dump proves lossy. Verify: same dashboard id, batch id, `aggregated_data` count 1,523,149, `alembic_version 000000000009`. Then `DROP INDEX IF EXISTS idx_aggregated_data_dashboard_graph_date` on the copy only. Record that the copy is therefore schema-state-divergent from its own `alembic_version`, deliberately.
2. **Arms.** Baseline (no index) vs shipped (index). Same fixture, same audience/category/year, same emitted SQL: capture the SQL the service actually sends (query compiler or statement log), then run `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)` on both arms, sequentially, three samples each.
3. **Threshold arms to report** (verbatim from 307 §8 as restated in 309): clipped to ≤2 months → (a) zero shared-block disk reads, (b) ≥50 % lower median execution time, (c) row-count parity unchanged at 1e-6; full-span → identical plan and shared-block count, timing within ±10 %.
4. **Counts and bytes.** Row counts and `pg_total_relation_size('aggregated_data')` plus index relation sizes per arm.
5. **Revision reads, failure, recovery.** Read published revision 1 on the copy; attempt `alembic upgrade head` on the index-less populated copy and expect `DateIndexRequiresOutOfBandBuild` (deliberate failure), then run the documented out-of-band `CREATE INDEX CONCURRENTLY` and re-upgrade (recovery). `alembic downgrade`/rollback if feasible; otherwise record the exact remaining external step.
6. **Live target integrity.** Before/after checks: live index present, row count unchanged, no writes issued by this block.

**Constraints.** Never `DROP INDEX`, migrate or write on `mkobi-codex-6728938-live-*`. Sequential runs only. No independent 11-chart value oracle exists for a grain change (307 states it) — do not present `theiss_v2_value_oracle.py` as the gate; reconcile chart results against the accepted package-query response instead.

**Mode.** Evidence-first; each arm labelled `measured`.

**Acceptance gate.** Paired arms on comparable targets, same fixture, sequential; all three clipped-threshold clauses and both full-span clauses reported with numbers or an explicit "not met"; row counts and storage bytes per arm; the deliberate failure and its recovery recorded or the exact external step named; live target unchanged.

**Owner.** implementor.

**Rollback.** Drop the `mkobi-309-baseline` project, containers and volume; `.ai/tmp` artefacts are git-ignored.

---

### B6 — Rendered and exported evidence for 314, 315, 316

**Objective.** Close the render/export gaps of the three per-task verification tasks through the live SPA and, where the live fixture cannot supply the data, a documented host render.

**Already captured — treat as inputs, do not redo.** `.ai/tmp/evidence-89/314-palettes.json` (all five palettes, G01 legend fills, neighbour duplicates none); `.ai/tmp/evidence-89/mkobi-g11-2025.png` + `mkobi-g11-2025.snapshot.json` (`structure_year: 2025`, G11 `complete`, 24,793/24,793 facts, 138 rated weeks); `.ai/tmp/evidence-89/315-structure-2025.json` (structure-only response). This list is a snapshot taken at authoring; capture was already in progress, so **list the directory first** and treat every existing artefact as an input. Re-capture only what the acceptance gate below shows to be missing or stale.

**314 — gaps to fill** (`.ai/tmp/evidence-89/314-*`):

- `swatch == fill` per palette: read the legend swatch path fill **and** the matching trace's marker colour from the same rendered figure, for all five palettes.
- A real **PNG and PDF export of the same snapshot** from the live SPA; inspect with `pdfinfo`/`pdftoppm` (Poppler 26.09.0 present) and confirm the exported legend preserves neighbour-distinct fills; extract the embedded snapshot with `extract-png-itxt.mjs` and require it to equal the captured one.
- A **second real category** (vocabulary has 6): capture legend order and fills, and confirm neighbour distinctness holds there too.
- **Totals under colour change**: stack totals identical between two palettes on the same snapshot.

**315 — gaps to fill** (`.ai/tmp/evidence-89/315-*`):

- **Year switch with a dirty main filter**: change the profile year while a main filter edit is unapplied; record that the request is structure-only and carries the *applied* scope, and that the draft survives. Capture the request count and payload.
- **Apply then Discard**: request counts for both, and the resulting scopes.
- **Invalid year and stale response**: cite the focused tests (`ManagedDashboardView.test.tsx` invalid-year prune and superseded-response cases) as `reproduced`; do not invent a live equivalent.
- **Exported scatter equals visible scatter**: compare the PNG snapshot's G11 facts/weeks with the accepted visible structure response; the `structure_year` round-trip is already in the PNG snapshot — state it as captured, and add the visible-side numbers.

**316 — gaps to fill** (`.ai/tmp/evidence-89/316-*`):

- The live fixture supplies at most 43 ISO weeks, so the **130-week `denseWeeks` fixture can only be rendered on the host**. Render it at **1838 px** and **390 px**; record visible tick counts (expect 65 at 1838, 7 at 390), pixel overlap/clipping (313 measured 6.83 px autoranged, 9.20 px pinned) and narrow page overflow.
- **PNG-960 count** (expect 26) and a real export artifact.
- The probe page that exists as untracked `frontend/evidence-316.html` is **not committable**: move it to `.ai/tmp/evidence-89/316-probe.html`, copy it back into `frontend/` only for the capture run, then delete it from `frontend/`. The committed tree gains no probe file.
- `TZ=America/New_York` stays out: that belongs to the task 310 gate.

**Constraints.** No production, palette, axis or storage code changes. The theiss_v2 browser stage is not used (D6 rejected). Every host render is labelled **host-rendered**, never presented as a live-dashboard capture.

**Mode.** Evidence-first; each capture labelled `measured` (live), `host-rendered`, or `reproduced` (test surface).

**Acceptance gate.** 314: five palettes with neighbour-distinct fills and `swatch == fill`, one real PNG and one real PDF of the same snapshot, a second real category, totals preserved. 315: year switch with dirty draft captured, Apply/Discard counts, invalid year and stale response cited from tests, exported `structure_year` and visible/export scatter equality. 316: 130-week fixture at 1838 and 390 with tick counts, overlap/clipping/overflow measurements, PNG-960 count, real export artifact. Every cited file exists; `git status` clean of probe files.

**Owner.** implementor (browser via `agent-browser`).

**Rollback.** `.ai/tmp` is git-ignored; delete artefacts. The only tree-level effect is the removal of the untracked probe, which B8 verifies.

---

### B7 — Authoritative evidence report rewrite

**Objective.** One report that a verifier can trust without archaeology: every path exists in this worktree, every number is reproducible, and every unproduced prerequisite is named with its owner.

**Files / units.** Rewrite `.ai/tasks/validation/codex-verification-prep-2026-12-09.md` **in place** (same path) with a revision-history header naming the `4748faca` draft it replaces. In-place is chosen because all six `prepared_evidence.report` links and commit `4748faca` point at this path; a successor path would either leave a dead pointer or force six link edits for no gain. Git history keeps the draft.

Required content:

1. **Header** — this worktree, `mkobi-clever-nebula-42238540`, base `4748faca`, and the runtime re-provision: bind mounts repointed to this worktree, SPA restored (`/login` 200, `assets/index-BanS2nhd.js`). State that the `lucky-otter` artefacts (`frontend-gates.md`, `backend-gates.md`, `harness.md`, `static-contracts.md`, `head-package-query.json`, `head-read.ps1`, `live-head.override.json`, `.token`) are **unrecoverable**, and that §8's commands reproduce here.
2. **Gate results** — from `.ai/tmp/evidence-89/gates.log` and `backend-gates.log` at this revision, with the case-insensitive-substring note for the 315 selection (3 files / 186 tests) preserved.
3. **Corrected numbers** — 340 task-file lines (+238 report = 578, 0 deleted); task 316's weekly fact = 334 rows / 32 groups / **39 ISO weeks** (43 audience maximum); runner split = 5 jobs on `ubuntu-24.04`, `ci-host-contracts` on `windows-latest`; no per-arm seconds or row counts from the old §5 (method only; the campaign lives in the B4 artefact).
4. **D1–D14 disposition table** — one row per finding with its disposition (`fixed here` / `recorded` / `rejected as speculative` / `external`), the file or commit that proves it, and its class. D3's vocabulary statement ("accepted" = implementation delivered, verification pending; 48 warnings tolerated) belongs here. D6's rejection with the reason and its evidence anchors belongs here.
5. **Evidence index** — only files that exist in this worktree, each labelled `measured` / `host-rendered` / `reproduced` / `static`, each pointing into `.ai/tmp/evidence-89/`.
6. **External prerequisites, unchanged and unweakened** — 210's maintainer hosted pilot (passing + controlled failing receipt, tested SHA, observed check names, branch-rule evidence, `GH_READ_TOKEN` path); plan 11's capacity measurement for 282; 282's live constrained-volume joint stack. Each with owner and the exact missing input.
7. **Task-file wiring** — append to each of the six `prepared_evidence` blocks an `evidence_files` list naming that task's artefacts and the report path; do not touch their criteria.

**Constraints.** No claim without a committed command or an existing `.ai/tmp` file. Distinguish measured from reproduced from static everywhere. Do not re-state the milestone lifecycle or copy the task lifecycle — link the contract.

**Mode.** Evidence-first: the index is generated by listing the directory and verifying each path before writing it.

**Acceptance gate.** No dead path in the report (scripted resolution of every relative path and every `.ai/tmp` reference); every claim traceable to a committed command or an existing file; the six `prepared_evidence` blocks link the report and their own evidence files; D1–D14 all appear exactly once; no acceptance criterion changed.

**Owner.** docs-specialist.

**Rollback.** `git revert <commit>` restores the draft; evidence files are unaffected.

---

### B8 — Independent validation and Tech Lead acceptance

**Objective.** Prove the batch delivered only what it promised, and leave the tree clean.

**Checks.**

- Independent validator over the whole diff: B1's seven files, B2's two, B3's one, B7's seven (report + six task files). Any unrelated hunk is a blocker.
- `.\Makefile.ps1 roadmap-check` → exit 0; no new FAIL; warning count unchanged at 48 (a change means a status was swept, which is out of scope).
- `git status --porcelain` → empty; `frontend/evidence-316.html` gone; no probe file in `frontend/`; no `.ai/tmp` file staged.
- Re-run the B2 and B3 gates in the container lane; confirm the six verification tasks' criteria are byte-identical to `4748faca` (`git diff` over their `acceptance_criteria`/`pass_criteria`/`verification_steps`).
- Task 318 move decision: on Tech Lead acceptance, move `318-…yaml` to `done/318-…_DONE.yaml` with `status: done`, `validate_gate: pending` and an `acceptance_note` naming the evidence and the still-open Codex verification gate, in its own commit. If acceptance is withheld, the file stays in `todo/` unchanged.

**Owner.** validator, then tech-lead.

**Rollback.** The verdict is a report; no tree effect beyond the 318 move.

## 4. Commit strategy

One conventional commit per block; explicit paths only; **never `git add -A`** (sibling worktrees and untracked task files exist in this repository). `.ai/tmp/**` is never staged. A task file moves only where that task's own state changes — the six verification tasks do **not** move in this plan.

| Block | Suggested subject | Staged paths |
| --- | --- | --- |
| B1 | `docs(plans): repair dead links and correct stale verification metadata (no milestone)` | `.ai/plans/codex/78-dependency-upgrade-roadmap.md`, `.ai/tasks/todo/{210,216,314,315,316}-*.yaml`, `.ai/tasks/validation/codex-verification-prep-2026-12-09.md` |
| B2 | `fix(tooling): reject a directory at the redis secret paths (no milestone)` | `Makefile.ps1`, `tests/test_makefile_redis_secrets.py` |
| B3 | `test(uploads): cover the container per-user upload residence (task 318)` | `tests/test_container_legacy_upload_residence.py` |
| B4 | `docs(evidence): capture the task 216 browser and timing campaign (no milestone)` | report/task-file appends only if B4 closes a `not_yet_evidenced` item early; otherwise nothing but `.ai/tmp` (uncommitted) |
| B5 | `docs(evidence): record the task 309 paired storage-grain arms (no milestone)` | as B4 |
| B6 | `docs(evidence): record the task 314/315/316 rendered captures (no milestone)` | as B4, plus the removal of the untracked probe if it is tracked |
| B7 | `docs(evidence): rewrite the Codex verification-prep report with live evidence (no milestone)` | the report + the six task files |
| B8 | `chore(tasks): accept task 318 (task 318)` | the 318 move only, if accepted |

Blocks B4–B6 produce git-ignored artefacts; their commits, if any, carry only the report/task-file references that B7 then rewrites. If a block produces no committable change, it records its result in the §6 log and commits nothing — a commit with no tree effect is worse than no commit.

## 5. Risk register

| # | Risk | Evidence / trigger | Mitigation | Owner |
| --- | --- | --- | --- | --- |
| R1 | Login budget exhausted (5 per identifier per 300 s; a success consumes one) | observed 429 twice during the audit | reuse `.ai/tmp/evidence-89/.token`; clear `login:*` only on the owned target and record it | B4/B5/B6 |
| R2 | Concurrent runs contaminate timings or the DB dump | one live stack, one DB, one login budget | B4 → B6 → B5 strictly sequential; never touch shared `mkobi` / `mkobi-test` projects | Tech Lead |
| R3 | The 309 baseline copy is not comparable | dump/restore can lose sequences or TOAST layout | verify dashboard/batch ids, 1,523,149 rows and `alembic 000000000009` before measuring; the copy differs from the live target **only** by the dropped index, and that divergence is recorded | B5 |
| R4 | Timing noise (repeat runs differ >2× in the audit) | measured | three samples per arm, median and range, same session and cache condition, sequential | B5, B4 |
| R5 | The 316 130-week fixture is presented as live data | live fixture supplies ≤43 ISO weeks | label every 316 capture `host-rendered`; never claim a live-dashboard source | B6 |
| R6 | The report rewrite loses the audit trail | in-place rewrite of a committed file | revision-history header naming the `4748faca` draft; git history is the archive | B7 |
| R7 | B1 and B7 collide on the six task files | both edit `prepared_evidence` | B1 first and exclusively; B7 appends `evidence_files` only; one owner at a time | Tech Lead |
| R8 | Probe files leak into the tree | untracked `frontend/evidence-316.html` already exists | move to `.ai/tmp/evidence-89/316-probe.html`; delete the copy after capture; B8 asserts an empty `git status` | B6, B8 |
| R9 | A fabricated "before" timing arm for 216 | the pre-215 behaviour is not runnable at HEAD | forbid it; 214's timings are labelled historical; the campaign reports the current arm plus request-count reduction against the 215 test expectations | B4 |
| R10 | D6 scope creep (package-only seeding) | audit calls it high risk; it moves a frozen handoff schema | explicitly rejected in §0; no block touches `theiss_v2_browser_targets.py` or the handoff artifact | Tech Lead |
| R11 | A repaired plan 78 link points at another missing file | 13 of 13 current targets are missing | every new target verified to exist at `4748faca` before the commit; otherwise unlink with the proving commit | B1 |
| R12 | The 318 red-run patch is committed | one-off `_configured_users_root` patch | revert before commit; `git show --stat` must list the module only; B8 re-checks | B3 |
| R13 | The Redis-secrets test silently skips | host without `pwsh` | same `skipif` idiom as the existing Makefile tests; the container lane and CI supply `pwsh` | B2 |
| R14 | A status sweep "fixes" the 48 done-status warnings | tempting while editing task files | no `status`/`validate_gate` edit is permitted; warning count must stay 48 | B1, B8 |
| R15 | 210 or plan 11 evidence is softened to look complete | both are external | §0 and B7 §6 fix the wording; B8 re-reads the six tasks' criteria for byte equality | Tech Lead |

## 6. Living status log (append-only)

Block execution events and commits only. Task status lives in the task files; milestone state in `.ai/roadmap.yaml`.

| Date | Block | Event | Commit | Notes |
| --- | --- | --- | --- | --- |
| 2026-12-09 | 89 | plan authored; base `4748faca`; blocks B1–B8 fixed; D6 rejected as speculative; D3 dispositioned, not swept | — | inputs: `.ai/tmp/89-audit.md`, six `prepared_evidence` blocks, plan 85, plan 78 |
| 2026-12-09 | pre-flight | live target healthy after bind-mount re-provision (`/login` 200, `assets/index-BanS2nhd.js`); gates re-run at `4748faca` in `.ai/tmp/evidence-89/{gates,backend-gates}.log` | — | 199/2, 221/3, 186/3, lint 0, 309 selection 66 |
| 2026-12-09 | B4 | 216 campaign captured: request-count reconciliation (draft edits = options-only, Apply = 2 chart requests), multi-select categories/brands, year-dirty draft, Discard 0 requests, three-sample timing (6 scenarios), export/summary totals 865/5032/9406 = API response; single-audience/empty/saved audience recorded blocked, failure/retry reproduced | — | `216-scenarios.md`, `216-timing.json`, `216-export-consistency.json`; pre-215 arm not fabricated |
| 2026-12-09 | B5 | 309 paired arms on a disposable PG19 clone with the 308 index dropped/created: clipped median 17.548 → 7.791 ms (−55.6 %), row parity identical, storage +11.24 MiB; full-span plan identical, +3.9 % timing, blocks 5,532→5,550 recorded; deliberate `DateIndexRequiresOutOfBandBuild` + out-of-band recovery to 009 | — | `309-arms.md`, `309-arms.json`; live target unchanged |
| 2026-12-09 | B6 | 314 all five palettes neighbour-distinct + swatch==fill + pooled Others + totals preserved + real PNG/PDF; 315 dirty-year switch, Apply (2)/Discard (0), G11 visible=response, PNG `structure_year` 2025; 316 host-rendered 65/7/26 ticks at 1838/390/960, 0 overlaps/clipping/overflow, real PNG-960 | — | `314-rendered.md`, `315-scenarios.md`, `316-rendered.md`; host render labelled |
| 2026-12-09 | B1 | plan 78 13 dead links repaired (26 relative targets → 20, 0 dead); 216/210/316 metadata corrected; report identity/line-count/§5/§10 corrected; protected keys byte-identical; roadmap-check 0 fail/48 warn | `032eec8c` | docs-specialist authored; task YAML applied by an implementor because the docs-specialist permission set denies YAML writes (recorded deviation from the owner line) |
| 2026-12-09 | B1 | correction found during execution: 250's done file was deleted by `28ad617c`, not `47349f0b` (a rename) or `49e0f6cc` (the acceptance); plan 78 now names `28ad617c` as the deletion and `49e0f6cc` + plan 85's entry as the acceptance | `032eec8c` | plan/audit corrected; B1's unlink is right |
| 2026-12-09 | B1 | residual stale plan 78 lines left for a follow-up: the 243 row still ties the PDF criterion to 250, and the 216 paragraph still says repopulate the 35-file fixture; also the 216/315 per-arm numbers remain in their task YAMLs | — | B7 owns the report; a small B1b will fix plan 78 and the per-arm task values |
| 2026-12-09 | B2 | `Initialize-RedisSecrets` refuses a directory at either bind-mount source before any read/write, with a precise message and no deletion; `-PathType Leaf` on the password read; 4+1 cases pinned by a new pwsh-extraction test | `e0b2515b` | red was worse than recorded: the pre-fix path exited 0 after `ReadAllText`/`WriteAllText` failed non-terminating; green 24 passed / 1 skipped. Two pre-existing `test_makefile_backup_sets.py` failures (helper excluded from the sliced block) are unrelated |
| 2026-12-09 | B1b | plan 78 residual lines fixed: the 243 row no longer claims the PDF criterion is open behind 250, and the 216 paragraph now starts from the published 7-archive fixture instead of a 35-file repopulate | `f65b127f` | docs only; per-arm task values handled by B7 |
| 2026-12-09 | B7 | report rewritten in place (9 sections + Appendix A), 42 links / 10 evidence references all resolve; six `prepared_evidence` blocks gained `evidence_files`; 216/315/309 refuted per-arm values replaced (D10); 309 `not_yet_evidenced` tightened to the two open items; roadmap-check 0 fail/48 warn; protected keys byte-identical | `9d719744` | docs-specialist authored the report; the six task YAML appends were applied by an implementor because the docs-specialist permission set denies YAML writes |
| 2026-12-09 | B3 | task 318 module delivered: 4 tests, red run (4 failed on the residence assertion with `_configured_users_root` repointed, patch reverted), green `test-select` 4 passed/exit 0; test-only diff | `0ef5b0da` | proves the container residence task 279 shipped; 282's missing-file citation now satisfiable |
| 2026-12-09 | B7b | report records the delivered module (D14), corrects D2's 250 attribution (deletion `28ad617c`; `47349f0b` is a rename) and updates 282's files note to "delivered by 318" | `9247916a` | evidence touch-up |
| 2026-12-09 | B8 | task 318 accepted and moved to `done/` with `status: done`, `validate_gate: pending` and an `acceptance_note`; the todo copy removed in a follow-up commit; roadmap Now block re-rendered after the membership change | `eb2c4459`, `3247a699`, `26b58b7f` | roadmap-check 0 fail / 48 warn restored |
| 2026-12-09 | B8 | independent validator: PASS WITH FINDINGS (0 blockers, 3 majors, 9 minors); structural promises and every recomputed number held | — | `.ai/tmp/89-validator.md` |
| 2026-12-09 | B8b | corrective pass for the three majors and material minors: reconciled the four stale `not_yet_evidenced` blocks and 216's "Open" sentence; 314 states first 14 of 33 legend entries; 316 attributes 26@960 to research 313; 309 chart rows vs facts; `reuse` lists repointed to `.ai/tmp/evidence-89`; task anchors symbol-only; 314 swatch/totals JSON and 318 red/green logs created and indexed | `72d09862` | report links 0 missing; protected keys 0 mismatches (UTF-8-correct comparison); roadmap 0 fail / 48 warn |
| 2026-12-09 | B8c | validator re-validation: **PASS**, one residual index qualifier fixed; disposable `mkobi-309-baseline-db`/volume dropped; the owned live target left healthy for the Codex verifier | `43113931` | 83 report links / 0 missing; protected keys byte-equal; 318 red 4 failed/exit 1, green 4 passed/exit 0 |
| 2026-12-09 | post-close | `feat/react` advanced by two task 286 commits; merged (not rebased) so this branch's evidence and plan commit SHAs stay valid | `1f2a1892` | clean merge, no conflicts; roadmap-check 0 fail / 48 warn; tree clean |
| | | | | |

## 7. Plan-level acceptance

The batch is accepted when: every dead link in plan 78 resolves or is unlinked with its proving commit; D1, D2, D4, D5, D7, D8, D9, D10, D11, D12, D13, D14 are fixed or explicitly dispositioned, and D3/D6 are dispositioned with reasons; task 318's six criteria are evidenced with a recorded red run; 216, 309, 314, 315 and 316 each carry either a produced artefact or a blocked record naming the exact missing fixture and its owner; the report indexes only files that exist and separates measured from reproduced from static; `roadmap-check` exits 0 with no new FAIL and the warning count unchanged; the six verification tasks' acceptance criteria are byte-identical to `4748faca`; and the tree is clean of probe files.
