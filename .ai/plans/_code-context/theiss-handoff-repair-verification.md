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
