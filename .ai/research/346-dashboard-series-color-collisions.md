# Task 346 — Dashboard series colour collisions: reproduction, inventory, criterion and verdict

**Task:** `346-trace-dashboard-series-color-collisions.yaml` (research gate for 347/314, plan 93 `THF-05`)
**Governing task:** `347-enforce-distinct-neighboring-chart-series.yaml`
**Role:** Researcher (DeepSeek V4.1 Flash) · **Verification owner:** Codex
**Revision:** `6116c757` — `roadmap: register Theiss rework addendum 93 under TRR-02` (branch `worktree/mkobi-glowing-comet-9d9742e8`, tree clean at start and end)
**Worktree:** `C:\py_dev\mkobi\.worktrees\glowing-comet`
**Read-only:** no production code, test, config, task, plan or git state was modified. Writes are this report, four throwaway analysis probes and one throwaway vitest file under `.ai/tmp/`.

**Corrections applied before this verdict** — `.ai/tmp/audit-346-347-355-356.md` (`F-01`, `F-02`, `F-04`, `F-06`, `F-07`, `F-08`) is incorporated. Two premises of task 346 were wrong: the reported chart code (`F-01`) and the assumption that the canonical prime-status pair collides (`F-02`). The reproduction below is re-anchored on the *hash fallback seam*, not on the catalogue.

---

## 0. Verdict (summary)

**`go-with-changes`.**

- There is **no single colour defect**: three independent colour owners exist (`managedChartPalette.ts` V2 entity walk, `managedChartPalette.ts` V2 segment slots, `buildGroupColorMap` in `managedChartConversion.ts`), plus a fourth surface with **no** owner (Plotly's default `colorway` on the unmanaged `ChartRenderer`).
- The **reported collision is real but is not the canonical pair**. `theissV2PaletteSlots.json` already gives `Unknown` (`palette.others`) and `Вне прайм-тайма` (`years[1]`) different fills on HEAD. The reproducible defect is `segmentSeriesStyle`'s **hash fallback**: `distribution` (G07) is allocated **two** catalogue colours and `ad_type` (G06) has **no slot list at all**, so any value outside the catalogue collides by construction — deterministically for the sampled labels, which almost all hash to index 1.
- The **narrowest common rule** is: one deterministic, order-walked, all-distinct assignment for the rendered series of one colour-coded chart, reusing the mechanism already approved as register row `P14` for entities. It must be applied where a builder still selects colours **independently per series** — today only `profileStack` (V2 segment stacks, G05–G10). The entity walk already satisfies the rule; the V1 and unmanaged surfaces are documented, not changed.
- `go-with-changes` rather than `go` because 347's acceptance criteria name the wrong chart, the wrong file (`chartConversion.ts` assigns no colour), a surface that does not exist as a second "dashboard type", and omit the **new** decision-register row the segment rule needs (`P14` is scoped to entities on managed V2 only). §6 lists the exact edits.
- `go-with-changes` rather than `no-go` because the mechanism is provably sufficient, deterministic, prefix-stable for entities, trivially pure for segments, needs no palette extension, no pattern/opacity, no reorder, no backend change — and the boundary fixture already fails on HEAD.

---

## 1. Method and evidence base

| Evidence | Command / source | Result |
| --- | --- | --- |
| Revision and tree | `git rev-parse HEAD`; `git status --porcelain` | `6116c757`; clean |
| Required gate | `.\Makefile.ps1 fe-test-fast managedChartConversion.test.ts ManagedChartRenderer.test.tsx ChartRenderer.test.tsx` | **3 files / 242 tests passed** (5.52 s) — baseline for 347 |
| Chart definitions | `src/mkobi/dashboard_packages/theiss/charts.json:83-108` | G07 = `distribution-mix` / `distribution`; G08 = `prime-mix` / `prime_status` |
| Colour owner | `frontend/src/features/dashboards/ui/charts/managedChartPalette.ts` (303 lines, read in full) | palettes A–E, `entitySeriesStyle`, `assignEntitySeriesStyles`, `segmentColors`, `segmentSeriesStyle` |
| Segment catalogue | `frontend/src/features/dashboards/ui/charts/theissV2PaletteSlots.json:2-6` | 5 keys / 5 slot lists; **no `ad_type` key** |
| Figure builder | `managedChartV2Figure.ts` (`barTrace` 735-771, `marketStack` 869-970, `comparableBars` 971-995, `profileStack` 1478-1614, `profileScatterFigure` 2028-2127, dispatch 2207-2218) | read in the cited ranges |
| Legacy owner | `managedChartConversion.ts:66-80, 165-182, 500-570, 617-663, 672-706, 804-873, 933-1029, 1180-1239` | `buildGroupColorMap`, V1 builders, `v2` dispatch |
| Unmanaged owner | `chartConversion.ts:297-349`; `ChartRenderer.tsx:224-259` | **no colour assigned**; Plotly default colorway applies |
| Plotly default colorway | `frontend/node_modules/plotly.js` 4.3.1, `src/plots/plots.js:1050-1052`, `src/components/color/attributes.js:5-17` | 10 hexes, `colorway[colorIndex % 10]` |
| Export surfaces | `managedChartExportRenderer.ts:187-201`; `managedDashboardExport.ts:679-707`; `managedExportRenderPlan.ts:774-785, 806-838` | figure consumed verbatim; PDF recompiles a **truncated** population |
| Screen/V1 reachability | `ManagedDashboardView.tsx:311-328` (V1 card, no `v2`), `:1758-1766` (V2 passes `v2`) | V1 managed branch is live for a non-V2 binding; only `theiss` (V2) is packaged |
| Hash arithmetic | `.ai/tmp/346_hash_probe.py`, `346_hash_probe2.py`, `346_slot_crosscheck.py` | FNV‑1a replicated from `managedChartPalette.ts:142-148`; slots below |
| Figure evidence | `.ai/tmp/346_figure_probe.test.ts` (9 cases) against the **shipped** `convertManagedChartPresentation` | 9/9 pass; output quoted in §2 |
| Colour-distance arithmetic | `.ai/tmp/346_contrast_probe.py` (CIE76 from sRGB) | approved catalogue's closest pair ΔE76 **1.86** (palette D channels) |
| Prior evidence | `.ai/research/311-theiss-series-color-collisions.md`; `.ai/tasks/done/302-…_DONE.yaml`; register row `P14` (`docs/00-overview/decision-register.md:139`) | entity collision, `P14` ruling, prefix-stability rationale |

Confidence labels used below: **HIGH** = read from code/figure output or measured; **MEDIUM** = inferred from a documented but unobserved input (real source vocabulary); **LOW** = not verified.

---

## 2. Reproduction

### 2.1 The chart code is wrong in the finding (HIGH — `F-01`)

`charts.json`:

| Code | id | `segment_field` | Title |
| --- | --- | --- | --- |
| G07 | `distribution-mix` | `distribution` | Распространение |
| G08 | `prime-mix` | `prime_status` | Прайм-тайм |

`prime_status` exists **only on G08**. Plan 93 `THF-05`, tasks 346/347/314 all say "G07 Unknown and non-prime-time". The label semantics belong to **G08**; the numeric observation ("16% and 29% adjacent for R.O.C.S.") is compatible with either field. Both charts are affected, by the *same* mechanism, so the defect is not in doubt — only the attribution is. **346 recommends correcting the code to "G07 and G08" (or `prime_status` on G08) in `THF-05`, 347 and 314.**

### 2.2 G07 (`distribution`) — reproduced exactly, including 16% / 29%

Colour source: `segmentColors` → `case 'distribution': return [palette.years[0], palette.years[1]]` (`managedChartPalette.ts:288`). **Two colours for an unbounded category list.**

`segmentSeriesStyle` (`:295-303`): a label present in `theissV2PaletteSlots.json` takes `colors[index]`; every other label takes `colors[stableHash('field:segment') % colors.length]`.

Hash arithmetic (HIGH; cross-checked against the audit's table):

| Label | `distribution:` hash | `% 2` | Resolved fill (palette D) |
| --- | ---: | ---: | --- |
| `Орбитальный` (slot 0) | 2229377492 | 0 | `#78AFD9` |
| `Сетевой` (slot 1) | 1464829487 | 1 | `#4A69AE` |
| `Unknown` (unlisted) | 3860783747 | **1** | **`#4A69AE`** |
| `N/A` (unlisted) | 2600882923 | **1** | **`#4A69AE`** |
| `Неизвестно` (unlisted) | 614608285 | **1** | **`#4A69AE`** |
| `Вне прайм-тайма` / `Прайм-тайм` (unlisted here) | 3489671333 / 4181768867 | 1 / 1 | `#4A69AE` |
| `Non-prime-time`, `Вне праймтайма`, `Prime` | 5783774 / 3314424422 / 2420399006 | 0 / 0 / 0 | `#78AFD9` |

Figure output (HIGH — `.ai/tmp/346_figure_probe.test.ts`, case "G07 with the reported shares"), G07 definition, palette D, `segment_order = [Unknown, Сетевой, Орбитальный]`, R.O.C.S. shares 16 / 29 / 55:

```
trace name="Unknown"     fill=#4A69AE  x=[16, 5]
trace name="Сетевой"     fill=#4A69AE  x=[28.999…, 60]
trace name="Орбитальный" fill=#78AFD9  x=[55.000…, 35]
R.O.C.S. order: Unknown 16% (#4A69AE) -> Сетевой 29% (#4A69AE) -> Орбитальный 55% (#78AFD9)
```

The two **physically adjacent** R.O.C.S. segments carry **16 %** and **29 %** and the identical fill — the reported observation, reproduced from the shipped converter.

Adjacency in the default order is worth stating precisely: with no `segment_order` the drawn order is `sorted(keys)`, which in this runtime places `Unknown` first (`Unknown, Орбитальный, Сетевой`), so the colliding pair is separated by `Орбитальный` and touches only in a brand row that lacks it. With the server's `segment_order` — which `profileStack` honours (`:1490-1491`) and `channel` always supplies (`dashboard_query_service.py:1739-1743`) — the pair becomes consecutive. Either way a duplicate fill is drawn in the same chart, and any brand that omits the intervening category makes the duplicate physically adjacent.

All five palettes, `Сетевой` vs `Unknown` (HIGH):

| Palette | `years[1]` (=`Сетевой`) | `others`/slot1 (=`Unknown`) | Equal |
| --- | --- | --- | --- |
| A | `#426C9A` | `#426C9A` | yes |
| B | `#537797` | `#537797` | yes |
| C | `#536EAE` | `#536EAE` | yes |
| D | `#4A69AE` | `#4A69AE` | yes |
| E | `#48658D` | `#48658D` | yes |

**Why it is structural, not unlucky:** with two colours and three rendered categories, a duplicate is a pigeonhole consequence. The repo's *own* geometry fixture already draws three `distribution` segments (`managedChartConversion.test.ts:1522-1525`: `segments = ['10','20','30']` for G05–G09) and asserts no colour, so the duplicate is already present in the test corpus.

### 2.3 G08 (`prime_status`) — the canonical pair is fine; the fallback is not (HIGH — `F-02`)

`segmentColors` → `[...palette.years, palette.others]` (4 colours: `years[0]`, `years[1]`, `years[2]`, `others`).
`theissV2PaletteSlots.json:4` → `["Вне блока", "Вне прайм-тайма", "Прайм-тайм", "Unknown"]`, i.e. slots 0,1,2,3.

- **Canonical pair is distinct on HEAD** (palette D `#4A69AE` vs `#B4BFC9`; palette E `#48658D` vs `#B9C0C8`) — confirmed by the figure probe ("G08 with the exact slot-map labels stays distinct"). 347 must **not** be planned against that phantom.
- **The fallback reproduces the reported symptom.** `prime_status:` hashes at `% 4`: `Вне прайм-тайм` → **3**, `n/a` → 3, `N/A` → 3, `Не прайм-тайм` → 3. Slot **3 is `palette.others`**, i.e. exactly the canonical `Unknown` fill. Figure output (HIGH, palette D, declared order `[Прайм-тайм, Unknown, Вне прайм-тайм]`, R.O.C.S. 16/29/55):

```
trace name="Прайм-тайм"      fill=#D98753  x=[16, 60]
trace name="Unknown"         fill=#B4BFC9  x=[28.999…, 5]
trace name="Вне прайм-тайм"  fill=#B4BFC9  x=[55.000…, 35]
Unknown == Вне прайм-тайм -> true (#B4BFC9)   [equal in every palette]
```

- The opposite direction is equally reachable: an English `Non-prime-time` hashes to slot **2** = `years[2]`, i.e. identical to the canonical **`Прайм-тайм`** orange. Either way an unlisted value adopts an existing semantic fill.
- Therefore the G08 rule cannot be "the pair must differ": the pair already differs. The rule must be **"no rendered category may adopt another rendered category's fill"**, which is exactly the segment rule in §5.

### 2.4 G06 (`ad_type`) — no slot list at all (HIGH — `F-03`)

`theissV2PaletteSlots.json` has no `ad_type` key, so `Object.hasOwn(sourceSlots, field)` is false (`managedChartPalette.ts:299`) and **every** ad type takes the 6-colour hash path. Figure-level labels collide today:

| Label | `% 6` | Fill (palette D) |
| --- | ---: | --- |
| `Анонс спонсора` | 2 | `#D66561` |
| `Анонс события` | 4 | `#7059B7` |
| `Ролик` | 4 | **`#7059B7`** |
| `Погода: спонсор` | 1 | `#D98753` |
| `Спонсорство` | 0 | `#78AFD9` |
| `Спонсор` | 3 | `#B34C96` |

The design sheet's own legend for G06 lists six categories, i.e. a six-slot list at the *limit* of collision-freedom and, because there is no slot list, with no semantic pinning at all. This is a second, independent instance of the same defect and 347's criteria must cover it.

### 2.5 G05 (`duration_seconds`) — real values outside the six-slot list

`duration_seconds` colours = `[years[1], years[2], brand[1], brand[4], brand[3], brand[6]]` (6). Lookup normalises `String(Number(segment))`, so `"05"` ≡ `"5"`. Real data retains a supplied **0 s** (`processing.json: preserve_zero_duration`) and any duration outside 5/10/15/20/25/30 falls back to the hash:

| Segment | Resolved fill (palette D) |
| --- | --- |
| `0 s` | `#D98753` |
| `5 s` | `#4A69AE` |
| `7 s` | **`#4A69AE`** (identical to 5 s) |
| `30 s` | `#6B864B` |
| `35 s` | **`#6B864B`** (identical to 30 s) |

Figure output (HIGH): `0 s / 5 s / 7 s` → `#D98753 / #4A69AE / #4A69AE`.

### 2.6 What is *not* the defect (so 347 does not "fix" it)

| Claim | Status | Evidence |
| --- | --- | --- |
| "Pattern was removed, so same-slot series became identical" | true but **not reversible**: `barTrace` writes `marker: { color }` only; tests pin `Object.keys(marker) === ['color']` | `managedChartV2Figure.ts:759-770`; `managedChartConversion.test.ts:679-687, 732-739` |
| "The legend swatch disagrees with the fill" | **false on every surface**: there is no legend colour map; Plotly draws the entry from `trace.marker.color` | `managedChartV2Figure.ts:765`; `managedChartExportRenderer.ts:187-201` |
| "Exports re-derive colours" | **false**: PNG/PDF consume the compiled figure; the PDF only truncates the **population** | `managedDashboardExport.ts:679-707`; `managedExportRenderPlan.ts:774-785` |
| "Element-level legend toggles are handled" | **false, and structurally impossible today** (`F-07`) | no `restyle`/`onRelayout`/`revision`/`uirevision` anywhere in `frontend/src`; figure memoised on `[chart, result, input]` (`ManagedChartRenderer.tsx:206-209`) |
| "G11 distinguishes subjects by colour" | **false by design on this path** (`F-08`): one marker colour `brand[0]`, `showlegend: false`, identity in label/hover | `managedChartV2Figure.ts:2042, 2092, 2103` |

---

## 3. Inventory of every colour-assigning default path

Legend: "Adjacency-aware?" = does the assignment know which series touch? "Distinct?" = can two rendered series share a fill? "Legend source" = what Plotly draws the swatch from. "Export" = does PNG/PDF read the same value?

| # | Surface | Entry point / builder | Colour owner and rule | Adjacency-aware | Distinct by construction | Overflow | Legend source | Export parity |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P1 | **Managed V2 entity stacks** G01 `stacked_bar`, G02 `share_bar`, G04 `bar_line` | `marketStack` (`managedChartV2Figure.ts:869-970`), styles at `:895`, fallback `:899` | `assignEntitySeriesStyles` (`managedChartPalette.ts:247-274`) → hash slot unless an earlier *touching* entity holds it (`resolvedEntitySeriesStyle` `:204-225`); `kind:'others'` = `palette.others` (`:166, 267`) | **Yes** — presence from `result.rows` per period (`managedChartV2Figure.ts:883-893`) | **Yes for every touching pair**; non-touching duplicates above 10 entities accepted (`P14`) | golden-angle `hsl()` (`:192-201`) | `trace.marker.color` | Yes — pure function of `(paletteId, dimensionMode, groups, rows)`; prefix-stable under `truncatePopulation` |
| P2 | **Managed V2 segment stacks** G05 `stacked_bar` h, G06–G10 `share_bar` (G09 h, G10 v) | `profileStack` (`:1478-1614`), style at `:1498` | `segmentSeriesStyle` (`managedChartPalette.ts:295-303`) **per segment, independently**: slot map → `colors[index]`, else `colors[hash % len]` | **No** | **No** — 2 colours for `distribution`, 4 for `prime_status` (one of them `palette.others`), 6 each for `ad_type`/`duration_seconds`/`position`, 17 for `channel`, 10 default | **None** — modulo only | `trace.marker.color` | Today: per-segment pure, so group truncation cannot change a fill whose label still renders. A neighbour-dependent rule must re-prove this (§6 R2) |
| P3 | **Managed V2 comparable bars** G03 `grouped_bar` | `comparableBars` (`:971-995`), style at `:981` | `yearSeriesStyle` (`managedChartPalette.ts:276-279`): `palette.years[year % 3]` | No | **Yes for ≤3 years**; `2023` and `2026` share slot 1 | none | `trace.marker.color` | Pure in `(paletteId, year)` |
| P4 | **Managed V2 scatter** G11 | `profileScatterFigure` (`:2028-2127`) | single `brand[0]` for every point (`:2042`), `showlegend:false` (`:2103`) | n/a — no colour-coded series | n/a | n/a | none | Yes |
| P5 | **Managed V1 builders** (non-V2 binding → `ManagedV1DashboardView` → `ManagedChartCard` without `v2`) G01 `annualBars`, G02 `annualShareBars`, G04 `weeklyBarsWithPriorLine`, G05–G10 `profileStack`, G11 `scatterFigure` | `managedChartConversion.ts:500-570, 617-663, 672-706, 804-873, 933-1029` | `buildGroupColorMap` (`:165-177`): `sort()`ed unique ids → 13 `GROUP_COLOR_PALETTE` hexes (`:66-80`) → `hsl(index*137.508)` | No (set-scoped, order-tied) | **Yes within the rendered set** (unique index per id) | golden-angle `hsl()` | `trace.marker.color` (`:532, 642, 703, 850, 956, 1080`) | **Not prefix-stable** — removing an id re-colours later ids; not reachable from the shipped V2 dashboard, which is why 302 never had to solve it |
| P6 | **Unmanaged / legacy** `ChartRenderer` (`graph.type` bar/line/scatter/pie) | `convertToPlotlyData` (`ChartRenderer.tsx:224-259`) → `makeTrace` (`chartConversion.ts:340-349`) | **None.** No palette, no `marker.color`; Plotly's `layout.colorway` default `colorway[traceIndex % 10]` (`plotly.js 4.3.1`, `plots.js:1050-1052`, `attributes.js:5-17`) | No | **Yes for ≤10 traces**, duplicates at 11+ | modulo 10 | Plotly default swatch = resolved trace colour | Yes (same figure), but no palette/semantic identity at all |
| P7 | **Export consumers** PNG (per chart) and dashboard PDF | `figureFor` (`managedDashboardExport.ts:679-707`) → `compilePopulationChart`/`convertManagedChartPresentation` → `renderPng` (`managedChartExportRenderer.ts:251-280`) | inherits P1–P4; `imageFigure` clones `data`/`layout` and overrides only size/background (`:187-197`) | inherits | inherits | inherits | inherits | **the seam**: PDF compiles a **truncated** result (`managedExportRenderPlan.ts:774-785`), so P1 needed prefix stability and any neighbour-dependent P2 rule needs the same care |

### 3.1 Colour sets actually in the product

| Set | Contents | Used by |
| --- | --- | --- |
| `palette.brand` | 10 hexes, identical slot semantics in A–E | P1 entity slots; `entitySeriesStyle`; P4 single marker; P2 default field |
| `palette.others` | 1 neutral grey per palette | P1 pooled `kind:'others'` **reserved**; P2 `prime_status` slot 3 (`Unknown`), `ad_type` slot 5, `position` slot 5 — i.e. a *legitimate category colour* there |
| `palette.years` | 3 hexes | P2 `duration_seconds`/`distribution`/`position`, and `ad_type` (`years[0]`, `years[2]`); P3 `yearSeriesStyle` |
| `palette.channels` | 17 hexes | P2 `channel` (has a 17-entry slot list) |
| `GROUP_COLOR_PALETTE` | 13 Plotly-default hexes + golden-angle beyond | P5 only |
| Fixed semantic colours | `COMPARISON_LINE_COLOR = '#7f7f7f'` (`managedChartPlotValues.ts:4`), `PLOT_TEXT_COLOR = '#344255'`, `SCATTER_ARROW_COLOR = '#6b6b6b'`, G11 `brand[0]` | prior-year line, chrome, V1 scatter arrows, G11 |

### 3.2 Sparse / hidden values, overrides

- **Sparse (real).** Both builders skip series with no rows (`marketStack:894`, `profileStack:1494`) and derive presence from rows, never from a declared category list (`P14` amendment). Consequence for segments: because presence is *per brand*, **any two rendered segments can be the touching pair** in some row (a brand that lacks the intermediate segment draws its neighbours together). Therefore the safe segment rule is **all rendered segments pairwise distinct**, not "consecutive in the nominal order" (see §5, C2).
- **Hidden (legend toggles).** Structurally out of reach of a pure figure function (`F-07`). Hiding an intervening series does not re-run any assignment; two now-adjacent, previously non-touching entities can share a fill. **Record as an accepted limitation** (or an explicit future seam in `shared/components/PlotlyComponent.tsx`), never as "handled".
- **Explicit per-series style overrides: none exist.** `PackageChartDefinition` (`api.types.ts:536-554`) carries no style field; no `style_override`/`color_slot`/`series_style` symbol exists in `frontend/src` or `src/mkobi`. The only supported overrides are the palette preference (`mkobi.dashboard.chart_palette.v2`), the slot map, `kind:'others'`, the G11 single-colour override and the comparison-line colour.
- **`SeriesStyle.pattern` / `.symbol`** are computed (`managedChartPalette.ts:139-162`) and never applied on the bar path (`managedChartV2Figure.ts:759-770`, comment at `:763-765`). They exist as dead-by-design future channels (`F-16`); 347 must not use them.

---

## 4. Options compared

| Criterion | (a) Keep existing per-builder assignment | (b) One shared adjacency-aware default reused by every builder that selects independently | (c) Variants |
| --- | --- | --- | --- |
| Reproduces/repairs G07 + G06 + G08 fallback | **No** — collision is structural (2 colours, no slot list) | **Yes** | depends |
| Determinism | n/a | Pure in `(paletteId, field/dimensionMode, ordered rendered series)`; no viewport/typography/clock/locale/storage | same |
| Prefix stability for the bounded PDF | entity path already stable; segment path stable per label | preserved: entity walk untouched (`P14`), segment walk is order-prefix (see R2) | (c3) set-scoped rules **lose** it |
| Semantic identities | preserved but collide with fallbacks | preserved **and pinned**: slot-map labels never move; only unlisted labels are nudged | (c3) breaks them |
| Legend swatch = plotted series | already true (single source) | unchanged; one trace per series, `marker.color` only | unchanged |
| Overflow fallback | none for segments | deterministic derived solid (`overflowSeriesStyle`, `:192-201`), never pattern/opacity/reorder/new marker key | (c1) palette extension: no guarantee at N+1, needs design approval; (c2) brand catalogue everywhere: destroys semantic colours; (c3) server `color_slot`: only identity-global + unique option, needs API/schema work; (c4) visibility cap: forbidden by task 159 |
| Existing tests | green by definition | green: only one segment colour is pinned (`managedChartConversion.test.ts:621`, channel slot 0) and the entity pins (`:635-756`) stay untouched; geometry suites assert heights, not fills | (c1) changes approved hexes → fails `:611-623` and the design sheet |
| Product risk | the reported bug ships | one visible recolour on segment charts only where a duplicate was drawn | higher |

**Rejected outright:** pattern/symbol differentiation (dead on bars, pinned absence), rank remap (forbidden), visibility cap (forbidden), Plotly fork of any kind (not proposed anywhere), legend-hide handling inside the figure (impossible without a seam).

**Recommended shape of (b)** — three small pieces, all in the existing owner module:

1. Extract the shared core of `resolvedEntitySeriesStyle` (`managedChartPalette.ts:204-225`) as a private helper `resolveCatalogueStyle(palette, preferredSlot, variant, blocked)` = "keep the preferred slot unless blocked, else next free catalogue slot, else `overflowSeriesStyle`".
2. Add `export function assignSegmentSeriesStyles(input, field, segments)` returning `Map<string, SeriesStyle>`: walk the rendered segments in drawn order; a slot-map label is pinned to its semantic index; every earlier rendered segment blocks its colour (all-distinct); overflow via `overflowSeriesStyle(key = '${field}:${segment}', blocked)`.
3. `profileStack` (`managedChartV2Figure.ts:1492-1502`) computes that map once and uses `styles.get(segment) ?? segmentSeriesStyle(...)`.

`segmentSeriesStyle` stays exported and behaviourally unchanged for the single-label case, so the palette-approval pin (`:621`) and any future direct call keep their meaning. No new abstraction layer, no new module, no palette edits.

---

## 5. The checkable distinction criterion

Chosen because it is exact, deterministic, palette-independent and already the project's evidence style (figure-object assertions; no test renders Plotly — `PlotlyChart.test.tsx:20-22`, `ManagedChartRenderer.test.tsx:30-31`).

**C1 — Entity adjacency (G01/G02/G04).** For every period `c` and every consecutive pair `(a, b)` in `c`'s **present** order (rows-derived, not the declared category list): `fill(a) !== fill(b)` as exact strings. Screen, PDF typography and the truncated prefix all yield the same fills.

**C2 — Segment adjacency (G05–G10).** For every brand row, take the traces with a non-null value in that row in trace order; every consecutive pair must differ. Because per-brand presence is row-driven, the implementation rule is the stronger, simpler one: **every rendered segment gets a distinct fill**. Verification can therefore be stated as "pairwise distinct over the rendered segment list", which implies C2 for every row.

**C3 — Legend parity.** The legend has exactly one colour carrier: `trace.marker.color`. Assert (i) `Object.keys(trace.marker) === ['color']` for every bar trace, (ii) every legend-visible trace has a distinct `name` (so an entry is attributable), (iii) for segment charts, the set of legend fills equals the set of plotted fills one-to-one. For entity charts above ten rendered identities, duplicate *legend* swatches for series that never touch remain an accepted residual (`P14`), not a criterion.

**C4 — Semantic identity.** Every label in the field's slot map resolves to `colors[slotIndex]` in **all five palettes** — today pinned by `managedChartConversion.test.ts:621` for `channel[0]` and by the slot map for the year-derived entries of `duration_seconds`/`distribution`/`position` — and every entity keeps its hash slot whenever no earlier touching entity holds it. `kind:'others'` is always `palette.others`; a literal brand `OTHERS` never is.

**C5 — Determinism and surface independence.** Identical input → identical fills; no viewport, typography, clock, locale, storage or randomness in the assignment (assert screen vs `MANAGED_PDF_FIGURE_TYPE` figures equal on non-text attributes — the existing assertion at `managedDashboardPdfTypography.test.ts:226-238` must keep passing).

**C6 — No new visual channel.** No `pattern`, `opacity`, `marker.symbol`, marker key, trace reorder, `legendrank` change, value/`customdata` change or axis change.

**C7 — Exact inequality is the gate, *not* a contrast threshold.** Measured: the **approved** catalogue contains adjacent pairs at ΔE76 **15.17–16.21** (A/B/C channels) and any-pair minima as low as **1.86** (palette D `#8E80B6` / `#8C80B3`), 6.05 (B), 6.22 (A), 9.15 (C). A ΔE threshold high enough to mean "visually distinct" (>10) would reject the palette the design already approved as soon as two such channels become adjacent. So:
  - **catalogue colours**: required only to differ exactly;
  - **derived (overflow) colours only**: additionally require ΔE76 ≥ 10 against every colour used in the same chart, because a derived hue is outside the approved set and is the only colour the palette never vetted. This is a narrow, testable guard, not a re-litigation of A–E.

**Overflow fallback (recommended).** Reuse `overflowSeriesStyle(key, blocked)`: deterministic golden-angle solid `hsl(H 65% 50%)`, keyed by the identity, stepping until free; **never** a pattern, opacity, reorder, new marker key or invisible series. Two facts 347 must record rather than "fix": the derived hue does not consult `paletteId` (so a palette switch does not recolour an overflowing series — `P14`'s existing behaviour, kept for a single overflow policy), and derived colours are outside the approved catalogue (test asserts the ΔE guard).

---

## 6. Verdict: `go-with-changes`

**Shared boundary.** One colour owner (`managedChartPalette.ts`) and one mechanism: a deterministic walk over the ordered rendered series of one chart, preferring the semantic/hash slot, blocking only from series that can physically touch, and overflowing to a derived solid. Entities already use it (`P14`, unchanged). Segments adopt it, with "all rendered segments block" as the presence projection. Everything else is documented, not changed.

### 6.1 What 347 must touch (minimal set)

| File | Symbol | Change |
| --- | --- | --- |
| `frontend/src/features/dashboards/ui/charts/managedChartPalette.ts` | `resolvedEntitySeriesStyle` (`:204-225`) → extract `resolveCatalogueStyle`; new `assignSegmentSeriesStyles` | shared core + new exported segment assignment; `segmentSeriesStyle` (`:295-303`) and `assignEntitySeriesStyles` (`:247-274`) keep their contracts and outputs |
| `frontend/src/features/dashboards/ui/charts/managedChartV2Figure.ts` | `profileStack` (`:1478-1614`, style call `:1498`) | compute the map once from the declared segment order and use it |
| `frontend/src/features/dashboards/ui/charts/managedChartConversion.test.ts` | new `describe` beside `solid V2 bar fills` (`:662`) | §6.3 behaviour tests |
| `docs/07-frontend/architecture.md` | **new** section (no styling section exists; headings run `:20-407`) | the product-wide default: owner module, slot semantics, adjacency rule, overflow, surfaces, hidden-series limitation |
| `docs/00-overview/decision-register.md` | new/extended row beside `P14` (`:139`) | 347 **creates** the segment-series rule; `P14` covers entities on managed V2 only |
| *(optional, maintainer)* `.ai/plans/design/MKOBI_REQUIREMENTS_V2.md:194/196, :212` | scope qualifier + stale `implementation/chartPalettes.ts` pointer (`F-13`) | record the segment rule and correct the pointer to `managedChartPalette.ts` + `theissV2PaletteSlots.json` |

**Explicitly no change:** `chartConversion.ts` (assigns no colour — `F-04`), `ChartRenderer.tsx` (Plotly colorway), `managedChartConversion.ts` `buildGroupColorMap` (the P5 surface; already pairwise-distinct within its set, order-sorted and set-scoped — changing it is a separate decision), the entity walk, `theissV2PaletteSlots.json` (do **not** invent source labels; the design itself forbids inventing category identifiers — `implementation/chartPalettes.ts:58-59`).

### 6.2 Required edits to 347's acceptance criteria

1. **Correct the identity.** Replace "G07 Unknown and non-prime-time" with two named cases: **G07 `distribution-mix`** — three rendered categories (e.g. `Орбитальный`, `Сетевой`, plus one unlisted value such as `Unknown`) must be pairwise distinct in all five palettes (today two share `#4A69AE`/`#48658D`); **G08 `prime-mix`** — the canonical pair stays distinct (regression pin) *and* an unlisted non-prime label must not adopt `palette.others` while canonical `Unknown` draws. Fix the chart code in `THF-05`, 347 and 314 (`F-01`).
2. **Replace "across … dashboard types".** Only `theiss` is packaged (`F-06`). State the scope as "every colour-coded managed V2 chart kind (entity stacks G01/G02/G04, segment stacks G05–G10, comparable bars G03)"; state that the legacy/unmanaged surfaces (P5/P6) carry no palette and are **out of scope, unchanged**, and that G11 is single-colour with the legend hidden (`F-08`).
3. **Replace the `chartConversion.ts` target** with `managedChartPalette.ts`; add `buildGroupColorMap` (`managedChartConversion.ts:165-182`) to the inventory as an out-of-scope alternative owner (`F-04`).
4. **State the implementation rule, not just the symptom.** "Every rendered segment of one chart receives a distinct fill (all-distinct, not merely consecutive-in-nominal-order), because per-brand presence may omit any intermediate segment."
5. **Name the overflow rule.** deterministic derived solid, differs from every colour used in the chart, ΔE76 ≥ 10 vs those colours, no pattern/opacity/reorder/new marker key.
6. **Make the legend criterion explicit.** `marker.color` is the only colour carrier; `Object.keys(marker) === ['color']`; every legend entry resolves from its trace; segment legend fills are one-to-one with plotted fills.
7. **Preserve the semantic pins as a criterion.** Slot-map labels keep `colors[index]` in all five palettes; `kind:'others'` keeps `palette.others`; literal `OTHERS` never does; `2023`/`2024` comparable years keep `#4A69AE`/`#D98753` (palette D).
8. **Declare the registered obligation as a create, not an align.** A new decision-register row for segment/keyed series; a **new** `docs/07-frontend/architecture.md` section; optionally the `MKOBI_REQUIREMENTS_V2.md` qualifier (whose §6 line 194 names only charts 1/2/4, so the segment rule contradicts nothing there).
9. **Add the hidden-series limitation** to the criteria text (`F-07`): legend toggles cannot re-open a pure figure assignment; accepted limitation, not coverage.
10. **Keep the gate list** and add the prefix/typography parity assertion to the same suite: `.\Makefile.ps1 fe-test-fast managedChartConversion.test.ts ManagedChartRenderer.test.tsx ChartRenderer.test.tsx` + `npm --prefix frontend run build`. Optionally add `managedDashboardPdfTypography.test.ts`.

### 6.3 Behaviour tests 347 must add (figure-object only)

1. `gives every rendered distribution segment a different fill in palette A–E` — G07 with `Орбитальный`, `Сетевой`, `Unknown`; pairwise-distinct `marker.color`; the unlisted label is the one that moves.
2. `keeps the semantic slot of a known segment while an unlisted label moves` — assert the exact slot-map colours for all five palettes (channel slot 0, the three year slots, prime slot map) *and* the moved label.
3. `never lets an unlisted prime label adopt palette.others while Unknown draws` — the G08 case (`Вне прайм-тайм` today → `others`).
4. `holds for ad_type, which has no slot list` — the G06 six-label collision (`Анонс события` vs `Ролик`).
5. `holds for a duration outside the six-slot list` — `0 s`, `5 s`, `7 s`.
6. `holds with sparse presence` — a brand that omits the middle segment must not draw neighbours in one fill.
7. `overflows deterministically when the catalogue is exhausted` — 5 distribution labels ⇒ 2 catalogue + 3 derived; identical across two calls and across a re-mount; no `pattern`, no extra marker key; ΔE76 ≥ 10 vs used colours.
8. `matches every legend entry to its plotted fill` — `Object.keys(marker) === ['color']`; legend fill set equals plotted fill set.
9. `keeps trace identity, order, legendrank, values and customdata unchanged` (regression pin beside `:732-756`).
10. `agrees between screen, PNG and PDF typography and under the truncated population` — screen vs `MANAGED_PDF_FIGURE_TYPE` equal on marker colours; `groups.slice(0, N)` keeps the surviving fills; a `segment_order`-bearing channel fixture keeps every channel fill.
11. `the existing entity pins stay green` — `assignEntitySeriesStyles` behaviour and `managedChartConversion.test.ts:635-756` unchanged.

### 6.4 Residuals and limitations 347 must record

- **R1 — non-touching duplicates (entities).** Above ten rendered identities, two never-touching entities may share a legend swatch (`P14`). Unchanged by 347.
- **R2 — segment label disappearing under PDF truncation.** `truncatePopulation` filters rows (`managedExportRenderPlan.ts:774-785`); a segment whose only rows belong to a dropped brand leaves the PDF's segment list. With the recommended walk, a *middle* label vanishing can move a later label's fill between screen and PDF. It is bounded (only when such a label exists; `channel` carries a truncation-preserved `segment_order`), but it is the one parity gap in the segment rule. 347 should pin the current fixtures and state the residual; closing it completely needs the server to emit `segment_order` for every profile field (backend, out of scope) or accepts it as a smaller-population artefact.
- **R3 — hidden series.** Legend toggles never re-open the assignment (`F-07`).
- **R4 — source vocabulary is unverified here (MEDIUM).** No archives exist in this worktree (`.ai/tmp` under the main checkout is outside this session's read scope; `data/` holds none), so §2 states *which* strings collide and which deterministic slot they take, not which strings a real publication carries. The audit reached the same boundary (`audit §10`). A real publication must confirm the G07/G08 string inventory before 314 signs off; the defect does not depend on it, because 2 colours and "no slot list" are structural.
- **R5 — derived colours are palette-independent** and outside the approved catalogue (`P14`'s existing behaviour, reused deliberately for one policy).
- **R6 — V1/unmanaged surfaces differ by design** (`F-05`): the same data in a non-V2 binding or an unmanaged graph renders with `buildGroupColorMap` or Plotly's colorway. Documented, not changed.

---

## 7. Confidence

| Claim | Confidence |
| --- | --- |
| G07 = `distribution`, G08 = `prime_status`; THF-05 mis-attributes the pair | **HIGH** (`charts.json:83-108`) |
| Canonical `Unknown` / `Вне прайм-тайма` are distinct on HEAD | **HIGH** (figure probe + slot map) |
| G07 has 2 colours; `ad_type` has no slot list; both collide by construction | **HIGH** (code + figure probe) |
| Unlisted `prime_status` labels can take `palette.others` (the reported symptom) | **HIGH** for `Вне прайм-тайм`/`n/a`/`N/A`/`Не прайм-тайм` (hash arithmetic + figure output) |
| The 16 %/29 % R.O.C.S. adjacency is reproduced | **HIGH** for the fixture; **MEDIUM** that the real R.O.C.S. row carries exactly those shares in that order |
| Which exact source strings a real publication carries | **MEDIUM/LOW** — no archives here (R4) |
| Legend swatch = fill on screen/PNG/PDF; exports clone the figure | **HIGH** (`managedChartV2Figure.ts:765`, `managedChartExportRenderer.ts:187-201`) |
| Hidden-series adjacency is structurally unavailable | **HIGH** (no event seam; memoised figure) |
| Any ΔE threshold would reject approved palette colours | **HIGH** (measured ΔE76 1.86 minimum in palette D channels) |
| The proposed rule keeps every existing pin green | **HIGH** for the one pinned segment colour and the entity pins; the geometry suites assert heights only |

---

## 8. Evidence index

- Probes (throwaway, `.ai/tmp`): `346_hash_probe.py`, `346_hash_probe2.py`, `346_slot_crosscheck.py`, `346_contrast_probe.py`, `346_figure_probe.test.ts` (9/9 against the shipped converter).
- Commands: `.\Makefile.ps1 fe-test-fast managedChartConversion.test.ts ManagedChartRenderer.test.tsx ChartRenderer.test.tsx` → 3 files / 242 tests passed; `.\frontend\node_modules\.bin\vitest.cmd run --root . --reporter=verbose .ai/tmp/346_figure_probe.test.ts` → 9/9.
- Source: `managedChartPalette.ts:84-115, 139-162, 164-169, 180-225, 247-279, 281-303`; `theissV2PaletteSlots.json:2-6`; `managedChartV2Figure.ts:706-771, 869-970, 971-995, 1478-1614, 2028-2127, 2207-2218`; `managedChartConversion.ts:66-80, 165-182, 500-570, 617-663, 672-706, 804-873, 933-1029, 1180-1239`; `chartConversion.ts:297-349`; `ChartRenderer.tsx:224-259`; `ManagedChartRenderer.tsx:202-243`; `ManagedDashboardView.tsx:311-328, 1758-1766`; `managedChartExportRenderer.ts:187-201, 251-280`; `managedDashboardExport.ts:679-707`; `managedExportRenderPlan.ts:774-785, 806-838`; `managedChartPlotValues.ts:4`; `src/mkobi/dashboard_packages/theiss/charts.json:83-108`; `src/mkobi/dashboard_packages/theiss/processing.json:30-31, 39-40`; `src/mkobi/services/dashboard_query_service.py:1725-1764`; `src/mkobi/db/repositories/dashboard_query_repo.py:742-808`.
- Tests: `managedChartConversion.test.ts:610-623, 635-650, 662-756, 1019-1031, 1518-1525`; `managedDashboardPdfTypography.test.ts:226-238`; `ManagedChartRenderer.test.tsx:30-31`; `PlotlyChart.test.tsx:20-22`.
- Library: `frontend/node_modules/plotly.js` 4.3.1 — `src/plots/plots.js:1050-1052`, `src/components/color/attributes.js:5-17`.
- Decisions/design: `docs/00-overview/decision-register.md:139` (`P14`); `.ai/plans/design/MKOBI_REQUIREMENTS_V2.md:178, 194, 196, 212, 233`; `.ai/plans/design/implementation/chartPalettes.ts:47-77, 58-59`; `.ai/problems/01_theiss_real_data_dashboard_spec.md:287-288`.
- Audit: `.ai/tmp/audit-346-347-355-356.md` (`F-01`–`F-08`, `§4.4`, `§7`).

Signed: **Researcher (DeepSeek V4.1 Flash)**, 2026-12-10, revision `6116c757`, worktree `C:\py_dev\mkobi\.worktrees\glowing-comet`, tree clean. No source, test, config, task, plan or git state was modified.
