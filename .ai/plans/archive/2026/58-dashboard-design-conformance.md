# Dashboard design conformance repair

Reviewed 2026-11-22 by Codex against `3fe66a66`. This review **reopens visual/final acceptance**. The earlier 16/16 claim qualified functional/runtime evidence but overstated conformity to the supplied design. Data calculations, installed identity, sizing and publication evidence remain accepted in their recorded scope.

**Current disposition at `87cb3dcd` (2026-11-26):** [Task 169 acceptance](70-theiss-final-acceptance.md#task-169-acceptance) closes M01 after clean installation, independent tests/audit and production/development export replay. MVP remains 16/16 accepted (100%). No coding task is open; TQ-03 alone awaits CI-maintainer runner/PR confirmation. The three previously reviewed Plotly-chain production audit entries remain.

## Authority and scope

1. [Primary requirements](../design/MKOBI_REQUIREMENTS_V2.md) govern the design. [Interactive prototype](../design/MKOBI_D_A-E_preview.html), [1920 reference](../design/MKOBI_D_1920.png), [1366 reference](../design/MKOBI_D_1366.png) and [reference theme](../design/implementation/plotlyChartTheme.ts) establish the visual comparison.
2. [Confirmed later decisions](../../problems/02_theiss_dashboard_design_v2_spec.md) override the original ten-entity limit, source Unknown treatment and PPTX references. Keep unlimited named competitors subject to explicit technical refusals, query-time Others, real-market scatter centres, PNG/PDF and the approved type-based blank/null policy.
3. The latest user request overrides the prototype's per-entity G11 colours: use larger uniform circles in one active-palette colour (155). The prototype's numbers, hard-coded brands/years and demo filters are never production data or calculation oracles.
4. Latest user amendment (2026-11-23): display percentage and other numeric data labels as whole numbers; round only in shared presentation. Horizontal brands retain the shared descending API volume order, highest first. [Review / tasks](63-dashboard-geometry-and-artifact-review.md).
5. Preserve the existing blue application header, server calculations, typed selections, option paging/search, authority/generation fences, null warnings and export limits. No new API, provider-specific policy, chart family or UI-only business logic is required.

## Evidence and findings

Codex read the Markdown, QA notes, prototype and reference TypeScript, inspected the prior real PNG/PDF, built the current production frontend, and rendered both prototype and current UI at **1920×1080 and 1366×768**. Current UI used captured real public API results through a read-only browser replay; this isolates presentation and is **not** a live API/calculation verdict. All eleven real Plotly figures rendered without page errors. API fixture setup failures were corrected in scratch only and do not count as product findings.

[Measured summary](../../tmp/design-audit-20261121/audit-summary.json) · [Full DOM/trace capture](../../tmp/design-audit-20261121/visual-audit.json) · [Current 1920](../../tmp/design-audit-20261121/implementation-1920.png) · [Current 1366](../../tmp/design-audit-20261121/implementation-1366.png) · [1366 structure pair](../../tmp/design-audit-20261121/duration-pair-1366.png) · [Current scatter](../../tmp/design-audit-20261121/scatter-1920.png)

| Area | Verified result | Required disposition |
| --- | --- | --- |
| Chart inventory/order | Exactly 11; `[1,2] [3] [4] [5,6] [7,8] [9] [10] [11]` at both widths; no horizontal page overflow | Preserve; do not rebuild the resource layout or add/drop charts. |
| Filter identity/order | Correct six slots: mode, category, period, audience, rating, entity | Preserve request semantics and order. |
| Filter appearance | Category/entity search is a separate always-visible field; empty selections show blank controls, redundant All buttons sit below, selected values render raw values/chips | 156: one compact field per slot; put search and ancillary actions inside the open selection surface. |
| Period | Blue uppercase button says only Period for the default all-observed interval; selected values use ISO strings | 157: outlined input appearance, persistent label, visible truthful civil-date range and calendar affordance. |
| Shell and hierarchy | Actions precede filters, routine coverage disclosure repeats on every card, year sits immediately after the section heading, 1366 padding remains 24 px | 158: filter-first analytical content, compact ancillary actions, reference spacing, right-aligned shared year, unobtrusive routine details; retain actual warnings. |
| Palette catalogue | All five brand/Others/year/channel RGB arrays exactly match the reference; default D; each palette switch issued zero API requests | Preserve these correct values, semantic identity and local persistence. |
| Palette rendering | **121 bar traces** have non-solid patterns in the full captured dataset; many stacks appear white/hatched instead of the reference's solid coloured fills | 159: apply solid catalogue fills, retaining identity, Others grey and contrast. No palette replacement or rank-based colours. |
| Legends and density | Right legends scroll with the full entity set; wrapped top legends and modebar compete for room; paired structure plots have inconsistent gutters/row origins | 160: bounded content-aware legend reservation and aligned paired plot rows. Runtime Plotly may coerce anchors, so verify rendered boxes rather than accepting a source `orientation`/anchor assertion. |
| Scatter markers | Size 10 and six symbol types; the user requested larger same-shape/same-colour dots | Existing 155, now attached to DV2-3D and this plan. |
| Scatter captions | English Weeks on air and AWW at the upper-left differ from the reference's bottom X caption and rotated left Y caption/unit | 161: restore product caption presentation using selected measure metadata, preserving real mean-crossing axes and exterior ticks. |
| Scatter labels | Real-data close/coincident labels overlap, on screen and PDF; width-only wrapping/edge direction does not solve collisions | 162 supplies actual render dimensions; 163 adds bounded pure label placement shared by screen and export. No data jitter or entity suppression. |
| Export | PDF page 11 has the chart title twice (page caption plus raster title); fixed 960×540 PNG / 1600×650 PDF sizing overrides content-dependent figure height | 164: single title ownership and one checked per-chart render geometry consumed by planning/rendering; preserve bounds, 9 pt floor and legitimate pair fallback. |

The reference uses a compact, readable small population; the current full source has more entities and source categories. Do not manufacture reference values or cap the population to obtain a visually similar image. Match the design on a representative small fixture, then test the same policy on dense real responses. Where finite export bounds cannot preserve readable content, return the existing typed refusal rather than clipping, silently hiding legend items or shrinking text below its floor.

## Settled technical decisions

- Keep the current component, shared figure and callable export boundaries. Repair styling and geometry there; do not add a parallel dashboard or client-side calculator.
- Search/paging/clear operate through the existing controller. Move their presentation into the multiselect surface; retain complete server-backed semantics and accessible keyboard operation. A renamed data column or new entity never changes component dispatch.
- Palettes remain the current exact catalogues. Solid fills, names, values, stable IDs and full legends identify series; pattern replacement is not required by the unlimited-entity amendment.
- Layout uses existing MUI primitives and presentation copy. Keep product labels from the resource/copy and values from accepted metadata; never embed source brands, fields or years in UI policies.
- Add only an optional typed logical viewport at the existing V2 conversion boundary (162), leaving legacy callers compatible. The screen supplies measured content dimensions through a small ResizeObserver adapter; export supplies its actual logical dimensions. This is a rendering input, not analytic/filter state and not an API parameter.
- Place G11 labels through one pure helper (163): deterministic estimated text rectangles from the selected typography, full wrapped label and actual logical plot rectangle; at most 64 candidate offsets per label, 100000 rectangle comparisons per attempt and eight height attempts; rectangles checked against markers, reserved captions and accepted labels. Use short leader lines where needed. Coincident observations retain their exact coordinates and identity/hover data. If a required label cannot fit, enlarge the allowed chart height in bounded steps; at a technical ceiling report an explicit presentation/export limitation, never hide entities or change coordinates. This small geometry helper is justified by an observed collision that cannot be fixed through point-direction tokens alone; no charting framework or external label solver is needed.
- Export (164) derives per-chart geometry once from the captured result, common viewport policy and typography, then uses that same geometry in resource admission, render requests and PDF planning. Keep existing request/port fields where they already carry dimensions; no serialized snapshot change merely for styling. A single-chart PNG owns its raster title; the PDF page caption owns its title and suppresses the redundant in-image title. Preserve a second logical chart per page when it fits the approved floor; retain measured split/refusal otherwise.

### Export geometry constraint

The captured screen layouts already total **8451 logical pixels in height**. At width 1600 and scale 2, preserving those heights alone consumes **54086400 decoded pixels**, above the existing 48000000 job cap. PDF typography/long-label growth can add further height. A naive height increase would therefore trade clipping for systematic refusal; it is not an adequate design repair.

165 isolates a pure immutable render plan before 164 wires execution. Add an optional `fixed`/`content` sizing policy; omitted/fixed preserves existing explicit-viewport callers, while the dashboard opts into content sizing. For content mode, try at most eight unique actual logical widths within the caller's starting-width ceiling. Recompute full geometry at each attempt and use its actual heights for the next resource estimate. If narrowing crosses a wrapping/fit discontinuity, refine the observed failure interval even before the first passing width, then retain measured-pass midpoint backtracking; the earlier strictly-decreasing internal attempt order is superseded by Plan 66. Keep the exported decreasing fallback helper compatible. Accept only a candidate satisfying all existing image/job/memory limits, complete-label geometry and the 9 pt post-fit PDF floor; otherwise return a typed refusal and measured evidence for Codex. Retain scale 2 and the existing limits. This is rendering policy shared by UI and callable commands, not a new analytical API or a hidden filter. It avoids raising budgets without measurements and prevents silently changing fixed-size API consumers.

## Implementation queue

All code belongs to DeepSeek V4.1 Flash. Codex owns actual visual consumption and gate acceptance, not a separate implementor verification task. Tasks sharing files run one at a time; they need no invented product dependency merely for file ownership.

| Task | Milestone | Status / dependencies | Deliverable |
| --- | --- | --- | --- |
| [155](60-dashboard-design-batch-review.md#task-verdicts-and-repair-contracts) | DV2-3D | Accepted at `b74397e0` | Uniform larger circular dots; latest explicit user override. |
| [156](../../tasks/done/156-match-compact-design-multiselects_DONE.yaml) | DV2-3C | Accepted at `798d7dc9` | Real off-page category/audience displays pass; Review 69. |
| [157](60-dashboard-design-batch-review.md#task-verdicts-and-repair-contracts) | DV2-3C | Accepted at `b74397e0` | Correct period field and civil-date display. |
| [158](61-dashboard-design-repair-recheck.md#verdicts) | DV2-3C | Accepted at `df028947` | Shell, section year and card chrome. |
| [159](60-dashboard-design-batch-review.md#task-verdicts-and-repair-contracts) | DV2-3D | Accepted at `b74397e0` | Solid fills using the exact approved palettes. |
| [160](../../tasks/done/160-reserve-readable-chart-legends_DONE.yaml) | DV2-3D | Accepted at `7dd97ca0` | Actual host-width relay, packed verdict and rail policy pass. |
| [161](61-dashboard-design-repair-recheck.md#verdicts) | DV2-3D | Accepted at `df028947` | Caption position, language and selected units. |
| [162](../../tasks/done/162-supply-logical-figure-viewports_DONE.yaml) | DV2-3D | Accepted at `aff7b7af` | Actual width drives intrinsic screen sizing; explicit caller bounds remain authoritative. |
| [163](../../tasks/done/163-place-scatter-labels-without-collisions_DONE.yaml) | DV2-3D | Accepted at `c7097885` | True work bound, normal30/dense60 placement and actual screen/PDF-profile geometry pass. |
| [165](../../tasks/done/165-plan-bounded-content-export-geometry_DONE.yaml) | DV2-4 | Accepted at `7dd97ca0` | Pre-pass bracket, bounded actual search and current dense PDF pass. |
| [168](../../tasks/done/168-declutter-dense-weekly-display-labels_DONE.yaml) | DV2-3D | Accepted at `3a70097c` | Ordinary, wider numeric and missing-week labels pass; Review 70. |
| [164](../../tasks/done/164-preserve-design-in-export-geometry_DONE.yaml) | DV2-4 | Accepted at `3a70097c` | Ordinary and boundary PNG/PDF exact checks and rasters pass; Review 70. |
| [166](../../tasks/done/166-detach-immutable-figures-for-plotly_DONE.yaml) | DV2-4 | Accepted at `aff7b7af` | Mutable renderer input detached from immutable plans; real PDF produced. |
| [167](../../tasks/done/167-round-chart-display-labels_DONE.yaml) | DV2-3D | Accepted at `d2fb5359` | Whole-number labels; unchanged source values and API rank. |

## Codex acceptance sequence

1. As each task arrives, run its relevant checks and consume any independently ready visual branch. Do not wait for all unrelated tasks to start verification.
2. After the visual branches join, compare actual prototype and production renders at 1920×1080 and 1366×768, plus a 390 px regression. Use a small representative fixture and the captured full responses. Check every filter label, visible value, dropdown action, mode/category/audience/rating/entity scope, responsive row, title, legend, axis, selected year and palette A–E. Palette-only changes send zero queries; year changes target only G05–G11. Preserve the previously qualified API/session fences.
3. Inspect actual per-chart PNGs and full PDF, including G01, the G05/G06 pair, G10 and page containing G11. Compare rendered geometry/colours to the reference and exact metadata to captured inputs. A passing metadata/CRC/font parser is necessary but does not establish visual fidelity.
4. Record pass/fail against this table and exact revision. Reaccept DV2-3C, DV2-3D, G-PRESENTATION and G-EXPORT only after their criteria pass, then immediately reevaluate G-FINAL. The initial audit left 11/16 accepted; review 62 accepts DV2-3C, bringing that review to **12/16 (75%)**; Review 68 reopened 156 and weekly readability at **11/16 (68.75%)**; Review 69 reaccepts 156, bringing that review to **12/16 (75%)**; Review 70 accepts the remaining design/presentation/export/final milestones at **16/16 (100%)**. Those historical visual failures are resolved by Review 70. B07's data/capacity checks and other unaffected milestones remain accepted; no full-inventory reimport is justified by this frontend-only repair.

No duration estimate is supported by measured implementation work. All design repairs and 164 verification are accepted at `3a70097c`; Review 70 completes the boundary and final gate chain. Independent dependency maintenance 169 is accepted at `87cb3dcd`; the independent TQ-03 runner-input blocker is unrelated.
