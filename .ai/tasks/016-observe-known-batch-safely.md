---
id: "016"
title: "Observe known batch safely"
type: implementation
executor: DeepSeek V4.1 Flash
status: blocked
priority: high
depends_on: ["015"]
blocked_by: ["015"]
source_reference: ../plans/23-theiss-dashboard-implementation-execution.md
source_section: "B06-A"
---

# 016 · Observe known batch safely

## Outcome

Add bounded status polling and read-only reconciliation to the controller.

## Targets

Extend the controller from 015 and its focused tests. Use the shared batch timing contract in Plan 26.

## Change

Implement `observeKnownBatch`, `refreshStatus` and `setVisible`. Force network status with staleTime 0/retry false. Use one foreground poll after settled read and finite backoff. Pause on 401/403/404, lower generation, invalid response or exhausted budgets. Never replay uncertain writes. Known IDs reconcile through at most three status GETs in 45 seconds. No-ID create stays explicitly unknown; acknowledgment makes no request. Restored terminal is history, and nullable delivery does not prove broker recovery.

## Acceptance checks

Test visibility/focus coalescing, finite polls and retry bounds, transport failure vs FAILED, resumed history, same-generation stale result, lost response and no replay.

Record exact changed paths, commands, and outcomes for Codex review. Follow the [queue contracts and gate register](../plans/26-theiss-dashboard-design-v2-execution.md#numbered-implementation-queue).

