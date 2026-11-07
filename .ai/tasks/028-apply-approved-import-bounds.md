---
id: "028"
title: "Apply approved import bounds"
type: implementation
executor: DeepSeek V4.1 Flash
status: blocked
priority: high
depends_on: ["027","G-SIZING"]
blocked_by: ["027","G-SIZING"]
source_reference: ../plans/23-theiss-dashboard-implementation-execution.md
source_section: "B07-B"
---

# 028 · Apply approved import bounds

## Outcome

Apply only the measured and approved capacity overrides to the B07 environment.

## Targets

Update the owned B07 Compose override path named in the approved sizing manifest and add a focused config check if existing validators miss the wiring.

## Change

Copy approved finite values to both API and worker for managed batch and matching infrastructure limits. Use explicit environment overrides. Keep global defaults, admission validation and lease/heartbeat safety. If the manifest approves no changes, verify existing settings and return a no-change result. Ask Codex for a new decision if any value or environment identity is missing.

## Acceptance checks

Verify exact API/worker resolved nonsecret settings and positive/coherent lease, row, storage and memory limits. Run the existing config and managed preparation refusal tests. No source import or deployment.

Record exact changed paths, commands, and outcomes for Codex review. Follow the [queue contracts and gate register](../plans/26-theiss-dashboard-design-v2-execution.md#numbered-implementation-queue).

