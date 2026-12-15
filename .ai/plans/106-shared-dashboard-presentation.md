# Shared dashboard presentation and upload feedback

Milestone `DAI-02`. Intake is the [December 15 dashboard findings](../problems/05_dashboard_chart_presentation_problems.md). Baseline source inspection was at `e01ea3a6`; this REPLAN was authored against revision `1c3e7b74252e357a63b456e85cbe797550e02f81`. Follow the [development process](../../docs/00-overview/development-process.md#plan-authoring).

## Scope and evidence

- **Charts.** Research 462 (`.ai/tmp/462/report.md`) returned `go-with-changes` at `1c3e7b74252e357a63b456e85cbe797550e02f81`. The managed V1 and V2 chart paths are the renderer entry points; the legacy unmanaged `ChartRenderer.tsx`/`chartConversion.ts` path is out of scope for `OBJ-023` dashboard templates and stays regression baseline only. Numeric display follows one shared unit-aware policy across axes, labels and hover: grouped whole amounts and whole percentages, `U+202F` NARROW NO-BREAK SPACE digit-grouping separator, ratio converted to percentage points before whole rounding, raw precision as the default (no database-side rounding), raw chart coordinates and aggregates, and dates/identifiers in their own formats. The weekly previous-year comparison uses a solid marker-free line (`mode: 'lines'`, `connectgaps: false`) on both V1 and V2 paths with shared token `COMPARISON_LINE_COLOR = '#000000'`, preserving weeks, gaps, legend and formatted hover.
- **Coverage and cutoff.** Query-level `CoverageMetadata`, `ChartResult.scope`, rows and `weekly_periods` cannot supply the filtered chart cutoff. `DCP-05` requires the minimal chart-specific observed-range projection on `ChartResult` (explicit coverage state plus `observed_start`/`observed_end` computed per chart graph and full applied `RowScope`) riding the accepted chart read, with regenerated OpenAPI/TypeScript contracts and unconditional `docs/02-dashboards/dashboards-managed-query-api.md` update. Task 465 is widened for that backend, contract and frontend scope. The cutoff label is `2026 (по 30.11)` in the visible year label or short on-chart caption; complete years show plain `YYYY`.
- **Upload feedback.** Research 468 (`.ai/tmp/468/report.md`) returned `go-with-changes` at `1c3e7b74252e357a63b456e85cbe797550e02f81`. The confirmed reported element is the persisted publication success line in `ManagedDashboardActions` (`managed-data-action-transcript`, `UPLOAD_PUBLISHED_MESSAGE`, `published` outcome). Remove that line and any replacement badge entirely. New publication still refreshes chart data once per revision behind the existing stale guards; failed upload feedback is unchanged; failed post-publication re-read becomes a distinct non-success outcome with exact text `The dashboard could not be re-read yet; refresh the page to load it.` (persisted, dismissible, no auto-hide, no announcement). Legacy stored `published` records render nothing; reset outcomes are unchanged. Append-only successor ruling `THF-14` goes in `docs/00-overview/decision-register.md` without rewriting `THF-06`, and `docs/07-frontend/upload-ui.md` is updated.
- Apply `DIA-1` through `DIA-4`: no draft-driven chart reads or renders, accepted responses only, uncomputed coverage never treated as zero, no extra chart request and no client-clock cutoff inference. Keep raw precision as the default.

## Dispatch and split rationale

| Unit | Owner | Order and rationale |
| --- | --- | --- |
| Chart batch 461 | Tech lead | One shared chart policy across renderer versions, with common discovery and integrated acceptance. |
| 462 | Researcher | Inventory chart entry points, semantic units and coverage evidence. Its `go-with-changes` closure carries an appended attributed amendment with field `files`; task 463 carries the matching `files` amendment. |
| 463 → 464 → 465 | Frontend implementor | Distinct numeric, weekly style and cutoff criteria. Serialize edits to shared figure paths and frontend architecture document. Task 465 is widened to the backend `ChartResult` projection, generated contracts, backend tests and unconditional query API documentation because `DCP-05` cannot be satisfied from query-level metadata. A separate backend-owned task was refused: projection and label share one `DCP-05` acceptance oracle, the optional additive field is rollback-safe, and splitting adds a dependency edge without independent acceptance value. |
| 466 | Independent validator | Verify the policy and chart-level contract, draft-edit stability, applied-scope cutoff change after Apply, Theiss plus an alternate fixture/renderer, and write the durable report under `.ai/tasks/validation/` mapped to parent 461 AC1 and `OBJ-023/C1` through `C3`. |
| Upload batch 467 | Tech lead | The chip outcome is independently acceptable and proceeds alongside chart work. |
| 468 | Researcher | Confirm the element. Its `go-with-changes` closure carries an appended attributed amendment with field `files`; task 469 carries the matching `files` amendment and the widened seams. |
| 469 → 470 | Frontend implementor, validator | Remove the confirmed success line and re-home failed-refresh guidance; append `THF-14` and update upload-ui guidance. Task 470 verifies new, restored/legacy and failure outcomes and writes the durable report under `.ai/tasks/validation/` mapped to parent 467 AC1 and `OBJ-024/C1`. |

Close 462 and 468 with their closure amendments, review the amended requirements of 463 and 469 independently before releasing them, then follow the dependency chain. Independent validation accepts each batch and records milestone evidence after both batches finish.

## Finding dispositions and documentation

| Findings | Disposition and owner | Documentation obligation |
| --- | --- | --- |
| `DCP-01`, `DCP-02`, `DCP-03` | Amend task 463, frontend implementor | Document shared numeric display in `docs/07-frontend/architecture.md`. |
| `DCP-04` | Amend task 464, frontend implementor | Document the weekly comparison default in the same architecture section. |
| `DCP-05` | Amend task 465, frontend implementor with backend projection and regenerated contracts | Document cutoff source and label placement in `docs/07-frontend/architecture.md`, and unconditionally update the response contract in `docs/02-dashboards/dashboards-managed-query-api.md`. |
| `DCP-06` | Amend task 469, frontend implementor | Update `docs/07-frontend/upload-ui.md` and append the `THF-14` successor row in `docs/00-overview/decision-register.md` without rewriting `THF-06`. |

### Objective documentation obligations

- **`OBJ-023`.** `docs/07-frontend/architecture.md` (shared chart presentation standard through 463–465) and `docs/02-dashboards/dashboards-managed-query-api.md` (chart-level observed-range projection on `ChartResult` through 465). Parent 461 `documentation_impact` names only the architecture document; this plan records the query API obligation at objective level without editing the parent.
- **`OBJ-024`.** `docs/07-frontend/upload-ui.md` (no publication success line, distinct failed-refresh warning, unchanged failed upload and reset outcomes) and `docs/00-overview/decision-register.md` (append-only `THF-14` row; never rewrite or delete `THF-06`). Parent 467 `documentation_impact` names only `upload-ui.md`; this plan records the decision-register obligation at objective level without editing the parent.

### Research closure amendments

| Research | Closure amendment field | Dependent matching amendment |
| --- | --- | --- |
| 462 | `files`: trace covered legacy/palette/types/service/repo/state paths beyond the authored list at the pinned revision; legacy remains out of scope | 463 carries an attributed `files` amendment confirming the authored managed files are sufficient. |
| 468 | `files`: trace covered additional state/component/test/doc seams beyond the authored list at the pinned revision | 469 carries an attributed `files` amendment widening its seams and test file. |

## Record corrections

- **`F1-REVISION-PIN` (record-only, 2026-12-16).** The Charts bullet above recorded research 462's `go-with-changes` verdict at the 38-character string `1c3e74252e357a63b456e85cbe797550e02f81`, which is not a valid object name; the commit it cites is `1c3e7b74252e357a63b456e85cbe797550e02f81` (`chore(461, 467, DAI-02): start the chart and upload-chip batches at dispatch`). The bullet now carries the resolving commit and the superseded string is retained in this correction. The same correction is recorded in the `462` and `468` done research records (`closure.revision`, the baseline evidence line, and for 462 the `SCOPE-LEGACY-462` detail) together with an attributed `record_correction` block. Validator source: F-1 in `.ai/tasks/validation/467-post-upload-chip-removal.md`, carried from `.ai/tmp/review-amended-requirements-463-469.md` F-1. Companion repair outside this plan: `.ai/research/462-chart-format-and-coverage-seams.md` and its scratch copy `.ai/tmp/462/report.md` carry the same typo and are corrected by the Implementor. This is a citation correction only: no criterion, scope, disposition, verdict, requirement, status or accepted behavior revision (`32332161cb1baa304e1e84558a64397538ce7353`) changes.

## Acceptance

- Prove `OBJ-023/C1` through `C3` with figure and renderer checks across managed V1 and V2 paths, Theiss rendered evidence and an alternate fixture/renderer, backend and contract proof for the chart-level observed-range projection, the applied-scope cutoff change after Apply, and draft-edit stability. Record the independent durable report under `.ai/tasks/validation/` mapped by stable position to parent 461 AC1 and `OBJ-023/C1` through `C3` at the tested revision.
- Prove `OBJ-024/C1` with new, restored/legacy and failure outcome tests, a disposable upload/navigation check, refreshed chart data, reachable failed upload and failed refresh recovery, the exact persisted failed-refresh warning behavior, and verification of the `THF-14` row and updated upload-ui guidance. Record the independent durable report under `.ai/tasks/validation/` mapped by stable position to parent 467 AC1 and `OBJ-024/C1` at the tested revision.
- Record both results in independent validation reports pinned to their tested revisions. Commit this planning change before dispatch.
