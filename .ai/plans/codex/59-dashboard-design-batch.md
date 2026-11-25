# Dashboard design batch 155-165 — living execution roadmap

**Current disposition at `68142d3b` (2026-11-25):** [Plan 67](67-dashboard-measurement-and-search-boundaries.md) retains prior acceptances and records actual six-/twelve-page PDF and eight-PNG passes. Reopen 160 for production width/legend integration and 165 for pre-first-pass bracket refinement; both coding actions are ready. Codex owns downstream acceptance/replay. MVP remains 12/16 (75%).

**Role:** Plan-level roadmap and semantic implementation plan. **Authority:** `.ai/plans/codex/58-dashboard-design-conformance.md` (read fully). **Audits consumed:** `.ai/tmp/audit-155-161.md`, `.ai/tmp/audit-162-165.md`. **Tasks preserved:** the eleven files `.ai/tasks/todo/155-...` through `165-...` (read fully; not modified).

**Baseline revision:** `3fe66a66`. **This document owns no source, test, config or task-file edits; it plans them.** English only. No line numbers — all anchors are symbols, modules, contracts and files.

**Preserved boundaries (hard constraints, from 58 §"Settled technical decisions"):** keep the current component / shared-figure / callable-export boundaries; no parallel dashboard or client-side calculator; no data jitter or entity hiding; no budget raises; no palette replacement; no new npm package, settings service, generic layout engine or serialized snapshot revision for styling. G11 styling follows task 155 (explicit later user override of the prototype's per-entity point colours).

---

## 1. Objective

Repair dashboard presentation so it conforms to the supplied design without disturbing accepted data/calculation/runtime behaviour. Two independent halves:

- **DV2-3C + DV2-3D (screen):** 155, 156, 157, 158, 159, 160, 161, 162, 163.
- **DV2-4 (export):** 165 then 164.

Acceptance is **Codex-owned visually** (see 58 §"Codex acceptance sequence"). Implementors prove only figure/trace/helper contracts locally. After this batch, DV2-3C, DV2-3D, G-PRESENTATION and G-EXPORT may be reaccepted, then G-FINAL. Current roadmap acceptance is **12/16 (75%)**; the rest of G-FINAL is out of scope here.

## 2. Current execution order

DeepSeek can start **160 and 165a independently**. The current dense export works; retain its actual twelve-page artifact checks. 160 must correct the production content-host width witness and packed legend verdict. 165a must refine a failure bracket before the first pass. Codex consumes 165v/164 and the real-response matrix after their prerequisites pass. Current YAML review `codex_review_68142d3b` and Plan 67 supersede historical details below; 162/163/166/167 remain accepted.

## 3. Active dependencies

```mermaid
flowchart TD
    L["160 · Correct host measurement and legend verdict<br/>DeepSeek · Ready"]
    P["165a · Refine pre-pass width bracket<br/>DeepSeek · Ready"]
    V["165v · Content-plan acceptance<br/>Codex · Waits on 160 + 165a"]
    E["164 · Final artifact/source-response matrix<br/>Codex · Waits on 165v"]
    GP["G-PRESENTATION<br/>Codex · After 160 + real-response replay"]
    GE["G-EXPORT<br/>Codex · After 164"]
    F["G-FINAL<br/>Codex · After visual gates"]
    I["Confirmed runner and mapped PR<br/>CI maintainer · Missing input"]
    Q["TQ-03 · Independent of MVP<br/>Codex · Waits on CI inputs"]
    L --> V
    P --> V
    V --> E
    L -.-> GP
    E -.-> GE
    GP -.-> F
    GE -.-> F
    I -.-> Q
```

## 4. Latest status

| Task | Status / owner |
| --- | --- |
| 155–159,161,162,163,166,167 | Accepted; dated evidence in owned review plans/current records |
| 160 | DeepSeek ready: real headed export, width-aware horizontal bands and actual row gap |
| 165 | Codex after 160; public full-resource geometry must pass unchanged admission/floor |
| 164 | Available small PDF/PNG checks pass; Codex full headed/source-response artifact matrix after 165 |

Three open YAMLs identify their next executor. 1617 tests/lint/build, eight PNG inspections, the actual small six-page PDF and isolated dense G11 PDF-profile geometry pass. The real dense document refuses on G05, while the test erases all section headings. [Plan 65](65-dashboard-heading-aware-export-review.md) governs dispatch; older implementation detail is history.

## 5. Shared-file sequencing (single-writer discipline)

| File | Tasks (in order) | Conflict mechanism |
| --- | --- | --- |
| `ManagedDashboardFilters.tsx` | 156 → 157 → 158 | distinct functions (`MultiSelectControl`, `CivilRangeControl`, secondary-row/panel) but one module; serialise |
| `managedChartV2Figure.ts` | 155 → 159 → 161 → 160 → 163 | disjoint functions; 163 also re-touches `profileScatterGeometry`/`profileScatterFigure` after 155/161 |
| `managedChartPalette.ts` (`ManagedV2FigureInput`) | 161 → 162 | 161 adds `measureLabel`; 162 adds optional `viewport`; both extend one interface |
| `managedChartConversion.ts` | 161 → 163 | 161 uses existing presentation state; 163 adds a typed outcome to `ManagedChartPresentationState`/`stateMessage` |
| `managedDashboardExport.ts` | 161 → 162 → 165 → 164 | 161 (`figureFor` label), 162 (`figureFor` viewport), 165 (compiler extraction), 164 (`figureFor`/`renderImage`/admission) — strictly ascending |
| `ManagedDashboardView.tsx` | 161 (`figureInput`) → 158 (shell) | 161 is narrow; 158 restructures the shell around it |
| `managedDashboardPdfPlan.ts` (model + ui) | 165 → 164 | 165 reuses fit/floor checks; 164 wires geometry |

Never run two tasks touching the same row concurrently. No hunk-level textual collision is expected *iff* serialised; the hazard is purely in-flight concurrency.

## 6. Risks

1. **160 (highest).** Geometry change touches every chart height; must preserve G01/G02/G04 legend order = stack order, G03 years-above, G05 absolute bar lengths + Av rail, G10 server channel order, 100-percent widths. Runtime anchor coercion means a source `orientation`/anchor assertion is **not** evidence — Codex inspects rendered boxes.
2. **163 (high).** Must not perturb analytical coordinates/identity/hover; must render full labels; must terminate deterministically at the bound; must return the typed presentation-limit outcome on exhaustion, not `output_limit`.
3. **156 (high).** Largest UI restructure; keyboard-focus effect and MUI `Select` menu-slot handlers must move with search; paging/retry/clear callbacks preserved.
4. **165 (med-high).** Off-by-one in candidate width, or accidentally switching fixed callers into content mode. The three `managedDashboardExport.ts` editors (162/165/164) must not run concurrently.
5. **158 (med).** Coverage/zero warnings must stay visible when routine details move behind an affordance; 50/50 pairs and no horizontal overflow preserved; existing year-position and coverage-testid assertions updated deliberately.
6. **161 (med).** Must carry the **display label** (`snapshot.labels.measure`), not `snapshot.metadata.rating_type` (the measure **id**). Old callers without the label stay compatible.
7. **162 (med).** A naive observer can read window width or churn re-renders; one `ResizeObserver` per card, deduplicated, zero/non-finite ignored, disconnected on unmount, zero API requests on resize.
8. **159 / 155 (low-med).** 155 must delete the now-unused local `styles` and not apply the scalar marker to the invisible rail trace or V1 scatter. 159 must not disturb colour mapping, `Others` grey or contrast.
9. **163/165/164** are blocked until their prerequisites land; starting them early would fork the shared-file contract.

## 7. Verification strategy

Two evidence classes, never conflated.

**A. Implementor-provable locally (pure/headless, Vitest — no browser, no backend):**
- Figure/trace contracts: marker policy, absence of `marker.pattern`, legend reservation policy, caption text/rotation, label offsets/leader lines, bounds/finite-failure, typed outcomes, viewport passthrough, plan immutability/fixed-mode compatibility, one-title-per-output.
- Filter/layout behaviour: closed-field parity, open-surface search/page/retry, `dd.MM.yyyy` formatting without UTC shift, default-hint no-commit, year position, warnings still visible.
- Static gates: frontend lint + `tsc -b && vite build`.

**B. Codex/browser-owned (must NOT be claimed by unit tests):**
- Actual Plotly rendered rectangles at 1920×1080, 1366×768 and a 390 px regression; SVG/PNG/PDF fills; real mean-crossing axes under zoom; production `ResizeObserver` delivery on real resize; palette-switch request counts; the real per-chart PNGs and full PDF (G01, G05/G06 pair, G10, G11 page).

**No test may assert only duplicated constants or a source layout anchor in place of a rendered box** (A4, audit 155-161; audit 162-165 §3). Existing assertions are updated deliberately, never deleted to make a change pass; coverage/zero warnings stay asserted.

## 8. Agent notes

- **Executor:** DeepSeek V4.1 Flash for all code (58 §"Implementation queue"). Codex owns visual consumption and gate acceptance; there is **no** separate implementor verification task.
- **One implementor at a time** (`kilo/rules/commands.md`). Serialise per §5.
- **Own only the scoped hunks.** Preserve other participants' changes and Codex's roadmap/acceptance records. The working tree already carries ~40 unrelated `.ai/**` edits and two deleted unrelated todo files — preserve them and stage only scoped files.
- **Do not** rerun backend suites or the 35-member reimport for these frontend-only changes.
- **Do not** add YAML-mirroring or pixel-claim tests.
- Report actual files and checks; never mark Codex's visual acceptance complete from unit tests.

## 9. Progress log (append-only)

Newest entry on top. One line per event: `YYYY-MM-DD | task | status | evidence/commit | note`.

```
2026-11-22 | 162   | done  | viewport `sizing: fixed|content`; export PDF consumes plan figure heights; dashboards 893, full 1484 pass, lint+build clean | Reopened 162 repaired: ManagedFigureViewport gains `sizing` + optional height, figure() spreads width-always/height-only-when-fixed, planner discovery pass compiles `{width, sizing:'content'}`, runPdf renders the plan's own figure so PDFs no longer settle 11 figures at 1600x650. Pre-fix: content width undefined; one height for all renders. Observer/lifecycle untouched. Awaiting Codex resize+PDF replay.
2026-11-22 | 161   | done  | conversion 99, charts+model 436, full 1479 pass, lint+build clean | Reopened 161 repaired: rotated Y caption now paper y 0.5 / yanchor middle in scatterCaptions, centred against a PaperFrame derived from the figure's own margins; over-long translated names wrap in-band; x copy, ' / ' label, 'AWW' fallback, axes/rails/values unchanged. Pre-fix: 5 failed (y:1, yanchor:bottom; centre 64 vs 446). Awaiting Codex rendered caption check.
2026-11-22 | 160   | done  | pair frame (shared wrap/gutter/top band/pitch), typed legend_overflow_limit; dashboards 883, full 1474 pass, lint+build clean | Reopened 160 repaired: one pair frame per horizontal section from the real labels (wrapLength from both members, max gutter, max top band reserved once, pitch 24) forwarded via ManagedV2FigureInput.pairFrame; GUI ceiling now returns presentationLimit/legendLimit instead of a silent clamp; ceiling fixture 58 PDF-profile segment names (80+lines*32>1200 vs legacy 1182). Awaiting Codex rendered-box check.
2026-11-22 | 156   | done  | filters 38/38, full suite 1377 pass, lint+build clean | Compact V2 category/entity slot extracted to ManagedV2MultiSelect.tsx; search/page/retry/clear moved inside the open surface; legacy V1 actions unchanged. Awaiting Codex visual reacceptance at 1920/1366/390.
2026-11-22 | 158   | done  | dashboards 266, full 1465 pass, lint+build clean | Reopened 158 repaired: p:{xs:1.5,lg:2,xl:3} = 12/16/24 px (16 at 1366, 24 at 1920, no 390 overflow); routine-detail toggle moved into the card title/action row; supersession claim rejected. Awaiting Codex visual check.
2026-11-22 | 157   | done  | filters 41/41, trio 116 pass, lint+build clean | CivilRangeControl is now an outlined, persistently labelled dd.MM.yyyy range field with a calendar affordance; observed-range hint is derived (no commit), unset shows "Select period". Awaiting Codex visual reacceptance.
2026-11-22 | 158   | done  | layout 7, card 34, view 71, group 152, full 1384 pass, lint+build clean | Filter panel leads with compact actions + palette on its secondary row; responsive 16/24 px padding; year trailing the section heading (space-between); routine scope detail behind a compact info toggle while warnings stay visible. Awaiting Codex visual reacceptance.
2026-11-22 | 159   | done  | conversion 71/71, chart suites 172 pass, lint+build clean | barTrace emits marker:{color} only; per-variant hatch removed so all five catalogues render solid, Others grey and identity unchanged. Awaiting Codex SVG/PNG/PDF fill check.
2026-11-22 | 161   | done  | conversion 74/74, charts 175, model+charts 364, full 1398 pass, lint+build clean | G11 captions: bottom "Количество недель в эфире" and rotated left "AWW, <selected label>" from selected_label / snapshot.metadata.labels.measure (never rating_type); left band 54->96. Deadline failure was a my-seam path bug (snapshot.labels vs metadata.labels), not environmental. Awaiting Codex visual check.
2026-11-22 | 160   | done  | conversion 79/79, charts 180, model 189, full 1403 pass, lint+build clean | rightLegendHeight is content-aware (wrapped lines x typography pitch, base 80, ceiling 1200) and only grows; horizontal structure plots share one wrap/gutter/pitch policy so pairs align. No test asserts an anchor. Awaiting Codex rendered-box check.
2026-11-22 | 162   | done  | charts 188, export 39, full 1411 pass, lint+build clean | Optional ManagedFigureViewport on ManagedV2FigureInput; one ResizeObserver per V2 card feeding the measured content width/height (zero/non-finite ignored, deduped, disconnected); export passes its logical job viewport to figureFor before scale 2. Resize is presentation-only, zero API. Awaiting Codex resize check before 163.
2026-11-22 | 163   | done  | labels 9/9 colliding, charts 197, full 1422 pass, lint+build clean | New pure bounded placer (64 candidates/label, 100k comparisons, 8 height attempts) draws G11 labels as annotations with leaders; markers/hover unchanged; typed "label_layout_limit" state distinct from output_limit. Awaiting Codex dense-render check.
2026-11-22 | 165   | done  | plan 13/13, model 202, full 1435 pass, lint+build clean | Pure `planManagedExportRender` (fixed|content): 8451-height doc refused at 1600 fixed (54,086,400 px); content picks a <=1419 candidate within all unchanged limits, <=8 deterministic candidates, typed refusal with measured evidence. No execution wiring (164).
2026-11-22 | 164   | done  | model 207, managed UI 92, dashboards 849, full 1440 pass, lint+build clean | 165 plan wired once per job (admission/render/PDF share `managedExportViewportOf`); dashboard PDF opts into `sizing:"content"`; PDF raster title suppressed (page caption owns it), PNG keeps its title. Awaiting Codex PNG/PDF inspection.
2026-11-22 | 156   | done  | filters 48/48, filters+view 118, full 1463 pass, lint+build clean | Reopened 156 repaired: shrunk label with one inline value line; Escape from the search closes and returns focus with navigation keys preserved and paging focus reconciliation restored; off-page selections resolve from authority-scoped selectedLabels, unresolved shows an honest placeholder (never a raw ID). Awaiting Codex 1920/1366/390 visual check.
2026-11-22 | 59    | created | n/a | Roadmap authored from plan 58 + audits 155-161 / 162-165. Order fixed: 156→157→158→155→159→161→160→162→163→165→164. All eleven tasks Ready(9)/Blocked(163,165,164).
```

---

## 10. Per-task implementation plan (semantic units)

Format per task: **units** (file / symbol), **constraints**, **tests** (existing assertions that change; new figure/trace/helper tests), **Codex-owned** (what unit tests must not claim). No line numbers.

### 155 — Unify and enlarge G11 markers *(DV2-3D, Ready)*

- **Units:**
  - `ui/charts/managedChartV2Figure.ts` → `profileScatterFigure`: replace the real point trace's array `marker.color` / `marker.symbol` / `size` with scalars `{ size: 16, color: <active palette brand[0]>, symbol: 'circle', line: { color: '#ffffff', width: 1 } }`. Delete the now-unused local `styles` mapping.
  - Add one small local marker-size constant following the module's existing constant pattern (e.g. a `G11_MARKER_SIZE`-style const beside the other scatter constants).
  - Colour source: resolve through the existing palette ID resolution (`resolveManagedChartPalette` / `CHART_PALETTES`) — not a copied literal, not an entity hash.
- **Constraints:** do **not** apply the scalar marker to the invisible `scatterRailTrace`; do not touch legacy V1 scatter (`convertManagedChart` without `v2`). Keep `entitySeriesStyle` exported and used by `barTrace`/`marketStack`/`profileStack`. Preserve `x`/`y` order, `customdata`, `hovertemplate`, `textposition`, `textfont`.
- **Tests — existing assertions that change:** `managedChartConversion.test.ts` "G11 markers" assertion pinned to `{ size: 10, ... }` must be updated to `size: 16`, scalar `symbol: 'circle'`, scalar `color`.
- **New figure/trace tests:** one real-point trace with scalar `marker.color`/`symbol:'circle'`/`size:16`; invariance under entity reorder/selection and brand-vs-advertiser mode; across palettes A–E every point uses that palette's `brand[0]`; screen and PDF typography profiles carry the identical marker policy; V1 scatter unchanged. Extend `managedChartConversion.test.ts` and `managedChartExportRenderer.test.ts`.
- **Codex-owned:** visibly larger uniform circles, one colour, native hover, intact bounds/rails/captions at desktop and narrow widths and in the real G11 PNG/PDF page.

### 156 — Compact category/entity multiselects *(DV2-3C, Ready)*

- **Units:**
  - `ui/managed/ManagedDashboardFilters.tsx` → `MultiSelectControl`: one 40 px outlined closed field (resource label + visible `All` placeholder when empty); replace the chip wall with a bounded summary (label + count / ellipsis) while keeping full accessible text; move the existing search field, paging (`onLoadMore`), retry (`onRetryOptions`) and clear (`onChange([])`) affordances **inside** the open `Select` surface (search as a `MenuItem`-hosted field; action rows inside the menu).
  - `ManagedDashboardFilters.tsx` → the V2 branch of `ManagedFilterControl`: remove the below-field `All`/Load-more/Retry action row from the closed state; keep panel slot order.
  - Optional new file `ui/managed/ManagedV2MultiSelect.tsx`: extract the compact control **only** if it keeps the filter module small.
- **Constraints:** preserve six-slot order (`topControls`), dynamic brand/advertiser label (`resolveV2DashboardPresentation`), keyboard focus management (`listRef`/`focusedOptionRef`), checked state, paged/searched option merge; clearing stays empty selection (never enumerate IDs). Legacy V1 controls unchanged.
- **Tests — existing assertions that change:** `ManagedDashboardFilters.test.tsx` assertions on the always-visible search field, the chip list and the empty-selector `All` action row must be re-pointed to the open/closed surfaces.
- **New tests:** closed field height parity with mode/audience/rating; no separate search field / no action row while closed; opening exposes search + page + retry; label-vs-raw-ID display; keyboard focus preserved through a paged refresh.
- **Codex-owned:** actual production renders vs the prototype at 1920/1366 before reaccepting DV2-3C.

### 157 — Period field as civil range input *(DV2-3C, Ready)*

- **Units:** `ui/managed/ManagedDashboardFilters.tsx` → `CivilRangeControl`: restyle the closed trigger as a 40 px outlined `TextField`-like input with a persistent resource label and a calendar end adornment; render committed dates as `dd.MM.yyyy` (no UTC conversion); when `value` is unset and a known `observedRange` exists show it as a derived hint that commits nothing and sends no request; otherwise an honest unset label. Reuse existing `formatCivilDate` / `parseCivilDate` / `isCivilDateInterval`.
- **Constraints:** single start-then-end calendar, partial/reversed guard, cancel/Clear, keyboard, bounds, start/end `change` semantics; do not touch legacy `DateIntervalControl`; no date policy/API/calendar-library change.
- **Tests — existing assertions that change:** `ManagedDashboardFilters.test.tsx` selects the period trigger by role `button` name `Period`; the restyle to an input may change the role — update the trigger query **and** the focused-calendar draft test together (A2).
- **New tests:** `dd.MM.yyyy` formatting without UTC shift across the existing DST cases; default observed-range hint renders without calling `onChange`; honest unset label when no range.
- **Codex-owned:** field vs prototype at both desktop widths and 390 px; six-filter order and query behaviour unchanged.

### 158 — Shell / section-year / card chrome *(DV2-3C, Ready after 156, 157)*

- **Units:**
  - `ui/managed/ManagedDashboardView.tsx` → `ManagedV2DashboardView`: move upload/reset/PDF actions onto the filter panel's secondary row (via the existing `headerExtra` / trailing Stack mechanism), palette at the right; remove the top action block that precedes filters; responsive outer padding (`p: { xs: …, md: … }`) — 20–24 px at 1920, 12–16 px at 1366; 4 px radius; no decorative card shadows.
  - `ui/managed/ManagedDashboardLayout.tsx`: place the single structure-year control at the heading's trailing edge on desktop (space-between), wrapping accessibly on narrow screens; reference grid gap.
  - `ui/managed/ManagedChartCard.tsx`: replace the always-open routine scope/observed-coverage `<details>` with a compact accessible detail affordance; keep `visibleStatement` chip / `zeroStatement` warnings **outside** the disclosure and truthful; keep one 15–16 px semibold title and compact export/detail icons.
  - `ui/managed/ManagedDashboardFilters.tsx`: the panel's secondary-row area (`ManagedDashboardFilters`, `headerExtra` tail) hosts the relocated actions.
- **Constraints:** keep the blue application header; exact two section headings; no redundant dashboard title; no section 03; no year badges in cards; V1/unmanaged unchanged; no API/controller-lifetime/backend change.
- **Tests — existing assertions that change:** `ManagedDashboardLayout.test.tsx` assertion that the year lives inside the heading's parent (update to the trailing-edge structure; A1); `ManagedChartCard.test.tsx` disclosure-interaction tests adjusted to the affordance while `managed-chart-coverage-*` / `managed-chart-coverage-zero-*` testids stay asserted.
- **New tests:** year at heading trailing edge on desktop; routine details behind the affordance while coverage warnings remain visible; responsive padding.
- **Codex-owned:** shell/filter/context/section/card positions vs prototype at 1920×1080 and 1366×768; 50/50 pairs; no horizontal overflow.

### 159 — Solid catalogue bar fills *(DV2-3D, Ready)*

- **Units:** `ui/charts/managedChartV2Figure.ts` → `barTrace`: drop the `marker.pattern` object so each bar is an opaque solid fill of `series.style.color`.
- **Constraints:** do not change colour mapping (`entitySeriesStyle`/`yearSeriesStyle`/`segmentSeriesStyle`), the A–E catalogues, `Others` grey (`palette.others`), source-category semantics or `insideTextColor` contrast. Do not touch legacy V1 bar styling or G11 markers.
- **Tests — existing assertions that change:** none negatively; add assertions. (`managedChartConversion.test.ts` asserts `marker.color` presence but not `marker.pattern`.)
- **New figure/trace tests:** every bar trace has no `marker.pattern` (or `pattern.shape` absent) while keeping its catalogue colour; unknown source category also solid; a repeated colour slot beyond ten entities; all five palettes; neutral `Others`; distinct year/channel semantics; coordinates/order/values/hover unchanged. Extend `managedChartConversion.test.ts` and `managedChartExportRenderer.test.ts`.
- **Codex-owned:** actual SVG/PNG/PDF fills for G01–G10 in the captured responses and the reference-shaped fixture.

### 160 — Readable legends + aligned paired rows *(DV2-3D, Ready)*

- **Units:**
  - `ui/charts/managedChartV2Figure.ts` → `rightLegendHeight`: replace the trace-count-only `max(minimum, 80 + lines*19)` with a small deterministic geometry calculation that reserves legend area from wrapped names, selected typography and plot geometry; grow chart height within existing bounds (never shrink fonts or hide entries).
  - `managedChartV2Figure.ts` → `marketStack`, `comparableBars`, `profileStack`: give paired horizontal structure charts the same group-label wrap/gutter policy and row pitch so corresponding entities align; horizontal legends wrap only **above** the plot, clear of bars/titles/toolbar.
- **Constraints:** preserve G05 absolute bar lengths + Av rail, 100-percent widths elsewhere, declared rank and `Others` position, G01/G02/G04 legend order = stack order, G03 years above, G10 server channel order; no UI sort/recalc. Do not deduplicate the deliberately independent `GUTTER_ROOM_PX`/`AVERAGE_CHARACTER_EM` copies in the test (audit 155-161 §8.2).
- **Tests — existing assertions that change:** `managedChartConversion.test.ts` legend-orientation assertions remain; add height/reservation assertions (there is no height/scroll assertion today).
- **New figure tests:** a **long multiline legend case that fails the prior `80+lines*19` rule**; the reserved height exceeds the previous rule; paired G05/G06 row pitch equal.
- **Codex-owned (explicitly):** actual rendered legend and bar rectangles at 1920/1366 and in exported images; **no source `orientation`/height/anchor assertion substitutes for this** (A4). Technical ceilings are respected with explicit refusal, never a population cap.

### 161 — G11 bottom-X / rotated left-Y captions from measure metadata *(DV2-3D, Ready)*

- **Units:**
  - `ui/charts/managedChartV2Figure.ts` → `scatterCaptions` (+ its `profileScatterFigure` call site): X becomes exactly `'Количество недель в эфире'` at bottom-centre; Y becomes a rotated (`textangle`) left-side AWW caption showing the selected measure's display **unit when known**, positioned at the figure's left edge. Reserve caption bands outside tick/point text; keep exterior numeric rails and the true mean-crossing axes; no threshold shapes, no second year.
  - `ui/charts/managedChartV2Figure.ts` → caption-copy constants (`SCATTER_X_CAPTION` / `SCATTER_Y_CAPTION`): move copy to the product presentation location (see below), not hard-coded source fields/TRPs.
  - `ui/charts/managedChartPalette.ts` → `ManagedV2FigureInput`: add an **optional** `measureLabel` field.
  - `ui/managed/ManagedDashboardView.tsx` → `figureInput`: derive `measureLabel` from `market.context.measures.selected_label`.
  - `model/managedDashboardExport.ts` → `figureFor`: forward the label.
  - `ui/managed/managedDashboardExportSnapshot.ts` → the `snapshot.figureInput` builder: forward `snapshot.labels.measure` (the **label**, not `snapshot.metadata.rating_type`).
  - `ui/managed/theissV2Presentation.json`: new caption copy.
- **Constraints:** old callers without the optional label fall back to a unit-less AWW; preserve point coordinates/centres/selected year/hover/markers; no API or serialized snapshot schema change.
- **Tests — existing assertions that change:** `managedChartConversion.test.ts` "marked native scatter axes" and "G11 point text" assertions pinned to `'Weeks on air'`/`'AWW'` paper annotations and the caption/margin geometry must be updated to the new text/rotation/placement; `ManagedChartRenderer.test.tsx:680-741` V2 scatter caption passthrough updated. `ManagedChartRenderer.test.tsx:232-414` is the **V1** path — it must stay green and must not be rewritten (A3).
- **New tests:** exact X caption present bottom-centre; Y caption rotated and left-anchored; the selected label travels through **both** typography profiles and through `figureFor`/snapshot label; legacy caller without the label still renders; centre, zero/null, rails and hover assertions intact.
- **Codex-owned:** production Plotly and the real G11 PNG/PDF showing the captions at 1920/1366/390 without overlap; truthful TVR/TRPs label.

### 162 — Logical figure viewports *(DV2-3D, Ready)*

- **Units:**
  - `ui/charts/managedChartFigureType.ts`: define a small `readonly { width: number; height: number }` logical-viewport type (logical CSS px) beside the existing figure types.
  - `ui/charts/managedChartPalette.ts` → `ManagedV2FigureInput`: add it as an **optional** field.
  - `ui/charts/ManagedChartRenderer.tsx`: a small `ResizeObserver` adapter observing the plot host that supplies the **actual content width** (not `window.innerWidth`) and the declared logical figure height; ignore zero/non-finite measurements, deduplicate unchanged sizes, disconnect on unmount; keep the shared Plotly wrapper and legacy behaviour.
  - `model/managedDashboardExport.ts` → `figureFor`: supply the actual logical viewport used by the render request, **before scale 2** (not `devicePixelRatio`, not decoded px, not React state).
- **Constraints:** keep the field optional so the three existing `ManagedV2FigureInput` construction sites compile unchanged; do **not** change the serialized snapshot (`ManagedExportSnapshotV1`). One observer per card (audit 162-165 §8). Dimensions only — no collision placement (163) and no per-chart export sizing (164).
- **Tests — existing assertions that change:** none required; conversion output without the viewport must stay byte-identical.
- **New tests:** zero/non-finite measurement ignored (no figure mutation/allocation); duplicate sizes deduplicated; observer disconnected on unmount; headless export asserts the **same** logical width/height passed to the render port for PNG (960×540) and PDF (1600×650), independent of `devicePixelRatio`/browser viewport; legacy caller omitting the field keeps `{960,540}`; "a resize issues zero analytical API requests and no authority/generation change" (query key unchanged). Extend `ManagedChartRenderer.test.tsx` and `managedDashboardExport.test.ts`.
- **Codex-owned:** production `ResizeObserver` delivery on real resize.

### 163 — Collision-free G11 labels *(DV2-3D, Blocked on 155/161/162)*

- **Units:**
  - **New** `ui/charts/managedScatterLabels.ts`: one deterministic pure helper (callable outside React) taking real point positions/identities, full wrapped labels, the measured logical plot rectangle, marker size, reserved caption bands and selected typography; returns annotation offsets / short leader lines **only**.
  - `ui/charts/managedChartV2Figure.ts` → `profileScatterGeometry`, `profileScatterFigure`: feed the measured plot rectangle; render full labels as Plotly text annotations with neutral leader lines where displaced.
  - `ui/charts/managedChartConversion.ts`: add a typed presentation-limit outcome to `ManagedChartPresentationState` and its `stateMessage` mapping; route it through the existing visible state/refusal boundary.
- **Constraints:** preserve marker coordinates/order, `customdata`, native hover, axes, centres and rail registration byte-for-byte; coincident points stay coincident with separate identity; no data jitter, top-N cap, truncation or silent deletion; no stochastic solver, no external package.
- **Tests — existing assertions that change:** `managedChartConversion.test.ts` point-text/placement assertions (shared with 161) may need to accommodate annotation-rendered labels rather than per-point `textposition`.
- **New helper tests:** collision fixture demonstrating the previous `pointTextPosition` overlaps (failing-on-old baseline); determinism (identical input ⇒ identical offsets/leaders); no coordinate change across `x`/`y`/order/`customdata`/`hovertemplate`/axes/centres; bounds (≤64 candidates/label, ≤100000 comparisons/attempt, ≤8 height attempts, finite failure at the bound); full identity preserved; both typography profiles (screen and PDF px) valid; typed outcome distinct from `output_limit`. New `managedScatterLabels.test.ts` + `managedChartConversion.test.ts` extensions.
- **Codex-owned:** actual rendered label/marker/caption rectangles at 1920/1366/390 and in PNG/PDF; every full point name present and readable.

### 165 — Content export geometry plan *(DV2-4, Blocked on 160/162/163)*

- **Units:**
  - **New** `model/managedExportRenderPlan.ts`: one **immutable pure plan** carrying compiled figures, each logical width/height, typography, scale and cumulative resource estimates; planning, admission, render requests and PDF placement all consume the same plan.
  - Add an additive optional sizing policy **`fixed | content`**; omission/`fixed` retains the existing explicit-viewport contract.
  - `model/managedDashboardExport.ts`: export the existing pure figure compiler, or move that focused helper into the new module **without changing job execution**.
  - `model/managedDashboardPdfPlan.ts`: reuse the existing fit/floor checks rather than duplicating them (does not raise caps).
- **Constraints:** content mode is opt-in and callable without React; never above the caller's default width or the existing maximum; keep scale 2 and the existing limits unchanged; no new npm package, settings service, generic layout engine or snapshot revision.
- **Tests — existing assertions that change:** none; add a new `managedExportRenderPlan.test.ts`.
- **New tests:** the measured **54,086,400 px** naive plan is refused at width 1600 under the **48,000,000** cap; a feasible candidate ≤1419 px is selected with unchanged caps/typography floor/values/full labels; width-dependent wrapping/height growth (recompiled geometry differs per candidate); finite candidate exhaustion (≤8 ⇒ typed refusal, no partial artifact); per-image/aggregate/memory refusal **before any render** (render port never called); immutability (frozen geometry, actual figure dimensions not duplicated constants); fixed-mode backward compatibility reproduces `{1600,650}`; mixed drawable/status and all-status documents without division by zero. Use the captured full-response fixture or a geometry-identical private equivalent.
- **Codex-owned:** consumption of the accepted plan's exact frame geometry (164 wires it).

### 164 — Export geometry + single titles *(DV2-4, Blocked on 165)*

- **Units:**
  - `model/managedDashboardExport.ts` → `figureFor`, `renderImage`, export admission: consume 165's accepted plan for admission estimates, actual render-request width/height, viewport-aware label placement and PDF placement — the **same** planned per-chart geometry in all four; opt the dashboard PNG/PDF actions into content mode; suppress the in-figure title for the PDF only.
  - `ui/managed/managedDashboardPdfPlan.ts` → `managedDashboardPdfGeometry`: derive per-chart geometry from the plan instead of the fixed `MANAGED_PDF_VIEWPORT` for every chart.
  - `ui/managed/useManagedChartPngAction.ts`, `ui/managed/managedDashboardPdf.ts`: pass the content-mode opt-in / starting envelopes.
  - Update the existing capability inventory doc where the described sizing policy changes.
- **Constraints:** one title owner per output — standalone PNG keeps its raster title, dashboard PDF page caption owns the title and the in-figure title is suppressed, UI card keeps its single title; treat current viewport values as content-mode starting envelopes, not unconditional height overrides; keep 9 pt floor, scale 2, cumulative pixel/memory/byte budgets, 24-page cap, deadlines, one active job, snapshot/binding lifetime, authority fences; preserve pairs when measured geometry fits, else split in order or return a truthful typed refusal (never force-fit/crop or lower the floor); inspection metadata stays derived from captured inputs + planned geometry.
- **Tests — existing assertions that change:** `managedDashboardExport.test.ts`, `managedDashboardPdfPlan.test.ts`, `managedDashboardPdfTypography.test.ts` updated where they pin the fixed viewport / duplicated default constants; preserve negative deadline/authority/snapshot tests.
- **New tests:** one PDF title per chart (page caption present, in-figure title suppressed) with standalone PNG title ownership unchanged; a dense profile/scatter for which the plan height is greater and planned == rendered dimensions; refusal before allocation when actual geometry exceeds existing bounds; small reference-shaped fixture retains chart pairs/order when they fit (legitimate measured split still allowed).
- **Codex-owned:** actual G01/G05/G10/G11 PNGs and the full dashboard PDF rasterized and compared with the reference; exact frames/fonts/geometry. No parser-only or unit-only release claim.

---

## 11. Exact verification commands

Run from the repo root (Windows 11, PowerShell 7+). Host-native; no Docker or backend needed for these frontend-only tasks.

**Focused unit suites (Vitest, chosen per task):**

```powershell
# 155, 159, 161, 163 (figure/trace/caption/label contracts)
npm --prefix frontend run test -- src/features/dashboards/ui/charts/managedChartConversion.test.ts

# 163 (new pure helper)
npm --prefix frontend run test -- src/features/dashboards/ui/charts/managedScatterLabels.test.ts

# 155, 159, 161 (export-renderer figure passthrough)
npm --prefix frontend run test -- src/features/dashboards/ui/charts/managedChartExportRenderer.test.ts

# 155, 160, 162 (renderer)
npm --prefix frontend run test -- src/features/dashboards/ui/charts/ManagedChartRenderer.test.tsx

# 156, 157 (filters)
npm --prefix frontend run test -- src/features/dashboards/__tests__/ManagedDashboardFilters.test.tsx

# 158 (view / layout / card)
npm --prefix frontend run test -- src/features/dashboards/__tests__/ManagedDashboardLayout.test.tsx src/features/dashboards/__tests__/ManagedChartCard.test.tsx src/features/dashboards/__tests__/ManagedDashboardView.test.tsx

# 162 (export-command viewport capture)
npm --prefix frontend run test -- src/features/dashboards/model/managedDashboardExport.test.ts

# 165 (new pure plan)
npm --prefix frontend run test -- src/features/dashboards/model/managedExportRenderPlan.test.ts

# 164 (export / pdf plan / pdf typography)
npm --prefix frontend run test -- src/features/dashboards/model/managedDashboardExport.test.ts src/features/dashboards/model/managedDashboardPdfPlan.test.ts src/features/dashboards/ui/managed/managedDashboardPdfTypography.test.ts
```

**Canonical runners and static gates:**

```powershell
.\Makefile.ps1 fe-test     # full vitest suite (equivalent to running all files above together)
.\Makefile.ps1 fe-lint     # eslint
.\Makefile.ps1 fe-install  # first-time only, if node_modules is missing

# production typecheck + build (the tasks' "lint and production build/typecheck")
npm --prefix frontend run build   # tsc -b && vite build
```

**Non-goals:** do not rerun backend suites, `.\Makefile.ps1 test`, or the 35-member import for these visual changes. The Docker test stack is not required.

**Codex-owned (not runnable as a unit gate):** actual production renders at 1920×1080, 1366×768 and 390 px, plus real PNG/PDF downloads. An attributable read-only replay can establish presentation behavior; it must not be described as fresh API/calculation acceptance.

---

## 12. Decisions P1–P7 (resolved and recorded)

**P1 — Legend reservation contract that survives Plotly runtime anchor coercion (160).**
The contract is a **content-derived minimum height**, not a requested anchor: `rightLegendHeight` returns `max(existing minimum, wrappedLegendHeight(names, typography) + plotBandHeader)` where `wrappedLegendHeight` is computed from the wrapped names at the selected typography, and the returned height only ever **grows** the figure. The requested `legend` `x`/`y`/`orientation` stays as a hint but is **not** the contract, because Plotly coerces `TOP_LEGEND` (`y:1.02`, `yanchor:'bottom'`) to a rendered `y:1, yanchor:top`. Verification of the rendered boxes is **Codex-owned** (real Plotly rectangles: `_height ≤ _maxHeight`, no internal scroll, all items visible). The unit suite verifies only the **reservation policy** (the computed reservation exceeds the old `80+lines*19` for a long multiline case, and paired stacks share one pitch); it must **not** assert a source `orientation`/anchor. This satisfies audit A4.

**P2 — Pure label-placement helper: public signature, bounds, typed outcome, screen/export sharing (163).**
Public signature (new `managedScatterLabels.ts`, pure, no framework): a single exported function taking an input object — real points (position + identity + full wrapped label), the measured logical plot rectangle, marker size, the reserved caption bands, and the selected typography — and returning per-label annotations (offset + optional short leader line) plus a typed outcome. It returns **offsets/leader lines only, never analytical coordinates**. Bounds are constants declared in the helper: **≤64 candidate offsets per label**, **≤100000 rectangle comparisons per attempt**, **≤8 height attempts** within the existing ceiling. On budget exhaustion it returns a typed presentation-limit outcome (added to `ManagedChartPresentationState`, mapped in `stateMessage`, **not** `output_limit`, which carries a true row count). Screen and export share it with **no new framework**: both call the same pure function from `profileScatterFigure` — the screen through the 162 viewport adapter, export through the 162 logical viewport at `figureFor` — so placement logic is identical and only the measured rectangle differs.

**P3 — Content export plan type, policy, candidates, reduction, predicate, refusal (165).**
One **immutable** plan type (new `model/managedExportRenderPlan.ts`) carrying compiled figures, each logical `{width,height}`, typography, `scale`, chosen `widthCandidates` (the list actually searched), and cumulative resource estimates. Sizing policy is additive optional **`fixed | content`**; omission/`fixed` reproduces today's explicit-viewport behaviour. Content mode tries **≤8 descending common width candidates**, never above the caller's default or the existing max, recompiling full figure geometry at each candidate; the **initial reduction** is `floor(48_000_000 / (4 * 8451)) = 1419` px, subsequent candidates are descending integer reductions. The **acceptance predicate** requires all of: image cap (`width*height*scale² ≤ maxDecodedPixelsPerImage`), cumulative job cap (`Σ ≤ maxDecodedPixelsPerJob`), working-memory estimate, complete-label/layout geometry, and, for PDF only, the existing post-fit **9 pt** floor through the complete real page planner. PNG must not inherit a physical PDF font-floor constraint. If none fit, return the existing **typed refusal** (`missing_geometry|invalid_geometry|chart_label_floor|content_overflow|page_limit`) plus measured evidence — never raise caps/floor, never manufacture a passing plan.

**P4 — Single title ownership, content opt-in, plan reuse (164).**
One title owner per output: **standalone PNG** keeps its raster title; **dashboard PDF** keeps the page caption and suppresses the in-figure title, reserving no redundant title band; **UI card** keeps its single title (`showTitle={false}`). The dashboard actions **opt in** to `content` (omitted/`fixed` callers unchanged), treating the current viewport values as content-mode **starting envelopes**. The **same** planned per-chart geometry is reused across admission estimates, render-request width/height, viewport-aware label placement and PDF placement.

**P5 — Optional viewport type, legacy compatibility, ResizeObserver adapter, export seam (162).**
Add a small `readonly { width: number; height: number }` logical-viewport type beside the figure types and an **optional** `viewport` field on `ManagedV2FigureInput`; legacy/headless callers omitting it keep current behaviour and the serialized snapshot is unchanged. The screen adapter is one `ResizeObserver` per card supplying the **actual content width** and declared logical height, ignoring zero/non-finite, deduplicating, disconnecting on unmount. The **export seam** supplies the **actual logical viewport used by the render request, before scale 2**, at `figureFor` (not `devicePixelRatio`, not decoded px).

**P6 — Shared-file edit order and hunk/function ownership (which task owns which unit).**
No concurrent edits; strict ascending order per file. `ManagedDashboardFilters.tsx`: 156 owns `MultiSelectControl` + the V2 branch of `ManagedFilterControl`; 157 owns `CivilRangeControl`; 158 owns the secondary-row/panel area (`ManagedDashboardFilters`, `headerExtra` tail) plus the shell/layout/card. `managedChartV2Figure.ts`: 155 owns `profileScatterFigure`'s marker block + one size constant; 159 owns `barTrace`'s `marker`; 161 owns `scatterCaptions` + its `profileScatterFigure` call site + the caption-copy constants; 160 owns `rightLegendHeight`, `marketStack`, `comparableBars`, `profileStack`; 163 owns `profileScatterGeometry`/`profileScatterFigure`'s label rendering + the new helper. `managedChartPalette.ts`: 161 adds `measureLabel`, then 162 adds `viewport`. `managedChartConversion.ts`: 161 uses existing state; 163 adds the typed outcome. `managedDashboardExport.ts`: 161 (`figureFor` label) → 162 (`figureFor` viewport) → 165 (compiler extraction) → 164 (`figureFor`/`renderImage`/admission). `managedDashboardPdfPlan.ts`: 165 reuse → 164 wire.

**P7 — Evidence ownership per task (implementor vs Codex).**
Implementor proves locally: 155 scalar marker + invariance; 156 closed-field parity + open-surface search/page/retry + keyboard; 157 `dd.MM.yyyy`/no-UTC + default-hint-no-commit + honest unset; 158 year-at-trailing-edge + warnings-visible-behind-affordance + responsive padding; 159 no-`marker.pattern` + colour identity across categories/palettes/Others; 160 reservation-policy + paired pitch + long-multiline case; 161 exact X text + rotated left Y + label through both profiles/export; 162 zero/dedupe/unmount + export-port dims + zero-API-on-resize; 163 collision-fixture-overlap-on-old + determinism + bounds + no-coordinate-change + typed outcome; 165 naive-refusal/feasible-plan/candidate-exhaustion/pre-render-refusal/immutability/fixed-compat; 164 one-PDF-title + planned==rendered + refusal-before-allocation + pair preservation. Codex must consume visually and may not be replaced by unit tests: real Plotly rectangles/anchors at 1920/1366/390, SVG/PNG/PDF fills, real resize delivery, palette-switch request counts, real G11 PNG/PDF, and the full dashboard PDF.

---

*Original planning detail authored 2026-11-22. Current status synchronized by Codex after review at `b74397e0`; Plan 60 and task review annotations govern the reopened work.*

---

# Reopened repair batch (review at `b74397e0`)

*Appended 2026-11-22 by the Planner. Prior sections above are unchanged. **Authority for this batch:** `.ai/plans/codex/60-dashboard-design-batch-review.md` (read fully). **Audits consumed:** `.ai/tmp/audit-156-161-repair.md`, `.ai/tmp/audit-162-165-repair.md` (read fully). The original plan's repair contracts remain in force except where a repair contract below is more specific. English only, no line numbers — all anchors are symbols, modules, contracts and files.*

## R1. Status

- **MVP acceptance: 11/16 (68.75%).** No visual or final gate closes in this batch.
- **Accepted at `b74397e0`:** 155 (marker styling — uniform active-palette first-colour circles, size 16, A–E values, native hover; note: marker styling only, not label placement), 157 (single outlined 40 px period field, persistent label, truthful civil-date range, calendar affordance, keyboard open/cancel no query), 159 (opaque solid fills against the unchanged exact catalogues; Others grey/identity preserved).
- **Reopened with repair contracts:** 156, 158, 160, 161, 162, 163, 165, 164.
- **Not re-run / out of scope:** backend, installation, sizing and publication acceptance is unaffected. The unrelated TQ-03 branch still needs a hosted runner + representative mapped PR.
- **Reuse these eight task IDs.** No new task is created; no backend or import rerun is needed. File ownership is not an invented product dependency, but edits to one file must not interleave.

## R2. Execution order and dependencies

Order (one implementor at a time, `kilo/rules/commands.md`):

```
156 → 158 → 160 → 161 → 162 → 163 → 165 → 164
```

- **166** is not a task; the eight IDs above are the whole batch.
- True product dependencies: `163 ← {155, 161, 162}`, `165 ← {160, 162, 163}`, `164 ← 165`. `156`, `158`, `160`, `161`, `162` are implementable now.
- `155` is accepted and consumed as-is by 163 (no repair).

### Shared-file matrix (serialise — never concurrent)

| File | 156 | 158 | 160 | 161 | 162 | 163 | 165 | 164 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `managedChartV2Figure.ts` | | | ● | ● | ● | ● | | |
| `ManagedDashboardView.tsx` | | ● | ● | ● | | | | |
| `ManagedDashboardFilters.tsx` | ● | ● | | | | | | |
| `ManagedV2MultiSelect.tsx` | ● | | | | | | | |
| `ManagedChartCard.tsx` | | ● | | | | | | |
| `ManagedDashboardLayout.tsx` | | ● | ● | | | | | |
| `managedChartPalette.ts` | | | ● | ● | ● | | | |
| `theissV2Presentation.json` | | | | ● | | | | |
| `managedChartConversion.ts` | | | | | ● | ● | | |
| `managedExportRenderPlan.ts` | | | | | | | ● | ● |
| `managedDashboardExport.ts` | | | | | ● | | ● | ● |
| `managedDashboardPdfPlan.ts` (model + ui) | | | | | | | ● | ● |
| `useManagedChartPngAction.ts` | | | | | | | | ● |

Concrete serialisation requirements (from the audits):

- `managedChartV2Figure.ts`: **160 → 161 → 162/163** strictly ascending; `162` changes the shared `figure()` builder that 160/161 also touch, so 160 and 161 must land first.
- `ManagedDashboardView.tsx`: **158 → 160 → 161** (158 owns padding, 160 forwards paired geometry, 161 forwards the measure label).
- `managedDashboardExport.ts`: **162 → 165 → 164**. 165's policy-leaf extraction edits this file's imports; 164 consumes 165's stable plan.
- `managedExportRenderPlan.ts`: **165 → 164** (165 authors it, 164 wires it).
- **162 must land before 163** (163's per-candidate reprojection needs 162 preserving discovered height). **163 before 165** (`recompute` reads real `layout.height` + `presentationLimit`). **165 before 164** (plan module + re-export shim stable first).

## R3. Per-task repair units (semantic anchors; exact fixes from the audits)

### R156 — compact multiselect repair *(ready)*

- **Units:** `ui/managed/ManagedV2MultiSelect.tsx` — `managedMultiselectSummary`, the `renderValue` branch, the `InputLabel`, the search `htmlInput` key handler; `ui/managed/ManagedDashboardFilters.tsx` → the `ManagedFilterControl` MULTISELECT branch (pass resolved selection labels) and the legacy focus-reconciliation pattern in `MultiSelectControl` (port the `useLayoutEffect` + `onFocusCapture`/`onBlurCapture`); `managedDashboardLayoutState.ts` → `resolveV2DashboardPresentation` / `labelFor` (the accepted label seam).
- **Fixes:**
  1. **Label shrink/placeholder:** mark the `InputLabel` shrunk (`shrink`) **or** add a hidden placeholder `MenuItem value=""` so MUI notches naturally (mirror the accepted `SelectControl`, which already uses `shrink`). Render `renderValue` as a single **inline, non-block** value line occupying the input line (keep `title={fullText}` and `textOverflow:'ellipsis'`); drop the block `<Box>` layout. Do **not** remove `multiple`/`displayEmpty`.
  2. **Key handler:** stop propagation for navigation/typing keys only; let `Escape` (and other MUI-owned close/navigation intents) through — or handle `Escape` explicitly by closing (`setOpen(false)`) and returning focus to the `Select` input. Do not swallow `ArrowUp`/`ArrowDown`/`Enter`. Add focus-return/reconciliation on close and when a paged/refreshed page removes the focused candidate.
  3. **Friendly labels across paging:** resolve each selected value's label from accepted option/selection metadata (committed `optionPages` + label captured at selection time), threaded into `ManagedV2MultiSelect` as `selectedLabels`; never emit a raw typed ID in the visible summary. When a label is genuinely unresolvable under the **current controller authority**, show an honest unresolved display (bounded placeholder, raw ID kept internally only). On authority/session change, drop previously captured labels so a stale label never crosses authorities. IDs and `onChange` semantics unchanged; no new endpoint.
- **Tests:** rewrite the two assertions that currently encode raw-ID behaviour (friendly label for a resolvable off-page value; honest non-ID display otherwise); add a shrunk-label/value non-overlap assertion (empty + populated) and an Escape-**from-search**-closes + focus-returns case; add paging-keeps-focus and authority-change-clears-labels. Codex/browser-owned: real 1920/1366/390 control rendering, visual overlap, real keyboard operation.

### R158 — spacing / card chrome repair *(ready)*

- **Units:** `ui/managed/ManagedDashboardView.tsx` → `ManagedV2DashboardView` shell padding; `ui/managed/ManagedChartCard.tsx` → the title/action `Stack` and the separate detail row.
- **Fixes:**
  1. **Padding (original criterion; plan-58 supersession rejected):** the responsive policy must yield **≤16 px at 1366** and **20–24 px at 1920** (e.g. `p: { xs: 2, md: 2.5, xl: 3 }`). The old `{ xs: 2, md: 3 }` gives 24 px at 1366 and is wrong. Keep narrow layout free of horizontal overflow.
  2. **Detail affordance into the compact title/action row:** move the info toggle out of its dedicated full-width row and into the title/action `Stack` beside the PNG `IconButton` and state chip. Keep `aria-expanded`/`aria-controls`/`aria-label` + `Tooltip` (`SCOPE_DETAILS_LABEL`), the same mounted-on-expand details `<section>` content, and **visible warnings outside the disclosure** (metric-coverage chip, observed-zero note, `OUTPUT_LIMIT` row, state chip, PNG message).
- **Preserve:** filter-first shell, ancillary actions left / palette right on the secondary row, right-aligned shared year control, 50/50 paired grid, no redundant dashboard title.
- **Tests:** assert padding against the **original** requirement (1366 ≤16 px, 1920 20–24 px), not the delivered `{xs:2,md:3}`; assert the detail toggle is inside the title/action row while accessible details + warning tests remain. Codex/browser-owned: prototype vs production hierarchy at 1920/1366/390.

### R 160 — readable legends / paired-row repair *(ready)*

- **Units:** `ui/charts/managedChartV2Figure.ts` → `profileStack`, `horizontalLabelGutter`, `horizontalPlotHeight`, `topLegendMargin`, `rightLegendHeight`, `MAX_LEGEND_HEIGHT_PX`, `categoricalAxis`/`wrapPlotlyLabel`/`estimatedLineWidth`, `durationRail`; companions `ManagedDashboardLayout.tsx`, `ManagedDashboardView.tsx` (forward paired geometry via `renderChart`), `ManagedChartRenderer.tsx`, `managedChartPalette.ts` (typed rendering geometry only).
- **Fixes (share at the existing paired boundary):**
  1. **Shared gutter:** both figures of a horizontally-paired structure section reserve the **same** left gutter, computed from the widest wrapped line of the pair (max over both charts' group labels at the pair's wrap policy) — not each figure's own ticktext. G05's narrower `G05_LINE_LENGTH` wrap still reserves from the shared gutter so the pair shares a left origin, while G05's own tick column keeps its narrow wrap.
  2. **Shared top band:** one reserved top band for the pair (max of both members' legend reservations), used as **both** members' `margin.t` and height growth, so no member double-counts its own rows.
  3. **Shared row pitch:** keep `HORIZONTAL_ROW_PITCH_PX` shared so corresponding entity baselines align.
  4. **Wrap from available width + typography:** keep `wrapPlotlyLabel` length derived from available width and typography (`estimatedLineWidth`, `AVERAGE_CHARACTER_EM`, `GUTTER_ROOM_PX`) so a longer translated label or renamed entity widens the shared gutter rather than clipping; do not replace varied real content with a universal fixed wrap or hard-coded source labels.
  5. **Explicit typed limitation at the 1200 px ceiling:** when the shared reservation hits `MAX_LEGEND_HEIGHT_PX`, return a measured typed presentation/export limitation — never a silent clamp/clip/hidden item.
- **Preserve:** G05 absolute bar lengths + Av rail (`x:1.025`, `margin.r 96`, `durationRail`), 100-percent widths on share profiles, declared rank and Others position, G01/G02/G04 top-to-bottom legend order = stack order, G03 years above, G10 channels in server order.
- **Tests:** replace the trivial identical-group paired case with the **asymmetric** real pair (duration vs ad-type) asserting **rendered row baselines and gutters** (real pair geometry from `convertManagedChart`), not a single-chart formula; add a differing-legend-line pair asserting the shared top band and 0 px row delta; add a technical-bound case asserting a typed limitation instead of silent clamping. Keep legend order/Others/Av-rail tests. Codex/browser-owned: actual Plotly legend/bar rectangles, G05/G06 and G07/G08 baseline alignment, screen/PDF + exported images.

### R161 — scatter caption repair *(ready)*

- **Units:** `ui/charts/managedChartV2Figure.ts` → `scatterCaptions`, the band constants, `profileScatter` margin/annotations, `scatterYCaption`/`scatterCopy`/`FALLBACK_SCATTER_CAPTIONS`; `managedChartPalette.ts` `ManagedV2FigureInput.measureLabel`/`captions` (unchanged); `ManagedDashboardView.tsx` label forwarding; `managedDashboardExport.ts` `figureFor` snapshot-label path (unchanged); `theissV2Presentation.json` captions.
- **Fix:** vertically centre the rotated Y caption in its left band — `y: 0.5` (paper), keep `textangle:'-90'` and `xanchor:'left'`, change `yanchor` from `'bottom'` to `'middle'`, keep the into-band `xshift`. Compute the band and anchor from the selected typography (`type.labelPx`) so the single shared `scatterCaptions(type, ...)` produces the centred anchor for **both** screen and PDF profiles and on narrow screens; keep the reserved left band (`SCATTER_LEFT_BAND_PX`) beside the exterior tick rail so centring never pushes the caption into the rail numbers; a longer translated/full selected-measure name must fit the band or trigger the same honest limitation policy as 160.
- **Preserve:** X copy `'Количество недель в эфире'` and its centring; the selected display-unit path (`measureLabel` from accepted metadata — screen `marketQuery.data.context.measures.selected_label`, export `snapshot.metadata.labels.measure`); real mean-crossing native axes (`freeAxis`) and exterior tick rails (`railAxis`); analytics/centres/hover/markers; the left band; the per-field resource copy + `FALLBACK_SCATTER_CAPTIONS` (`'AWW'` for legacy callers).
- **Tests:** change the caption tests asserting `y:1, yanchor:'bottom'` to the centred anchor (`y:0.5`, `yanchor:'middle'`, `textangle:'-90'`); add a position-vs-actual-plot-rectangle assertion for both typography profiles and a long-name narrow-screen no-collision case; keep label-vs-id and fallback `'AWW'` tests. Codex/browser-owned: rendered caption position at 1920/1366/390 and in the real G11 PNG/PDF (a `layout.annotations` assertion is not visual acceptance).

### R 162 — logical viewport repair *(ready)*

- **Units:** `ui/charts/managedChartV2Figure.ts` → `figure()` and `validViewport`; `ui/charts/ManagedChartRenderer.tsx` (`useLogicalViewport` — lifecycle unchanged); `model/managedDashboardExport.ts` `figureFor`; `managedChartPalette.ts` `ManagedV2FigureInput.viewport`.
- **Fix:** split the conflated input into **intrinsic content-size discovery** vs **an explicit final render frame**. `viewport.width` is authoritative (sets `layout.width`, never height); when the caller did not pin a final frame, the spread must emit `{width}` only so `...layout`'s computed content height survives. Only a caller explicitly authoring a final frame (`frame:'final'` discriminator, or a supplied `height`) overrides `layout.height` exactly. Apply the frame **before** `...layout`. Thread the discriminator through `figureFor`: a `sizing:'fixed'` caller keeps the exact explicit dimensions byte-for-byte; a content caller passes width only so height is discovered. A failed content fit stays a failure — no unconditional height overwrite may turn it into a passing plan.
- **Preserve:** `useLogicalViewport` zero/non-finite filtering, dedupe and unmount disconnect unchanged; fixed-caller exact dimensions.
- **Tests:** keep the fixed-caller "renders one figure at the fixed logical size and scale 2" assertion (540); add a content case where the figure's height grows above the envelope and equals the render-request height; add a width-only resize case (width changes, height not clamped), a zero-size allocation-nothing case, an unmount-disconnect case, and a **negative control** (a figure needing >650 must not be forced to 650 by a measured viewport). Seams: real `figureFor` + real `convertManagedV2Figure` + real render port. Browser resize delivery stays Codex-owned.

### R 163 — scatter label placement repair *(ready after 155/161/162)*

- **Units:** `ui/charts/managedScatterLabels.ts` (`placeScatterLabels`, `attempt`, `labelAnnotation`/`leaderAnnotation`); `ui/charts/managedChartV2Figure.ts` (`profileScatterFigure` frame/projection, `scatterHeight`); `ui/charts/managedChartConversion.ts` (typed presentation-limit outcome).
- **Fixes:**
  1. **Exclude every marker, including the point's own:** drop the `marker.point !== point` filter — obstacle set = `reserved ∪ allMarkers ∪ acceptedLabels`.
  2. **Reproject per candidate frame:** when the helper grows `plot.height`, recompute the point `x/y` and reserved bands for that candidate height before testing rectangles (an `reproject(height)` callback or a caller loop mirroring the helper's height schedule). The **accepted final frame/height** must be the single frame used consistently for normalised annotations *and* the compiled figure layout — one frame, not three.
  3. **Coherent leader endpoints:** emit leaders in a single coordinate system (helper returns `leader.from`/`to` as absolute plot pixels: marker edge → label edge); `leaderAnnotation` divides each by the accepted frame — never adds a display delta to a paper-pixel origin.
  4. **Finite bounds preserved:** ≤64 candidates/label, ≤100000 comparisons/attempt, ≤8 height attempts (`LABEL_CANDIDATE_LIMIT`, `LABEL_COMPARISON_LIMIT`, `LABEL_HEIGHT_ATTEMPT_LIMIT`).
  5. **Ordinary-fixture fit:** the ordinary 30-point@390 fixture must place **all 30 labels** (re-derive `MANAGED_SCATTER_DEFAULT_WIDTH_PX` and `G11_MIN_GROWTH_CEILING_PX` against the real 390 content width so it fits) — otherwise return **measured evidence** to Codex, never a layout-limit banner as success. No jitter, no entity dropping, no value change.
- **Preserve:** marker coordinates/order, `customdata`/native hover, axes, centres, rail registration; coincident points stay coincident with separate identity.
- **Tests:** add negative controls killing (a) own-marker exclusion (a zero-offset label still must not intersect its own marker) and (b) stale-frame geometry (a grown-height attempt must reproject points; final rects lie inside the *final* plot and clear of *all* markers); keep the genuinely-tiny-frame `label_layout_limit` cases but add the **ordinary** 30-point@390 case reaching `{kind:'ready'}` with all 30 labels; assert leaders are text-less `arrowhead:0` segments sharing one reference. Seams: real `placeScatterLabels` + real `profileScatterFigure` + real marker geometry. Browser box measurement stays Codex-owned.

### R 165 — content export plan repair *(ready after 160/162/163)*

- **Units:** `model/managedExportRenderPlan.ts` (`planManagedExportRender`, the empty-document branch, `planned()` deep-clone/freeze); new dependency-free policy leaf `model/managedExportGeometryPolicy.ts`; `model/managedDashboardExport.ts` re-export shim; `model/managedDashboardPdfPlan.ts` (reuse fit/floor checks).
- **Fixes:**
  1. **Validate every path:** the empty branch must run `constraintOf(defaultWidth, [], metadataBytes, pages)` + the buffer check and return a **typed refusal** on failure — never an unconditional `planned`. Legitimate empty behaviour (no division by zero, `totalLogicalHeight:0`) is preserved only **after** width/pages/metadata/buffer pass. Status-only documents (`charts:[]`) take the same gate. Width 0, >24 pages, oversized metadata must all refuse.
  2. **Deep detach/freeze:** deep-clone each figure (`structuredClone` or a recursive freeze of `data`/`layout`/`config`) **before** freezing; never freeze caller-owned inputs as a side effect; mutating the plan must not touch the caller's input and vice-versa.
  3. **Genuine witnesses:** a content-mode `planned` must carry a real `labelsFit`/`pdfFloorOk` supplied by `recompute`; a content request with no readability verdict is **refused** (typed). Replace the test that asserts the buggy `planned` with `predicates:[]` (production behaviour is authoritative).
  4. **Dependency-free policy leaf:** move `MANAGED_EXPORT_LIMITS`, `estimateManagedExportWorkingBytes`, `figureTypeFor` into `managedExportGeometryPolicy.ts`; `managedExportRenderPlan` imports the leaf; `managedDashboardExport` re-exports the same names from the leaf for compatibility. The planner must not import the command/API/React graph (break the cycle).
  5. **Real content heights:** `recompute(width)` keeps compiling the real figure at each candidate and consumes its real `layout.height` and `presentationLimit` once 162/163 land — this task is correct only after 162 (and 163).
- **Tests:** rewrite the buggy test to prove refusal for `{width:0}`, `{pages:25}`, oversized metadata on the empty path and to prove a legitimate empty document still plans without division by zero; add a deep-mutation test (mutating `plan.charts[0].figure.layout.height` leaves the caller's object and the admitted plan unchanged); add a module-boundary test that `managedExportRenderPlan.ts` imports nothing under `ui/`, `api/`, or `managedDashboardExport.ts`; add a no-`recompute` content-mode refusal. Seams: real `planManagedExportRender`, real `figureFor`, real `planManagedPdfPages`.

### R 164 — export geometry / single-title repair *(ready after 165)*

- **Units:** `model/managedDashboardExport.ts` (`figureFor`, `renderImage`, `admit`, `planForInput`); `ui/managed/managedDashboardPdfPlan.ts` (`managedDashboardPdfGeometry`); `ui/managed/useManagedChartPngAction.ts`; `ui/managed/managedDashboardPdf.ts`.
- **Fixes:**
  1. **PNG UI content opt-in:** the dashboard PNG action passes `sizing:'content'` (mirroring the PDF action), keeping `960×540` only as the starting envelope.
  2. **PDF-only 9 pt floor:** gate `pdfFloorOk` on `kind === 'pdf'`; the PNG path keeps complete-label + image/job checks and **no** print floor.
  3. **Real PDF page fit before allocation:** reuse the real `planManagedPdfPages` (captions, placement, pair/page slots) as the content-fit predicate at each candidate; do not use the width-only ratio approximation as the sole verdict; refuse before any render when no candidate yields a page plan.
  4. **One plan for UI/admission/render/encode:** carry actual per-chart `width`/`height` + `labelPt`/`typography` through `ManagedExportPdfRequest.charts` (additive); the planner measures the geometry it was actually given.
  5. **Admission from the accepted plan:** `admit()` sums each planned chart's own `width×height` decoded pixels and prices the working buffer per image — not max-height × image-count.
  6. **Single title per output (preserved):** PNG raster owns its title; PDF page caption owns the title and suppresses the raster duplicate (`omitTitle` for the PDF figure type); UI card single title.
  7. **Preserve all hard limits:** scale 2, 48M job cap, per-image 16,777,216, 384 MiB buffer, 24-page cap, deadlines, one reservation, snapshot/binding lifetime, authority fences, typed refusals.
- **Tests:** split the fixed-size test into a fixed caller (960×540) and a **content PNG** that succeeds and renders at the plan's width/height (proving the print floor is gone); add competing assertions that content PNG does not apply `chart_label_floor` and that PDF preflight and encoder agree on exact geometry/typography; add an infeasible-page refusal before any render; keep the `chart_label_floor` refusal tests and add the real-snapshot plan that now **succeeds**; prove the production boundary opts into content sizing. Seams: real `createManagedExportCommands`, real `createProductionPorts`/`dashboardPdfPort`, real `planManagedPdfPages`. The browser download itself stays Codex-owned.

## R4. Test strategy

- **Rendered/box/baseline assertions, not formula-only.** Paired geometry is asserted on real figures from `convertManagedChart` (asymmetric pair), not a single-chart formula. Caption position is checked against the actual plot rectangle. Fixes that previously passed on helper formulas alone must be re-proved end-to-end.
- **Real command/port seams.** 162 uses the real `figureFor` + real render port; 165 uses real `planManagedExportRender` + real `figureFor` + real `planManagedPdfPages`; 164 uses the real command + real production ports + real page planner.
- **Real page planner.** 164's PDF path is validated by the actual `planManagedPdfPages`, replacing the width-only approximation as the sole verdict.
- **Negative controls** are required for: own-marker exclusion (163), stale-frame reprojection (163), empty-plan/constraint bypass (165), and input aliasing (165). Positive-only witnesses are not sufficient.
- **Browser/visual gates stay Codex-owned** and may not be replaced by unit tests (R6).

## R5. Risks

1. **160 — paired geometry (high).** Cross-figure shared gutter/top band/row pitch at the paired boundary; touches top band/height which also feeds export geometry. Must preserve bar lengths/Av rail/semantics. Rendered boxes are the oracle (Plotly coerces anchors).
2. **163 — ordinary-fixture fit (high).** The ordinary 30-point@390 fixture currently loses every label; the repair must place all 30 or return measured evidence. Frame reconciliation across three geometry sources (`frame`, helper-grown plot, `scatterHeight`) is the core hazard.
3. **164 — print-floor feasibility / PDF download (high).** The shipped full PDF cannot be produced (`chart_label_floor` on G01); UI PNG ignores content sizing. Risk of coupling 162/163/165 outputs; must refuse before allocation and preserve pairs.
4. **165 — dependency cycle (high).** The planner imports its consuming command module; leaf extraction + compatibility re-exports must break the cycle without consumer churn, and constraint bypass/aliasing/fake witnesses must be closed.
5. **162 — content-vs-frame (high).** Wrong ordering silently hides content growth across all eleven export figures; fixed callers must keep exact dimensions.

## R6. Agent notes

- **One implementor at a time**, sequential; serialise per the R2 matrix. Reuse the eight existing task IDs — **no new tasks**.
- **No backend rerun**, no full-inventory import, no additional infrastructure for these frontend-only repairs.
- **No budget raises** — scale 2, 48M job cap, per-image cap, 384 MiB buffer, 24-page cap, 9 pt PDF-only floor, deadlines and authority fences stay. The 9 pt floor applies to **PDF only**.
- **Evidence over false success:** where the unchanged bounds genuinely cannot hold required content (163 ordinary fixture; 164 9 pt floor), return **measured typed evidence** to Codex instead of a passing claim or a fabricated plan. A dense fixture is never permission to cap entities or weaken criteria.
- **Preserve peer/Codex changes** (roadmap and acceptance records); stage only scoped files. Do not rewrite the original plan sections above.
- Codex reruns the affected branch immediately after each delivery and closes gates only on actual reference/artifact evidence. **No visual or final gate closes in this batch; MVP stays 11/16 (68.75%).**

## R7. Verification commands

Run from the repo root (Windows 11, PowerShell 7+); host-native, no Docker/backend.

```powershell
# 156 (filters/multiselect)
npx --prefix frontend vitest run src/features/dashboards/__tests__/ManagedDashboardFilters.test.tsx

# 158 (view / layout / card)
npx --prefix frontend vitest run src/features/dashboards/__tests__/ManagedDashboardLayout.test.tsx src/features/dashboards/__tests__/ManagedChartCard.test.tsx src/features/dashboards/__tests__/ManagedDashboardView.test.tsx

# 160, 161, 163 (figure/legend/caption/label contracts)
npx --prefix frontend vitest run src/features/dashboards/ui/charts/managedChartConversion.test.ts

# 161, 162 (renderer)
npx --prefix frontend vitest run src/features/dashboards/ui/charts/ManagedChartRenderer.test.tsx

# 162, 164 (export-command seams)
npx --prefix frontend vitest run src/features/dashboards/model/managedDashboardExport.test.ts

# 163 (new pure helper)
npx --prefix frontend vitest run src/features/dashboards/ui/charts/managedScatterLabels.test.ts

# 165 (new pure plan)
npx --prefix frontend vitest run src/features/dashboards/model/managedExportRenderPlan.test.ts

# 164 (pdf plan / typography)
npx --prefix frontend vitest run src/features/dashboards/model/managedDashboardPdfPlan.test.ts src/features/dashboards/ui/managed/managedDashboardPdfTypography.test.ts

# 164 (production PNG boundary)
npx --prefix frontend vitest run src/features/dashboards/ui/managed/useManagedChartPngAction.ports.test.ts

# Full gate
.\Makefile.ps1 fe-test ; .\Makefile.ps1 fe-lint ; npm --prefix frontend run build
```

Not run: backend suites, `.\Makefile.ps1 test`, the 35-member import, the Docker test stack.

*End of reopened repair batch — appended 2026-11-22 by the Planner (read-only; no source, tests, config or task text modified).*

- 2026-11-22 · 163 repair delivered (DeepSeek V4.1 Flash): strict containment (strictly inside the plot and clear of every reserved band), own-marker/obstacle checks and the 64/100000/8 bounds kept, plus the frame unit defect fixed in managedChartV2Figure (the plot height is the figure minus its bands); 82 files / 1497 tests green, lint and build clean; 390 measured as a typed label_layout_limit (254 px plot, 162 px label, 1 column, 14 marker x values, ceiling 2400 px) with all 30 markers/hover intact; Codex visual gate still outstanding.

- 2026-11-22 · 165 repair delivered (DeepSeek V4.1 Flash): constraint gate now runs on every path (width 0 / 25 pages / oversized metadata refuse with dimension|pages|metadata; empty docs still plan without division), planned figures deep-detached and deep-frozen without freezing caller input, content mode requires a real readability witness (missing recompute refuses instead of planning with predicates:[]), and the shared limits/estimator/figure-profile policy moved to the dependency-free leaf managedExportGeometryPolicy.ts with compatibility re-exports plus the caller-width double-compile fixed; 10 pre-fix failures reproduced, 83 files / 1516 tests green, lint and build clean; Codex rendered print-fit gate awaits review.

- 2026-11-22 · 164 repair delivered (DeepSeek V4.1 Flash): the dashboard PNG action opts into content sizing while omitted/fixed callers stay 960x540, the 9 pt floor now applies to PDF only, one accepted plan drives UI acceptance, admission (real per-chart pixels, no max-height surrogate), every render request, the encoder (per-chart geometry + natural labelPt), the real planManagedPdfPages runs before any render with the pair-slot-safe 22 pt natural label size and N-way row splitting, so the full eleven-chart document plans (7 pages) instead of rendering 11 figures then failing; 4 pre-fix failures reproduced, 84 files / 1522 tests green, lint and build clean; Codex PDF download/visual gate still outstanding.
