---
id: "006"
title: "Encode png snapshot metadata"
type: implementation
executor: DeepSeek V4.1 Flash
status: blocked
priority: normal
depends_on: ["G-PRESENTATION"]
blocked_by: ["G-PRESENTATION"]
source_reference: ../plans/26-theiss-dashboard-design-v2-execution.md
source_section: "DV2-4B"
---

# 006 · Encode png snapshot metadata

## Outcome

Insert the exact export metadata in a valid PNG and derive portable artifact names.

## Targets

Add `frontend/src/features/dashboards/model/managedPngMetadata.ts`, a pure filename helper in the same export model area, and unit tests.

## Change

Validate PNG signature, bounded chunk length/framing, input CRCs, one terminal `IEND` and no existing duplicate application keyword. Insert one uncompressed iTXt chunk before `IEND` with keyword `mkobi.export.snapshot.v1`, UTF-8 JSON, empty language/translation and correct CRC. Preserve original bytes and check the size before allocation. For both formats generate an ASCII lowercase `mkobi-` stem of at most 120 characters with a chart-code/dashboard fallback and exact extension.

## Acceptance checks

Decode bytes with an independent fixture reader. Verify Cyrillic metadata round trip, bad CRC/length, duplicate, trailing bytes, exact limits, unchanged image bytes, control/path characters and filename fallback.

Record exact changed paths, commands, and outcomes for Codex review. Follow the [queue contracts and gate register](../plans/26-theiss-dashboard-design-v2-execution.md#numbered-implementation-queue).

