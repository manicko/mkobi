# Dashboard acceptance review at d2fb5359

**Current disposition at `798d7dc9` (2026-11-26):** [Review 69](69-dashboard-weekly-budget-validation.md) accepts 156/DV2-3C. 168 fixes the ordinary weekly capture but still ignores wider numeric/missing total labels; its existing criterion is reopened. MVP is 12/16 (75%). Codex completed production/development replay and artifact inspections; remaining visual/export/final gates wait on this single DeepSeek correction. No source-data reimport.

Codex reviewed `d2fb5359` on 2026-11-23. **Accept 167; reopen 160/163 on two reproducible criteria.** Previous 162/166 acceptance is retained. Both small and dense production PDFs now download and pass independent inspection, but raster completeness and the solver's work bound still fail. MVP remains **12/16 (75%)**; no visual/final gate closes.

| Task / gate | Verified state and next action |
| --- | --- |
| 167 | **Accepted.** Shared percentage, absolute and Av labels use whole numbers; half-away-from-zero and zero normalization pass, numeric source arrays remain unchanged. Actual PNG/PDF show the formatted values. |
| 160 | **Reopened · DeepSeek ready.** Width/row-count coupling, legend clipping, tick overlap and the PDF Av rail are repaired. However the normal dense PDF has **zero visible percentage labels out of 90** in G05. Reserve actual bar-text room, not only group tick-label room. |
| 163 | **Reopened · DeepSeek ready.** Compact automatic PDF height is 611 px; narrow screen has all 30 labels at 1990 px and returns to 460 px. Caption/tick overlap and the explicit caller ceiling are repaired. But rejected horizontal marker tests still escape the comparison counter. |
| 165 | Delivered planner verified; **Codex final acceptance after 160/163**. The real dense public command selects width 1368, plans 12 pages and renders all eleven figures within the existing admission policy. No planner implementation is requested. |
| 164 | **Codex artifact checks executed; final acceptance after 165.** Eight PNG metadata/CRC checks pass. Real small/dense PDFs pass 9/9 checks each, seven/twelve A3 pages. Dense bar labels are missing in the raster, so these decoder passes do not close G-EXPORT. |
| G-PRESENTATION | Codex production small/dense replay passes prior layout, full legends, point-label and caption checks at 1920/1366/390/resize return. Final acceptance waits on the two failed code criteria and the final real-response replay. |
| G-FINAL | Waits on presentation/export acceptance; data/install/publication evidence retained. Independent TQ-03 still needs CI-maintainer runner/PR inputs. |

Frontend: **87 files / 1605 tests passed**, 91.07 s, four workers; lint and build pass. Coverage: statements 87.44%, branches 81.10%, functions 87.59%, lines 89.97%. Only the pre-existing newline-only PDF-plan test diff remains in frontend. Codex changed no source/tests and launched no subagents.

## 160 — visible bar labels

The previous fixes are real: complete 30-entry legends fit their actual clip rectangles; narrow paired group labels do not overlap; whole-number Av labels fit the PDF right band. Preserve them.

At the actual dense export width **1368**, G05's PDF figure is **924 px** high, with 30 single-line groups and three substantial one-third segments each. The formatter provides 90 `33%` strings, but real Plotly creates **90 `.bartext` nodes with `display: none`**, visible count **0**. The production PDF's page 6 confirms it. A text-node count or nonempty `trace.text` assertion cannot prove label visibility. This affects geometry/readability, not rounding or source data.

`groupRowPitch` returns 24 for a single-line group regardless of the selected bar-label typography. That is sufficient for the axis group name, but not necessarily for a 17 px in-bar label with Plotly's own padding and default 0.2 bar gap. Pinned Plotly `traces/bar/plot.js` subtracts **2 × TEXTPAD** from the bar; `TEXTPAD` is 3 px. It can therefore hide every otherwise wide percentage label in this ordinary fixture. The horizontal figure also still adds `(topBand - 48)` after already reserving its top band; charge the actual bands once.

The new vertical-legend helper also treats the existing **whole-figure minimum** as content before adding margins. An unpressured small G01 grows from 350 to **452 px**, weekly from 420 to **522 px**, and the vertical profile minimum from 400 to **502 px**, even though their legends need no such growth. Preserve those baseline whole-figure minima: `max(existingWholeFigureMinimum, legendEnvelope + actualBands)`. Do not use `max(existingWholeFigureMinimum, legendEnvelope) + actualBands`. Keep the correctly enlarged dense legend (690 px on screen / 874 px in the PDF profile). This restores the reference-shaped case without sacrificing complete dense legends or reintroducing clipping.

**Decision:** keep the existing shared row policy. Its required pitch must accommodate both the full wrapped group label and the selected profile's actual in-bar text box/padding. Keep the usual gap when it fits. A dense horizontal layout may use a compact **0.05 bar gap** when needed for readable text; derive its row height and gap together, preserve a visible inter-row gap, and share the policy across screen/export and paired members. Do not hard-code a fixture height, lower fonts/floors, turn off the existing small-segment protection, move values outside the chart, or widen budgets. Truly narrow segments may retain the existing documented hide behavior; ordinary wide one-third segments must not disappear because the row band was sized only for ticks.

A diagnostic using the same real compiler figure and installed Plotly proves feasibility: height **1020 / gap 0.05** draws all **90** labels at the declared 17 px; height **1050 / gap 0.1** also draws all 90; height **1050 / gap 0.2** draws none. These are diagnostic variants, not a fabricated production pass or a prescribed literal. Derive actual geometry, remove duplicated band charges, and rerun the real resource/page planner. The actual PNG/PDF must retain integer percentages, complete Av text, full groups and paired alignment without violating the 9 pt floor.

Include Plotly's effective text transform in that check: CSS `font-size: 17px` alone does not prove 17 drawn pixels if `uniformtext` scales the label. Preserve the actual printed floor, rather than qualifying a shrunken raster from the nominal compiler font.

## 163 — count rejected marker checks

The finite transition-column set and height ladder materially improve the solver. The remaining defect is the position of `charge(budget)` in `freeColumnsFor`: it occurs **after** the horizontal-overlap rejection. Every rejected test has already compared a candidate column with a marker, yet consumes no allowance. Generation and placement must use the same bound, including negative obstacle tests.

Independent scratch instrumentation increments before that predicate without modifying production sources. The preserved 30-point varied-width witness **places successfully**, reports a maximum of **44175** comparisons, but performs:

| Attempt plot height | Actual marker comparisons, excluding other placement work |
| --- | ---: |
| 324 | 113940 |
| 382 | 113940 |
| 475 | 128340 |

Each exceeds the **100000 per-attempt** bound before placement work is included. The 60-/100-point probes likewise exceed the allowance despite eventually reporting the typed limit. An exhaustion test which charges only positive overlaps misses this case.

**Decision:** charge before every marker rejection. Reduce redundant origins so normal fixtures still fit: the blocking predicate changes only at the two integer transition boundaries implied by `rect.x < left + labelWidth` and `left < rect.right`. The extra `rect.x` / `rect.right - labelWidth` cuts do not change that blocker set. Use exact integer transitions and cache reusable bands; retain deterministic useful nearby candidates. No new solver, instrumentation service, budget increase or reported-count clamp. Preserve the repaired compact ladder, exact reprojection, 64 total candidates, eight height attempts, full labels and caption clearance. Tests must fail when the charge is moved back below the negative rejection; record actual generation-inclusive work, not only a reason code from an already-exhausting fixture.

## Evidence, scope and downstream walk

All current evidence is in [the owned review directory](../../tmp/codex-review-d2fb5359-20261123/). The three-/30-entity eleven-family inputs are explicitly synthetic geometry contracts, not fresh real-source calculation acceptance.

- [Production replay](../../tmp/codex-review-d2fb5359-20261123/browser-results.json), [native hover / pair ticks](../../tmp/codex-review-d2fb5359-20261123/native/results.json), [legend/caption bounds](../../tmp/codex-review-d2fb5359-20261123/bounds/results.json), [small caption bounds](../../tmp/codex-review-d2fb5359-20261123/bounds-small/results.json).
- [Small PDF](../../tmp/codex-review-d2fb5359-20261123/3-dashboard.pdf), [inspection](../../tmp/codex-review-d2fb5359-20261123/3-dashboard.inspection.json); [dense PDF](../../tmp/codex-review-d2fb5359-20261123/30-dashboard.pdf), [inspection](../../tmp/codex-review-d2fb5359-20261123/30-dashboard.inspection.json). Expected snapshots/page plans are derived from request inputs and the real compiler/page planner, not from the PDFs. All pages rasterized; G01/G05/G10/G11 and small G11 visually reviewed. Dense PDF is 2201933 B; small PDF is 691668 B.
- [Eight PNG inspections](../../tmp/codex-review-d2fb5359-20261123/png-inspections.json), [actual dense G05 raster](../../tmp/codex-review-d2fb5359-20261123/dense-page-06.png), [hidden-label measurement](../../tmp/codex-review-d2fb5359-20261123/g05-bar-labels.json), [feasibility diagnostics](../../tmp/codex-review-d2fb5359-20261123/g05-bar-labels-feasibility.json).
- [Actual generation counts by attempt](../../tmp/codex-review-d2fb5359-20261123/comparison-instrumentation.json), [public command / real page plan](../../tmp/codex-review-d2fb5359-20261123/export-width-probe.json), [compiler candidate heights](../../tmp/codex-review-d2fb5359-20261123/pdf-candidates.json), [tests](../../tmp/codex-review-d2fb5359-20261123/tests.log). Counted stub ports in the public-command probe prove admission/planning only; browser downloads are the real artifacts.

Codex exercised the newly ready producer/plan/artifact branches in this review. Final acceptance is held by concrete code defects in **160/163**, not an unexecuted Codex small-PDF action. Reuse those tasks; **no new implementation task is needed**. 167 is removed from the active graph. After both repairs, Codex immediately consumes 165/164, stages the final real-response matrix, and walks G-PRESENTATION/G-EXPORT → G-FINAL. Do not redispatch delivered planner/export code or mark artifact parser success as full visual acceptance.

Read-only discovery also checked the current local API for a reusable source-data target. Its admin inventory contains one dashboard with no package binding; no import, reset, provisioning or deployment was performed. The prior retained full-response/archive scratch is absent. Restoring the owned real-data acceptance target remains a **Codex staging action after these known frontend failures**, not an external user blocker; a full 35-file reimport is not needed to reproduce either current defect. TQ-03's runner/PR inputs are the only external dependency. No implementation ETA is supported by measurements.

[Synchronization and artifact hashes](../../tmp/codex-review-d2fb5359-20261123/review-evidence.json) check eight live YAML records, the acyclic dependency chain and both ready DeepSeek repairs. The corrected ranked-fixture replay preserves descending top-to-bottom brand order at all tested widths. [Owned preview retirement](../../tmp/codex-review-d2fb5359-20261123/retirement.json): no listener on 18725, no new Docker resources, browser contexts closed, evidence retained and unrelated files preserved.
