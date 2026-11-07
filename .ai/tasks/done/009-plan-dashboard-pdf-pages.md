---
id: "009"
title: "Plan dashboard pdf pages"
type: implementation
executor: DeepSeek V4.1 Flash
status: blocked
priority: normal
depends_on: ["004"]
blocked_by: ["004"]
source_reference: ../plans/26-theiss-dashboard-design-v2-execution.md
source_section: "DV2-4C"
---

# 009 · Plan dashboard pdf pages

## Outcome

Turn the trusted row order and measured figure/text boxes into a finite landscape page plan.

## Targets

Add `frontend/src/features/dashboards/model/managedDashboardPdfPlan.ts` and unit tests. Input is frozen layout plus explicit text/figure dimensions; output is ordered pages with positioned blocks.

## Change

Use A3 landscape, 24pt margins and 12pt gaps. Keep two charts together only when both fit at the shared readability floor. Split an oversized pair into consecutive pages in order. Preserve heading, context continuation, exact titles, status placeholders and all eleven positions. Reserve caption space before fitting aspect-preserving images. Return a typed refusal for oversize or missing geometry. Keep the planner pure and independent of the PDF library.

## Acceptance checks

Test all eight trusted rows, all eleven positions, fitting and split pairs, long context continuation, status placeholders, aspect ratio, post-fit 9pt chart label floor and exact page cap.

Record exact changed paths, commands, and outcomes for Codex review. Follow the [queue contracts and gate register](../plans/26-theiss-dashboard-design-v2-execution.md#numbered-implementation-queue).

