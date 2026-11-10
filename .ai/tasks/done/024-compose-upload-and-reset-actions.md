---
id: "024"
title: "Compose upload and reset actions"
type: implementation
executor: DeepSeek V4.1 Flash
status: done
priority: high
depends_on: ["021","022","023"]
source_reference: ../plans/23-theiss-dashboard-implementation-execution.md
source_section: "B06-C"
---

# 024 · Compose upload and reset actions

## Outcome

Mount one controller and expose managed upload and explicit data-only reset through the V2 header.

## Targets

Add `ManagedDashboardActions.tsx` and `ClearDashboardDataDialog.tsx`, wire the DashboardView header seam and add focused interaction tests.

## Change

Mount one controller per current actor/dashboard outside the modal. Render EDIT/ADMIN mutation controls and VIEW observation only according to accepted ACL. Keep the action slot reachable for reupload-required and safe error states. Clear confirmation names the dashboard and states exactly which imported data is deleted and which configuration/access is retained. Only explicit confirm calls 019, then 022 handles the result. Preserve the PDF action and unmanaged uploader.

## Acceptance checks

Test EDIT/ADMIN/VIEW, no request on dismiss, one explicit DELETE, reset busy exclusion, safe incompatible recovery actions, lost clear read-only path, history after reload and late result suppression.

Record exact changed paths, commands, and outcomes for Codex review. Follow the [queue contracts and gate register](../plans/26-theiss-dashboard-design-v2-execution.md#numbered-implementation-queue).

## Correction note

Header corrected by the 083 implementor on 2026-11-10: the frontmatter printed
`status: blocked` with a `blocked_by` list even though this record already lives in
`.ai/tasks/done/` and the body below is the delivered outcome. Only the header was
changed (`status` -> `done`, stale `blocked_by` removed); the body was not rewritten.

