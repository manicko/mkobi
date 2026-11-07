---
id: "017"
title: "Send one batch inventory"
type: implementation
executor: DeepSeek V4.1 Flash
status: blocked
priority: high
depends_on: ["016"]
blocked_by: ["016"]
source_reference: ../plans/23-theiss-dashboard-implementation-execution.md
source_section: "B06-A"
---

# 017 · Send one batch inventory

## Outcome

Implement one managed admission, sequential member transfer and authoritative finalize.

## Targets

Extend the controller and its targeted admission tests. Reuse 013 transitions and 014 intents.

## Change

Export `setFiles`, `removeDraftMember`, `reorderDraftMembers` and `start`. Write the unknown create sentinel first. Send one create, bind server slots by ordinal, persist known ID, and upload sequentially within the 110-second admission deadline. Send one finalize only after every member is authoritatively uploaded. A failed member stops the full admission. On dispatched uncertainty retain the marker and use 016; reload observes without same-name byte resume. A known ID persistence failure keeps only in-memory observation and stops writes.

## Acceptance checks

Test duplicate names, partial transfer, configured 422 retaining draft, lost create/PUT/finalize, exact send count, budget expiry and no finalize at byte 100.

Record exact changed paths, commands, and outcomes for Codex review. Follow the [queue contracts and gate register](../plans/26-theiss-dashboard-design-v2-execution.md#numbered-implementation-queue).

