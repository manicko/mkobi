---
id: "025"
title: "Package accepted v2 resource"
type: implementation
executor: DeepSeek V4.1 Flash
status: blocked
priority: high
depends_on: ["G-CANDIDATE"]
blocked_by: ["G-CANDIDATE"]
source_reference: ../plans/26-theiss-dashboard-design-v2-execution.md
source_section: "DV2-5"
---

# 025 · Package accepted v2 resource

## Outcome

Assemble the accepted V2 resource on the authorized release candidate.

## Targets

Replace only the manifest, charts, filters and layout files under `src/mkobi/dashboard_packages/theiss/` from the accepted marked fixture; add scoped resource compatibility tests.

## Change

Retain resource key, processing and metrics bytes, processor version and chart storage order/IDs/dimensions/measures. Use the accepted explicit V2 capability, title/heading/control and display layout. Freeze V1 resource evidence for rollback using the prior trusted Git revision. Run existing preview/apply against isolated targets only. A real deployment or activation is a Codex gate.

## Acceptance checks

Prove changed definition fingerprint, literal retained V1 data hash, stable dashboard/chart IDs, no-op repeated apply, stale-generation refusal, readable old binding and old queued snapshot. Reject promotion on a data-contract change.

Record exact changed paths, commands, and outcomes for Codex review. Follow the [queue contracts and gate register](../plans/26-theiss-dashboard-design-v2-execution.md#numbered-implementation-queue).

