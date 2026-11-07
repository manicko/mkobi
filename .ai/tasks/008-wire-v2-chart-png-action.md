---
id: "008"
title: "Wire v2 chart png action"
type: implementation
executor: DeepSeek V4.1 Flash
status: blocked
priority: normal
depends_on: ["006","007"]
blocked_by: ["006","007"]
source_reference: ../plans/26-theiss-dashboard-design-v2-execution.md
source_section: "DV2-4B"
---

# 008 · Wire v2 chart png action

## Outcome

Give each drawable V2 chart a PNG action backed by the same exported command.

## Targets

Update `ManagedChartCard.tsx`, `ManagedChartRenderer.tsx`, the V2 host input and focused card/renderer tests.

## Change

Use the accepted scope and shared drawability state to enable the action. Disable the built-in Plotly PNG action on marked figures only. Wire `exportManagedChartPng` to the renderer and metadata writer through the common export reservation, show typed refusals and check ownership again immediately before download. Revoke the created Blob URL. Keep V1 and unmanaged modebar behavior and avoid an analytical request.

## Acceptance checks

Test action presence for known zero and absence for nondrawable results, one command invocation, unrelated result limit, stale refusal/no download, URL release and unchanged V1 modebar.

Record exact changed paths, commands, and outcomes for Codex review. Follow the [queue contracts and gate register](../plans/26-theiss-dashboard-design-v2-execution.md#numbered-implementation-queue).

