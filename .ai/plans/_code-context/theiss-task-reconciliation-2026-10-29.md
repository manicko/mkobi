# Active task reconciliation

Date: 2026-10-29. Scope: explicit user request to keep only unfinished work in `.ai/tasks`. No production code, tests, dependency settings, `.kilo`, `.gitignore`, specification or Git operations changed by this task.

## Inventory and provenance

Before: 40 records in nine phase YAML files. After: **17 unique unfinished records in five YAML files** (two `in_progress`, one `pending`, fourteen `blocked`), plus unchanged templates. Twenty-three records moved to historical contracts: eighteen in four whole-file archives and five completed B05 repair subrecords in one extracted archive. Original record bodies/statuses remain historical; archive banners describe current provenance and supersession. Existing archive collisions were checked before each destination was created; exact source/destination paths were verified inside `C:/py_dev/mkobi` before individual moves.

| Archived contract under `completed-task-contracts/` | Records and disposition |
|---|---|
| `THEISS-B03-C.yaml` | `THEISS-B03-C`, `VERIFY-THEISS-B03`: complete; implementation `5e242e11`, accepted configured-count fix `cf13d778`, recovery proof `f63d13a8`; [current independent acceptance](theiss-b03-independent-validation-2026-10-29.md) |
| `THEISS-B04-REPAIR.yaml` | `THEISS-B04-REPAIR`, `VALIDATE-THEISS-B04-REPAIR`, `VERIFY-THEISS-B04-REPAIR`: complete; `a8c39376` / `40017a69` / `893d9097`, docs `289eac00`; [repair evidence](theiss-handoff-repair-verification.md) |
| `THEISS-B04.yaml` | Original `THEISS-B04`, `VERIFY-THEISS-B04`, `VALIDATE-THEISS-B04`: superseded envelope; original needs-repair/blocked statuses preserved |
| `THEISS-B05.yaml` | Original `THEISS-B05`, `THEISS-B05-GATE`, `THEISS-B05-A`, `THEISS-B05-A1`, `THEISS-B05-A2`, `THEISS-B05-B`, `THEISS-B05-C`, `THEISS-B05-C1`, `THEISS-B05-C2`, `VERIFY-THEISS-B05`: superseded envelope, original statuses preserved; unfinished functional/browser obligations carried to canonical repair verification |
| `THEISS-B05-REPAIR-accepted.yaml` | `THEISS-B05-REPAIR-1/2/3`, `THEISS-B05-ANNOTATION-REFRESH`, `THEISS-B05-REPAIR-REVIEW`: historical complete records. Slices accepted at `aa710b32` / `9b9b1909` / `5f92506c`; interface uses accepted backend commits/docs above |

The current producer GO does not retrospectively establish old C/B03 assertions. The historical B05 repair review record has complete status but no exact original approval report/commit locator; it is preserved without fabricating preimplementation GO. Existing original handoffs and earlier cleanup records remain unchanged. Archive paths and accepted facts are evidence context, not executable pending nodes.

## Remaining graph

Each row lists the union of `depends_on` and `blocked_by`; this is the exact closed acyclic active graph. An empty prerequisite row is actionable from its accepted prerequisites, subject to its specified checks/review.

| Active ID | Pending prerequisite IDs |
|---|---|
| `THEISS-B05-REPAIR-4` | None; accepted slice 3 and annotation interface |
| `THEISS-B05-REPAIR` | `THEISS-B05-REPAIR-4` |
| `VERIFY-THEISS-B05-REPAIR` | `THEISS-B05-REPAIR` |
| `THEISS-B06-GATE` | `VERIFY-THEISS-B05-REPAIR` |
| `THEISS-B06-A` | `THEISS-B06-GATE` |
| `THEISS-B06-B` | `THEISS-B06-A` |
| `THEISS-B06-C` | `THEISS-B06-B` |
| `THEISS-B06` | `THEISS-B06-C`, `THEISS-B06-GATE`, `VERIFY-THEISS-B05-REPAIR` |
| `VERIFY-THEISS-B06` | `THEISS-B06` |
| `THEISS-B07-GATE` | `VERIFY-THEISS-B05-REPAIR`, `VERIFY-THEISS-B06` |
| `THEISS-B07-A` | `THEISS-B07-GATE` |
| `THEISS-B07-B` | `THEISS-B07-A` |
| `THEISS-B07-C` | `THEISS-B07-B` |
| `THEISS-B07` | `THEISS-B07-C`, `THEISS-B07-GATE`, `VERIFY-THEISS-B05-REPAIR`, `VERIFY-THEISS-B06` |
| `VERIFY-THEISS-B07` | `THEISS-B07` |
| `THEISS-D01` | `VERIFY-THEISS-B07` |
| `THEISS-V01` | `THEISS-D01`, `VERIFY-THEISS-B05-REPAIR`, `VERIFY-THEISS-B06`, `VERIFY-THEISS-B07` |

## Accepted edges and alias mapping

- Removed pending `VERIFY-THEISS-B03` edges become `accepted_prerequisites` in B06 envelope/gate, B07 envelope/gate and V01, each with `5e242e11` / `cf13d778` / `f63d13a8`, archived contract and independent report.
- Removed pending `VERIFY-THEISS-B04` edges become accepted `VERIFY-THEISS-B04-REPAIR` metadata in B07 envelope/gate and V01, with all three backend commits, documentation commit, archived contract and repair report. This alias records present acceptance; it does not rewrite the original blocked validator record.
- Every unfinished original `VERIFY-THEISS-B05` dependency becomes `VERIFY-THEISS-B05-REPAIR`. The canonical verifier explicitly records that supersession and links the archived original verification contract.
- Accepted B05 slices 1/2/3 and annotation refresh become commit/evidence/contract metadata in the remaining repair envelope, slice 4 and final verifier as applicable. Slice 4 links directly to the [accepted presentation note](theiss-b05-accepted-presentation-contract.md) and the archived annotation record's `selected_interface` semantic anchor, preserving exact fields, enum/dimensions, nullable scopes and ISO invariants.
- Historical `verifies` subjects remain regression scope, not pending implementation dependencies. Their original contracts are reachable from context and acceptance metadata.

## Remaining acceptance

Slice 4 stays in progress/frozen for independent review. Parent-observed full frontend coverage passed all 435 tests in 43 files with explicit `--maxWorkers=2` in 246.73s; coverage was statements 72.11%, branches 65.37%, functions 65.47%, lines 72.65%. Two default 15-worker runs had scheduling timeouts (433/435 then 434/435); neither is called a full pass. Canonical full-test command retains all tests and thresholds with the explicit two-worker bound; global runner configuration is unchanged. Independent slice 4 acceptance and actual browser acceptance are still pending.

Canonical B05 verification retains original all-eleven/four-measure, date/slider/shared-year/threshold, generation/scope, zero/unavailable/OUTPUT_LIMIT, pairing/narrow layout, gray comparison/Av/arrows/summary/long-label/legend and real-browser evidence requirements. Accepted slice behavior remains a regression obligation. B06/B07 keep Auditor, Researcher, Planner and independent preimplementation Validator gates. B07 still requires installed/shared-volume runtime and measured all35 representative/full real UI import evidence. D01 separate documentation and V01 complete independent operational acceptance remain pending.

Post-cleanup status update: independent source acceptance for slice 4 is now recorded at c672b6f7. The same 17 active records remain unfinished because actual browser/overall B05 acceptance is still open; this adds no retrospective proof to the archived historical reviews.

The coordinator subsequently removed the ignored obsolete `.ai/tasks/__pycache__/_cqlt3_syntax_check.cpython-314.pyc` cache after verifying the resolved directory was exactly inside the intended task folder and was not a reparse point. Templates and the five active YAML files remain. Current main-plan and producer-evidence Markdown links were also retargeted to archived contracts after the moves.

## Files changed and checks

Updated active YAMLs: `THEISS-B05-REPAIR.yaml`, `THEISS-B06.yaml`, `THEISS-B07.yaml`, `THEISS-D01.yaml`, `THEISS-V01.yaml`. Moved four whole-file archives and created the extracted accepted archive named above. Updated only `Active task index` in [main plan](../codex/23-theiss-dashboard-implementation-execution.md). Added this note. Targeted README/index discovery found no additional active task index requiring changes. Existing `__pycache__` artifacts and templates were left intact.

Read-only local Python/PyYAML validation passed: 17 unique active IDs; no duplicate mapping keys in active or historical contracts; only unfinished active statuses; every pending dependency and blocker resolves to an active ID; full dependency/blocker graph is acyclic; all 98 active context/contract/evidence path occurrences exist; every accepted prerequisite has commit/contract/evidence provenance; original B05 obligation markers and direct selected-interface reference remain. Markdown local links in this note and the owned main-plan section were also checked. No runtime product tests were needed for this task-document reconciliation; frontend results above are parent-supplied evidence, not checks executed by this planner.
