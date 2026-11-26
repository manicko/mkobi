# Heading-aware export review at c7097885

**Current disposition at `798d7dc9` (2026-11-26):** [Review 69](69-dashboard-weekly-budget-validation.md) accepts 156/DV2-3C. 168 fixes the ordinary weekly capture but still ignores wider numeric/missing total labels; its existing criterion is reopened. MVP is 12/16 (75%). Codex completed production/development replay and artifact inspections; remaining visual/export/final gates wait on this single DeepSeek correction. No source-data reimport.

Codex reviewed `c7097885` on **2026-11-24**. **Accept 163; reopen 160 on the real dense export path.** Retain 162/166/167. MVP remains **12/16 (75%)**; no release gate closes. No new implementation task is needed.

| Record | Verified result / next action |
| --- | --- |
| 163 | **Accepted.** Actual generation/placement counts agree with reported per-attempt maxima: 30 varied-width labels fit at 11828 comparisons; 60 fit at 45939. The 100-point witness truthfully reaches the geometry ceiling within eight attempts. Actual screen and PDF-profile label/marker/caption checks pass. |
| 160 | **Reopened · DeepSeek ready.** All 90 ordinary dense G05 percentages now render at the declared PDF profile; small vertical baseline heights are restored. However the actual package's section heading makes G05 fail the 9 pt floor, and every public content-width attempt refuses before rendering. Correct excess horizontal legend/band reservations and the unrepresentative integration test. |
| 165 | **Codex verification after 160.** Pure estimator/immutability/admission repairs remain verified. Current small eleven-family content plans pass; actual dense geometry still refuses. No planner rewrite is requested. |
| 164 | **Partial checks executed; Codex final acceptance after 165.** Eight actual PNG inspections pass. A fresh small full-dashboard PDF has six A3 pages and passes 9/9 independent checks. Dense full PDF has no artifact because production refuses before rendering. |
| G-PRESENTATION / G-EXPORT / G-FINAL | Remain open on the concrete 160 failure and subsequent Codex real-response/artifact acceptance. Staging is Codex-owned. Independent TQ-03 alone needs external CI-maintainer inputs. |

Frontend: **87 files / 1617 tests passed**, 92.43 s, four workers; lint and production build pass. Coverage: statements 87.51%, branches 81.09%, functions 87.64%, lines 90.04%. No production/test code was edited by Codex; the pre-existing newline-only PDF-plan test difference and unrelated planning deletions remain untouched. No subagents were launched.

## Accepted 163

The sweep charges entering/leaving comparisons **before** negative rejection. Independent scratch counters at those comparison sites and rectangle-placement sites agree with the reported actual charge. The 30-point witness uses 8979 / 9270 / 11828 comparisons at plot heights 324 / 382 / 475; all 30 labels fit. The 60-point witness fits all labels at height 1854, maximum 45939 comparisons. The 100-point witness ends with `height_ceiling`, eight attempts and maximum 84735 comparisons. No counter clamp, raised limit or silent truncation was used.

Production screen replay at 1920/1366/390 and resize return retains all 30 labels: desktop 460 px, narrow 1990 px; zero measured label/label or label/marker intersections. Caption/tick clearance, complete legends and native hover remain correct. An independent real Plotly render of the compiler's **1600 × 611 PDF-profile** G11 also has 30 labels, 30 markers and zero label/label, label/marker or caption/tick collisions. It was rasterized at scale 2 and visually reviewed. This is an isolated PDF-profile geometry check, not a fabricated full-dashboard PDF. The current small actual PDF also contains the new G11 path; the dense full-document check remains 164's obligation after 160.

## Remaining 160 correction

### The passing test removes required content

`managedChartConversion.test.ts::denseInput` sets **every section `heading: null`** and gives positions synthetic short titles. Its nine-page success is not the real resource layout. On the retained exact three-/30-entity eleven-family fixture, the actual converter emits G05/G06 at **1058 px**. `planManagedPdfPages` with the real section headings refuses `chart_label_floor / G05`. Removing headings while preserving the same heights makes it pass (ten pages). The public content command also refuses at every tested starting width 700–1600 with **zero render calls**. The UI produces no dense PDF. A page-plan test without resource headings or job admission cannot establish full export feasibility.

### Correct the remaining excess space

The in-bar height correction is real: at width 1368 / height 1058, all **90** `33%` labels have nonzero bounding boxes. Keep it. The remaining wasted bands are also measurable:

- The three short horizontal legend entries draw as **one 36 px row**, but `horizontalLegendBand` forces **vertical** reservation and asks for **94 px**. Its existing 76 px baseline would be sufficient in this wide case. Compute packing from actual usable legend width, names and selected typography; keep conservative wrapping and overflow protection for narrow or long-label cases. Do not hard-code three entries, their values or a 36 px result.
- `horizontalPlotHeight` reserves **64 px** after the top band, while the figure's actual bottom margin is **54 px**. Compose the actual top/bottom bands once around the required row area. Do not carry another implicit bottom band.
- For the ordinary three-row figure, the minimum figure height already provides ample per-row room for the usual **0.2** gap. `rowBand` nevertheless chooses 0.05 from a nominal 24 px floor before considering that real allocated room. Keep the usual gap where the actual row area fits; use the compact gap only when needed. Preserve the restored 350/420/400 vertical minima.

**Architecture decision:** extend the existing pure horizontal-band/row helpers, propagating actual available width to the shared pair-frame and standalone/export callers. Derive wrap/gutter, horizontal legend packing, allocated row space and gap coherently from width, labels and typography. Preserve optional/fixed-caller compatibility; a caller lacking width may retain a conservative fallback. Use the same policy for paired members. Add no new layout engine, renderer, dependency, setting, snapshot revision or analytic API field. Keep page-planner source, real headings, 9 pt floor and all resource limits unchanged.

Feasibility is demonstrated without relaxing those constraints. A diagnostic changes only the excess horizontal bands: top 94 → 76, implicit bottom 64 → 54, giving **1030 px**. The actual headings then fit. At logical width **1280**, the full eleven-family plan has **47846400 decoded pixels**, below 48000000, and a passing twelve-page plan; G11 is 760 px at that width. This is a **counterfactual measurement**, not a production artifact or a prescribed literal. The implementor must derive the real packing/height, prove actual label visibility/effective font sizes, then pass the real public command and page planner. Simply discarding headings or asserting a chosen 1030 px height is not a repair.

The corresponding diagnostic Plotly render at 1280 × 1030 retains **90 visible labels at 17 px with transform scale 1**. Thus the available-space correction does not depend on silently shrinking the font.

### Required regression and scope

Reuse task 160. Its latest YAML authorizes the small pair-frame companion changes and a narrow export test. Build the integration fixture from the actual resource layout (or a genuinely equivalent definition retaining its real headings, caption lengths, chart families and all eleven positions). Run through the public content command, resource admission and actual page planner. Assert each placed image's actual font size is at least 9 pt; do not force every image to a copied `9.1047` value or use a status placeholder to stand in for a difficult family. The new test must fail on this revision. Preserve the current 90 visible integer percentages, full legends/Av rail, real values/rank and paired baselines at both typography profiles. No further 163 implementation is requested.

The implementation remains appropriately scoped and the solver repair has independent evidence. The integration-test claim still overstates what was exercised: the heading-free unit fixture misses the production refusal despite 1617 passing tests. Retain mandatory real command/artifact acceptance; do not infer release readiness from unit counts.

## Evidence and continuation

Current evidence: [review directory](../../tmp/codex-review-c7097885-20261124/).

- [Production replay](../../tmp/codex-review-c7097885-20261124/browser-results.json), [native hover/pair ticks](../../tmp/codex-review-c7097885-20261124/native/results.json), [legend/caption bounds](../../tmp/codex-review-c7097885-20261124/bounds/results.json), [true comparison counts](../../tmp/codex-review-c7097885-20261124/comparison-instrumentation.json).
- [PDF-profile G11 geometry](../../tmp/codex-review-c7097885-20261124/g11-pdf-profile.json), [its raster](../../tmp/codex-review-c7097885-20261124/g11-pdf-profile.png), [visible G05 labels / real legend height](../../tmp/codex-review-c7097885-20261124/g05-real-band-measurement.json).
- [Actual heading/no-heading comparison](../../tmp/codex-review-c7097885-20261124/section-heading-fit.json), [public dense command refusals](../../tmp/codex-review-c7097885-20261124/export-width-probe.json), [counterfactual bound-preserving feasibility](../../tmp/codex-review-c7097885-20261124/horizontal-band-feasibility.json). Stub ports prove command/planning behavior only; they are not PDF production evidence.
- [Counterfactual real font/visibility check](../../tmp/codex-review-c7097885-20261124/band-feasibility-render.json): 90 visible labels, scale 1; no production source was edited for this diagnostic.
- [Eight independent PNG inspections](../../tmp/codex-review-c7097885-20261124/png-inspections.json), [real small PDF](../../tmp/codex-review-c7097885-20261124/3-dashboard.pdf), [nine-check PDF inspection](../../tmp/codex-review-c7097885-20261124/3-dashboard.inspection.json). Request-derived expected snapshots are independent of artifact metadata. All six pages rasterized; G05/G06 and G11 visually reviewed. The small PDF is 654422 B; no dense artifact exists at this revision.

The fixtures are synthetic geometry contracts; they do not qualify fresh source calculations. Earlier data/install/publication acceptance remains intact. The final real-source target/archive is absent from the current workspace; restoring it remains Codex's own action after the reproducible 160 export failure is repaired. No new import, deployment or external user prerequisite is introduced by this review.

Codex consumed the independently ready branches: work-bound checks → 163 acceptance; actual compiler → 165 feasibility refusal; small PDF/eight PNGs and PDF-profile G11 → available 164/artifact checks. Accepting 163 leaves **160 as the only ready coding task**, not an unexecuted Codex gate. After it passes, Codex immediately walks 165 → 164 and the real-response presentation matrix → G-PRESENTATION/G-EXPORT → G-FINAL. No implementation ETA is supported by measurements. The active graph and task owners are synchronized in [the roadmap](theiss-roadmap.md).

[Synchronization and artifact hashes](../../tmp/codex-review-c7097885-20261124/review-evidence.json) verify eight live YAML records, acyclic dependencies, one ready implementor task and the downstream Codex readiness sequence. Accepted 163 is removed from the active graph. The owned preview is stopped, port 18725 has no listener, browser contexts are closed, no Docker resources were created and the linked evidence remains available. [Retirement](../../tmp/codex-review-c7097885-20261124/retirement.json).
