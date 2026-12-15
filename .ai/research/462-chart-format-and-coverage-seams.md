# Task 462 research report — Chart format and coverage seams

**Durable report title:** `Task 462 research report — Chart format and coverage seams` (for 463–466 and batch 461 acceptance)
**Report path:** `.ai/tmp/462/report.md`
**Signed:** Researcher
**Date:** 2026-12-15
**Revision inspected:** `1c3e7b74252e357a63b456e85cbe797550e02f81` (worktree HEAD, branch `worktree/mkobi-glowing-circuit-fbc63695`; clean at inspection)
**Task:** `.ai/tasks/todo/462-research-chart-format-and-coverage-seams.yaml` — member of batch parent `461`, milestone `DAI-02`, objective `OBJ-023`
**Scope of evidence:** read-only source/Git inspection, read-only baseline tests, scratch fixtures under `.ai/tmp/462/`. No tracked file changed, no Git mutation, no task moved.

## Commands run (pinned revision)

| Purpose | Command | Result |
|---|---|---|
| Revision/state | `git rev-parse HEAD`, `git status --porcelain`, `git branch --show-current` | `1c3e7b74252e357a63b456e85cbe797550e02f81`; tree clean; `worktree/mkobi-glowing-circuit-fbc63695` |
| Baseline frontend tests | `.\Makefile.ps1 fe-test-fast managedChartPlotValues.test.ts managedChartConversion.test.ts ManagedChartRenderer.test.tsx ChartRenderer.test.tsx ManagedChartCard.test.tsx` | **5 test files passed, 316 tests passed, 0 failed**, 11.12 s (Vitest 4.1.7; log `.ai/tmp/462/fe-test-fast.log`) |
| Separator/rounding fixture | `node .ai\tmp\462\numeric-fixture.mjs` | Output `.ai/tmp/462/numeric-fixture-output.txt` |
| Weekly stroke contrast fixture | `node .ai\tmp\462\contrast-fixture.mjs` | Output `.ai/tmp/462/contrast-fixture-output.txt` |
| Coverage fixture | `.ai/tmp/462/coverage-fixture.json` | Synthetic response/chart coverage comparison; facts pinned from source below |

**Scratch artifacts (not production):**
- `.ai/tmp/462/numeric-fixture.mjs` / `numeric-fixture-output.txt` — U+202F grouping, negative, zero, rounding, raw ratio vs percentage points.
- `.ai/tmp/462/coverage-fixture.json` — chart-specific coverage vs query-level `CoverageMetadata`, `comparable_ytd`, `weekly_periods`, profile rows, raw ratio/percentage behaviour.
- `.ai/tmp/462/contrast-fixture.mjs` / `contrast-fixture-output.txt` — WCAG contrast of comparison-line candidates across the five supported palettes and white plot background.
- `.ai/tmp/462/fe-test-fast.log` — baseline test output.

---

## 1. Pinned source trace

All line numbers and symbols are at `1c3e7b74252e357a63b456e85cbe797550e02f81`.

### 1.1 Numeric formatting sources

| File + symbol | Pinned observation |
|---|---|
| `frontend/src/features/dashboards/ui/charts/managedChartPlotValues.ts::COMPARISON_LINE_COLOR` (L4) | `'#7f7f7f'` — shared comparison-line token. |
| `managedChartPlotValues.ts::numericValue` (L17–20) | Returns finite `TypedValue.value` or `null`; preserves real `0`, never coerces. |
| `managedChartPlotValues.ts::toPercent` (L22–24) | `fraction * 100` — fraction→percentage points. |
| `managedChartPlotValues.ts::wholeNumber` (L35–40) | Rounds ties away from zero (`Math.sign(value) * Math.round(Math.abs(value)) + 0`), normalises `-0` to `'0'`, plain digits without grouping; BigInt fallback past `1e21`. |
| `managedChartPlotValues.ts::formatPercent` (L43–45) | `${wholeNumber(toPercent(fraction))}%` — converts ratio fraction first, then rounds whole percentage points. |
| `managedChartPlotValues.ts::formatDurationAverage` (L47–49) | `Av ${wholeNumber(seconds)} s` — duration average label inherits `wholeNumber`. |
| `managedChartPlotValues.ts::formatAbsoluteLabel` (L51–53) | `wholeNumber(value)` — ungrouped whole amount today. |
| `managedChartConversion.ts::absoluteValueAxis` (L296–299) | `tickformat: '~s'` — Plotly SI abbreviation (`12.3k`), **not** grouped whole amounts. |
| `managedChartConversion.ts::percentValueAxis` (L302–305) | `ticksuffix: '%'`, `range: [0,100]` — no explicit whole/grouped tick formatting. |
| `managedChartConversion.ts::formatCount` (L326–328) | `toLocaleString('en-US')` — only used in output-limit sentence (L340–354), not chart data; comma grouping. |
| `managedChartConversion.ts::formatHoverValue` (L626–629) | `String(numeric)` — raw precision hover; gap is empty. |
| `managedChartConversion.ts::segmentLabel` (L632–639) | `formatAbsoluteLabel` when `chart.segment_labels === 'absolute'` else `formatPercent(share)`. |
| `managedChartV2Figure.ts::valueText` (L700–704) | `String(value)` for finite value, else unavailable-reason text — raw precision and **raw share fraction** in customdata. |
| `managedChartV2Figure.ts::barTrace` (L735–771) | Drawn labels use `formatAbsoluteLabel`/`formatPercent` (L750); customdata emits `Value ${valueText(absolute)}` and `Share ${valueText(share)}` (L751–756) → `Share 0.2` / `Share 0.34231` defect. |
| `managedChartV2Figure.ts::totalLabel` (L774–777) | `formatAbsoluteLabel(total)` or unavailable text. |
| `managedChartV2Figure.ts::stackTotals` (L814–832) | Drawn annotation text uses `totalLabel`, hovertext uses raw `valueText(annotation.value)` (L829). |
| `managedChartV2Figure.ts::durationRail` (L1014–1026) | Label `formatDurationAverage`, hovertext `${String(seconds)} s` raw (L1024). |
| `managedChartV2Figure.ts::profileStack` (L1518–...) value axis (L1561–1563) | `share` axis `{ ticksuffix: '%', range: [0,100] }`; absolute axis `{ tickformat: '~s' }`. |
| `managedChartV2Figure.ts::railAxis` (L1712–1724) / `profileScatterFigure` (L2077–2176) | G11 numeric rails declare **no** `tickformat`; hover customdata `Weeks ${observed_weeks}`, `Total rating ${total_rating}`, `AWW ${aww}` raw (L2142–2143); drawn point labels are identity names only (`labelAnnotation`, L2203–2215). |
| `managedChartConversion.ts::scatterFigure` | V1 scatter axes declare no numeric `tickformat` (L1098–1099); `hoverLine` uses `${x} active weeks, AWW ${y.toFixed(1)}` (L1167–1169); `summaryLine` uses `toFixed(1)` (L962–968). |

Unit source by path:
- Managed V1 `convertManagedChartPresentation` (`managedChartConversion.ts` L1233–1277) dispatches on `PackageChartDefinition` (`chart.kind`, `chart.period`, `chart.segment_labels`). Share/percent charts read `row.values.share` (fraction) and convert via `toPercent` for axis/hover/percent labels; absolute charts read `row.values.value`. Scatter reads `scatter_points` weeks/AWW; duration reads seconds annotation.
- Managed V2 `convertManagedChartPresentation` with `v2` → `convertManagedV2Figure` (`managedChartV2Figure.ts` L2256–2267) dispatches on `chart.kind`/`chart.period`/`chart.segment_field`. `barTrace` uses `series.shareWidth`/`series.shareLabel` to select `share` vs absolute; percent axes use `ticksuffix '%'`; G11 uses `ProfileScatter` fields `observed_weeks`, `total_rating`, `aww`.
- Legacy/unmanaged has no unit metadata at all (see §2).

### 1.2 Weekly previous-year comparison sources

| Path | Pinned observation |
|---|---|
| Managed V1 `managedChartConversion.ts::weeklyBarsWithPriorLine` (L725–814) | Prior trace L780–791: `type: 'scatter'`, `mode: 'lines+markers'`, `connectgaps: false`, `line: { color: COMPARISON_LINE_COLOR, dash: 'dot' }`, `marker: { color: COMPARISON_LINE_COLOR }`; hover `priorHover` built with raw `String(prior)` (L777). |
| Managed V2 `managedChartV2Figure.ts::marketStack` weekly branch (L906–919) | Prior trace L912–918: `mode: 'lines+markers'`, `connectgaps: false`, `line: { color: COMPARISON_LINE_COLOR, dash: 'dot' }`, `marker: { color: COMPARISON_LINE_COLOR }`; customdata `valueText(prior.get(id))` raw. |
| Shared token `managedChartPlotValues.ts::COMPARISON_LINE_COLOR` (L4) | `#7f7f7f`. |
| Palette module `managedChartPalette.ts::CHART_PALETTES` (L107–138), `entitySeriesStyle` (L187–192), `assignEntitySeriesStyles` (L286–313) | Weekly bar fills come from `palette.brand` (10 colours), `palette.others` (`kind:'others'`), and derived `hsl(... 65% 50%)` overflow; palettes A–E are supported (`CHART_PALETTE_IDS`, L7–8; default `D`). V2 figure background is `paper_bgcolor: '#ffffff', plot_bgcolor: '#ffffff'` (`managedChartV2Figure.ts` L181). |
| Legacy `ChartRenderer.tsx` / `chartConversion.ts` | No previous-year trace concept; `makeTrace` only emits bar/scatter/pie traces with no sibling comparison styling (`chartConversion.ts` L340–348). |

### 1.3 Coverage/cutoff sources

| File + symbol | Pinned observation |
|---|---|
| `frontend/src/features/dashboards/ui/managed/ManagedChartCard.tsx::coverageText` (L127–138), props L88, render L328/L339 | Card receives **query-level** `response.coverage`; displays it in V1 scope inline and V2 disclosure (`Query coverage`). `coverageIsComputed` gates on `OBSERVED_ONLY`; uncomputed shows nothing. |
| `ManagedChartCard.tsx` title/heading (L243–246), comparable details (L340–347) | Only `chart.title`/chart id heading; comparable cutoff shown only inside V2 disclosure detail. **No year label or cutoff caption exists in frontend source.** |
| `ManagedDashboardView.tsx` L321–329, L665–667, L2119, L2390–2393 | Passes `response.coverage` (one generation-level object) into every `ManagedChartCard`. |
| `frontend/src/features/dashboards/model/managedDashboardState.ts::coverageIsComputed` (L557–561), `observedRangeFrom` (L563–575) | `OBSERVED_ONLY` is computed; `UNCOMPUTED` yields `{start:null,end:null}` and must never be read as zero dates (DIA-4). |
| `frontend/src/shared/types/managedDashboard.types.ts` | `ChartResult` L295–324 has **no** coverage/observed-range field; `CoverageMetadata` L361–367; `QueryScope` L342–358 (incl. `date_start/date_end/profile_year/iso_year/weekly_periods`); `QueryWeekScope` L329–340; `ComparableYTD` L204–215 (`cutoff`, `windows[].observed_start/observed_end`). |
| `src/mkobi/models/dashboard_query.py::CoverageMetadata` (L634–649) | Fields `coverage`, `observed_start`, `observed_end`, `observed_date_count`, `observed_gaps`; required `coverage` state; default `UNCOMPUTED` on response (L760–771). |
| `dashboard_query.py::ChartResult` (L495–544) | No per-chart coverage/observed field; additive omitted fields pattern (`comparable_ytd`, `metric_coverage`, etc.). |
| `dashboard_query.py::ComparableYTD` / `ComparableYTDWindow` (L370–384) | `cutoff: date`, `windows[].observed_start/observed_end`; only produced for `comparable_ytd` period charts. |
| `dashboard_query.py::QueryScope` / `QueryWeekScope` (L603–631 / L567–600) | `date_start/date_end` are scope dates (from request interval, see service); `weekly_periods` carry `week_start/week_end/effective_start/effective_end/current_partial_week`. |
| `src/mkobi/services/dashboard_query_service.py` L905–915, `::_coverage` (L3123–3148) | Chart reads compute `_coverage`; options-only reads return `CoverageMetadata(coverage=UNCOMPUTED)`. `_coverage` picks `graphs[definition.layout.sections[0].chart_ids[0]]` (Theiss first section chart is `annual-brand-volume`, `layout.json` L5) and calls `repo.observed_range(common_graph_id, dashboard_id, request.audience, db)` — **one chart's graph, audience only**. |
| `dashboard_query_service.py::_base_scope` (L1301–1315), `::_chart_scope` (L1317–1335), `::_query_scope` (L2651–2659) | Scope date bounds come from `request.date_interval.start/end` (requested interval), not observed data; `profile_year` is selected/latest structure year; scatter `chart_scope` uses `current_start`/`reference_date` requested window (L2299–2313). |
| `dashboard_query_service.py::_finalize` (L2520–2649) | Builds each `ChartResult`; attaches `comparable_ytd`, `metric_coverage`, etc.; no chart observed range. EMPTY/OUTPUT_LIMIT paths carry no rows but still attach `metric_coverage`; no date coverage. |
| `dashboard_query_service.py::_weekly_chart` (L1682–1809) | `weekly_periods` built at L1743–1781 from returned `(year, week)` buckets; `effective_start=max(scope.date_start or week_start, week_start)`, `effective_end=min(scope.date_end or week_end, week_end)` — week/request clipping, not observed day. |
| `dashboard_query_service.py::_comparable_ytd_chart` (L1443–1564) | `repo.comparable_ytd_bounds` yields earliest/cutoff; windows built with observed bounds per year; `ComparableYTD` attached L1547–1563. |
| `dashboard_query_service.py::_profile_chart` (L1838–1852) | `profile_year` selected or `latest_profile_year`; rows have group/segment keys only. |
| `src/mkobi/db/repositories/dashboard_query_repo.py::observed_range` (L560–590) | SQL predicates only `dashboard_id`, `graph_id`, optional `audience`; **ignores** `row_conditions` filters (category, advertisers, entity_scope, date_interval, profile_year) and is not per chart. |
| `dashboard_query_repo.py::row_conditions` (L402–469) | The full applied predicate: audience, category, entity_scope categories/entities, advertisers, date_start/date_end, profile_year. Every chart reduction uses it via `_filtered_relation`/reduction helpers. |
| `dashboard_query_repo.py::_observed_bounds` (L1837–1873) | Existing min/max text-date aggregate using `row_conditions`; currently used only by date option vocabulary (`option_page`, L1622–1624), **not** chart coverage. |
| `dashboard_query_repo.py::comparable_ytd_bounds` (L790–805), `comparable_ytd_totals` (L807–873) | Bounds use `row_conditions(...finite_date_bounds=True)`; totals return per-year `observed_start`/`observed_end`. |
| `dashboard_query_repo.py::weekly_current` (L937–992), `profile_segments` (L1042+), `profile_scatter` (L1877+) | Reductions group by year/ISO week/group/segment or entity; no day/month projection returned to the client. |
| `managedChartV2Figure.ts::weekTotals` (L788–799), `barTrace` totals (L747–756) | Weekly `Total` hover already comes from `totalLabel` (formatted); no coverage dates. |

---

## 2. Explicit scope decision — legacy/unmanaged renderer

**Decision: `ChartRenderer.tsx` and `chartConversion.ts` are OUT OF SCOPE for 463–465 (and not changed by them).**

Rationale against `OBJ-023`: OBJ-023 applies the rules “across all chart types in current and future dashboard templates.” In this repository a dashboard template is a managed package definition (`PackageChartDefinition` / package binding) rendered through the managed presentation path; `DashboardView.tsx` (L17–21, L41–60) routes a present package binding to `ManagedDashboardView` and only an absent binding to the **preserved legacy** `UnmanagedDashboardView` → `ChartRenderer` (L489). The managed renderer covers both managed versions: V1 managed (`convertManagedChartPresentation` without `v2` → `annualBars`, `annualShareBars`, `weeklyBarsWithPriorLine`, `profileStack`, `scatterFigure`) and V2 managed (`convertManagedChartPresentation` with `v2` → `convertManagedV2Figure` → `marketStack`, `comparableBars`, `profileStack`, `profileScatterFigure`). Those V1/V2 managed paths are the “renderer entry points” the shared policy must unify; they include every current managed chart kind and all future package templates because dispatch is on declared capabilities, not chart code.

The legacy path cannot inherit the policy without a new generic contract:
- `GraphDataWithConfig` (`frontend/src/shared/types/api.types.ts` L300–349) has no measure unit (absolute/percent/duration/AWW), no chart-level coverage and no typed reason; `ChartRenderer.tsx::convertToPlotlyData` (L224–258) builds plain bar/scatter/pie traces with `makeTrace`, and `convertChartLayoutToPlotly` (`chartConversion.ts` L221–251) passes only title/axis title/type/range/showlegend/height/width/template, with no `tickformat`, hover template, customdata or labels. Legacy `chartConversion.ts` L340–348 has no comparison trace concept.
- The legacy serviced data pipeline is explicitly the legacy aggregate/static-filter path (`DashboardView.tsx` L17–21). It is not a dashboard template and is not the reproduction case (Theiss is a managed package dashboard).
- `ChartRenderer.test.tsx` / `chartConversion.ts` remain in 463–465/466 `tests_to_run` as **regression baseline only** (they pass unchanged), not as files to edit. No member 463–465 needs `files` widening for legacy.
- Route back: if a future maintainer ruling brings generic legacy dashboards into the shared presentation policy, that needs a new contract for unit and chart-level coverage on the generic graph payload and a separate plan-tasks task; a research verdict cannot narrow or expand mandatory scope on its own. This scope decision is recorded as a residual scope item (`SCOPE-LEGACY-462`) with evidence at this revision.

---

## 3. Numeric policy decision (for task 463)

### 3.1 Exact grouping separator: U+202F NARROW NO-BREAK SPACE

The problem statement’s exact example was inspected in `.ai/problems/05_dashboard_chart_presentation_problems.md` L24 (UTF-8 codepoints): `` `12 346` `` and `` `-12 346` `` contain **`U+202F` NARROW NO-BREAK SPACE** between digit groups (not ASCII space U+0020, not U+00A0 NBSP). Scratch output confirms: `"12\u202F346"` → `31 32 202f 33 34 36` (`.ai/tmp/462/numeric-fixture-output.txt`).

**Decision:** use `U+202F` as the single chart-measure grouping separator. Justification:
- It is the literal separator in the problem’s acceptance example, so the rendered text and test expectations match exact code points.
- It is visible (unlike a zero-width separator) and non-breaking (unlike ASCII space), so an axis/tooltip number never wraps or splits at the group boundary.
- It is independent of locale: `toLocaleString('en-US')` yields `,` and the runtime/browser default locale can vary; the shared formatter must be deterministic without locale state.
- `formatCount` (`managedChartConversion.ts` L326–328) stays as-is for the output-limit refusal sentence (chrome text, not a chart measure), unless a later documentation/UI task chooses otherwise; DCP-02/DCP-03 target chart measures.

### 3.2 Rounding, sign, zero and unavailable

Use the existing `wholeNumber` semantics (L35–40) and add grouping there so `formatAbsoluteLabel`, `formatPercent`, and `formatDurationAverage` inherit one policy:
- **Rounding:** nearest whole number, ties away from zero (`12345.6 → 12 346`; `-12345.6 → -12 346`; `3.5 → 4`; `-3.5 → -4`). No decimal fraction is displayed on chart measures.
- **Sign/grouping order:** sign is emitted before the grouped magnitude (`-12 346`), grouping applies to integer digits only; preserve BigInt plain-digit path past `1e21` (no exponent notation), grouping those digits too.
- **Zero:** a real observed zero (`TypedValue.value === 0`, reason `null`) displays `0` (or `0%`). `-0` and negative values rounding to zero display `0`/`0%`, never `-0`/`-0%` (existing normalization at L36–37 must survive grouping).
- **Unavailable:** a null `TypedValue` is never formatted as zero. Drawn labels remain empty/omitted as today (`segmentLabel` L632–639 returns `''`; `barTrace` text L750 returns `''`; `totalLabel` keeps its unavailable text where a total annotation is drawn); hover keeps its typed reason text (`gapReason` / `UNAVAILABLE_REASON_TEXT` / `valueText` reason branch). Do not replace a reason with `0` or `0%`.
- **Ratio → percentage points:** for share/percent fields, keep `toPercent(fraction) = fraction * 100` (`managedChartPlotValues.ts` L22–24) before whole rounding. `0.34231` → `34.231` pp → `34%`; `0.34` → `34%`; `0.2` → `20%`. Up to three decimals in percentage points before display is allowed; **do not add database-side rounding** (raw precision default per batch constraint/plan 106; avoids proving the optional three-unit bound). Chart coordinates/aggregates stay raw; only the display strings change.
- **Data labels vs coordinates:** Plotly `x`/`y` numeric arrays keep full precision (`barTrace` values L749; share bars multiply by 100 for the 0–100 axis only; scatter coordinates in L2107–2143 stay raw). Only text/customdata/ticktext use the formatter.

### 3.3 Formatter mapping per surface and path

One shared policy should expose (names indicative; 463 chooses exact symbol): grouped whole absolute formatter (`formatAbsoluteLabel` via grouped `wholeNumber`), whole percent formatter (`formatPercent`), duration formatter (`formatDurationAverage`), and a value-with-reason hover formatter that preserves unavailable reasons. **Axis ticks** must use the shared formatted text, not Plotly's SI `~s` or auto decimals: compute explicit `tickvals`/`ticktext` from the shared formatter (the figure already uses explicit `ticktext` for categorical axes, e.g. `managedChartV2Figure.ts` `categoricalAxis`/weekly labels L952–954), or an equivalent locale-free formatting seam; bare `tickformat: '~s'` (V1 `absoluteValueAxis`, V2 profileStack absolute) and bare `ticksuffix: '%'` (V1 `percentValueAxis`, V2 profileStack share) do not satisfy DCP-03. Dates and identity labels (weekly `DD/MM/YYYY`, year category ids, group/segment names, league/code identifiers) keep their own formats.

| Path / surface | Current (pinned) | Required by DCP-01..03 |
|---|---|---|
| Shared `formatAbsoluteLabel` / `wholeNumber` (`managedChartPlotValues.ts` L35–53) | Plain ungrouped digits. | Group with `U+202F`; preserve rounding/negative/zero/BigInt behaviour. |
| Shared `formatPercent` (L43–45) | Already fraction→pp then whole rounding; ungrouped (unlikely >999%). | Inherit grouped wholeNumber + `%`. |
| `formatDurationAverage` (L47–49) | `Av ${wholeNumber(seconds)} s` ungrouped. | Inherit grouping; format consistent with duration hover. |
| V1 absolute ticks: `annualBars` (L606), `weeklyBarsWithPriorLine` (L802), `profileStack` absolute (L922) via `absoluteValueAxis` (L296–299) | `tickformat: '~s'` (SI abbreviation). | Explicit grouped whole tick labels from shared formatter (no SI abbreviation). |
| V1 percent ticks: `annualShareBars` (L712), `profileStack` percent (L922) via `percentValueAxis` (L302–305) | `ticksuffix: '%'`, no rounding guarantee. | Explicit whole-percent tick labels with `%` from shared formatter. |
| V1 `annualBars` labels/hover: `segmentLabel` L578; hover `formatHoverValue` L577/L626–629; totals `stackTotalAnnotations` L648–660 | Labels `formatAbsoluteLabel` (will group); hover `String(numeric)` raw; total hover `String(value)` raw; total text `formatAbsoluteLabel`. | Hover/annotation hover use grouped `formatAbsoluteLabel` for finite values, preserve reason text for gaps; labels grouped via inherited formatter. |
| V1 `annualShareBars` (L670–715) | Labels `segmentLabel`; hover `formatPercent`; y `toPercent`. | Already fraction→pp; ensure labels/hover use shared whole-percent formatter (they do via `formatPercent` after grouping change); axis ticks fixed above. |
| V1 `weeklyBarsWithPriorLine` (L725–814) | Bar label `segmentLabel`; bar hover `String(value)` L748; prior hover `String(prior)` L777; axis `~s`. | Bar hover `formatAbsoluteLabel`; prior hover `formatAbsoluteLabel` for finite, reason text for missing; labels/axis shared; preserve weeks/gaps. |
| V1 `profileStack` (L857–926) | Percent label/hover `formatPercent`; absolute label `segmentLabel`, hover `String(value)` L894; axes as above. | Absolute hover grouped whole; percent already correct; axes shared. |
| V1 `scatterFigure` / `summaryLine` / `hoverLine` (L962–968, L1098–1099, L1167–1169) | No numeric tickformat; hover `x` raw and `AWW y.toFixed(1)`; summary `toFixed(1)`. | Apply shared non-percentage whole/grouped policy to scatter numeric axes, hover labels (active weeks and AWW) and summary values; preserve coordinates and year identities. (If product intends a one-decimal exception for AWW, that would require an explicit owner decision; DCP-01 currently says non-percentage measures whole.) |
| V2 `barTrace` customdata (`managedChartV2Figure.ts` L735–771) | `Value ${valueText(absolute)}` raw (`Value 12.123`), `Share ${valueText(share)}` raw **fraction** (`Share 0.2`, `Share 0.34231`); `Total` already from `totalLabel`. | `Value` via `formatAbsoluteLabel(absolute)`; `Share` via `formatPercent(share)` (`Share 20%`, `Share 34%`); finite totals stay formatted; reason text preserved when unavailable; drawn labels L750 already use shared formatters. |
| V2 `stackTotals` (L814–832), `weekTotals` (L788–799), `durationRail` (L1014–1026) | `stackTotals` text formatted, hover raw `valueText`; `weekTotals` uses formatted `totalLabel`; duration text formatted, hover `${String(seconds)} s` raw. | Format finite hover values with shared formatter (preserve `Total unavailable: <reason>`/reason text); duration hover same whole grouped seconds as its label. |
| V2 `profileStack` value axis (L1561–1563) | `%` suffix or `tickformat: '~s'`. | Shared whole/whole-percent tick labels with exact separator. |
| V2 `profileScatterFigure` (L2077–2176) | Rails no `tickformat`; hover customdata raw `Weeks`, `Total rating`, `AWW` (L2142–2143); labels identity-only. | Shared whole/grouped formatter on rail ticks and hover; keep marker coordinates and identity labels untouched. |
| V2 `marketStack` / `comparableBars` value axis (`hiddenValueAxis`, L97, L974, L1002) | Value axis hidden; labels via `barTrace`, totals via `stackTotals`, hover via customdata. | No visible value-axis ticks to change; labels/totals/hover must use shared formatters; keep hidden value axis. |
| Query/window dates, chart years, group/segment/chart titles | Own formats (`DD/MM/YYYY` weekly labels, year category ids, names). | Untouched by numeric formatter (DCP-02 explicitly preserves calendar labels/identifiers). |

The raw `Share` customdata is the concrete DCP-03 trap: `managedChartConversion.test.ts` L1247–1249 currently asserts `A · Прайм-тайм<br>Value 1<br>Share 0.2` and L1349 `Share 0.4`; after 463 these become `Value 1<br>Share 20%` / `Share 40%` (and `Value` formatting follows grouped whole amounts). Existing tests asserting `customdata: ['150','230']`, `String(value)` (L181, L284–303), `tickformat: '~s'` (L288), ungrouped large labels (`managedChartPlotValues.test.ts` L77–78), and raw hover values will need updating by 463.

---

## 4. Weekly comparison styling decision (for task 464)

**Decision:** `COMPARISON_LINE_COLOR` (`managedChartPlotValues.ts` L4) becomes **`#000000`** (pure black), and both weekly prior-year traces draw a **solid, marker-free** line: `mode: 'lines'` (no `lines+markers`), `line: { color: COMPARISON_LINE_COLOR, width: 2 }` (or Plotly's default width; set solid/omit `dash`), **no `marker` trace property** (or marker omitted/disabled), `connectgaps: false`, same `x` week ids/`customdata`/`hovertemplate`, same name/legendrank so legend/hover/gaps are preserved. Update both:
- V1: `managedChartConversion.ts::weeklyBarsWithPriorLine` L780–791.
- V2: `managedChartV2Figure.ts::marketStack` weekly branch L912–918.

Evidence from palette definitions (`managedChartPalette.ts::CHART_PALETTES` L107–138; V2 plot background `#ffffff` L181) and `.ai/tmp/462/contrast-fixture-output.txt`:

| Candidate | Contrast vs white background | Min contrast vs any palette bar colour (brand + others + years, 70 colours) | Colours below 3:1 | Colours below 1.5:1 |
|---|---:|---:|---:|---:|
| Current `#7f7f7f` | 4.00:1 | **1.02:1** (`A:#A56C91`) | 70/70 | 52/70 |
| `#1b2634` (existing dark text token) | 15.29:1 | 2.13:1 (`B:#275B85`) | 10/70 | 0/70 |
| `#111827` | 17.74:1 | 2.47:1 (`B:#275B85`) | 4/70 | 0/70 |
| **`#000000` (chosen)** | **21.00:1** | **2.92:1** (`B:#275B85`) | **1/70** | **0/70** |

`#000000` has the highest minimum contrast across every supported palette’s weekly bar colours and 21:1 against the white plot background; the current `#7f7f7f` is effectively indistinguishable over many bar fills (e.g. `A:#A56C91`, `D:#996D9F`, `#7D9EAE`). The line is plotted over the weekly bars, so per-segment contrast against fill is the relevant test; no neutral stroke clears 3:1 against all 70 bar colours including dark palette B `#275B85` and light `#B9C0C8` simultaneously, and `#000000` is the best available single token (69/70 at/above 3:1; no colour below 1.5:1). Keep `dash` solid/no dot; preserve `connectgaps: false` and hover values (formatted per §3); update tests that currently assert `lines+markers`, `dash: 'dot'`, `marker` colour and raw hover (`managedChartConversion.test.ts` around L1330; verify with 464).

---

## 5. Coverage/cutoff seam decision (for task 465, `OBJ-023/C3`)

### 5.1 Can the applied chart scope derive the cutoff from accepted response metadata?

**No, not universally with the current response shape.** The existing carriers were checked against the source and a synthetic chart fixture (`.ai/tmp/462/coverage-fixture.json`):

| Candidate carrier | What it actually is (pinned) | Why it cannot be the chart cutoff |
|---|---|---|
| **(a) Query-level `CoverageMetadata`** (`DashboardPackageQueryResponse.coverage`, `dashboard_query.py` L760–771; `ManagedChartCard` prop `coverage` L88) | One generation-level object. Computed by `_coverage` (`dashboard_query_service.py` L3123–3148) from `graphs[definition.layout.sections[0].chart_ids[0]]` — for Theiss that is first section chart `annual-brand-volume` (`layout.json` L5) — via `repo.observed_range(common_graph_id, dashboard_id, request.audience, db)`. `observed_range` (`dashboard_query_repo.py` L560–590) predicates **only** `dashboard_id`, `graph_id`, optional `audience`. | Not chart-specific: every card receives the first chart’s graph range. Ignores applied filters that determine the chart’s rows (`row_conditions` L402–469: category, advertisers, entity_scope/entity_ids, date interval, profile_year). Theiss graphs also differ by chart family (G05–G10/G11 separate graphs), so one graph cannot represent all cards. Even for the first graph, it can include dates outside the request interval/filters. Options-only reads mark it `UNCOMPUTED` (L914; DIA-4: never zero), and chart reads always compute it even when a chart is filtered narrower. |
| **(b) Derive from `ChartResult.scope` / `comparable_ytd` / `weekly_periods` / `rows`** | `scope`: `_chart_scope` L1317–1335 takes `request.date_interval.start/end`; `_query_scope` L2651–2659 copies those requested bounds; scatter scope L2299–2313 uses requested current ISO window/reference_date; annual/profile scope carries requested `date_start/date_end` (profile also `profile_year`). `rows`: annual `{year, group}`, weekly `{iso_year, iso_week, group}`, profile `{group, segment}`, `profile_scatter` `ProfileScatter.year`; no day/month keys. `comparable_ytd`: `cutoff` and `windows[].observed_start/observed_end` are real observed bounds computed under `row_conditions` (`comparable_ytd_bounds` L790–805; totals L807–873), **but only for `period == comparable_ytd` charts**. `weekly_periods`: built in `_weekly_chart` L1743–1781 from returned week buckets with `effective_start=max(scope.date_start or week_start, week_start)` / `effective_end=min(scope.date_end or week_end, week_end)`; week granularity, tied to request bounds, not the actual last observed day (a full week whose data stops Wednesday still has `effective_end` Sunday). `metric_coverage`: source-fact counts only, no dates. `OUTPUT_LIMIT`/`EMPTY` have no rows; legacy payloads omit metric_coverage. | `scope.date_end` is the requested filter interval (synthetic fixture: `2026-12-15`) not actual coverage (`2026-11-30`), so using it can show a false future cutoff. `rows` only identify a year/week (latest displayed year can be chosen) but not the month/day of the last covered date; profile/period-year charts expose no dates at all; weekly periods overstate a partial last week and cannot tell a missing week from an empty one. `comparable_ytd` works only for G03/`comparable_ytd`, not annual, weekly or profile charts. Narrower chart data (filtered category/advertiser/audience/entity) cannot be inferred from the query-level object. |
| **(c) Minimal chart-specific projection** | Add a compact optional chart-level observed-range field to each `ChartResult`, computed server-side for that chart’s `graph_id` and **full applied `RowScope`** (`row_conditions`), with explicit coverage state. | This is the smallest seam that gives the actual inclusive last covered date per chart under applied filters, across all chart periods, without a new client request and without inventing dates. |

Additional DIA-4/uncomputed fact: options-only reads (`requested_chart_ids` empty) set `CoverageMetadata(coverage=UNCOMPUTED)` (L911–915; see `test_dashboard_query_options.py` L896–917; test asserts `coverage == "uncomputed"` and never zero). A chart projection must preserve an explicit `UNCOMPUTED`/absent state (and legacy absence) so 465 never turns uncomputed into `no dates`, `1970`, or a cutoff; an options-only response has no chart cards, but the TypeScript/backend contract and defensive helpers should still distinguish it.

### 5.2 Smallest viable seam (recommended for 465)

**Recommendation (c): a minimal chart-specific projection on the accepted chart response**, not a new client request, not reuse of query-level `CoverageMetadata`:

- Backend model (`src/mkobi/models/dashboard_query.py`, near `ChartResult` / `CoverageMetadata`): add an optional chart field (name e.g. `observed_range` or `chart_coverage`) omitted from serialization on legacy/absent payloads by the existing `ChartResult.serialize_chart` pattern (L528–544). Minimal shape:
  - `coverage: DashboardQueryCoverage` — explicit state (`OBSERVED_ONLY` for chart reads that computed it; `UNCOMPUTED` only if a future path omits computation), so the client can distinguish “no observed dates” from “not computed” (DIA-4).
  - `observed_start: date | None`, `observed_end: date | None` — inclusive observed bounds for this chart under its applied `RowScope`/`graph_id`; `None` only in the computed-but-no-dates case (or preserve explicit state). `observed_end` is the DCP-05 cutoff input. Do **not** include `observed_date_count`/`observed_gaps` in the minimal chart field unless needed; those are query-coverage semantics with extra distinct-count cost.
  - (If desired for consistency later, the field could use a small dedicated `ChartObservedRange` model rather than overloading query `CoverageMetadata`; the key is per-chart grain + state + bounds.)
- Computation: inside each chart reduction/finalization, compute min/max `typed_date` over the same filtered relation that produced the chart (`row_conditions` with the chart’s full `RowScope`, including category/advertisers/entity_scope/date bounds/profile_year). Prefer deriving from the chart’s existing reduction result (PERF-R2: add min/max date window/aggregate columns to the reduction or reuse the reduction’s date min/max where exact) so chart reads do not add a second full-relation population statement; if a family cannot prove exact derivation, use the existing `_observed_bounds` pattern (`dashboard_query_repo.py` L1837–1873, which already applies `row_conditions`) with the stated reason, and keep PERF-R2’s one bounded refusal-path query allowance. Do not change `observed_range` semantics silently for the existing query coverage consumer; if reused, extend/pass full `RowScope` explicitly and keep audience-only query coverage behavior accounted for.
- Attach the projection to `ChartResult` on COMPLETE, EMPTY and OUTPUT_LIMIT paths (`_finalize` L2520–2649) so a refusal/empty chart still has explicit coverage facts (or explicit empty bounds); do not add a new chart request (DIA-1/DIA-4). Keep query-level `DashboardPackageQueryResponse.coverage` for existing chrome/consumers; 465 must use the chart-level field for the cutoff label, and existing card coverage text remains labelled “Query coverage” (V2) / “Coverage” (V1) so the two are not conflated.
- Response-shape consequence: **yes, this requires a backend/response-shape change** and regenerated contracts:
  - `src/mkobi/models/dashboard_query.py` (`ChartResult` + new/changed model; validators if any)
  - `src/mkobi/services/dashboard_query_service.py` (per-chart projection in chart result assembly; query coverage untouched or clarified)
  - `src/mkobi/db/repositories/dashboard_query_repo.py` (per-chart observed bounds/reduction projection; `row_conditions` full scope; interface `src/mkobi/interfaces/repository_interfaces.py` if a new method)
  - backend tests under `tests/dashboard_packages/` (coverage/calculation/API tests; `test_dashboard_query_api.py` payload shape, `test_dashboard_query_coverage.py`, `test_dashboard_query_calculations.py`)
  - frontend contract: `frontend/src/shared/types/managedDashboard.types.ts` (`ChartResult`), generated `.ai/context/openapi.json` + `frontend/src/shared/api/generated/api.ts` via export/generate (never hand-edited), `managedDashboardState.ts` helper if needed for computed/absent gating
  - docs: `docs/02-dashboards/dashboards-managed-query-api.md` (response-shape contract) and `docs/07-frontend/architecture.md` (cutoff source/label placement)
- Focused fixture evidence (synthetic, `.ai/tmp/462/coverage-fixture.json`): annual chart with `scope.date_end='2026-12-15'`, rows `[2024,2025,2026]`, chart observed end `2026-11-30` → cutoff `2026 (по 30.11)`; query coverage (`first graph`, audience only) end `2026-12-15` → wrong; weekly week 48 effective end `2026-11-29` vs actual observed last day `2026-11-27` → wrong; profile year has no dates in rows; comparable YTD alone has `cutoff/windows` but only for that period. Raw ratio vs percentage points: `0.34231` = `34.231%` → `34%`, raw fraction must never be emitted as `Share 0.34231`; `Value 12345.6` → `12\u202F346`.

### 5.3 Implications for tasks/files/tests/contracts (must go through plan-tasks before 465 dispatch)

- **463** and **464**: current `files`/tests remain sufficient for the managed frontend numeric/weekly changes. They can proceed after 462 closes; no legacy or backend scope widening is required for them. (463's test expectations need update for grouping/U+202F/axis ticks/hover; 464's for solid marker-free line/black token/hover formatting.)
- **465** (open, `blocked`, `depends_on: 464`): **scope must widen via `plan-tasks` before dispatch** (attributed amendment; fields to change):
  - `files`: add `src/mkobi/models/dashboard_query.py`, `src/mkobi/services/dashboard_query_service.py`, `src/mkobi/db/repositories/dashboard_query_repo.py` (and `src/mkobi/interfaces/repository_interfaces.py` if a method is added), `frontend/src/shared/types/managedDashboard.types.ts`, generated `.ai/context/openapi.json`/`frontend/src/shared/api/generated/api.ts` (generated via tooling), `frontend/src/features/dashboards/model/managedDashboardState.ts` if helper changes; keep its existing `ManagedChartCard.tsx`, `managedChartV2Figure.ts`, `managedChartConversion.ts`.
  - `tests_to_run`: add backend test selection (e.g. `.\Makefile.ps1 test-select -k dashboard_query ...` chosen by planner/implementor from commands.md; and/or `.\Makefile.ps1 test` if full gate required) plus contract checks (`.\Makefile.ps1 config-check --contracts`, `npm --prefix frontend run check`), keeping the existing `fe-test-fast` filters and `npm --prefix frontend run build`.
  - `documentation_impact.affected[1].action`: change from conditional “Update the coverage contract if the verified solution changes the response shape.” to a required update of `docs/02-dashboards/dashboards-managed-query-api.md` for the new chart-level projection, alongside `docs/07-frontend/architecture.md`.
  - `acceptance_evidence`: include backend model/service/repo tests, regenerated-contract proof, and frontend figure/renderer tests; acceptance criterion 3 remains “Reuse the accepted response path and verify no extra chart request” — the chart projection rides the accepted chart read.
  - If the planner prefers a separate backend-owned task preceding 465 instead of widening 465, that new task must be added through plan-tasks (with dependency edge) and DCP-05 disposition updated to point at it; a frontend-only 465 cannot satisfy C3 across all chart families.
- **466** verifier: should verify the chart-level contract (not query `CoverageMetadata`) and the applied-scope change with a filtered fixture; optional criterion addition via plan-tasks if not explicit enough (parent batch expected evidence already asks applied-scope coverage).
- **462 record reconciliation (audit SPEC-DEVIATION):** append an attributed amendment entry on 462 (`actor` Researcher/maintainer, `field: files`, `rationale` research trace covered paths omitted from the authored target list) if the audit's deviation finding must be closed in the record; inspection paths actually read: `frontend/src/features/dashboards/ui/charts/ChartRenderer.tsx`, `chartConversion.ts`, `managedChartPalette.ts`, `frontend/src/shared/types/managedDashboard.types.ts`, `src/mkobi/services/dashboard_query_service.py`, `src/mkobi/db/repositories/dashboard_query_repo.py`, `frontend/src/features/dashboards/model/managedDashboardState.ts`. No 462 acceptance-criterion change is needed; the report above is the evidence for its acceptance criteria.

---

## 6. Finding dispositions and verdict

**Verdict: `go-with-changes`** — the shared numeric/percentage policy (§3) and weekly comparison styling (§4) are implementable inside 463/464 as scoped on the managed V1/V2 paths; legacy/unmanaged is explicitly out of scope for OBJ-023 templates (§2, with evidence); DCP-05 cannot be satisfied from current response metadata alone, so 465 must be widened through `plan-tasks` for the minimal chart-specific projection (and regenerated contract/docs/backend tests) before dispatch. No `no-go` on the objective or approach; no mandatory scope is deferred except the explicitly out-of-template legacy renderer decision recorded below.

### Exact closure fields for the Implementor

```yaml
research_verdict: go-with-changes
residual_items:
  - id: DCP-01
    disposition: new task
    owner: frontend-implementor
    detail: "Carried by task 463 (open; depends on 462). Grouped whole amounts and whole percentages across managed V1 and V2 paths; exact separator U+202F; negative/zero/unavailable behaviour and raw-precision coordinates. Evidence: .ai/tmp/462/report.md §3."
  - id: DCP-02
    disposition: new task
    owner: frontend-implementor
    detail: "Carried by task 463. Use U+202F NARROW NO-BREAK SPACE for chart-measure digit grouping (problem line 24 codepoint; `12345.6 -> 12\u202F346`, `-12345.6 -> -12\u202F346`); divide regex/locale ambiguity; dates/identifiers untouched. Evidence: .ai/tmp/462/report.md §3.1."
  - id: DCP-03
    disposition: new task
    owner: frontend-implementor
    detail: "Carried by task 463. One shared unit-aware policy for axis ticks, data labels and hover; replace `tickformat: '~s'`/bare `ticksuffix` and raw `String(...)`/`toFixed(1)` hover, fix V2 `Share` raw fraction customdata (`Share 0.2 -> Share 20%`), preserve unavailable reasons and share fraction→percentage points. Evidence: .ai/tmp/462/report.md §3.3."
  - id: DCP-04
    disposition: new task
    owner: frontend-implementor
    detail: "Carried by task 464 (open; depends on 463). Both weekly prior-year traces use solid marker-free `mode: 'lines'`, `connectgaps: false`, chosen shared token `COMPARISON_LINE_COLOR = '#000000'` (contrast evidence .ai/tmp/462/contrast-fixture-output.txt); keep week alignment, gaps, legend and formatted hover. Evidence: .ai/tmp/462/report.md §4."
  - id: DCP-05
    disposition: new task
    owner: frontend-implementor
    detail: "Carried by task 465 (open; depends on 464), which MUST be amended via plan-tasks before dispatch: add a minimal chart-specific observed-range projection (explicit coverage state + observed_start/observed_end computed per chart graph and full applied RowScope) to ChartResult/service/repo/frontend types/generated contracts, backend tests and unconditional dashboards-managed-query-api.md update. Query-level CoverageMetadata and ChartResult.scope/rows/weekly_periods cannot supply the filtered chart cutoff; only comparable_ytd has per-chart observed bounds for its period. Evidence: .ai/tmp/462/report.md §5 and .ai/tmp/462/coverage-fixture.json."
  - id: SCOPE-LEGACY-462
    disposition: verified_no_change
    owner: tech-lead
    detail: "Legacy/unmanaged ChartRenderer.tsx/chartConversion.ts is the preserved non-template path (DashboardView routes no package_binding there; GraphDataWithConfig has no unit or coverage metadata; no tickformat/hover contract). Verified at 1c3e7b74252e357a63b456e85cbe797550e02f81 that it is outside OBJ-023 dashboard templates and requires no change in 463-465; it stays as baseline regression in tests_to_run. Route back via plan-tasks/new task only if maintainer scope adds generic legacy dashboards."
```

**Disposition summary (closed vocabulary):**
- `DCP-01` — `new task` → task 463
- `DCP-02` — `new task` → task 463
- `DCP-03` — `new task` → task 463
- `DCP-04` — `new task` → task 464
- `DCP-05` — `new task` → task 465 (with mandatory plan-tasks amendment widening 465 before dispatch)

**Attributed amendments needed if `go-with-changes`:**
- On 462: optional record-reconciliation amendment to `files` (append inspected legacy/coverage/palette/type seams listed in §5.3), actor Researcher/maintainer; no criteria/tests change.
- On 465: required plan-tasks amendment to `files` (backend model/service/repo/interface, frontend types, generated contracts, optional helper), `tests_to_run` (backend tests + contract checks), and `documentation_impact.affected[1].action` (unconditional API doc update); acceptance evidence expands to backend/contract proof. Do not dispatch 465 until this lands.
- No amendment needed for 463/464 file scope; 466 should verify the chart-level contract and applied-scope cutoff (optional criterion clarification via plan-tasks).

## 7. Baseline test record

Command: `.\Makefile.ps1 fe-test-fast managedChartPlotValues.test.ts managedChartConversion.test.ts ManagedChartRenderer.test.tsx ChartRenderer.test.tsx ManagedChartCard.test.tsx`
Result at `1c3e7b74252e357a63b456e85cbe797550e02f81`: **Test Files 5 passed (5); Tests 316 passed (316); 0 failed; Duration 11.12 s** (transform 3.31 s, setup 1.38 s, import 17.00 s, tests 6.92 s, environment 12.71 s; Vitest 4.1.7). Full log: `.ai/tmp/462/fe-test-fast.log`. Tracked tree remained clean; scratch artifacts are under ignored `.ai/tmp/462/`.
