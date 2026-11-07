---
id: "014"
title: "Persist batch write intent"
type: implementation
executor: DeepSeek V4.1 Flash
status: blocked
priority: normal
depends_on: ["012"]
blocked_by: ["012"]
source_reference: ../plans/23-theiss-dashboard-implementation-execution.md
source_section: "B06-A"
---

# 014 · Persist batch write intent

## Outcome

Persist only the minimal identity needed to avoid replay after an uncertain write.

## Targets

Add `frontend/src/features/upload/model/managedBatchPersistence.ts` and unit tests with injected session storage.

## Change

Use `AUTHENTICATED_SESSION_STORAGE_PREFIX` with actor/dashboard-scoped keys. Store version 1 known batch and pending write discriminator with only member ID or the observed Load tuple when needed. Keep separate unknown create and clear sentinels. A write requires synchronous save and readback equality before HTTP. Reject malformed or wrong-scope records and leave them observation-only. Preserve conservative markers after removal failure. Exclude files, names, bytes, tokens, results, hashes and inferred server epoch.

## Acceptance checks

Test throws, readback mismatch, separate sentinels, old/wrong actor record, failed removal and exact retained fields. No HTTP in the tests or module.

Record exact changed paths, commands, and outcomes for Codex review. Follow the [queue contracts and gate register](../plans/26-theiss-dashboard-design-v2-execution.md#numbered-implementation-queue).

