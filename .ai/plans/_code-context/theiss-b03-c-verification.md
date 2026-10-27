# B03-C verification record

Date: 2026-10-27. Status: implementation and testing in progress; no C or complete B03 acceptance.

## Readiness

Independent Validator GO followed accepted B API refresh, explicit calendar-year options derived from canonical dates, and optional C lock-timeout forwarding preserving legacy defaults. Narrow MIME scope extension was subsequently authorized after actual Linux admission refused valid semicolon CSV; comma defaults and full content/gzip/size validation must remain intact.

## Preliminary static review

Three mandatory fixes were returned to the Implementor:

- Roll back/release publication SQL locks before draining a timed-out or cancelled Parquet reader.
- Recheck/renew cleanup ownership between filesystem operations, stopping after lease/token loss.
- Avoid default Dashboard/Graph aggregate relationship loads in freshness/heartbeat/runtime verification; use narrow scalar/relationship-suppressed queries.

Required regression proofs: independent dashboard-lock acquisition before blocked-reader drainage; lease loss between unlinks preserves the next sentinel; populated-dashboard freshness emits no aggregate-row SELECT.

## First local runtime milestone

Implementor reported one Linux synthetic end-to-end test passing in4.03s: create admission, actual gzip MIME upload, finalize, serial B preparation and atomic worker publication. Two members100+150 produce250 for all11 graphs. Two years produce22 retained rows, owned year options2024/2025, revision1 and member completion only with publication. This is local evidence only; expanded failure/race checks and independent validation remain pending.

The initial Windows service smoke could not import the pre-existing libmagic runtime. Linux test-app supplies libmagic and uses uv run --no-sync to preserve its read-only environment. Native Windows namespace tests remain required.

No real exports were read or imported. Partial C source remains uncommitted until its local verification handoff.
