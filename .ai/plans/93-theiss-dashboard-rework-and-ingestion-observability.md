# 93 – Theiss dashboard rework and ingestion observability

This execution addendum serves the existing [TRR-02 Theiss dashboard follow-ups](../../docs/roadmap/r-04-theiss-row-reduction.md#trr-02) milestone and supplements [Plan 92](92-theiss-dashboard-followups-acceptance.md). Planning triage examined `feat/react` at `91fff3cb` and used the user's dashboard observations. The screenshots and timing descriptions are reported observations. Each task pins its own executed evidence. The [development process](../../docs/00-overview/development-process.md#plan-authoring) owns review and dispatch.

DeepSeek performs every research and implementation task in this addendum. Codex independently verifies the specified checkpoints. The maintainer owns product rulings, including the notification behavior in THF-06.

## Findings and release checks

| Finding | Reported behavior and required outcome | Delivery and independent evidence |
| --- | --- | --- |
| THF-01 | Selecting `СРЕДСТВА ОТ БОЛИ В МЫШЦАХ И СУСТАВАХ` raises "You do not have access to this dashboard" and removes the entire report. Other categories work. | 340 → 341 if the cause warrants a fix. 358 verifies the pinned failing/control requests, user access and recovery. |
| THF-02 | Theiss G01 reports 17,050 of 17,196 facts and G07 5,506 of 5,652. The product default for every dashboard and chart type must include every available matching fact and remove the visible `Partial coverage` label. A volume exception needs a measured bound and an explicit outcome. | 342 → 343 → 362. Reconcile both example scopes, inspect shared paths, verify representative real data at baseline and at least 10×, then test the over-limit boundary. Research 303 and the withdrawal of 304/305 document only the earlier 248-fact case. |
| THF-03 | The lower-level 2024/2025/2026 selector must update the already-applied scope immediately. Main edits stay draft until Apply. | 344 → 315. Read/export checks distinguish market and structure, and V2 G11 uses selected `profile_year` intersected with applied dates. Tasks 306 and 312 are historical prerequisites. |
| THF-04 | The action panel belongs outside the gray filters, above them and below the header, with visually consistent spacing above and below. | 345 with inline verification. Check DOM order and rendered spacing for upload, reset, outcome, PDF, and palette; Apply and Discard stay with the filters. Task 301 stopped at before-fields placement within the panel. |
| THF-05 | Adjacent segments from different series share a color in multiple scopes. Two concrete cases: G07 `distribution` reproduces the 16 %/29 % R.O.C.S. adjacency as `Unknown` vs `Сетевой`; G08 `prime_status` lets an unlisted non-prime label adopt `palette.others` while canonical `Unknown` draws. | 346 → 347 → 314. Verify the documented global default across applicable dashboard/chart types and colors matched to legend swatches on screen and exports. Tasks 311 and 302 provide narrower prior evidence. Chart-code attribution corrected on 2026-12-10: `prime_status` belongs to G08, `distribution` to G07; both charts carry the same hash-fallback defect (audit `F-01`, research 346 §2.1 and §2.3). |
| THF-06 | The successful publication message remains visible indefinitely. | 348 delivers published references and exact proposed timing and dismissal rules for the maintainer to agree. Open implementation only after agreement. |
| THF-07 | The upload screen reports 11 of 11 transferred yet sits at 99% with inconsistent server-phase wording for a reported 15–20 minutes. Stages and durations must be measurable. | 349 → 350 → 359. Check truthful stage and per-file status where measurable, typed and compatible programmatic access, resume, and measured overhead. Earlier task 178 protected indeterminate completion and supplies a comparison. |
| THF-08 | The progress screen is hard to understand. | 351 → 359. Show transfer completion separately from processing, with current/completed phases, overall stopwatch, elapsed per phase, per-file status and truthful waiting and terminal states. |
| THF-09 | Operators need to reconstruct processing, durations, retries and failures for a specific upload. | 352 → 359. Independently retrieve correlated stage evidence across services and check measured overhead. |
| THF-10 | Logs and temporary files need a combined size limit and regular cleanup; every file-based log must rotate or be forcibly cleaned. | 353 → 354 → 361. Verify audited roots and sinks, rotation, total usage, bounded degraded behavior and protection of active artifacts. |
| THF-11 | Weekly Dynamics keeps the original tick subset during zoom. | 355 → 356 only if a supported Plotly solution works → 316. Verify additional week-start ticks as space permits, zoom/pan/reset, full-range export and exact ISO week alignment. |
| THF-12 | The smaller input export yields no reported improvement in upload processing or rendering. | 357 → 360. Independently check matched sampled input ratios, phased times, render comparisons and evidence of bottlenecks. 216 and 309 retain their existing filter and aggregate checks. |
| THF-13 | Checking a category or entity can move the selected option to the bottom and visibly refresh the open list. Keep surviving rows in place across a toggle and contextual refresh, with the current search, focus and scroll. | 363 with inline verification. Check exact row order and selection, delayed option responses, contextual eligibility and zero chart reads until Apply. |

## Reproduction and evidence

- Use the [reference report on feat/react](http://localhost:5173/dashboard/3e570154-fb75-4678-a9f2-c3fd1770899a) read-only for comparison. In each development branch, create a disposable dashboard through Admin → Dashboard Management → Create Dashboard → Package → `theiss`. Use Upload Data → Start and confirm Load if prompted. Wait for a published revision before observing chart responses. Never reset the reference report.
- Main fixture source is `C:\py_dev\mkobi\data\tmp_uploads\theiss\data`. Choose a representative subset first and expand only if the exact category, dates, chart or behavior needs it. Pin branch SHA, app/SPA build, package and publication revisions, manifest, dashboard, applied filter payload, permissions and observed scope. Label minimal deterministic fixtures and evidence from prior builds as such.
- Benchmark inputs are `C:\py_dev\mkobi\data\tmp_uploads\theiss\data_old` and the newer directory above. At planning intake they contained 35 and 11 archives respectively, which are file counts. Compute the parsed logical-row ratio before choosing the paired workload. A 4:1 ratio would mean about four old rows per new row; choose a small matched scope and pre-register the duration budget. A full upload was reported to take roughly 40 minutes and depends on CPU availability. Preserve chronological and semantic comparability, document byte, column and cardinality differences, and control for changing input mix. Separate transport, queue, preparation/aggregation, publishing, query and client render timing. Use `tests/dashboard_packages/theiss_v2_managed_batch_rehearsal.py` and the existing parity oracle where applicable.
- The THF-02 capacity evidence has a separate scope and budget from the THF-12 old/new timing study. Describe real fixture size, parsed and eligible records, output cardinality and rendering load; use deterministic realistic scaling when larger real data is unavailable. Prove the shared default on managed and ordinary paths, preserve source absence and explicit filters, and keep machine-readable diagnostics. Measure baseline, at least 10× and the over-limit boundary. Record the owner-approved global behavior in the decision register before acceptance and document the measured contract in the owning dashboard guides.
- Use callable/service/API and frontend model tests for parity. Browser automation supplies complementary rendered evidence per the [browser evidence guide](../../docs/99-reference/browser-evidence-guide.md). Put research in `.ai/research/`, independent verdicts in `.ai/tasks/validation/` and temporary artifacts in `.ai/tmp/`.
- Use one exclusive shared-stack slot for uploads, publication and all upload-dependent measurement. A file is reusable once its fixture, scope and publication are pinned. Read-only and isolated checks may proceed in parallel. No concurrent shared-stack benchmark, verification publication, or reset.

## Dispatch and research decisions

1. Start the unblocked evidence work independently. Begin 340, 342, 346, 348, 349, 353, 355 and 357 within the shared-stack constraint. Earlier research 312 and delivered 306 inform the reproduction-first year work.
2. Review each research report for its named `go`, `go-with-changes` or `no-go`. Record `go-with-changes` adjustments in the dependent specification before dispatch. A `no-go` withdraws a directly dependent implementation that relies on the rejected design. Keep independent purposes attached to the research evidence, remove ordering-only edges to withdrawn tasks, and update verify and dependency references to the evidence that remains. Never close the reported symptom on missing evidence; report the unresolved owner/input. In THF-02 a source-null explanation settles only the reproduction. The approved global default and removal of the visible label still apply. If no safe architecture meets the measured requirement, return the capacity evidence and unsatisfied product criterion to the maintainer. Record a truthful volume exception separately from source absence. For THF-11, return any verified public-API limitation without vendor modification. For THF-06, the research proposal precedes the maintainer ruling and the later implementation task.
3. Serialize changes to `ManagedDashboardView.tsx` across 341 → 344 → 345 → 363 and to `managedChartV2Figure.ts` across 347 → 356. Serialize the server progress/worker logging seam 350 → 352 and its log configuration/runbook 352 → 354. Upload UI 351 can proceed once the authoritative contract is available. Reassess file ownership if research changes any proposed targets.
4. Review 314, 315 and 316 at current delivered revisions. Preserve their original scenarios and run the added cases. Verify independently with 358–362 on receipt of their relevant evidence. Verify separate outcomes even when they share a fixture or an environment. Issue and route each failed criterion individually, with a pinned reproducer.
5. The consolidated TRR-02 report must cover the existing milestone exit checks and give a disposition for every finding in this addendum with the exact observation and owner. The addendum carries no milestone transition.

## Split rationale

- A failed category selection, global chart completeness, live year transition and placement use different acceptance evidence. Category recovery waits for causal proof; global chart completeness waits for the measured cross-dashboard design.
- Renderer-wide style and weekly zoom need separate feasibility gates. They overlap in figure code, so their implementation order avoids concurrent edits without coupling their acceptance.
- Split server progress, progress UI, operator logging and retention because each has its own contract and failure modes. Progress and retention verify independently, even when both use one scheduled stack.
- The input benchmark has its own controls and an independently repeated pair. Notification design has an explicit maintainer decision and will receive a later implementation assignment after approval.
- Option movement and visible refresh share the open-list behavior under test in 363. The option request and Apply contracts remain the boundary for the inline checks. Task 216 retains its broader verification of the original filter flow.

## Task graph

Task IDs identify their owners. Solid arrows show task dependencies inside this addendum. Archived context and previously delivered prerequisites remain in the task files. A dashed arrow leads to the maintainer decision.

```mermaid
flowchart LR
    T340["340 · DeepSeek"]
    T341["341 · DeepSeek"]
    T342["342 · DeepSeek"]
    T343["343 · DeepSeek"]
    T344["344 · DeepSeek"]
    T345["345 · DeepSeek"]
    T346["346 · DeepSeek"]
    T347["347 · DeepSeek"]
    T348["348 · DeepSeek"]
    T349["349 · DeepSeek"]
    T350["350 · DeepSeek"]
    T351["351 · DeepSeek"]
    T352["352 · DeepSeek"]
    T353["353 · DeepSeek"]
    T354["354 · DeepSeek"]
    T355["355 · DeepSeek"]
    T356["356 · DeepSeek"]
    T357["357 · DeepSeek"]
    T358["358 · Codex"]
    T359["359 · Codex"]
    T360["360 · Codex"]
    T361["361 · Codex"]
    T362["362 · Codex"]
    T363["363 · DeepSeek"]
    V314["314 · Codex"]
    V315["315 · Codex"]
    V316["316 · Codex"]
    T348 -.-> Decision["Maintainer approval"]
    T340 --> T341
    T342 --> T343
    T341 --> T344
    T344 --> T345
    T345 --> T363
    T346 --> T347
    T349 --> T350
    T349 --> T351
    T350 --> T351
    T349 --> T352
    T350 --> T352
    T353 --> T354
    T352 --> T354
    T355 --> T356
    T347 --> T356
    T340 --> T358
    T341 --> T358
    T349 --> T359
    T350 --> T359
    T351 --> T359
    T352 --> T359
    T357 --> T360
    T353 --> T361
    T354 --> T361
    T342 --> T362
    T343 --> T362
    T346 --> V314
    T347 --> V314
    T344 --> V315
    T355 --> V316
    T356 --> V316
    classDef task fill:#cfe8ff,stroke:#2f6f9f,stroke-width:1px,color:#000000
    classDef gate fill:#ffffff,stroke:#2f6f9f,stroke-width:1px,stroke-dasharray:4 3,color:#000000
    class T340,T341,T342,T343,T344,T345,T346,T347,T348,T349,T350,T351,T352,T353,T354,T355,T356,T357,T358,T359,T360,T361,T362,T363,V314,V315,V316 task
    class Decision gate
```
