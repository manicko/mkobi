---
id: "004"
title: "Capture export snapshot"
type: implementation
executor: DeepSeek V4.1 Flash
status: blocked
priority: high
depends_on: ["G-PRESENTATION"]
blocked_by: ["G-PRESENTATION"]
source_reference: ../plans/26-theiss-dashboard-design-v2-execution.md
source_section: "DV2-4A"
---

# 004 · Capture export snapshot

## Outcome

Capture one coherent export state from the already accepted dashboard responses.

## Targets

Add `frontend/src/features/dashboards/model/managedDashboardExportSnapshot.ts` and focused unit tests. Read host accepted-state and generation helpers as existing inputs.

## Change

Export `captureManagedExportSnapshot(input, target)`. Validate current actor/session, dashboard, complete generation signature and matching scoped request identities. For PDF require exactly the declared nonduplicated chart sets and refuse any `OUTPUT_LIMIT`; preserve labelled empty/unavailable positions. For PNG require a drawable target and accepted structure-year evidence; an unrelated limit is allowed. Freeze independent copies of order, title/labels, metadata and palette. Use only committed controls and accepted coverage. Keep chart IDs in PNG metadata and exclude actor, revision, tokens and query keys from serialized metadata.

## Acceptance checks

Literal cases for mismatch, duplicate/missing chart, unrelated PNG limit, known zero, resolved and unresolved year, all-empty PDF, long labels and mutation of caller state after capture. Check the metadata fields in the shared export contract.

Record exact changed paths, commands, and outcomes for Codex review. Follow the [queue contracts and gate register](../plans/26-theiss-dashboard-design-v2-execution.md#numbered-implementation-queue).

