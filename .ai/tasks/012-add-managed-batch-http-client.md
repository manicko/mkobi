---
id: "012"
title: "Add managed batch http client"
type: implementation
executor: DeepSeek V4.1 Flash
status: blocked
priority: high
depends_on: ["G-BATCH"]
blocked_by: ["G-BATCH"]
source_reference: ../plans/23-theiss-dashboard-implementation-execution.md
source_section: "B06-A"
---

# 012 · Add managed batch http client

## Outcome

Expose the producer's public batch and data-clear operations as typed callables.

## Targets

Add `frontend/src/shared/types/ingestionBatch.types.ts`, `frontend/src/features/upload/api/ingestionBatchApi.ts`, and targeted API/enum tests.

## Change

Mirror public contracts in `src/mkobi/models/ingestion_batch.py`. Add parity for IngestionBatchStatus, IngestionMemberStatus, IngestionCleanupStatus and FileExtensionEnum; delivery status stays server-only. Export create, uploadMember, finalize, getStatus, load, cancel and clearData for the exact existing dashboard-scoped routes. Use shared Axios with explicit session revision, AbortSignal, timeout, skipAuthRefresh and skipErrorToast. Send FormData field `file` with browser-generated boundary. No retry or queue/replay for mutations.

## Acceptance checks

Test exact paths, request body, status codes, multipart progress, nullable fields and a real-interceptor 401 with one dispatch and no refresh. Run enum parity and API tests.

Record exact changed paths, commands, and outcomes for Codex review. Follow the [queue contracts and gate register](../plans/26-theiss-dashboard-design-v2-execution.md#numbered-implementation-queue).

