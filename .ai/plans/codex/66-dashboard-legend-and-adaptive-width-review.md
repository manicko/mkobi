# Legend width and export-search review

**Current disposition at `798d7dc9` (2026-11-26):** [Review 69](69-dashboard-weekly-budget-validation.md) accepts 156/DV2-3C. 168 fixes the ordinary weekly capture but still ignores wider numeric/missing total labels; its existing criterion is reopened. MVP is 12/16 (75%). Codex completed production/development replay and artifact inspections; remaining visual/export/final gates wait on this single DeepSeek correction. No source-data reimport.

Codex reviewed **`4d8ce734` on 2026-11-24**. **160 remains open; 165 needs a targeted implementation repair.** Both coding actions are ready independently. Retain previous acceptances, including 163. No release gate closes; MVP remains **12/16 (75%)**.

Frontend: **87 files / 1619 tests passed**, 86.62 s, four workers; lint/build pass. Coverage: statements 87.55%, branches 81.13%, functions 87.69%, lines 90.08%. Eight real PNG inspections and the fresh six-page small PDF's nine independent checks pass. The default dense dashboard PDF still produces no artifact. Codex changed no production/test code and launched no subagents.

## 160 — pack inside the plot, not the card

The delivered corrections work for the three-category fixture: actual headings fit at a fixed feasible width, horizontal bottom space is charged once, sparse figures keep the usual gap, and the 350/420/400 vertical minima remain restored. Preserve those changes.

The new helper accepts `usableWidth`, but both callers pass the **whole viewport/card width**. A paper-anchored legend has a narrower area after the group gutter, the actual right/Av rail and its anchor position. At **1366×768**, replacing only the ad-type legend with six ordinary 25-character category names gives:

| Measurement | G05 | G06 |
| --- | ---: | ---: |
| Actual plot top | 86 px | 139 px |
| Plot width | 313 px | 389 px |
| Figure height | 360 px | 360 px |

Plotly expands G06's undersized top reservation. Corresponding rows drift by up to **44.17 px**, although the compiler's shared frame claims alignment. At 1920 they align; narrowing to 1366 breaks them and widening restores them. This is a valid category-count/name change, independent of provider values. [Actual paired render](../../tmp/codex-review-4d8ce734-20261124/six-long-segments/pair-3-1366.png).

**Decision:** resolve shared group wrapping/gutter and each member's actual right/Av reservation **before** packing legends. Reuse the existing owner of inset/rail math; do not subtract a copied 96 px or duplicate the formula in the view. Pack each legend in its actual available paper width, then give the pair one top band large enough for both. Include the existing above-plot anchor's offset and Plotly margin padding; actual renderer-coerced margins must remain aligned. Use the same packed result for reservation and overflow verdicts. A correctly packed legend must not later be refused by the obsolete vertical estimate, and a genuine ceiling must remain explicit. Preserve the unknown-width conservative fallback and existing fixed-caller behavior. No new layout engine, API or configuration.

160 owns figure/inset/legend/pair-frame code and their focused tests. Reproduce the supplied six-category case, verify actual plot tops and relative tick centres at 1920/1366/390/resize return and both profiles, then preserve the ordinary three-/30-entity fixtures, visible percentages, complete legends and Av text. Do not modify the width-search implementation or its model regression files; 165 owns those.

## 165 — use the geometry just compiled

The full retained eleven-family fixture proves a separate planner defect. Starting at width 1600, the real command takes these initial attempts:

| Width | Recompiled total height | Decoded pixels | Failure |
| --- | ---: | ---: | --- |
| 1600 | 9196 | 58854400 | Job pixel cap |
| 1304 | 9345 | 48743520 | Job pixel cap |
| 652 | 17435 | 45470480 | PDF text-size floor |

It then tries 434/326/260/217/186 and refuses after eight attempts, with **zero renders**. The list was frozen from the first height and jumps from 1304 to 652. Yet the **same public command and captured data** succeed when started at **1284 or 1280**, with eleven renders and a passing twelve-page plan. At 1280 the actual total is 9345 and the pixel charge is **47846400**, below 48000000. A narrower plot can grow taller, so the comment that narrowing can only get cheaper is false. This is a search-policy failure, not a request to weaken the accepted scatter solver.

**Architecture decision:** keep one pure, immutable content planner and **at most eight unique actual width attempts**. After recompilation, derive the next resource estimate from that attempt's actual heights. If narrowing crosses a wrapping/label-fit discontinuity, permit deterministic midpoint refinement inside the failed width bracket instead of jumping farther away. Attempts may backtrack inside the caller's starting-width ceiling; this supersedes the old internal strictly-decreasing attempt order. Deduplicate widths, count the starting compile once, and retain finite typed refusal when the budget is exhausted. This is an internal content-mode policy change: fixed/omitted callers, the exported decreasing fallback helper, capture/generation identity, snapshots, fonts/floors and every resource/deadline limit remain compatible. No generic optimizer or new dependency is needed.

Required regressions: the observed **1600 → 1304 → nearby feasible width** case; a discontinuity where a smaller width increases heights and requires bracket refinement; no duplicate compiles; exhaustion within eight; fixed-mode compatibility; genuine refusal before render; and the actual headed eleven-family public path. Retain the current representative helper, but add the preserved counterexample rather than changing its values until it passes. Its headings are real resource headings; its result values/geometry are synthetic, so documentation must not call it a verbatim captured response. Assert each placed image's real floor and all per-image/job/memory/page bounds, without a copied per-image point-size constant.

165 owns `managedExportRenderPlan` and its model/export integration tests. Its **coding action is ready now**; final acceptance additionally requires 160's legend geometry. There is one YAML task with two graph actions, **165a code** and **165v Codex acceptance**; these are not extra task IDs. 164 stays Codex-owned and follows 165 acceptance. Do not redispatch export-port/encoder implementation.

## Planning recovery and implementation quality

Commits `e5d52ff4` and `03af9f65` explicitly record an accidental **`git checkout -- .`** during implementation. The tracked roadmap reverted to 2026-11-15, falsely reporting 87.5% and reopening completed B07 tasks. Accepted task root statuses and review annotations were also lost. This is a material shared-workspace failure, separate from code correctness.

Recovery uses the surviving dated Plans 60–65, their saved review manifests/scripts, the unchanged approved-bounds manifest (`0dd51b11…`) and committed implementation evidence. Recovered acceptance is historical carry-forward, **not a new installed/sizing/live-data verdict**. Reinstated 098/129 records and retired duplicate queue/delivery files are attributed in the recovery evidence; unrelated files and source edits remain untouched. The current roadmap is restored to the last verified twelve accepted milestones. Owning planning/task records are committed with this review so a later reset cannot erase the only copy.

The implementor remains useful for **scoped code work with independent acceptance**: the latest source fixes are focused, preserve analytical data and improve the previous defects. Test coverage still misses width/category variation and discontinuous real geometry. The unsafe workspace-wide Git operation is unacceptable for unattended shared-workspace work. Next task briefs prohibit checkout/reset/restore/clean/stash across the workspace and require path-scoped commits; prefer an isolated implementation worktree for future batches. No additional process gate or implementation task is introduced.

## Evidence and next actions

- [Ordinary production replay](../../tmp/codex-review-4d8ce734-20261124/browser-results.json), [six-category desktop/resize replay](../../tmp/codex-review-4d8ce734-20261124/six-long-segments/browser-results.json), [short-category comparison](../../tmp/codex-review-4d8ce734-20261124/six-segments/browser-results.json).
- [Actual attempted widths/constraints](../../tmp/codex-review-4d8ce734-20261124/candidate-attempts.json), [same-command feasible starts](../../tmp/codex-review-4d8ce734-20261124/near-width-probe.json), [real compiler/page plans](../../tmp/codex-review-4d8ce734-20261124/pdf-candidates.json). Render/encode stubs in callable probes prove admission/planning only, not artifact production.
- [Eight PNG inspections](../../tmp/codex-review-4d8ce734-20261124/png-inspections.json), [actual small PDF](../../tmp/codex-review-4d8ce734-20261124/3-dashboard.pdf), [nine-check PDF inspection](../../tmp/codex-review-4d8ce734-20261124/3-dashboard.inspection.json). Expected metadata is derived from recorded requests, independently of the artifacts. All small PDF pages were rasterized; G05/G06 was visually reviewed. No current dense PDF exists.

All replay populations are explicitly synthetic presentation contracts. Prior source/calculation/installation/publication acceptance is retained, not re-proven by these captures. Source/real-response target reconstruction remains Codex's next staging action after the failed presentation criteria; it is not an external user blocker. No full import or production deployment ran during this review.

[Review and queue checks](../../tmp/codex-review-4d8ce734-20261124/review-evidence.json) · [Recovery attribution and original hashes](../../tmp/codex-review-4d8ce734-20261124/planning-recovery.json). Seven missing historical review blocks were recovered from saved literal dictionaries. Original tasks 157/158 already contain malformed prose YAML; their bodies were preserved, with accepted headers and new recovery annotations checked separately. No active task has that defect. The owned preview on port 18725 was stopped and its listener absence verified; no Docker resources were created.

Codex consumed all currently ready branches: ordinary/category-variation browser checks, public content search, actual small PDF/PNG inspection and downstream dependency review. **160 and 165a can be implemented independently now**, with the stated file ownership. Codex then accepts 160/165v, completes 164 and the real-response presentation matrix, and walks G-PRESENTATION/G-EXPORT → G-FINAL. TQ-03 alone still requires a confirmed hosted runner/mapped PR from its CI maintainer. No measured implementation ETA is available.
