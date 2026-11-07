---
id: "005"
title: "Orchestrate export commands"
type: implementation
executor: DeepSeek V4.1 Flash
status: blocked
priority: high
depends_on: ["004"]
blocked_by: ["004"]
source_reference: ../plans/26-theiss-dashboard-design-v2-execution.md
source_section: "DV2-4A / DV2-4B"
---

# 005 · Orchestrate export commands

## Outcome

Expose callable export commands and a single shared browser-work reservation.

## Targets

Add `frontend/src/features/dashboards/model/managedDashboardExport.ts` and its unit tests. Inject render, encode, authority and clock inputs.

## Change

Export `exportManagedChartPng` and `exportManagedDashboardPdf` using 004 and the common artifact/refusal contract. Acquire one slot before scheduling work. Recheck authority, generation, request identities, deadlines and signal before and after every adapter await and before returning bytes. Hold the slot until underlying work and cleanup settle even after timeout or authority loss. Consume the same captured palette for every figure. Track image/page/byte budgets and discard all partial output. Issue no query or download from this module.

## Acceptance checks

Headless tests for busy, deferred failure/abort, session replacement, generation change, frozen palette, limit refusal, slot release after cleanup and no partial bytes. Invoke the same commands in future UI tasks.

Record exact changed paths, commands, and outcomes for Codex review. Follow the [queue contracts and gate register](../plans/26-theiss-dashboard-design-v2-execution.md#numbered-implementation-queue).

