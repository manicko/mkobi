---
id: theiss-dashboard-design-v2-spec
domain: specification
tags: [theiss, managed-dashboard, design-v2, agent-first]
related:
  - 01_theiss_real_data_dashboard_spec.md
  - ../plans/design/MKOBI_REQUIREMENTS_V2.md
  - ../plans/codex/26-theiss-dashboard-design-v2-execution.md
---

# Theiss dashboard design v2 specification

## Purpose

Record the product decisions made on 2026-11-05 and reconcile them with the [design packet](../plans/design/MKOBI_REQUIREMENTS_V2.md) and [original Theiss specification](01_theiss_real_data_dashboard_spec.md). This record takes precedence where it resolves the supplied packet. The packet retains authority for the confirmed layout, chart types and styling. The [execution plan](../plans/codex/26-theiss-dashboard-design-v2-execution.md) owns sequencing, source targets and tests.

## Confirmed product decisions

| Topic | Confirmed behavior |
| --- | --- |
| Entity mode | Brand and advertiser are independent identities. Changing mode changes the group dimension and entity options for all eleven charts. |
| Market population | Entity selection controls display grouping. Category, dates, audience and other market filters define eligible facts. Explicitly selected entities retain their names. Unselected eligible entities contribute to Others for charts that render a pool. Market totals and share denominators include the remainder. |
| Visibility | No fixed business cap on visible competitors. An empty entity selection displays every eligible real entity ranked by volume. Apply the specified deterministic ID tie break and chart scope. Existing work and result guards report a limit explicitly when necessary. |
| Scatter | Use the selected structure year intersected with the global period. Count an observed eligible airing week even if its selected rating is zero. Compute the centres over all eligible real entities. Exclude the synthetic pool as an entity or a point. Explicit entity selection controls which named points are visible. |
| Source classification | Preserve source `N/A` as an explicit Unknown prime-time segment when present. Preserve supplied source categories and known zero values. |
| Export | Provide a PNG for each chart and one PDF for the full dashboard. Preserve the active palette, full filter context and a coherent result generation. |

## Analytics and presentation

- Retain eleven distinct chart families. The row arrangement is `[1,2]`, `[3]`, `[4]`, `[5,6]`, `[7,8]`, `[9]`, `[10]`, `[11]`. This resolves the abbreviated reference to two pairs using the exact row arrangement and the visual references.
- G01, G02 and G04 share named entity rank across the global interval. Others is at the top when present. Keep the G04 prior-year ISO-week total and truthful missing-prior states.
- G03 uses the latest observed calendar cutoff in the filtered market and compares the selected interval's years from each January 1 to that month and day. Clamp February 29 in non-leap years. Preserve observed-only coverage and omit unavailable years without manufacturing zero. Rank by the latest comparable YTD volume.
- G05–G11 share a structure year constrained by the global period, with one shared volume order. Preserve duration's absolute bar lengths, percentage labels and supplied Av seconds. Rank G10 channel layers by absolute rating in the same selected-year scope.
- G11 counts distinct ISO year/week identities for each real entity within the calendar-year date slice. For each entity, return total rating, observed weeks and rating divided by weeks. The horizontal axis passes through total rating divided by summed entity-weeks. The vertical axis passes through the arithmetic mean of entity weeks. The server supplies both centres and the renderer places the real axes. With A at 500 ratings over 5 weeks and B at 800 over 10, the centres are 7.5 weeks and 1300/15 rating units.
- Keep five approved palettes with D as default and stable semantic colour assignment. The open catalogue exceeds ten named colour slots. Deterministic reuse, labels and distinguishing markers keep identities legible. Palette selection changes only presentation and export.

## Grouping placement

The recommended implementation is the existing query-time fold. Upload and publication retain real entities. The managed query constructs Others for the active request after applying the market filters. Ranking, totals, shares and scatter centres use the authorized snapshot and its full eligible facts. The server distinguishes a genuine source label `OTHERS` from the synthetic group.

An upload with pre-pooled entities would fix the reporting membership for every future view. Two real entities that aired in one week contribute two entity-weeks to the scatter centre. Their combined row represents one observed week and omits the identities needed for independent selection. Pooling in the upload worker has the same loss if it replaces the real facts. Keeping both the real facts and permanent pools adds policy, storage and refresh work. The existing retained grain supports dynamic grouping with no additional ingestion policy.

## Constraints and readiness

- Use one server calculation path for UI and programmatic calls. Headless verification covers calculations, filters, ranking, pagination, search and export commands. Browser verification covers interaction, layout, axes and labels.
- Preserve the existing access, snapshot, generation and result guards. Keep the V1 saved package and batch snapshots readable while activating the revised definition. Prove retained-data compatibility and preserve valid published data, graph identities and dashboard access on compatible activation.
- The supplied prototype values are illustrative. Literal server calculation fixtures and actual public API results establish numeric acceptance. Verify the live app at 1920×1080 and 1366×768 and preserve narrow usability.
- The backend and frontend reviews established source feasibility; those records were deleted when the design decisions were accepted. Their surviving evidence is the `DV2-0` row in the [accepted milestone archive](../../docs/roadmap/archive/2026.md), which records the last revision of the accepting record at `11f0fe39`. Contract, rollout and slice ownership require independent implementation preflight. New storage, raw event retention and a new batch protocol are outside this design change.
