---
id: "013"
title: "Model batch draft and status"
type: implementation
executor: DeepSeek V4.1 Flash
status: blocked
priority: normal
depends_on: ["012"]
blocked_by: ["012"]
source_reference: ../plans/23-theiss-dashboard-implementation-execution.md
source_section: "B06-A"
---

# 013 · Model batch draft and status

## Outcome

Supply pure draft, inventory and progress transitions for the shared controller.

## Targets

Add `frontend/src/features/upload/model/managedBatchState.ts` and unit tests.

## Change

Use stable local member IDs, basename length 1–255, matching csv/csv.gz suffix and count 1–64. Duplicate names remain separate ordinal entries. Freeze admitted inventory, validate contiguous server ordinals and exact unique IDs before mapping. Use authoritative member statuses/counts, distinguish transferred bytes from server progress, and refuse contradictory completed members/result. Treat cleanup and nullable delivery uncertainty separately. A higher generation may legitimately lower progress. Keep public action enablement in the projection.

## Acceptance checks

Test exact duplicate-name mapping, invalid count/name, absent and mismatched inventory, byte 100 without completion, FAILED member count, zero eligible and terminal cleanup failure.

Record exact changed paths, commands, and outcomes for Codex review. Follow the [queue contracts and gate register](../plans/26-theiss-dashboard-design-v2-execution.md#numbered-implementation-queue).

