---
id: "007"
title: "Render offscreen chart png"
type: implementation
executor: DeepSeek V4.1 Flash
status: blocked
priority: high
depends_on: ["005"]
blocked_by: ["005"]
source_reference: ../plans/26-theiss-dashboard-design-v2-execution.md
source_section: "DV2-4B"
---

# 007 · Render offscreen chart png

## Outcome

Render captured figures as bounded two-density PNG images without using the visible chart.

## Targets

Add `frontend/src/features/dashboards/ui/charts/managedChartExportRenderer.ts` and injected Plotly adapter tests. Reuse `convertManagedChartPresentation` and the existing Plotly runtime.

## Change

Build fresh figure data/layout from 004. Pass explicit logical dimensions, white background and scale 2 to the existing Plotly `toImage` figure-object API. Check dimensions and cumulative budget before allocating; decode only valid PNG data and enforce output bytes. Keep captured native G11 axes, coverage and labels. Dispose only owned resources and leave detached Plotly internals to Plotly. Expose the same callable adapter to PNG and PDF.

## Acceptance checks

Mock only Plotly at the adapter boundary. Check exact figure options, no visible DOM dependence, malformed output, refusal before render on oversize, rejection cleanup, and no PDF import. Real dev/prod interop is a later gate.

Record exact changed paths, commands, and outcomes for Codex review. Follow the [queue contracts and gate register](../plans/26-theiss-dashboard-design-v2-execution.md#numbered-implementation-queue).

