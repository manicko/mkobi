---
id: "019"
title: "Implement confirmed clear command"
type: implementation
executor: DeepSeek V4.1 Flash
status: blocked
priority: high
depends_on: ["018"]
blocked_by: ["018"]
source_reference: ../plans/23-theiss-dashboard-implementation-execution.md
source_section: "B06-A / B06-C"
---

# 019 · Implement confirmed clear command

## Outcome

Add the controller command that sends a confirmed data-only reset once.

## Targets

Extend the controller with `confirmClear` and focused clear command tests. Inject callbacks for accepted and uncertain results; the dashboard barrier comes in 022.

## Change

Capture actor/dashboard/revision at confirmation. Reject busy, stale or unauthorized scope before dispatch. Save the separate clear sentinel, send one DELETE `/data`, validate matching dashboard and returned EMPTY generation, then notify the host. Transport ambiguity triggers read-only metadata reconciliation and never proves causal execution. An accepted delete remains accepted if a later metadata read fails. Clear may not overlap another local write or active host barrier.

## Acceptance checks

Test stale/double confirmation, marker failure, exact DELETE and result validation, lost response without retry, 4xx refusal, and accepted result followed by refresh failure.

Record exact changed paths, commands, and outcomes for Codex review. Follow the [queue contracts and gate register](../plans/26-theiss-dashboard-design-v2-execution.md#numbered-implementation-queue).

