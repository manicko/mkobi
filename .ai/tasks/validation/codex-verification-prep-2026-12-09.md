# Verification preparation - Codex verification queue (2026-12-09)

**Status:** evidence report. It records what was measured, rendered or reproduced for six Codex
verification tasks. **It accepts nothing.** Every verdict, and every acceptance criterion, still
belongs to the Codex `verification_owner`; the process contract is
[development-process.md › Task lifecycle](../../../docs/00-overview/development-process.md#task-lifecycle)
and [› Validation and rework](../../../docs/00-overview/development-process.md#validation-and-rework).
This report deliberately does not restate either lifecycle.

**How to read it.** Every claim carries one of four labels, used as a column or an inline tag (the
evidence index also marks the cached token `credential`, which is not a claim):

| Label | Meaning |
|---|---|
| `measured` | The live stack (`mkobi-codex-6728938-live`, `http://127.0.0.1:26870`), the container test lane, or a disposable copy of the live database produced the number in this worktree. Reproducible by the command shown or by the script in the evidence directory. |
| `host-rendered` | Produced on the host through production figure code and real Plotly, **not** from the live dashboard. Task 316 only. |
| `reproduced` | Observed through the committed test surface, not through a live capture. |
| `static` | Read from a file, a workflow declaration, or committed anchors. Not an execution. |

---

## 1. Revision history

| Revision | What it is | Kept where |
|---|---|---|
| `4748faca` | The draft this file replaces. It described evidence produced in the now-removed `lucky-otter` worktree, carried a per-arm timing table that no configuration reproduced, and named the wrong runner for one CI job. | Git history; it is the base revision of plan 89. |
| `032eec8c` (B1) | Factual corrections to that draft: 13 dead plan 78 targets, the six `prepared_evidence` blocks, this file's identity and line count, §5 reduced to method only, §10 replaced by the unrecoverable-artefact statement. | Commit `032eec8c`, `.ai/plans/89-codex-verification-remediation-and-evidence.md` §3 B1. |
| this revision (B7) | The authoritative report. Rewritten **in place** at the same path, because all six `prepared_evidence.report` links and the commits that cite this path would otherwise dangle; a successor file would force six link edits for no gain. | The commit that carries this file; plan 89 §6 logs it. |
| corrective pass | After independent validation: the four stale `not_yet_evidenced` blocks and 216's "Open" sentence were reconciled with the delivered evidence; `314` states that only the first 14 of 33 rendered legend entries were sampled; `316` attributes `26 at 960` to research 313 rather than the test table; the 309 row counts are labelled as chart rows vs facts; the `reuse` lists point at `.ai/tmp/evidence-89`; the task anchors are symbol-only; red/green task 318 logs were added. | This commit. |

**Worktree:** `C:\py_dev\mkobi\.worktrees\clever-nebula`
(`mkobi-clever-nebula-42238540`). Base `4748faca`; batch commits B1 `032eec8c`, B2 `e0b2515b`,
B1b `f65b127f`, B7 `9d719744` (this report) and B3 `0ef5b0da` (task 318's test module).

### 1.1 Runtime re-provision

The owned target was re-pointed from the deleted `.worktrees\lucky-otter` to this worktree: only
`app` and `rq-worker` were recreated, with this worktree's `frontend/dist` and the existing
`live.redis.password` bind-mounted read-only, and the database and Redis volumes untouched. The SPA
was rebuilt and answers again. Recorded, with the exact commands, in
[RUNTIME.md](../../tmp/evidence-89/RUNTIME.md); verified after the swap: `/login` **200**,
`/dashboards` 200, `/assets/index-BanS2nhd.js` 200, both containers healthy, 1,523,149
`aggregated_data` rows, `idx_aggregated_data_dashboard_graph_date` present,
`alembic_version 000000000009`.

### 1.2 The `lucky-otter` artefacts are unrecoverable

The draft's evidence index pointed at `.ai/tmp/validate-impl/codex-verification-prep/` inside
worktree `mkobi-lucky-otter-480bd771`. That worktree no longer exists: there is no `git worktree`
entry, no directory, no network and no volume with that name. `.gitignore:273` is `.ai/tmp/*`, so
none of the eight files was ever committed - `frontend-gates.md`, `backend-gates.md`, `harness.md`,
`static-contracts.md`, `head-package-query.json`, `head-read.ps1`, `live-head.override.json` and the
cached `.token`. The `reuse:` keys inside the six `prepared_evidence` blocks still name those paths;
they are historical and are superseded by each task's `evidence_files` list (§9) and by the index
in §7. `head-package-query.json`'s role - one 11-chart coverage capture for both profile years - is
now carried by [309-coverage.json](../../tmp/evidence-89/309-coverage.json) (§5, 309).

Nothing is lost that cannot be regenerated here: **the draft's §8 commands run in this worktree** and
their outputs are indexed in §7. Appendix A reproduces them with the surviving paths.

### 1.3 Line references drift after B2

The `prepared_evidence` notes in tasks 314, 315 and 316 name the function `Invoke-FeTestFast` and its dispatch entry without line numbers. B2 added 11 lines to `Makefile.ps1` (the directory guard at `:386-390` and the `-PathType Leaf` read at `:393`), so at this revision the function is `Makefile.ps1:2213-2229` and the dispatch is `:4283` (`measured`, `Select-String` over the file at `e0b2515b`). Resolve these anchors by symbol, not by line.

---

## 2. Scope

Six tasks only, all `type: verification`, `executor: Codex`:

| Task | Verifies | Codex acceptance needs |
|---|---|---|
| [210](../todo/210-wire-dependency-checks-tests-and-release-gate-into-ci.yaml) | 248 + the C01 configuration checks | maintainer-hosted pilot receipts (§8) |
| [216](../todo/216-verify-theiss-dashboard-read-and-filter-changes.yaml) | 215 | a single-audience fixture, saved/empty audience states, and a pre-215 arm that is not runnable at HEAD |
| [309](../todo/309-verify-theiss-dashboard-storage-grain.yaml) | 308 | an application-level rollback target (§8) |
| [314](../todo/314-verify-theiss-series-colors.yaml) | 302 | a re-render of the exact pair named in the 302 report |
| [315](../todo/315-verify-theiss-profile-year-request-scope.yaml) | 306 | the `resolvedYear` display and a captured applied-interval intersection |
| [316](../todo/316-verify-theiss-week-start-date-labels.yaml) | 310 | the timezone execution, which belongs to the 310 gate |

Two things this report does **not** do:

- It states no verdict. A gap recorded here is a fact about what the environment produced, not a
  pass or a fail.
- It changes no acceptance criterion of any task. `status`, `validate_gate`, `depends_on`,
  `blocked_by`, `acceptance_criteria`, `pass_criteria`, `verification_steps` and `failure_action`
  are untouched; the six task files gained an `evidence_files` list inside `prepared_evidence`, and
  three of them carry the factual evidence corrections listed in §9 (D10).

---

## 3. Gate results at this revision

All rows are `measured` in this worktree. Frontend rows come from
[gates.log](../../tmp/evidence-89/gates.log), the backend row from
[backend-gates.log](../../tmp/evidence-89/backend-gates.log).

| Task | Command (as executed) | Exit | Result |
|---|---|---|---|
| 314 | `npm test -- --coverage.enabled=false managedChartConversion.test.ts ManagedChartRenderer.test.tsx` | 0 | 2 files / **199 tests** / 5.09 s |
| 316 | `npm test -- --coverage.enabled=false managedWeeklyDisplayLabels.test.ts managedChartConversion.test.ts ManagedChartRenderer.test.tsx` | 0 | 3 files / **221 tests** / 3.53 s |
| 315 | `npm test -- --coverage.enabled=false ManagedDashboardView.test.tsx ManagedDashboardFilters.test.tsx` | 0 | 3 files / **186 tests** / 75.46 s |
| 216 / 314 / 315 / 316 | `npm run lint` | 0 | 0 findings |
| 314 / 315 / 316 | `npm run build` | 0 | `tsc -b` clean, 2198 modules, 23 chunks; the served bundle is `assets/index-BanS2nhd.js` |
| 309 | `.\Makefile.ps1 test-select tests/dashboard_packages/test_theiss_preprocessing.py tests/dashboard_packages/test_dashboard_query_coverage.py -q` | 0 | **66 passed** / 16.70 s, in project `mkobi-test-clever-nebula-42238540` |

Notes a verifier needs:

1. **Task 315's selection is 3 files, not 2.** The filter is a case-insensitive substring match, so
   `ManagedDashboardView.test.tsx` also collects `UnmanagedDashboardView.test.tsx`. The extra file
   passes; the count is 186 tests over 3 files.
2. **Durations are not evidence.** The draft quoted 186.51 s for the same 315 selection; this
   revision measured 75.46 s for a green run of the same 186 tests. Machine variance, not a
   behavioural fact.
3. **Build has no log of its own.** The build claim is anchored in `npm run build` producing
   2198 modules and the bundle that the live stack serves (see
   [RUNTIME.md](../../tmp/evidence-89/RUNTIME.md) step 1, and `prepared_evidence.gates_run` in the
   three render tasks). The three frontend selections, lint and build were re-run here; the backend
   selection ran through the container lane, which builds its own `test-app` image from this
   worktree's tree.

---

## 4. Runtime target

`measured` at this revision; credentials never copied into a task file.

| Fact | Value |
|---|---|
| Project / app | `mkobi-codex-6728938-live`; `http://127.0.0.1:26870`; image `mkobi/app:head-c3fd81b9`, `rq-worker` `mkobi/rq-worker:head-c3fd81b9` |
| SPA | `/login` **200**, `/dashboards` 200, bundle `assets/index-BanS2nhd.js` |
| Database | `127.0.0.1:26871`, **PostgreSQL 19**, `alembic_version 000000000009`, `idx_aggregated_data_dashboard_graph_date` present |
| Dashboard | `c99367a3-46d2-40b7-9642-a679a4a5170b`, "Codex task 315 seven-archive Theiss fixture" |
| Batch | `f6bc5419-b7c5-45dc-af23-7e3a471eb451`, `completed`, 7/7 members |
| Package | `theiss 2.0.0`, `definition_revision 1`, `published_revision 1`, `reset_epoch 0`, fingerprint `742e3dde…`, data-contract `ca33a50c…` |
| Fixture | 7 of the 35 source archives; `source_rows 700000`, `eligible 459217`, `excluded 240783`, `aggregate_rows 1523149`; **11 graphs** |
| Vocabulary | audience 7, category 6, brand 41 eligible, profile-year 2024/2025/2026, period 428 |
| Source inventory | `C:\py_dev\mkobi\data\tmp_uploads\theiss\data` (35 archives) - available, not uploaded |

**Login, and why a cached token is mandatory.** `POST /api/v1/auth/login` requires `email`
(`codex-evidence@example.com`), not `username`; the limiter allows **5 attempts per identifier per
300 s** and a **successful login consumes one** (`auth.py:98-100`). Every probe therefore reuses
`.ai/tmp/evidence-89/.token`; [login.ps1](../../tmp/evidence-89/login.ps1) refreshes it only when it
has expired, and clearing `login:*` in the owned Redis is permitted only if the run records it. The
rate limit reproduced twice during the audit, so a verifier that logs in per request will be locked
out within minutes.

Compose model used for the re-provision: `docker/docker-compose.yml` +
`docker/docker-compose.override.yml` + [live.override.yml](../../tmp/evidence-89/live.override.yml),
`--env-file C:\py_dev\mkobi\.ai\tmp\validate-impl\6728938-codex-queue\live.env`,
`-p mkobi-codex-6728938-live`.

---

## 5. Per-task evidence

### 216 - filter behaviour and read timings

`measured` on the live SPA, plus captured `package-query` request bodies.

- **Request-count reconciliation.** Fresh dashboard, no audience: 0 chart requests, 1 options
  request, explicit "Choose an audience" prompt. Two draft category checks: 0 chart requests, 2
  options requests, `chart_ids: []`, draft scope in `entity_scope.category_ids`. Two draft brand
  checks: the same, with `entity_ids`. **Apply: exactly 2 chart requests** (4 market ids, 7 structure
  ids) carrying the applied category and entity ids. **Year switch with a dirty category draft: 1
  structure request** (`profile_year`, applied `category_ids: []`) **+ 1 options request**, draft
  preserved. **Discard: 0 requests.** This is the "fewer chart requests for multiple edits"
  behaviour the pass criterion asks for.
- **Multi-select, search, paging.** Categories: 6 real values, two checked with stable labels.
  Brands: 37 values on the `entity_ids` page and 41 eligible in the data, two checked with stable
  labels. Paging is `reproduced` from the focused filter tests: neither real control exceeds one
  100-value page on this fixture.
- **Timing campaign** ([216-timing.json](../../tmp/evidence-89/216-timing.json)). One fixture, one
  cache condition (warm, one discarded warm-up, one cached token, no other lane), three samples per
  scenario, sequential:

  | Scenario | Median s | Range s | Charts complete | Rows |
  |---|---:|---:|---|---:|
  | A options, seven controls | 0.52 | 0.503-0.529 | 0 | 0 |
  | B options, category page | 0.349 | 0.339-0.517 | 0 | 0 |
  | C broad market | 2.609 | 1.78-2.783 | 4/4 | 652 |
  | D broad structure 2026 | 3.173 | 3.17-3.499 | 7/7 | 581 |
  | E narrow market 2025 | 0.613 | 0.606-0.614 | 4/4 | 213 |
  | E narrow structure 2025 | 1.768 | 1.598-1.804 | 7/7 | 532 |

  Every chart returned `complete`; the separate 11-chart capture
  ([309-coverage.json](../../tmp/evidence-89/309-coverage.json)) records strict coverage and zero
  missing-dimension facts for the same fixture and audience. One request
  returns all charts, so **first-chart time is not separable and is not claimed**. The campaign is
  also summarised inside 216's `prepared_evidence.timing_samples`, which now names this file instead
  of the withdrawn single sample.
- **Export/summary consistency** ([216-export-consistency.json](../../tmp/evidence-89/216-export-consistency.json)).
  The accepted `annual-brand-volume` response for the applied scope (two categories, two brands,
  `all 18+`, `2024-01-01..2026-09-30`, palette E) reports stack totals `865.3445129610005`,
  `5032.0123853050045`, `9405.953462003985`; the exported dashboard PDF and the exported G01 PNG
  render `865`, `5032`, `9406`. Rounded agreement on the same snapshot; the PNG legend keeps the
  pooled `Others` group plus the two real brands.
- **`reproduced`:** controlled chart failure with Retry and stale-response rejection
  (`ManagedDashboardView.test.tsx`), and the >100-option paging path.
- **Blocking gaps** (all `blocked`, none simulated): the single-audience fixture (this fixture has
  7 audiences), a saved valid/invalid audience (creating one would mutate the shared filter state),
  and an empty publication (no disposable empty publication exists on this target). The task's
  `depends_on: ['214','215']` is unchanged: 215 has no artefact, and its acceptance is recorded only
  at plan 85:346 (`f60425aa`, a docs commit recording acceptance - D1/D11).
- No screenshot file was produced for 216. Each scenario is captured as the request-count table in
  [216-scenarios.md](../../tmp/evidence-89/216-scenarios.md) plus the two JSON files, which is what
  the block's acceptance gate allowed ("a screenshot or JSON capture").

### 309 - storage grain, paired arms

`measured` on a disposable PostgreSQL 19 copy (`mkobi-309-baseline-db`, `--cpus=1 --memory=1g`),
restored from `pg_dump -Fc` of the live database. The copy verifies as the same target: same
dashboard, same batch, 1,523,149 rows, `alembic 000000000009`, published revision 1 `compatible`.
The **only** schema difference is the task 308 index, dropped for the baseline arm and recreated for
the shipped arm. The live target was not mutated; after the run it still reported 1,523,149 rows,
the index present and `000000000009`.

| Arm (clipped 2026-09-01..2026-09-30) | Plan | Median ms | Range ms | Read blocks | Hit blocks | Rows |
|---|---|---:|---:|---:|---:|---:|
| baseline (no 308 index) | `…_dashboard_graph_audience` scan + date filter | 17.548 | 17.397-17.671 | 0 | 5,538 | 2,065 |
| shipped (308 index) | `idx_aggregated_data_dashboard_graph_date` scan | **7.791** | 5.280-7.843 | 0 | 7,132 | 2,065 |

- Threshold clause (a) zero shared-block disk reads: met, **but not a differential claim** - both
  arms read 0 blocks in this warm 9k-block working set.
- Clause (b) at least 50 % lower median: met, **-55.6 %**.
- Clause (c) row parity at 1e-6: met - identical row count and identical measure sum
  `3792.1286051530000104157`.
- Full span: identical plan, 11.481 ms baseline vs 11.932 ms shipped (**+3.9 %**, inside the ±10 %
  band), 22,370 rows, measure sum `61699.2634490820000585207` identical, shared blocks 5,532 ->
  5,550 (0.33 %), reported rather than rounded away.
- Storage: total 2,480,832,512 -> 2,492,620,800 bytes; table bytes identical at 1,778,581,504;
  index bytes 701,726,720 -> 713,515,008, so the index costs **+11,788,288 bytes (+11.24 MiB)** on
  this fixture.
- Migration, failure and recovery: downgrade on the populated copy to `000000000008` (index
  dropped, exit 0); `alembic upgrade head` on the populated index-less copy **refused** with
  `DateIndexRequiresOutOfBandBuild` (exit 1, version stays `000000000008`); documented
  `CREATE INDEX CONCURRENTLY IF NOT EXISTS …` (exit 0) then `alembic upgrade head` -> `000000000009`
  with the index present (exit 0). Published revision 1 reads `compatible` on the copy.
- **All-in-one coverage capture** ([309-coverage.json](../../tmp/evidence-89/309-coverage.json),
  produced by [probe-all.ps1](../../tmp/evidence-89/probe-all.ps1)): one `package-query` returning all
  11 charts at `all 18+` on the same fixture, `measured`, **one sample per arm** - profile 2026:
  14.545 s, 11/11 `complete`, **1,233 chart rows (1,260 facts incl. 27 scatter points)**; profile 2025:
  8.903 s, 11/11 `complete`, **1,184 chart rows (1,209 facts incl. 25 scatter points)**. Every
  chart reports `metric_coverage.strict = true` with `missing_dimension_facts = 0`, and G01's stack
  totals are identical in both arms: `6608.651505270999`, `19048.905973666`, `36041.705970145`.
  This is coverage, **not** the matched campaign, and it is the replacement for the lost
  `head-package-query.json`.
- **Blocking gaps:** no independent 11-chart value oracle exists for a grain change (307 says so;
  parity rests on identical stored rows and the earlier adjacent query/snapshot selection - 104 passed
  at `c3fd81b9`, not re-run in this lane); the warm-cache
  disk-read difference 307 observed did **not** reproduce; an **application-level** rollback to a
  pre-308 release needs a pre-308 image, which is external (§8).

Files: [309-arms.md](../../tmp/evidence-89/309-arms.md),
[309-arms.json](../../tmp/evidence-89/309-arms.json),
[309-coverage.json](../../tmp/evidence-89/309-coverage.json),
[309-measure.ps1](../../tmp/evidence-89/309-measure.ps1),
[probe-all.ps1](../../tmp/evidence-89/probe-all.ps1),
[bidb-309.dump](../../tmp/evidence-89/bidb-309.dump), plus the gate row in
[backend-gates.log](../../tmp/evidence-89/backend-gates.log).

### 314 - neighbouring series colour, screen and export

`measured` on the live SPA, palette switched through the dashboard control; legend fills read from
the rendered Plotly SVG and trace colours from the same figure.

- **Five palettes, first 14 of the 33 rendered G01 legend entries (41 eligible brands):** no two
  consecutive entries among them share a fill in any palette. Repeats exist only at distance >= 2 (palette E repeats `rgb(182,89,84)` at indexes
  1, 3, 12 and `rgb(28,94,154)` at 4, 10, 13 - never adjacent). Per-palette fills and legend order
  are in [314-palettes.json](../../tmp/evidence-89/314-palettes.json).
- **Swatch == fill:** for the palette-E three-series scope (`Others`, `СЛАБИПРОКТ`, `СЛАБИЛЕН`)
  the legend swatch equals the trace colour for every entry, and the same check run for all five
  palettes reports **0 mismatches**. The pooled `Others` group stays separate from the two real
  brands.
- **A second real category:** the applied scope carries `ЗУБНАЯ ПАСТА` + `СЛАБИТЕЛЬНЫЕ ПРЕПАРАТЫ`,
  so neighbour distinctness and swatch equality are shown on a real two-category scope, not only on
  the single-toothpaste test fixture.
- **Totals under the colour change:** palette E vs palette D on the same snapshot render the same
  stack totals `865`, `5032`, `9406`; only the fills move. Group order and the pooled group hold.
- **Real exports of the same snapshot:** [314-g01-palette-E.png](../../tmp/evidence-89/314-g01-palette-E.png)
  is the in-SPA "Export chart as PNG" (66,574 bytes);
  [314-dashboard.pdf](../../tmp/evidence-89/314-dashboard.pdf) is the in-SPA dashboard PDF export
  (`pdfinfo`: pdfmake, 6 pages, A3 landscape 1190.55x841.89 pt, 534,717 bytes).
- **Gaps:** the exact pair named in the task 302 report is covered by the committed
  `managedChartConversion.test.ts` cases, not re-rendered here; and because the PDF embeds charts as
  images, `pdftotext` finds no tick text - recorded, not hidden. Plotly is not mocked in the
  captures, which is what separates them from the unit tests.
- Full write-up: [314-rendered.md](../../tmp/evidence-89/314-rendered.md).

### 315 - immediate year selection and accepted snapshots

`measured` on the live SPA; request bodies are the actual captured `POST /package-query` payloads.

- **Year switch with a dirty main filter:** with two categories selected but unapplied, clicking
  year `2024` issued exactly **two** requests - an options-only page (`chart_ids: []`, 7 controls)
  carrying `profile_year: 2024` and the draft category ids, then a chart request carrying the **7
  structure ids only**, `profile_year: 2024` and `entity_scope.category_ids: []` (the *applied*
  scope). No market chart was re-requested; the year toggle, the category draft and "Unapplied
  changes" all survived. This is pass criterion 1.
- **Apply and Discard:** Apply issued exactly **2** chart requests (the 4-id market generation and
  the 7-id structure generation), both carrying the applied categories and brands, the structure one
  with `profile_year: 2024`; "Unapplied changes" cleared. Discard of a draft audience change issued
  **0** requests and left the applied scope unchanged.
- **G11 profile-year scope:** [315-structure-2025.json](../../tmp/evidence-89/315-structure-2025.json)
  returns all 7 structure charts `complete` for `profile_year: 2025`, with 25 observed-week points
  on `weekly-weight-scatter`; the live G11 plots exactly those x/y values.
- **Both years' 11-chart coverage:** [309-coverage.json](../../tmp/evidence-89/309-coverage.json)
  reports 11/11 `complete`, strict, with zero missing-dimension facts for profile 2026 and 2025 at
  `all 18+` (§5, 309). That is the both-year coverage the draft cited `head-package-query.json` for.
- **Exported scatter and `structure_year`:** [mkobi-g11-2025.png](../../tmp/evidence-89/mkobi-g11-2025.png)
  (168,813 bytes) embeds `mkobi.export.snapshot.v2`; the extracted
  [snapshot](../../tmp/evidence-89/mkobi-g11-2025.snapshot.json) records `structure_year: 2025`,
  `palette_id: E`, `chart_id: weekly-weight-scatter`, `state: complete`, generation fingerprint
  `742e3dde…` / published revision 1 / reset epoch 0. The exported image shows the same 25 labelled
  points and axes as the visible chart.
- **`reproduced`:** invalid year pruned (`ManagedDashboardView.test.tsx:1519`), superseded/out-of-order
  response rejected (`:3062`, implementation `:1085-1130`), scoped retry (`:3030`), year-only read
  sequence (`:1300`). Backed by the 186/3 gate in §3.
- **Gaps:** the switch was exercised without a custom applied date interval, so the intersection
  rests on the response contract and the focused tests; the PNG embeds chart identity and state, not
  numeric rows, so visible/export equality rests on the rendered points plus the accepted response;
  and the year label sourced from `resolvedYear` (`ManagedDashboardView.tsx:1518-1520`) is **not
  separately captured** - it is not claimed.
- Full write-up: [315-scenarios.md](../../tmp/evidence-89/315-scenarios.md).

### 316 - weekly label geometry

`host-rendered` (geometry) plus `measured` (the storage ceiling that forces the host render).

- **The ceiling is measured:** for the first audience over `2024-01-01..2026-09-30`,
  `weekly-brand-comparison` returns `complete` with `true_row_count` **334** over **32** groups and
  **39** distinct ISO weeks; **43** is the audience maximum over the 7 audiences. 130 weeks are
  therefore unobtainable from this fixture - the 65-label wide-axis capture must be host-rendered.
- **The render** uses research 313's `denseWeeks(130)` through the production V2 figure compiler and
  real Plotly, palette D, 12 px axis type, served from
  [316-probe.html](../../tmp/evidence-89/316-probe.html) on `:5199` (the probe is never in the
  committed tree):

  | Surface | Weeks | Rendered ticks | Min gap | Overlapping pairs | Clipped labels | Content overflow |
  |---|---:|---:|---:|---:|---:|---|
  | 1838 px | 130 | **65** | 8.78 px | 0 | 0 | none (`max right 1838`) |
  | 390 px | 130 | **7** | 14.85 px | 0 | 0 | none (`max right 390`) |
  | 390 px | 6 | **6** (every week) | 15.83 px | 0 | 0 | none |
  | 960 px | 130 | **26** | 12.84 px | 0 | 0 | none |

  Research 313 measured 6.83 px autoranged / 9.20 px pinned at 1838; this run is 8.78 px pinned,
  the same regime. `65` and `7` match the committed `EXPECTED` table in
  `managedWeeklyDisplayLabels.test.ts`; `26 at 960` is research 313's PNG-960 measurement, because
  that table has no 960 surface (its `26` is the PDF-narrow 1151 one).
- **Real export artifact:** [316-weekly-960.png](../../tmp/evidence-89/316-weekly-960.png)
  (101,042 bytes) produced by `Plotly.toImage` at 960x540 scale 2 from the same 130-week figure,
  showing the 26 labels with no overlap.
- **Gaps:** the `TZ=America/New_York` execution belongs to the task 310 gate and is not claimed
  here; Poppler text inspection does not apply to a raster, so the tick count is read from the live
  DOM before encoding.
- Full write-up: [316-rendered.md](../../tmp/evidence-89/316-rendered.md).

### 210 - hosted CI pilot (external)

Nothing was executed. The local facts are `static` and should not be promoted to run receipts:

- Six declared jobs, workflow-level `permissions: contents: read` with no job adding a scope, and
  `persist-credentials: false` in all six checkouts (`.github/workflows/ci.yml:54, 132, 208, 329,
  435, 697`).
- Runner split (D8): five jobs on `ubuntu-24.04`; **`ci-host-contracts` runs on `windows-latest`**
  (`.github/workflows/ci.yml:687-688`).
- The declared check names are candidates, not observed names: `ci / ci-static-and-frontend`,
  `ci / ci-backend-tests`, `ci / ci-postgresql18-parity`, `ci / ci-config`, `ci / ci-deployable-images`,
  `ci / ci-host-contracts`.
- Dependency 234's own done file does not exist; the surviving acceptance record is the 234
  completion row at plan 85:409 (commit `7220a69e`, check name `ci / ci-config`). Task 248's
  `codex_acceptance` block survives in
  [its done file](../done/248-prepare-github-actions-pr-checks_DONE.yaml).

The hosted pilot remains maintainer-owned and external; §8 lists the exact missing inputs.

---

## 6. D1-D14 disposition

One row per audit finding. Dispositions: **fixed here** (the repository now carries the correction),
**recorded** (a fact about the environment or a decision, written down rather than repaired),
**rejected as speculative** (deliberately not implemented), **external** (needs an input this
worktree cannot produce). Class: `dead-path`, `artefact-loss`, `vocabulary`, `stale-metadata`,
`numeral`, `tooling`, `harness`, `metadata`, `pointer`, `test-gap`.

| # | Disposition | Proof | Class |
|---|---|---|---|
| **D1** 234/215 acceptance artefacts deleted | **recorded** | `28ad617c` (the retention deletion), `git ls-files` shows no `234-`, `214-` or `215-` file. 210's `local_prerequisites[1]` now cites plan 85:409 / `7220a69e` / `ci / ci-config` instead of a missing task file. 216 keeps `depends_on: ['214','215']` and `verifies: ['215']` unchanged; the missing 215 artefact and the surviving plan 85:346 (`f60425aa`) record are stated here and in 216's `prior_verification`. No artefact is reconstructed. | artefact-loss |
| **D2** plan 78 dead links | **fixed here** | `032eec8c`: 13 dead relative-link targets across 12 lines repaired or unlinked, each with the proving commit named (`28ad617c`, `c923065c`, `49e0f6cc`, plus `251` repointed to its done file). `47349f0b` is a rename, not a deletion; `28ad617c` remains the deletion. Acceptance prose unchanged; links resolve by symbol, not by line. | dead-path |
| **D3** 251 pending in the done queue | **recorded** | Vocabulary, not a sweep: in this repository **"accepted" means implementation delivered, verification pending**. `roadmap-check` reports **48** done-queue files with `status: pending` and stays at exit 0; that count is tolerated and deliberately not swept, because touching 48 files would change task state this plan may not touch. See [`251-…_DONE.yaml`](../done/251-add-read-only-dependency-maintenance-workflow_DONE.yaml). | vocabulary |
| **D4** evidence index pointed at a removed worktree | **recorded** | The eight `lucky-otter` files are unrecoverable (§1.2); no worktree, directory or volume remains, and `.gitignore:273` is `.ai/tmp/*`. The index is rebuilt from files that exist here (§7), the reproduction commands are in Appendix A, and the lost `head-package-query.json` role is carried by [309-coverage.json](../../tmp/evidence-89/309-coverage.json). The `reuse:` keys are historical and superseded by `evidence_files`. | artefact-loss |
| **D5** 216 blocker text stale and contradictory | **fixed here** | `032eec8c`: `remaining_verification.reason` now states the published 7-archive dashboard, the batch, 1,523,149 rows and that republishing is not the first step; the "11 aggregate rows / no populated dashboard" fact survives only as a dated historical note. | stale-metadata |
| **D6** `package_only` browser seeding | **rejected as speculative** | Plan 89 §0. A `package_only` mode would make `Targets.v1` optional and emit `retained_v1: null` from the frozen `presentation-handoff/v1`; a wrong edit makes the stage assert a V1 dashboard that does not exist (`theiss_v2_browser_targets.py:1150-1155`, `theiss_v2_package_rollback.py`). No rendered evidence here depends on that stage: 314, 315 and 216 were captured from the **live SPA**, and 316 is host-rendered. | harness |
| **D7** `Initialize-RedisSecrets` cannot tell a file from a directory | **fixed here** | Plan 89 B2, commit `e0b2515b`: `Test-Path -LiteralPath … -PathType Leaf` at `Makefile.ps1:393` with a precise failure instead of `UnauthorizedAccessException`, and the new `tests/test_makefile_redis_secrets.py`. Reproduction material: `backend-gates.log` shows the container lane building in this worktree. | tooling |
| **D8** `ci-host-contracts` runner | **fixed here** | `032eec8c`: 210's `workflow_under_test.runner` reads "ubuntu-24.04 for five jobs; ci-host-contracts runs on windows-latest", matching `.github/workflows/ci.yml:687-688`. The other five job facts check out. | metadata |
| **D9** 316's "55 rows / 55 weeks" | **fixed here** | `032eec8c`: `runtime_target.note` now records 334 rows / 32 groups / **39** distinct ISO weeks for the first audience, **43** as the audience maximum, 130 unobtainable. Re-measured for [316-rendered.md](../../tmp/evidence-89/316-rendered.md). | numeral |
| **D10** report §5 per-arm table | **fixed here** | `032eec8c` reduced §5 to method only; the matched campaign is measured in [216-timing.json](../../tmp/evidence-89/216-timing.json) (§5). B7 also removed the refuted numbers from the task files: 216's `timing_samples` now points at the campaign file with the six medians, and 315's `runtime_observation` points at `315-structure-2025.json` plus `216-timing.json` and states no single-sample second. The old `4.164 s / 3.863 s`, 168/135 rows and "ratio weeks 27/9" values no longer appear in either task file. | numeral |
| **D11** 216 did not cite the prior verification | **fixed here** | `032eec8c`: 216's `prepared_evidence.prior_verification` names [the 2026-12-04 report](../../research/216-theiss-dashboard-read-and-filter-verification.md) and its `f60425aa` resolution, and records that commit as the acceptance record, not the implementation commit. Do not re-open the fixed search defect. | pointer |
| **D12** §9 line count | **fixed here** | `032eec8c`: 340 task-file lines + 238 report lines = 578 added, 0 deleted (`git show --stat 4748faca`). | numeral |
| **D13** `fe-test-fast` reference range | **fixed here** | `032eec8c`: 314/315/316 name the function `Invoke-FeTestFast` plus its dispatch entry. Line numbers drifted after B2 (§1.3); resolve by symbol - function at `Makefile.ps1:2213-2229`, dispatch `:4283`. | metadata |
| **D14** task 282/318 missing test module | **fixed here** | Plan 89 B3 delivered it in commit `0ef5b0da`: `tests/test_container_legacy_upload_residence.py`, test-only, four tests. Red run (one-off `_configured_users_root` repoint at the platformdirs base, reverted): 4 failed on the residence assertion with the wrong base, not on import or fixture. Green: `.\Makefile.ps1 test-select tests/test_container_legacy_upload_residence.py -q` → 4 passed, exit 0. The module is present at this revision, so 282's file citation is satisfiable; 282 remains blocked only on its live constrained-volume joint stack and the plan 11 capacity evidence. Red and green logs: [318-red.log](../../tmp/evidence-89/318-red.log), [318-green.log](../../tmp/evidence-89/318-green.log). | test-gap |

---

## 7. Evidence index

Every file below exists in this worktree at the revision that carries this report. `.ai/tmp/**` is
**git-ignored** (`.gitignore:273` = `.ai/tmp/*`): this is regeneration material for a verifier
working here, not committed evidence, and it is never staged.

| File | Label | What it proves |
|---|---|---|
| [RUNTIME.md](../../tmp/evidence-89/RUNTIME.md) | `static` | The re-provision: which mounts were repointed, the two containers recreated, and the post-swap checks (`/login` 200, bundle, 1,523,149 rows, index, `000000000009`). |
| [216-scenarios.md](../../tmp/evidence-89/216-scenarios.md) | `measured` | 216's request-count reconciliation, multi-select labels, timing table, export consistency, and the blocked/reproduced ledger. |
| [216-timing.json](../../tmp/evidence-89/216-timing.json) | `measured` | Six scenarios x three samples with median, min, max, request count, chart count and rows; the cache condition and the exclusions. |
| [216-export-consistency.json](../../tmp/evidence-89/216-export-consistency.json) | `measured` | The accepted `annual-brand-volume` response (scope, groups, stack totals, strict coverage) that the exported PNG and PDF must agree with. |
| [309-arms.md](../../tmp/evidence-89/309-arms.md) | `measured` | Paired clipped/full-span arms, the three threshold clauses, storage bytes, migration failure and out-of-band recovery, and the limits. |
| [309-arms.json](../../tmp/evidence-89/309-arms.json) | `measured` | Machine-readable per-arm samples, plans, block counts and row/sum parity. |
| [309-coverage.json](../../tmp/evidence-89/309-coverage.json) | `measured` | One 11-chart coverage capture for both profile years at `all 18+` (11/11 `complete`, strict, zero missing-dimension facts, G01 totals identical), with a single timing sample per arm. Replaces the lost `head-package-query.json`. |
| [probe-all.ps1](../../tmp/evidence-89/probe-all.ps1) | `static` | The 11-chart coverage probe behind `309-coverage.json`, reusing the cached token. |
| [309-measure.ps1](../../tmp/evidence-89/309-measure.ps1) | `static` | The arm measurement script; runs on the disposable baseline copy only. |
| [bidb-309.dump](../../tmp/evidence-89/bidb-309.dump) | `measured` | The `pg_dump -Fc` of the live database the 309 baseline copy was restored from (104 MB; not committed). |
| [314-rendered.md](../../tmp/evidence-89/314-rendered.md) | `measured` | Five palettes with neighbour-distinct fills, swatch==fill, the pooled-`Others` two-category case, preserved totals, the two real exports. |
| [314-palettes.json](../../tmp/evidence-89/314-palettes.json) | `measured` | Per-palette rendered legend fills and legend order for the first 14 of the 33 rendered G01 entries (41 eligible brands), with the neighbour-duplicate check. |
| [314-g01-palette-E.png](../../tmp/evidence-89/314-g01-palette-E.png) | `measured` | The real in-SPA PNG export of G01 at palette E (66,574 bytes) - one half of the "same snapshot, two surfaces" pair. |
| [314-dashboard.pdf](../../tmp/evidence-89/314-dashboard.pdf) | `measured` | The real in-SPA dashboard PDF export of the same snapshot (pdfmake, 6 pages, A3 landscape, 534,717 bytes). |
| [314-swatch-totals.json](../../tmp/evidence-89/314-swatch-totals.json) | `measured` | Swatch==fill pairs for palette E and the 0-mismatch counts for all five palettes on the three-series scope, plus the palette E vs D totals. |
| [315-scenarios.md](../../tmp/evidence-89/315-scenarios.md) | `measured` | The dirty-draft year switch (2 requests, applied scope, draft survives), Apply (2) / Discard (0), G11 parity, and the reproduced test cases. |
| [315-structure-2025.json](../../tmp/evidence-89/315-structure-2025.json) | `measured` | The structure-only response for `profile_year: 2025`: 7 charts `complete`, 25 observed-week G11 points, structure scope carrying the year. |
| [mkobi-g11-2025.png](../../tmp/evidence-89/mkobi-g11-2025.png) | `measured` | The real in-SPA G11 PNG export (168,813 bytes) that embeds the export snapshot. |
| [mkobi-g11-2025.snapshot.json](../../tmp/evidence-89/mkobi-g11-2025.snapshot.json) | `measured` | The extracted `mkobi.export.snapshot.v2` payload: `structure_year: 2025`, palette E, generation fingerprint/revision/epoch, `complete`. |
| [316-rendered.md](../../tmp/evidence-89/316-rendered.md) | `host-rendered` | Tick counts 65/7/26 at 1838/390/960, minimum gaps, zero overlaps/clipping/overflow, and the 130-week ceiling that forces a host render. |
| [316-weekly-960.png](../../tmp/evidence-89/316-weekly-960.png) | `host-rendered` | The real `Plotly.toImage` PNG of the 130-week figure at 960x540 scale 2 (101,042 bytes). |
| [316-probe.html](../../tmp/evidence-89/316-probe.html) | `host-rendered` | The probe page that renders `denseWeeks(130)` through the production figure compiler; kept out of `frontend/` and out of the tree. |
| [318-red.log](../../tmp/evidence-89/318-red.log) | `measured` | The red run against the committed module with `_configured_users_root` repointed at the platformdirs base: 4 failed on the residence/subpath assertions, exit 1; the patch was reverted. |
| [318-green.log](../../tmp/evidence-89/318-green.log) | `measured` | The green container-lane run of the task 318 module: 4 passed, exit 0. |
| [gates.log](../../tmp/evidence-89/gates.log) | `measured` | The three frontend selections, lint, and their exit codes at this revision (199/2, 221/3, 186/3, lint 0). |
| [backend-gates.log](../../tmp/evidence-89/backend-gates.log) | `measured` | The container-lane `test-select` run in `mkobi-test-clever-nebula-42238540`: 66 collected, 66 passed, exit 0. |
| [probe-options.ps1](../../tmp/evidence-89/probe-options.ps1) | `static` | The option-page probe used for vocabulary counts; caches a token so it does not consume the login budget. |
| [probe-structure.ps1](../../tmp/evidence-89/probe-structure.ps1) | `static` | Replays the browser's structure scope for one year and writes `315-structure-2025.json`. |
| [probe-g01.ps1](../../tmp/evidence-89/probe-g01.ps1) | `static` | Replays the applied G01 scope and writes `216-export-consistency.json`. |
| [timing-campaign.ps1](../../tmp/evidence-89/timing-campaign.ps1) | `static` | The campaign runner behind `216-timing.json` (one warm-up + three samples per scenario). |
| [login.ps1](../../tmp/evidence-89/login.ps1) | `static` | Token refresh inside the 5-per-300 s budget; the only script that spends an attempt. |
| [extract-png-itxt.mjs](../../tmp/evidence-89/extract-png-itxt.mjs) | `static` | Extracts the embedded export snapshot from a managed-chart PNG, so the export can be compared with the response. |
| [live.override.yml](../../tmp/evidence-89/live.override.yml) | `static` | The temporary compose override that re-pointed `app`/`rq-worker` at this worktree's `dist` and the existing Redis password. |
| [.token](../../tmp/evidence-89/.token) | credential | The cached bearer token. Not evidence content; never printed, never committed. |

---

## 8. External prerequisites

Unchanged and unweakened. Each row is a hard input this worktree cannot produce.

| Prerequisite | Task | Owner | Exact missing input |
|---|---|---|---|
| Hosted passing pilot receipt | 210 | Repository maintainer | An Actions run URL, or a sanitized receipt, for a **passing** PR run on the pilot branch: tested SHA, runner and tool versions, and the six observed check names. |
| Hosted controlled-failing receipt | 210 | Repository maintainer | The run receipt for the **deliberate failing** case on a branch kept for the pilot and restored before merge. |
| Branch-rule evidence | 210 | Repository maintainer | The branch-protection configuration recorded **separately** from the job results; the declared names may not be promoted to required checks before the pilot. |
| Read-only verifier access | 210 | Repository maintainer | `GH_READ_TOKEN` with read scope, or a sanitized local receipt handoff. |
| Plan 11 capacity measurement | 282 | The party that produced it (plan-level, outside this worktree) | The capacity measurement evidence, which no longer exists in-tree, re-supplied. Task 282 forbids substituting a local approximation. |
| Live constrained-volume joint stack | 282 | Runtime owner for that gate (Codex verifier lane) | The real non-root read-only image with the multipart spool **and** the staging reserve both provisioned, no platformdirs patch - the deployed shape, not a local stand-in. |
| Pre-308 application rollback target | 309 | Task 308 owner | A pre-308 application image. The schema downgrade/upgrade path is already measured ([309-arms.md](../../tmp/evidence-89/309-arms.md)); only the application-level rollback remains. |

Task 282 additionally cannot be dispatched until task 318's test module exists (D14, plan 89 B3);
that is an in-tree dependency, not an external input.

---

## 9. Task-file wiring

Each of the six `prepared_evidence` blocks gained an `evidence_files:` list naming that task's
artefacts plus this report. Beyond that list, three blocks carry the factual corrections authorised
for this revision: 216's `timing_samples` (D10 - the campaign replaces the withdrawn single sample),
315's `runtime_observation` (D10 - the measured structure-only split, and a pointer to the campaign
instead of one sample), and 309's `coverage_observed.evidence_file` with a tightened
`not_yet_evidenced` (the paired arms, storage bytes and migration recovery are now measured). No
`status`, `validate_gate`, `depends_on`, `blocked_by`, criterion, verification step or failure action
changed, and no other key was reordered.

| Task | `evidence_files` |
|---|---|
| 210 | `RUNTIME.md`, `gates.log`, `backend-gates.log`, this report |
| 216 | `216-scenarios.md`, `216-timing.json`, `216-export-consistency.json`, `probe-options.ps1`, `probe-structure.ps1`, `probe-g01.ps1`, `timing-campaign.ps1`, `login.ps1`, `RUNTIME.md`, this report |
| 309 | `309-arms.md`, `309-arms.json`, `309-coverage.json`, `309-measure.ps1`, `probe-all.ps1`, `bidb-309.dump`, `backend-gates.log`, `RUNTIME.md`, this report |
| 314 | `314-rendered.md`, `314-palettes.json`, `314-g01-palette-E.png`, `314-dashboard.pdf`, `gates.log`, `RUNTIME.md`, this report |
| 315 | `315-scenarios.md`, `315-structure-2025.json`, `309-coverage.json`, `mkobi-g11-2025.png`, `mkobi-g11-2025.snapshot.json`, `probe-structure.ps1`, `extract-png-itxt.mjs`, `gates.log`, `RUNTIME.md`, this report |
| 316 | `316-rendered.md`, `316-weekly-960.png`, `316-probe.html`, `gates.log`, `RUNTIME.md`, this report |

---

## Appendix A - reproduction (the draft's §8, re-pointed)

Every command below runs in this worktree. `frontend/dist` is what the live stack mounts, so a
rebuild must be followed by the `app`/`rq-worker` recreate only if the bundle changed.

```powershell
# gates
npm --prefix frontend test -- --coverage.enabled=false <filters>
npm --prefix frontend run lint
npm --prefix frontend run build
.\Makefile.ps1 test-select <selection> -q
# equivalent explicit runner, if the wrapper is unavailable:
docker compose -p mkobi-test -f docker/docker-compose.test.yml run --rm --no-deps `
  -e COVERAGE_FILE=/tmp/.coverage test-app pytest -o cache_dir=/tmp/pytest_cache <selection> -q

# runtime target (database and redis volumes untouched)
docker compose -p mkobi-codex-6728938-live `
  --env-file C:\py_dev\mkobi\.ai\tmp\validate-impl\6728938-codex-queue\live.env `
  -f docker/docker-compose.yml -f docker/docker-compose.override.yml `
  -f .ai/tmp/evidence-89/live.override.yml up -d --no-deps --force-recreate app rq-worker

# callable evidence (every probe reuses the cached token)
pwsh -NoProfile -File .ai/tmp/evidence-89/login.ps1          # only when the token has expired
pwsh -NoProfile -File .ai/tmp/evidence-89/probe-options.ps1
pwsh -NoProfile -File .ai/tmp/evidence-89/probe-structure.ps1 -Year 2025
pwsh -NoProfile -File .ai/tmp/evidence-89/probe-g01.ps1
pwsh -NoProfile -File .ai/tmp/evidence-89/timing-campaign.ps1

# 309 paired arms (disposable copy only; never the live target)
pwsh -NoProfile -File .ai/tmp/evidence-89/309-measure.ps1

# export snapshot from a managed-chart PNG
node .ai/tmp/evidence-89/extract-png-itxt.mjs .ai/tmp/evidence-89/mkobi-g11-2025.png
```

The board-level check used to confirm this report changes no task state:
`uv run --no-sync python .ai/tools/roadmap.py check` -> exit 0, 48 warnings, unchanged.
