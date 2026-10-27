# B03-A verification record

Date: 2026-10-27. Status: implementation in progress; no runtime acceptance.

## Readiness

Independent Validator returned GO after the Planner made lifecycle operations, membership/deletion predicates and authoritative PostgreSQL expiry/lease fencing explicit. Preparation was committed as `eba30318`.

## Preliminary static implementation review

Four mandatory fixes were returned to the Implementor:

- Match observed lifecycle status in terminal/revocation CAS, including same-generation state changes.
- Reject symlinked staging base or batch roots redirecting ownership to a sibling batch or outside configured storage.
- Persist the approved member FAILED state and safe structured error through a fenced member-failure operation.
- Recheck parent execution claim, lease and absolute expiry at the member UPDATE, including expiry between parent/member statements.

Candidate scans also need bounded fair pagination before C integration; protected older rows must not starve actionable rows.

This review was static and preliminary. Required implementation tests, independent runtime review and acceptance remain pending. An account usage-limit interruption preserved partial source changes; the Implementor resumed after the user requested continuation. No real exports were processed.

## B03-B preparation

The detailed B handoff received provisional GO_WITH_CHANGES for zero-eligible accounting. The coordinator corrected it: N excluded source rows retain source_rows=N and excluded_rows=N, while eligible_rows=aggregate_rows=0. Final GO remains gated on accepted A signatures and revalidation. No B code is implemented.
