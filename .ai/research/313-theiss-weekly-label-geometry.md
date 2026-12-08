# 313 — Theiss weekly label geometry (G04): measured widths, rotation, dates and the replacement pins

**Task:** `.ai/tasks/todo/313-research-theiss-weekly-label-geometry.yaml` (`research`; gate for **310**, rendered acceptance owner **316**)
**Source finding:** `THEISS-06` — `.ai/problems/04_theiss_dashboard_followup_problems.md` §6 ("Display the actual start date of each week using the reference's `DD/MM/YYYY` format and make axis labels nearly vertical. On the long reference range (130 weeks), show at least every other week. On shorter ranges, label each week as space permits.")
**Amendments honoured:** evidence scope, width surfaces, the reversed `tickangle: 0` pin, the date-semantics rule (`.ai/tmp/audit-312-313.md` findings M3, M4, M6)
**HEAD:** `6bf6d4d3411185033d3f4a8c771d959044446449` (the gate first ran green at `42e15e91`; `git diff --name-only 42e15e91..6bf6d4d3` touches no `frontend/` or `docs/07-frontend/` file, and the gate was re-run green at this HEAD)
**Worktree:** `C:\py_dev\mkobi\.worktrees\playful-cabin` (dirty from other tasks' `.ai/**` and backend work; **no `frontend/` file is modified** — `git status --porcelain | Select-String frontend` empty)
**Read-only:** no source, test, config, compose, task or doc file was modified. The only writes are this report and throwaway probes under `.ai/tmp/`. No Git mutation. No product stack started or stopped.

**Gate run at this HEAD:** `.\Makefile.ps1 fe-test-fast managedWeeklyDisplayLabels.test.ts managedChartConversion.test.ts` → **2 files / 160 tests passed** (23:10:47).

---

## 0. What this report claims, and what it does not

The amendment re-scoped AC-1 and the "rendered evidence" clause to logical geometry computed from the figure config, with pixel proof and real-render overlap/clipping left to **316**. This report separates the two kinds of claim explicitly:

| Class | Meaning here | Where it appears |
|---|---|---|
| **Arithmetic** | Numbers computed from the compiled figure config by the shipped builder and its exported width owners (`stackPlotWidth` arithmetic, `weeklyLabelBudget`, `estimatedLineWidth`, `verticalLegendWidthPx`) plus Plotly's own layout constants read from `frontend/node_modules/plotly.js` | §3, §4, §5, §9 |
| **Rendered** | Numbers measured from a throwaway host page that renders the *proposed* axis through the real Plotly build on the host (`.ai/tmp/313_host`, `agent-browser 0.45.0`) | §6 |

Neither class replaces 316's pixel proof. §6 is a host-side confirmation of the arithmetic, produced exactly as the amendment permits, and it is recorded so 316 can replay it.

**Toolchain limits recorded (audit M3, still true at this HEAD):** `frontend/package.json` has no Playwright, Puppeteer, Storybook, `@vitest/browser` or canvas; jsdom has no layout; `PlotlyChart` is stubbed in every repository test (`ManagedChartRenderer.test.tsx:29-32`); no dashboard is served from this worktree. §6 therefore uses a throwaway static host page, not the product route, and says so.

---

## 1. Adopted width surfaces (fixed values, with sources)

The repository never names "the wide reference width" (audit **M6**). The width surfaces and their owners:

| Surface | Value | Source |
|---|---|---|
| Measured screen card | **not a constant** — `ResizeObserver` width, rounded | `ManagedChartRenderer.tsx:102-136` (`useLogicalViewport`), `:200-205`; the accepted screen widths the suite compiles are 390 / 1366 / 1838 (`managedWeeklyDisplayLabels.test.ts:104-111`) |
| PDF source viewport | **1600 × 650** | `managedDashboardPdf.ts:80` (`MANAGED_PDF_VIEWPORT`), restated as "the 1600 × 650 viewport contract" in `docs/07-frontend/architecture.md:254` |
| PNG viewport | **960 × 540** | `useManagedChartPngAction.ts:68` (`MANAGED_CHART_PNG_VIEWPORT`), used fixed at `:356` |
| Logical image ceiling | **1920 × 2400** | `managedExportGeometryPolicy.ts:57-69` (`MANAGED_EXPORT_LIMITS`), `docs/07-frontend/architecture.md:253` |
| PDF pair slot width | **1151 logical px** (measured pair slot) | `managedExportGeometryPolicy.ts:76-87` (`MANAGED_PDF_PAIR_SLOT_RATIO = 0.559`), `managedDashboardExport.onePlan.test.ts:386` |

### Adopted for this task

* **Wide reference width = 1838 logical px, screen typography (`MANAGED_SCREEN_FIGURE_TYPE`, 12 px).** It is the widest *screen* surface the weekly suite compiles (`managedWeeklyDisplayLabels.test.ts:106`) and the width the existing pins call the 130-week reference (`:122`, `:189`, `:202-203`, `:220`, `:226`, `:440`). 1920 is an *export/PNG planning ceiling*, not a measured dashboard card; it is reported alongside so the promise is never wider than a real surface.
* **Narrow width = 390 logical px, screen typography** (`managedWeeklyDisplayLabels.test.ts:107`, the phone card).
* **Export surfaces reported separately:** PDF 1600 × 650 (17 px), PNG 960 × 540 (12 px), PDF pair slot 1151 (17 px).

**The plot width is not the card width.** Every surface loses the 20 px left band (`STACK_LEFT_BAND_PX`, `managedChartV2Figure.ts:977`, private) and the right legend band (`verticalLegendWidthPx`, `:588-591`, exported). The weekly stack always carries the prior-year trace, so its legend always contains `Prior ISO year total` (`:862-875` pushes it inside `if (weekly)`, independent of whether comparisons exist). Arithmetic legend bands:

| Names | screen band | PDF band | Source |
|---|---|---|---|
| `A` + `Prior ISO year total` (20 chars) | **208 px** | **278 px** | probe `.ai/tmp/313_weekly_geometry.json`; `verticalLegendWidthPx` = `symbol 30 + ceil(chars × 0.7 × axisPx)` + container 10 |
| the real replay's right band | **247 px at 1920**, **237 px at 1366** (recorded measurement) | — | doc comment `managedChartV2Figure.ts:584-586` |

The real replay's 247 px is used at 1838 as well: the band is a function of the legend *text*, not the figure width, so the recorded 247 px at 1920 is the same band at 1838 (a 1838-wide figure does not wrap that entry). **Confidence: MEDIUM** (the doc records two different values at two widths — 247 and 237 — so the replay's legend content varied; the adoption is an extrapolation, and §5 states the band threshold above which the promise would change).

---

## 2. Fixture identities used

| Fixture | Shape | Same as |
|---|---|---|
| `denseWeeks(130)` | one brand `A`, ISO weeks 1..52 per year from 2024, truncated at **130 rows** = 2024-W01 … 2026-W26; totals `2400 + (index×37) % 400` (4 digits); one prior sample; `weekly_periods: []` | `managedWeeklyDisplayLabels.test.ts:23-41` (identical arithmetic) |
| prior-line variant | adds one `comparisons` entry (`2024-W01 → 12`) | `:116-122` |
| short fitting range | the same generator truncated to **6** and **12** weeks | probe `.ai/tmp/313_short_range.json` |
| single ISO year | 52 weeks | probe `.ai/tmp/313_adopted_table.json` |
| W53 / midweek / partial-week | `2026-W53 week_start 2026-12-28, week_end 2027-01-03`, `2025-W52`, and a clipped `effective_start/effective_end` week | `ManagedChartCard.test.tsx:243-257`; `ManagedDashboardView.test.tsx:827` |

The 130-week slice ends at **2026-W26**, not at a week 53: the generator caps at 52 weeks per year, so **ISO week 53 has no row in the 130-week fixture** and is proved standalone in §8.

---

## 3. Control geometry at HEAD (arithmetic)

Compiled through the real seam (`convertManagedChartPresentation` → `marketStack`), 130-week fixture, today's policy: ISO-key labels, `tickangle: 0`, `margin {t:48, r:16, b:54, l:20}` (`managedChartV2Figure.ts:902-910`), budget from `weeklyLabelBudget` (`:1036-1051`).

| Surface | width | type | legend px | plot px | capacity | **drawn of 130** | label px |
|---|---|---|---|---|---|---|---|
| narrow card | 390 | 12 | 208 | 162 | 2 | **2** | 68 |
| PNG | 960 | 12 | 208 | 732 | 8 | **8** | 68 |
| card | 1366 | 12 | 208 | 1138 | 13 | **13** | 68 |
| PDF | 1600 | 17 | 278 | 1302 | 11 | **11** | 96 |
| **wide reference** | **1838** | 12 | 208 | 1610 | 19 | **19** | 68 |
| max logical | 1920 | 12 | 208 | 1692 | 20 | **20** | 68 |
| PDF pair | 1151 | 17 | 278 | 853 | 7 | **7** | 96 |

Source: probe `.ai/tmp/313_weekly_geometry.json` (18 rows; the `prior:false` and `prior:true` rows are identical because the prior trace is always present). Bounding extent of the drawn ink today: 19 × 68 = 1292 px in a 1610 px plot (80 %); PDF 11 × 96 = 1056 px in 1302 px (81 %).

---

## 4. Proposed rotation policy and the capacity inequality (arithmetic)

### 4.1 Angle

**`tickangle: -90`** on the weekly axis only (screen and PDF). Reasons, in order of weight:

1. A −90° label's horizontal footprint is its **text height**, so it is the widest-packing angle that satisfies "nearly vertical". At −60° the footprint would be `84·cos60 + 16·sin60 ≈ 56 px`, worse than the 16 px of −90°.
2. Plotly's own constants give the footprint without a second font model: `LINE_SPACING = 1.3` (`frontend/node_modules/plotly.js/src/constants/alignment.js:33`), used for axis label boxes at `plots/cartesian/axes.js:3854`. Footprint = `ceil(1.3 × axisPx)` = **16 px** screen, **23 px** PDF.
3. §6 confirms Plotly draws all explicit ticks at −90° (`hiddenByEngine = 0` at every surface) — no auto-skip fights the budget.

### 4.2 Clearance and the inequality that replaces the width-based budget

The horizontal budget sized capacity from the label **width** (`labelWidth + GUTTER_ROOM_PX = 16`, `:1043`). A rotated axis needs a **pitch** budget instead:

```
footprint(type) = ceil(1.3 * type.axisPx)                     // 16 screen / 23 PDF
clearance      = ROTATED_TICK_CLEARANCE_PX = 8                // adopted below
bandPitch(N)   = plotWidth / N
stride         = max(1, ceil((footprint + clearance) / bandPitch(N)))
capacity       = min(N, floor((N - 1) / stride) + 1)
```

and the invariant every drawn pair must satisfy:

```
for every adjacent drawn pair (i, i+1):
    (ordinal[i+1] - ordinal[i]) * plotWidth / N  >=  footprint + clearance
```

**Why the last line is not the average.** The existing subset rule picks `ordinal = round(k·(N-1)/(n-1))` (`:1046-1048`). Near `n ≈ N/2` the *average* stride is just under 2 bands while the *rounded* diffs are 2 except for one interval of 1. The host render proves the consequence (§6): 66 labels at a 1610 px plot give **one overlapping pair** (12.38 px pitch against a 15 px rendered box), and 67 labels give **three**. The average-division form (`capacity = floor((plotWidth+gap)/(labelWidth+gap))`, `:1043`) therefore over-reports by exactly the rounding slack. Capacity must be computed from the floor of the realised stride, as above. **67 → 65** at the wide surface.

**Adopted clearance: 8 px.** It is the smallest documented clearance that keeps the product bar at the wide reference; with the axis range pinned (§6.1) the render shows 65 labels with **9.2 px of white space**, and **6.83 px** under today's unpinned autorange. The bar is knife-edged on purpose and must be pinned (a 9 px clearance drops the wide surface to 44 dates — §5).

**Assumption the arithmetic rests on:** `bandPitch = plotWidth / N`. That identity holds only when the category axis range is the full category set. Plotly's autorange pads this axis (§6.1, measured), which makes the drawn pitch ~10 % tighter than the model. 310 must therefore pin `xaxis.range` (or restate the budget on the drawn pitch, which is not derivable from the config). The counts in §5 are unaffected — they render clean either way — but only the pinned form makes the test's arithmetic match the drawn axis.

### 4.3 Dates as the drawn text, keys as the identity

The drawn text becomes the date; `tickvals` stay the ISO keys. Capacity therefore measures the **rotated footprint**, not the text, and `ticktext` is no longer equal to `tickvals` (today `ticktext === tickvals`; probe `.ai/tmp/313_date_independence.json`).

### 4.4 Two budgets instead of one

`weeklyLabelBudget` currently *couples* axis capacity and totals: it takes `labelWidth = max(tickWidth, totalWidth)` (`:1040-1044`), so a 15-digit total thins the **axis**. Task 310's own change list requires the split ("Give stack-total annotations their own layout budget so their width cannot thin the axis again"). Adopted:

* **axis capacity** — the rotated pitch inequality above; independent of total text;
* **annotation capacity** — the existing width budget (`floor((plotWidth + 16) / (totalWidth + 16))`), which stays valid because annotations are drawn horizontally inside the plot at their own font (`:888-895`, `:1031-1034`);
* the drawn totals are an evenly strided subset of the **drawn axis ticks** (`totalStride = ceil((totalWidth + 16) / drawnPitch)`), so `stackTotals(result, categories, categoryFor, type, visibleIds, weekly)` (`:908`, `:786-804`) keeps receiving a key set and every annotation still lands on a category.

---

## 5. Promised counts per surface (arithmetic)

130-week fixture, `ROTATED_TICK_CLEARANCE_PX = 8`. Source: probe `.ai/tmp/313_adopted_table.json` (asserted in the probe run, 10/10).

| Surface | type | plot px | footprint | stride | **drawn of 130** | ink span / plot | **every week until N =** | 12-week range | 52-week range |
|---|---|---|---|---|---|---|---|---|---|
| narrow card 390 | 12 | 162 | 16 | 20 | **7** | 112 / 162 (69 %) | **6** | 6 | 7 |
| PNG 960 × 540 | 12 | 732 | 16 | 5 | **26** | 416 / 732 (57 %) | **30** | 12 | 26 |
| card 1366 | 12 | 1109 | 16 | 3 | **44** | 704 / 1109 (63 %) | **46** | 12 | 26 |
| PDF 1600 × 650 | 17 | 1302 | 23 | 4 | **33** | 759 / 1302 (58 %) | **42** | 12 | 26 |
| **wide card 1838** (recorded 247 px band → plot 1571) | 12 | 1571 | 16 | 2 | **65** | 1040 / 1571 (66 %) | **65** | 12 | **52** |
| wide card 1838 (synthetic 208 px band → plot 1610) | 12 | 1610 | 16 | 2 | **65** | 1040 / 1610 (65 %) | 67 | 12 | 52 |
| max logical 1920 (247 px band → plot 1653) | 12 | 1653 | 16 | 2 | **65** | 1040 / 1653 (63 %) | 68 | 12 | 52 |
| PDF pair slot 1151 | 17 | 853 | 23 | 5 | **26** | 598 / 853 (70 %) | **27** | 12 | 26 |

**The promise, stated in the form 310 and 316 can check:**

* **Wide reference (1838 px, 130 weeks): 65 dates — exactly every other week.** It holds for any right legend band **≤ 258 px** (`stride` stays 2 while `plotWidth ≥ 1560`; 1838 − 20 − 1560 = 258). The recorded 247 px band is inside that threshold with 11 px to spare. Rendered: **0 overlaps**; clearance 9.20 px with the range pinned (§6.1) and 6.83 px under today's autorange.
* **Wide reference, shorter range:** every week up to **65 weeks** — so a full 52- or 53-week ISO year is labelled week by week; a 12-week range draws all 12.
* **Narrow (390 px): 7 dates on 130 weeks**, and **every week for a range of ≤ 6 weeks**.
* **Exports:** PNG 960 → 26; PDF 1600 → 33 (not 65); PDF pair slot 1151 → 26. **The ≥ 65 bar is a wide-*screen* promise; it is arithmetically impossible on the PDF surface** — a 65-date stride over the 1302 px plot needs a ~20.2 px pitch while the 17 px footprint alone is 23 px, so no clearance (not even zero) can reach 65 there; the adopted policy yields 33.

**Public count arithmetic** (repeatable by hand, 1838 with the recorded band): `bandPitch = 1571/130 = 12.085`; `(16+8)/12.085 = 1.986 → stride 2`; `floor(129/2)+1 = 65`.

---

## 6. Rendered confirmation on a throwaway host page (rendered)

**Method.** `.ai/tmp/313_weekly_probe.test.ts` writes the compiled figure with the proposed axis applied (keys in `tickvals`, `DD/MM/YYYY` in `ticktext`, `tickangle: -90`, `margin.b` 92 screen / 127 PDF, height 420) to `.ai/tmp/313_host/figure-*.json`. `.ai/tmp/313_host/index.html` loads the repository's own `plotly.min.js` (`frontend/node_modules/plotly.js-dist-min`, plotly.js 4.3.1 — `frontend/package.json:31`), calls `Plotly.react` at each exact width, then measures every `.xtick text` `getBoundingClientRect` against the `.nsewdrag` plot rectangle. Served by `.\frontend\node_modules\.bin\vite.cmd .ai/tmp/313_host --port 5199 --strictPort` and driven by `agent-browser 0.45.0` (`eval "window.runProbe()"`). Evidence: `.ai/tmp/313_host_render_evidence.json`.

| Case | plot px | drawn | min gap px | overlapping pairs | hidden by Plotly | clipped below figure | label box |
|---|---|---|---|---|---|---|---|
| **control: today's axis (ISO keys, angle 0, b 54)** | 1610 | 19 | **15.10** | **0** | 0 | 0 | ≈65 wide (estimator 68) |
| 1838, **67** labels | 1610 | 67 | **−3.82** | **3** | 0 | 0 | 15 × 72.3 |
| 1838, **65** labels | 1610 | 65 | **7.36** | **0** | 0 | 0 | 15 × 72.3 |
| 1838, **66** labels | 1610 | 66 | **−3.82** | **1** | 0 | 0 | 15 × 72.3 |
| 1799, **65** labels (= the recorded band's 1571 px plot) | 1571 | 65 | **6.83** | **0** | 0 | 0 | 15 × 72.3 |
| 1366, **44** labels | 1138 | 44 | 8.85 | 0 | 0 | 0 | 15 × 72.3 |
| 960, **26** labels | 732 | 26 | 10.87 | 0 | 0 | 0 | 15 × 72.3 |
| 1600 PDF, **33** labels | 1302 | 33 | 15.88 | 0 | 0 | 0 | 21 × 102.09 |
| 390, **7** labels | 162 | 7 | 10.88 | 0 | 0 | 0 | 15 × 72.3 |
| 1799, 65 labels, **range pinned** to `[-0.5, 129.5]` | 1573 | 65 | **9.20** | **0** | 0 | 0 | 15 × 72.3 |

First label `01/01/2024`, last `22/06/2026` in every case; `angle = -90`; screen font 12 px, PDF 17 px.

**What the host render establishes (rendered):**

1. **65 labels at the wide surface do not overlap** — 6.83 px of white space at the recorded band's plot width under today's autorange, 9.20 px with the range pinned.
2. **66 and 67 do**, matching the rounding analysis in §4.2 exactly (1 and 3 pairs). The average-stride capacity formula is empirically wrong; the stride-floor formula is right.
3. **Plotly draws every explicit tick** (`hiddenByEngine = 0` at all surfaces), so the drawn count equals the budget count and no engine-side skip can silently undercut the promise.
4. **Nothing clips** at the reserved bands: the rendered rotated label is **72.3 px** tall (screen) and **102.09 px** (PDF) against the arithmetic reserves of 92 and 127 px — the module's 0.7-em estimator over-estimates ink by ~16 %, so the band is conservative, never short.
5. **Narrow 390**: 7 labels, 10.88 px minimum gap, no overflow — the "readable without page overflow" clause of 310's AC-1.

### 6.1 The category axis is padded by autorange — an existing, load-bearing behaviour (rendered)

The host page exposed a fact the arithmetic cannot see. Neither today's figure nor the proposed one sets `xaxis.range`, so Plotly autoranges the category axis **padded**:

| Figure | `_fullLayout.xaxis.range` | drawn pitch | model `stride × plot/N` | rendered label | min gap |
|---|---|---|---|---|---|
| control (today, 19 labels, angle 0) | `[-7.539, 136.539]` | 80.13 px | 88.7 px | ≈65 px | 15.10 px |
| proposed (1799 px, 65 labels) | `[-7.548, 136.548]` | 22.00 px | 24.36 px | 15 px | 6.83 px |
| proposed, **range pinned** `[-0.5, 129.5]` | `[-0.5, 129.5]` | **24.39 px** | 24.36 px | 15 px | **9.20 px** |

So the drawn band is `plotWidth / (N + ~15)` rather than `plotWidth / N`: **the real axis renders ~10 % tighter than the budget's own model**, and the padding is not a constant fraction (the 390 px figure pads to ~12.4 bands, the 1838 px figure to ~7.5), so it cannot be corrected with one factor. Consequences:

* Today's horizontal axis already draws a **15.10 px** gap where the budget promises `GUTTER_ROOM_PX = 16` — the drift pre-dates this task.
* The 65-label rendered clearance is **6.83 px** under autorange and **9.20 px** with the range pinned; both are overlap-free, so the promise survives either way, but only the pinned form makes the model's `≥ footprint + clearance` inequality describe the drawn axis.
* The bars are affected too: the padding insets today's 130 bars by ~7.5 categories at each edge. Pinning the range therefore also changes bar widths and edge positions — a visible change 316 must judge (it is a *fix* of an unexplained inset, not a regression, but it is not label-only).

**Recommendation for 310:** set `xaxis.range = [-0.5, categories.length - 0.5]` (equivalently `autorange: false`) on the weekly category axis, and assert the pinned range in the same test that pins the angle. If 310 declines, the budget must be restated on the drawn pitch and the "≥ 65" promise must be re-rendered before it is claimed.

**What it does not establish:** the product route, the real dashboard's card width, device pixel ratio, the PDF/PNG encoders, or the exported artifacts. Those remain 316's.

---

## 7. The replaced pin (M4)

**Today** `marketStack` sets the angle deliberately and the suite pins it:

* `managedChartV2Figure.ts:899-905` — "its full ISO labels stay horizontal … the explicit zero angle stops Plotly auto-rotating them once a category band gets narrow (task 168)"; `tickangle: 0`.
* `managedWeeklyDisplayLabels.test.ts:197-208` — `expect(axisOf(compiled(chart(), weekly(), 1838)).tickangle).toBe(0)` for **screen and PDF**, and other families stay `undefined`.

**Replacement (must replace, never delete silently).** In `managedWeeklyDisplayLabels.test.ts`, the same test keeps its other-family clause and becomes:

```ts
// The weekly axis draws its dates near-vertical; other families keep their angle.
expect(axisOf(compiled(chart(), weekly(), 1838)).tickangle).toBe(-90)
expect(axisOf(compiled(chart(), weekly(), 1838, MANAGED_PDF_FIGURE_TYPE)).tickangle).toBe(-90)
for (const width of [1838, 1366, 390]) { /* G01 stays undefined — unchanged */ }

// The capacity inequality that replaces the width-based budget:
const PLOT_WIDTH = 1838 - 20 - verticalLegendWidthPx(traceNames, type)   // no fixed guess
const FOOTPRINT = Math.ceil(1.3 * type.axisPx)                           // Plotly LINE_SPACING
// The axis range is pinned so the modelled band pitch IS the drawn pitch (§6.1).
expect(axisOf(figure).range).toEqual([-0.5, 129.5])
for (let i = 1; i < ordinals.length; i += 1) {
  const distance = (ordinals[i] - ordinals[i - 1]) * PLOT_WIDTH / 130
  expect(distance).toBeGreaterThanOrEqual(FOOTPRINT + ROTATED_TICK_CLEARANCE_PX)
}
// ...and the count itself, which the gap loop alone cannot bound near N/2:
expect(drawnOrdinals(figure).length).toBe(65)   // wide reference, 130 weeks
```

and in the 168-repair suite, `:393-407` ("sizes the capacity from the widest drawn total, so a wide total draws strictly fewer labels") **reverses**: after the split, a wide total no longer thins the axis. Its replacement is "a wide total keeps the axis subset unchanged and strictly reduces the drawn *totals*" (`axisOf(wide).tickvals.length === axisOf(narrow).tickvals.length`, `wide.annotations.length < narrow.annotations.length`).

**Not a regression — the 168 history that must be recorded beside the new pin.** The pre-168 defect was **unbudgeted auto-rotation**: Plotly rotated and skipped ticks on its own once a category band got narrow, and the captured build drew `15x64` rotated boxes (test comment `:197-201`). Task 168 (commit `0485eaa6 "feat(dashboards): budget dense weekly ticks and totals"`, documented at `docs/07-frontend/architecture.md:298-308`) replaced that with an explicit `tickangle: 0` **plus** a density budget, and the 168 repair (Codex review `798d7dc9`) extended the budget to the totals' own text. Task 168 therefore rejected *rotation without a bound*, not rotation as such: the 168-repair budget now supplies the bound, so a fixed near-vertical angle with the pitch budget is the same policy completed, not a reverting change. 310 must carry this sentence into the code comment that replaces `:899-901`, or the next reader will "fix" the angle back to 0.

---

## 8. Date semantics (the `week_start`-primary rule)

### 8.1 Source order

1. **Primary: `weekly_periods[].week_start`.** Typed on the result at `shared/types/managedDashboard.types.ts:321-332` (`QueryWeekScope.week_start: string`, a civil ISO date) and populated by the backend from `date.fromisocalendar(year, week, 1)` — the canonical **Monday** (`src/mkobi/services/dashboard_query_service.py:1561-1591`, Pydantic field `week_start: date` at `src/mkobi/models/dashboard_query.py:559`, serialized as `YYYY-MM-DD`). It is already seeded into the category list at `managedChartV2Figure.ts:848`, so the map is one line away.
2. **Fallback: the ISO key** (`weekId`, `:199-201`) through a **pure UTC** computation — never a local-getter civil helper.

Formatting is `DD/MM/YYYY` by **string split** on the civil date (`2026-12-28` → `28/12/2026`): no `Date` at all on the primary path, so no timezone can move it.

### 8.2 The fallback function (pure; ISO week 1 contains January 4)

```
isoWeekStartUtc(isoYear, isoWeek):
  jan4      = Date.UTC(isoYear, 0, 4)
  isoDay    = new Date(jan4).getUTCDay() || 7          // Mon=1 … Sun=7
  week1Mon  = Date.UTC(isoYear, 0, 4 - (isoDay - 1))
  return new Date(week1Mon + (isoWeek - 1) * 86_400_000)
ddMmYyyyUtc(date): pad(date.getUTCDate())/pad(date.getUTCMonth()+1)/date.getUTCFullYear()
```

Evidence (probe `.ai/tmp/313_week_labels.json`, produced and asserted by `313_weekly_probe.test.ts`): it reproduces every fixture-pinned start exactly —

| Key | Derived `week_start` | Fixture source |
|---|---|---|
| `2024-W01` | `2024-01-01` | — |
| `2025-W52` | `2025-12-22` | `ManagedChartCard.test.tsx:243` |
| `2026-W02` | `2026-01-05` | `ManagedChartCard.test.tsx:244`, `ManagedDashboardView.test.tsx:827` |
| `2026-W01` | `2025-12-29` (week 1 of an ISO year that starts in the previous calendar year) | — |
| **`2026-W53`** | **`2026-12-28`** (`week_end 2027-01-03`) | `ManagedChartCard.test.tsx:257` |

`getUTCDay()` is asserted `1` (Monday) for W53; every label is exactly 10 characters, so the label's long axis is width-stable at every surface.

### 8.3 Why the existing civil helpers must not be reused

`managedDashboardState.ts:494-522` (`parseCivilDate`, `formatCivilDate`) read and write **local** getters (`setFullYear`/`setHours(0,0,0,0)`, `getFullYear`/`getMonth`/`getDate`). Probe `.ai/tmp/313_date_tz_probe.test.ts` run with `$env:TZ='America/New_York'` (2/2 passed) records:

| Expression | Result | Evidence |
|---|---|---|
| `formatCivilDate(new Date('2026-12-28T00:00:00Z'))` | **`2026-12-27`** | `.ai/tmp/313_date_tz.json` `formatCivilDateOfUtcMidnight` |
| the label a naive reuse would print for 2026-W53 | **`27/12/2026`** (a Sunday) | `labelFromShifted` |
| the pure UTC label | **`28/12/2026`** | `labelOfWeekStart` |
| local round-trip `formatCivilDate(parseCivilDate('2026-12-28'))` | `2026-12-28` (safe only because both ends are local) | `parseThenFormat` |

The opposite direction (`Asia/Tokyo`, UTC+9) is equally wrong in the mirror case: the helper's local-midnight construction is the instant `2026-12-27T15:00:00Z`, so formatting that instant in UTC loses a day (`node -e` reproduction, recorded in §14). **Pinned requirement for 310:** the W53 / negative-offset regression asserts `28/12/2026` under `TZ=America/New_York`, and the module must not import `parseCivilDate`/`formatCivilDate` for axis labels.

### 8.4 Keys, ordering, join and the prior-year line do not move

The ISO key stays the category id everywhere: `categoryFor` (`managedChartV2Figure.ts:846`), `categoryarray` + `localeCompare` sort (`:849`), totals keyed by `weekId` (`weekTotals`, `:850`), the prior trace's `x` and `y` keyed by `weekId` (`:862-874`), and the backend's prior join at `(iso_year − 1, iso_week)` (`dashboard_query_service.py:1548-1560`). Probe `.ai/tmp/313_date_independence.json` proves the independence: compiling the same 130-week result **with** a `week_start` for every week and **without** `weekly_periods` produces identical `categoryarray`, `tickvals`, bar `x`/`y`, prior `x`/`y` and annotation `x`/`y`/text (130 categories, 19 ticks, 19 annotations, `sameBars/samePrior/sameAnnotations = true`). A corrected or missing date therefore changes **only `ticktext`** — never the ordering, a bar position, an annotation position or a prior-year point.

**Midweek and partial weeks.** `week_start` is the canonical Monday; `effective_start`/`effective_end` are the clipped interval (`dashboard_query_service.py:1568-1569`, `current_partial_week` at `:1579-1580`). The label must use **`week_start`**, never `effective_start`, or the partial current week prints a midweek date (`ManagedChartCard.test.tsx:243` has `effective_start 2025-12-27` against `week_start 2025-12-22`; `ManagedDashboardView.test.tsx:827` has `effective_end 2026-01-06`).

**Hover.** The bar hover template and `customdata` keep the ISO key (`managedChartV2Figure.ts:856`, pinned at `managedWeeklyDisplayLabels.test.ts:224-244`). Whether the hover should also print the date is a product decision for 310; if it should, it must be added beside the key, not replace it, or the pinned `customdata` lines break.

**Helper location:** `ui/charts/managedChartPlotValues.ts` is the figure's pure presentation leaf (only `escapeHtml`/`formatAbsoluteLabel`/`numericValue`-style helpers, already imported at `managedChartV2Figure.ts:16-18`). `isoWeekStartCivil`/`formatWeekStartDate` belong there so the figure keeps one cheap import and the helper is unit-testable without a figure.

---

## 9. Margin, bottom band and height consequences (arithmetic)

Today the weekly stack draws `margin {t:48, r:16, b:54, l:20}` (`managedChartV2Figure.ts:910`) from the shared constants `VERTICAL_LEGEND_TOP_BAND_PX = 48` / `VERTICAL_LEGEND_BOTTOM_BAND_PX = 54` (`:822-823`). A −90° `DD/MM/YYYY` label needs its **long axis** below the axis:

| Typography | label long axis (`estimatedLineWidth('01/01/2024')`) | + Plotly tick geometry (ticklen 5 + TEXTPAD 3, `layout_attributes.js:131`, `axes.js:60`) | band need | growth over 54 |
|---|---|---|---|---|
| screen 12 px | 84 px | 8 px | **92 px** | **+38** |
| PDF 17 px | 119 px | 8 px | **127 px** | **+73** |

Rendered equivalents (§6): 72.3 px and 102.09 px — the estimator is conservative, so 92/127 is a safe reserve.

**Consequences 310 must decide explicitly:**

1. **Screen content path.** The weekly figure's height is `verticalLegendFigureHeight(420, envelope)` (`:894-897`, `:826-828`) — a *floor* plus the bands. Raising `b` to 92 without touching the floor shrinks the plot from `420−48−54 = 318` to `420−48−92 = 280`. To preserve the plotted height, the weekly legend minimum must become **458** (`318 + 48 + 92`). Either is defensible; silently losing 38 px of plot is not.
2. **PDF fixed ceiling.** The PDF frame is capped at 650 (`managedDashboardPdf.ts:80`, passed with `sizing: 'content'` at `useManagedDashboardPdfAction.tsx:260-266`), so the band cannot grow the page: the plot goes `650−48−54 = 548` → `650−48−127 = 475` (−73 px, −13 %). The 9 pt floor and the pair ratio 0.559 are untouched (the typography is unchanged; `managedChartFigureType.ts:36-50`, `managedExportGeometryPolicy.ts:76-90`), but the *drawn* plot per page is smaller.
3. **The constant is shared — do not raise it globally.** `VERTICAL_LEGEND_BOTTOM_BAND_PX` is also the `margin.b` of the vertical `profileStack` (`:1474`) and the height arithmetic of the horizontal profiles (`horizontalPlotHeight` `:1286-1288`, `allocatedRowBand` `:1297-1300`), and it is pinned for those families (`managedChartConversion.test.ts:2490` `expect(margin.b).toBe(54)`; `managedChartExportRenderer.test.ts:213,225`). The rotated band must be **weekly-only** (e.g. `weeklyAxisBottomBand(type)` passed into `marketStack`'s margin), or three unrelated families move.
4. **PDF population bound.** A taller content figure lowers `managedPdfImageHeightCeilingPx` headroom in `boundManagedPopulation` (`managedExportRenderPlan.ts`, `docs/07-frontend/architecture.md:204-219`), so a dense document may admit a smaller population after the change. 310 must re-run `managedDashboardExport.onePlan.test.ts`, `managedDashboardExport.boundedPopulation.test.ts` and `managedExportRenderPlan.repair.test.ts`.

---

## 10. Affected export consumers

| Consumer | Path | What changes | Code change needed? |
|---|---|---|---|
| Screen renderer | `ManagedChartRenderer.tsx:188-212` (measured width → `convertManagedChartPresentation`) | axis angle, labels, capacity, bottom band | none beyond the shared builder; renders the dates |
| Export figure projection | `managedDashboardExport.figureFor` (`:679-707`) | PDF/PNG figures carry the same axis; PDF gets 33 / PNG 26 dates at 130 weeks | none beyond the shared builder |
| PDF render plan | `managedExportRenderPlan.compilePopulationChart` (`:806-838`) two-pass content settle; `boundManagedPopulation` | discovered height grows by ~73 px (PDF), so the population search and `readability_limit` verdicts re-measure | re-run its suites; no logic change |
| PDF action | `useManagedDashboardPdfAction.tsx:258-271` | 1600 × 650 content ceiling | none |
| PNG action | `useManagedChartPngAction.ts:68`, `:356` (fixed 960 × 540) | 26 dates at 130 weeks | none |
| Offscreen raster | `managedChartExportRenderer.ts:9-22`, `:159-201` (`toImage`, `scale: 2`, `-5000px` host) | draws the same figure at 2× | none |
| Export fixtures | `src/test/managedExportFixture.ts:257`, `src/test/managedExportRealFixture.ts:55` (G04 `weekly-brand-comparison`) | their rendered artifacts change | fixtures only; no pinned label assertion found |
| Snapshot | `managedDashboardExportSnapshot.ts` | **unchanged** — dates are presentation, not captured state | none |

`managedChartExportRenderer.test.ts:213-225` pins `margin {l:189, r:96, b:54}` for a **duration** figure (y-axis categories), not the weekly stack, and `managedChartConversion.test.ts:2490` pins `b: 54` for G05 — both are the reason for §9.3.

---

## 11. Pinned expectations to adapt

| File : line | Today | After 310 |
|---|---|---|
| `managedWeeklyDisplayLabels.test.ts:197-208` | `tickangle` **0** (screen + PDF) | **−90**, plus the pitch inequality of §7 |
| `:144-186` | subset shape proven with `estimatedLineWidth(axis.tickvals[i], type)` and `bandCentre(surface.width, …)` | must measure the **rotated footprint** while the **date** text is drawn, and must use **plot width** — `:167-169` currently computes the distance at the *caller's* width (1838) while the builder budgets at the *plot* width (1610); that 14 % slack is why this suite never caught the rounding hazard |
| `:158-163` | count ≤ `floor((surface.width+16)/(labelWidth+16))` | count = the stride formula of §4.2, bounded by the plot width |
| `:393-407` | "a wide total draws strictly fewer **labels**" | reversed: axis subset unchanged, **totals** strictly fewer (§7) |
| `:409-421` | 120 px figure: no annotations, ≥ 1 tick | still true; recompute the tick count under the new capacity |
| `:423-434` | 3-week fixture is an identity at 1600 | still true (3 ≤ 33) |
| `:113-142`, `:188-195`, `:224-244`, `:246-263`, `:463-472` | key-based (categories, totals per drawn tick, hover, annual families, title band) | survive unchanged **iff** `tickvals` stay keys and totals stay keyed; `:463-472` reads `margin.t`, which the rotated band does not touch |
| `managedChartConversion.test.ts:337-402` "weekly stacked bars with a prior line (G04)" | pins the **legacy** builder (`convertManagedChart`, `managedChartConversion.ts:231-245` `orderedWeeks`, keys `2025-W01`) | **must not be presented as coverage of the new axis**; it exercises the V1/unmanaged branch (`convertManagedChartPresentation` no-`v2` path `:1180-1204`), and production always passes `v2` (`ManagedChartCard.tsx:357`). 310 keeps it green without proving anything about dates |
| `ManagedChartRenderer.test.tsx:1033-1057` | prior trace name/colour | unaffected; it is the right place for 310's "bars/hover/prior stay aligned" clause (`:1460` already remarks on tick centring) |
| `managedChartExportRenderer.test.ts:213-225`, `managedChartConversion.test.ts:2490` | `b: 54` for other families | must stay 54 (§9.3) |

---

## 12. `research_gate` verdict — **go-with-changes**

The question: *"Which rotation, density and margin strategy delivers at least 65 readable dates at the wide reference width and every tick for a short fitting range?"*

**Answer:** a fixed **−90°** weekly tick angle with a **rotated-pitch** capacity budget (`footprint = ceil(1.3 × axisPx)`, `clearance = 8 px`, `stride = ceil((footprint+clearance)/(plotWidth/N))`, `capacity = floor((N−1)/stride)+1`), a **pinned `[-0.5, N−0.5]` category range** so the modelled pitch is the drawn pitch, a **weekly-only 92/127 px bottom band**, `tickvals` = ISO keys with `ticktext` = `DD/MM/YYYY` from `week_start` (UTC-safe ISO fallback), and a **second, independent width budget for the totals**. It delivers **65 dates at 1838 px on the 130-week fixture (rendered: 0 overlaps; 9.20 px min gap pinned, 6.83 px under today's unpinned autorange)** and **every week for any range ≤ 65 weeks** at that width.

**Why not plain `go`:** the ≥ 65 bar is unreachable on the PDF surface (33 at 1600), the pinned angle *and* the "wide total thins the axis" pin both reverse, the date source needs a new pure helper, the bottom band collides with a shared constant used by three other families, and the category axis silently renders ~10 % tighter than any `plotWidth/N` model because of autorange padding. All six are changes 310 must be told about before it starts, not discoveries it makes against a red suite.

**Why not `no-go`:** the requested behaviour is achievable on the surface the product sees, with real-render evidence, and nothing in the repository blocks it.

### Exact handoff for task 310

1. **Angle:** `tickangle: -90` on the weekly axis only (both typographies). Replace the `:899-905` comment with the 168 history of §7 (168 rejected *unbudgeted auto*-rotation; the 168-repair total budget now bounds it).
2. **New constants** in `managedChartV2Figure.ts`: `ROTATED_TICK_CLEARANCE_PX = 8`; `rotatedLabelFootprintPx(type) = Math.ceil(1.3 * type.axisPx)` (16 / 23 — the 1.3 is Plotly's `LINE_SPACING`, cite it); `weeklyAxisBottomBandPx(type) = estimatedLineWidth('01/01/2024', type) + 8` (92 / 127).
3. **Pin the category range** on the weekly axis — `xaxis.range = [-0.5, categories.length - 0.5]`, `autorange: false` — so the drawn band pitch equals `plotWidth / N` (§6.1: measured 24.39 px pinned vs 22.00 px autoranged for the same 65 labels). This also removes today's unexplained ~7.5-category inset of the 130 bars; 316 must judge the visible bar-width change.
4. **Capacity:** `stride = max(1, ceil((footprint + clear) / (plotWidth / N)))`; `capacity = min(N, floor((N−1)/stride)+1)`; keep the existing `round(k(N−1)/(n−1))` ordinal rule **and** change the ordinal rule's test to the realised-gap inequality of §7. Do **not** ship the average formula (`:1043`) for a rotated axis: 66 labels at 1610 px overlap (measured).
5. **Two budgets:** axis capacity from the rotated footprint; totals keep the width budget; `totalStride = ceil((totalWidth + GUTTER_ROOM_PX) / drawnPitch)` and draw totals on a strided subset of the drawn ticks; keep `drawTotals`' `annotationCapacity >= 1` gate (`:892`).
6. **Dates:** `week_start` (string split) primary; fallback `isoWeekStartUtc` + `ddMmYyyyUtc` in `managedChartPlotValues.ts`; never `parseCivilDate`/`formatCivilDate`; never `effective_start`. Pin **`2026-W53` → `28/12/2026`** and a **`TZ=America/New_York`** case asserting the fallback does not shift.
7. **Wiring:** `tickvals` = ISO keys (order, join, `stackTotals` ids, prior `x`), `ticktext` = dates; `categoryarray` unchanged; hover keeps the key.
8. **Margin:** weekly-only bottom band 92 (screen) / 127 (PDF); raise the weekly legend minimum 420 → 458 if the plotted height must be preserved at 318; leave `VERTICAL_LEGEND_BOTTOM_BAND_PX = 54` for the other families.
9. **Pins to replace (not delete):** `:197-208` angle + capacity inequality + the pinned range; `:144-186` currency and plot width; `:393-407` reversed. Add the "bars/hover/prior stay aligned" half to `ManagedChartRenderer.test.tsx`.
10. **Doc:** rewrite `docs/07-frontend/architecture.md:298-308` — it currently documents one capacity over "ticks and numeric totals"; it must state two budgets, the rotated pitch, the pinned range, and the per-surface promise (65 at the wide screen surface, 33 PDF, 26 PNG, 7 narrow).
11. **Out of scope:** the legacy `orderedWeeks` producer and `convertManagedChart` (`managedChartConversion.ts:231-245`, `:1233-1239`, test-only) — leave them; they are the V1/unmanaged compatibility branch, and `managedChartConversion.test.ts:337-402` pins them, not the V2 axis.
12. **Re-run:** `.\Makefile.ps1 fe-test-fast managedWeeklyDisplayLabels.test.ts managedChartConversion.test.ts ManagedChartRenderer.test.tsx`, plus the export suites named in §9 item 4, plus `npm --prefix frontend run build`.

**Task 316 inherits:** pixel proof, real-render overlap/clipping on the product route, the PDF/PNG artifacts, and the replay contract of §13 (same fixtures, same surface table, same constants, `.ai/tmp/313_host` regenerable).

---

## 13. Replay contract for 316

| Item | Value |
|---|---|
| Fixtures | `denseWeeks(130)` = 2024-W01…2026-W26 (1 brand, 4-digit totals); 6/12/52-week truncations; W53 and midweek cases of §8 |
| Surfaces | 390 / 960 / 1366 / 1838 / 1920 screen (12 px), 1600 and 1151 PDF (17 px); legend bands 208 (synthetic) and 247/237 (recorded) |
| Constants | footprint 16/23, clearance 8, band 92/127, plot = width − 20 − `verticalLegendWidthPx` |
| Promised counts (130 weeks) | **65** at 1838; 44 at 1366; 26 at 960; 33 at 1600 PDF; 26 at 1151; 7 at 390 |
| Every-week range | ≤ 65 weeks (1838), 46 (1366), 30 (960), 42 (1600 PDF), 27 (1151), 6 (390) |
| Rendered checks to repeat | control (19 labels, angle 0) → 15.10 px gap; 65 labels → 6.83 px autoranged / 9.20 px range-pinned; 66 and 67 → 1 and 3 overlaps; every case → `hiddenByEngine = 0`, nothing clipped |
| Host replay | `.ai/tmp/313_host/index.html` + `figure-*.json`; serve `.\frontend\node_modules\.bin\vite.cmd .ai/tmp/313_host --port 5199 --strictPort`; `agent-browser eval "window.runProbe()"` |

---

## 14. Evidence obtained / not obtained

**Obtained**

* `.\Makefile.ps1 fe-test-fast managedWeeklyDisplayLabels.test.ts managedChartConversion.test.ts` → 2 files / **160 tests passed** at `6bf6d4d3` (and at `42e15e91`).
* `.ai/tmp/313_weekly_probe.test.ts` (10/10) — the real converter per surface; writes `313_weekly_geometry.json`, `313_adopted_table.json`, `313_short_range.json`, `313_week_labels.json`, `313_date_independence.json`, `313_measured_band.json`, `313_host/figure-*.json`.
* `.ai/tmp/313_date_tz_probe.test.ts` (2/2) under `TZ=America/New_York` — `313_date_tz.json`; `Asia/Tokyo` mirror via `node -e`.
* `.ai/tmp/313_host` + `agent-browser 0.45.0` (session `t313-ad981d2569be`) — `313_host_render_evidence.json` (9 cases: the control, 8 proposed, plus the range-pinned experiment and both axis ranges).
* Source reads: `managedChartV2Figure.ts` (`199-201`, `229-274`, `588-591`, `806-912`, `979-1051`, `1265-1300`, `1450-1484`), `managedChartConversion.ts` (`231-245`, `1180-1239`), `managedChartFigureType.ts` (`22-98`), `ManagedChartRenderer.tsx` (`102-212`), `managedExportGeometryPolicy.ts` (`39-93`), `managedExportRenderPlan.ts` (`199-279`, `780-838`), `managedDashboardExport.ts` (`660-707`), `useManagedChartPngAction.ts` (`68`, `356`), `useManagedDashboardPdfAction.tsx` (`258-271`), `managedChartExportRenderer.ts` (`9-22`, `159-201`), `managedDashboardState.ts` (`490-535`), `managedDashboard.types.ts` (`318-350`), `managedChartPlotValues.ts`; backend `dashboard_query_service.py` (`1540-1609`), `models/dashboard_query.py` (`554-608`).
* Plotly facts read from the installed source: `LINE_SPACING = 1.3` (`constants/alignment.js:33`), `TEXTPAD = 3` (`plots/cartesian/axes.js:60`), `ticklen` default 5 (`layout_attributes.js:123-134`), plotly.js **4.3.1**.

**Not obtained**

* No real Theiss dashboard was served and no archive was read for this task; §6's host page is a synthetic replay of the converter's output, not the product route.
* The dashboard card's true measured width in the reported session is unknown; 1838 and the 247/237 px legend bands are the repository's own accepted/recorded values, and §5 states the threshold (band ≤ 258 px) inside which the promise holds.
* No PDF or PNG artifact was produced (no encoder run) — the 33/26 PDF/PNG counts are arithmetic, not raster measurements.
* The PDF's settled width may be narrower than 1600 for tall documents (`firstContentWidth`, `managedExportRenderPlan.ts:199-204`); 33 is the count at the full ceiling.

---

Signed: Researcher (DeepSeek V4.1 Flash), 2026-12-08, HEAD 6bf6d4d3411185033d3f4a8c771d959044446449 (gate re-run green at this HEAD; no `frontend/`/`docs/07-frontend/` change since the first green run at `42e15e91`); evidence: `.\Makefile.ps1 fe-test-fast managedWeeklyDisplayLabels.test.ts managedChartConversion.test.ts` (2 files / 160 passed); `.ai/tmp/313_weekly_probe.test.ts` (10/10) → `313_weekly_geometry.json`, `313_adopted_table.json`, `313_short_range.json`, `313_week_labels.json`, `313_date_independence.json`, `313_measured_band.json`, `313_host/figure-*.json`; `.ai/tmp/313_date_tz_probe.test.ts` (2/2, `TZ=America/New_York`) → `313_date_tz.json`; `.ai/tmp/313_host` + `agent-browser 0.45.0` → `313_host_render_evidence.json`; `node -e` Asia/Tokyo mirror; `git rev-parse HEAD`; `git status --porcelain`; `git diff --name-only 42e15e91..6bf6d4d3`; the files named in §14. Read-only: no source, test, doc, config, compose, task or plan file was modified; the only writes are this report and the throwaway artifacts under `.ai/tmp/`.
