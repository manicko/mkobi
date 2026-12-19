# Batch 486 implementation validation

Reviewed the Managed-only cutover from `32bec4e8` through `373f4d335437d429f5bd3f55bbe7aeb992d55d79`, plus the open verification queue. Authority: ADR-009, TRR-R10 and R13–R15, and the effective OBJ-027 criteria. Research audit 365 is considered for 362 readiness only.

## Verdicts

| Unit | Verdict | Basis |
| --- | --- | --- |
| 486 / MD-01 | REQUIRES REWORK | Gate 494 did not accept the integrated cutover. |
| 487 | ACCEPTED WITH ADVISORIES | Recorded go-with-changes dispositions. A non-empty deployment remains bounded by exact attestation. |
| 488 | REQUIRES REWORK | R4. Both current releases load from the actual wheel. |
| 489 | REQUIRES REWORK | R7. Demo loads, publishes and queries through the managed runtime. |
| 490 | REQUIRES REWORK | R4 shared period-source gap. Shipped exact-date overlap, cancel and confirm passed. |
| 491 | REQUIRES REWORK | R1, R2 despite passing migration and provisioning tests. |
| 492 | ACCEPTED WITH ADVISORIES | Package-only provisioning and generated contract verified. Browser flow unverified. R5. |
| 493 | REQUIRES REWORK | R3. Real wheel passes independently of the mandatory check. |
| 494 | REQUIRES REWORK | C3 fails. The Admin and APPEND browser checks remain unverified. |
| 316 | ACCEPTED WITH ADVISORIES | Chrome label geometry and zoom, focused tests in two time zones, production PNG renderer. Full PDF raster unrun. |
| 382 | REQUIRES REWORK | R7. AW-8 missed the p95 target (R8). Coverage of the eight criteria is partial. |
| 210 | BLOCKED | Maintainer publishes the workflow and supplies passing and failed pilot receipts, branch and runner. Codex verifies. |
| 252 | BLOCKED | 210, and maintainer-approved immutable registry namespace, identities and rollback baseline. DeepSeek executes, Codex verifies. |
| 362 | BLOCKED | Audit 365 delivered. Product Owner decides how to dispose of or qualify the 10×/30 s capacity requirement. |
| 414 | BLOCKED | Maintainer authorises a substitute or criterion disposition for cancelled 413. |
| 435 | BLOCKED | Maintainer publishes the integrated branch and supplies hosted run ID, tested SHA and URL. |

## Findings

| ID | Root | Axis | Unit | Severity | Evidence and correction | Disposition |
| --- | --- | --- | --- | --- | --- | --- |
| VI-486-quality-01 | R1 | Quality | 491 | Critical | Static. Deployment app-role grants include DML for all public tables. `CREATE_GUARD_FUNCTION_SQL` uses session configuration for admission. Enforce a read-only release catalog for the runtime role across initialization and upgrade. | REPLAN 491 inside 486 |
| VI-486-E494-01 | R1 | Evidence | 494 | Critical | Runtime. A read-only catalog query on migrated PostgreSQL 19 returned true for runtime-role SELECT, INSERT, UPDATE and DELETE privileges. Assert the real deployment privileges in the integration test. | REPLAN 491 inside 486 |
| VI-486-quality-02 | R2 | Quality | 491 | Major | Static. Migration 000014 loads the current registry online and offline. Its test derives expected rows from the same resolver. Pin the revision's release projection independently of later registry changes. | REPLAN 491 inside 486 |
| VI-486-D-01 | R3 | Delivery | 493 | Major | Static. `Invoke-TemplateCompliance` and the required CI lane exercise source and synthetic installed layout. Include an actual build/read of both registered packages and a bounded failure control. | REPLAN 493 inside 486 |
| VI-486-D-02 | R4 | Delivery | 488/490 | Major | Static. `DashboardPackageDefinition.validate_references` permits supersets and reordered chart dimensions. `detect_append_overlap` assumes one exact ordered base grain. Validate and share the period-source resolution. Theiss and Demo currently have an exact match. | REPLAN 488 and 490 inside 486 |
| VI-486-quality-03 | R5 | Quality | 492 | Minor | Static. `DashboardPackageService.apply` chart-limit guidance points to retired graph management. Update it for template-owned charts. | Advisory |
| VI-486-queue-01 | R6 | Evidence | 414 | Major | Static. Cancelled 413 cannot satisfy the remaining live semantic migration obligation. A substitute or explicit criterion disposition requires maintainer authority. | Maintainer decision |
| VI-486-gate382-03 | R7 | Delivery | 489/382 | Major | Static plus runtime fixture. Demo declares measure_selection and routes to ManagedV1DashboardView because ENTITY_SCOPE_V2 is absent. The V1 audience test explicitly observes a chart request immediately after a select without Apply. This violates DIA-1 and AGENTS rule 19 when Demo uses the same path. Apply staging must work for templates without entity scope. | REPLAN 489 within 486, coordinate with 376, then recheck 382 |
| VI-486-gate382-04 | R7 | Evidence | 382 | Major | Static. The frontend architecture justifies the V1 exception on the premise that no shipped package uses it. Demo is a registered, packaged release for development and test. Reconcile this premise as part of fixing the shared path. | Revalidate 382 after 489 and shared interaction rework |
| VI-486-gate382-05 | R8 | Evidence | 382 | Major | Runtime. The documented options-only benchmark measured p95 506.8 ms against the approved 200 ms target. The instrumented vocabulary query accounted for 355.7 ms and bounds for 1.8 ms. Resolve the performance criterion on this evidence. Treat historical timings from a different run as context. | Route to the DAI-01 owner and then revalidate 382 |

The findings above were established with high confidence. Batch 486 remains open. Research 487 has a terminal go-with-changes record with attributed dispositions. No member was cancelled. A technical finding must be tested again after correction before recording integrated closure.

## Independent evidence

- AC1. Built and installed an actual Linux wheel, verified package import from the isolated install and validated Theiss 2.0.0 (11 charts) and Demo 1.0.0 (2 charts). Scaffold registration passed within the compliance selection. R4 still blocks accepting the shared date-only contract.
- AC2. The compliance selection exercised both managed imports and queries, exact-date checks, confirmation and cancellation. The isolated UI test selection passed 102/102. The actual Admin/APPEND browser sample was unrun, and the Demo interaction issue remains.
- AC3. Focused migration and provisioning passed 82/82. Fresh installation reached PostgreSQL migration 000014, Alembic reported no drift, and the generated TypeScript contract check passed. Catalog privileges contradict the release authority requirement, so AC3 fails.
- AC4. Exact local CI selection passed 144/144. Its deliberate missing-resource control exited 1 with the expected missing Demo metrics.json error. The mandatory check still needs the actual artifact. Hosted execution and the aggregate backend run were unrun.
- 316. Production frontend build passed. Isolated Chrome at 1838 and 390 px saw 65 and 7 ticks on the 130-week case and all 6 on the short narrow case. No clipping or overflow. Native zoom, pan, reset, legend toggle and resize passed. ISO fixtures passed 275 tests, plus 28 in America/New_York. The actual PNG encoder produced 1920×1080 with a full-domain figure. PDF geometry was covered in tests. A full PDF raster and live data check were unrun.
- 382. Vitest managed view/API 181/181 and interaction/fence 22/22. Production build passed. One bounded options-only benchmark used 269,892 synthetic rows, three warm-ups and 15 measured runs. Median 417.0 ms, p95 506.8 ms, range 403.7–506.8 ms. The result is a target miss on the observed test host. Production browser request/plot timing, real-surface mutation proof, and full test suites were unrun.
- 382 AW coverage. AW-1 fails on Demo's immediate chart read, with browser timing unrun. AW-2 passed the focused PostgreSQL assertions for index-backed bounds, uncomputed coverage and exact chart counters. AW-3 passed the focused context-slot and frontend assertions. AW-4 and AW-5 have focused shared-path evidence, with live cross-template coverage unrun. AW-6 and AW-7 fail on the V1 exception and the active Demo path. AW-8 missed its latency target even though the five PostgreSQL tests passed. The isolated test project was removed and its owned resources were verified absent.
- Repository checks. Planning graph traversal and read-only hosted run lookup were performed. Roadmap check reported zero failures and 52 warnings. Windows git-grep emitted WinError 206 on the scratch-reference scan.

Lane reports with exact commands: [quality](../../tmp/validate-impl/486/quality.md), [delivery](../../tmp/validate-impl/486/delivery.md), [queue](../../tmp/validate-impl/486/queue.md), [494](../../tmp/validate-impl/486/gate-494.md), [316](../../tmp/validate-impl/486/gate-316.md), [382](../../tmp/validate-impl/486/gate-382.md).

## Handoff

Planning REVIEW returned empty created, reopened, amended and cancelled ids. Pending REPLAN within batch 486 upon explicit rework authorisation. Route R1 and R2 to 491, R4 to 488 and 490, R3 to 493, and R7 to 489 with the existing shared interaction task 376. Keep the approved cutover decisions and existing objective criteria. Repeat 494 against the corrected integrated revision before judging 486 AC1–AC4. Resolve 414 separately with the maintainer. Record 316's verified outcome through the authorized closure workflow. No task, milestone, source, Git history or remote state was changed in this review.

## Remaining verification graph

The read-only planning REVIEW returned this graph. It shows review verdicts. The verified outcome for 316 is recorded above.

```mermaid
flowchart LR
    T210["210 · Codex · blocked"]
    T252["252 · DeepSeek · blocked"]
    T362["362 · Codex · blocked"]
    T382["382 · Codex · requires rework"]
    T414["414 · Codex · blocked"]
    T435["435 · Codex · blocked"]
    T486["486 · Tech Lead · requires rework"]
    T494["494 · Codex · requires rework"]
    M03["M03 · Maintainer · hosted pilot inputs"]
    PO["Capacity decision · Product Owner · required"]
    MIG["413 disposition · Maintainer · required"]
    CI["Integrated hosted run · Maintainer · required"]
    T210 --> T252
    M03 -.-> T210
    M03 -.-> T252
    PO -.-> T362
    MIG -.-> T414
    CI -.-> T435
    classDef task fill:#cfe8ff,stroke:#2f6f9f,stroke-width:1px,color:#000000
    classDef gate fill:#ffffff,stroke:#2f6f9f,stroke-width:1px,stroke-dasharray:4 3,color:#000000
    class T210,T252,T362,T382,T414,T435,T486,T494 task
    class M03,PO,MIG,CI gate
```

Legend: solid = task dependency, dashed = roadmap gate, filled = task, outlined = gate.

## Authorised planning follow-up

**REPLAN completed** for `OBJ-027 / MD-01` batch 486 and `OBJ-008 / DAI-01` gate 382.

- **Created** 499–504. **Amended** 382, 486 and 494, plus plans 109 and 96. **Reopened or cancelled** none. **Unchanged** 362, 316, 210, 252, 414 and 435.
- **New edges** `499 → 500`; `499, 500, 501, 502, 503 → 494`; `502, 504 → 382`. Since 502 is a batch member, the graph resolves its external edge as integrated acceptance of 486. Original edges remain.
- **Dispositions** R1 → 499, R2 → 500, R4 → 501, R7 → 502 with 376 as related owner, R3 → 503, R8 → 504. R5 remains an advisory. R6 still requires the maintainer to dispose of 413 for 414.
- **Documentation** 499, 500, 501 and 503 update their respective ADR-009 sections. The plan serializes overlapping ADR edits at integration. 502 updates the frontend interaction standard and superseded V1 premise. 504 preserves the option contract and 200 ms target and records evidence.
- **Pending inputs** 362 remains blocked on the Product Owner capacity decision, with its record unchanged. Codex owns 494 and 382. Gate 494 waits on all five correction members. Gate 382 waits on accepted 486 and 504.
- **Validation** Roadmap render succeeded. Final check exited 0 with zero failures and 52 existing warnings. The canonical graph confirmed readiness. `git diff --check` passed.
- **Dispatch** Start 499 first, then 501, 502 and 503 through batch 486 as capacity allows. Start 504 independently. Start 500 after 499. No dispatch or commit performed. No refusals remain.

```mermaid
flowchart LR
    T486["486 · Tech Lead · in progress"]
    T499["499 · DeepSeek · ready"]
    T500["500 · DeepSeek · waits on 499"]
    T501["501 · DeepSeek · ready"]
    T502["502 · DeepSeek · ready"]
    T503["503 · DeepSeek · ready"]
    T504["504 · DeepSeek · ready"]
    T494["494 · Codex · waits on corrections"]
    T382["382 · Codex · waits on 486 and 504"]
    T499 --> T500
    T499 --> T494
    T500 --> T494
    T501 --> T494
    T502 --> T494
    T503 --> T494
    T502 --> T382
    T504 --> T382
    classDef task fill:#cfe8ff,stroke:#2f6f9f,stroke-width:1px,color:#000000
    class T486,T499,T500,T501,T502,T503,T504,T494,T382 task
```

The `502 → 382` edge requires acceptance of 486. Membership in 486 carries no scheduling edge.
