# Task 311 — Theiss series colour collisions: reproduction, consumers and strategy

**Task:** `311-research-theiss-series-color-collisions.yaml` (research gate for 302 and 314)
**Executor:** Researcher (DeepSeek V4.1 Flash) · **Verification owner:** Codex
**HEAD:** `46e4b4e0c9e6598ddac7a56f55b16f10e389ac1b` (research baseline) · **HEAD when this report was finalised:** `7638058ef378b02a1bc7b944c85acc6cd471d790`
**Worktree:** `C:\py_dev\mkobi\.worktrees\playful-cabin` (this worktree; `frontend/node_modules` present)
**Read-only:** no source, test, config, compose, task or plan file was modified. The only writes are this report and throwaway probes under `.ai/tmp/`.

> **HEAD movement (recorded, not caused here).** Another session advanced HEAD from `46e4b4e0` to `7638058e` while this report was being written (task/plan/config commits, including the two files that were already dirty at the baseline). `git diff --name-only 46e4b4e0..7638058e -- frontend` is **empty**, so every frontend/palette/figure file cited here is byte-identical; the only `src` change is `src/mkobi/config.py` (deployment config, unrelated to charts). The required gate was re-run at `7638058e`: **192 passed**. All task-311 findings are unchanged.

> **Tech Lead narrowing applied.** The original dashboard screenshots and a served dashboard are **not available** (this worktree's dev stack is stopped and has no dev database volume; `docker ps` shows only the test DB/Redis; nothing listens on 5173/22732). "Rendered evidence" is therefore the **figure output of the shipped converter** (`trace.name`, `marker.color`, order, `legendrank`) plus the palette module and the pinned tests. No browser render and no stack start/stop was performed. This limitation is recorded in §9.

---

## 0. Verdict (summary)

**`research_gate: go-with-changes`.**

The collision is real, deterministic and reproduced from repository inputs and the real archives: **`TISWELL` and `ЛЕСНОЙ БАЛЬЗАМ`** are the #1 and #2 brands in the reported scope, hash to **brand slot 8** (`hash % 10 = 8`), and read **`#477B96` in palette E** (`entitySeriesStyle`), which is both their bar fill and their legend swatch. They are physically adjacent in the 2026 stack and adjacent in the legend; they also collide in **G04 weekly** segments in seven 2026 weeks. The cause is not the hash alone: it is that `barTrace` writes **only** `marker.color` (the per-variant hatch was removed by `a1fd5f82`, 2026-11-22), so two identities in one slot became pixel-identical. A **second real colliding pair** exists (`BIOREPAIR` and `COLGATE`, 2024) plus `PRESIDENT` and `REVYLINE` in G04 weeks, and three brands share slot 8 in the same 2026 chart (`TISWELL`, `ЛЕСНОЙ БАЛЬЗАМ`, `ЭВАЛАР`).

A touching-pair fix **is technically possible inside the existing 10-slot palette** — the "touching graph" of the reproduced chart needs only **3–4 colours** (max degree 4 annual / 10 weekly) — but it requires a **result-scoped assignment**, which contradicts two protected invariants: `MKOBI_REQUIREMENTS_V2.md:194` ("same `entity_id → color_slot` mapping, independent of filter/rank/year", "do not tie colour to order after sorting") and the task-159 contract ("Do not remap by rank"). It also cannot give per-legend uniqueness above 10 rendered entities. Therefore the gate passes **only if** task 302 records the accepted consumers, the reservation and overflow strategy **and** obtains a design/requirements waiver for a result-scoped, prefix-stable assignment (§8).

---

## 1. Evidence base and commands

| Evidence | Command / source | Result |
|---|---|---|
| HEAD and worktree state | `git rev-parse HEAD`; `git status --porcelain` | `46e4b4e0…`; only two pre-existing modified files (`docs/06-backend/configuration.md`, `tests/dashboard_packages/test_batch_namespace_cleanup.py`) — neither touched here |
| Required gate | `.\Makefile.ps1 fe-test-fast managedChartConversion.test.ts ManagedChartRenderer.test.tsx` | **2 files, 192 tests passed** (3.26 s at `46e4b4e0`, 3.15 s re-run at `7638058e`); `fe-install` not needed |
| No served dashboard | `docker ps`; `Get-NetTCPConnection -State Listen -LocalPort 5173,22732` | only `…-test-db-1`, `…-test-redis-1` (plus unrelated containers); **no listener** on 5173/22732 |
| Brand vocabulary | `.ai/tmp/311_brand_scan.py` (polars over all 35 archives) | 2,152,877 eligible rows; **41 eligible brands**; slots 0–9 hold 5,6,4,2,5,3,1,5,5,5 brands |
| Vocabulary reconciliation | `.ai/tmp/311_vocab_reconcile.py` | `brandName_clean` has **77 distinct names over all rows**, but only **41 over eligible rows** (`Competitor == yes`, the only rows the pipeline charts) |
| Scope list and adjacency | `.ai/tmp/311_scope_scan.py`, `.ai/tmp/311_toothpaste_scope.py` | 42 audience×category scopes; the pair is **rank 1 and 2 in all 7 toothpaste scopes** |
| Weekly adjacency | `.ai/tmp/311_weekly_scope.py` | 130 ISO weeks; G04 also merges the pair (2026-W01,02,04,05,06,07,08) |
| Figure evidence | `.ai/tmp/311_figure_probe.test.ts` (vitest, root = repo; imports the **real** `convertManagedChartPresentation`) | 5 probes pass; writes `.ai/tmp/311_figure_evidence.json` |
| Touching-graph metrics | `.ai/tmp/311_graph.py` | 13-brand scope: max degree 4, greedy 3 colours; 41-brand: max degree 6, greedy 3 colours |
| Regression origin | `git show --stat a1fd5f82`; `git show a1fd5f82 -- …managedChartV2Figure.ts` | `marker: { color, pattern }` → `marker: { color }` in `barTrace`; task `159-render-solid-design-palette-fills_DONE.yaml` |
| Archive identity | `Get-FileHash` over 35 files, digest of the sorted `name sha256` lines | 35 files, 352,112,434 bytes, digest `171dc9a60e814b711cf4f2d3df3614e3bb57d4be849c6739b8ab80fafc4c9a1e` (list in `.ai/tmp/311_archive_sha256.txt`) |

All archive-derived numbers are **HIGH** confidence (direct measurement). The inference that the capture's scope is `category = ЗУБНАЯ ПАСТА` with a single audience is **MEDIUM** confidence (§3.1). Plotly's legend behaviour is **HIGH** (dependency source, cited).

---

## 2. The collision, exactly

### 2.1 Identity, hash and slot

`entitySeriesStyle(input, group)` (`managedChartPalette.ts:164-169`):

```ts
if (group.kind === 'others') return { color: palette.others, pattern: '', symbol: 'circle' }
const hash = stableHash(`${input.dimensionMode}:${group.kind}:${group.id}`)
return seriesStyle(palette.brand, hash, Math.floor(hash / palette.brand.length))
```

- `stableHash` is FNV‑1a over UTF‑16 code units (`managedChartPalette.ts:142-148`).
- A real brand's identity is `kind = "brand"`, `id = "brand:<exact name>"` (`managedDashboard.types.ts:132-145`, `brandGroupId`).
- So the hashed key is `brand:brand:brand:<name>`; the fill slot is `hash % 10` and the (now discarded) hatch variant was `floor(hash / 10) % 6`.

Measured at HEAD (`.ai/tmp/311_brand_scan.py`):

| Identity | Group id | FNV‑1a hash | Slot | Variant (dead) |
|---|---|---|---|---|
| `TISWELL` | `brand:TISWELL` | `416849508` | **8** | 4 (`x`) |
| `ЛЕСНОЙ БАЛЬЗАМ` | `brand:ЛЕСНОЙ БАЛЬЗАМ` | `58363388` | **8** | 0 (solid) |

### 2.2 Fill and legend swatch in every palette

Slot 8 per palette (`CHART_PALETTES`, `managedChartPalette.ts:84-115`), identical for both identities:

| Palette | Name | Slot 8 | Others grey |
|---|---|---|---|
| A | Calm Blue | `#AC8871` | `#B5BDC6` |
| B | Editorial | `#8B9B81` | `#B2B8BF` |
| C | Soft Spectrum | `#C9907A` | `#B8C0C9` |
| D (default) | Spectrum Clear | `#4A7897` | `#B4BFC9` |
| E | Spectrum Deep | **`#477B96`** | `#B9C0C8` |

The swatch is the fill: `barTrace` emits `marker: { color: series.style.color }` and nothing else (`managedChartV2Figure.ts:731-742`); Plotly draws a legend item's marker from `trace.marker.color` (`node_modules/plotly.js/src/components/legend/style.js:217`). The figure-level assertion is in the probe: every bar trace's `Object.keys(marker) === ['color']`, `'pattern' in marker === false` (also pinned by `managedChartConversion.test.ts:735-737`).

### 2.3 Figure reproduction (real scope, palette E)

Scope and order reproduced in §3. The shipped converter (`convertManagedChartPresentation`, `managedChartConversion.ts:1180-1204` → `marketStack`, `managedChartV2Figure.ts:839-912`) emits, in server order:

| # | Trace name | Fill | legendrank | Legend swatch |
|---:|---|---|---:|---|
| 1 | `TISWELL` | `#477B96` | 13 | `#477B96` |
| 2 | `ЛЕСНОЙ БАЛЬЗАМ` | `#477B96` | 12 | `#477B96` |
| 3 | `PRESIDENT` | `#AE892A` | 11 | `#AE892A` |
| 4 | `SPLAT` | `#778B49` | 10 | `#778B49` |
| 5 | `АСЕПТА` | `#A34D83` | 9 | `#A34D83` |
| 6 | `R.O.C.S.` | `#137C78` | 8 | `#137C78` |
| 7 | `REVYLINE` | `#AE892A` | 7 | `#AE892A` |
| 8 | `BIOREPAIR` | `#8071A5` | 6 | `#8071A5` |
| 9 | `COLGATE` | `#8071A5` | 5 | `#8071A5` |
| 10 | `BIOMED` | `#1C5E9A` | 4 | `#1C5E9A` |
| 11 | `INFANETIM TECHNOLOGY` | `#B65954` | 3 | `#B65954` |
| 12 | `LEVRANA` | `#B37445` | 2 | `#B37445` |
| 13 | `ЭВАЛАР` | `#477B96` | 1 | `#477B96` |

- **13 rendered entities, 9 distinct fills.** Slot 8 is shared by 3 identities; slot 4 by 2; slot 9 by 2.
- Plotly sorts legend entries by `legendrank` ascending (`node_modules/plotly.js/src/components/legend/get_legend_data.js:114-136`), so the visual legend order is the reverse of the trace order: `ЭВАЛАР, LEVRANA, INFANETIM TECHNOLOGY, BIOMED, COLGATE, BIOREPAIR, REVYLINE, R.O.C.S., АСЕПТА, SPLAT, PRESIDENT, ЛЕСНОЙ БАЛЬЗАМ, TISWELL`. The reported pair is the **last two legend entries — adjacent there too**.
- Stack order is trace order (first trace at the bottom), so `TISWELL` sits directly under `ЛЕСНОЙ БАЛЬЗАМ`: adjacent segments, identical fill.

### 2.4 Pooled legend variant ("a smaller legend with Others")

4 named brands + the pooled Others identity (the second captured legend), 2026-only scope, palette E:

| # | Trace name | Fill | Swatch |
|---:|---|---|---|
| 1 | `TISWELL` | `#477B96` | `#477B96` |
| 2 | `ЛЕСНОЙ БАЛЬЗАМ` | `#477B96` | `#477B96` |
| 3 | `PRESIDENT` | `#AE892A` | `#AE892A` |
| 4 | `R.O.C.S.` | `#137C78` | `#137C78` |
| 5 | `Others` (`id: 'others'`) | `#B9C0C8` | `#B9C0C8` |

The pooled group is `kind: 'others'`, `id: 'others'`, label `OTHERS` (`managedDashboard.types.ts:139-145`), drawn as `Others` (`entityLabel`, `managedChartV2Figure.ts:292-294`) and reserved to `palette.others` (`entitySeriesStyle` line 166). **Pooling does not help the reported pair**: the two largest brands are still named, adjacent, and identical.

### 2.5 Why it is a regression (the reported "may be a regression")

Commit `a1fd5f82` (2026-11-22, task 159) changed exactly one line in `barTrace`:

```diff
-    marker: { color: series.style.color, pattern: { shape: series.style.pattern, fgcolor: color, solidity: 0.12 } },
+    // colour and nothing else, so the per-variant hatch pattern is never applied.
+    marker: { color: series.style.color },
```

Before that commit the pair had **different** hatch variants (`TISWELL` = `x`, `ЛЕСНОЙ БАЛЬЗАМ` = solid), so the two segments and swatches were visually distinguishable even in one slot. After it, `SeriesStyle.pattern` is computed and discarded for every bar (`managedChartV2Figure.ts:735-737`), and the merge became pixel-exact. The solid-fill change is the approved design (task 159), so a fix cannot restore the pattern; it must be colour.

Caveat for the "fix by hatch" idea: the variant is `floor(hash/10) % 6`, so even pre-`a1fd5f82` same-slot pairs could share a hatch (`ДОКТОР МОМ` and `КОДЕЛАК` both variant 1). The pattern was mitigation, not a guarantee.

---

## 3. Real adjacency by period

### 3.1 Which scope the capture shows (inference)

- All 35 archives: 2,152,877 eligible rows, 41 brands, years 2024–2026.
- 42 real `(audience, category)` scopes. The pair co-occurs in 7; in **all 7 it is rank 1 (`TISWELL`) and rank 2 (`ЛЕСНОЙ БАЛЬЗАМ`)** (`.ai/tmp/311_scope_scan.json`).
- Problem 04 §3 states G01 shows `Partial: 26515 of 26763 facts observed` (difference **248**). The scan's blank-`RtgPerSum` count for `category = ЗУБНАЯ ПАСТА`, `audience = W 30-50` is **exactly 248** (`.ai/tmp/303_archives_groups.json`; re-measured here: 25,509 eligible, 25,261 non-null). That ties the capture to the toothpaste category and one audience. Exact fact totals still differ by 1,254, so this is **MEDIUM** confidence, not a claim of byte-exact reproduction.
- The reproduced scope used below is `category = ЗУБНАЯ ПАСТА`, `audience = W 30-50`: **13 brands, 22 (year, brand) observations**, 25,509 eligible rows.

### 3.2 Chart order and per-year presence

Order = `market_entity_rank` (`dashboard_query_repo.py:582-611`): `SUM(measure) DESC`, then name. Groups are returned in that order and the pool last (`dashboard_query_service.py:2337-2359`). Presence is drawn from `result.rows`: a brand with no row in a year contributes no stack area.

| Rank | Brand | Slot | Years present | 2024 | 2025 | 2026 |
|---:|---|---:|---|---:|---:|---:|
| 1 | `TISWELL` | 8 | 2026 | – | – | 3887.044 |
| 2 | `ЛЕСНОЙ БАЛЬЗАМ` | 8 | 2025, 2026 | – | 875.739 | 1020.052 |
| 3 | `PRESIDENT` | 4 | 2024–2026 | 629.869 | 627.360 | 151.311 |
| 4 | `SPLAT` | 6 | 2024, 2025 | 654.399 | 436.783 | – |
| 5 | `АСЕПТА` | 5 | 2024 | 651.842 | – | – |
| 6 | `R.O.C.S.` | 3 | 2024–2026 | 231.094 | 33.601 | 4.740 |
| 7 | `REVYLINE` | 4 | 2024–2026 | 164.281 | 32.794 | 13.990 |
| 8 | `BIOREPAIR` | 9 | 2024, 2025 | 71.336 | 119.002 | – |
| 9 | `COLGATE` | 9 | 2024 | 125.928 | – | – |
| 10 | `BIOMED` | 0 | 2025 | – | 69.260 | – |
| 11 | `INFANETIM TECHNOLOGY` | 1 | 2026 | – | – | 15.637 |
| 12 | `LEVRANA` | 7 | 2024 | 0.466 | – | – |
| 13 | `ЭВАЛАР` | 8 | 2026 | – | – | 0.215 |

(Values are `SUM(RtgPerSum)` per cell from the eligible source rows; the dashboard's selected measure is not recorded in the capture, and the rank order is the same for `RtgPerSum` in this scope, so adjacency is unaffected by the measure choice.)

### 3.3 Touching (physically adjacent) pairs per period

Touching = consecutive in that year's **present** order. Absent intervening brands are skipped, so the touching pairs are not rank±1.

| Year | Present | Touching pairs | Colliding touching pairs | Absent intermediaries skipped |
|---|---:|---:|---|---|
| 2024 | 8 | 7 | **1** — `BIOREPAIR` and `COLGATE` (slot 9, `#8071A5` E) | `COLGATE(9) → LEVRANA(12)` skips `BIOMED(10)`, `INFANETIM(11)` |
| 2025 | 7 | 6 | **0** | `SPLAT(4) → R.O.C.S.(6)` skips `АСЕПТА(5)`; `BIOREPAIR(8) → BIOMED(10)` skips `COLGATE(9)` |
| 2026 | 7 | 6 | **1 — the reported pair** `TISWELL` and `ЛЕСНОЙ БАЛЬЗАМ` (slot 8, `#477B96` E) | `PRESIDENT(3) → R.O.C.S.(6)` skips `SPLAT(4)`, `АСЕПТА(5)`; `REVYLINE(7) → INFANETIM(11)` skips `BIOREPAIR(8)`, `COLGATE(9)`, `BIOMED(10)`; `INFANETIM(11) → ЭВАЛАР(13)` skips `LEVRANA(12)` |

Non-touching duplicates in the same chart still duplicate the **legend** swatch: in 2026, `ЭВАЛАР` (rank 13) shares slot 8 with the pair; `REVYLINE` (rank 7) shares slot 4 with `PRESIDENT`.

### 3.4 The weekly consumer (G04) also merges the pair

G04 is `bar_line`, `iso_week_previous_year`; it shares `marketStack` and therefore `entitySeriesStyle`. Weekly scan of the same scope (130 ISO weeks, `.ai/tmp/311_weekly_scope.json`):

- max 5 brands present in a week; touching graph: 13 nodes, 21 distinct pairs, **max degree 10**, greedy **4 colours**;
- **2026: the pair is consecutive and identical in W01, W02, W04, W05, W06, W07, W08** (slot 8);
- `PRESIDENT` and `REVYLINE` (slot 4) merge in 2024-W09, 2025-W38, 2026-W12;
- 2024: 1 colliding week-pair; 2025: 1; 2026: 10.

So the finding is not annual-only: the weekly chart reproduces the same merge across many weeks, exactly matching "the symptom occurs in multiple categories".

### 3.5 More entities than palette slots

- Reproduced scope: **13 rendered entities into 10 slots** (9 distinct fills).
- Whole eligible vocabulary: **41 brands** over 2024–2026 (29/34/30 present per year), 10 distinct fills, 3/4/4 colliding touching pairs per year (`311_figure_evidence.json`).
- **But "more entities than slots" does not force a touching collision.** The touching graph is a union of per-year paths: 13-brand chart = 14 edges, max degree 4, greedy **3** colours; 41-brand chart = 54 edges, max degree 6, greedy **3** colours (`311_graph.json`). Ten catalogue slots are therefore sufficient to make **every touching pair** distinct. What is *not* achievable with 10 slots is **per-chart/per-legend uniqueness** for >10 rendered identities — that is a pigeonhole fact, and it is exactly what the captured "14 named series" legend violates (the design's own cap is "up to 10 simultaneously visible", `MKOBI_REQUIREMENTS_V2.md:26`).
- **Correction to the pre-dispatch audit.** `audit-307-311.md §2` reports "slot 8 holds 10 of the 77 brands". 77 is the distinct `brandName_clean` vocabulary over **all** rows; only 41 names are pipeline-eligible (`Competitor == yes`), and slot 8 holds **5** of those 41 (`TISWELL`, `ЭВАЛАР`, `ЛЕСНОЙ БАЛЬЗАМ`, `СПАЗГЕЛЬ`, `ДИМЕКСИД`). The conclusion (structural duplication) is unchanged; the numbers are corrected here.

### 3.6 Literal `OTHERS` brand vs the pooled Others identity

- The eligible vocabulary contains **no brand literally named `OTHERS`** (`311_brand_scan.py`: `others_like: []`). The literal identity is a supported, pinned construction (`managedChartConversion.test.ts:57-58`, `:710-725`; `ManagedChartRenderer.test.tsx:1281-1299`).
- A literal `brand:OTHERS` hashes to **slot 9** (palette E `#8071A5`), never the pool grey; the pool always takes `palette.others` (`managedChartV2Figure.ts:166`). Both facts are pinned and must survive 302.
- Because slot 9 is also `BIOREPAIR`/`COLGATE`, a literal `OTHERS` brand rendered with them would share `#8071A5` — a third collision class the strategy must handle the same way.

---

## 4. Root cause and the constraints that decide the fix

1. **Slot collision** — inevitable for a hash of 41+ identities into 10 slots (measured occupancy 1–6 per slot).
2. **No second channel** — `barTrace` writes only `marker.color` (`managedChartV2Figure.ts:735-737`); tests pin `Object.keys(marker) === ['color']` and no `pattern` (`managedChartConversion.test.ts:679-687`, `:735-737`). Reusing `pattern`/`symbol` is therefore not an available option without reversing task 159.
3. **Stable identity mapping is an approved requirement** — `MKOBI_REQUIREMENTS_V2.md:194`: *"Графики 1/2/4 используют одно и то же соответствие `entity_id → color_slot`, независимо от фильтра/ранга/года … Не связывать цвет с порядком после сортировки."* Task 159's contract repeats: *"Do not remap by rank … introduce a ten-entity visibility cap."* (`159-render-solid-design-palette-fills_DONE.yaml`).
4. **Therefore** a neighbour-aware / result-scoped assignment — the only mechanism that *guarantees* distinct touching fills inside 10 slots — **changes an approved invariant**. That is the reason this gate is `go-with-changes`, not `go`: the technical approach is feasible and proven feasible by the graph metrics, but it cannot be shipped as an implementation detail.

---

## 5. Consumer trace, ordering and export impact

| Consumer | Entry point | What changes | Notes |
|---|---|---|---|
| Screen chart | `ManagedChartRenderer.tsx:202-209` → `convertManagedChartPresentation` | `marker.color` of brand bar traces in `marketStack` charts | Screen passes `v2` (`paletteId`, `dimensionMode`, `viewport`) — the assignment must **not** read `viewport` |
| Standalone chart PNG | `useManagedChartPngAction` → `createManagedExportCommands` → `managedDashboardExport.ts:679-707` (`figureFor`) | same fills, `MANAGED_PDF_FIGURE_TYPE` for PDF and screen profile for PNG | uses the **full** snapshot result, no truncation |
| Dashboard PDF (bounded) | `managedDashboardExport.ts:1094-1147` → `boundManagedPopulation` (`managedExportRenderPlan.ts:957`) | same fills, but each over-ceiling chart is **truncated to the first `shown` groups** (`truncatePopulation`, `managedExportRenderPlan.ts:775-785`, used at `:899`, `:943`) | **Prefix stability is mandatory**: colours of the surviving prefix must equal the screen's colours for that prefix |
| Export snapshot | `managedDashboardExportSnapshot.ts:199,214,861` | **no change**: it freezes `palette_id` and `figureInput` (`paletteId`, `dimensionMode`) only — colours are re-derived at export | the assignment must be a pure function of `(paletteId, dimensionMode, result.groups, result.rows)` |
| Chart families affected | `G01` `stacked_bar`, `G02` `share_bar`, `G04` `bar_line` (all `marketStack` + `entitySeriesStyle`); any brand-filled bar chart in any package | entity fills only | `G03` uses `yearSeriesStyle` (`managedChartV2Figure.ts:923`); `G05–G10` use `segmentSeriesStyle` (`:1375`); `G11` scatter uses one marker colour — all unaffected |
| Legacy V1 path | `convertManagedChart(..., undefined)` → `annualBars`/`buildGroupColorMap` (`managedChartConversion.ts:165-182`) | unaffected | V1 sorts ids and uses a 13-colour list + golden-angle HSL, i.e. the *opposite* stability trade-off; not the shipped V2 path |

**Ordering invariants that must not move:** trace order = `result.groups` order (`marketStack:852-859`), `legendrank = groups.length - index` (`:857`), `traceorder: 'normal'`, `barmode: 'stack'`. A colour change must not reorder traces, alter `legendrank`, values, `customdata`, annotations, axis categories or geometry.

**Export parity analysis:**
- Screen and PNG compile the **same full result** → identical fills if the assignment is pure.
- The PDF compiles a **prefix** of the same result. With a set-aware assignment (like `buildGroupColorMap`, which sorts the id set), removing groups recolours the survivors and the PDF would disagree with the screen. With a **prefix-stable** assignment (each entity's colour depends only on entities before it in `result.groups`), the shared prefix is identical and parity holds.
- `managedDashboardPdfTypography.test.ts:227-238` already requires the PDF figure's non-text attributes to equal the screen figure's for the same result — the assignment must be **typography-independent**.
- `managedDashboardExport.boundedPopulation.test.ts:400-429` compares the bounded document to a `preTaskPlan` compiled by the same converter (both sides use the new code, so it passes automatically); its literal pin is geometry (`width === 1287`), which colours do not affect. It does not, by itself, prove screen/PDF colour parity.

---

## 6. Pinned expectations that would need adapting

| Pin | File:line | Effect of a result-scoped fix |
|---|---|---|
| `fills every bar with its exact catalogue colour in palette %s` — `trace.marker.color === entitySeriesStyle(group).color` for 14 entities + literal `OTHERS`, all 5 palettes | `managedChartConversion.test.ts:689-708` | **Fails** wherever a colour is reassigned to resolve a touching collision. Must become "equals the resolved style for this rendered result", with `entitySeriesStyle` kept for the no-conflict case |
| `keeps an unknown source category, the literal OTHERS brand and the pool solid` — colours equal `entitySeriesStyle(...)` | `managedChartConversion.test.ts:710-725` | Same; the reserved facts (literal `OTHERS` ≠ pool grey; pool = `palette.others`) must stay |
| `keeps trace identity, order, coordinates and values unchanged` — `Object.keys(marker) === ['color']` | `managedChartConversion.test.ts:727-737` | **Must keep passing**: the fix may not add `pattern`, `opacity` or any marker key |
| `retains server order and distinguishes a typed pool … across filtering` — first trace's marker equal in full and filtered figures | `managedChartConversion.test.ts:635-650` | Passes only because the pinned entity is **first** (no predecessor). A broader "any entity keeps its colour when unrelated entities are filtered out" expectation would fail and is **not** pinned today |
| Palette approvals: 10 brand slots, pool grey, first channel/year colour | `managedChartConversion.test.ts:611-623` | Unaffected unless the palette itself is extended |
| `keeps a real brand named OTHERS distinct from the pooled group` | `ManagedChartRenderer.test.tsx:1281-1299` | **Must keep passing** |
| Screen/PDF non-text equality at the same result | `managedDashboardPdfTypography.test.ts:227-238` | **Must keep passing** → no typography/viewport in the assignment |
| Screen/PDF identical data/text | `managedChartPlotValues.test.ts:189-198` | **Must keep passing** |
| G11 single marker colour = `brand[0]` | `managedChartConversion.test.ts:3059-3061`, `:3089`, `:3110` | Unaffected (scatter path) |

`ManagedChartRenderer.test.tsx:29-34` **mocks `PlotlyChart`**, so neither suite can prove pixels; they only assert figure objects. That is why this report's "rendered evidence" is the figure object.

---

## 7. Boundary fixture (proves the recommended boundary)

**Fixture identity:** `theiss-311-scope-w30-50-toothpaste`, extracted from the 35 archives (digest `171dc9a6…`, 352,112,434 bytes) by `.ai/tmp/311_toothpaste_scope.py`. It is the real chart that reproduces the reported pair and a second real colliding pair.

**Data (13 groups, server order, 22 year-cells; values = `SUM(RtgPerSum)`):** the table in §3.2. Years 2024–2026; absent cells are real absences, not zeros.

**Palette:** all five, `dimensionMode = 'brand'`, chart = the G01 definition (`stacked_bar`, `calendar_year`, `show_totals`).

**The boundary assertion — it fails at HEAD and must pass after 302:**

```
for every period (year) and every consecutive pair in that period's present order:
  traceColor(left) !== traceColor(right)
for every palette in {A,B,C,D,E}
and for both the full legend and the pooled (top-4 + Others) legend
and with the screen typography and the PDF typography
and on the prefix result.groups.slice(0, 4) (the PDF truncation shape)
```

Concretely at HEAD (probe `.ai/tmp/311_figure_probe.test.ts`, 5/5 pass; the probe asserts **today's** equality — the negation of the boundary assertion — so it documents the failure without being a red test):

- `TISWELL` and `ЛЕСНОЙ БАЛЬЗАМ` are equal in all five palettes (2026 touching pair) → boundary **fails today**;
- `BIOREPAIR` and `COLGATE` are equal in all five palettes (2024 touching pair);
- `PRESIDENT` and `REVYLINE` are equal in the weekly weeks listed in §3.4;
- the pooled 2026 result has 5 traces and still contains the identical pair.

A second fixture variant should pin the reservations: `[BRAND_A, brand:OTHERS, POOLED]` must keep the literal `OTHERS` in its brand slot and the pool on `palette.others` (already covered by `managedChartConversion.test.ts:710-725`).

**Where it belongs in 302:** a new `describe` block inside `frontend/src/features/dashboards/ui/charts/managedChartConversion.test.ts` (same file, same harness), using a literal fixture (hand-authored groups/rows, not derived by the converter) so a converter change cannot agree with itself. Keep the existing `solid V2 bar fills` block and add the touching-pair assertion beside it.

---

## 8. Research gate

### 8.1 Verdict: `go-with-changes`

- **Not `go`:** the approach that guarantees the outcome (result-scoped neighbour-aware assignment) contradicts `MKOBI_REQUIREMENTS_V2.md:194` and the task-159 contract, and it cannot deliver per-legend uniqueness above 10 rendered entities. Both must be decided and recorded before 302 is dispatched.
- **Not `no-go`:** the collision is fixable without changing chart data, trace order, values, geometry or export snapshots; the existing 10-slot palette is provably sufficient for touching-pair distinctness in this data (greedy 3 annual / 4 weekly colours), and the boundary fixture exists and fails at HEAD.

### 8.2 Required change before dispatch (record in task 302)

**W1 — Design/requirements waiver (blocking).** Amend `MKOBI_REQUIREMENTS_V2.md:194` (and the "no rank remap" clause of task 159) to permit a **result-scoped, prefix-stable** entity→slot assignment for V2 brand bars, or approve the alternative server-side persisted registry (below) and move it out of 302's frontend-only file scope. Without this, 302 cannot satisfy both the design rule and THEISS-02.

**W2 — Accepted consumers (the complete list).** Screen `ManagedChartRenderer`, standalone PNG (`figureFor`), dashboard PDF incl. bounded population (`boundManagedPopulation` + `truncatePopulation`), and the export snapshot (no change; colours re-derived). V1, G03, G05–G10 and G11 are out of scope.

**W3 — Reservation strategy.**
1. `palette.others` is reserved for `kind: 'others'` only (unchanged, `managedChartPalette.ts:166`).
2. A literal brand `brand:OTHERS` stays in the brand pool, is never assigned the pool grey, and participates in conflict resolution like any brand (pinned).
3. `dimensionMode` keeps its own namespace (`brand:` vs `advertiser:`) and the same entity id must resolve identically across G01/G02/G04 for the **same rendered result**.
4. No colour is read from `viewport`, typography, `Date`, randomness, locale or storage.

**W4 — Assignment and overflow strategy (exact).**
1. Compute the rendered entity list in server order (`result.groups`, unchanged, pool last).
2. Determine presence per category from `result.rows` keyed by the chart's category identity (`year` for G01/G02; `iso_year`+`iso_week` for G04). Absent entities are skipped, so adjacency is the **present** consecutive order, not rank±1.
3. Walk the list in order. Entity *i* keeps its current hash slot as its **preferred** colour unless an **earlier** entity that touches it in any category already has that colour; otherwise take the next catalogue slot cyclically (deterministic) until a free one is found. This is prefix-stable by construction and keeps the hash colour for every non-conflicting entity.
4. **Overflow:** if all ten catalogue slots are already used by earlier touching neighbours, assign a deterministic **solid** colour derived from the identity (e.g. golden-angle HSL over a stable id order, as `buildGroupColorMap` does at `managedChartConversion.ts:165-182`). Never a neighbour's colour, never `pattern`, never `opacity`, never a reorder, never a new marker key. Record it as a technical limit. It was not observed in the reproduced data (annual greedy 3 colours, weekly 4), but weekly charts can give one brand up to 10 distinct weekly neighbours (§3.4), so the branch must exist and be tested.
5. **Parity:** the function must produce identical colours for the same `(paletteId, dimensionMode, groups, rows)` under both typographies and the PNG/PDF paths, and identical colours for the first *N* groups when the PDF truncates (`boundManagedPopulation`).
6. **Do not** change trace order, `legendrank`, `barmode`, values, `customdata`, hover, annotations, axis categories or geometry; do not extend the five approved palettes in 302.

**W5 — Residual to state in 302's acceptance (not a blocker for this gate's wording).** Above 10 rendered identities, duplicate legend swatches remain for entities that never touch (`TISWELL`/`ЭВАЛАР` 2026, `PRESIDENT`/`REVYLINE`). Fixing that needs a palette extension or a visibility cap/pooling (design + server), not a style-channel trick. The design's own cap is 10 (`MKOBI_REQUIREMENTS_V2.md:26`), so the captured 14-name legend is already outside the approved product rule.

**Rejected alternatives (with reasons):**
- *Hatch/pattern or symbol* — dead for bars (`barTrace:735-737`); tests pin `Object.keys(marker) === ['color']`; reinstating it reverses task 159.
- *Curated extra palette slots only* — preserves identity stability but does not **guarantee** distinctness (a hash into any finite set collides), and changes every chart's colours.
- *Rank-based remap* — explicitly forbidden by the design rule and task 159.
- *Ten-entity visibility cap* — forbidden by task 159 and out of 302's scope.
- *Server-served `color_slot` in `GroupIdentity`* — the only option that keeps identity-global stability **and** guarantees uniqueness (a persisted catalogue), but it is an API/backend change outside 302's files; record as the alternative if W1 is refused.

---

## 9. Limitations and evidence not obtained

1. **Original dashboard screenshot** — absent from the repository (only `.ai/plans/design/*.png` design sheets exist). The reported capture cannot be re-compared pixel-for-pixel.
2. **Served dashboard / pixel capture** — this worktree's dev stack is stopped and its DB volume does not exist; nothing listens on 5173/22732. No browser render was attempted (the Tech Lead narrowing also forbids starting a stack). `ManagedChartRenderer.test.tsx` mocks Plotly, so the test suites cannot produce pixels either.
3. **The capture's exact entity selection (14 names) and exact filter state** — unknown. The scope is inferred at MEDIUM confidence from the 248-fact match; the reproduced chart has 13 real brands instead of 14, which is a deterministic equivalent with the same pair and the same rank positions.
4. **A candidate algorithm's output** — not produced: implementing it is task 302. The report proves feasibility (graph metrics, boundary fixture) and specifies the contract; it does not claim a shipped result.
5. **Production-scale data** — only the 35 archives (3,421,233 source rows / 2,152,877 eligible) were measured; no dev database exists in this worktree.
6. **Pixel/contrast verification of the overflow colours** — none performed; the overflow branch is specified, not rendered, and its colours are outside the approved catalogue (W4.4).

---

## 10. Evidence index (files and commands actually used)

- Commands: `git rev-parse HEAD`; `git status --porcelain`; `.\Makefile.ps1 fe-test-fast managedChartConversion.test.ts ManagedChartRenderer.test.tsx` (192 passed); `docker ps`; `Get-NetTCPConnection -State Listen -LocalPort 5173,22732`; `git show --stat a1fd5f82`; `git show a1fd5f82 -- frontend/.../managedChartV2Figure.ts`; `git show a1fd5f82:.ai/tasks/done/159-render-solid-design-palette-fills_DONE.yaml`; `.\.venv\Scripts\python.exe .ai\tmp\{311_brand_scan,311_vocab_reconcile,311_adjacency,311_scope_scan,311_toothpaste_scope,311_weekly_scope,311_graph}.py`; `.\frontend\node_modules\.bin\vitest.cmd run --root . .ai/tmp/311_figure_probe.test.ts` (5 passed).
- Source: `frontend/src/features/dashboards/ui/charts/managedChartPalette.ts:84-198`; `managedChartV2Figure.ts:292-310,707-743,839-912,2000-2095`; `managedChartConversion.ts:60-199,1180-1239`; `ManagedChartRenderer.tsx:188-239`; `managedDashboardExport.ts:679-707,1094-1147`; `managedExportRenderPlan.ts:775-785,860-989`; `managedDashboardExportSnapshot.ts:199,214,861`; `frontend/src/shared/types/managedDashboard.types.ts:132-145`; `src/mkobi/dashboard_packages/theiss/{charts,processing}.json`; `src/mkobi/db/repositories/dashboard_query_repo.py:582-611`; `src/mkobi/services/dashboard_query_service.py:2337-2359`.
- Tests: `managedChartConversion.test.ts:611-623,635-650,679-750,3059-3115`; `ManagedChartRenderer.test.tsx:29-34,1281-1299`; `managedDashboardPdfTypography.test.ts:227-238`; `managedDashboardExport.boundedPopulation.test.ts:185-219,400-429`; `managedChartPlotValues.test.ts:189-198`.
- Design/contract: `.ai/plans/design/MKOBI_REQUIREMENTS_V2.md:26,104,194`; `.ai/tasks/done/159-render-solid-design-palette-fills_DONE.yaml`; `.ai/problems/04_theiss_dashboard_followup_problems.md:18-22`; `.ai/tmp/audit-307-311.md §2`.
- Dependency source: `frontend/node_modules/plotly.js/src/components/legend/style.js:217`; `.../get_legend_data.js:114-136` (plotly.js 4.3.1).
- Throwaway artifacts: `.ai/tmp/311_brand_scan.{py,json}`, `311_vocab_reconcile.{py,json}`, `311_adjacency.{py,json}`, `311_scope_scan.{py,json}`, `311_toothpaste_scope.{py,json}`, `311_weekly_scope.{py,json}`, `311_fixture.json`, `311_graph.{py,json}`, `311_figure_probe.test.ts`, `311_figure_evidence.json`, `311_archive_sha256.txt`.

---

Signed: Researcher (DeepSeek V4.1 Flash), 2026-12-08, HEAD 46e4b4e0 (gate re-run green at 7638058e; `git diff --name-only 46e4b4e0..7638058e -- frontend` empty); evidence: `.\Makefile.ps1 fe-test-fast managedChartConversion.test.ts ManagedChartRenderer.test.tsx` (2 files / 192 tests passed); `.ai/tmp/311_brand_scan.py`, `311_vocab_reconcile.py`, `311_scope_scan.py`, `311_toothpaste_scope.py`, `311_weekly_scope.py`, `311_graph.py` over the 35 Theiss archives (digest `171dc9a6…`); `.ai/tmp/311_figure_probe.test.ts` (5/5) over the real `convertManagedChartPresentation`; `git show a1fd5f82`; `docker ps` + port probe (no served dashboard); `frontend/src/features/dashboards/ui/charts/{managedChartPalette.ts, managedChartV2Figure.ts, managedChartConversion.ts}`; `.ai/plans/design/MKOBI_REQUIREMENTS_V2.md:194`; `.ai/tasks/done/159-render-solid-design-palette-fills_DONE.yaml`. No source, test, config or task file was modified.
