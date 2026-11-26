# Dashboard measurement and width-search review

**Current disposition at `798d7dc9` (2026-11-26):** [Review 69](69-dashboard-weekly-budget-validation.md) accepts 156/DV2-3C. 168 fixes the ordinary weekly capture but still ignores wider numeric/missing total labels; its existing criterion is reopened. MVP is 12/16 (75%). Codex completed production/development replay and artifact inspections; remaining visual/export/final gates wait on this single DeepSeek correction. No source-data reimport.

Codex reviewed **`68142d3b` on 2026-11-25**. **Reopen 160 and 165 for narrow corrections; retain all prior acceptances, including 163.** Both coding actions are ready independently. No release gate closes; MVP remains **12/16 (75%)**. No production/test code changed and no subagent was launched.

## Verified delivery

| Check | Independently observed result |
| --- | --- |
| Frontend regression | **87 files / 1637 tests pass**, four workers, 155.00 s. Lint and production build pass. Coverage: statements 87.58%, branches 81.19%, functions 87.78%, lines 90.13%. |
| Ordinary screen replay | Three and 30 entities at 1920/1366/390/return; eleven cards, unchanged native hover, retained selection labels and palette-only changes without analytical requests. |
| Actual PNG artifacts | Eight downloaded artifacts pass independent framing/CRC/chart-ID/exact-snapshot inspection. |
| Small dashboard PDF | **652226 bytes**, six A3 landscape pages, all **nine** independent checks pass. |
| Dense dashboard PDF | **2945940 bytes**, **twelve A3 landscape pages**, all **nine** independent checks pass. This is now an actual browser download, not a counted stub result. |
| Dense public command | The preserved headed eleven-family capture now plans from 1600 and 1400, with eleven renders and twelve pages. Keep this improvement. |

Both PDFs were rasterized. Codex visually inspected the dense G05 and G11 pages: full percentage/Av text, uniform circular markers and the accepted full-label solver remain present. This does not qualify the failed screen variation or replace the final source-response matrix. Fixtures are explicitly synthetic presentation contracts; their values/order are not calculation/ranking oracles. Earlier installation, sizing, query and publication acceptances remain historical evidence.

## 160 — correct math is receiving the wrong measurement

The six-category case preserved from Review 66 **still fails unchanged**. At 1366×768, G05/G06 plot tops are **86/139 px**, with corresponding row drift up to **44.16 px**. At 1920 they align; narrowing breaks them and widening restores them. [Rendered pair](../../tmp/codex-review-68142d3b-20261125/six-long-segments/pair-3-1366.png).

The current unit test supplies a correct width of 627 directly. Production does not supply that witness:

| DOM measurement at 1366 | Duration | Ad type | Final scatter section |
| --- | ---: | ---: | ---: |
| Slot box | 661 | 661 | 1334 |
| Grid columns | 661 + 661 | 661 + 661 | 1334 |
| Actual figure width | **627** | **627** | 1300 |

`ManagedDashboardLayout` attaches the **same** `slotMeasurement.grid/card` callback refs to every section. Their last nodes belong to the final single-column scatter grid. `usePairedSlotWidth` therefore feeds a whole-grid measurement into every pair. React props independently show `wrapLength:24`, gutter 218 and band 86 for this paired section. The new arithmetic cannot repair the incorrect input. Measuring a card's outer box would also retain its 34 px chrome mismatch.

**Decision:** the existing renderer's accepted V2 **content-host width** is the sole width witness. Relay it through one small optional, typed callback at the renderer/card boundary, keyed by declared chart/section. Keep only presentation width state, deduplicate unchanged measurements, and derive each paired section from its own members' actual content widths. The shared gutter/wrap must fit the narrowest measured member; each legend uses its own actual available width. Preserve existing headless/fixed/default callers. Remove the competing all-section shared-ref measurement; do not copy card padding or add queries, DOM selectors, source-name dispatch or a new layout engine. A focused callback is justified by this existing component boundary and removes duplicated measurement policy.

After correcting the witness, verify **renderer-coerced** top margins/tick centres. The previous brief's above-plot anchor/auto-margin allowance still applies; matching input margin constants alone is insufficient.

Two related geometry criteria also remain unmet:

- **False ceiling refusal:** 80 short commercial categories at width 1600, with normalized typed shares, reserve a packed band of **530 px**, below the unchanged **1200 px** ceiling. The figure nevertheless reports `legend_overflow_limit`, required 1538, because `withLegendLimit` still sums all 80 entries through `legendGeometry`. Changing its orientation token to horizontal did not make its estimate width-aware. Keep the unrounded/raw packed requirement beside the clamped reservation and use that **same** result for the overflow decision. Preserve the exported numeric helper for compatibility. Test both a packed pass and a genuine over-ceiling refusal.
- **Rail policy drift:** a member declaring the rail flag but carrying no rail annotations gets a 20 px right band in the paired figure; `ownPaperWidth` still chooses the rail floor from the flag alone. At slot 655, the same no-rail content gets frame band **86 without the flag / 132 with it**. Use the existing `drawsDurationRail` predicate for the paired reservation, text handoff and figure together. Keep established frame-free export behavior compatible.

All corrections stay in **160**. Required companion ownership: existing pair/view/layout code plus the narrow renderer/card callback and their tests. 165 owns the pure export planner/model regression files. Preserve current heading fit, visible percentages, Av rail, baseline minima, ordinary gaps and analytical/resource contracts.

## 165 — refine the failure bracket before the first pass

The delivered current-document repair works and the upward refinement after a passing width is useful. The pre-pass branch still only descends to a resource estimate; it never refines the interval when that step crosses into a readability failure.

The production pure planner reproduces this with ten ordinary charts and an explicit width-dependent height/floor witness:

| Width region | Height per chart | Readable floor |
| --- | ---: | --- |
| ≥1400 | 1000 | Pass |
| 1200–1399 | 1100 | Pass |
| 1100–1199 | 1040 | Pass |
| <1100 | 1200 | Fail |

Starting at 1600, it tries **1600 → 1200 → 1090 → 1000 → 999 → 998 → 997 → 996**, then refuses. Starting the **same planner** at **1150** passes immediately at **47840000 decoded pixels**, under the unchanged 48000000 cap. All per-chart dimensions fit. No renderer or artifact is involved in this boundary proof.

**Decision:** retain the delivered feedback descent and measured-pass backtracking. When a descending resource estimate crosses from a wider resource failure into a narrower readability/height failure, refine that **observed interval** deterministically before further descent, even if no passing width exists yet. Reuse the current attempt map/constraints; eight unique actual attempts including the initial compile, original starting-width ceiling and typed exhaustion remain unchanged. For this counterexample, the first interval midpoint between 1090 and 1200 is **1145**, which is feasible. Test the relation; do not hard-code that fixture width into production.

This is a bounded search heuristic, not a promise to discover every possible disconnected feasible island or the global optimum. Accept only an actually compiled passing plan. Keep the current headed eleven-family regression and upward-backtracking tests; add the missed pre-pass transition. No new optimizer/dependency, encoder/port rewrite, limit increase, font-floor change or snapshot/API revision.

## Remaining actions and implementation quality

Both existing tasks **160 and 165 are ready for DeepSeek**, independently, with separated file ownership. **165 final Codex acceptance still follows 160**. Task 164 remains verification-only: retain the successful two-PDF/eight-PNG checks, then consume the repaired dense matrix and restore/consume real API responses for final presentation/export acceptance. Codex immediately walks G-PRESENTATION/G-EXPORT → G-FINAL afterward. No new task ID is justified. TQ-03 independently needs runner/PR inputs from its CI maintainer.

The latest implementation is useful and improves real production behavior. The principal quality gap remains **integration coverage**: passing helper tests injected the measurement production never supplied; the overflow test still used a different estimator; width tests covered the recorded document but not the authorized pre-pass discontinuity. Keep the implementor for scoped coding with independent acceptance. Preserve truthful evidence: a passing PDF parser is artifact integrity, not universal design acceptance. Current Git work preserved the previously dirty test and other participants' plans; the prior workspace-reset failure was not repeated.

## Evidence

- [Ordinary browser replay](../../tmp/codex-review-68142d3b-20261125/browser-results.json), [dedicated native-hover check](../../tmp/codex-review-68142d3b-20261125/native/results.json), [six-category resize case](../../tmp/codex-review-68142d3b-20261125/six-long-segments/browser-results.json), [actual props/content-slot witness](../../tmp/codex-review-68142d3b-20261125/six-long-segments/fiber-results.json). The dedicated native-hover check is the witness; the ordinary replay's post-selection hover capture is empty.
- [Pure boundary probes](../../tmp/codex-review-68142d3b-20261125/boundary-probes.json), [reproducible probe source](../../tmp/codex-review-68142d3b-20261125/boundaries-body.mjs), [current public width plans](../../tmp/codex-review-68142d3b-20261125/export-width-probe.json).
- [Independent artifact checks](../../tmp/codex-review-68142d3b-20261125/artifact-inspections.json), [small PDF inspection](../../tmp/codex-review-68142d3b-20261125/3-dashboard.inspection.json), [dense PDF inspection](../../tmp/codex-review-68142d3b-20261125/30-dashboard.inspection.json), [dense G05 raster](../../tmp/codex-review-68142d3b-20261125/dense-page-06.png), [dense G11 raster](../../tmp/codex-review-68142d3b-20261125/dense-page-12.png).

No backend/import/deployment gate was rerun for these independently reproduced frontend failures. No own pending staging action is an external blocker. The previous real-response target still needs Codex reconstruction after the failed presentation criteria. A scratch inspector runner initially shadowed Python's `inspect` module; it was renamed and the complete inspector run passed. This was an operator setup issue, not a product finding. No measured implementation ETA is available.
