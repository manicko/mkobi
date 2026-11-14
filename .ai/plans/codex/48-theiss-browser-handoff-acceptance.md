# Theiss browser handoff acceptance

Codex accepted task 082 on 2026-11-13. The existing driver rebuilt the bundle from `f50300d2ad7d5408e82eea5a2d210e0ce69974b4`. The handoff records a dirty checkout bounded to `.ai/` planning files. It records 25 bundle files with SHA-256 `a79ccbb77c45c8cadcbde0cf321993b1e8e3453711bd1b660f0ad5914f6e0bd6`. The running API image was `sha256:a30effae6f89a1d99e51a4a99d2682094331dcfc4d6678d8ab72ce957bcb7c7a`, with read-only source and test mounts.

The disposable `mkobi-082-stage` served the bundle, routes and API at `http://127.0.0.1:18100`. The health endpoint and staged routes returned 200, and the API, worker, PostgreSQL and Redis were running. Both managed bindings reported definition revision 1 and published revision 1. The live socket checks confirmed the frozen V1 query shape and reciprocal V1/V2 request-shape refusals. The driver verified the expected V2 scatter centers from the published synthetic fixture. The local handoff in `.ai/tmp/082-live-run9` contains credentials and is excluded from shared evidence.

The previous run expired without a consumption record. Its project was removed using that run's Compose file before starting run 9. Codex consumed run 9 at `06:38:22Z` before its `08:06:04Z` expiry. Ownership-scoped teardown completed by `06:38:26Z`. Docker returned no containers, volumes or network for the exact Compose project label.

## Browser observations

| Check | Observed |
| --- | --- |
| V2 `Cat Geometry`, `A20-54`, `TVR` | All 11 Plotly figures rendered at 1920×1080, 1366×768 and 390×844. The first market pair was side by side on desktop and stacked at 390 px. The document had no horizontal overflow after resize settled. |
| G11 native axes | Interpolation from rendered SVG ticks put the intersection at approximately `(7.502, 86.630)`, `(7.503, 86.630)` and `(7.515, 86.630)` across the three widths. These positions agree with fixture centers `(7.5, 86.6667)` within one CSS pixel. |
| Period keyboard | Arrow Left moved focus from March 10 to March 9. Escape returned focus to the period control. |
| V1 and unmanaged routing | The retained V1 route rendered its legacy filters and 11 plots after audience selection. The unmanaged route showed its own dashboard heading and `Upload Data` action. |

This first run left both milestones in progress. See the follow-ups below for the remaining presentation work and the V1 acceptance verdict.

The [subsequent B07 preview](49-b07-approval-readiness.md#browser-preview) confirmed desktop pair alignment and a palette change without a new package request. It also recorded the live export timeout.

## Follow-up at c94db53b

- **V2.** On the production bundle `477794f0dab0`, selecting 2024 for structure left the four market charts' SVG series paths and tick labels identical. Arrow keys and Enter committed 2025-03-09 through 2025-03-10 in the period control. Focus returned to the period button.
- **V1.** With `Cat Paging` and `A20-54`, the second option page supplied `Paging Label 150`. Selecting it, reloading and changing the rating measure, weekly threshold and date retained the selection. The control showed `TVR 20 seconds`, threshold 10 and the moved start slider.
- **B06.** The real worker prepared an overlapping synthetic upload. Cancel returned HTTP 200. The status API reported `cancelled`, a null result, publication revision 1 and reset epoch 0 on the dashboard. The modal omitted the canceled outcome and displayed `Transfer 0%` alongside `1 of 1 files transferred`. [114](../../tasks/done/114-show-managed-batch-cancelled-outcome_DONE.yaml) covers the display defect. Codex still owns permission, uncertain-write and stale-read checks.
- **Cleanup.** Codex consumed the `mkobi-082-codexnext` handoff and verified that teardown left zero project containers, volumes or networks.

## Follow-up at a5c9bf70

- **114 accepted.** The live overlap cancellation named the terminal outcome, preserved `1 of 1 files transferred`, omitted the transfer and server percentages, and exposed no Load, Cancel, Refresh or publication result. The status API returned `cancelled` and a null result. The dashboard retained publication revision 1 and reset epoch 0. The production bundle digest was `2a9c8dea330f0704da117230334753c42add32dca0afe78a23ca3ee58b0079eb`. The 76 focused tests, full covered frontend run of 1,199 tests, lint and build passed.
- **Expired response follow-up.** At this revision, `transferFor` used zero for `EXPIRED` with a committed result. [115](../../tasks/done/115-preserve-expired-batch-transfer-progress_DONE.yaml) corrected the response handling.
- **Presentation.** Real pointer input on G11 showed `Second`, 10 weeks, total rating 800 and AWW 80. Dragging left the axis paths and ticks unchanged.
- **Development export.** Vite proxied to the same isolated API. The G01 PNG measured 1920×1080, with valid CRCs and one snapshot chunk. The dashboard PDF measured 11 A3 landscape pages. Logging out in the exporting tab suppressed an in-flight PDF download. A logout on the separate production origin did not revoke the Vite tab. The PNG check verified chunk integrity without a separate expected snapshot. Full export acceptance still requires the remaining edge cases and authority scenarios.
- **Cleanup.** Codex consumed the handoff and removed the disposable Compose project and the Vite process.

## Follow-up at 8120387a

- **115 accepted.** The shared model and UI now show the producer's 75% in the typed expired-with-publication fixture. The committed revision and counts remain visible and the terminal actions are absent. The failed fixture reports its recorded 50% with its failure detail. The cancellation, unpublished expiry and completion tests passed. Codex ran 207 focused tests, 168 batch controller and artifact inspector tests, and 60 filter and renderer tests. The fresh production bundle built successfully. The full covered count of 1,201 comes from the implementor's run.
- **B06 permissions.** The isolated API returned HTTP 200 for a viewer's batch status read and 403 for create, cancel and reset. The same viewer saw neither Upload nor Reset in the browser. The batch status and write checks used an admin-created admission on the owned synthetic dashboard.
- **Presentation.** The viewer rendered 11 `Cat Wide` charts at 1920 px and 390 px without horizontal overflow after resize settled. Logging out removed the charts. This verifies ordinary logout. Delayed-response suppression is a separate check.

### Long-label check on 2026-11-14

Codex re-staged bundle `823ecdca28b0` and published one synthetic CSV row through the public upload API and real worker. Publication reached revision 2. The row used `Cat Long Labels`, `A20-54`, `2025-02-11`, a 20-second duration and brand `Синтетический бренд с длинным названием для проверки легенды`. In V2 brand mode with TVR and structure year 2025, 11 charts rendered at 1920×1080 and 390×844. The desktop label bounds fit the SVGs. At 390 px, the G05 duration tick extended 14 px left of its SVG and the G11 point label extended 44 px left and 58 px right of its SVG, inside a plot layer with a clip path. The other measured instances fit their SVGs. The page itself had no horizontal overflow.

Task 116 covered both chart defects. The review below records the retest and remaining G11 issue.

Codex used the first handoff before expiry. Its consumption record and teardown were late, after the Docker services had stopped. The fresh handoff was consumed and torn down before expiry. The exact Compose project label returned zero containers, volumes and networks after each teardown.

## V1 browser acceptance on 2026-11-14

Codex accepted `G-B05` on `8120387a` with production bundle `823ecdca28b0`. The disposable stage used a frozen V1 binding and separate V2 and unmanaged targets. Live API checks confirmed the V1 query shape and reciprocal V1/V2 shape refusals. [Task 081](../../tasks/done/081-verify-effective-presentation-row-budget_DONE.yaml) records the resolved row-budget discrepancy.

- **Routing and layout.** V1 showed its legacy filters and rendered 11 Plotly figures at 1920×1080, 1366×768 and 390×844 with no horizontal page overflow. The V2 target showed its distinct controls. The unmanaged route retained its own heading, upload action and empty view.
- **Filters and selection.** On `Cat Paging`, choosing `A20-54` rendered the charts. Returning to `All` removed the plots and restored audience guidance. A page-two selection remained visible after the candidate refresh, and Escape returned to the control. Repeated Select all retained 201 distinct eligible brands, including the literal `OTHERS` and `Paging Label 150`. At 390 px, keyboard deselection removed `Paging Label 150`, and Clear emptied the selection. The legacy profile-year control selected 2025. The earlier run verified reload, measure, weekly threshold and date changes.
- **Recovery.** A loopback proxy passed through all requests except two option-only reads at offset 200, which returned HTTP 503 to exhaust the automatic retry. A control-level error and Retry became visible. Retry read the same page from the real API and cleared the error. A separate single 503 recovered automatically at offset 100. All 147 focused frontend tests passed, including context-change cancellation and stale-generation handling. The focused run excluded the global coverage check.
- **Cleanup.** Codex consumed `mkobi-082-codexb05` at `07:22:14Z` before its `08:17:30Z` expiry. The proxy stopped and project teardown left zero containers, volumes or networks.

`G-BATCH-ACCEPT` now has its V1 prerequisite. Codex owns its remaining live checks. `G-PRESENTATION` still requires the 116 retest and delayed-response authority verification. Integrated candidate approval must reconcile the gate evidence on one candidate.

## Task 116 browser review

Codex rebuilt `4af949b6` and ran 237 focused frontend tests. Production bundle `732e7705c273` served on an isolated API and real worker. Codex published the original Cyrillic label in a one-point category and in a second category with three versions of the label and points at `(1, 50)`, `(4, 75)` and `(8, 100)` in weeks and AWW. All eleven plots rendered without horizontal page overflow.

- **G05 and centred G11.** At 390×844 the original G05 tick wrapped to four lines and had 32 px of left SVG clearance. Its 100% label and `Av 20.0 s` remained visible. The original G11 point wrapped to three lines and stayed inside both the SVG and the plot clip. Both checks passed at 1920×1080.
- **G11 rework.** On the three-point category, the `(8, 100)` label sat 37 px above the translated Plotly clip at both widths even though its SVG bounds were positive. The two lower labels fit the clip. On rasterized PDF page 11 the high label lost its first two lines, and the middle label overlapped the native axis titles. [Reopened 116](../../tasks/todo/116-keep-v2-long-labels-readable.yaml) owns the correction.
- **Presentation authority.** A local proxy held a successful package-query response while Codex logged out. The browser remained on `/login` with zero plots after the HTTP 200 was released. The proxy observed the client close the response connection.
- **Export.** G05 produced a 117,452-byte 1920×1080 PNG with valid chunk CRCs and one `mkobi.export.snapshot.v1` chunk. The 5,078,515-byte PDF had eleven A3 landscape pages and embedded Roboto Medium and Regular. The retained V1 modebar produced a legacy PNG. Snapshot equality, the full artifact edge matrix and the corrected G11 page remain open.
- **B06 transfer history.** The upload UI showed 1 of 1 transferred while queued, then 0 of 1 when the worker failed an invalid-date CSV. The real status API reported `failed`, `uploaded_members: 1`, one `failed` member, 49% progress and null result. Published revision 2 and reset epoch 0 survived. [117](../../tasks/todo/117-preserve-failed-batch-transfer-count.yaml) owns the count correction.
- **B06 uncertain finalize.** The proxy forwarded one finalize and dropped its HTTP 202 response. The UI correctly reported uncertainty and the proxy recorded one finalize. The open dialog told the user to refresh but offered no Refresh status action. [118](../../tasks/todo/118-expose-uncertain-batch-status-recovery.yaml) owns the missing path.
- **Cleanup.** Codex consumed the handoff at `08:49:14Z`, stopped the proxy and verified that teardown left zero project containers, volumes or networks.
