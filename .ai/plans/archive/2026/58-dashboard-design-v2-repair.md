# Dashboard design v2 — repair roadmap (156, 160, 162, 163, 164, 165)

**Objective:** repair the six reopened DV2-3C/3D/4 tasks so each recheck finding
(`.ai/plans/codex/61-dashboard-design-repair-recheck.md`, 2026-11-23) is fixed against the
real production boundary, then hand each back to Codex for recheck.

**Supersedes / relates to:** `codex/61-dashboard-design-repair-recheck.md` (authoritative
reopen verdict — supersedes `codex/60` for these six). This roadmap does not rewrite or
supersede those files; it sequences the repair work they prescribe.

**HEAD baseline:** `05934bb4` (Tech Lead restored the export shell to a compiling state).
`df028947` is the revision Codex rejected; BLOCKER-1 (broken working tree) is resolved and
is **not** part of this plan.

**Canonical task location:** `.ai/tasks/todo/156..165-*.yaml` (the `_DONE.yaml` copies were
removed; do not dispatch against `.ai/tasks/done/`).

**Audit:** `.ai/tmp/audit-156-165.md`. Recheck findings = audit §5 BLOCKER-2 / codex/61 §Verdicts.

---

## 1. Ordered execution graph

Project rule: **max 2 subagents, exactly 1 implementor at a time** → "parallel" waves below
execute as one implementor serialized across chains; the `∥` marks safe disjoint chains,
not concurrent implementors.

```
Wave 1  156  ∥  162  ∥  165        (three disjoint chains; one implementor, serial in practice)
Wave 2  160  (after 162)   ·  164 (after 165)
Wave 3  163  (after 160 + 162)
```

**File chains (strict serial — shared files):**
- **charts chain:** `managedChartV2Figure.ts` + `managedChartConversion.test.ts` →
  **162 → 160 → 163**.
- **model/export chain:** `managedDashboardExport.ts` → **165 → 164**.
- **cross-chain conflict:** `ManagedDashboardView.tsx` is touched by both **156** and **160**;
  whichever of the two runs second rebases that one file (or serialize just that file).

Dependency reality vs YAML: `165 depends_on [160,162,163]` in the todo header conflicts with
codex/61 which says repair 165 (shared estimator) **first**, then 164 consumes it. This plan
follows codex/61: 165's only blocker is the estimator, so it runs in Wave 1 on the model chain;
`managedExportGeometryPolicy.ts`/`managedDashboardExport.ts` do not overlap 160/162/163.

---

## 2. Per-task repair blocks

### 156 — Match the compact category and entity selection design
- **Recheck finding to fix:** the view synthesizes raw-ID labels and **never supplies
  `selectedLabels`** from production, so selecting "Friendly category A" then searching for B
  changes the closed display to raw `category-a` (codex/61 §156).
- **Files/seams:** `ManagedV2MultiSelect.tsx::managedMultiselectSummary`/`renderValue`;
  `ManagedDashboardFilters.tsx::selectedLabels`; `ManagedDashboardView.tsx` (`label: valid` /
  `label: id` synthesis sites); `managedDashboardPairFrames`-free. Snapshot of accepted option
  labels must live behind the **existing controller/view boundary**, scoped to
  actor/dashboard/authority, pruned of unused values.
- **Depends on:** none (Wave 1; independent chain).
- **Risks:** must not add an endpoint or a second unused prop; must not regress the already
  passing shrink (F-156a) and Escape/focus (F-156b) fixes.
- **Interaction tests (behavior only):** through real `ManagedDashboardView` with the real
  selection/search response path and **no manually supplied `selectedLabels`**: select A,
  search B, close, prove A keeps its friendly label; assert scope/authority-change cleanup and
  focus return. Keep the existing shrink + Escape cases.
- **Verify:** `npm --prefix frontend exec -- vitest --root frontend run src/features/dashboards/__tests__/ManagedDashboardView.test.tsx`; `\.\Makefile.ps1 fe-lint`; `npm --prefix frontend run build`.
- **Agent note (one research question for Implementor):** *Which existing production
  authority-scoped seam (dashboard/actor/authority) already retains accepted option labels, so
  the compact control shows friendly labels without a new endpoint?*

### 162 — Supply real logical viewports to the shared V2 figure builder
- **Recheck finding to fix:** the screen adapter seeds height at fallback width 960 then pins
  that enlarged height via ResizeObserver, so a 30-point screen stays **2536 px at 1920/1366**
  instead of settling to the compact height the measured width allows (codex/61 §162).
- **Files/seams:** `managedChartFigureType.ts::ManagedFigureViewport`/`ManagedFigureSizing`;
  `ManagedChartRenderer.tsx::useLogicalViewport`; `managedChartV2Figure.ts::validViewport`;
  `managedDashboardExport.ts::figureFor`.
- **Depends on:** none (Wave 1, charts chain head).
- **Risks:** shrinking must be possible when width grows; do not feed an old enlarged height
  back as a new sizing request; keep content-vs-fixed export distinction byte-identical.
- **Interaction tests (behavior only):** real renderer+converter wiring resize
  narrow→wide→narrow proving a previously enlarged/limited G11 returns to compact geometry;
  zero XHR; retain zero/nonfinite/dedupe/unmount and fixed-caller exactness.
- **Verify:** `npm --prefix frontend exec -- vitest --root frontend run src/features/dashboards/ui/charts src/features/dashboards/model/managedDashboardExport.test.ts`; fe-lint; build.
- **Agent note:** *How should screen size discovery feed width without pinning a stale enlarged
  height — discover intrinsic geometry at the measured width, then settle the final frame?*

### 165 — Plan readable content export geometry within existing job budgets
- **Recheck finding to fix:** the planner's `estimateBuffer` = `overhead + images*5` omits the
  largest-image encoding workspace — a 1600×1000 one-chart plan reports **99,115,264 B** vs the
  shared estimator's **105,508,864 B** (missing **6,393,600 B**) (codex/61 §165).
- **Files/seams:** `managedExportRenderPlan.ts::planManagedExportRender` (internal
  `estimateBuffer`); `managedExportGeometryPolicy.ts::estimateManagedExportWorkingBytes` (the
  shared leaf estimator to make exact and reuse); `managedDashboardExport.ts` re-exports.
- **Depends on:** none for this repair (Wave 1, model/export chain head).
- **Risks:** one shared estimator only (RGBA + retained data URLs over summed pixels + largest-
  image encoding workspace + fixed overhead once); one-chart plan must equal the existing
  model exactly; keep empty/status gate, deep-freeze, readability witness, finite width search,
  dependency leaf separation; no limit change.
- **Interaction tests (behavior only):** one-chart equality with the existing estimator;
  differing-height per-image accounting; empty/status overhead; retained bytes;
  heterogeneous cases that must not collapse to max-height×count; refusal before render. Do
  **not** restate the defective width-by-one formula.
- **Verify:** `npm --prefix frontend exec -- vitest --root frontend run src/features/dashboards/model`; fe-lint; build.
- **Agent note:** *What single shared heterogeneous-image estimator must the planner reuse so a
  one-chart plan equals the existing model and heterogeneous images are not max-height×count?*

### 160 — Keep full legends readable and align paired structure plots
- **Recheck finding to fix:** the pair frame ignores real width — the view passes constant
  `slotWidth = 620` and `plotWidths` has no consumer — so at 390 the G05 chart spends 218 px on
  labels + 96 px on the Av rail leaving a bar sliver, and the top band is derived from group
  count instead of legend content (codex/61 §160).
- **Files/seams:** `managedChartPairFrame.ts::resolvePairFrame`; `managedDashboardPairFrames.ts::pairFramesFor`;
  `managedChartV2Figure.ts` pairFrame consumers; `ManagedDashboardView.tsx` (forward real slot
  width — conflict file with 156).
- **Depends on:** 162 (shares `managedChartV2Figure.ts`/`managedChartConversion.test.ts`).
- **Risks:** shared-file churn with 162/163; must derive wrap/gutter from actual card width +
  typography + full labels; remove unused `plotWidths`/redistribution fields if no consumer
  is needed (do not add a layout framework); preserve desktop zero-drift and typed exhaustion.
- **Interaction tests (behavior only):** drive the pair frame through production wiring at
  different **real** slot widths and assert width changes alter wrap/gutter/plot area; assert
  top band from legend content not group count; assert narrow stacking keeps usable bar area +
  Av rail; retain desktop zero-drift.
- **Verify:** `npm --prefix frontend exec -- vitest --root frontend run src/features/dashboards/ui/charts src/features/dashboards/__tests__/ManagedDashboardView.test.tsx`; fe-lint; build.
- **Agent note:** *What real slot width exists in the layout model to replace the constant 620,
  and which value/consumer should own the removed `plotWidths`?*

### 164 — Preserve design geometry and single titles in PNG and PDF
- **Recheck finding to fix:** PDF reports **22 pt** while the actual figure font is **17 px =
  12.75 pt**; the test asserts the invented 22; `wideCaptureInput` is ten synthetic charts, not
  the real eleven families; memory admission still uses widest×tallest×count (codex/61 §164).
- **Files/seams:** `managedDashboardExport.ts::{figureFor, admit, plannedChartGeometry}`;
  `managedExportGeometryPolicy.ts::pdfPlacedLabelPtForSlot` (delete the invented 22 pt);
  `managedDashboardPdfPlan.ts`; `useManagedChartPngAction.ts::dashboardPdfPort`. Note: the
  task's stale file path `ui/managed/managedDashboardPdfPlan.ts` is really
  `model/managedDashboardPdfPlan.ts` (audit §2.2).
- **Depends on:** 165 (shares `managedDashboardExport.ts`).
- **Risks:** the inherited **22 pt→12.75 pt** swap must flow through candidate fit, preflight
  and encoding consistently; admission must consume 165's shared estimator (retained bytes);
  must keep content PNG opt-in, fixed-caller compatibility, 9 pt floor, one title per output.
- **Interaction tests (behavior only):** replace `expect(labelPt).toBe(22)` with an independent
  comparison against the renderer figure's real drawn font; add a case that would pass the
  invented 22 floor but must split/refuse at the real 12.75 pt; heterogeneous buffer admission;
  exact accepted-plan == render == encoder geometry; one PDF title per chart.
- **Verify:** `npm --prefix frontend exec -- vitest --root frontend run src/features/dashboards/model src/features/dashboards/ui/managed src/features/dashboards/ui/charts`; fe-lint; build.
- **Agent note:** *When is a real 11-family resource fixture available for integration
  evidence, and what is the actual printed point size (17 px → 12.75 pt) replacing the invented
  22 pt?*

### 163 — Place full G11 point labels without collisions
- **Recheck finding to fix:** `leaderAnnotation` emits `ax/ay` paper fractions with **no
  `axref`/`ayref`** so Plotly renders zero leaders at desktop; the search spends its budget on
  offsets that cannot fit (390 draws zero labels though 30 fit — codex/61 narrow witness); and
  the 2400 ceiling caps the **plot** not the whole figure, yielding a 2536 px figure outside
  the export bound (codex/61 §163).
- **Files/seams:** `managedScatterLabels.ts::placeScatterLabels`;
  `managedChartV2Figure.ts::{profileScatterGeometry, profileScatterFigure}` + leader emission;
  `managedChartConversion.ts` typed `label_layout_limit`.
- **Depends on:** 160 + 162 (charts chain tail; needs settled viewport + frame).
- **Risks:** heaviest task; reproject original analytic points + caption bands into **every**
  height candidate frame before searching (no second growth from stale pixels); bound the
  whole figure (subtract margins → plot ceiling); generate candidates from legal free
  columns/intervals; leaders as paper-referenced line shapes with both endpoints from the final
  frame; no jitter/top-N/truncation/limit increase.
- **Interaction tests (behavior only):** delivered `ordinary30` fixture + coincident/small/
  centred with actual whole-card width/margins and final projected marker rects; assert whole
  figure height ≤ 2400; assert leaders are paper-referenced visible line shapes; negative
  control for stale-frame growth.
- **Verify:** `npm --prefix frontend exec -- vitest --root frontend run src/features/dashboards/ui/charts src/features/dashboards/model`; fe-lint; build.
- **Agent note:** *Which Plotly shape form yields real visible paper-referenced leaders, and
  what whole-figure budget leaves a usable bar area at 390?*

---

## 3. Status table (Tech Lead updates)

| id | status | commit | notes |
|---|---|---|---|
| 156 | **done** | `4799be2f` | accepted label seam = accepted V2 option pages via exported `acceptedValueLabel`; retention in `ManagedV2MultiSelect`; no new endpoint/prop. Also fixed a JSX syntax defect in `ManagedDashboardFilters.tsx`. Evidence: `.ai/tasks/done/156-*_DONE.yaml::repair_20261124` |
| 160 | **done** | `31ea074d` | real grid slot width via `usePairedSlotWidth`; `plotWidths` removed; top band from legend content; desktop zero drift. Evidence: `.ai/tasks/done/160-*_DONE.yaml::repair_20261124` |
| 162 | **done** | `5d17c15f`, `4c5892f4` | content cell = ceiling; measured-width settle; 40/40 chart tests; 2 onePlan 22pt failures unchanged (owned by 164). Evidence: `.ai/tasks/done/162-*_DONE.yaml::repair_20261124` |
| 163 | **done** | `612e630f` | paper `layout.shapes` leaders; single re-projecting ladder; free-interval candidates (30 labels at 390); whole figure ≤ 2400. Caveat: `ordinary30` reconstructed (Codex witness dir gone) → artifact verdict is Codex's. Cross-task note: 163 updated two `managedExportRenderPlan.repair.test.ts` premises that 162/163 made false (intent preserved). Evidence: `.ai/tasks/done/163-*_DONE.yaml::repair_20261124` |
| 164 | **done** | `b48c4a4a` | single `printedLabelPt(typography)` drives fit/preflight/encoder (~12.75 pt); `pdfPlacedLabelPtForSlot` deleted; admission uses shared per-image estimator + real retained bytes. Residual: no real 11-family captured fixture in repo → Codex browser gate owns artifact verdict; `wideCaptureInput` still synthetic (documented, not relabelled). Evidence: `.ai/tasks/done/164-*_DONE.yaml::repair_20261124` |
| 165 | **done** | `3b56f3df` | additive per-image branch on the shared leaf estimator; planner reuses it; legacy uniform branch byte-identical. Open risk for 164: planner prices `encodedBytesRetained: 0` (input lacks the field). Evidence: `.ai/tasks/done/165-*_DONE.yaml::repair_20261124` |

---

## 4. Definition of done (per task)

1. The named **recheck finding is repaired** in production code, not in a prop-only test.
2. The named **behavior test fails before / passes after** against the real artifact (real
   converter, public command seam, or real view — no analytic queries or duplicated constants).
3. Frontend **lint + build + full suite** green (`fe-lint`, `npm --prefix frontend run build`,
   `npm --prefix frontend run test`).
4. Task file moved `todo/` → `done/` as `*_DONE.yaml`, `codex_recheck_20261123` superseded by
   the repair evidence (per audit §0 the todo YAMLs already carry `implementation_evidence`).
5. **One scoped commit** per task (no unrelated files, no staged unrelated work).
6. Handed to Codex recheck with the required evidence named in codex/61 §Next actions.

---

## 5. Risk register

| # | Risk | Mitigation |
|---|---|---|
| R1 | **Charts-chain churn** (160/162/163 share `managedChartV2Figure.ts` + `managedChartConversion.test.ts`) | Strict serial 162→160→163; rebase each on the previous commit before starting. |
| R2 | **156 ∥ 160 conflict** on `ManagedDashboardView.tsx` | Serialize that one file; whichever runs second rebases only it. |
| R3 | **164 depends on 165 plus the 22 pt→12.75 pt swap** | Do 165 first (estimator); 164 consumes the shared estimator and derives point size from the real drawn font in one pass across fit/preflight/encode. |
| R4 | **156 label seam** must use a production data source, not a prop | Implement retention behind the existing controller/view boundary; forbid a new endpoint or unused prop. |
| R5 | **163 whole-figure bound** mis-applied to plot only | Bound the figure, subtract margins → plot ceiling; negative control for stale-frame growth. |
| R6 | **Order inversion risk** — YAML `165 depends_on [160,162,163]` vs codex/61 | Codex/61 is authoritative: 165's only blocker is the shared estimator → Wave 1. |

**Order-changing risk:** none. No risk justifies reordering the chains; only chain-external
file conflicts (R1/R2) matter and they are already serialized.

---

## 6. Agent assignments & rationale

| Task | Recommended agents | Why |
|---|---|---|
| **156** | **Researcher** + Implementor + Codex (built-in) | The research question (which authority-scoped label seam already exists) is the crux; wrong seam → a new prop/endpoint. No Validator needed (Codex rechecks). |
| **162** | **Researcher** (light) + Implementor | Discovery-vs-settle semantics are subtle; a focused answer de-risks the adapter. No Planner/Validator. |
| **165** | **Researcher** + Implementor | The exact shared estimator formula must be matched byte-for-byte; one focused research answer + independence in tests. No Validator. |
| **160** | **Researcher** + Implementor | Requires a real slot-width consumer; research confirms where width comes from and whether `plotWidths` should be removed. |
| **164** | **Researcher** + Implementor (+ **Validator**) | **No Planner needed** — the change is scoped; a Validator adds value because it spans UI action + model + encoder and the 22→12.75 pt swap must be independently checked across all three seams. |
| **163** | **Researcher** + Implementor (+ **Validator**) | Highest complexity: Plotly paper-ref semantics + stale-frame growth need research; a Validator independently checks the whole-figure bound and leader refs. |
| all | **no Planner sub-agent** | Every task is a repair with a named finding; scoping is already done here. |
| **Auditor** | **not used** | Audit already produced `.ai/tmp/audit-156-165.md`; no new read-only audit is warranted. |

**Research sub-agent unnecessary for some tasks:** the Implementor can answer 156's and 162's
questions directly from code at low cost — a separately dispatched Researcher is **optional**
for those two and **recommended** only for 165 (exact estimator identity) and 163 (Plotly
shape-ref semantics), where a wrong guess is expensive. Do not add ceremony beyond this.

Signed: planner

---

## 7. Progress log (Tech Lead)

**2026-11-24 — batch complete.** All six tasks repaired, validated, moved to `.ai/tasks/done/*_DONE.yaml`.

| id | status | commit(s) | Tech Lead note |
|---|---|---|---|
| 156 | done | `4799be2f` | Also repaired a real JSX syntax defect in `ManagedDashboardFilters.tsx` (two attributes on one line) discovered while threading `selectedLabels`. |
| 160 | done | `31ea074d`, `c9835aaf` | Validator P-11 fixup unified the legend band policy into one owner. |
| 162 | done | `5d17c15f`, `4c5892f4` | First implementor used a forbidden `git checkout --` on its own scratch instrumentation; commit verified clean. Forbidden-set restated to all later agents. |
| 163 | done | `612e630f`, `a34dcf13`, `2d5592f7` | Heaviest. One run returned a truncated result with partial work; resumed the same session rather than spawning fresh. `ordinary30` is reconstructed, not delivered. |
| 164 | done | `b48c4a4a` | Deleted the invented 22 pt; printed size derives from drawn typography (12.75 pt). No 11-family captured fixture exists — browser gate owns that verdict. |
| 165 | done | `3b56f3df` | Planner's private formula removed; the shared per-image estimator is now the single buffer model for planner and admission. |

**Gate results (Tech Lead, combined tree at HEAD):** `tsc -b` exit 0 · `vitest run` 86 files / 1554 tests pass · `fe-lint` clean · `npm run build` ok.

**Validator (independent, replayed every post-fix test against the pre-fix artifact):** no prop-only fix, no constant-restating test, no test that would pass on defective code. Final verdict: 160 PASS; 156/162/163/164/165 PASS-WITH-RESIDUAL. **No blocking issues.**

**Docs:** no changes required (`.ai/tmp` evidence: no doc mentions the changed internals; the 9 pt floor and 17 px PDF profile described in `architecture.md` remain true). Two pre-existing doc gaps flagged, not filled: no managed-export memory-model doc; `agent-verification-playbook.md` v1/v2 snapshot key inconsistency.

**Residuals handed to Codex recheck:** R-1 163 dense witness is not the saturated single-column case; R-2 removed (tautological control deleted, YAML claim corrected in `2d5592f7`); R-3 162 width-aware height is G11-only; R-4 160 pre-existing `model -> ui/charts` type import; R-5 164/165 eleven-family fixture and near-buffer behaviour are browser-gate acceptance.
