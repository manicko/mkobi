---
id: "021"
title: "Render batch progress and recovery"
type: implementation
executor: DeepSeek V4.1 Flash
status: blocked
priority: normal
depends_on: ["020"]
blocked_by: ["020"]
source_reference: ../plans/23-theiss-dashboard-implementation-execution.md
source_section: "B06-B"
---

# 021 · Render batch progress and recovery

## Outcome

Display truthful transfer, worker and publication states and actionable recovery.

## Targets

Add `BatchProgress.tsx` under upload UI, wire it into the managed modal and add focused tests.

## Change

Render server phase/member state, local transfer only, source/eligible/excluded/aggregate counts from the committed result, cleanup warnings separately, and distinguish FAILED, lost status, unknown outcome, auth pause and terminal history. Offer the controller's refresh/acknowledge/observe/cancel actions according to its state. Use no derived percentages or locally calculated persistence totals.

## Acceptance checks

Test byte 100 with PREPARING still incomplete, authoritative completed result, zero eligible, repeated warning, unknown create acknowledgment without a write, and completed cleanup failure.

Record exact changed paths, commands, and outcomes for Codex review. Follow the [queue contracts and gate register](../plans/26-theiss-dashboard-design-v2-execution.md#numbered-implementation-queue).

