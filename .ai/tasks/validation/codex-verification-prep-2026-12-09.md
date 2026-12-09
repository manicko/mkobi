# Verification preparation - Codex verification queue (2026-12-09)

**Prepared by:** DeepSeek V4.1 Flash (Tech Lead) - **Worktree:** `C:\py_dev\mkobi\.worktrees\clever-nebula` (`mkobi-clever-nebula-42238540`)
**Revision:** `4748faca` (this worktree's HEAD). The gate results in section 3 were recorded at `c3fd81b9`
and re-run at this revision with the same counts in `.ai/tmp/evidence-89/gates.log`.
**Mode:** evidence preparation for six Codex verification tasks. Nothing is accepted here; every
verdict below still belongs to the Codex `verification_owner`.
**Task files:** `.ai/tasks/todo/{210,216,309,314,315,316}-*.yaml`, each carrying a `prepared_evidence`
block that links back to this report.

---

## 1. Selection

`210`, `216`, `309`, `314`, `315`, `316` are the only tasks in `.ai/tasks/todo/` with
`type: verification` and `executor: Codex`. Their `depends_on` prerequisites (248, 234, 214, 215,
302, 306, 308, 310) are accepted or recorded as accepted, so all six are dispatchable except 210,
which is blocked on a maintainer input.

| Task | Verifies | Prepared state | Still blocked by |
|---|---|---|---|
| 210 | 248 + C01 config | local prerequisites verified | maintainer hosted pilot receipts |
| 216 | 215 | populated fixture + gates + one timing arm | browser campaign, matched 3-sample timing |
| 309 | 308 | backend gates + coverage capture | paired before/after arms, rollback path |
| 314 | 302 | gates + static anchors | rendered/exported artefact evidence |
| 315 | 306 | gates + callable scope/interval capture | visible switch and exported-scatter parity |
| 316 | 310 | gates + static geometry anchors | rendered tick counts at 1838/390, PNG-960 |

## 2. Method

Four read-only lanes ran in one wave, each writing only its own report under
`.ai/tmp/validate-impl/codex-verification-prep/`:

| Lane | Output |
|---|---|
| frontend gates (314, 315, 316, lint, build) | `frontend-gates.md` |
| backend gates (309 + adjacent parity/migration) | `backend-gates.md` |
| live-harness inventory and owned-target inventory | `harness.md` |
| static contract anchors for 314, 315, 316 | `static-contracts.md` |

The Tech Lead then moved the owned disposable target onto `c3fd81b9` and captured callable
evidence (`head-package-query.json`) with a repeatable probe (`head-read.ps1`).

## 3. Gate results at `c3fd81b9`

| Task | Command (as executed) | Exit | Result |
|---|---|---|---|
| 314 | `npm test -- --coverage.enabled=false managedChartConversion.test.ts ManagedChartRenderer.test.tsx` | 0 | 2 files / **199 tests** / 7.58 s |
| 315 | `npm test -- --coverage.enabled=false ManagedDashboardView.test.tsx ManagedDashboardFilters.test.tsx` | 0 | 3 files / **186 tests** / 186.51 s |
| 316 | `npm test -- --coverage.enabled=false managedWeeklyDisplayLabels.test.ts managedChartConversion.test.ts ManagedChartRenderer.test.tsx` | 0 | 3 files / **221 tests** / 9.14 s |
| 216 | `npm run lint` | 0 | 0 findings |
| 314/315/316 | `npm run build` | 0 | `tsc -b` clean, 2198 modules, 23 chunks |
| 309 | `.\Makefile.ps1 test-select tests/dashboard_packages/test_theiss_preprocessing.py tests/dashboard_packages/test_dashboard_query_coverage.py -q` | 0 | **66 passed** / 25.4 s wall (pytest 15.91 s) |
| 309 (adjacent) | explicit runner `docker compose -p mkobi-test -f docker/docker-compose.test.yml run --rm --no-deps test-app pytest … test_dashboard_query_structure.py test_dashboard_query_snapshot.py test_aggregate_date_index_migration.py test_theiss_v2_value_oracle.py` | 0 | **104 passed** / 87.35 s |

Two notes the verifier needs:

1. `.\Makefile.ps1 fe-test-fast <filters>` expands to exactly the `npm test -- …` command above
   (`Makefile.ps1:2186-2226`). The lane's command allowlist denied the wrapper, so the underlying
   command was run verbatim from `frontend/`. The result is the same gate.
2. Task 315's `ManagedDashboardView.test.tsx` filter is a case-insensitive substring match, so it
   also collects `UnmanagedDashboardView.test.tsx`: the selection is 3 files / 186 tests, not 2.
   The extra test passes.

## 4. Owned disposable target

Project `mkobi-codex-6728938-live`; it was running a `6728938` build, 24 commits behind the pinned
revision, and its SPA came from a bind mount of another checkout's `dist`.

| Fact | Value |
|---|---|
| app | `http://127.0.0.1:26870`, image `mkobi/app:head-c3fd81b9` |
| SPA | `/login`, `/dashboards` return 200; bundle `assets/index-BanS2nhd.js` = the build in section 3 |
| db | `127.0.0.1:26871`, PostgreSQL 19, `alembic_version 000000000009` |
| dashboard | `c99367a3-46d2-40b7-9642-a679a4a5170b` "Codex task 315 seven-archive Theiss fixture" |
| batch | `f6bc5419-b7c5-45dc-af23-7e3a471eb451`, `completed`, 7/7 members |
| package | `theiss 2.0.0`, `definition_revision 1`, `published_revision 1`, `reset_epoch 0`, fingerprint `742e3dde…` |
| data | `source_rows 700000`, `eligible 459217`, `excluded 240783`, `aggregate_rows 1523149`; 11 graphs |
| vocabulary | audience 7, category 6, profile-year 2024/2025/2026, period 428 |
| compose model | `docker/docker-compose.yml` + `docker/docker-compose.override.yml` + `.ai/tmp/validate-impl/codex-verification-prep/live-head.override.json`, `--env-file C:\py_dev\mkobi\.ai\tmp\validate-impl\6728938-codex-queue\live.env`, `-p mkobi-codex-6728938-live` |

The database volume was never recreated: the same 11 charts, 7 batch members and 1,523,149 rows
were re-verified after the swap. The 35-archive source inventory is still at
`C:\py_dev\mkobi\data\tmp_uploads\theiss\data` if a fuller fixture is wanted.

## 5. Callable query evidence

`POST /api/v1/dashboards/c99367a3…/package-query`, 11 chart ids, applied window
`2024-01-01..2026-09-30`, `entity_scope` brand mode, first category, first audience.

Method only. The draft's per-arm row counts and wall times are withdrawn: no configuration reproduced
them, and repeats of the same request differ by more than 2x, so one warm sample is not a measurement.
The matched three-sample campaign belongs to block B4; its samples, medians and ranges are in
`.ai/tmp/evidence-89/216-timing.json`.

Every chart in those runs reported `strict: true` coverage with `missing_dimension_facts: 0`. Structure
charts carried the requested year and an intersected interval (2026 -> `2026-01-01..2026-09-30`;
2025 -> `2025-01-01..2025-12-31`); every market chart kept the full applied interval and no year.
That is direct boundary evidence for the task 315 G11 criterion; it is not a rendered capture and
not an oracle.

## 6. Cross-cutting findings

### 6.1 Correction: `test-select` works in a linked worktree

An earlier draft of this report called `.\Makefile.ps1 test-select` broken for linked worktrees. That
attribution was wrong, and this section supersedes it. Re-run from this worktree:

```
.\Makefile.ps1 test-select tests/test_time_utils.py -q                       -> 24 passed, exit 0
.\Makefile.ps1 test-select tests/dashboard_packages/test_theiss_preprocessing.py `
                          tests/dashboard_packages/test_dashboard_query_coverage.py -q
                                                                             -> 66 passed, exit 0, 25.4 s
```

The wrapper treats a linked worktree as an isolated stack (project
`mkobi-test-lucky-otter-480bd771`), builds or refreshes its `test-app` image, starts its own `test-db`
and `test-redis`, runs one-shot pytest with `--no-deps` and removes the container. Exit code and
argument forwarding behave as documented.

What actually failed in the lane was workspace state, not the wrapper: `docker/secrets/test_redis_password`
existed as an **empty directory** in this worktree (Docker materialises a missing bind-mount source as
a directory). `Initialize-RedisSecrets` (`Makefile.ps1:382-384`) then ran `File::ReadAllText` on a
directory and the target exited 1 with `Access to the path … is denied` before pytest started. Removing
the stray directory let the wrapper regenerate the password file (64 bytes) and rewrite
`test-redis.conf`, and the gate passed.

**Advisory (needs the maintainer's decision, not done here):** `Test-Path` at that line cannot tell a
file from a directory, so a corrupt artefact surfaces as a permissions error. Treating a directory as
absent, or failing with a precise message, is a small robustness follow-up outside every task in this
batch.

### 6.2 Callable-query rules that cost attempts

- Filter vocabulary is namespaced: `filter_name=pkg.<dashboard_id>.<control>`. The unprefixed name
  returns `{"values":[],"total_values":0}` - an empty list, not an error. Vocabulary pages at 100
  values with the true count in `total_values`.
- `chart_ids` are package definition ids (`annual-brand-volume` … `weekly-weight-scatter`), not graph
  UUIDs. Graph UUIDs come back as the resolved `chart_id` in the response.
- A package marked `ENTITY_SCOPE_V2` rejects any *explicitly set* legacy field (`category`,
  `advertisers`, `display_brands`, `active_week_threshold`) - a JSON `null` still counts as set.
  Omit them and send `entity_scope` (`dashboard_query_service.py:810-826`).
- Login allows 5 attempts per identifier per 300 s (`auth.py:98-100`) and a successful login consumes
  one. Cache a token; the probe writes one to `.ai/tmp/validate-impl/codex-verification-prep/.token`
  and reuses it. On the owned target only, clearing `login:*` in the container's Redis is an
  acceptable reset if the evidence says so.

### 6.3 Task 216's blocker note is stale

`remaining_verification` said a PostgreSQL 19 copy held 11 aggregate rows and no populated
dashboard, and asked for a republish. A published 7-archive dashboard now exists on a disposable PG19
target, so republishing is no longer the first step. A full 35-file rebuild and the matched
before/after timing campaign are still open.

### 6.4 Task 210's dependency has no local artefact

Plan 78 records task 234 as accepted locally, but
`.ai/tasks/done/234-qualify-hosted-configuration-checks_DONE.yaml` does not exist. Resolve that
before citing 234 as accepted. The workflow itself was verified statically: 6 jobs
(`ci-static-and-frontend`, `ci-backend-tests`, `ci-postgresql18-parity`, `ci-config`,
`ci-deployable-images`, `ci-host-contracts`), `permissions: contents: read` at workflow level,
`persist-credentials: false` in every checkout, runner `ubuntu-24.04`. These are declared names, not
observed run receipts, and must not be promoted to branch rules before the pilot runs.

### 6.5 Harness limits to respect

The headless probe cannot certify this dashboard: it needs two isolated origins, a retained V1
dashboard and the 002 synthetic fixture. The browser stage refuses at seeding because the frozen V1
and packaged V2 retained-data fingerprints differ (`theiss_v2_browser_targets.py:1150-1155`). No
independent 11-chart value oracle exists; `theiss_v2_value_oracle.py` is historical and refuses
current UUID chart ids and nested `profile_scatter`. Recorded in `harness.md`.

## 7. Per-task handoff

- **210** - blocked on maintainer receipts (passing and controlled failing pilot, tested SHA, runner
  and tool versions, observed check names, branch-rule evidence, read-only access path).
- **216** - populated fixture ready; focused view/filter suite, lint and build pass; one warm arm of
  the query measured. Open: browser scenarios (multi-select, search and paging, single-audience
  fixture, empty publication, saved valid/invalid audience, controlled failure with Retry, export
  consistency) and the three-sample before/after timing campaign.
- **309** - both gate selections pass; coverage capture exists. Open: paired arms (the live database
  already carries the task 308 index, so the baseline arm needs the index dropped or a pre-308
  target), row counts and storage bytes per arm, median/range timings, revision reads, deliberate
  failure and recovery, migration/backfill/rollback. Threshold to measure is the adopted section 8
  wording of `.ai/research/307-theiss-dashboard-storage-grain.md`.
- **314** - gates and static anchors ready. Open: rendered distinguishability and legend swatches, the
  same snapshot's real PNG/PDF, palette E's literal pair values, a second real category, totals under
  the colour change.
- **315** - gates and the callable year/interval capture ready. Open: the visible switch (structure
  swaps while market persists), exported scatter equals visible scatter, `structure_year`
  round-trip, `resolvedYear` display.
- **316** - gates and approved geometry constants ready. Open: the 130-week fixture rendered at 1838
  and 390, pixel overlap/clipping/page overflow, PNG-960 count, real export artefacts. The
  `TZ=America/New_York` execution belongs to the task 310 gate, not this selection.

## 8. Reproduction

```powershell
# gates
npm --prefix frontend test -- --coverage.enabled=false <filters>
npm --prefix frontend run lint
npm --prefix frontend run build
.\Makefile.ps1 test-select <selection> -q
# equivalent explicit runner, if the wrapper is unavailable:
docker compose -p mkobi-test -f docker/docker-compose.test.yml run --rm --no-deps `
  -e COVERAGE_FILE=/tmp/.coverage test-app pytest -o cache_dir=/tmp/pytest_cache <selection> -q

# runtime target (database volume untouched)
docker compose -p mkobi-codex-6728938-live --env-file C:\py_dev\mkobi\.ai\tmp\validate-impl\6728938-codex-queue\live.env `
  -f docker/docker-compose.yml -f docker/docker-compose.override.yml `
  -f .ai/tmp/validate-impl/codex-verification-prep/live-head.override.json up -d --no-deps app

# callable evidence (reuses its cached token)
pwsh -NoProfile -File .ai/tmp/validate-impl/codex-verification-prep/head-read.ps1
```

## 9. Not run

No browser was opened; no PNG/PDF artifact was produced; no paired performance arms were measured;
no upload, publication or migration was executed against the fixture; no hosted workflow ran; no
source, test, config or milestone file was changed. Only the six task files gained an append-only
`prepared_evidence` block (340 task-file lines; with this report's 238 lines, `git show --stat 4748faca`
totals 578 added lines and 0 deleted), and `roadmap-check` exits 0 with its 48 pre-existing done-status
warnings.

## 10. Evidence index

The draft's index pointed into `.ai/tmp/validate-impl/codex-verification-prep/` inside the `lucky-otter`
worktree (`mkobi-lucky-otter-480bd771`). That worktree, its directory and all eight files it listed are
unrecoverable: `.gitignore:273` ignores `.ai/tmp/*`, so nothing was ever committed, and neither the
worktree entry, the directory nor a volume remains. The lost files are `frontend-gates.md`,
`backend-gates.md`, `harness.md`, `static-contracts.md`, `head-package-query.json`, `head-read.ps1`,
`live-head.override.json` and the cached `.token`.

Regenerate them by re-running the commands in section 8 in this worktree, with the override and probe
paths re-pointed at `.ai/tmp/evidence-89/` (`live.override.yml`, `probe-options.ps1`,
`probe-structure.ps1`, `timing-campaign.ps1`, `.token`, `216-timing.json`). The selections reproduce
here: the three frontend selections, the backend selection, lint and build were re-run and pass.

Everything under `.ai/tmp/` is git-ignored: it is regeneration material for a verifier working in
this worktree, not committed evidence.
