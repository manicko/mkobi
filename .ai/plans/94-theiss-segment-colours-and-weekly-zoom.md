# 94 – Theiss segment colour identity and zoom-adaptive weekly labels

This batch plan serves the existing [TRR-02 Theiss dashboard follow-ups](../../docs/roadmap/r-04-theiss-row-reduction.md#trr-02) milestone and supplements [Plan 92](92-theiss-dashboard-followups-acceptance.md) and [Plan 93](93-theiss-dashboard-rework-and-ingestion-observability.md). It converts the two recorded research verdicts — [346](../research/346-dashboard-series-color-collisions.md) (`go-with-changes`) and [355](../research/355-plotly-weekly-zoom-labels.md) (`go`) — into the execution order for tasks 347 and 356. The [development process](../../docs/00-overview/development-process.md#plan-authoring) owns dispatch, the task and milestone lifecycle, gates and retention; this plan links it rather than restating it.

## Execution order

1. **347 — segment series distinctness.** Ordered internally: shared catalogue-core extraction → new segment assignment (pins first, then one unlisted walk) → one figure call site → figure-object tests → `P15` and the architecture section. It runs alone on `managedChartPalette.ts` and `managedChartV2Figure.ts`; 356 may not open either file until 347's gate set is green.
2. **356 — zoom-adaptive weekly labels.** Ordered internally: typed window carrier → pure `weeklyLabelBudget` window → `onRelayout` seam → weekly-only state owner and loop guards → pure/wiring tests → documentation correction. It starts only after 347, because both change the same two chart modules and the second writer rebases on the first output rather than racing it.
3. **Verification lanes.** 314 (colour identity, owner Codex) and 316 (weekly axis, owner Codex) run after the implementation each `verifies`. They are separate lanes from the implementing owner and from each other, even when they share a fixture or an environment.
4. **Batch close.** Each gate below is green, or explicitly blocked with a named owner and missing input, per the [gates section](../../docs/00-overview/development-process.md#gates). Nothing in this plan performs a milestone transition.

## Dependencies

| Prerequisite | What this plan requires from it | What mis-dispatch produces |
| --- | --- | --- |
| 346 (research) | `go-with-changes`, recorded in [346](../research/346-dashboard-series-color-collisions.md) and closed by commit `20af4a10`; its §6.1 boundary and §6.2 criteria are written into 347 | 347 fixing the canonical `prime_status` pair, which is already distinct on the current revision, while the hash-fallback collision ships |
| 355 (research) | `go`, recorded in [355](../research/355-plotly-weekly-zoom-labels.md) and closed by commit `845e7a6b`; §7.1 approach, §7.2 files and §7.3 prohibitions are written into 356 | 356 relitigating axis type or a vendor change, both measured and rejected |
| 302 | entity walk, `resolvedEntitySeriesStyle`, `overflowSeriesStyle` and register row `P14` in `managedChartPalette.ts` | the shared catalogue core 347 extracts does not exist and the entity walk would be rewritten instead of reused |
| 310 | weekly label budget, `-90°` ticks and the pinned `[-0.5, N-0.5]` range in `managedChartV2Figure.ts`, plus the surface pins 356 must keep bit-identical | the no-window identity 356 must preserve would be unprotected, and 356 would edit symbols it does not list as a prerequisite |
| 313 | geometry constants and the realised-pitch inequality the model reuses | a second, competing density model would be invented |
| 347 → 356 | 347 settled in both shared modules | two writers on `managedChartV2Figure.ts` / `managedChartPalette.ts` |
| 347 → 314; 310, 355, 356 → 316 | verifies recorded in the task files | a verification lane judging an unfinished or moved revision |
| 314, 316 | their own runtime/browser-evidence lane (live project, published fixture, pinned revisions) | a rendered or exported claim accepted from unit tests alone |

**Prerequisite metadata note.** 346 and 355 are the byte-identical moved prerequisites: their closure commits `20af4a10` and `845e7a6b` and this plan are the dispatch authority, and their done files are not edited.

## Choices already fixed by the two verdicts

These are settled; the implementation may not reopen them.

1. **One owner, one mechanism.** All colour assignment for managed V2 charts stays in `managedChartPalette.ts`. Entities keep the walk approved as `P14`, unchanged. Segments adopt the same walk shape, because a builder that still selects colours per series independently is the only surviving defect.
2. **Two chart identities, not one.** G07 is `distribution-mix` / `distribution` and G08 is `prime-mix` / `prime_status`; both are in scope. The canonical `Unknown` / `Вне прайм-тайма` pair is already distinct and is a regression pin, not a bug to fix.
3. **Catalogue pins are reserved first and are absolute.** Every rendered segment whose label is in the field's slot map keeps `colors[slotIndex]` in all five palettes; no unlisted label may take a pinned colour and no unlisted label ever displaces a canonical one. Only then are unlisted labels assigned, in one walk order, avoiding every pinned colour and every colour held by an earlier unlisted label. The catalogue step is shared with the entity walk as `resolveCatalogueStyle(colors, preferredSlot, variant, blocked)`, which returns the first unblocked catalogue slot from the preferred one (or nothing); only the overflow differs between the two callers. The walk list has exactly one definition: the declared `segment_order` filtered to segments that have rows, otherwise the sorted rendered keys. `profileStack` still skips absent segments but keeps `legendRank` over the declared list. Consequence: `Unknown` on `distribution` hashes onto `Сетевой`'s pinned slot, so `Unknown` is the label that moves and `Сетевой` keeps its fill — which satisfies the distinctness rule and the semantic pin at the same time.
4. **Scope is the managed V2 chart kinds with colour-coded series.** Entity stacks G01/G02/G04 keep the `P14` walk; segment stacks G05–G10 adopt the segment rule. Comparable bars G03 are unchanged and stay pinned to their year slots; because `yearSeriesStyle` slots on `year % 3`, three consecutive years stay distinct and any two years congruent modulo 3 (for example 2023 and 2026) share a slot whenever both render — a four-year comparison is the recorded residual. The legacy `buildGroupColorMap` path, the unmanaged `ChartRenderer` colorway and G11 (single colour, legend hidden) are out of scope and unchanged.
5. **Overflow is a derived solid with a perceptual guarantee, never a new visual channel.** While any free catalogue slot exists, the segment takes that catalogue colour; catalogue colours are only required to differ exactly, because the approved palette already contains same-family pairs below ΔE 10. Derivation starts ONLY on catalogue exhaustion, and then candidate derived colours are stepped: a golden-angle `hsl(H 65% 50%)` walk keyed by `${field}:${segment}`, stepping until the candidate clears every colour used in the same chart — pins, catalogue slots and any earlier derived colour — by ΔE76 ≥ 10, measured by a module-private sRGB/HSL→Lab helper inside `managedChartPalette.ts`. The walk is bounded (360 attempts, mirroring `overflowSeriesStyle`) and returns its last candidate if no attempt clears the guard, which is unreachable for a finite used-colour set. The entity `overflowSeriesStyle` and `P14` keep their exact-string blocking and are unchanged; only the segment caller uses the perceptual step. No pattern, opacity, reorder, new marker key or hidden series. `culori` is never imported, and the helper changes neither `segmentSeriesStyle` nor `assignEntitySeriesStyles` outputs.
6. **Legend gets no second source.** `trace.marker.color` is the only colour carrier on every bar trace; `Object.keys(marker) === ['color']` stays true; segment legend fills are one-to-one with plotted fills.
7. **The register row is fixed here, not invented at implementation time.** `P15` — one deterministic, all-distinct, slot-pinned, overflow-derived assignment for the rendered series of one managed V2 chart. Rejected alternatives: palette extension, identity-only stable hash, a server `color_slot`, and pattern/opacity differentiation. Consequence: segment-derived colours are palette-independent but carry the ΔE76 ≥ 10 guarantee above, while `P14`'s entity overflow keeps exact-inequality blocking; legend toggles can re-adjacent two previously non-touching series; three consecutive comparable years stay distinct and any two years congruent modulo 3 share a slot whenever both render, so a four-year comparison is the recorded residual. Status `active`; Evidence `plan 94; research 346 §4-§6; maintainer ratification recorded at TRR-02 acceptance`. The `docs/07-frontend/architecture.md` styling section is a new section.
8. **Zoom adaptation is an application-side recompute on public APIs.** Keep `type: 'category'`, keep ISO-key `tickvals` and `DD/MM/YYYY` `ticktext`, keep the pinned range; recompute the subset from the visible window and feed it through the figure input. No date axis, no `ticklabelindex`, no vendor fork or patch, no dependency change.
9. **The visible window is a rendering input only.** It is carried on the figure input like `viewport`, and the export seam constructs its own input with no window, so exports keep their exact full-range subset by construction.
10. **No `uirevision` as a second authority.** The application owns the range once the window is part of the figure input; `uirevision` would compete with it and was measured to preserve the zoom while leaving the ticks stale.
11. **The zoom seam is weekly-only.** The window is carried and consumed only for the weekly category axis (the ISO-week chart and its prior-year line). `ManagedChartRenderer` serves every managed chart and `PlotlyComponent` rebuilds its layout on each render, so an unconditionally wired relayout would recompile — and re-autorange — a zoomed non-weekly chart. A relayout on any other managed chart must leave its figure and the wrapper's props unchanged.

## Limits and constraints

- **Single writer per shared module.** `managedChartPalette.ts` and `managedChartV2Figure.ts` are written by 347, then by 356. No parallel edits, including doc-adjacent cleanup.
- **Do not touch the catalogue.** `theissV2PaletteSlots.json` keeps its five keys and lists; no palette hex changes in `managedChartPalette.ts`; no invented category identifiers. A new label in the slot map is a design decision, not an implementation convenience.
- **`segmentSeriesStyle` and `assignEntitySeriesStyles` keep their contracts and outputs.** The single pinned segment colour (`channel` slot 0) and every entity pin stay green without edits. New behaviour arrives only through the new assignment function and its one call site, and pins-first is expressed inside that function rather than by changing a pin.
- **Do not use the dormant channels.** `SeriesStyle.pattern` and `.symbol` are computed and never applied on the bar path; neither task introduces them.
- **Plotly's figure layout is mutable.** Once rendered, `presentation.figure.layout` can carry the user's zoom; it is never compared against and never used to derive a "full-range" baseline. Recompiling a figure with a fixed full range resets a user zoom unless the app feeds the window back into the input.
- **Initial geometry is a pinned contract.** With no window, the weekly label model stays bit-identical to the rows the suite asserts: 65 at 1838 px, 44 at 1366, 33 in the 1600 px PDF, 26 in the 1151 px pair slot, 7 on the 390 px phone card and 1 in the 94 px PDF phone case, with the pinned range, near-vertical angle and totals budget unchanged. The 960 px PNG width has no existing assertion, so its pre-change count is recorded first: if it is 26, the row pins it; if it is not, the documented count and the 960 criterion are corrected together rather than forcing a test to 26.
- **Export input carries no window and no new field.** PNG/PDF consume the compiled figure and never see a window: the PNG compiles the same figure input at its export viewport, and colour is a pure function of that input, so its parity is structural; only the PDF's truncated population is proven by test, and only for a fixture whose order is declared rather than row-derived.
- **Truncation residual is stated, not hidden.** A segment rule that walks a row-derived order can move a later unlisted label's fill when a middle label vanishes under PDF truncation (research 346 R2). A `channel` fixture carrying `segment_order` keeps every channel fill; the row-derived case is the recorded residual.
- **Read-only surfaces.** The V1 builder (`managedChartConversion.ts`), the unmanaged converter (`chartConversion.ts`) and `ChartRenderer.tsx` are not edited; the requirements design file is at most an optional maintainer correction.
- **Environment is split by lane.** 347 and 356 are frontend-only: the dependency stamp is satisfied, the fast vitest lane plus `npm run build` is the whole gate set, and no package, lockfile or shared-stack slot is involved. 314 and 316 are rendered/export lanes and need a runtime environment — live project, published fixture and pinned revisions — which this plan does not supply for them.
- **No new research lane.** Both research reports answer the open design questions; a further research task would signal that a verdict is being reopened.

## Acceptance criteria per task

The task files own the wording; this section fixes the outcome each one must reach.

**347 — distinct segment series**

1. G07 (`distribution-mix`) with three rendered categories (`Орбитальный`, `Сетевой`, `Unknown`) is pairwise distinct in all five palettes, and `Unknown` — which hashes onto `Сетевой`'s pinned slot — is the label that moves, not `Сетевой`.
2. G08 (`prime-mix`) keeps its canonical pins, and an unlisted non-prime label takes a free or derived colour instead of `palette.others` or a canonical year fill.
3. Scope is exact: entity stacks G01/G02/G04 keep `P14`; segment stacks G05–G10 adopt the rule; comparable bars G03 stay untouched and pinned, with the modulo-3 residual recorded (2023 and 2026 share a slot whenever both render; a four-year comparison forces a duplicate); legacy, unmanaged and G11 are unchanged.
4. The mechanism is fixed: pins reserved first and absolute, one walk-list definition, unlisted labels resolving through the shared catalogue core and then the perceptual overflow, with no derived colour below the ΔE76 ≥ 10 guard against any colour in that chart.
5. Legend parity holds: `marker.color` only, `Object.keys(marker) === ['color']`, segment legend fills one-to-one with plotted fills.
6. Semantic pins hold: every slot-map label keeps `colors[index]` in all five palettes; `kind:'others'` keeps `palette.others`; literal `OTHERS` never does; comparable years keep their slots.
7. The rule holds for a field with no slot list (`ad_type`), for a value outside the six-slot list (`duration_seconds`, keys `'0' / '5' / '7'`) and under sparse presence; overflow is deterministic, and every derived colour clears ΔE76 ≥ 10 against pins, catalogue slots and earlier derived colours, so a chart with two unlisted labels proves derived-vs-derived as well.
8. Stability and parity: pure assignment, unchanged trace identity/order/`legendrank`/values/`customdata`; screen and PDF typography agree; the truncated PDF population (`groups.slice(0, N)` kept in canonical order) keeps every surviving fill for a `channel` fixture carrying `segment_order`, with the row-derived case recorded as R2. The PNG compiles the same figure input at its export viewport and colour is a pure function of that input, so its parity is structural.
9. `P15` is drafted with exactly the statement, rejected alternatives and consequence fixed in the choices above, status `active`, and evidence `plan 94; research 346 §4-§6; maintainer ratification recorded at TRR-02 acceptance`, so the task is not blocked on an absent maintainer. The new architecture section documents owner module, slot semantics, pins-first rule, overflow and its ΔE guarantee, surfaces, the hidden-series limitation and the truncation residual.
10. The minimal boundary holds: `resolveCatalogueStyle(colors, preferredSlot, variant, blocked)` is extracted and called by both `resolvedEntitySeriesStyle` (with `palette.brand`) and `assignSegmentSeriesStyles` (with `segmentColors(palette, field)`); `profileStack` is the only new call site; `segmentSeriesStyle` and `assignEntitySeriesStyles` keep their outputs; no palette hex or slot-map edit.
11. The hidden-series limitation is recorded as accepted, not as coverage.

**356 — zoom-adaptive weekly labels**

1. Zooming re-derives labels so the realised drawn pitch satisfies the label footprint plus clearance for every visible week at 1838 and 390 screen typography and 1600 PDF typography.
2. Fractional boundaries label the correct first and last visible week; a window partly outside the data clamps without an empty tick set.
3. Every accepted payload shape is handled: `xaxis.range[0]/[1]`, the `xaxis.range` array delivered by the reset arm, and `xaxis.autorange: true` translated back to the pinned range; an event with no x range leaves the window unchanged; an identical range is not re-applied; no update loop.
4. A card resize recompiles at the new width **with** the zoomed window.
5. With no window, the model is bit-identical to the surface rows the suite asserts; the 960 px PNG width is pinned at its recorded pre-change count, and if that count is not the documented 26, the document and this criterion are corrected together.
6. ISO Monday and week-53 alignment, `categoryarray`/`tickvals` identity, bar and prior-point `x`, annotation ordinals, hover `customdata` and every trace/group identity are unchanged.
7. Full-range export labels are bit-identical; the export input carries no window.
8. Public APIs only: no fork, patch, dependency change, date-axis conversion, `ticklabelindex`, rangeslider or unused wrapper prop.
9. `uirevision` is not a second viewport authority.
10. Mutable layout and the recompile-resets-zoom behaviour are recorded.
11. The window is weekly-only: a relayout on a non-weekly managed chart leaves its figure and the wrapper's props unchanged.
12. The architecture paragraph states the visible-window policy, the unchanged full-range counts, and the partially-visible-week rule (a week is labelled only when its band centre is inside the viewport).

## Gates

A gate is defined and owned here; readiness, dispatch and reporting follow the [gates section](../../docs/00-overview/development-process.md#gates).

| Gate | Check it runs | Owner | Evidence it must produce | Ready when |
| --- | --- | --- | --- | --- |
| G1 — colour figure suite | `.\Makefile.ps1 fe-test-fast managedChartConversion.test.ts ManagedChartRenderer.test.tsx ChartRenderer.test.tsx` | Implementor (DeepSeek); reviewed by Codex | green run at the delivery revision with the new `describe` names quoted | 347 implementation complete |
| G2 — colour typography and truncation | `.\Makefile.ps1 fe-test-fast managedDashboardPdfTypography.test.ts` | same as G1 | screen vs PDF marker-colour equality and the `channel` + `segment_order` truncated-population equality | G1 green |
| G3 — frontend build | `npm --prefix frontend run build` | same as G1 | `tsc -b` clean, no new chunk advisory | after 347 and again after 356 |
| G4 — weekly model suite | `.\Makefile.ps1 fe-test-fast managedWeeklyDisplayLabels.test.ts` | Implementor (DeepSeek); reviewed by Codex | window cases at the named surfaces with fractional endpoints, clamp and identity at `capacity ≥ N`; separately, the no-window pin rows including the 960 PNG row at its recorded pre-change count | 356 model complete |
| G5 — wrapper and wiring suite | `.\Makefile.ps1 fe-test-fast PlotlyChart.test.tsx ManagedChartRenderer.test.tsx` | same as G4 | forwarding, the three payload shapes, the no-x-range guard, identical-range no-re-apply, resize-with-window and the non-weekly unchanged case | G4 green |
| G6 — ruling and documentation | Review of the two doc diffs against fixed `P15` text | Codex (review); Maintainer (ratifies `P15` at TRR-02 acceptance); docs-specialist (path report at CP-5) | new architecture section including §8.7, corrected weekly paragraph, `P15` committed by 347 as `active` with its provisional evidence, and the maintainer's ratification recorded at TRR-02 acceptance | 347 and 356 implementation complete |
| G7 — colour verification | Task 314 in its runtime lane | Codex | pinned rendered/export evidence for the corrected G07/G08 identities, palettes, sparse periods, legacy-path observation and the real-publication string inventory | 347 implementation complete |
| G8 — weekly verification | Task 316 in its runtime lane | Codex | rendered before/zoom/pan/reset evidence and the exported-axis comparison at the pinned revision | 356 implementation complete |

G1–G6 are sequential inside their own lane. G7 and G8 are separate lanes from each other, from the implementing owner and from this plan's frontend-only environment.

## Required agents and why

| Agent | Assignment | Why this agent, and why not another |
| --- | --- | --- |
| Implementor — DeepSeek V4.1 Flash | tasks 347 and 356 in sequence | Both tasks pin this executor and both edit the same two modules; splitting them across agents would create a second writer on `managedChartV2Figure.ts` and `managedChartPalette.ts` |
| Validator — Codex | G1–G8, including independent reruns | The lane that writes behaviour cannot judge it; 314 and 316 are already owned by Codex and their scenarios are pinned |
| Docs specialist | path report at CP-5 ("paths affected / none needed"), then confirmation of the Implementor-authored diff | The contract assigns the documentation *report* to this role; the Implementor authors the doc diff inside its own task, because a separate doc task would have no independent evidence and would restate the same ruling twice |
| Maintainer | ratifies `P15` and decides the optional `MKOBI_REQUIREMENTS_V2.md` qualifier | A colour rule that constrains future work is a product ruling; only the maintainer can accept it |
| Researcher | none | 346 and 355 answer the only open design questions; a new lane would reopen a verdict |

## Semantic code-unit sequencing

Order is fixed; within each task the earlier row must land before the later one is reviewed.

| # | Task | File | Symbol | Change |
| --- | --- | --- | --- | --- |
| 1 | 347 | `frontend/src/features/dashboards/ui/charts/managedChartPalette.ts` | `resolvedEntitySeriesStyle` | extract the shared catalogue core as `resolveCatalogueStyle(colors, preferredSlot, variant, blocked)` — the first unblocked catalogue slot from `preferredSlot`, or nothing; `resolvedEntitySeriesStyle` passes `palette.brand`, delegates, keeps its output and keeps `overflowSeriesStyle` as its own fallback |
| 2 | 347 | same | `assignSegmentSeriesStyles` (new export) | reserve every rendered slot-map label's `colors[slotIndex]` first; walk the unlisted labels in the single defined order through `resolveCatalogueStyle(segmentColors(palette, field), …)`, taking any free catalogue slot; only on catalogue exhaustion does the module-private `segmentOverflowSeriesStyle` step a keyed golden-angle `hsl()` (360 attempts) until the module-private `perceptualDistance76` helper reports ΔE76 ≥ 10 against every colour used in the chart |
| 3 | 347 | `frontend/src/features/dashboards/ui/charts/managedChartV2Figure.ts` | `profileStack` | compute the map once for the declared `segment_order` filtered to rows-present segments (else the sorted rendered keys), use `styles.get(segment) ?? segmentSeriesStyle(...)`, keep `legendRank` over the declared list; `marketStack`, `comparableBars` and `profileScatterFigure` untouched |
| 4 | 347 | `frontend/src/features/dashboards/ui/charts/managedChartConversion.test.ts` | new segment-fill `describe` beside the existing entity/v2 fill suites | the eleven behaviour cases named by research 346 §6.3, asserting the production distance helper or a mirror, never `culori` |
| 5 | 347 | `frontend/src/features/dashboards/ui/managed/managedDashboardPdfTypography.test.ts` | screen/PDF parity assertion | extend to segment marker colours and add the truncated `channel` + `segment_order` population case |
| 6 | 347 | `docs/07-frontend/architecture.md` | new section (no styling section exists today) | owner module, slot semantics, pins-first rule, overflow, surfaces, hidden-series limitation, truncation residual |
| 7 | 347 | `docs/00-overview/decision-register.md` | `P15` | the fixed statement, rejected alternatives, consequence, status `active`, evidence naming plan 94, research 346 §4-§6 and ratification at TRR-02 acceptance |
| 8 | 356 | `frontend/src/features/dashboards/ui/charts/managedChartPalette.ts` | `ManagedV2FigureInput` | optional typed visible-window field, documented as a rendering input like `viewport`; no other member changes |
| 9 | 356 | `frontend/src/features/dashboards/ui/charts/managedChartV2Figure.ts` | `weeklyLabelBudget`, `marketStack` | optional window parameter defaulting to `-0.5 / N-0.5`; `marketStack` passes it and pins `range` to it |
| 10 | 356 | `frontend/src/shared/components/PlotlyComponent.tsx` | `PlotlyChart` (`PlotlyChartProps`) | one optional `onRelayout`, forwarded untouched; no `revision`. `PlotlyChart.tsx` stays a re-export |
| 11 | 356 | `frontend/src/features/dashboards/ui/charts/ManagedChartRenderer.tsx` | `ManagedChartRenderer` | own the window per chart, only for the weekly axis: read the x range from any accepted payload, clamp, translate `autorange` back to the pinned range, ignore payloads without an x range, reduce by range signature, feed the input |
| 12 | 356 | `managedWeeklyDisplayLabels.test.ts`, `PlotlyChart.test.tsx`, `ManagedChartRenderer.test.tsx` | existing suites | model cases incl. the 960 PNG row, forwarding, three payload shapes plus the no-x-range guard, resize-with-window, non-weekly unchanged |
| 13 | 356 | `docs/07-frontend/architecture.md` | ISO-week paragraph in the figure-geometry section | restate the policy as a function of the visible window with the full-range counts unchanged and the partially-visible-week rule stated |

## Behaviour-test strategy

- **Figure-object assertions are the primary evidence for 347.** The colour decision is a pure function of the presentation input, so the suite compiles the shipped converter and asserts exact `marker.color` strings, marker key sets, trace names/order, `legendrank`, values and `customdata`. No rendered capture is needed to prove the assignment.
- **Colour distance is measured in the test, from the rendered fixture.** The sRGB/HSL→Lab helper stays module-private, so the suite mirrors its formula; the mirror converts the derived `hsl()` and the plotted catalogue hexes. The guard is never hardcoded and `culori` is never imported.
- **Parity uses the existing seams.** Screen vs PDF typography compares the two compiled figures; truncation compares `groups.slice(0, N)` fills on a `segment_order`-bearing `channel` fixture. PNG parity is structural because the PNG compiles the same figure input at its export viewport and colour is a pure function of that input; it is stated, not tested.
- **The weekly criterion is the realised-pitch inequality.** The same assertion the suite already makes: at 1838 and 390 screen and 1600 PDF typography, the drawn labels' minimum gap must clear the rotated footprint plus the 8 px clearance for the visible window.
- **The weekly model is tested without a browser.** `weeklyLabelBudget` is pure, so windows, fractional endpoints, clamping and identity at `capacity ≥ N` are asserted directly. Separately, the 960 px PNG row is a full-range pin: its pre-change count is recorded before the window parameter is added, so the new row is not a tautology.
- **The event seam is tested as a forward contract.** `PlotlyChart.test.tsx` proves the wrapper forwards `onRelayout` through the mocked `react-plotly.js`; `ManagedChartRenderer.test.tsx` records the prop and asserts every accepted payload, the no-x-range guard, identical-range idempotence, resize-with-window through the existing observer fake, and the non-weekly unchanged case.
- **Rendered proof is not claimed here.** No test in the repository renders real Plotly; zoom/pan/reset rendering is gate G8 (task 316) in its runtime lane, and any browser capture is complementary evidence, never a substitute for G4/G5.
- **No snapshot-only or visual-only criteria.** A criterion that cannot name an exact value, an exact key set or an exact count is returned rather than weakened.

## Validator checkpoints

1. **CP-1 — before 347 dispatch.** Confirm 346's edits are present in 347: corrected G07/G08 identity, pins-first mechanism with one walk-list definition, exact scope, corrected `managedChartPalette.ts` and PDF-test paths, overflow and ΔE rule with the in-module perceptual helper, legend rule, `P15` text with its provisional status and evidence, hidden-series limitation and boundary. Confirm `blocked_by` is gone and `depends_on` names 346 and 302.
2. **CP-2 — after 347 gates.** Re-run G1–G3 at the delivery revision; confirm the new `describe` and its eleven cases exist and pass; confirm no palette hex, slot-map entry or entity pin changed, that the segment overflow proves the ΔE guard for derived-vs-derived, and that `P15` matches the fixed text with status `active` and its provisional evidence.
3. **CP-3 — before 356 dispatch.** Confirm 355's edits are present: typed window field, pure model default, `onRelayout` only, weekly-only owner, all three payload shapes plus the no-x-range guard, the 960 PNG test row, export exclusion and the corrected doc target. Confirm 356 depends on 310, 347 and 355.
4. **CP-4 — after 356 gates.** Re-run G3, G4 and G5; confirm the documented pin rows including 960 px and the 94 px PDF phone case, the pinned range, the angle and the total budget are unchanged; confirm no `uirevision`, `revision`, date-axis or `ticklabelindex` attribute appeared and that a non-weekly relayout leaves its figure untouched.
5. **CP-5 — batch close.** Confirm G6 evidence for both tasks and the docs-specialist's "paths affected / none needed" report; confirm the architecture paragraph states §8.7 and the full-range counts; then confirm 314 and 316 are ready in their runtime lanes at the pinned revision. Confirm no source, doc or test file outside each task's `files` changed, and that the two research reports were not edited.
6. **CP-6 — residuals.** Confirm each is recorded with its consequence, not silently dropped: hidden-series adjacency (legend toggles cannot re-open a pure figure assignment), non-touching entity duplicates above ten identities (`P14`), the modulo-3 comparable-year duplicate (2023 and 2026 share a slot whenever both render; a four-year comparison forces one), the row-derived segment label that can move under PDF truncation (346 R2), palette-independent derived colours, and the V1/unmanaged surfaces that differ by design (346 R6). The legend-visibility effect on a zoomed axis (355 §9) is recorded as unverified and assigned to 316's lane; the real-publication string inventory (346 R4) is a 314 sign-off input, not a residual.

## Split rationale

- Colour assignment and weekly tick selection share two files but not an acceptance: each has its own pure model, its own failure mode and its own verification lane. They stay two tasks, serialised only where they write the same modules.
- Inside 347 the palette core and the figure call site are not split: the call site is one line of wiring and splitting it would create a task whose evidence is another task's test run.
- Inside 356 the model, the wrapper seam and the renderer wiring stay one task: the model is useless without the seam, the seam is inert without the owner, and three separate deliverables would each be unverifiable alone.
- Documentation is not split out of either task. Each doc change is a consequence of that task's own rule; the docs-specialist reports the path at CP-5 instead of authoring a second, evidence-free task.
- 314 and 316 are not re-planned here. They exist, hold their own scenarios and are the independent lanes; this plan only re-scopes 314's attribution and adds its sign-off inputs.

## Task graph

Solid arrows are `depends_on` edges inside this batch; the research nodes are tasks whose verdict is recorded and must be read before dispatch, not rerun.

```mermaid
flowchart LR
    R346["346 · DeepSeek · research"]
    R355["355 · DeepSeek · research"]
    P302["302 · entity walk (P14)"]
    P310["310 · weekly axis pins"]
    T347["347 · DeepSeek · implementation"]
    T356["356 · DeepSeek · implementation"]
    V314["314 · Codex · verification"]
    V316["316 · Codex · verification"]
    R346 --> T347
    P302 --> T347
    P310 --> T356
    R355 --> T356
    T347 --> T356
    T347 --> V314
    R346 --> V314
    P302 --> V314
    P310 --> V316
    R355 --> V316
    T356 --> V316
    classDef task fill:#cfe8ff,stroke:#2f6f9f,stroke-width:1px,color:#000000
    classDef gate fill:#ffffff,stroke:#2f6f9f,stroke-width:1px,stroke-dasharray:4 3,color:#000000
    class T347,T356,V314,V316 task
    class R346,R355,P302,P310 gate
```
