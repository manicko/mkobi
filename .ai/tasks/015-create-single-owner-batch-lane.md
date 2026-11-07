---
id: "015"
title: "Create single owner batch lane"
type: implementation
executor: DeepSeek V4.1 Flash
status: blocked
priority: high
depends_on: ["012","013","014"]
blocked_by: ["012","013","014"]
source_reference: ../plans/23-theiss-dashboard-implementation-execution.md
source_section: "B06-A"
---

# 015 · Create single owner batch lane

## Outcome

Add a callable controller core and a thin React subscriber for one dashboard owner.

## Targets

Add `frontend/src/features/upload/model/useManagedBatchController.ts`, focused controller tests, and the upload feature public export. This file will be extended in 016–019.

## Change

Expose `createManagedBatchController` with readonly snapshot/subscription, injected API, QueryClient, clock and persistence. Scope by actor, dashboard and A0 revision. Use exact status key `['ingestionBatch', actorId, dashboardId, batchId, sessionRevision]`. One read/write lane owns abort, operation ID and lane epoch; writes claim synchronously, stop timers, abort and await previous read plus exact cache cancellation before dispatch. Check authority before every write or publish and dispose synchronously on revocation. Unmount/dispose sends no Cancel. Hook subscribes with `useSyncExternalStore` and adds no polling.

## Acceptance checks

Prove one owner, stale read rejected after newer operation, same-actor relogin isolation, abort/cancel-before-dispatch and dispose sending no API writes.

Record exact changed paths, commands, and outcomes for Codex review. Follow the [queue contracts and gate register](../plans/26-theiss-dashboard-design-v2-execution.md#numbered-implementation-queue).

