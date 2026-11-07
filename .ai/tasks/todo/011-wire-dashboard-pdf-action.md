---
id: "011"
title: "Wire dashboard pdf action"
type: implementation
executor: DeepSeek V4.1 Flash
status: blocked
priority: normal
depends_on: ["008","010"]
blocked_by: ["008","010"]
source_reference: ../plans/26-theiss-dashboard-design-v2-execution.md
source_section: "DV2-4C"
---

# 011 · Wire dashboard pdf action

## Outcome

Expose the full dashboard PDF through the existing V2 header seam.

## Targets

Update `ManagedV2DashboardView` and its host tests. Reuse the chart action's download adapter and shared reservation.

## Change

Enable only for accepted exact current result sets from 004; explain refusals for incomplete, mismatched or limited envelopes. Invoke `exportManagedDashboardPdf` with captured palette, labels and resolved year. Render truthful empty/unavailable chart positions. Check current authority before downloading, avoid duplicate presses, and do not start analytics requests. Preserve existing B06 header and chart actions.

## Acceptance checks

Test coherent all-11 export, refusal and no download on missing or limited data, stale async completion, PNG/PDF mutual exclusion, and reachable header on failures.

Record exact changed paths, commands, and outcomes for Codex review. Follow the [queue contracts and gate register](../plans/26-theiss-dashboard-design-v2-execution.md#numbered-implementation-queue).

