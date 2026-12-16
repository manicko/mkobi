# Codex verification queue review

Reviewed and re-resolved `1d0d7a0cc089fc26751081dbc43975b4dffc1723` on 2026-12-16. This review covers the Codex verification queue and its immediate decisions and gates. It uses maintained behavior checks, prior evidence at its own revision, and targeted source review. The maintainer requested closing obsolete verification work and avoiding repeat timed campaigns. Task dispositions below leave admitted objective criteria and product thresholds in force.

## Closure evidence

| Task | Review verdict and disposition | Evidence |
| --- | --- | --- |
| 216 | Legacy timing axis unverified. Retired the old campaign. | Dec 9 report records populated request counts and one timing arm. Current 53 view checks cover audience restore, search and paging, draft edits and retry. The pre-215 arm is unavailable and DIA-5 supersedes the old year request. OBJ-007/C1 remains active. |
| 309 | Historical evidence accepted as historical. Retired the repeat replay. | Dec 9 paired PG19 report records 17.548 → 7.791 ms warm median on the clipped query, identical row counts and measure sums, and populated schema refusal/recovery. Six current migration checks passed. The raw bundle and old app rollback image were unavailable. |
| 314 | Current figure checks passed. Retired the repeat capture campaign. | 299 tests across chart conversion, weekly labels, rendering and PDF plans cover palette A–E, sparse and pooled groups, known and unlisted segment labels, overflow and color parity through the shared figure compiler. Current rendered G07/G08 inventory and export captures were not run. The rendered history is in the Dec 9 report. |
| 315 | Accepted with advisories under DIA-5. | The interaction and focused view checks verify zero HTTP on a cached year switch, stable market charts, preserved draft, and the displayed year's export projection. Four current PostgreSQL structure checks confirm all-years and selected-year parity, including the G11 missing-year probe. [Plan 105](../../plans/105-multiyear-structure-read-fix-plan.md) records earlier real 2024–2026 rendered observations. No new visual G11 export capture was made. |
| 339 | Superseded by the measured `PERF-R10` ruling. | Task 388 measured the readiness query with a globally absent key. The GIN returned an empty bitmap without scanning the relation. The ruling retains this path. Task 447 still owns the separate index-block inquiry. [Decision register](../../../docs/00-overview/decision-register.md) |
| 358 | Accepted with advisories using the original incident's unavailable-scope clause. | Five UI cases passed. They cover category options 401 recovery with the current chart retained and actual terminal 403 with no Retry. Current PostgreSQL tests confirm denied access for unrelated, inactive and revoked actors. The original deployment revision, principal and failing category response were never captured. |
| 359 | Retired the obsolete timing verification. | 77 current upload UI tests passed. Static evidence shows stage-event fencing by batch, generation and attempt and publication logging after commit. The historical B/A threshold cannot be established by the maintained same-version A/A check. Task 475 covers current monitor state and deterministic overhead once its implementation lands. No new full lifecycle trace was claimed. |
| 360 | Retired the repeat benchmark. | Recounted 35 and 11 archives and 352,112,434 and 34,220,706 bytes, matching 357. The historical 1.36× ratio is job total and 1.17× is elapsed batch time. The summary of 357 conflated them. The campaign had no browser measurement, so a larger payload cannot identify rendering as causal. [357 evidence](../../research/357-theiss-old-new-input-benchmark.md) |
| 361 | Accepted with advisories. | [Independent Linux evidence](354-combined-storage-budget.md) covers real lock contention, active-file protection, bounded reclaim, rotation and retry accounting. Current Windows checks passed 95 with two platform skips and one libmagic import failure. The latter is an environment limitation of this run. |
| 445 | No-go for this optional refactor. | Static review of `_ScopeCensus` and `SegmentScope` found plumbing for the integer without a decision consumer. The repository still uses the underlying count to derive `store_covered`. No runtime defect or measured gain warrants modifying the coverage path. |

Historical references for 216, 309 and 314 are in [the December 9 report](codex-verification-prep-2026-12-09.md#5-per-task-evidence).

## Open gates and findings

| Unit | Verdict | Finding and next action |
| --- | --- | --- |
| 210 | Blocked · maintainer | GitHub's read-only Actions request returned zero runs. Local workflow delivery is recorded. Passing and controlled failing pilot runs and required-check receipts remain needed. Task 252 follows 210 and the registry/rollback inputs. Task 435 owns evidence at the integrated branch revision. |
| 316 | Requires rework · DeepSeek then Codex | **VI-1d0d7a0-figures-01**, quality, major, high confidence. On a three-week domain the production `weeklyLabelBudget` with retained zoom `100..110` emits `[2.5, 2.5]` and only the last tick. The mounted renderer retains the ordinal window by chart ID across Apply. Task 478 owns the correction. |
| 338 | Blocked · Product Owner | ADR-007 remains proposed. Implementing generic additive APPEND needs approval of the per-function state contract. The existing managed behavior does not authorize it. |
| 362 | Blocked · 365 and maintainer | Current exact counters and completeness/refusal cases passed. The earlier [365 campaign](../../research/365-managed-read-path-capacity.md) recorded three deadline failures at 10×. The extended-deadline best and median were 70.36 s and 90.76 s against the 30 s requirement. This remains a capacity decision or implementation gap. |
| 382 | Current interaction behavior reviewed. Integrated timing evidence remains open · Codex and maintainer. | **VI-1d0d7a0-interaction-02**, evidence, major. Current tests check no draft chart work, declared dependencies, Apply evidence, and response fencing. Prior options-only p95 was 3,303.2 ms against 200 ms. The original timed rendered limits and matched comparison remain admitted. Use one attributed measurement only if settling those criteria still warrants it. A failed timing result cannot close the gate as passed. |

Active product and implementation queues outside this validation, including publication performance and the Import Monitor batch, were checked for dependencies. They retain their own execution and independent acceptance.

## Checks

- Frontend focused runs. 299 figure/render/planner cases, 28 weekly cases under `TZ=America/New_York`, 53 focused view cases, five category authorization cases and 77 upload UI cases. The generated contract check passed directly. A parallel projection test hit a five-second timeout and the single-worker projection/post-paint rerun passed 15 tests.
- PostgreSQL 19. Focused package API, snapshot, coverage, preprocessing, witness and aggregate caps plus migration and all-years cases. 186 passed and three skipped. Two skips need the raw archive and one needs enough rows to force an index-plan choice. The test lane tore down its resources.
- Retention on Windows. `pytest -q -p no:cacheprovider tests/test_staging_capacity.py tests/test_logging.py tests/test_file_cleanup.py`. 95 passed, two skipped, one import failure for missing libmagic. Linux rotation and constrained-storage evidence is historical.
- The fresh criteria were exercised with bounded functional checks. No complete import replay, full suite, full browser matrix, hosted workflow dispatch or fresh timing campaign was run. Reports with exact focused commands and the weekly runtime reproducer are in `.ai/tmp/validate-impl/1d0d7a0/`.

## Planning handoff

Operation `REPLAN`, target `TRR-02 / OBJ-007 / 316`. `changed_ids` has created `[478]`, amended `[316]`, reopened `[]` and cancelled `[]`. `dependency_edges` is `356 → 478` and `478 → 316`. `dispositions` maps `VI-1d0d7a0-figures-01` to new task `478`, DeepSeek. `316` independently checks the repaired zoom behavior.

```mermaid
flowchart LR
    A["478 · DeepSeek · ready"] --> B["316 · Codex · pending"]
    classDef task fill:#cfe8ff,stroke:#2f6f9f,stroke-width:1px,color:#000000
    class A,B task
```

Other remaining gates in this review:

```mermaid
flowchart LR
    CI["Maintainer · Hosted pilot"] -.-> T210["210 · Codex · External evidence"]
    T210 --> T252["252 · DeepSeek · Blocked"]
    G["Maintainer · Registry and rollback"] -.-> T252
    P["Product Owner · ADR-007"] -.-> T338["338 · Codex · Decision pending"]
    C["Maintainer · Supported capacity"] -.-> T365["365 · DeepSeek · Capacity unresolved"]
    T365 --> T362["362 · Codex · Blocked"]
    T382["382 · Codex · Timing evidence open"]
```

## Reconciliation note (planner, 2026-12-16)

Integration id reconciliation, not a re-reading of the verdict or the finding. On the rebased
branch id `476` is held by the closed PA-ING-07 member `476` (batch `471`,
`.ai/tasks/done/476-rework-terminal-monitor-action-required_DONE.yaml`), whose records, closure
evidence and commits are untouched. The live TRR-02 task this review created for finding
`VI-1d0d7a0-figures-01` is therefore task `478` (`.ai/tasks/todo/478-reset-weekly-zoom-on-domain-change.yaml`,
`former_id: '476'`, `record_correction` naming the same mapping). The three live references above
were corrected to `478`; the original wording, preserved verbatim, was:

- Open gates row (316): "Task 476 owns the correction."
- Planning handoff: "Operation `REPLAN`, target `TRR-02 / OBJ-007 / 316`. `changed_ids` has created `[476]`, amended `[316]`, reopened `[]` and cancelled `[]`. `dependency_edges` is `356 → 476` and `476 → 316`. `dispositions` maps `VI-1d0d7a0-figures-01` to new task `476`, DeepSeek. `316` independently checks the repaired zoom behavior."
- Graph node: `A["476 · DeepSeek · ready"] --> B["316 · Codex · pending"]`

Mapping: `476 → 478`. Finding `VI-1d0d7a0-figures-01`, its disposition to the DeepSeek task,
the section verdict, the closure evidence and the checks above are unchanged. Task `316`
names `478` in `depends_on`; the PA-ING-07 graph in plan 107 and the closed records 471-477
keep their own `476` and are not edited.
