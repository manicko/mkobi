# Selected-label and weekly-budget validation

**Current disposition at `87cb3dcd` (2026-11-26):** [Task 169 acceptance](70-theiss-final-acceptance.md#task-169-acceptance) closes M01 after clean installation, independent tests/audit and production/development export replay. MVP remains 16/16 accepted (100%). No coding task is open; TQ-03 alone awaits CI-maintainer runner/PR confirmation. The three previously reviewed Plotly-chain production audit entries remain.

Codex reviewed **`798d7dc9` on 2026-11-26**. **Accept 156; reopen 168 on its existing total-width criterion.** Retain 160/165 and the completed import/candidate evidence. MVP: **12/16 accepted (75%)**. No presentation/export/final release gate closes.

## Independently verified

- Frontend: **88 files / 1674 tests pass**, four workers, 90.31 seconds; lint and build pass. Coverage: statements 87.71%, branches 81.46%, functions 87.93%, lines 90.23%. Codex changed no production or test files.
- Verified all seven archived response/detail/request files against the private archive's SHA-256 and entry hashes. The browser uses the current production bundle and Vite development UI with **explicit response interception and synthetic authentication**. This is byte-preserved real-response replay, not a new live backend/import test. The prior 35-member public-flow proof remains separate.
- **156:** after the real accepted pages omit the selected values, Category and Audience retain their correct labels at **1920/1366/390 and resize return**. All eleven cards remain, no horizontal overflow, native hover works, and A–E palette changes issue zero analytical queries. Current page labels, retained accepted labels and proven row-value labels remain separate from option eligibility. Opaque parameter ids are not promoted; invalidity remains independent. The metadata-only shared predicate/export changes preserve the existing analytical snapshot contract.
- **168, normal captured values:** all **130 weekly categories** remain. At 1920/1366/390, the actual Plotly plot widths are **1571/1043/78**; visible ticks/totals are **19/12/1**, with **zero tick or total-label overlaps**. The resize return restores 19. All 307 bar-row hover records carry their week's total; hidden annotation weeks retain that information.
- Production and development each produced **five genuine PNGs** (G01/G04/G05/G10/G11) and the full **seven-page A3 landscape PDF, 893505 bytes**. All PNG independent framing/CRC/chart-id/exact-snapshot checks and PDF **9/9 checks** pass. Expectations come from captured inputs and the public immutable plan, not artifact metadata. PDF pages were rasterized: the formerly unreadable normal weekly page now fits; G05/G06, G09/G10 and G11 retain their accepted geometry and single titles.

## Why 168 remains open

The task already required capacity to consider the **longest formatted tick and total**. `weeklyLabelBudget` reads only week ids. Its tests consequently prove tick spacing while exercising only short total strings. This is an implementation omission, not a new requirement.

Codex compiled controlled variants through the production converter and rendered them with the installed Plotly build. These are **synthetic boundary cases**, separate from the unchanged real-response acceptance fixture:

| 1600-pixel figure | Screen total-label overlaps | PDF-profile total-label overlaps |
| --- | ---: | ---: |
| Original captured totals | 0 | 0 |
| Wider finite numeric totals | 15 | 10 |
| Sixty unavailable weekly totals, remaining weeks observed | 11 | 7 |

Ticks stay at 16/11 in every case because the policy never reads the changed total text. The unavailable total's full sentence also intrudes into the figure-title area. A nullable measure is an ordinary supported state under the accepted blank-cell policy; total text cannot be assumed shorter than an ISO-week label.

## Minimal repair decision — reuse 168

- Keep the existing builder, viewport, legend measurement and linear ordinal selection. Budget from the maximum of the **actual formatted numeric total width at `labelPx`** and full ISO-week tick width at `axisPx`, plus the existing gap. Do not use the tick font for both by assumption.
- G04 inline total annotations show **finite numeric totals only**. Missing totals keep their complete typed reason in native hover and existing coverage/unavailable notices; omit their verbose inline sentence. Never replace missing data with zero or remove its week, bar/prior samples or reason. Other chart families keep their current missing-total presentation.
- If a numeric annotation cannot fit even once at the measured width, omit optional total annotations for that frame and keep the fitting ISO-week axis subset. Every total remains available through hover; exact numeric facts remain in the snapshot. This is the same display-density policy, not an analytical limit, source filter, font reduction or new refusal/schema. When at least one combined label fits, visible numeric totals use the selected week indices.
- Add before/after regression cases for wide totals, mixed unavailable/observed weeks, both typography profiles, narrow widths and an all-fitting small fixture. Assert actual formatted annotation extents, complete source/category/prior/hover preservation and no title intrusion. Keep the ordinary captured pass and fixed/content export compatibility.

DeepSeek owns this single ready correction. No new numbered implementation task, renderer/encoder rewrite, full import or backend change is justified. After delivery, Codex immediately replays the normal and boundary figures, accepts DV2-3D if they pass, completes 164/G-EXPORT and G-PRESENTATION, then walks G-FINAL. TQ-03 is independently blocked on the CI maintainer's runner/PR inputs. No measured implementation ETA is available.

## Evidence

- [Tests](../../tmp/codex-review-798d7dc9-20261126/frontend-tests.log), [lint](../../tmp/codex-review-798d7dc9-20261126/frontend-lint.log), [build](../../tmp/codex-review-798d7dc9-20261126/frontend-build.log), [input attribution](../../tmp/codex-review-798d7dc9-20261126/input-attribution.json).
- [Production replay](../../tmp/codex-review-798d7dc9-20261126/production/results.json), [correct filter header](../../tmp/codex-review-798d7dc9-20261126/header-check/header-1920.png), [development replay](../../tmp/codex-review-798d7dc9-20261126/development/results.json).
- [Production inspections](../../tmp/codex-review-798d7dc9-20261126/production/artifact-inspections.json), [development inspections](../../tmp/codex-review-798d7dc9-20261126/development/artifact-inspections.json), [normal weekly PDF page](../../tmp/codex-review-798d7dc9-20261126/production/page-3.png).
- [Compiled boundary figures](../../tmp/codex-review-798d7dc9-20261126/weekly-width-boundaries.json), [actual Plotly rectangle intersections](../../tmp/codex-review-798d7dc9-20261126/weekly-width-boundary-render.json), [unavailable-total title intrusion](../../tmp/codex-review-798d7dc9-20261126/weekly-boundary-5-missing_weeks.png).

Quality assessment: 156 fixes the observed defect without changing requests or business logic; its scoped label state is preferable to a global cache. 168 preserves analytical data and improves the normal figure, but misses a stated input to its capacity calculation. The boundary tests were too narrow to establish the claimed annotation-fit guarantee. Continue using DeepSeek for the scoped repair, with independent rendered acceptance. The implementation records' corrected counts and commit citations are retained as history, not substituted for Codex evidence.
