# Dashboard review at aff7b7af

**Current disposition at `4d8ce734` (2026-11-24):** [Plan 66](66-dashboard-legend-and-adaptive-width-review.md) retains earlier acceptances, including 163. Two coding actions are ready: 160 actual plot-width legend packing and 165 adaptive content search. Codex owns 165 final acceptance/164 and real-response gate replay afterward. MVP remains 12/16 (75%).

Codex reviewed `aff7b7af` on 2026-11-23. **Accept 162 and 166; reopen 160 and 163.** Task 164's independent small-production-PDF check passes. Full visual/export acceptance remains open. MVP remains **12/16 (75%)**; no release gate closes.

## Verified delivery

| Task / check | Verdict | Evidence / next action |
| --- | --- | --- |
| 162 · Intrinsic screen viewport | Accepted | Real production resize 1920 → 1366 → 390 → 1920: all 30 scatter labels survive, narrow height 2074 px, wide height returns to 460 px, zero measured label/label or label/marker intersections. Explicit caller-bound, fixed-viewport, observer cleanup and no-query tests pass. |
| 166 · Mutable renderer boundary | Accepted | Deep data/layout detachment preserves the frozen plan. The ordinary UI now downloads the small eleven-family PDF; independent Poppler inspection passes all nine checks. No fake encoder artifact is counted. |
| 160 · Rows / legends / rails | Reopened · DeepSeek ready | Narrow pair overlap is fixed (zero adjacent overlaps), but wide export wrapping divides horizontal label space by entity count, producing 7464 px figures. Right legends lose five entries. PDF Av text is clipped. Fix the existing geometry policy; do not raise limits. |
| 163 · Placement / caption geometry | Reopened · DeepSeek ready | One 64-candidate list and the explicit 200 px ceiling are repaired. The height ladder still skips a feasible compact PDF frame; marker-band preprocessing escapes the comparison budget. The rotated Y caption overlaps a tick. |
| 165 · Immutable content plan | Code verified; Codex acceptance waits on 160/163 | Shared one-image estimate remains exactly 105508864 B. Real eleven-family small plans pass; dense plans refuse before any render because their producer geometry is defective. No new planner implementation is requested. |
| 164 · Artifact matrix | Small PDF check passed; final acceptance waits on 165/167 | Seven real PNGs pass independent metadata/CRC inspection. Dense G05 PNG and full PDF refuse. A decoder pass does not establish complete raster legends or correct caption placement. |
| 167 · Integer display labels | New · DeepSeek ready | Apply the user's latest whole-number display rule through the existing shared formatter, preserving analytical values and common screen/PNG/PDF behavior. |

Frontend gates: **86 files / 1575 tests passed**, 85.74 s, four workers; lint and production build pass. Coverage: statements 87.32%, branches 81.03%, functions 87.53%, lines 89.83%. The pre-existing newline-only PDF-plan test difference is untouched. No backend, source calculations, deployment or full-inventory import changed.

## Repair decisions

### 160 — horizontal width and real legend envelopes

`groupLabelWrapLength` computes `(width × 0.5) / ids.length`. Horizontal categories consume separate **vertical** rows; their number must not divide the horizontal label gutter. At width 1600 with 30 entities it forces four-character wraps. G05–G09 compile to **7464 px** at every tested width 600–1600, with no compiler presentation-limit hint. The public command correctly refuses before rendering; its producer is wrong. Derive a horizontal label share from actual card width, selected typography and the other reserved bands, independent of row count. Keep wide ordinary names readable on one line and narrow labels wrapped. Height follows actual wrapped lines and rows, within the supported envelope or with a truthful typed limit.

The row-pitch repair also misidentifies a **three-line** tick as two lines: its real bbox is 46.2 px at 12 px font. The added `0.7 em` on every line double-counts line-box room. Use Plotly's actual line advance with a small measured allowance; validate the full text bbox rather than copying the current estimate into tests. The narrow 30-row pair is now 2448 px high, despite needing less room for those actual 46.2 px labels. Preserve its zero overlaps and shared baselines.

For G01, the 30-entry screen legend needs 580 px, while the 588 px figure leaves only **486 px** after margins. Five entries are clipped in the screen and downloaded PNG. The entry formula is useful, but it is a **legend envelope**, not the whole figure height: reserve actual top/bottom/anchor room once. Validate all entries against Plotly's real clip rectangle at both typography profiles. Do not remove the safety room or restore a blanket oversized multiplier.

The small PDF's G05 Av text runs beyond its image boundary, although the screen-profile PNG is complete. Keep the existing rail/value semantics and `x = 1.025`; account for the selected profile's full text width plus its paper offset when reserving the right band. Integer display formatting may shorten the text, but cannot replace a correct reservation.

### 163 — useful height attempts and honest bounded work

The real converter at PDF width 1600 chooses **1576 px** automatically. The same converter with a legal content ceiling of **550 px** places **all 30 labels**; 500 px refuses. Thus the normal fixture is feasible: the ladder tries the initial frame, one line of growth, then the stacked estimate, skipping compact two-dimensional frames. Use small monotonically growing geometric steps within the legal interval, reserving the last of at most eight attempts for the authoritative ceiling. Do not insert a fixture-specific 550 px rule, change typography, omit labels or enlarge budgets. Required regression: automatic geometry must find a readable frame instead of refusing a document which an actual smaller frame can fit.

The 64-candidate bound is fixed, but `freeColumnsFor` scans every pixel column against markers outside the comparison counter. Scratch instrumentation of the unchanged algorithm counts **3215520 marker-band checks across three attempts for 30 varied-width labels**, while reporting only 4626 comparisons. This exceeds even three 100000-comparison allowances. Use a finite geometry-derived set of useful columns (plot/marker boundaries and nearby candidate origins), cache reusable bands within an attempt, and charge actual obstacle comparisons during generation and placement to the same per-attempt budget. Keep normal 30/60 fixtures feasible. Never clamp counters or exempt work by calling it preprocessing. Make comments/statistics state their actual per-attempt units.

The rotated Y caption currently shares the native numeric rail: the ordinary small fixture's `60` tick intersects it at both 1920 and 390. Keep the native axes and the centred caption, but place its full rotated block in the outer part of the existing left band with typography-aware clearance from tick labels. Recheck both profiles, actual SVG rectangles and the PDF raster. This belongs to the existing label/caption collision contract; no parallel axis system is needed.

### Latest user requirements

**Integer display labels:** percentages, absolute values, totals and supplied average-duration labels show no decimal places (`3.3% → 3%`, `3.5% → 4%`). Round only at the shared presentation seam, consistently for screen/PNG/PDF; do not round stored measures, ratios, coordinates, means, bar lengths or snapshot numeric facts. Task 167 owns this independently.

**Highest-volume brands first:** this is already the production contract. `DashboardQueryRepo.market_entity_rank` orders the selected measure sum descending (nulls last, deterministic ID tie break); `DashboardQueryService._finish_chart` applies the shared structure rank; the V2 horizontal axis uses that order with reversed autorange. The review screenshot had deliberately synthetic **ascending group IDs with ascending values**, so it did not demonstrate a production ranking defect. The corrected contract fixture reverses groups/points while retaining values/rows; Codex verifies its actual rendered top-to-bottom order. Preserve server ranking for absolute and 100% charts and paired rows; do not add an independent UI sort by equal percentage widths. Existing synthetic Others placement and scope rules remain unchanged.

## Evidence and gate walk

All current evidence is under [the owned review directory](../../tmp/codex-review-aff7b7af-20261123/). Inputs are explicitly synthetic three-/30-entity eleven-family contracts, with production React/Plotly and ordinary export actions. They are not fresh API/calculation or source-data acceptance.

- [Production resize/export replay](../../tmp/codex-review-aff7b7af-20261123/browser-results.json), [native hover and zero pair overlaps](../../tmp/codex-review-aff7b7af-20261123/native/results.json), [actual clip/caption bounds](../../tmp/codex-review-aff7b7af-20261123/bounds/results.json), [small caption bounds](../../tmp/codex-review-aff7b7af-20261123/bounds-small/results.json).
- [Real small PDF](../../tmp/codex-review-aff7b7af-20261123/3-dashboard.pdf), [independent nine-check report](../../tmp/codex-review-aff7b7af-20261123/3-dashboard.inspection.json). Expectations were derived from recorded request inputs and the actual page plan, not the artifact. Six A3 landscape pages, 697626 B. All six pages were rasterized; pages 1/3/5/6 receive visual review, including the clipped Av rail and the overlapping Y caption. This passes the mutation repair, not the final design gate.
- [PNG inspections](../../tmp/codex-review-aff7b7af-20261123/png-inspections.json): seven artifacts pass. Dense G05 has no artifact because production refuses; it is not counted as inspected. The dense G01 PNG visibly clips its final legend entries despite correct metadata.
- [Actual compiler heights and dense planner refusals](../../tmp/codex-review-aff7b7af-20261123/pdf-candidates.json), [independent scatter height sweep](../../tmp/codex-review-aff7b7af-20261123/scatter-height-sweep.json), [hidden-comparison instrumentation](../../tmp/codex-review-aff7b7af-20261123/comparison-instrumentation.json), [pure buffer equality](../../tmp/codex-review-aff7b7af-20261123/buffer-probe.json). Counted stub ports prove admission/order only; they do not produce PDF evidence.
- [Corrected ranked fixture replay](../../tmp/codex-review-aff7b7af-20261123/ranked/browser-results.json). The original unordered fixture is retained as adversarial geometry evidence, not attributed to the live API.

Codex executed every newly ready branch: 166 → small 164 PDF; 162 → narrow/return resize and placement checks; 160/163 → real compiler/page-fit probes; artifact download → independent inspection and raster review. G-PRESENTATION is held by **160/163/167 code**. G-EXPORT is held by those producer fixes and Codex's subsequent 165/164 acceptance. G-FINAL waits on those visual gates. Codex owns final real-response staging/consumption as soon as these concrete failures are repaired; no user-triggered staging task is required. B07/data/install/publication acceptance is retained. TQ-03 alone needs external CI-maintainer runner/PR inputs. No measured implementation ETA exists.

Reuse 160/163, accepted dependency 162 satisfied. **160, 163 and 167 are ready**; serialize shared figure/conversion test files. No repeated implementation for accepted 162/166 or delivered 165/164. The canonical active Mermaid is maintained in [the roadmap](theiss-roadmap.md).

[Synchronization and artifact hashes](../../tmp/codex-review-aff7b7af-20261123/review-evidence.json) verify eight live YAML records, acyclic dependencies, three ready DeepSeek tasks, downstream Codex readiness and 12/16 milestones. Accepted tasks 162/166 and the completed 164a check are removed from the active graph. The owned preview is stopped; port 18725 has no listener, browser contexts are closed and no Docker resources were created. [Retirement](../../tmp/codex-review-aff7b7af-20261123/retirement.json). Unrelated working-tree changes and retired historical files remain untouched.
