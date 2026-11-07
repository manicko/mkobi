---
id: "018"
title: "Handle overlap and cancel"
type: implementation
executor: DeepSeek V4.1 Flash
status: blocked
priority: high
depends_on: ["017"]
blocked_by: ["017"]
source_reference: ../plans/23-theiss-dashboard-implementation-execution.md
source_section: "B06-A"
---

# 018 · Handle overlap and cancel

## Outcome

Expose Load and Stop as single-send controller commands against current server state.

## Targets

Extend the controller and focused warning/stop tests.

## Change

Enable `loadObservedWarning` only for `AWAITING_CONFIRMATION` with current generation and warning revision. Persist the exact attempt and send once. `cancel` first aborts/awaits current transfer, reads fresh status, then sends at most one server-admissible Cancel. Keep the unknown state on a lost response until authoritative evidence; repeated warning must be a fresh tuple. Hide and navigation never cause Cancel.

## Acceptance checks

Test non-overlap never calls Load, repeated warning tuple fencing, completed winning over stale failure, Stop during transfer, definite refusal, and lost Load/Cancel without replay.

Record exact changed paths, commands, and outcomes for Codex review. Follow the [queue contracts and gate register](../plans/26-theiss-dashboard-design-v2-execution.md#numbered-implementation-queue).

