# Host-width and content-search acceptance

**Current disposition at `798d7dc9` (2026-11-26):** [Review 69](69-dashboard-weekly-budget-validation.md) accepts 156/DV2-3C. 168 fixes the ordinary weekly capture but still ignores wider numeric/missing total labels; its existing criterion is reopened. MVP is 12/16 (75%). Codex completed production/development replay and artifact inspections; remaining visual/export/final gates wait on this single DeepSeek correction. No source-data reimport.

Codex reviewed **`7dd97ca0` on 2026-11-25**. **Accept 160 and 165.** Their coding defects are resolved; the completed real-response review below finds two separate presentation defects. Reopen 156 and DV2-3C; add 168 and reopen DV2-3D. MVP is **11/16 milestones (68.75%)**. No export/final gate is closed by a decoder pass alone.

## Independently verified

- **87 files / 1651 frontend tests pass**, four workers, 83.72 s; lint and build pass. Coverage: statements 87.61%, branches 81.25%, functions 87.81%, lines 90.14%. Source/test code was not changed by Codex.
- **160:** the preserved six-category desktop case now aligns actual Plotly plot tops and corresponding rows. At 1366 the content-host witness is 627 px, gutter 142, tops **132/132**, row drift **0**; at 1920 and resize return, tops **86/86**, drift **0**. At 390 the cards stack, with complete labels/legend/Av text and no measured adjacent label overlap. Cross-card absolute row equality is not meaningful for vertically stacked cards; Plotly's local auto-margin on the longer legend is visible and fits inside its own card.
- **160:** the normalized 80-category packed legend passes at 530 px under the existing 1200 ceiling. The genuine over-ceiling test remains explicit. Declared-but-no-annotation rail members now match their unflagged controls; the independent threshold scan finds no remaining paired-band difference.
- **165:** the preserved production pure-planner witness now tries **1600/1200/1090/1145/1172/1158/1151/1154**, accepts measured width **1151**, total height 10400, decoded pixels **47881600**, within eight unique attempts and unchanged limits. Current-document public export, fixed compatibility, finite refusal and upward backtracking remain qualified.
- Ordinary three-/30-entity resize replay retains eleven cards, no horizontal overflow, native hover, selection-label retention and palette-only changes without analytical requests. Eight real PNGs and the small/dense PDFs (**six/twelve A3 landscape pages**) pass independent exact-metadata/CRC or nine-check PDF inspection. These synthetic presentation fixtures do not substitute for full source-response acceptance.

## Completed real-response checks

Codex staged and consumed an owned V2-only target in this session. All **35 unchanged source files / 352112434 compressed bytes** went through public preview/apply, managed uploads and one finalize. The real worker committed **7112420 aggregate rows, publication revision 1**, observed complete after **1954.397 seconds**. There were 893 bounded publication writes. This restores the visual fixture; it is not a new installed-candidate or sizing verdict.

The tested backend is immutable image `sha256:2f4751832ba95ac4f5bedc11315916ab720a923ab17dab6cc7fb22e7262d37f4`; all **150 current tracked Python/JSON files** match it after CRLF normalization. The exact current frontend bundle is `c8bc618d6a5e6e20e80863957278a5d8aebf9fc892a6ecd50a679953331e1ea3`. The backend source has no change from `6c261c85`. API/worker/import and database resource settings match the approved B07 operating profile. No Windows source/test bind remained in the consumed target.

The initial host-bind diagnostic was retired and supplies no acceptance. Its metadata reads were 22 times slower than the baked image; its public Cancel returned RFC 9457 `500` and was not replayed or claimed successful. Two browser-attempt mistakes (placeholder option selection and a wait that did not admit error alerts) are retained as harness evidence, not application failures.

The first correct live request pair received structure `503 / Managed query exceeded its time budget`. After the recorded PostgreSQL auto-analysis, all eleven charts rendered. Two subsequent concurrent request pairs returned **200/200**: market **22.50/23.39 s**, structure **20.35/19.83 s**, within the unchanged 30-second bound. This proves the repeated tested scope, not a cold-start SLA or a performance guarantee for every scope. No timeout increase was made.

At **1920/1366/390 and resize return**, the real category/audience scope displays all eleven cards, zero horizontal overflow and no decimal percentage labels. G05/G06 rows align on desktop; G11 has larger uniform blue circular dots, complete labels and native hover. Palette A–E changes generate **zero analytical queries**. Exact source population, scopes and missing-data coverage are preserved.

All **four genuine G01/G05/G10/G11 PNGs** pass independent CRC/framing/chart-ID/exact-snapshot checks. The real full-dashboard PDF is **936773 bytes / seven A3 landscape pages**, with embedded fonts, exact snapshot and all **nine independent checks passing**. Expectations were derived from captured requests/responses and the public plan, never read back from artifact metadata. Pages were rasterized: G05/G06, G09/G10 and G11 fit with single captions, whole-number labels, full legends and the Av rail. **G04 on page 3 is unreadable at dense weekly spacing**, so these parser results are partial evidence, not G-EXPORT acceptance.

## Remaining implementation fixes

1. **156 reopened — selected-label proof is lost.** The selected category becomes `Unresolved selection`; the audience field becomes blank, although both are `validity.valid` and the heading/request retain their values. The current category/audience pages omit those selected values. `ManagedV2MultiSelect` discards accepted labels equal to their row values and ignores current accepted fallback labels in off-page display. `SelectControl` receives no equivalent selected-label fallback. Repair this existing seam, including the single-select companion, without changing option eligibility, query values, source dispatch or invalidity rules. Cover page replacement, equal/distinct labels, genuinely unknown ids and authority resets. This fails DV2-3C/G-PRESENTATION.
2. **168 ready — dense G04 labels need a width budget.** A byte-preserved real-response replay measures **130 ticks / 129 intersecting tick pairs** and **130 totals / 31 intersecting total pairs** at 1920. PDF page 3 visibly repeats the problem. The builder explicitly requests every categorical tick and every total annotation regardless of actual plot width. Use one small pure width/typography policy to display a readable evenly spaced subset of full ISO-week ticks and their total annotations. Keep all weekly bars, prior samples, missing-prior states and exact values; every total remains available through native hover. This changes display density, not the date window or analytical population. No generic solver, backend change, lower font floor or higher limit is justified. This fails DV2-3D/G-PRESENTATION and holds 164/G-EXPORT.

These tasks own separate files and can execute independently. Do not redispatch accepted 160/165 implementation or reopen the export encoder.

## Gate accounting and next actions

| Action | Verified result / owner |
| --- | --- |
| 160/165 | Accepted at `7dd97ca0`; no remaining code repair. |
| Source-target restoration | Complete; all 35 members published and actual browser/artifacts consumed. |
| 156 / DV2-3C | Reopened; DeepSeek owns the ready selected-label repair. |
| 168 / DV2-3D | Ready; DeepSeek owns weekly display-density repair. |
| G-PRESENTATION | Checked, failed on 156/168; Codex replays those paths immediately after delivery. |
| 164 / G-EXPORT | Partial artifact checks complete; blocked only on 168's real weekly raster readability. Codex owns the retest. |
| G-FINAL | Waits on the failed presentation/export criteria. Documentation synchronized; do not claim final acceptance. |
| TQ-03 | Independently blocked on CI maintainer's confirmed runner and mapped PR. |

The exact private real API inputs are preserved in the Git-ignored `data/tmp_uploads/theiss/validation-replays/real-browser-7dd97ca0.zip` (**SHA-256 `06e83097c766e25725bc78bfcff8b40e1712258936f2da7d2f327d2079cbb479`**). Codex can replay these response bytes through the real production UI/export components after the repairs; label any intercepted replay as such. The prior public-flow proof remains separate. **Do not repeat the 32-minute full import for frontend-only fixes.** No credentials/authentication bodies are in that archive.

Owned project `mkobi-082-design-7dd97ca0-baked` was retired after consumption: **no containers, networks or volumes remain**. The final application status was completed with cleanup `failed` and the explicit **bounded-pass-incomplete / retry** message. Automatic staging cleanup was not proved finished before retirement; the volume teardown establishes sandbox absence, not application-cleanup success. The existing finite cleanup policy is 200 entries/5 seconds per pass; no new cleanup defect is inferred from that intermediate status. Shared stacks and unrelated files were untouched.

## Evidence

- [Ordinary resize/downloads](../../tmp/codex-review-7dd97ca0-20261125/browser-results.json), [six-category geometry](../../tmp/codex-review-7dd97ca0-20261125/six-long-segments/browser-results.json), [content-host witness](../../tmp/codex-review-7dd97ca0-20261125/six-long-segments/fiber-results.json), [boundary checks](../../tmp/codex-review-7dd97ca0-20261125/boundary-probes.json), [public content export](../../tmp/codex-review-7dd97ca0-20261125/export-width-probe.json).
- [Production synthetic artifacts](../../tmp/codex-review-7dd97ca0-20261125/artifact-inspections.json), [Vite-development artifacts](../../tmp/codex-review-7dd97ca0-20261125/dev/artifact-inspections.json).
- [Publication](../../tmp/codex-review-7dd97ca0-20261125/real-stage-baked/publication.json), [893-write reconciliation](../../tmp/codex-review-7dd97ca0-20261125/real-stage-baked/publication-progress.json), [backend correspondence](../../tmp/codex-review-7dd97ca0-20261125/baked-backend-attribution.json), [concurrent query pairs](../../tmp/codex-review-7dd97ca0-20261125/concurrent-pairs.json).
- [Real browser matrix](../../tmp/codex-review-7dd97ca0-20261125/real-browser-baked3/results.json), [real artifact inspections](../../tmp/codex-review-7dd97ca0-20261125/real-browser-baked3/artifact-inspections.json), [independent expectations](../../tmp/codex-review-7dd97ca0-20261125/real-browser-baked3/expectation-record.json), [weekly geometry replay](../../tmp/codex-review-7dd97ca0-20261125/real-replay-layout/results.json).
- [Lost filter display](../../tmp/codex-review-7dd97ca0-20261125/real-browser-baked3/header-1920.png), [weekly PDF defect](../../tmp/codex-review-7dd97ca0-20261125/real-browser-baked3/page-3.png), [G05/G06 PDF](../../tmp/codex-review-7dd97ca0-20261125/real-browser-baked3/page-4.png), [G11 PDF](../../tmp/codex-review-7dd97ca0-20261125/real-browser-baked3/page-7.png).
- [Private replay inventory](../../tmp/codex-review-7dd97ca0-20261125/private-replay-archive.json), [final public status](../../tmp/codex-review-7dd97ca0-20261125/real-stage-baked/final-status.json), [target absence proof](../../tmp/codex-review-7dd97ca0-20261125/real-stage-baked/retirement.json), [retired bind trial](../../tmp/codex-review-7dd97ca0-20261125/real-stage/retirement.json).

Quality verdict: 160/165 now respect their measurement and immutable-plan boundaries and pass independent regression checks. The remaining gaps show why real data and raster inspection remain necessary: a known label equal to its value was wrongly treated as weak evidence, and numeric font/metadata checks did not detect crowded weekly text. Keep DeepSeek on these narrowly specified repairs with Codex visual acceptance. No implementation ETA is supported by measured work.
