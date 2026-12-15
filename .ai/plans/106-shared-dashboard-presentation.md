# Shared dashboard presentation and upload feedback

Milestone `DAI-02`. Intake is the [December 15 dashboard findings](../problems/05_dashboard_chart_presentation_problems.md). Baseline source inspection was at `e01ea3a6`. Follow the [development process](../../docs/00-overview/development-process.md#plan-authoring).

## Scope and evidence

- **Charts.** `managedChartPlotValues.ts` already rounds whole numbers and converts fractions for managed labels. The comparison traces in `managedChartConversion.ts` and `managedChartV2Figure.ts` use a dotted grey stroke and markers. Inspect the legacy renderer alongside the managed figure paths. The managed response exposes query-level `CoverageMetadata.observed_end`. Confirm its grain before using it as a chart cutoff.
- **Upload feedback.** `ManagedDashboardActions` renders a persisted publication success line. Task 368 implemented the current `THF-06` behavior. Screenshot bytes were unavailable during planning. Confirm which component owns the reported chip before changing its contract.
- Apply `DIA-1` through `DIA-4`. Use accepted chart responses, preserve stable chart inputs during draft edits and reuse existing reads. Keep storage precision by default. The optional database rounding applies after final aggregation and requires evidence for the three-unit bound and ratio correctness.

## Dispatch and split rationale

| Unit | Owner | Order and rationale |
| --- | --- | --- |
| Chart batch 461 | Tech lead | One shared chart policy across renderer versions, with common discovery and integrated acceptance. |
| 462 | Researcher | Inventory chart entry points, semantic units and coverage evidence. Return a disposition for each finding. |
| 463 → 464 → 465 | Frontend implementor | Distinct numeric, weekly style and cutoff criteria. Serialize edits to the shared figure paths and frontend architecture document. |
| 466 | Independent validator | Verify the policy across current renderers and write integrated chart evidence. |
| Upload batch 467 | Tech lead | The chip outcome is independently acceptable and can proceed alongside chart work. |
| 468 → 469 → 470 | Researcher, implementor, validator | Confirm the element, remove it, then verify successful publication, reload and failure recovery. |

Dispatch 462 and 468 first. Use the task dependencies to release each implementation. Independent validation accepts each batch and records milestone evidence after both batches finish.

## Finding dispositions and documentation

| Findings | Disposition and owner | Documentation obligation |
| --- | --- | --- |
| `DCP-01`, `DCP-02`, `DCP-03` | New task 463, frontend implementor | Document shared numeric display in `docs/07-frontend/architecture.md`. |
| `DCP-04` | New task 464, frontend implementor | Document the weekly comparison default in the same architecture section. |
| `DCP-05` | New task 465, frontend implementor | Document cutoff source and label placement. Update the query API documentation if the coverage response changes. |
| `DCP-06` | New task 469, frontend implementor | Update `docs/07-frontend/upload-ui.md` and record the successor to `THF-06` if it governs the confirmed chip. |

## Acceptance

- Prove `OBJ-023/C1` through `C3` with figure and renderer checks, Theiss rendered evidence and an alternate fixture. Check the applied-scope change and draft isolation.
- Prove `OBJ-024/C1` with new and restored outcome tests and a disposable upload/navigation check. Verify refreshed chart data and reachable failure recovery.
- Record both results in independent validation reports pinned to their tested revisions. Commit this planning change before dispatch.
