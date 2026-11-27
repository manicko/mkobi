# Dashboard rendering boundaries — round 2 repair roadmap (166, 162, 160, 163; 164/165 verification)

**Objective:** repair the four tasks Codex reopened/created in the post-`2d5592f7` review
(`codex/62`), then hand each back to Codex for recheck. Coding remains only for **166, 162, 160,
163**. **164/165 are Codex verification-only** — their code is at HEAD; do not redispatch them.

**Relation to `codex/62`:** `.ai/plans/codex/62-dashboard-rendering-boundaries.md` is the
authoritative review that produced every `codex_review_2d5592f7` block. This plan only sequences
and specifies that work; it does not re-derive it.

**Relation to plan 58:** `.ai/plans/58-dashboard-design-v2-repair.md` was **round 1** (reopened
from `codex/61`). This is **round 2**: round-1 repairs are at HEAD; the new
`codex_review_2d5592f7` blocks reopen 160/162/163, add 166, re-own 164/165 as verification. Plan
58 is read for context only and is **not** modified.

**HEAD baseline:** `2d5592f7` (`2d5592f772d7b197204ffaabfc38513237171775`, branch `feat/react`).

**Authoritative inputs:** audit `.ai/tmp/audit-166.md` (per-task revision verdicts); review
`.ai/plans/codex/62-dashboard-rendering-boundaries.md`; tasks
`.ai/tasks/todo/160,162,163,164,165,166-*.yaml`. **Stale premise excluded:** the "two pre-existing
22 pt failures" claim in the `repair_20261124` blocks is **false at HEAD** (audit §6.1:
`model`+`charts` = 505/505) — **do not budget around it**.

**Canonical task location:** `.ai/tasks/todo/160,162,163,164,165,166-*.yaml`; never `.ai/tasks/done/`.

---

## 1. Ordered execution graph

Project rule: **max 2 subagents, exactly 1 implementor at a time**. So the "disjoint chains"
below are **file-disjoint**, not concurrent implementors — one implementor serializes them.

```
Chain A (renderer)  166
Chain B (charts)    162 -> 160 -> 163          (shared chart files, strict serial)
Verification        164  after 166   (small PDF) ; final matrix after 165
                    165  after 160+162+163
```

**Disjoint chains:**
- **Chain A — 166 alone.** Owns `managedChartExportRenderer.ts` (+ its test); no overlap with
  Chain B; the only task that unblocks 164's small-document PDF.
- **Chain B — 160/162/163.** All three write `managedChartV2Figure.ts`; 160 and 163 also write
  `managedChartConversion.test.ts`. **Must serialize:** `162 -> 160 -> 163`.

**Must serialize:** with one implementor 166 runs first (shortest, unblocks 164). Within Chain B
the order is forced by shared files (162's `validViewport`/`viewportFrame` substrate that 160/163
build on) and by `163 depends_on [155,161,162]` (155/161 done).

**After coding:** 164 (Codex small PDF) fires immediately after 166, **not** after Chain B; 165
(Codex acceptance) fires only after 160+162+163 are green.

---

## 2. Per-task specifications

### 166 — Detach immutable planned figures at the Plotly image boundary
- **Failed criterion (`codex_review_2d5592f7`; report `codex/62` §Remaining work row 166):**
  > "The image adapter only spreads top-level data/layout. Plotly mutates nested figure objects
  > while normalizing them. Deeply detach mutable renderer input at that boundary, preserving the
  > frozen accepted plan; require a real production PDF retest, not a successful stub encoder."
- **Revision instructions (task YAML):** deeply copy the compiler-owned serializable **data and
  layout** before Plotly; `structuredClone` suffices. Build the **static config separately** (it
  holds callable entries `structuredClone` would throw on). **No clone before** pixel/dimension
  admission (`refusalFor`). Clone failure uses the existing typed refusal + finally-cleanup path.
  No clone framework/package/setting/snapshot.
- **Files/symbols:** `ui/charts/managedChartExportRenderer.ts` → `imageFigure`, `renderPng`;
  `ui/charts/managedChartExportRenderer.test.ts`; optionally
  `ui/managed/useManagedChartPngAction.ports.test.ts` (narrow production-port coverage).
- **Dependencies:** none (`depends_on: []`). Unblocks 164.
- **Risk (high blast radius, simple change):** the shared `renderPng` serves **both** content PNG
  and the dashboard PDF. Too-shallow clone leaves the bug; clone-before-admission changes refusal
  semantics; cloning the **whole** figure throws on callable config. Keep the plan frozen and
  byte-equivalent.
- **Interaction test required (behavior level):** inject a Plotly port performing **representative
  NESTED normalization writes** (add to a `data[i]` array, mutate `data[i].marker.color`, mutate
  `layout.font`, mutate an axis) against a **genuinely deeply frozen** managed figure (as
  `managedExportRenderPlan.deepFreeze` produces it). Render must **succeed**; afterwards the
  original must still be frozen (`Object.isFrozen` on nested paths) and **deep-equal a pre-render
  snapshot**. A **no-op port is explicitly not evidence** (task note, audit §2). The regression
  must **fail on the current shallow-spread implementation** and pass after detachment.
- **Verification:** `cd C:\py_dev\mkobi\frontend; npx vitest run src/features/dashboards/ui/charts/managedChartExportRenderer.test.ts src/features/dashboards/ui/managed/useManagedChartPngAction.ports.test.ts`;
  `.\Makefile.ps1 fe-lint`; `npm run build`.
- **Research question (resolve from code first):** *In `imageFigure`, where does the shallow spread
  (`[...figure.data]`, `{...figure.layout}`) sit relative to `refusalFor(request)`, and which
  callable entries does `figure.config` carry that make cloning config unsafe?*

### 162 — Supply real logical viewports (remove the invented ceiling)
- **Failed criterion to satisfy (`codex_review_2d5592f7`, quoted once):**
  > "settledFrame invents a ceiling from the default-width compiler output: width332 + height1096
  > yields zero labels; uncapped width332 yields 30 labels at height1748."
- **Revision instructions:** pass the measured width as an **intrinsic screen-size request**
  without promoting a computed/default or previous layout height to a **caller-authored ceiling**.
  Only an **explicitly supported caller bound** may remain; the global whole-figure limit stays
  authoritative. Retain wide shrinking, width dedupe, zero/nonfinite/unmount guards, fixed-export
  compatibility, zero analytic requests. Do **not** solve it by accepting a typed limit where the
  same legal compiler input demonstrably fits.
- **Files/symbols:** `ui/charts/ManagedChartRenderer.tsx` → `settledFrame`, `useLogicalViewport`;
  `ui/charts/managedChartV2Figure.ts` → `validViewport`, `viewportFrame`, `viewportCeiling`;
  `ui/charts/managedChartFigureType.ts`; `ui/managed/ManagedChartRenderer.test.tsx`.
- **Dependencies:** none in-file before it (starts Chain B).
- **Risk (high):** removing the ceiling may stop honoring a **genuine** caller bound (fixed
  export) or re-introduce unbounded growth; over-tightening keeps the false 1096 cap. The
  "explicit caller bound vs computed default" distinction must not widen the public type.
- **Interaction test required (behavior level):** through the **real renderer + real converter**,
  drive an actual **332 px content width on a 390 screen** and assert all ordinary-30 labels are
  placed within height ≤ 2400 with **no false 1096 cap**; then widen → narrow again and assert the
  compact wide result returns and resize issues **zero** requests. Retain the existing explicit
  caller-frame case (a 960×1200 caller frame stays a ceiling).
- **Verification commands:** `cd C:\py_dev\mkobi\frontend; npx vitest run src/features/dashboards/ui/charts`;
  `.\Makefile.ps1 fe-lint`; `npm run build`.
- **One research question:** *At the `ManagedChartRenderer`/`managedChartV2Figure` boundary, how
  can the code distinguish an explicitly caller-authored viewport bound from a computed/default
  height (today `declared?.height` is the current rendering's own output) without widening the
  `ManagedFigureViewport` type?* (audit §1 162 confirms the invented ceiling at `settledFrame`).

### 160 — Keep full legends readable and align paired structure plots
- **Failed criteria to satisfy (`codex_review_2d5592f7`, quoted once):**
  > "At 390 each G05/G06 chart has 29 adjacent group-label overlaps: narrower wrapping still uses
  > a fixed row pitch."
  > "The 1.9 em right-legend reservation produces G01 height 1040 for 30 ordinary entries and
  > makes the dense PDF fail its actual 9 pt floor at every tested width."
- **Revision instructions:** (1) derive paired **row pitch** from max full wrapped line count ×
  typography + small inter-row gap, used in total height and matching baselines; preserve the
  usable bar width and Av rail; (2) use actual logical width + selected typography in **both** UI
  and headless/PDF group-label geometry — drop the fixed 18/25-char fallbacks where width is known;
  (3) replace the blanket **1.9 em** estimate with the pinned Plotly ordinary-entry geometry
  `max(fontPx*1.3*lineCount, 16) + 3` per entry + actual container/title/group padding and needed
  plot margins once; keep a justified safety allowance verified against real rendered bounds.
  **No magic-factor reduction, no font/floor change.**
- **Files/symbols:** `ui/charts/managedChartV2Figure.ts` → `rightLegendHeight`, `marketStack`,
  `comparableBars`, `profileStack`, `horizontalLegendBand`, `topLegendMargin`,
  `HORIZONTAL_ROW_PITCH_PX`, `LEGEND_LINE_PITCH_EM`; `ui/charts/managedChartConversion.test.ts`;
  `ui/charts/ManagedChartRenderer.test.tsx`.
- **Dependencies:** after **162** (serial on `managedChartV2Figure.ts`).
- **Risk (high):** the 1.9 em legend pitch and the 24 px fixed row pitch are the exact objects
  reopened; changing the row pitch changes paired baselines and height; the legend reservation
  interacts with the **9 pt PDF floor** — a reservation that is too small hides entries, too large
  wastes the page and can still fail the floor. G05 absolute bar values, Av rail, order, Others,
  and 100-percent widths must stay.
- **Interaction test required (behavior level):** (a) a narrow-pair fixture at 390 asserting **zero
  adjacent full-tick-rectangle overlap** for G05/G06 with all labels present (compare full rects,
  not centres); (b) a dense-PDF fixture asserting the **actual 9 pt floor** is met with the new
  pinned reservation at each tested width; (c) a row-pitch case derived from wrapped-line count
  that fails the fixed-pitch rule; (d) a paired-alignment case (equal pitch/gutter/top band).
- **Verification commands:** `cd C:\py_dev\mkobi\frontend; npx vitest run src/features/dashboards/ui/charts`;
  `.\Makefile.ps1 fe-lint`; `npm run build`.
- **One research question:** *What is Plotly 3.5.1's pinned ordinary-legend-entry height as the
  installed `components/legend/draw.js` actually renders it (lineCount 1 vs 2, per-entry plus
  container/title/group padding), so the reservation matches real box heights instead of the
  1.9 em factor?* (audit §3 explicitly requires this research).

### 163 — Place scatter labels without collisions (combined 64-candidate budget)
- **Failed criteria to satisfy (`codex_review_2d5592f7`, quoted once):**
  > "The solver reports 101 candidates per label: separate 64-entry grid/free passes breach the
  > unchanged total 64 contract."
  > "The one-column minimum drives a height jump which can skip useful compact two-dimensional
  > layouts; estimated minimum can also exceed a caller ceiling."
  > "Visible leaders are repaired, but top-first free-cell sampling can produce gratuitously long
  > leaders when nearer legal placements exist."
- **Revision instructions:** (1) one **combined total 64-candidate budget** across grid/free
  strategies, ranked deterministically nearest-first — **never hide extra evaluations by clamping
  stats**; (2) **≤8 increasing height attempts** over the legal interval with intermediate compact
  fits; a minimum estimate may **not** raise `maxHeight`; (3) preserve paper line leaders, true
  coords/hover, all labels, the **2400 whole-figure bound**; prefer nearer feasible labels; no new
  solver, no limit raise.
- **Files/symbols:** `ui/charts/managedScatterLabels.ts` → `candidateOffsets`,
  `freeCellCandidates`, `placeScatterLabels`, `LABEL_CANDIDATE_LIMIT`; `ui/charts/managedChartV2Figure.ts`
  (scatter figure path); `ui/charts/managedChartConversion.test.ts`.
- **Dependencies:** after **162** (hard, `depends_on [155,161,162]`) and serial after 160 on the
  shared figure file. Lands **last** among coding tasks.
- **Risk (high):** the two 64-entry passes are the live defect; folding them into one budget can
  starve deep rows (the round-1 HOLD on the board showed grid/free regressions at wide *and* narrow
  widths). The one-column minimum jump and the caller-ceiling interaction (`maxHeight 200` observed
  attempts at 100 and 340) are exact reopened behaviours.
- **Interaction test required (behavior level):** (a) kill the **101-candidate witness** and assert
  actual **total attempts ≤ 64** across grid+free; (b) a **tight caller ceiling** case (maxHeight
  200) asserting the solver never projects above the frame and still finds a compact fit where one
  exists; (c) nearest-first: a case where a near legal placement exists must not choose a distant
  top-first cell; (d) final-frame clearance at screen11/PDF17 narrow/wide + ordinary30/dense60.
- **Verification commands:** `cd C:\py_dev\mkobi\frontend; npx vitest run src/features/dashboards/ui/charts src/features/dashboards/model`;
  `.\Makefile.ps1 fe-lint`; `npm run build`.
- **One research question:** *How should one combined 64-candidate budget interleave grid and
  free-interval cells so nearer feasible placements are ranked ahead of distant ones
  deterministically, while guaranteeing the 390 free-column is still reached within the cap?*
  (audit §3 requires this; the round-1 board HOLD documents the starve failure mode).

---

## 3. No-coding block — 164 and 165 (Codex verification only)

**Neither 164 nor 165 may be dispatched to an implementor.** Both YAMLs now carry
`executor: Codex`, `type: verification`. Their code is at HEAD; only Codex acceptance remains.

- **165 — `verified_pending_dependencies`.** Evidence Codex needs: the shared heterogeneous
  estimator and pure-plan repairs re-verified (one-chart result agrees at `105508864` B), then
  **final acceptance only after 160+162+163 pass** (`blocked_by: [160,162,163]`). Re-evaluate real
  geometry feasibility once the three geometry repairs land. **Unblocked by: 160, 162, 163.**
- **164 — `verified_pending_artifact`.** Evidence Codex needs: run the **real small eleven-family
  production PDF immediately after 166** (even while 165 waits), then the **full artifact matrix
  and final acceptance after 165**. Verified code scope already passes (17 px → 12.75 pt reporting,
  per-image admission). **Unblocked (small PDF) by: 166.** **Final matrix unblocked by: 165.**
- **Limit to respect (audit §6.2):** the real eleven-family captured fixture is **absent from the
  repo**; a real small-document reproduction is **Codex-browser-only**. Do not attempt to fabricate
  it from the committed tree; do not claim a PDF pass from a fake Blob or a dense print-floor
  refusal (also stated in 166's acceptance_criteria).

---

## 4. Status table (preset pending)

| id | status | commit | notes |
|----|--------|--------|-------|
| 166 | **done** | `a0b27ef5` | `structuredClone` of data+layout only, inside the inner try after admission; config built separately; frozen source proven still frozen + byte-equivalent. Evidence: `.ai/tasks/done/166-*_DONE.yaml::repair_20261124b` |
| 162 | **done** | `580d2d8c` | `settledFrame` deleted; only a caller-authored viewport can supply a height; 332 px => 2074 px / 30 labels (measured after 163). Evidence: `.ai/tasks/done/162-*_DONE.yaml::repair_20261124b` |
| 160 | **done** | `ecc9ece0`, `85d38670` | pinned per-entry legend geometry (G01 PDF 1040->772), `groupRowPitch` from wrapped lines, width-aware wrapping; dense-PDF test re-grounded on the real planner: G01 crosses 9 pt, G11 is the sole refusal (owned by 163). |
| 163 | **done** | `3e1f6d6f` | one <=64 nearest-ranked budget (tried 58/62/37/47), caller ceiling no longer raised (`[100,200]`), nearest-legal cell instead of top-first; G11 height unchanged. Found+fixed a sub-pixel collision band regression. |
| 164 | verification-only | — | Codex; small PDF after 166, matrix after 165. |
| 165 | verification-only | — | Codex; acceptance after 160+162+163. |

---

## 5. Definition of done (mirrors each task's `acceptance_criteria`)

- **166:** mutation regression **fails before / passes after**; **frozen source stays
  byte-equivalent and frozen**; covers ordinary mutable input, clone refusal, rejected Plotly
  promise, busy-state release, refusal-before-clone/load; content PNG and PDF share one renderer;
  lint + build pass. **Do not claim a PDF pass from a fake Blob; a dense print-floor refusal is not
  successful encoding.**
- **162:** at the real 332 px / 390 screen, all ordinary-30 labels within 2400 with **no false 1096
  cap**; widen → narrow returns the compact result with zero requests; guards + fixed-export
  compatibility retained; lint + build pass.
- **160:** at 390, G05/G06 **zero adjacent full-tick-rectangle overlap** with all labels present;
  dense PDF meets the **actual 9 pt floor** at every tested width; paired rows aligned; no font/floor
  change; lint + build pass.
- **163:** **total attempts ≤ 64** (101-candidate witness dead); ≥1 compact intermediate fit;
  tight caller ceiling respected (min estimate never raises `maxHeight`); nearer labels preferred;
  paper leaders, hover, all labels, ≤2400 figure bound retained; lint + build pass.
- **164 / 165:** Codex artifact/acceptance verdicts per §3 — no coding; do not redispatch.

---

## 6. Risk register

| # | Risk | Mitigation |
|---|------|-----------|
| R1 | **166 `structuredClone` on static config** throws on callable config entries | Build `config` **separately** (shallow is fine); clone **only** `data`+`layout`; clone strictly **after** `refusalFor`. |
| R2 | **160 1.9 em legend / 9 pt floor interaction** — pinned geometry may over/under-reserve | Reuse one pure estimate of Plotly's `max(fontPx*1.3*lineCount,16)+3`; validate against **real rendered** legend bounds at both profiles; no magic-factor cut. |
| R3 | **162 ceiling removal → height collapse to zero labels** (uncapped invents nothing but a genuine caller bound must still bind) | Remove only the **computed/default** ceiling; keep an **explicit caller bound**; assert 332→30 labels at ≤2400. |
| R4 | **163 combined-64 starves deep rows** (round-1 board HOLD) | Deterministic nearest-first ranking across grid+free in **one** budget; assert the 390 free-column is reached and total attempts ≤64. |
| R5 | **163 one-column minimum jump / min estimate > caller ceiling** | ≤8 attempts with intermediate compact fits; min estimate may **not** raise `maxHeight`. |
| R6 | **Chain B file churn** (160/162/163 share `managedChartV2Figure.ts`) | Strict serial 162 → 160 → 163; rebase the file between writers. |
| R7 | **Stale "22 pt failures" premise** carried forward from round 1 | Excluded per audit §6.1; baseline is 505/505 green — do not reserve budget. |

**Order-changing risk:** none. No risk justifies reordering; the only coupling (Chain B shared
files) is already serialized, and 164/165 have no coding weight.

---

## 7. Agent assignments & rationale (decisive)

| Task | Agents | Rationale |
|------|--------|-----------|
| **166** | **Implementor** (+ Codex) | Simple, single file, `structuredClone` is standard; **no Researcher needed** — the only open question is callable-config handling and it is already answered in the task. |
| **162** | **Implementor** (+ Codex) | The edit is scoped to the renderer/figure ceiling seam; the one research question is answerable from code. **No Researcher needed.** |
| **160** | **Researcher** + Implementor (+ Codex) | The pinned Plotly 3.5.1 ordinary-entry geometry must be read from the installed source — a wrong factor is expensive. Research is **warranted**. |
| **163** | **Researcher** + Implementor (+ Codex) | Highest complexity; the single-budget ranking and the 390 reachability were the round-1 failure. Research is **warranted**. |
| **164 / 165** | **Codex only** | Verification-only; code already at HEAD. **No Implementor, no Researcher.** |
| all | **no Planner sub-agent, no Auditor** | Scoping done here; audit already produced `.ai/tmp/audit-166.md`. |

**Where a Researcher is unnecessary:** **166 and 162** — both questions are directly answerable
from code by the implementor at low cost; dispatching a Researcher there is ceremony.

**Research already dispatched (avoid duplication):** a `researcher` subagent "Research 166
detachment boundary" is already running on the board — reuse its answer for 166; do not spawn a
second.

Signed: planner
