# Dashboard geometry and display labels — round 3 repair roadmap (167, 160, 163; 164/165 verification)

**Objective:** repair the three implementation tasks Codex reopened/created in the post-`aff7b7af`
review (`codex/63`), then hand the two Codex verification tasks back for acceptance. Coding is
**167, 160, 163 only**. **164 and 165 are Codex verification-only** — their code is already at HEAD;
do not dispatch them to an implementor.

**Relation to `codex/63`:** `.ai/plans/codex/63-dashboard-geometry-and-artifact-review.md` is the
authoritative review that produced every `codex_review_aff7b7af` block. This plan only sequences and
specifies that work; it does not re-derive it. `codex/63` §Latest user requirements originates 167.

**Relation to plan 59 (round 2):** `.ai/plans/59-dashboard-rendering-boundaries-repair.md` was the
`codex/62` round; its repairs are at HEAD. This is **round 3**. Plan 59 is read for context only and
is **not** modified. Its G11-scatter residual (1576 px → `chart_label_floor`) is now 163's
`codex_review_aff7b7af` criterion 163-1.

**HEAD baseline:** `aff7b7af` (`aff7b7afa892e9bcb4bdb113cc203364ba9aa91b`).

**Authoritative inputs:** audit `.ai/tmp/audit-round3.md` (per-file revision verdicts, quoted new
verdicts, 167 summary, order); review `.ai/plans/codex/63-dashboard-geometry-and-artifact-review.md`;
tasks `.ai/tasks/todo/{160,163,164,165,167}-*.yaml`. **Dirty-file note:** the only dirty
`frontend/src` file is `model/managedDashboardPdfPlan.test.ts` (single trailing-newline change only,
pre-existing per `codex/63`; unrelated to this batch) — leave untouched and unstaged.

**Canonical task location:** `.ai/tasks/todo/{160,163,164,165,167}-*.yaml`; never `.ai/tasks/done/`.

---

## 1. Ordered execution graph

Project rule: **max 2 subagents, exactly 1 implementor at a time**. The charts lane is therefore
**one serial implementor**, not concurrent.

```
Charts lane (serial, shared files)   167 -> 160 -> 163
Codex verification (no implementor)  165  after 160+163            (already-unblocked once verified)
                                     164  after 160+163+165+167     (last)
```

- **Single serial charts lane.** 167, 160 and 163 all write `managedChartV2Figure.ts` and
  `managedChartConversion.test.ts` → strict serial. `managedScatterLabels.ts` (+ `.test.ts`) is
  **163-only** (no other open task touches it).
- **167 first** so it makes the shared decimal-vs-integer label edit once; 160/163 then rebase their
  expectation edits on whole-number text instead of double-editing the same fixtures.
- **164/165 are NOT implementor work.** `executor: Codex`, `type: verification`, no `failed_criteria`.
  They must never be handed to DeepSeek. See §5.

---

## 2. Per-implementation-task specifications

Every quoted string below is verbatim from the task file's `codex_review_aff7b7af` block.

### 167 — Round displayed chart values to whole numbers (new)
- **Acceptance list to satisfy (from `acceptance_criteria`):** fraction `0.033 → 3%`, `0.035 → 4%`,
  `1 → 100%`; absolute `3.3 → 3`, `3.5 → 4`, `-3.5 → -4`; average `20.0 → Av 20 s`,
  `20.5 → Av 21 s`; zero never renders as `-0`; null/unavailable labels retain their existing state.
  Raw `trace` numeric arrays, `customdata`, source averages and snapshot numeric facts unchanged
  (incl. a genuine observed zero). Percentage segments may independently sum to **99%/101%** — never
  redistribute. Both typography profiles receive whole-number text.
- **Failed criterion:** none (new task). It is a **pure formatter change** — no research gate.
- **Named files/symbols:** `ui/charts/managedChartPlotValues.ts` — `formatPercent` (currently
  `` `${toPercent(fraction).toFixed(1)}%` ``), `formatAbsoluteLabel`
  (currently `String(Number(value.toPrecision(6)))`), `formatDurationAverage`
  (currently `` `Av ${seconds.toFixed(1)} s` ``); optionally the numeric-hover wiring in
  `managedChartV2Figure.ts`. New `ui/charts/managedChartPlotValues.test.ts` **does not exist** and is
  the right home if the conversion suite cannot hold the boundary cases clearly.
- **Interaction test required (behaviour level):** a focused formatter test that **fails on the
  current decimals and passes after**: `formatPercent(0.5) === '50%'` (not `'50.0%'`), `formatPercent(0.035)
  === '4%'`, `formatPercent(0.033) === '3%'`, `formatAbsoluteLabel(-3.5) === '-4'`,
  `formatAbsoluteLabel(-0.2) === '0'` (not `'-0'`), `formatDurationAverage(20.0) === 'Av 20 s'`; plus an
  assertion that `customdata`/numeric `x`/`y` are byte-equal to input.
- **Verification commands:** `cd C:\py_dev\mkobi\frontend; npx vitest run src/features/dashboards/ui/charts/managedChartConversion.test.ts src/features/dashboards/ui/charts/managedChartPlotValues.test.ts`;
  `.\Makefile.ps1 fe-lint`; `npm run build` (inside `frontend`).
- **Research question:** none from code — ties-away-from-zero is specified `Math.round` semantics and
  the fraction-then-multiply order is stated. Confirm only the *observation point* in code: that no
  consumer re-derives label text outside `managedChartPlotValues.ts`.

### 160 — Keep full legends readable / align paired structure plots
- **Failed criteria (quoted):**
  > "Horizontal groupLabelWrapLength divides its width by row count; 30 groups yield 7464 px G05-G09 at logical width 1600 and all lower tested widths. Dense G05 PNG/PDF refuse."
  > "A 580 px right legend is reserved in a 588 px figure leaving a 486 px plot; five of 30 entries are clipped in actual UI and PNG."
  > "The row-pitch estimate calls a real three-line, 46.2 px tick two lines and double-counts line-box height. The narrow pair grows to 2448 px unnecessarily."
  > "The small PDF clips the complete Av label at the G05 right image boundary in the PDF typography profile."
- **`revision_instructions` (verbatim):** derive horizontal label wrap/gutter from actual logical width,
  typography and reserved bands, never divide available width by entity-row count; keep ordinary wide
  names on one line when space allows; derive group row pitch from actual wrapped line advance plus a
  measured safety gap (correct the false two-line premise); treat `legendGeometry.needPx` as a legend
  **envelope** and add top/bottom/anchor space **once** when deriving figure height; validate Plotly
  legend clip rectangles; reserve the full Av text and paper offset in the right band at both profiles
  while preserving `x = 1.025` and the source average; keep all values, shared API group rank, native
  axes, palettes and original caps/floors.
- **Named files/symbols:** `ui/charts/managedChartV2Figure.ts` — `groupLabelWrapLength`,
  `groupRowPitch`, `legendGeometry`, `rightLegendHeight`, `horizontalLegendBand`, `profileStack`;
  `ui/charts/managedChartConversion.test.ts`; `ui/charts/ManagedChartRenderer.test.tsx`.
- **Interaction test required (behavior/artifact level):** measure **adjacent full tick rectangles**
  (reconstructed from the figure handed to Plotly, centre ± lines × advance) at 390 and both profiles —
  must **fail pre-fix** (29 adjacent overlaps from the false two-line pitch) and pass after; and a test
  that the `needPx` envelope is not used directly as figure height — **fails pre-fix** (`expected 486 to
  be greater than or equal to 580`-class assertion on plot area) and passes after. Do **not** pin a
  fixture-specific wrap length; assert width/typography sensitivity.
- **Verification commands:** `cd C:\py_dev\mkobi\frontend; npx vitest run src/features/dashboards/ui/charts src/features/dashboards/model src/features/dashboards/__tests__/ManagedDashboardView.test.tsx`;
  `.\Makefile.ps1 fe-lint`; `npm run build`; plus `.\Makefile.ps1 test` is not applicable (frontend-only).
- **Research question (from code first):** *what are Plotly 3.5.1's actual rendered line-advance and
  legend clip-rectangle semantics for a wrapped `<br>` tick at 12 px (screen) / 17 px (PDF), so row
  pitch and the legend envelope can be derived from real geometry instead of the split-`<br>` count +
  per-line line-box?* (Prior research: `.ai/tmp/research-160.md`, `research-160-floor.md`.)

### 163 — Place full G11 point labels without collisions
- **Failed criteria (quoted):**
  > "Automatic PDF G11 is 1576 px, but the same converter at a legal 550 px content ceiling places all 30 labels. The ladder still skips compact feasible frames and forces chart_label_floor refusal."
  > "freeColumnsFor performs uncharged marker-band checks over every pixel column. Thirty varied-width labels execute 3215520 such checks across three attempts while reporting 4626 comparisons, exceeding even three per-attempt budgets."
  > "The rotated Y caption intersects the native 60 tick in the small real SVG at 1920 and 390, also visible in PDF page 6."
- **`revision_instructions` (verbatim):** use small monotonically increasing geometric height steps over
  the legal interval, at most eight attempts, reserving a final attempt for the authoritative ceiling;
  never jump directly from one line of growth to the stacked estimate; no fixture-specific height rule;
  replace the per-pixel free-column scan with a **finite useful set derived from plot/marker boundaries
  and nearby origins**, cache reusable bands per attempt, and charge obstacle checks during candidate
  **generation as well as placement** to the same 100000 per-attempt budget; keep the 64 true-total
  candidate budget, authoritative caller/whole-figure ceiling, exact frame reprojection, native analytic
  data and full labels; make statistics/comments honest about per-attempt units (do not exempt or clamp);
  place the full rotated Y caption in the outer part of the existing left band with typography-aware
  clearance from the native tick rail (keep centred, no parallel axis engine).
- **Named files/symbols:** `ui/charts/managedScatterLabels.ts` — `freeColumnsFor`, `heightCandidates`,
  `LABEL_CANDIDATE_LIMIT` (64), `LABEL_COMPARISON_LIMIT` (100 000), `LABEL_HEIGHT_ATTEMPT_LIMIT` (8),
  `placeScatterLabels`; the Y-caption placement in `managedChartV2Figure.ts` `profileScatterFigure`;
  `ui/charts/managedScatterLabels.test.ts`; `ui/charts/managedChartConversion.test.ts`;
  `ui/charts/ManagedChartRenderer.test.tsx`.
- **Interaction test required (behavior/artifact level):** (a) the exact preserved `ordinary30` fixture at
  **PDF width 1600** — automatic discovery must choose a compact fully-labelled frame compatible with the
  real 9 pt floor, **fail pre-fix** (1576 px / `chart_label_floor`) and pass after; (b) an **honest budget
  witness** — 30 varied-width labels at 390 must report `stats.comparisons < 100000` with obstacle checks
  charged during generation, **fail pre-fix** (reports 4626 while doing 3 215 520) and pass after;
  (c) a caption/tick clearance case, **fail pre-fix** (intersection) and pass after.
- **Verification commands:** `cd C:\py_dev\mkobi\frontend; npx vitest run src/features/dashboards/ui/charts src/features/dashboards/model`;
  `.\Makefile.ps1 fe-lint`; `npm run build`. Note: this selection reaches `model/managedExportRenderPlan.repair.test.ts`
  — see §4.
- **Research question (from code first):** *what finite, boundary-derived set of free columns (plot/marker
  edges, candidate origins) reproduces every legal column the per-pixel scan currently finds, so 30/60-point
  fixtures stay feasible under 64/100000/8 while obstacle checks are honestly charged to the same
  per-attempt budget?* (Prior research: `.ai/tmp/research-163b.md`.)

---

## 3. Cross-task coordination (order-sensitive ownership)

- **Nobody depends on a fixture text length.** 160's Av-band work must derive the right band from the
  selected profile's **full text width + paper offset**, not from one fixture's `Av 20 s` string; 163's
  caption work must place the caption from the left band + tick-rail clearance, not from a label length.
- **167 changes label text** (`Av 20 s`, `50%`, `4%`). It lands **first**, so 160/163 fixtures already
  read whole-number text.
- **Ownership of shared test expectations:**
  - **167 owns** every decimal-format expectation in `managedChartConversion.test.ts` —
    `lines 138, 346, 435, 816, 817, 839, 1721` currently assert `'50.0%'`, `'12.5%'`, `'25.0%'`,
    `'100.0%'`, `'40.0%'`, `'0.0%'`, `'25.0%'`. 167 rewrites these; 160/163 **must not** re-edit them.
  - **160 owns** the G05/G06 tick-rectangle, row-pitch, legend-envelope and Av-band expectations.
  - **163 owns** the `ordinary30`/`dense60` placement, comparison-budget, leader and caption expectations,
    and **`managedScatterLabels.ts` exclusively**.
  - **Known cross-task seam (`managedExportRenderPlan.repair.test.ts`, `model/`):** 163's improved
    placement previously invalidated two premises there (an 8-point scatter no longer grows at 1600) —
    the round-2 163 commit adjusted them. **163 owns** any further premise update to that file in this
    round; 165 only *reads* it. Flag it in 163's delivery report.
  - **`model/managedDashboardPdfPlan.test.ts`** is the unrelated dirty file — **nobody** edits it.
- **160's dense-PDF evidence is read by 164/165**: 160's test now asserts an honest **`chart_label_floor`
  refusal on G11** (not a document pass). 163 changing G11's height may flip that assertion; **163 owns
  the coupled update** and must name the coupling in its report.

---

## 4. No-coding block for 164 / 165 (Codex verification only)

These files carry `executor: Codex`, `type: verification`, **no `failed_criteria`**. Do not dispatch
to an implementor.

- **165 — `verified_pending_dependencies`.** `blocked_by: ['160','163']`. Codex must: consume the
  corrected actual producer geometry through the existing pure plan (`managedExportRenderPlan.ts`) and
  the real page planner (`planManagedPdfPages`); confirm shared-estimator equality, immutable
  constraints, the small eleven-family plan and dense pre-render refusal. **Unblocked when 160 and 163
  pass.** No additional planner implementation.
- **164 — `partial_acceptance`.** `blocked_by: ['160','163','165','167']`; `depends_on: ['165','167']`.
  Codex must run the full corrected visual/metadata artifact matrix after the geometry + integer-label
  changes: real G01/G05/G10/G11 PNGs and the full PDF, comparing rasterized pages with the reference and
  checking exact snapshots/fonts/geometry. **Unblocked when 160, 163, 165 and 167 all pass.** A parser-only
  pass is explicitly not a raster design acceptance.

---

## 5. Status table

| Task | Kind | Executor | Depends on | Status | Definition of done |
| --- | --- | --- | --- | --- | --- |
| 167 | implementation (new) | DeepSeek | — | pending | Whole-number `%`/absolute/`Av` labels through the shared formatter; no `-0`; null preserved; raw arrays/`customdata`/snapshots unchanged; 99/101 allowed; formatter test + conversion/export/fe-lint/build green |
| 160 | implementation (reopened) | DeepSeek | — | pending | Width/typography-derived wrap (no `/ids.length`); real row pitch; `needPx` used as envelope not figure height; full Av band at both profiles; `x=1.025`/rank/axes/palettes/caps preserved; tick-rect + envelope tests fail→pass; lint/build green |
| 163 | implementation (reopened) | DeepSeek | 155/161/162 (done) | pending | Geometric ≤8-step ladder finds compact PDF frame; finite boundary-derived columns with obstacle checks charged to the same 100000 budget; 64 total; caption clear of tick; 2400 bound; tests fail→pass; lint/build green |
| 165 | verification | **Codex** | 160, 163 | pending | Real producer geometry consumed through the pure plan + page planner; estimator equality/immutability/refusal confirmed |
| 164 | verification | **Codex** | 160,163,165,167 | pending | Full PNG/PDF artifact matrix passes on the corrected geometry + integer labels |

**Risk register:**
- **Shared-file churn** — 167/160/163 all touch `managedChartV2Figure.ts` + `managedChartConversion.test.ts`;
  serialize strictly, one implementor.
- **Legend envelope vs entry height** — 160 must add top/bottom/anchor room **once**, not reuse `needPx` as
  figure height (the 486 vs 580 px clip).
- **Geometric step ladder vs 8 attempts** — 163 must keep ≤8 attempts with the ceiling reserved last; no
  fixture-specific step.
- **Charging obstacle checks** — 163 must charge generation + placement to the same 100000 per-attempt
  budget without clamping reported counters.
- **Integer labels changing fixture text** — 167 altering `'50.0%'`-style strings can break 160/163 fixture
  assertions; 167 lands first and owns those expectations.

---

## 6. Agent assignments and rationale (decisive)

| Task | Agent | Research |
| --- | --- | --- |
| 167 | **1 implementor** (DeepSeek) | **None.** Pure formatter change; fully specified. |
| 160 | **1 implementor** (DeepSeek) | **Research needed (code first)** — Plotly rendered line-advance + legend clip-rectangle semantics; runs before editing. |
| 163 | **1 implementor** (DeepSeek) | **Research needed (code first)** — finite boundary-derived column set + honest per-attempt budget charging; runs before editing. |
| 165 | **Codex** | None (acceptance only). |
| 164 | **Codex** | None (artifact matrix only). |

**Where research is needed:** 160 (wrap/gutter from real width + legend envelope) and 163 (column set +
budget charging). **Where it is not:** 167 is a pure formatter change. Launch at most one research
subagent per implementation task, serially, and exactly one implementor at a time — order 167 → 160 → 163.

Signed: planner
