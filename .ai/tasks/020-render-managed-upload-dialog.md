---
id: "020"
title: "Render managed upload dialog"
type: implementation
executor: DeepSeek V4.1 Flash
status: blocked
priority: normal
depends_on: ["018"]
blocked_by: ["018"]
source_reference: ../plans/23-theiss-dashboard-implementation-execution.md
source_section: "B06-B"
---

# 020 · Render managed upload dialog

## Outcome

Present a fixed multi-file inventory through the existing callable controller.

## Targets

Add `frontend/src/features/upload/ui/ManagedBatchUploadModal.tsx` and `BatchFileDropzone.tsx`, feature exports and interaction tests.

## Change

Render draft order, remove/reorder, Start, hide/reopen, and the controller's Load/Cancel actions. Disable draft changes after admission, guard double submit, and show warning only from observed `AWAITING_CONFIRMATION`. Use accessible labels and existing MUI dialog patterns. The controller stays outside the modal and owns every request. Legacy UploadModal remains a separate consumer of its existing API.

## Acceptance checks

Test keyboard order, two duplicate-name rows, actual mocked public controller calls, hide/reopen without Cancel, disabled pending actions and exact observed warning selection.

Record exact changed paths, commands, and outcomes for Codex review. Follow the [queue contracts and gate register](../plans/26-theiss-dashboard-design-v2-execution.md#numbered-implementation-queue).

