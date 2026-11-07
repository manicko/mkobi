---
id: "027"
title: "Measure bounded source capacity"
type: implementation
executor: DeepSeek V4.1 Flash
status: blocked
priority: high
depends_on: ["G-INSTALLED"]
blocked_by: ["G-INSTALLED"]
source_reference: ../plans/23-theiss-dashboard-implementation-execution.md
source_section: "B07-B"
---

# 027 · Measure bounded source capacity

## Outcome

Provide a read-only capacity probe with explicit stop conditions for the supplied export inventory.

## Targets

Add `tests/dashboard_packages/theiss_measure_sources.py` and focused synthetic tests. Reuse existing trusted preprocessing and the accepted bounded preparation path only.

## Change

Accept an explicit inventory and a manifest of positive member/total expanded bytes, time, disk and memory stop limits. Stream gzip bytes, stop at cap, and write only to an owned output directory. Measure compressed/expanded sizes, rows, per-grain cardinality, temporary high-water bytes, RSS, CPU and stage time. Run preparation with no publication and no network writes. Emit numeric metrics and partial/complete state without rows or credentials. Real inventory execution stays with Codex.

## Acceptance checks

Test truncated gzip, expansion cap, deadline, partial output, counts, cleanup and source file preservation with synthetic files. Codex owns actual all-35 evidence and capacity approval.

Record exact changed paths, commands, and outcomes for Codex review. Follow the [queue contracts and gate register](../plans/26-theiss-dashboard-design-v2-execution.md#numbered-implementation-queue).

