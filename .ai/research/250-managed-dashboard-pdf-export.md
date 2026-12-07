# Task 250 — restore the managed dashboard PDF export for a dense dashboard

**Status:** implemented, tested, artifact produced and inspected.
**Tested revision:** `44dd8546e38eba118472de46ebeb869994bcaee9` (worktree `tidy-cabin`).
**Approach:** bounded population with a derived N (no limit raised, no cross-page chunking).

---

## 1. First failing boundary (from Phase 1)

`frontend/src/features/dashboards/model/managedDashboardExport.ts` → `planForInput`
(`managedExportRenderPlan.ts` `planManagedExportRender` → `attemptAt` readability precedence →
`refusalReason`) → `labels_incomplete` (G11 `label_layout_limit`) / `pdf_floor` (G01, G02, G04,
G05–G09). Pre-fix the command returned `{ ok: false, reason: 'render_failed' }` with **0** render
calls: the refusal happens before `admit`, before `plan.run` and before any `Plotly.toImage`.

## 2. Measured geometry and derived ceiling

Derived in code (`managedPdfImageHeightCeilingPx`) from the planner's own values — the A3 page,
its margins, the reserved caption and section heading, and the uniform scale at which the figure's
drawn text reaches `chartLabelFloorPt`; no duplicated literal.

```
contentHeightPt = 841.89 − 2×24                     = 793.89 pt
caption (one line, 12 pt)  = 12×1.3 + 12            = 27.6 pt
heading (one line, 20 pt)  = 20×1.3 + 12            = 38 pt
drawn label = 17 px × 0.75                          = 12.75 pt
floor ratio = 9 / 12.75                             = 0.705882
width ratio = 1142.55 / 1600                        = 0.7141 (> floor; never binds at ≤1600)
ceiling = floor(availableHeight / floorRatio)       = 1031 px (under a heading) / 1085 px (none)
```

At 209 brands the pre-fix compile was 1302 px (legend families) or 6400 px (row-per-brand
families) against a 1031/1085 px ceiling; no width clears it (Phase 1 measured the refusal at every
width in 700–1600). The ceiling is height-bound.

## 3. Bounded-population rule and derived N

For each drawable position the export compiles the figure through the existing seam at the
candidate width:

- `layout.height ≤ ceiling` ⇒ **exactly one image, unchanged** (below the threshold the document is
  byte-identical; the 30-brand fixture still plans at its accepted width 1287 with unchanged
  captions).
- Otherwise **N = the largest population size whose compiled figure clears the ceiling**, found by a
  binary search over the chart's own `result.groups` order (`log₂ N` compiles, cheaper than a
  descending `O(N)` walk), with a one-step verification in each direction because height is not
  perfectly monotonic in N.
  - Trace/legend and row-per-brand families truncate `result.groups` in their own presented order;
    the caption states `Top N of 209 brands (209−N not shown)`.
  - The labelled cloud (G11) keeps every point and limits the number of drawn **labels**; the
    caption states `Labels for top N of 209 brands (209−N unlabelled)`.
  - Group-less total annotations are omitted from a reduced stack rather than re-aggregated; no
    per-family sums/shares are invented.
- If even `N = 1` cannot clear the ceiling the chart is unreadable and the command refuses with the
  new readability reason (not `render_failed`).

Derived N from the committed deterministic builder at the accepted width **1106** (content plan
after the job-pixel cap). Ten families exceed the ceiling; only the 2-trace YTD comparison fits.

| chart | ceiling px | derived N | compiled height px |
|---|---|---|---|
| G01 annual-brand-volume | 1031 | 23 | 1029 |
| G02 annual-brand-share | 1031 | 23 | 1029 |
| G03 brand-year-comparison | 1085 | — (fits) | 370 |
| G04 weekly-brand-comparison | 1085 | 23 | 1054 |
| G05 duration-mix | 1031 | 18 | 1030 |
| G06 ad-type-mix | 1031 | 18 | 1030 |
| G07 distribution-mix | 1085 | 19 | 1080 |
| G08 prime-mix | 1085 | 19 | 1080 |
| G09 position-mix | 1085 | 19 | 1080 |
| G10 channel-mix | 1085 | 19 | 1062 |
| G11 weekly-weight-scatter | 1085 | 30 labels (209 points kept) | 999 |

The resulting document is **12 pages** (title/context + 11 chart pages), inside the frozen 24-page
cap. Every image is at or below its ceiling and every placed image clears the 9 pt floor.

**Correction (validator round):** the ceiling is now evaluated against the caption that will
actually be printed, not the original label. `boundOneChart` computes the caption for each candidate
population (`Top N …` / `Labels for top N …`) and derives the ceiling from it inside the same
bounded search, so a note that wraps to a second caption line shrinks the available image height
before N is chosen. The line count reproduces the page planner's greedy word wrap exactly (via the
planner's exported width estimator), not a `ceil(width / contentWidth)` lower bound. A regression
forces a two-line note (a long `duration-mix` title) and asserts the printed ceiling is smaller, the
image still clears it, and the placed image still clears the 9 pt floor with one image per family.

Below the threshold the document is pinned to the pre-task plan: the test deep-compares the
command's actual per-chart figures and geometry against an independent pre-task content plan (no
bounded population) and pins the observable shape — accepted width **1287**, **11** images,
**11** pages, no population note. This also caught and fixed a real regression: the full-population
compile had been truncating group-less total annotations, so the 30-brand document was not
byte-identical; the full population now compiles the caller's result verbatim.

## 4. Taxonomy split

`pdf_floor` / `labels_incomplete` now map to `readability_limit`
(`managedExportRenderPlan.ts` `refusalReason`), with the actionable message *"The selection is too
large to print legibly, even after limiting each chart to its most relevant items. Refine the
selection before exporting."* `render_failed` remains for genuine render-port failures only. The
render-plan refusal reason is widened locally (`ManagedRenderPlanRefusalReason`) so the shared
dependency-free geometry leaf needed no change. Every test that pinned the old message was updated.

## 5. Capture identity (RECONSTRUCTED, not live-captured)

| | |
|---|---|
| Committed fixture | `frontend/src/test/managedExportDenseCapture.ts` (deterministic builder, ~9 KB) |
| Reconstruction source | `.ai/tmp/250/reconstructed-capture-209.json` |
| Source SHA-256 | `0c1de5101a2a30d190f60e3ef655caa1b55590836eda2b4aed83332ad654c445` |
| Source CSV SHA-256 | `97192713f2886691d9465f5780f93d5d37c99c92d7ada36ba8d35fefd9d80f82` |
| Population | 209 brands / 233 weekly observations / 12 ISO weeks |

The 1.33 MB serialized capture is **not** committed: it was replaced by the builder, which reuses
`managedExportRealFixture`'s real layout, scopes and chart definitions and rebuilds only the
population (209 distinct long-named brands in presented order, 233 weekly observations across 12
weeks with one repeated brand, and deterministic values). The raw measured capture stays in
`.ai/tmp/250/` and is referenced here by SHA-256 as the reconstruction source. A JSON
`NaN → null` round-trip of G05's comma-decimal duration remains corrected in that source, so G05 is
drawable; the builder uses real numeric duration segments directly.

## 6. Artifact and inspection

- Command: `npm --prefix frontend run fixture:pdf -- --capture .ai/tmp/250/dense-builder-capture.json --out .ai/tmp/250/managed-dense.pdf --expect .ai/tmp/250/managed-dense.expect.json` → `bytes=41442 pages=12` (the builder capture is written to `.ai/tmp` from `denseManagedCapture()`; the measured reconstruction source is recorded in §5).
- Inspector (`inspect-managed-dashboard-pdf.mjs`, run from the repo root because it resolves paths
  from its cwd): `outcome=pass … bytes=41442 pdf_version=1.3 measured_pages=12 measured_box=1190.55x841.89 checks=9`.
- Poppler 26 (scoop): `pdfinfo` → 12 pages, 1190.55 × 841.89 pt (A3), PDF 1.3. `pdffonts` →
  `BZZZZZ+Roboto-Medium` and `CZZZZZ+Roboto-Regular`, CID TrueType, embedded/subset/Unicode.
  `pdftotext -raw` → 12 form feeds and all ten population notes present, e.g.
  `… — Top 23 of 209 brands (186 not shown)`, `… — Top 18 of 209 brands (191 not shown)`,
  `… — Top 19 of 209 brands (190 not shown)`, `… — Labels for top 30 of 209 brands (179 unlabelled)`.
  `pdftoppm -png -r 72` → 12 pages at 1191 × 842 px.

Paths: `.ai/tmp/250/managed-dense.pdf`, `.ai/tmp/250/managed-dense.expect.json`,
`.ai/tmp/250/managed-dense.txt`, `.ai/tmp/250/png/page-01..12.png`.

The regression also pins the properties, not only the observation: for one legend family and one
row family, N's compiled height clears the note-aware ceiling while N+1 does not; each retained
`ChartResult` holds exactly N groups in the chart's original order with no pooled "Others"; the
labelled cloud keeps all 209 points while its caption bounds labels only; and a forced two-line
note still clears the printed ceiling and the 9 pt floor.

### Verification runs (validator correction round)

- `npx tsc -b` clean; `npm --prefix frontend run lint` clean; `npm --prefix frontend run build` → exit 0.
- Focused set (10 files): **204 passed**, 12.83 s.
- **Full frontend suite with coverage** (`npm --prefix frontend run test`): **101 files / 1967 tests
  passed**, **199.45 s** (exit 0). The heavy dense cases carry the repository's explicit
  `SUITE_TIMEOUT_MS = 20_000` because each runs several whole dense exports (~6–7 s under coverage).

## 7. Codex-owned remainder

Live browser/CSP acceptance on a **published dense dashboard**: open the PDF action against a
dense Theiss inventory under the nginx CSP, confirm no violation, download and open the PDF, and
verify the on-screen captions match the printed population notes. The local artifact above is a
writer-side proof from the reconstructed capture, not a live capture.

## 8. Scope

Within the bounded set: `model/managedDashboardExport.ts`, `model/managedExportRenderPlan.ts`, the
figure compilation seam (`ui/charts/managedChartConversion.ts`, `ui/charts/managedChartV2Figure.ts`),
`frontend/scripts/generate-managed-pdf-fixture.mjs`, the new test, the deterministic fixture builder
`frontend/src/test/managedExportDenseCapture.ts`, this receipt and the task move. The one-off
serialized capture is **removed**; the builder replaces it and reuses `managedExportRealFixture`.

Outside the set, touched only because the task requires it: `managedExportRenderPlan.test.ts` and
`managedExportRenderPlan.repair.test.ts` (the taxonomy split's old-message assertions). The frozen
surfaces — 9 pt floor, 24-page cap, 2 images/page, 48 M decoded px, 48 MiB job cap, 384 MiB working
buffer, 1920×2400, 1600×650, CSP, pdfmake encoder, `frontend/package-lock.json`, backend — are
untouched.
