# Handoff repair verification

Date: 2026-10-28. Repaired baseline: 0161fa35. Approved tasks: THEISS-B04-REPAIR and THEISS-B05-REPAIR. The as-received quality assessment remains separate; these fixes belong to the current review team.

## Backend R1: correctness and presentation contracts

Commit a8c39376 changes eight owned files. Corrected G11 independent YTD scopes and missing prior week 53, audience alternatives, real graph ownership, normalized UTF-8 request limit, G04 clipping metadata, typed server stack-total/duration annotations and current resource-model typing. Temporary server-only enum classification preserves parity before the frontend consumer lands.

Local evidence: 121 query tests passed in 56.56 seconds; 374 compatibility/edge checks passed in 91.96 seconds; scoped Ruff on 14 files and mypy on seven sources passed; focused enum parity passed all 26 tests with coverage disabled for this backend-only classification change; whitespace passed. The earlier focused coverage-enabled invocation passed its assertions but failed global thresholds. It is not represented as a complete coverage gate.

Independent Validator GO at a8c39376: 21 focused tests passed in 12.63 seconds and source review found no mandatory correction. R2 transfer bounds, R3 total lifecycle, frontend behavior and browser acceptance remain pending.

R1 wire examples:

- Stack total: kind=stack_total, key=stack:year:2026, dimensions={year:2026}, typed numerical value 500.
- Weekly total: kind=stack_total, key=stack:iso:2026:3, dimensions={iso_year:2026,iso_week:3}, typed numerical value 400.
- Duration: kind=duration_average, key=brand:A, dimensions={group:brand:A}, existing typed value preserved.
- QueryWeekScope reports the full week, current effective intersection/partial flag, and full prior week or explicit missing_iso_week.
- G11 scope reports current ISO week 1 Monday through the reference date, no profile year, and nullable prior window with missing_iso_week when absent. Prior points/summaries are unavailable; current AWW remains calculable.

## Current continuation

One Implementor started R2 after the R1 commit and independent GO. No full repair or phase acceptance is claimed yet.

## R3 design gate

Independent lifecycle preflight returned GO after two corrections: force only a still-valid raw proxy whose driver matches the retained request-owned driver, and define finite cleanup/draining after cancellation including acquisition before handles exist. The controlling note is theiss-query-deadline-lifecycle-note.md. This approves implementation readiness only; runtime proof is still mandatory.

## Backend R2: exact counts and bounded transfer

Commit 40017a69 changes eight owned files. Repository counts the same complete grouped relation before bounded fetch, refuses oversized charts before auxiliaries/assembly, pages options in SQL with full selected-value validity, resolves default year with a scalar query, and counts actual G11 group unions with bounded weekly transfer. PostgreSQL array binds handle maximum valid selections without multiplying asyncpg parameters. The obsolete private-helper test was replaced with public all-pooled analytical assertions.

Parent-observed final evidence: 151 query tests passed in 72.18 seconds, including both 10,000-value selection PostgreSQL cases; scoped Ruff on eight files and mypy on three sources passed. Independent final source review returned GO with no mandatory correction. Earlier 148-pass/one-private-helper failure and an unproductive native compilation probe are not represented as final success; probe session31904 was terminated. Two earlier isolated runs overlapped due crossed messages, without shared test database IDs.

## R3 continuation

A fresh single Implementor started the independently approved lifecycle unit after R2 commit/GO. Request ownership, total operation deadline and cleanup runtime proofs remain pending. No overall backend or UI acceptance is claimed.

## Resumed R3 acquisition finding

The uncommitted lifecycle implementation passed 420 query/configuration checks and the cooperative deadline/rollback cases, but its native connection-initialization cancellation test remains failing. A real SQLAlchemy dialect-initialization query can be cancelled before a raw checkout handle is retained: the pool reports zero checkouts while the asyncpg connection remains open. This invalidates the earlier assumption that all acquisition failures are safely unwound by normal checkout cleanup. The failing test is retained; filtered passing runs do not accept R3.

On continuation, acquisition ownership is back in research and independent design review. Production R3 changes remain uncommitted until this path is fixed and independently verified. B05 repair slice 1 is independent of that lifecycle change and can proceed with its already approved interaction contract. Slice 4 and overall backend/frontend acceptance remain gated.

The subsequent independent design review returned GO_WITH_CHANGES for implementation under [explicit acquisition ownership](theiss-query-acquisition-ownership.md): one-time engine hooks, a request-scoped owner, exact lease identity and immediate failed-creation discard. This is implementation readiness only. The single Implementor is now applying that supplement; no R3 runtime success is claimed.

Further runtime evidence corrected the cleanup sequence. Parent-collected run 12951 still failed after warming the independent observer; diagnostic run 59625 showed the closed driver's PostgreSQL backend remained active in PgSleep executing SELECT pg_sleep(20). Immediate native terminate can cancel asyncpg's separate CancelRequest task before the server receives it. This is a substantive release failure, not merely observer timing. Independent review therefore requires direct awaited public native close for the still-owned creation lease within the same absolute cleanup grace, followed by exact-owner invalidation; synchronous terminate is the expiry fallback. No runtime acceptance is claimed yet, and these new repair defects are not attributed to the previously received agent.

## Backend R3 accepted implementation

Commit 893d9097 changes the session module, query service, configuration and one new lifecycle test file. The final design uses early exact-lease ownership, bounded public native close for failed creation, creation-lease revocation without invalidating a partially constructed pool record, hard proxy invalidation for owned checkouts, cooperative work checkpoints, one shared finite teardown grace and caller-cancellation precedence. Run 20731 exposed the partial-record invalidation bug; actual snapshot-outcome assertions now prevent cleanup errors from being hidden by a caller 503. The controlling [independent validation](theiss-query-acquisition-ownership.md) records the corrected sequence and limits.

Parent-collected final evidence: focused run 66991 passed all 25 lifecycle cases in 8.05 seconds; integrated run 81790 passed all 445 query/lifecycle/configuration cases in 176.19 seconds, exit 0. Ruff on four files, mypy on three production sources and exact-file whitespace checks passed. Only read-only pytest-cache warnings remain. Independent final review returned GO for backend repair implementation/integration across R1/R2/R3. API prose/wire-example refresh, remaining B05 slices, browser evidence and B06/B07/final operational acceptance are separate pending gates.

## Frontend repair slice 1: reachable discovery and recovery

Commit aa710b32 changes only ManagedDashboardView and its integration test. Top and section controls remain mounted through options-only discovery, loading, empty data and recoverable failure. Control metadata is accepted only for the complete matching dashboard generation; forbidden, incompatible and conflicting states withhold it. Chart content comes only from the current accepted response.

Local evidence: 30 real-host/QueryClient/MUI integration tests passed in 13.39 seconds, lint and TypeScript/Vite build passed, and exact-file whitespace checks passed. Tests intercept HTTP and the Plotly canvas, not the managed query hook. They assert the initial audience journey, exact outgoing request and plotted value, persistence/clearing, error recovery, all nine generation-identity mismatches, navigation, permissions, headers and refreshed bindings. Independent source/test review returned GO for this slice; actual browser evidence and slices 2-4 remain pending. The existing large-bundle warning is unchanged.

## Accepted presentation interface

Independent annotation/scope refresh returned GO with [literal accepted wire examples](theiss-b05-accepted-presentation-contract.md): 18 model round trips passed and four invalid cases were rejected. G11 explicitly serializes profile_year:null; absent observations, undefined AWW and an impossible prior ISO week remain distinct. No production correction was required. The backend API prose is being updated in a separate documentation unit; its oversized endpoint reference requires a two-file split preserving inbound anchors. B05 slice 2 is in progress and later renderer/browser acceptance is still outstanding.

## Backend documentation and closed handoff

Commit 289eac00 updates the API contract and settings, with the required minimal configuration-endpoint split. Independent review accepted all three files: 23 JSON examples parse, six production-model objects round-trip and 52 relative links/anchors resolve; the files have 949/651/404 lines, valid frontmatter and English prose. Moved content and inbound anchors are preserved. B04 repair verification and the B05 annotation dependency are complete. D01's later cross-phase documentation, remaining frontend/browser work and operational acceptance remain separate.

Continuation 2026-10-29: slice 2 stopped at a usage limit with its seven source/test files preserved. Prior expanded results were 92 passing and two unresolved large MUI interaction tests; the final helper rerun was not collected. Those results are not slice acceptance. The parent is recovering the exact tests and an independent source review before any commit.

Recovered focused run 15910 passed both large interaction cases in 12.74 seconds, but independent review found the helper's imperative listbox focus bypasses the actual MUI keyboard path. Slice acceptance remains withheld. A single Implementor is adding natural menu open/select/deselect/Escape evidence and correcting any demonstrated control focus defect; source review found no other mandatory selection/generation/race blocker so far.

Natural tests then reproduced a real initial-focus defect: MenuProps.autoFocus:false leaves focus on the menu paper, and the host's late-page tests fail at Escape without the helper's manual focus. The Implementor is restoring MUI's accessible default behavior and distinguishing required Arrow/Enter interaction from any unsupported Space expectation. No slice acceptance is claimed from the earlier helper-assisted pass.

Default autofocus fixed the initial path but candidate-context reset can still remove a focused late-page/selected item. Independent preflight approved a narrow component-local focus repair using public Select/list hooks and exact removed-element ownership, open-menu state and body-focus checks. It must preserve deliberate external focus and closed menus; no stale candidate retention or generic focus framework is approved. Installed MUI intentionally suppresses Space activation, so natural Arrow/Enter selection/deselection and Escape are the required keyboard proof.

## C/B03 acceptance correction

The 2026-10-29 bookkeeping audit found no complete independent integrated C/B03 acceptance in the repository. Commit 5e242e11 establishes implementation; the preliminary C verification record still leaves expanded and independent checks pending. The accepted label introduced in our handoff bookkeeping (54481d1d) was unsupported and is corrected. Preserve the active C verification task and independently complete it before B06; do not silently archive it. This gap does not invalidate the observed B04 repair tests or source review, but it remains a separate producer-integration gate.

## Frontend repair slice 2 accepted

Commit 9b9b1909 changes the seven owned selection/API/control/test files. It implements external actions without reserved source strings, paged candidate access plus valid-selected visibility, complete-generation enumeration/restarts, immutable operation context, cancellation authority, persistent errors/retry and natural keyboard focus. The focused-element repair is confined to a removed node owned by the still-open menu and preserves deliberate connected/external focus.

Parent run 4298 passed all 100 tests across four suites in 26.35 seconds. Lint run 71494, TypeScript/Vite build 81127 and exact whitespace checks passed; only the existing large-bundle warning remains. The final keyboard fixture is deliberately small; separate unchanged large-list tests retain more-than-200 candidate and late-option coverage. An earlier five-second timeout under concurrent build/load was not accepted as success, and no global timeout was increased. The independent Validator returned GO. Slice 3 is in progress; renderer/server-label/scope and actual browser acceptance remain outstanding.

## Frontend repair slice 3 accepted

Commit 5f92506c changes four chart conversion/renderer/test files. Grouped annual plots use stable server group categories with visible brand tick labels and year traces, preserving literal/pooled OTHERS identity. G11 uses distinct summary positions, visible server-year marker keys and an actual 488-pixel renderer allocation; ordinary figures retain 320 pixels. No analytical values are recomputed.

Parent focused run 72339 passed 38 tests in 8.15 seconds. Lint 21657, TypeScript/Vite build 68443 and whitespace checks passed; the independent Validator returned GO. Actual browser readability remains unverified. Slice 4's ten-file partial patch was preserved at a usage limit and is now being completed and validated; no prior uncollected checks are counted as success.

## C/B03 independent checks in progress

Initial producer run 3132 passed 50 API/publication/recovery tests in 186.35 seconds. The configured-limit repair passed six focused checks in 65686 (12.41 seconds), and isolated broad run 50292 passed 302 boundary, legacy, Linux namespace and provisioning checks in 184.03 seconds. Scoped C Ruff passed and mypy passed 17 source files. Native Windows namespace checks passed four tests with one explicit symlink-privilege skip in 3.79 seconds; Linux passed all five, including actual symlinks. Packaged CLI validation passed: Theiss 1.0.0, eleven charts, eight controls, four measures.

The broad queue tests used a dedicated disposable Redis container, mkobi-c-proof-redis-20261029-6e1b, with no host ports. A settings probe verified its host/6379/DB0 before execution; shared jobs were untouched. Keep this owned instance only through the remaining integrated recovery checks, then remove it. Independent C acceptance still requires the two specified crash-window proofs; existing green checks do not silently close that gap.

Commit cf13d778 fixes configured member-count refusal with an authorized service precondition and existing VALIDATION_ERROR/422, before identity/admission side effects. Independent review accepted the two-file repair using the six focused checks, full API coverage inside the 302-case run and the scoped static gates. C acceptance remains HOLD while one Implementor adds only the requested recovery-test seams; no producer redesign is authorized.

## C/B03 producer acceptance closed

Commit f63d13a8 adds the required controlled admission/transport interruption scenarios. Parent run 27176 passed their three cases in 6.56 seconds; full recovery run 4818 passed all 15 cases in 24.77 seconds and Ruff eb70d5 passed. Independent final review accepted the complete C/B03 producer and VERIFY-THEISS-B03, combining this evidence with the previously recorded integration/boundary/static/OS/CLI checks. This is controlled service/cancelled-transport proof, not literal process-kill, deployed-worker or real-export acceptance.

The disposable Redis ID ae561f185181954e0a8f43c75de56fe7aa1f23f441e70d2dc5e0c11d110c8288 was verified against its label, stopped after completion, and confirmed absent. Shared test DB/Redis remain healthy and unchanged. The historical unsupported acceptance assertion is preserved as history; the current acceptance now has its own explicit evidence.

## Frontend final-slice checks and execution bound

Slice 4's five focused suites passed 132 tests in 37.44 seconds (67788); lint 55176 and TypeScript/Vite build 13603 passed. The full default-parallel coverage runs were unsuccessful: 57081 passed 433/435 with two five-second scheduling timeouts; reviewed local 15-second budgets preserved all assertions, then 55288 passed 434/435 with the existing large paging case timing out at 15 seconds. These failures are retained as actual results.

Installed Vitest defaults to 15 workers on this host. The complete unchanged suite with --maxWorkers=2 passed all 435 tests across 43 files in 246.73 seconds (50644), including V8 coverage thresholds: statements 72.11%, branches 65.37%, functions 65.47%, lines 72.65%. This is bounded-worker success, not default-parallel success. Because it is slower, global runner policy is unchanged; use the explicit bounded command for this environment. Source/contract review found no mandatory correction; final independent disposition and actual browser geometry remain pending.

Final source disposition: independent review accepted slice 4 implementation and B05 source integration, committed as c672b6f7. No mandatory source/contract blocker remains in that review. Actual desktop/narrow browser acceptance, especially unavailable totals near legends and scope legibility, remains open; no overall B05 GO is claimed yet.

## Actual browser findings and control repair

The synthetic real-app walkthrough reached login, first audience discovery, A1 charts and 219 reachable brand options. It selected Candidate brand 215 after paging, confirmed the selected option/menu-owned focus, and closed naturally with Escape. The desktop discovery screenshot exposed overlapping empty-select labels and cramped date fields; DOM inspection also exposed a whitespace-derived Rating type label ID and unnamed slider endpoints.

Independent preflight approved the four-file generic control correction recorded in the active task: useId/shrink, date-kind responsive width/stacking and named civil-date slider endpoints, with no business/analytical or focus-framework change. Four new natural control/host tests passed (46070, 12.29 seconds). The Rating type fixture declares both measure IDs coherently. Full control/static and actual visual rechecks remain pending.

After the pause, the test containers, volumes and test-app image were absent. Only the isolated test DB/Redis services were restarted; a scoped operational worker is rebuilding the test image and restoring the same owned synthetic fixture. Its new container/dashboard identities must be recorded before further browser work. No user production/dev target is part of that restoration.

The four-file control repair has independent source GO and is committed as a235c20c. Focused run 46070 passed all four new cases in 12.29 seconds; managed-control regression 38319 passed all 106 cases in 39.55 seconds; lint 39442 and TypeScript/Vite build 4815 passed. Existing large-bundle warnings remain. Actual 1440/390 layout rechecks and the final full coverage run are still required; no visual GO is inferred from component tests.

## Browser continuation and mobile layout repair

The restored fixture uses the owned API container `theiss-b05-browser-c47a9e` (ID `29ce801e275076afeb4a27e175157dec39de737c5675e4b38eea594f0ee3456c`), dashboard `f4896c46-bd21-4cbd-a29e-503bd5f1f065`, main database `theiss_b05_browser_c47a9e` and scratch database `bidb_test_b05browserc47a9e`. Browser work uses IAB browser 2/tab 1, loopback port 8002 and synthetic publication revision 1/reset epoch 0. Private credentials remain in ignored operational state and are not evidence artifacts.

Actual desktop discovery now has separated labels and readable date fields. At 390px, browser inspection found a 541px header overflow and 200px-tall ordinary control wrappers: a desktop flex basis became height in column layout. Independent preflight and source review accepted the bounded responsive correction, committed as `3942c644`. Header tests passed 7 cases (2cf8a1); managed suites passed 73 cases in 3 matching files (14443), lint 75044 and build 61470 passed. The requested ManagedDashboardLayout test path matched no separate suite; this result is explicitly three files, not four.

Actual narrow recheck: document width 375px within the 390px viewport; Category wrapper height 48px; Dashboards/Admin/account right edges 238.67/310.67/358.67px. Profile and Logout remain available; natural Escape returns focus to the named Account menu button. Desktop navigation/email remain visible. [Mobile layout evidence](theiss-b05-browser-evidence-2026-10-29/mobile-layout-fixed.jpg).

The real option journey reached all 219 values after two Load more operations, selected Candidate brand 215, then Select all produced 219 selected options. Individual deselection reduced that to 218; Clear emptied the selection. Subsequent stable A/B selection, natural keyboard measure changes through all four measures, slider civil-date synchronization and restoration after reload were observed. These observations supplement the existing headless API/persistence proofs; they do not replace them.

## Browser-discovered annual category defect

G01 total annotations used year strings as categorical range coordinates. Installed Plotly interpreted `2025`/`2026` as serial category coordinates rather than positions 0/1, expanding the range and compressing both bars to one pixel. [Before](theiss-b05-browser-evidence-2026-10-29/desktop-annual-findings.jpg). Independent preflight and source review approved category-position mapping and display-only absolute-number formatting. Commit `4938283a` preserves raw plotted/hover values, uses numeric category positions for annual and weekly totals, and pins category order. Parent converter/renderer run 56bb56 passed 47 tests; build 28634 passed.

Actual 1440px recheck shows both 2025 and 2026 ticks and separated bars about 235px wide, with supplied totals above their corresponding stacks. G02 remains correctly proportioned. [After](theiss-b05-browser-evidence-2026-10-29/desktop-annual-fixed.jpg). This repair is source/browser accepted; overall B05 remains pending.

## Remaining chart readability correction

Actual narrow G11 inspection found its two summary boxes and year key distinct, but the duplicate inner Plotly title clipped and the bottom unavailable-data annotation extended from x96 to x669 beyond its x40–334 plot, overlapping the horizontal axis. [Observed defect](theiss-b05-browser-evidence-2026-10-29/mobile-scatter-findings.jpg). This image was corrected using the native viewport screenshot bytes; the earlier clipped screenshot API call captured the document top and was not valid scatter evidence.

Independent preflight approved optional card-controlled title suppression (standalone renderer keeps its title) and public pure presentation notes rendered as wrapping React text below the fixed-height plot. The six-file implementation is frozen for review. Parent run 125 passed all 66 converter/renderer/card cases in 7.91 seconds. Final source review, static checks, actual desktop/narrow rechecks and the updated full bounded coverage run remain outstanding. B06 production implementation remains gated on complete B05 acceptance.

The title/notes implementation subsequently received independent source GO and was committed as `0176b6b0`. Lint 56668 and build 57732 passed. Actual narrow recheck confirms no duplicate Plotly title, distinct summaries/year key, unobscured axes and notes wrapping within x40–334px below the fixed-height plot. [Corrected narrow scatter](theiss-b05-browser-evidence-2026-10-29/mobile-scatter-fixed.jpg). Full browser-matrix acceptance remains pending.

## Resumption on 2026-11-04

Twelve later commits through `0927b54c` change production only through dashboard-router OpenAPI tags; there are no intervening frontend changes. The new [source audit](theiss-resumption-contract-audit-2026-11-04.md) records three corrected playbook contract defects and B06's readiness for formal plan validation. Unrelated local agent configuration, migration planning, problem and ZIP files are preserved.

The old full-test process 38904 and coverage summary were unavailable after the pause, so no result is inferred. Recovered complete bounded-worker run 83069 failed: **449 passed / 6 failed, 43 passed / 1 failed files, 455 tests in 44 files, 712.40 seconds**. All six failures are in ManagedDashboardView: the two large paging/union journeys exceeded their 15-second budgets; both literal former-sentinel journeys and the select-all retry could not find the Audience option; deferred select-all/context replacement exceeded five seconds. The Audience combobox was closed in the option-failure DOM. Import time was 1100.47 worker-seconds and tests 162.43 worker-seconds. These are observations, not a diagnosis of either product behavior or scheduling. Read-only test investigation and focused reproduction are in progress; the previous 435-case coverage pass does not accept these newer sources.

The owned browser runtime is absent again. Under the current API-first verification playbook, restoration uses the existing guarded test-database lifecycle only for isolated environment bootstrap; all dashboard provisioning and fixture publication must go through public APIs. The historical direct database seed recipe is not reused. B05 and B06 remain incomplete.

## Baseline recheck and design handoff on 2026-11-05

The isolated runtime published a 227-row synthetic batch through the public provisioning, admission, member upload and finalize APIs with the real worker. It returned `completed`, progress 100, publication revision 1 and reset epoch 0. Public managed queries returned eleven charts for each of the four measures. The owned dashboard was `85f8c12b-f4fc-4041-86fa-fa8de4b9ac92`. The browser signed into the isolated instance and listed it. The new design request superseded the remaining V1-only visual walkthrough. The temporary API, worker and Redis were absent on the next Docker inventory. Guarded cleanup 18968 completed for this run's two uniquely named test databases.

The six failed ManagedDashboardView cases passed together in an isolated one-worker run without coverage (15000, 35.60 seconds). The full one-worker V8 coverage run (87709) then passed all **455 tests in 44 files**, with 75.88% statements, 71.10% branches, 69.03% functions and 76.52% lines. The JSON report is in ignored `.ai/tmp/theiss-v2-baseline-vitest-20261105.json`. No assertion, timeout or runner configuration changed. The earlier six failures remain an observed two-worker result. This establishes the one-worker baseline and does not identify the exact cause of the earlier failures.

[Design v2](../codex/26-theiss-dashboard-design-v2-execution.md) takes over the changed query and presentation scope. Keep this evidence for the V1 baseline and rebase the active B05 browser gate and B06/B07 integration on the new contract.
