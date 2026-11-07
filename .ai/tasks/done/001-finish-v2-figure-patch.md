---
id: "001"
title: "Finish v2 figure patch"
type: implementation
executor: DeepSeek V4.1 Flash
status: pending
priority: high
depends_on: []
source_reference: ../plans/26-theiss-dashboard-design-v2-execution.md
source_section: "DV2-3D"
---

# 001 · Finish v2 figure patch

## Outcome

Finish the existing uncommitted figure patch so the next browser check has a buildable candidate.

## Targets

Edit the current figure module and focused chart tests. Preserve the existing 3D patch and palette values.

`frontend/src/features/dashboards/ui/charts/managedChartV2Figure.ts`, `frontend/src/features/dashboards/__tests__/ManagedDashboardView.test.tsx`, and existing touched 3D files only. Focused suites: `managedChartConversion.test.ts`, `ManagedChartRenderer.test.tsx`, `ManagedChartCard.test.tsx`, `ManagedDashboardView.test.tsx`.

## Change

Fix the known type errors: model bar `offsetgroup` in a narrow local trace type compatible with Plotly, use `text+markers` for the scatter mode, and narrow the mocked Plotly marker before reading `color`. Remove the resulting unsafe return without disabling lint. Keep sparse rows, explicit legend ranks, and native axes. Add a correction only for a reproducible regression within this slice.

## Acceptance checks

`npm --prefix frontend run lint`, `npm --prefix frontend run build`, and the four chart suites named below. Require all 146 baseline cases plus any regression, exact palette slots, zero data requests on palette changes, and unchanged V1 conversion.

Record exact changed paths, commands, and outcomes for Codex review. Follow the [queue contracts and gate register](../plans/26-theiss-dashboard-design-v2-execution.md#numbered-implementation-queue).

