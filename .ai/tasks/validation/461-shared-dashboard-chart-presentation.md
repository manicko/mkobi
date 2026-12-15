# Validation report — Task 466: Verify shared dashboard chart presentation (batch 461, DAI-02, OBJ-023)

**Durable report title:** `Validation report — Task 466: Verify shared dashboard chart presentation (batch 461, DAI-02, OBJ-023)`
**Destination (verbatim copy by Implementor):** `.ai/tasks/validation/461-shared-dashboard-chart-presentation.md`
**Signed:** Validator — 2026-12-16
**Mode:** fresh independent validator session; read-only source and Git access. Writes only under ignored `.ai/tmp/` (`validate-466.md` and scratch `.ai/tmp/466/`). No tracked file, task, plan, test, generated artifact or Git state was modified.
**Worktree:** `C:\py_dev\mkobi\.worktrees\glowing-circuit` (branch `worktree/mkobi-glowing-circuit-fbc63695`)
**Pinned revision tested:** `32332161cb1baa304e1e84558a64397538ce7353` (HEAD; `git status --porcelain` empty; `git rev-parse HEAD` = `32332161cb1baa304e1e84558a64397538ce7353`)
**Task:** `.ai/tasks/todo/466-verify-shared-dashboard-chart-presentation.yaml` (amended; verifies 463, 464, 465; batch parent 461; milestone DAI-02; objective OBJ-023)
**Delivered work verified:** `a97fad6a` (463), `247e3844` (464), `02d35b95` (465); closure commits `a8b8de77`, `54aea43c`, `96774aeb`; done records `.ai/tasks/done/463-unify-dashboard-numeric-display_DONE.yaml`, `464-clarify-weekly-prior-year-line_DONE.yaml`, `465-label-incomplete-dashboard-years_DONE.yaml`.

---

## 1. Commands run at the pinned revision (exact results)

| # | Command | Result | Log |
|---|---|---|---|
| 1 | `.\Makefile.ps1 fe-test-fast managedChartPlotValues.test.ts managedChartConversion.test.ts ManagedChartRenderer.test.tsx ChartRenderer.test.tsx ManagedChartCard.test.tsx` | **5 test files passed, 355 tests passed, 0 failed** (Vitest 4.1.7; 12.57 s) | `.ai/tmp/466/fe-test-fast.log` |
| 2 | `npm --prefix frontend run build` | **Exit 0** — `tsc -b && vite build`, 2199 modules, built in 13.49 s (only expected >500 kB chunk advisory) | `.ai/tmp/466/build.log` |
| 3 | `.\Makefile.ps1 test-select -k dashboard_query -v` | **393 passed, 1 skipped, 5399 deselected** in 257.28 s (394 selected; the skip is pre-existing `test_dashboard_query_date_bound.py:401` planner-size skip). Includes all 6 new `test_dashboard_query_observed_range.py` tests and the existing `dashboard_query_coverage/options/api/calculations/comparable_ytd/deadline/entity_scope/generic_plan/snapshot/structure` selection | `.ai/tmp/466/test-select-dashboard_query.log` |
| 4 | `.\Makefile.ps1 config-check --contracts` | **verdict: clean (exit 0)** — `contracts.docker-engine` pass, `contracts.openapi-export` pass (`.ai/context/openapi.json` matches live app), `contracts.typescript-projection` pass | `.ai/tmp/466/config-check-contracts.log` |
| 5 | `npm --prefix frontend run check` | **Exit 0** — generated API contracts current for `frontend/src/shared/api/generated/api.ts` and `constraints.ts` | `.ai/tmp/466/contract-check.log` |
| 6 | `npm --prefix frontend run test -- --coverage.enabled=false ManagedDashboardView.test.tsx -t "draft entity toggle\|burst of three draft edits\|Apply after the draft edit"` | **1 file passed, 3 tests passed, 134 skipped** (19.91 s) | `.ai/tmp/466/draft-stability-tests.log` |
| 7 | `node .ai\tmp\466\verify-charts.mjs` (independent Vite-SSR fixture over real TS modules) | **92 checks, 0 failures** | `.ai/tmp/466/verify-charts-output.json`, `.ai/tmp/466/verify-charts-console.txt` |
| 8 | Host Pydantic model probes via `uv run --no-sync python -c ...` | `ChartObservedRange` serializes `{"coverage":"observed_only","observed_start":"2026-01-01","observed_end":"2026-11-30"}`; legacy `ChartResult` omits `observed_range`; missing `coverage`, `UNCOMPUTED` with bounds, one-sided bounds and reversed bounds all **REJECTED ValidationError**; `UNCOMPUTED` with null bounds accepted | Console output in this session |
| 9 | `node .ai\tmp\466\fetch-dashboard.mjs` (read-only API probe to isolated app `127.0.0.1:20402`) | Login 200; dashboard 200; options-only 200 with `coverage.coverage = "uncomputed"` and no invented dates; chart read 200 with **11/11 charts** carrying `observed_range = {"coverage":"observed_only","observed_start":"2026-11-30","observed_end":"2026-11-30"}`; query-level `coverage` remains separate (`observed_only`, 1 date) | `.ai/tmp/466/fixture-chart-response.json`, `.ai/tmp/466/fixture-options-response.json`, `.ai/tmp/466/fetch-dashboard.log` |
| 10 | `agent-browser` rendered probe (session `task466-b93ef0945d94`) on isolated stack | See §4; 11/11 charts `ready`, exact cutoff DOM codepoints, draft-stability probe; screenshot hash recorded | `.ai/tmp/466/rendered-evidence.json`, `rendered-evidence-summary.json`, `draft-stability-unapplied.json`, `rendered-dashboard-full.png` |

**Tool/environment versions:** `agent-browser --version` -> `agent-browser 0.45.0`; `npx playwright --version` -> `Version 1.66.0`; Node `v24.15.0`, npm `11.12.1`; Docker engine reachable; worktree test stack (`mkobi-test-glowing-circuit-fbc63695-test-db-1`/`test-redis-1`) left healthy as found. Main stack (`mkobi-app-1`/`mkobi-frontend-1` on :8010/:5173, mounted from `C:\py_dev\mkobi` at pre-fix code) was never used, modified or inspected for evidence.

---

## 2. Independent verification beyond the tests (fixtures)

All scratch is under ignored `.ai/tmp/466/`. `verify-charts.mjs` booted Vite in middleware mode against `frontend/` (no files written to the tree) and invoked the real `managedChartPlotValues.ts`, `managedChartConversion.ts`, `managedChartV2Figure.ts` and `managedDashboardState.ts` modules.

### 2.1 Shared numeric policy — absolute and percentage (92/92 checks passed)
- **Grouping separator:** `formatAbsoluteLabel(12345.6)` = `12` + `U+202F` + `346`; `formatAbsoluteLabel(-12345.6)` = `-12` + `U+202F` + `346`; `DIGIT_GROUP_SEPARATOR === '\u202F'`; `999999.5` -> `1 000 000`; `1_234_567_890` -> `1 234 567 890`.
- **Rounding/sign/zero:** nearest whole, ties away from zero; `-0.4` -> `0`; `formatPercent(-0.004)` -> `0%`; `formatPercent(-0.005)` -> `-1%`; `formatDurationAverage(12345.6)` -> `Av 12 346 s`.
- **Ratio conversion:** `formatPercent(0.34231)` -> `34%`; `formatPercent(0.2)` -> `20%`.
- **V1 annual absolute fixture (`stacked_bar`)**: raw y preserved `[12345.6, -12345.6, 0, null]`; labels `["12 346","-12 346","0",""]`; hover `["12 346","-12 346","0","no_data"]` (unavailable keeps its typed reason, never zero); y-axis explicit `tickmode:'array'`, no `tickformat`, grouped whole `ticktext` (`-10 000`…`10 000`), no decimals or SI `k`.
- **V1 annual share fixture**: raw y `[34.231, 0]`; labels/hover `["34%","0%"]`/`["34%","0%"]`; y-axis `tickvals [0,20,40,60,80,100]`, `ticktext ["0%",…,"100%"]`, `range [0,100]`, no `ticksuffix`.
- **V2 annual share fixture**: raw coordinate `34.231` preserved; `customdata` = `2026 · A<br>Value 12 346<br>Share 34%` (the former raw `Share 0.34231` defect fixed); label `34%`.
- **V2 profile share fixture**: hover `A · TV<br>Value 12 346<br>Share 34%`; percent x-axis exact `0%…100%`; caption `2026 (по 30.11)`.
- **V2 profile absolute + duration rail**: rail text and hover both `Av 12 346 s`; horizontal value axis explicit grouped `ticktext` with no `tickformat`; V1 profile absolute hover `12 346`, V1 profile share hover `34%`.
- **Scatter V1/V2**: V1 point hover `A — 3 active weeks, AWW 10`; V1 summary `2026: mean AWW 12 346<br>mean active weeks 12 346`; V2 profile-scatter hover `A<br>Weeks 2<br>Total rating 12 346<br>AWW 12 346`; captions `2026 (по 30.11)`.
- **Legacy baseline:** `git log 1c3e7b74..HEAD -- frontend/src/features/dashboards/ui/charts/ChartRenderer.tsx frontend/src/features/dashboards/ui/charts/chartConversion.ts` is empty; no legacy production file changed; `ChartRenderer.test.tsx` remains in the passing 5-file selection (regression baseline only).

### 2.2 Weekly comparison — both managed paths on a dense fixture
Fixture: 7 category weeks `2026-W01,W02,W03,W04,W05,W08,W09` with a missing comparison week (W03) and an unavailable prior (W09), on V1 `weeklyBarsWithPriorLine` and V2 `marketStack`:
- Prior trace `type:'scatter'`, `mode:'lines'`, `name:'Prior ISO year total'`, `connectgaps:false`, **no `marker` property / no marker trace**, `line: { color:'#000000', width:2 }`, no `dash`; V2 `legendrank` = groups+1 preserved; V1 prior `x` equals bar categories; V2 prior `x` equals all categories/periods.
- `y` preserves gaps as `null` (`[100,200,null,400,500,800,null]`); hover keeps formatted whole values (`100`, `400`) and reason text for gaps (not `0`); bar hover grouped (`12 346`); captions `2026 (по 27.11)` (and complete year `2026` plain).
- `COMPARISON_LINE_COLOR === '#000000'`; docs record `mode:'lines'`, no marker, 2 px, contrast 21:1/2.92:1.

### 2.3 Cutoff labels across families and coverage states
- **Exact literal/code points:** `formatYearCutoff(2026,'2026-11-30')` returns string with code points `[0x32,0x30,0x32,0x36,0x20,0x28,0x043F,0x043E,0x20,0x33,0x30,0x2E,0x31,0x31,0x29]` = `2026 (по 30.11)` (Cyrillic U+043F U+043E, ASCII spaces/parentheses/dot); zero-padded `2026 (по 05.01)`, leap day accepted; malformed `2026-1-5`, impossible day/month, year mismatch, null end all return `null`.
- **Complete year:** `2026-12-31` -> `2026` plain.
- **Placement matrix:** V1 annual (ticktext) `["2024","2026 (по 30.11)"]`; V1 grouped (trace name) `["2024","2026 (по 30.11)"]`; V1 annual share (ticktext); V2 annual market stack (ticktext); V2 comparable bars (trace name); weekly/profile/scatter families expose `cutoffCaption` with no duplicate in-plot year label.
- **Never a date on absent/unknown/empty state:** legacy-absent `observed_range: undefined` -> no cutoff ticktext/caption; `coverage:'uncomputed'` -> null; `observed_only` with null bounds -> null; empty chart states -> null; year-mismatched observed end -> null. `chartObservedRangeFrom` returns `{start:null,end:null}` for uncomputed/absent and the computed bounds only under `coverageIsComputed`.
- **Applied-scope changes:** fixture with `requested date_end 2026-12-15` but chart `observed_end 2026-11-30` labels `30.11`, and another accepted result with `observed_end 2026-06-15` labels `15.06`; filtered backend fixture `test_chart_bounds_apply_category_advertiser_audience_entity_and_dates` proves category/advertiser/audience/entity/date filters narrow each chart's own bounds while query-level coverage stays wider.
- **No client-clock inference/extra request:** `formatYearCutoff`/`chartCutoffLabel`/`latestShownYear` parse accepted `YYYY-MM-DD` text and numeric result fields only; no `Date`/`Date.now` calls in the cutoff path (the only `Date` usage in `managedChartPlotValues.ts` is the pre-existing UTC ISO-week label helper); no request/fetch code was added by 463–465; `observed_range` rides the existing chart read.

### 2.4 Chart-level contract `ChartResult.observed_range`
- **Model/contract:** `ChartObservedRange` has required `coverage: DashboardQueryCoverage` plus optional `observed_start`/`observed_end`; validator enforces both-bounds-or-neither, `observed_start <= observed_end`, and `UNCOMPUTED` carries no bounds; `ChartResult.observed_range` serializes omitted when `None` (`legacy`). OpenAPI `.ai/context/openapi.json` has `ChartObservedRange` with `required:["coverage"]` and `ChartResult.properties.observed_range`; generated `frontend/src/shared/api/generated/api.ts` matches (`npm check` and `config-check --contracts` clean). `CoverageMetadata` is unchanged.
- **Backend service/repo:** reductions for every chart family (annual totals/shares, comparable YTD, weekly current, profile segments, profile scatter/observed scatter, scatter group count) attach bounds computed per chart `graph_id` and full applied `RowScope`; COMPLETE, EMPTY and OUTPUT_LIMIT paths all pass `observed_range`; legacy serialization omits it. Bounded row-scope fallback (`chart_observed_bounds`, same `row_conditions` predicate) is limited to the stated scatter empty/unresolved and null-segment paths.
- **Backend tests:** all 6 new `tests/dashboard_packages/test_dashboard_query_observed_range.py` cases passed (`test_every_chart_family_publishes_its_complete_observed_range`, `test_per_chart_bounds_follow_each_chart_graph_not_query_coverage`, `test_chart_bounds_apply_category_advertiser_audience_entity_and_dates`, `test_profile_chart_honours_the_profile_year_scope`, `test_empty_and_refused_charts_carry_explicit_coverage_facts`, `test_options_only_and_legacy_payloads_never_invent_dates`), alongside all existing `dashboard_query` tests (393 passed, 1 pre-existing skip).
- **Live isolated API proof:** `fetch-dashboard.mjs` returned 11 charts each with `observed_range` (`observed_only`, 2026-11-30..2026-11-30), while options-only coverage was `uncomputed` with null counters. Query-level `coverage` stayed a separate object; frontend `chartCutoffLabel` reads `result.observed_range`, never `response.coverage` (`ManagedChartCard` keeps its query `Coverage`/`Query coverage` chrome separate and unchanged).

---

## 3. Documentation confirmation

- `docs/07-frontend/architecture.md` (463, 464, 465 diffs) matches the implementation: shared numeric policy in `managedChartPlotValues.ts`, V1/V2 figures, whole amounts/percentages, U+202F, ties away from zero, `-0` normalization, unavailable reasons not coerced to zero, explicit `tickvals`/`ticktext` instead of `~s`/bare `%`, raw coordinates/precision and no DB rounding, legacy renderer out of scope; shared weekly comparison `#000000`, `mode:'lines'`, no marker, 2 px, `connectgaps:false`, weeks/legend/hover preserved; chart-level cutoff source `ChartResult.observed_range`, `formatYearCutoff`/`chartCutoffLabel`, exact literal, complete-year plain `YYYY`, placements, caption testid, draft isolation, query coverage separation.
- `docs/02-dashboards/dashboards-managed-query-api.md` (465 diff) matches the implementation: `ChartResult.observed_range` field table, explicit coverage discriminator, inclusive per-chart/full-RowScope bounds, COMPLETE/EMPTY/OUTPUT_LIMIT attachment, legacy omission, fallback path, query-level `CoverageMetadata` unchanged. Both doc updates are present in commit `02d35b95` and are consistent with code; only wording/comment nits are recorded below.

---

## 4. Rendered evidence and capability status

**Tool probes passed:** `agent-browser --version` = `agent-browser 0.45.0`; `npx playwright --version` = `Version 1.66.0`.

**Isolation:** after another worktree session (470) had stopped the worktree dev stack mid-attempt, this validator started only the isolated backend services for project `mkobi-glowing-circuit-fbc63695` (`db`, `redis`, `migrate`, `app`, `rq-worker`; no frontend container — avoids the earlier Vite-optimizer OOM; logs `.ai/tmp/466/stack-up.log`, teardown `.ai/tmp/466/stack-down.log`). Built frontend `frontend/dist` at HEAD was served by the validator's own scratch static server `.ai/tmp/466/serve-dist.mjs` on `127.0.0.1:20407`, with same-origin `/api` proxied to the isolated app `127.0.0.1:20402`. The app bind-mounts the worktree `src`, so it ran HEAD `32332161`; the main stack was never used. After evidence capture, the browser, scratch server and validator-started dev containers were stopped; the test stack remains healthy; tree unchanged.

**Typed capability-unavailable verdict for the production Theiss reproduction dashboard:** the isolated worktree DB contains only `test_media_dash` and `task470 disposable dashboard` (`docker exec ... psql -U postgres -d bidb -tAc "select id,name from dashboards"`); the reported Theiss dashboard `fd995cf9-5c3e-441e-9a53-2785a452ee18` and its dataset are absent. The only stack serving that dashboard is the main checkout stack at `:5173/:8010`, which serves pre-fix main code and is explicitly prohibited; no seeding or main-stack access was attempted. Therefore **no rendered claim is made for the literal production Theiss reproduction dashboard**; this part is a typed `capability-unavailable` verdict per `docs/99-reference/browser-evidence-guide.md`.

**Rendered evidence actually observed (alternate Theiss-package template fixture):** dashboard `82f19afa-1e39-4a2d-ba95-0f10af332056` (task 470's disposable dashboard; Theiss package snapshot v2.0.0, 11 charts across all design families, 8 stored rows all observed `2026-11-30`), logged in through the UI with the worktree's isolated admin credentials (read from `.env`; never printed), selected audience `Adults`, clicked Apply, all 11 cards reached `data-chart-state="ready"`, 11 `.js-plotly-plot` graphs rendered:
- **Cutoff rendered exactly:** 8 caption-capable charts (`weekly-brand-comparison`, `duration-mix`, `ad-type-mix`, `distribution-mix`, `prime-mix`, `position-mix`, `channel-mix`, `weekly-weight-scatter`) rendered `data-testid="managed-chart-cutoff-*"` with text `2026 (по 30.11)` matching both string equality and code points `[50,48,50,54,32,40,1087,1086,32,51,48,46,49,49,41]` (Cyrillic U+043F U+043E, ASCII spaces). In-plot year labels: `annual-brand-volume` x tick `2026 (по 30.11)`, `annual-brand-share` x tick `2026 (по 30.11)`, `brand-year-comparison` legend `2026 (по 30.11)`; no duplicate captions on those three. All 11 cards therefore displayed the chart-level cutoff at the applied scope.
- **Numeric rendering:** labels `2` (annual volume / comparable), `100%` (all share families); profile share x axes rendered explicit `0%,20%,40%,60%,80%,100%`; duration chart legend rail `20 s`; weekly x axis preserved calendar label `30/11/2026`.
- **Weekly prior trace as rendered (`._fullData`):** `type:'scatter'`, `mode:'lines'`, name `Prior ISO year total`, legendrank 2, `line:{color:'#000000',width:2,dash:'solid'}`, `markerPresent:false`, `connectgaps:false`, `x:['2026-W49']`, `y:[null]`, customdata `no prior-period data`; legend lists `Brand A` and `Prior ISO year total`. **Observed limitation:** this fixture has no prior-year values, so Plotly drew no prior line path/markers (no `scatterlayer path` in DOM for this trace); the solid marker-free trace geometry is proven by the independent dense fixture and unit tests, not claimed as a drawn line in this rendered screenshot.
- **Draft-edit stability rendered probe (DIA-1/DIA-4):** wrapped `window.fetch` and `XMLHttpRequest`; toggled the `Brand A` entity draft twice. Recorded requests were options-only `POST .../package-query` with `chart_ids: []` (`options:["entity_ids"]`); **0 chart-bearing requests** (`chart_ids` non-empty = 0); all 11 `.js-plotly-plot` DOM sentinels and their first SVG path / first x-tick nodes stayed identical (11/11 same nodes); all 8 caption strings stayed identical; the UI showed `Unapplied changes` while charts stayed unchanged; Discard restored. Evidence: `.ai/tmp/466/draft-stability-unapplied.json` and `.ai/tmp/466/draft-stability-rendered.json`.
- **Screenshot artifact:** `.ai/tmp/466/rendered-dashboard-full.png` (113,717 bytes, SHA-256 `E13551A7D4B0E1C967ACBB2FF51CBF09611A66FAB9F6CEB06DF23FFC0E2D2192`); structured capture `.ai/tmp/466/rendered-evidence.json` (includes revision, branch, worktree, served-by note, fixture dashboard id) and `.ai/tmp/466/rendered-evidence-summary.json`; no console error output from `agent-browser errors`.

**Evidence status summary:** rendered evidence **observed** for an alternate Theiss-package template fixture at the pinned revision; literal production Theiss reproduction dashboard rendered evidence **typed capability-unavailable** (dataset absent in isolated DB; main stack prohibited). No rendered behavior is claimed beyond what was observed.

---

## 5. Per-criterion verification — Task 466 and stable-position mapping

| Stable position | Task 466 acceptance criterion (position order in file: 2 originals + 3 appended amendments) | Parent 461 AC1 mapping | OBJ-023 mapping | Verdict & evidence |
|---|---|---|---|---|
| **466-AC1** (original 1) | Cross-check axis, label and hover samples on absolute and percentage charts; cover full, incomplete and unknown periods; verify weekly comparison on a dense chart. | AC1: paired chart and hover numbers; legible weekly comparison. | C1 (numeric display), C2 (weekly comparison). | **PASS.** Independent 92-check fixture across V1/V2 absolute/share/profile/scatter with full/incomplete/unknown; dense 7-week fixture with gaps/unavailable on both weekly paths; focused tests 355/355; rendered Theiss-template fixture captions/ticks/labels. |
| **466-AC2** (original 2) | Record chart evidence for all OBJ-023 criteria and route failures to the owning member. | AC1: independent validation evidence. | C1, C2, C3. | **PASS.** All criteria verified below; no behavioral failure to route; non-blocking record/comment findings routed to 465/tech lead in §6; report destination named. |
| **466-AC3** (amended 1) | At the integrated revision draft edits leave plotted figure/numeric output stable without draft-driven chart read or render (DIA-1, DIA-4), and chart-level cutoff updates after Apply to applied-scope coverage on a filtered fixture. | AC1: draft edits leave plotted figure stable; accurate applied cutoff. | C3, DIA-1, DIA-4. | **PASS.** Rendered draft probe (only options-only requests, 0 chart requests, 11/11 plot nodes unchanged, captions unchanged); targeted view tests 3/3; `ManagedChartCard` rerender cutoff test in 355-file suite; conversion accepted-result cutoff change fixture (`30.11` -> `15.06`); backend filtered-scope tests prove applied bounds follow category/advertiser/audience/entity/date filters. |
| **466-AC4** (amended 2) | Verify chart-level observed-range contract on `ChartResult` (explicit coverage state + inclusive `observed_start`/`observed_end` per chart graph and full applied `RowScope`), not query `CoverageMetadata`, across managed V1/V2 on Theiss and alternate fixture/renderer; cover complete, incomplete, unknown, empty, legacy-absent; verify solid marker-free weekly comparison. | AC1: accurate applied cutoff; legible weekly comparison; Theiss + alternate fixture. | C2, C3; C1 renderer parity. | **PASS (with rendered-substitute caveat in §4).** Model/OpenAPI/TS contract proof; 6 backend tests; live isolated API 11-chart projection; complete/incomplete/unknown/empty/legacy fixture checks; V1/V2 weekly trace assertions (`mode:'lines'`, no marker, `#000000`, width 2, `connectgaps:false`, weeks/gaps/legend/hover); rendered on Theiss-package template fixture; production Theiss rendered target typed unavailable (not claimed). |
| **466-AC5** (amended 3) | Write independent durable validation report under `.ai/tasks/validation/` pinned to tested revision and mapped by stable position to parent 461 AC1 and OBJ-023/C1–C3, including backend and contract proof for chart-level response change and confirmation of `docs/07-frontend/architecture.md` + `docs/02-dashboards/dashboards-managed-query-api.md`; route failures to owning member. | AC1: independent validation report. | C1, C2, C3. | **PASS.** This report is the durable report (copy to `.ai/tasks/validation/461-shared-dashboard-chart-presentation.md` by Implementor); pinned revision, stable-position mapping, backend/contract proof and both docs confirmed in §1–§3; findings routed in §6. |

**OBJ-023 criterion roll-up**
- **C1 — PASS:** One shared unit-aware formatter owns whole amounts/whole percentages, U+202F grouping, ratio-to-percentage-point conversion, negative/zero/unavailable distinction, explicit non-`~s` ticks, identical label/hover policy across V1/V2 managed paths; verified by 92-check fixture, tests, and rendered labels/ticks.
- **C2 — PASS:** Weekly previous-year comparison on both managed paths is solid, marker-free, contrasting `#000000` 2 px, `connectgaps:false`, retains weeks, gaps, legend and formatted hover; verified by dense fixture on V1/V2 and rendered `_fullData` trace config (line path not drawn in rendered fixture due no prior-year row — not claimed).
- **C3 — PASS:** Every chart with incomplete latest year visibly shows the inclusive actual cutoff from its chart-level `observed_range` in exact format `2026 (по 30.11)` (`U+043F U+043E`, ASCII spaces, zero-padded DD.MM), complete year plain `YYYY`; unknown/uncomputed/empty/legacy-absent never produce a date; applied-scope changes follow accepted result; draft edits do not mutate caption/render; no extra chart request or client clock; verified by fixtures, tests, backend/live API and rendered 11-chart Theiss-package fixture.

---

## 6. Findings by severity

### Critical
None.

### Major
None.

### Minor

**F-1 — Task 465 feature commit lacks the required task-id/milestone trace (process rule).**
- **Evidence:** `02d35b95` subject is `feat(dashboards): add per-chart observed range and year cutoff labels`; its body contains neither `465` nor `DAI-02` (`git show 02d35b95 --format="%B" --no-patch | Select-String -Pattern "465|DAI-02"` -> no match). Closure commit `96774aeb` names `465` in subject and body but not `DAI-02`. `docs/00-overview/development-process.md:150–151` requires a commit completing a task to name the task id and its milestone in subject or body.
- **Impact:** weakened surviving trace from the code commit to the work; recoverable through `96774aeb` (body names `465` and `02d35b95`) and the DONE record, so no behavior or evidence loss. 463 (`a97fad6a`, `a8b8de77`) and 464 (`247e3844`, `54aea43c`) correctly use `feat(463, DAI-02)`/`chore(...)` styles.
- **Routing:** 465 implementor / Tech Lead process note at acceptance; do not rewrite shared history unless maintainers require it. No code rework.

**F-2 — Task 465 record `files` list is stale relative to the delivered production edits.**
- **Evidence:** `02d35b95` changed `frontend/src/features/dashboards/ui/charts/managedChartPlotValues.ts` (cutoff formatter/latest year) and `frontend/src/features/dashboards/ui/charts/ManagedChartRenderer.tsx` (caption element) but neither path is in `.ai/tasks/done/465-label-incomplete-dashboard-years_DONE.yaml` `files`; the declared `ManagedChartCard.tsx` target was not changed. Both added files are substantively required by 465 AC/description and research 462 §5.2–5.3 / plan 106; tests files are normal unlisted test edits.
- **Impact:** target inventory no longer describes the real edit surface; no unrelated behavior introduced and docs/tests match code. `DOC-UPDATE`/record scope note.
- **Routing:** 465 record / Tech Lead; append record note or future `files` hygiene; no rework.

**F-3 — Production Theiss reproduction rendered evidence unavailable (typed capability-unavailable); rendered evidence is for a Theiss-package template fixture.**
- **Evidence:** isolated worktree DB dashboards = `test_media_dash`, `task470 disposable dashboard` only; no `fd995cf9-...` Theiss dataset; main stack is pre-fix and prohibited. Rendered proof captured on Theiss package v2.0.0 fixture dashboard `82f19afa...` at pinned revision with its limits (one date, one brand, no prior-year series). See §4.
- **Impact:** policy and exact user-visible cutoff/labels are rendered-verified on the Theiss template, but the literal production Theiss reproduction dashboard view was not observed. Not a code defect; explicitly not claimed. If parent 461 AC1 is read as requiring the literal production Theiss rendered view, this is an outstanding evidence gap (owner Tech Lead/validator; needs approved isolated Theiss dataset or staged origin).
- **Routing:** Tech Lead at parent 461 acceptance; accept the typed-unavailable + alternate Theiss-template fixture evidence explicitly or record a bounded evidence exception.

**F-4 — Stale inline comment in `managedChartConversion.ts`.**
- **Evidence:** line 784 still describes “Weekly stacked bars with a gray prior-ISO-year total line (G04)”, while 464 changed the line to solid `#000000` (production docs/07 updated correctly).
- **Impact:** misleading internal comment only; `DOC-UPDATE` minor.
- **Routing:** 464/465 implementor on next touch; non-blocking.

**F-5 — Query API doc wording ambiguity on bound presence.**
- **Evidence:** `docs/02-dashboards/dashboards-managed-query-api.md` says “`observed_start` and `observed_end` are always both present or both absent”; the model serializes an EMPTY computed payload with both keys present and values `null` (`test_empty_and_refused_charts_carry_explicit_coverage_facts`), while legacy omits the field. Code/contract behavior is correct; wording could be read as key presence.
- **Impact:** documentation clarity only; `DOC-UPDATE` minor. Suggest “both bounds are set or both are `null`”.

### Advisory

**A-1 — `chartObservedRangeFrom` helper is exported/tested but has no production caller.**
- `managedChartState.ts::chartObservedRangeFrom` (added by 465) is referenced only by `managedChartPlotValues.test.ts`; the cutoff rendering path gates directly inside `chartCutoffLabel` via `coverage === OBSERVED_ONLY`. `docs/07-frontend/architecture.md` names `chartObservedRangeFrom` as gating the chart range through `coverageIsComputed`. Gate behavior is correct either way; consider using the helper in the cutoff path/export consumer or documenting it as a consumer seam rather than an active cutoff gate (`BEST-PRACTICE`/`DOC-UPDATE`).

**A-2 — Tested revision contains unrelated in-flight work outside batch 461.**
- `32332161` includes merge `27a3d7c6` (plan 107 Import Monitor, PA-ING-07, batch 471) and 469 upload-chip changes (`be2413c6`, `32332161`, plus `docs/00-overview/decision-register.md` THF-14). None touches chart presentation files (verified `git show --name-only` and file diff), and the chart test/build/contracts are clean at this revision; record the revision scope at batch acceptance so unrelated merge material is not attributed to batch 461.

---

## 7. Regression routing to owning members

- **463 (numeric display):** no regression found. All absolute/share/negative/zero/unavailable/axis/hover checks pass; no rework.
- **464 (weekly comparison):** no behavioral regression found. Only F-4 stale comment (advisory/minor docs hygiene); no rework.
- **465 (cutoff/observed-range contract/docs):** no behavioral regression found. F-1 (commit trace), F-2 (record `files` drift), F-3 (rendered-substitute acceptance), F-4 (stale comment), F-5 (doc wording), A-1 (unused helper) are record/documentation clarifications; none requires code rework for correctness. No finding routes as a blocking defect.

---

## 8. Checks not run

- Full frontend suite (`107 files / 2346 tests` claimed by 463), `fe-lint`, backend full `test`/`test-all`/`check`, `config-check --offline/--guarded`, and migration drift checks were not run by this verification; only the task 466 `tests_to_run` plus targeted draft tests, independent fixtures, host model probes and contract checks were run.
- No rendered verification of the literal production Theiss dashboard `fd995cf9-5c3e-441e-9a53-2785a452ee18` (dataset absent in isolated DB; main stack prohibited) and no upload/reset/browser interaction flow was exercised beyond the chart presentation and draft-stability probe on the alternate Theiss-package fixture.
- No test/plan/task/doc edits, no Git mutations, no commit-message rewrite, and no `roadmap.py check` were performed.

---

## 9. Verdict

**VERDICT: `ACCEPTED WITH ADVISORIES`**

**Task 466 may be accepted on this evidence.** All required task commands pass at pinned revision `32332161cb1baa304e1e84558a64397538ce7353` (355 frontend tests, build, 393 passed/1 pre-existing skipped backend `dashboard_query`, contract checks clean, independent 92-check fixture clean); the chart-level `ChartResult.observed_range` contract, applied-scope cutoff behavior, draft-edit stability, numeric/weekly presentation and documentation are independently verified; the durable report with stable-position mapping to parent 461 AC1 and OBJ-023/C1–C3 is delivered here for verbatim copy to `.ai/tasks/validation/461-shared-dashboard-chart-presentation.md`.

**Batch parent 461 may be accepted with advisories on this evidence.** There are no critical or major findings and no blocking code rework for 463, 464 or 465. Acceptance should explicitly carry: (1) the rendered evidence is for an alternate Theiss-package template fixture at the pinned revision, while literal production Theiss reproduction rendered evidence is typed `capability-unavailable` (F-3) — accept that substitute explicitly or record a bounded evidence exception; (2) the 465 commit-trace/record hygiene findings (F-1, F-2) at the acceptance record; (3) the minor doc/comment/helper advisories (F-4, F-5, A-1); and (4) the tested revision also contains unrelated merge/upload-chip work (A-2) that batch 461 must not attribute to itself.

*Signed: **Validator** — 2026-12-16 at `32332161cb1baa304e1e84558a64397538ce7353`.*
