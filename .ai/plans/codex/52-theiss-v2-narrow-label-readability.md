# Plan 52 — Keep V2 duration and scatter labels readable on narrow screens (task 116)

- **Owner / planner:** Kilo (dependency-aware planner, read-only on source)
- **Date:** 2026-11-14
- **Checkout HEAD at planning:** `8120387a6952ff6d0529b19c3466ad04117de683`
- **Task:** `.ai/tasks/todo/116-keep-v2-long-labels-readable.yaml`
- **Milestone:** `DV2-3-VERIFY` (row present, status **In progress**)
- **Inputs:** `.ai/tmp/audit-116.md`, `.ai/tmp/research-116.md`,
  `frontend/src/features/dashboards/ui/charts/managedChartV2Figure.ts`,
  `ManagedChartRenderer.test.tsx`, `managedChartExportRenderer.test.ts`,
  `managedChartConversion.test.ts`, `managedChartFigureType.ts`
- **Executor:** DeepSeek V4.1 Flash (per task `executor`)

> This plan does **not** rewrite task 116. All scoping decisions are recorded as
> attributed addenda in the "Resolved design decisions" section. If any decision
> here conflicts with the task's intent, the task wins and the blocker is raised
> to Codex; nothing in this plan was added to the task file.

---

## 1. Objective

Make the two recorded narrow-screen V2 label overflows readable **without**
changing data, hover, typography sizes, the V1 legacy charts, or any upload /
query / API code:

- **G05** (profile duration horizontal stack): the wrapped group-axis tick
  overflows the SVG's left edge by ~14 px at 390 px because the left gutter is
  the shared `l: 20`. The wrapped tick already exists at 25 chars; the deficit is
  a **gutter + narrower line length** problem (audit §7 note, research Q2).
- **G11** (weekly-weight scatter): the point label is **not wrapped** and is
  free to cross the plot-area clip (research Q1). It needs wrapping through the
  same escaped helper plus **edge-aware `textposition`**, with the marker,
  `customdata`, `hovertemplate`, native axes and centre computation preserved.

The layout change flows through the **single** figure builder
(`convertManagedV2Figure`), so the screen, per-chart PNG and dashboard PDF all
inherit it (task requirement).

## 2. Scope

In scope (production):

- `frontend/src/features/dashboards/ui/charts/managedChartV2Figure.ts` —
  parameterize the existing `wrapPlotlyLabel` helper (default preserves every
  other caller byte-identically), narrower G05 line length, G05 left gutter,
  G11 wrapping + per-point `textposition`.

In scope (tests): the two files the task names, plus
`managedChartConversion.test.ts` as an **allowed addendum** for the substantive
V2 figure-contract assertions (decision D4).

Out of scope (explicit, task-level):

- V1 legacy charts (`managedChartConversion.ts` `scatterFigure` / `profileStack`
  / `summaryBox`).
- Typography profiles `MANAGED_SCREEN_FIGURE_TYPE` / `MANAGED_PDF_FIGURE_TYPE`
  (`managedChartFigureType.ts`) — sizes must not move (038/032 measure them).
- Upload, query and API code.
- Browser pixel/clip acceptance — **Codex-owned** (`G-PRESENTATION`), not this
  task's code change.

## 3. Task 116 with status / dependencies

| Field | Value |
| --- | --- |
| id | `116` |
| title | Keep V2 duration and scatter labels readable on narrow screens |
| milestone | `DV2-3-VERIFY` |
| status | `pending` (this plan does not change it) |
| depends_on | `[]` |
| implementation type | single-module production change + focused tests |
| risk | high (shared screen+PNG+PDF figure builder) |
| gate owner | Codex (browser `G-PRESENTATION`) |

Contextual dependencies (verified, all satisfied — audit §3):

- `DV2-3D` · Figures and palettes — **Accepted** (the figure module exists/frozen).
- Task 038 typography split — **done**.
- Task 082 staging fixture + Task 081 row budget — **done** (synthetic row used
  only by Codex's browser reproduction, not by this code change).

## 4. Resolved design decisions (D1–D5)

Each decision is an attributed planning addendum, not a task edit.

### D1 — "Preserve the bar scale" vs. raising `margin.l`

**Decision:** Interpret "preserve the bar scale" as **preserve the relative
proportions of the stacked bar and the right Av rail; accept that the absolute
bar length shrinks by the increase in `margin.l`, and record it in the delivery
evidence.**

Rationale (research Q2.1/Q2.2): for a **horizontal** stack the value axis is
`x`, so px-per-value is `(width − l − r)`. **Any** left gutter — explicit
`margin.l` or `automargin` — necessarily reduces the plot width and shortens the
bars; there is no native mechanism that grows a left gutter while keeping
px-per-value, because the plot area, the gutter and the rail are one budget at a
fixed SVG width. Therefore "preserve the bar scale" cannot mean "keep absolute
bar px length" at 390 px; it can only mean "keep the stack's shape and the rail
intact". Acceptance is read against criterion 2:

- "G05 retains its percentage, bar and Av rail" — satisfied by keeping
  `barmode: 'stack'`, the `text` label (percent/absolute), the `r: 96` rail at
  `x: 1.025`, and the `share`/value mapping unchanged. It does **not** assert
  absolute bar px length.
- "no horizontal page overflow" — satisfied because the plot area only moves
  inward; the figure never needs to be wider than its SVG.

The correct G05 fix is therefore **explicit `margin.l` computed from the widest
wrapped line at the G05 line length, while keeping `automargin: true`** (research
Q2 recommendation "option (a) + keep automargin"), not `automargin` alone (proven
insufficient at 390 px) and not `ticklabelposition: 'inside'` (would draw over
the bars). The right margin `r: chart.show_duration_average ? 96 : 20` is
**unchanged**; the implementor must add a contract assertion that the solver does
not re-shuffle `r` (research risk 1) — the browser gate confirms the rendered
result.

Accepted, recorded trade-off: **G05 bars are shorter at narrow width by the
gutter increase.** This is evidence to record, not to hide (research risk 2).

### D2 — G05 narrower line length

**Decision:** Derive the G05 width from a **deterministic measured-font rule**,
with a conservative fixed fallback if measurement is not available:

- Rule of preference: `g05Chars = floor(availableTickPx / (axisPx * M))`, where
  `axisPx` is the profile axis size (12 screen / 17 PDF), `M` is the widest-glyph
  advance factor for the font (~0.6 for the sans-serif stack), and
  `availableTickPx` is the target tick column width at the narrow viewport.
- Fallback (no font engine in the figure layer — research risk 5):
  **`G05_LINE_LENGTH = 18`**, applied through the parameterized helper's second
  argument, with the **same number in both profiles** (the gutter math is in
  logical px; research risk 6 says verify both profiles).

Rationale: at 390 px, `390 − l − 96` plot px are left; a 12 px Cyrillic/sans tick
advances roughly 6–8 px per glyph, so 18 characters fit a ~110–140 px gutter —
narrower than the current 25 but still one-to-three lines for the recorded 59-char
label. A value **cannot be derived here without measurement** (no canvas/font
metrics in the figure layer or the test path), so the plan specifies the rule
**and** pins the conservative fallback so the code is deterministic and testable.

**What the browser gate must confirm (Codex):** at 390×844 the widest G05 tick
line fits the reserved gutter with no left overflow, at **both** the 12 px screen
profile and the 17 px PDF profile (the PDF's wider font needs at least as much
gutter for the same character count). If the gate shows residual overflow, the
narrowing lever is the line length (lower `G05_LINE_LENGTH`), not the gutter
alone; if it shows the gutter over-reserves and the bars are too short, raise the
line length toward 25. The implementor must keep `G05_LINE_LENGTH` a single named
constant so the gate has one knob.

### D3 — G11 edge-aware `textposition`

**Decision:** Choose `textposition` per point with a **pure function of the
supplied data coordinates and the axis domains only** — no measurement, no
mutation of point coordinates.

Deterministic rule (inputs: `point.observed_weeks` x, the x-axis `[xLow, xHigh]`
domain from `paddedRange`, and a room threshold):

```
fraction = (x - xLow) / (xHigh - xLow)          // 0..1 along the plotted range
fraction <= EDGE_FRACTION  -> 'top right'       // near the left edge: extend rightward
fraction >= 1 - EDGE_FRACTION -> 'top left'     // near the right edge: extend leftward
otherwise                   -> 'top center'      // interior: keep current behaviour
```

- **Allowed inputs:** `point.observed_weeks`, the computed `x` domain (already
  produced by `paddedRange` inside `profileScatterAxes`), and the named
  `EDGE_FRACTION` constant. It **must not** use marker size, rendered width, or
  any DOM/browser value (none is available; research Q1.5).
- **Allowed output values:** only the documented nine-value set; here
  `'top left' | 'top center' | 'top right'`.
- **Invariant:** the function returns a `string[]` aligned to the point order and
  **never changes `x` / `y`**.
- `cliponaxis` stays at its **default `true`**; `false` is rejected because it
  unclips markers too (research Q1.4, risk 3).

Rationale (research Q1.2/Q1.3): `top left` anchors the label's right edge at the
marker (extends left), `top right` extends right; wrapping first reduces each
side's overflow to half the widest line. Preferred order in the task is
"inside the chart, with placement based on available room near the plot edges",
met by this rule. Interior points keep `top center` so the current single-centred
behaviour is preserved when there is room. The exact `EDGE_FRACTION` is the only
free parameter; the browser gate confirms the chosen side keeps the label inside
the SVG for a point near each edge (criterion 2).

### D4 — Which test file owns the wrapping assertions

**Decision:**

- **`managedChartConversion.test.ts` owns the substantive figure-contract
  assertions** for V2 (G05 tick round-trip, G05 `margin.l`, G11 `text` round-trip,
  per-point `textposition`, preserved axes / `customdata` / `hovertemplate` /
  rail, both typography profiles). It already calls
  `convertManagedChart(chart, result, v2)` for G11 (`marked native scatter axes`)
  and G05 (`marked sparse chart figures`).
- **`ManagedChartRenderer.test.tsx` owns the renderer-level assertions**: the V2
  figure reaches the Plotly boundary unchanged under `v2={...}`, and the React
  long-label list path is untouched. It does not duplicate the figure-contract
  math.
- **`managedChartExportRenderer.test.ts` owns only the pass-through invariant**:
  a captured figure carrying wrapped/escaped labels is forwarded to the single
  `Plotly.toImage` call unmutated. It **cannot** own wrapping assertions because
  the export adapter never imports the figure builder (audit §8, research Q3.1).

Rationale: the task names `ManagedChartRenderer.test.tsx` and
`managedChartExportRenderer.test.ts`, but the audit and research both establish
that the export adapter is downstream of the figure and never sees the builder;
the renderer renders V1 unless `v2` is passed and otherwise only observes the
figure object. Adding **`managedChartConversion.test.ts`** (the task allows it as
an addendum where the named files cannot own a meaningful assertion) is the
correct home for builder-level wrapping. The export file keeps a real, non-trivial
assertion (its own contract: the adapter must not rewrite the label figure), so
the task's named file still carries meaningful coverage.

### D5 — Test style

**Decision (forbidden / required):**

- **Forbidden:** trivial assertions such as "the string contains `<br>`", or any
  assertion on an internal detail that the round-trip already covers.
- **Required, per the task's acceptance wording:**
  1. **Round-trip fidelity** — strip `<br>` from the wrapped entry and compare with
     the escaped source label, for G05 ticktext and G11 text (no dropped
     characters; research Q3.2 item 1).
  2. **Per-point `textposition`** — array length equals the point count, every
     value is one of the documented nine, interior points are `top center`, and
     the left-most / right-most point get `top right` / `top left` respectively —
     expressed as the pure function of relative position (research Q3.2 item 2).
  3. **Computed `margin.l`** for G05 equals the gutter constant/derivation, and
     `margin.r` is `96` when `show_duration_average` (research Q3.2 item 4).
  4. **Preserved rail** — the `durationRail` annotation stays `x: 1.025`,
     `xanchor: 'left'` with its `Av … s` text (research Q3.2 item 5).
  5. **Unchanged scatter inputs/axes** — `x`, `y`, `customdata`,
     `hovertemplate`, the nine-field native axes and the centre intersection via
     `expectIntersection` (research Q3.2 item 5).
  6. **Both typography profiles** — assert the wrapped figures at
     `MANAGED_SCREEN_FIGURE_TYPE` and `MANAGED_PDF_FIGURE_TYPE` keep their
     `axisPx`/`labelPx` sizes.

---

## 5. Implementation plan — semantic units

No line numbers; every unit names files, functions and symbols.

### U1. `managedChartV2Figure.ts` — parameterize the escaped wrapper + G05 width

- **Files / functions:** `wrapPlotlyLabel` (module-local helper);
  `categoricalAxis`.
- **Change:** give `wrapPlotlyLabel` a second parameter for the line length with a
  **default that leaves every other caller byte-identical** (the numeric default
  equals the current hard-coded width, so `categoricalAxis`'s default call,
  `marketStack`'s `name`, and `profileStack`'s segment `name` produce identical
  output). Add the named G05 constant `G05_LINE_LENGTH` (D2 fallback `18`).
- **Constraints:** one helper, one new parameter + one constant — **no new
  abstraction** (task constraint, rule #5/#7). Escaping stays inside the helper
  (`escapeHtml`); output remains `<br>`-joined.
- **Interaction tests:** none here (covered by U4); unit-level guarantee is that
  the default path is unchanged, asserted in U4 item (a).

### U2. `profileStack` — reserve the G05 left gutter

- **Files / functions:** `profileStack`; the margin object it passes to `figure`;
  the G05 `categoricalAxis(ids, result.groups.map(entityLabel), type)` call.
- **Change:** pass `G05_LINE_LENGTH` into the G05 tick wrapping (i.e. thread the
  width through `categoricalAxis` for this call only, via a parameter or a
  G05-specific axis construction within the existing helper — implementor's
  choice, no new module). Raise `margin.l` for `profileStack` to the computed
  gutter (D1/D2) using the **widest wrapped line at `G05_LINE_LENGTH`** as the
  single source of truth. Keep `automargin: true` on the names axis.
- **Must stay intact:** the right margin expression
  `chart.show_duration_average ? 96 : 20`, the `durationRail` annotation
  (`x: 1.025`, Av seconds), `barmode: 'stack'`, `segment_labels` percent/absolute,
  `height`, legend orientation, and the value axis (`xaxis` when horizontal).
- **Constraints:** acceptance criterion "G05 retains its percentage, bar and Av
  rail"; do **not** narrow `automargin` to one side unless the interaction tests
  in U4 prove the value axis still keeps its bottom labels (research
  implementation note).
- **Interaction tests:** G05 tick round-trip; `margin.l` equals the gutter;
  `margin.r` stays `96`; rail preserved; both profiles (U4).

### U3. `profileScatterFigure` — wrap point text + edge-aware `textposition`

- **Files / functions:** `profileScatterFigure`; the `scatter` trace's `text` and
  `textposition`; a small module-local helper that computes the per-point
  placement from `point.observed_weeks` and the computed x domain (D3), plus the
  named `EDGE_FRACTION` constant.
- **Change:** replace the raw escaped `text` with the **same** wrapped helper
  (`wrapPlotlyLabel(point.group.label, <narrower length>)`, using a named
  `G11_LINE_LENGTH`); set `textposition` to the per-point array from the D3 pure
  function. `cliponaxis` stays default.
- **Must stay intact:** `x`, `y`, `marker` (size/colour/symbol/line),
  `customdata` (full hover: name, weeks, total rating, AWW), `hovertemplate`,
  the native axes via `profileScatterAxes`, and the centre computation
  (`paddedRange` + `position`). `textfont` size stays `type.labelPx`.
- **Constraints:** strict TS — a `string[]` for `textposition` is valid at
  runtime but not assignable to `PlotData.textposition`; widen via the existing
  `PlotTrace` type in this module, **never `any`** (research Q1.3 type gap, rule
  #9). Do not set `cliponaxis: false` (research risk 3).
- **Interaction tests:** G11 text round-trip, per-point `textposition` (interior
  + both edges), preserved `customdata`/`hovertemplate`/marker/coords, native
  axes + intersection unchanged, both profiles (U4).

### U4. Tests — focused figure-contract assertions

Owner decision is D4. Assertions and their file:

**`managedChartConversion.test.ts` (substantive; addendum allowed by the task)**

- (a) **G05 default-path guard (U1):** a non-G05 V2 chart's wrapped labels are
  byte-identical to the pre-change default width (round-trip on a 25-char-wrapped
  case), proving the default argument changed nothing.
- (b) **G05 tick round-trip + gutter (U2):** build a V2 profile duration figure
  with a long Cyrillic group label; assert the group ticktext entry, stripped of
  `<br>`, equals `escapeHtml(label)`, and the G05 line length is `G05_LINE_LENGTH`
  (finer than 25); assert `layout.margin.l` equals the gutter and `margin.r` is
  `96`.
- (c) **G05 rail preserved (U2):** the `duration_average` annotation retains
  `x: 1.025`, `xanchor: 'left'` and its `Av … s` / `Av unavailable` text.
- (d) **G11 text round-trip + placement (U3):** for the existing native-scatter
  fixture, `text` entries strip-`<br>` to the escaped source labels; the
  `textposition` array length equals the point count, contains only documented
  values, interior points are `top center`, and the extreme points take the D3
  side values (add a fixture point near each domain edge).
- (e) **G11 inputs/axes unchanged (U3):** existing `expectIntersection` plus
  `x`, `y`, `customdata`, `hovertemplate`, `marker` assertions remain green.
- (f) **Both profiles (D5 item 6):** repeat the G05 and G11 wrapping checks with
  `MANAGED_PDF_FIGURE_TYPE` and assert the profile `axisPx`/`labelPx` are
  unchanged in both figures.

**`ManagedChartRenderer.test.tsx` (renderer level)**

- (g) With `v2={...}`, the V2 G05 and G11 figures reach the Plotly stub with the
  wrapped `text`/`ticktext` and the computed `margin.l` — i.e. the renderer does
  not strip or rewrite the builder's output. Do not re-derive the wrapping math
  here; reference the rendered figure object only.
- (h) The existing React long-label list path (the `long-note` test) stays
  untouched — a guard that this change did not move the below-plot list.

**`managedChartExportRenderer.test.ts` (adapter level)**

- (i) A captured figure whose `data[].text` / `layout` carries wrapped labels is
  forwarded to the single `Plotly.toImage` call unmutated (extend the existing
  "does not mutate the captured figure" / "preserves captured traces" pattern).
  This is the adapter's real contract; it is **not** a wrapping assertion.

- **Constraints:** focused, non-trivial (D5); jsdom-only figure contract — no
  pixel/geometry faking (research Q3, audit §9); no new test abstraction beyond
  the existing `chart` / `result` / `row` helpers already present in each file.

### U5. Verification

Focused first, then quality gates:

1. `npx vitest run src/features/dashboards/ui/charts/managedChartConversion.test.ts`
2. `npx vitest run src/features/dashboards/ui/charts/ManagedChartRenderer.test.tsx`
3. `npx vitest run src/features/dashboards/ui/charts/managedChartExportRenderer.test.ts`
4. `npx vitest run src/features/dashboards/ui/managed/managedDashboardPdfTypography.test.ts` (affected typography contract)
5. `npm run lint` (canonical `.\Makefile.ps1 fe-lint`)
6. `npm run build` (`tsc -b && vite build`) — also proves the strict-TS
   `textposition` widening compiles without `any`.
7. Whole suite: `npm run test` (canonical `.\Makefile.ps1 fe-test`).

**Codex-owned, not this task's commands:** the browser `G-PRESENTATION` gate —
390×844 and 1920×1080 pixel bounds, the G11 plot-clip check, "no horizontal page
overflow", and the G05 bar/rail visual check on an isolated production bundle.

## 6. Risks (implementor must not miss)

1. **Shared builder blast radius.** `convertManagedV2Figure` feeds screen + PNG +
   PDF; the V1 path and typography profiles must be untouched (038/032 measure
   them). Run the PDF typography test in U5 step 4.
2. **Bar-length trade-off is real and must be recorded, not hidden** (D1). Do not
   claim the bar scale is pixel-preserved.
3. **`automargin` can re-shuffle `r`.** The solver moves `l` and `r` together
   (`doAutoMargin`); assert `margin.r === 96` and the `x: 1.025` rail, and let the
   browser gate confirm.
4. **`textposition` typing.** `string[]` is not assignable to
   `PlotData.textposition` in strict TS; widen on the module's `PlotTrace` type —
   no `any` (project rule #9). `tsc -b` in the build is the check.
5. **No font engine.** The gutter and line length are estimates; the numbers are
   browser-verified. Keep `G05_LINE_LENGTH` / `G11_LINE_LENGTH` / `EDGE_FRACTION`
   as single named constants so the gate has one knob each (D2, D3).
6. **Do not set `cliponaxis: false`** — it unclips markers too (research risk 3).
7. **Both profiles for the gutter.** A logical-px gutter sized at 12 px may
   under-reserve for the 17 px PDF font; verify the PDF profile (research risk 6).
8. **`<br>` is Plotly pseudo-HTML, not user HTML** — escaping must stay inside the
   wrapper; a label containing `<b>` must remain escaped after wrapping (research
   risk 8).

## 7. Verification strategy (summary)

- **Unit (jsdom):** the figure contract — wrapped + escaped labels (round-trip),
  per-point `textposition`, computed `margin.l`, preserved rail, unchanged
  scatter inputs/axes, both typography profiles. Owner per D4.
- **Quality gates:** focused Vitest, frontend lint, production build, whole
  frontend suite.
- **Browser (Codex):** pixel bounds at 390×844 and 1920×1080, G11 clip check,
  no horizontal page overflow, G05 bar/rail visual — `G-PRESENTATION`. The
  implementor must **not** attempt geometry in Vitest.

## 8. Agent notes

- **Implementor (DeepSeek V4.1 Flash):** execute U1 → U2 → U3, then U4, then U5.
  Production code is king (rule #2): if a focused test disagrees with the built
  figure, fix the test, not the figure — but never weaken a round-trip or
  preserved-rail assertion to make a wrong figure pass. Keep each unit reviewable
  independently: U1 is a safe no-op for every current caller, so land it first.
- **Auditor/validator:** confirm the default-argument guard (U4a), the
  `margin.r === 96` + rail assertion (U4c), and that no assertion is a
  "contains `<br>`" triviality (D5).
- **Codex (gate):** own the browser evidence for criteria 1–2; the single knobs to
  adjust on failure are `G05_LINE_LENGTH` (G05 overflow / bar length) and
  `EDGE_FRACTION` (G11 edge placement). Record the accepted bar-shortening
  trade-off (D1) in the delivery evidence.
- **No backend / upload / query / API work.** No migration. No new module.

## 9. Progress log

> Append-only. Newest entry at the bottom. One line per event: `YYYY-MM-DD — actor — event`.

- 2026-11-14 — planner (Kilo) — Roadmap 52 created from task 116 + audit-116 + research-116; D1–D5 resolved; units U1–U5 sequenced; browser gate left to Codex.

<!-- append below this line -->
- 2026-11-14 — implementor (Kilo) — U1–U4 landed per R1 option (b): text-only 0.7 em estimate sizes the G05 gutter; root cause (a) was estimatedLineWidth counting the whole wrapped tick as one line (evidence: GUTTER_IN W=[[72,60,504]] on a tick already wrapped to 14-char lines); shared/categorical widths parameterized, G05=18 and G11=20 with per-point textposition; focused 4 files 111 passed, lint 0, build ok, full suite 1212 passed; Codex browser pixel/clip evidence still outstanding.
- 2026-11-14 — implementor (Kilo) — review fixes after 24275042: restored the original task 116 record verbatim above the addendum; removed the profile-scaled shared width so the default stays a single 25-character constant in both profiles (only the G05 gutter scales), with a blast-radius test that fails if any profile rescales it; recorded D3-vs-pointTextPosition as an accepted conservative deviation (M1). Focused 4 files 114 passed, lint 0, build ok, full suite 1215 passed.
- Codex browser review of `4af949b6` passed G05 and the original centred G11 case. The G11 high point still clips vertically in the browser and PDF. The reopened task adds vertical placement within the plot clip and a check for collision with native axis titles. [Browser evidence](48-theiss-browser-handoff-acceptance.md#task-116-browser-review).
- 2026-11-14 — planner (Kilo) — Reopened-116 rework sequenced as §10 below; P2/P3 rule and title-collision predicate fixed in plan 53; tests re-pointed; browser/PDF evidence left to Codex.

---

## 10. Reopened-116 rework addendum (appended 2026-11-14 by Kilo, planner)

> Append-only addendum. This does **not** rewrite anything above; it sequences the
> Codex-reopened rework for the same file and the same tests. The authoritative rule
> and decisions are in plan 53 (`53-theiss-v2-labels-and-batch-recovery-roadmap.md`);
> this section only binds them to this plan's file. Decisions here are attributed
> planner rulings, not task edits.

The `codex_review: verdict: reopened` rework maps onto the existing units:

- **U1 extended (R1):** `profileScatterAxes` already computes `x`/`y` via
  `paddedRange` and discards them. Return them so `profileScatterFigure` reuses the
  **same** padded domains for placement instead of recomputing from raw observed
  values (removes the accepted M1 deviation; matches plan 52 D3).
- **U3 replaced (R2/R3/R4/R5):** the horizontal-only `pointTextPosition` becomes a
  **both-axis** rule (plan 53 P2) with a downward `bottom *` placement at the upper
  edge, inward left/right tokens preserved, and a deterministic axis-title collision
  flip (plan 53 P3). New constant `ESTIMATED_LINE_HEIGHT_EM = 1.2` sits beside
  `AVERAGE_CHARACTER_EM`, documented identically (direction only, never a bounds
  claim); `EDGE_FRACTION` is reused. The rule is a pure function of the padded
  domains, the wrapped line count and `type.labelPx` — no viewport width.
- **U4 tests:** the assertions that change are the three-point `textposition` array
  and the single-centred recompute; new vertical-edge, two-axis-recomputed,
  title-collision and both-profile assertions are required, owned by
  `managedChartConversion.test.ts` (renderer pass-through in
  `ManagedChartRenderer.test.tsx`). `managedChartExportRenderer.test.ts` stays a
  pure pass-through guard.
- **Preserved (R6):** G05 (line length, gutter, Av rail), the shared 25-char default,
  native axes, marker clipping, centres, inputs, hover, both typography profiles.
- **Evidence:** the browser pixel/clip at 390×844 and 1920×1080 and the PDF page-11
  raster remain **Codex-owned** and are recorded as outstanding, never claimed.
