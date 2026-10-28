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
