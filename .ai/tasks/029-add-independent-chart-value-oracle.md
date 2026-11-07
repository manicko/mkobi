---
id: "029"
title: "Add independent chart value oracle"
type: implementation
executor: DeepSeek V4.1 Flash
status: blocked
priority: normal
depends_on: ["G-B07"]
blocked_by: ["G-B07"]
source_reference: ../plans/23-theiss-dashboard-implementation-execution.md
source_section: "B07-C"
---

# 029 · Add independent chart value oracle

## Outcome

Provide an independent bounded arithmetic check for representative data and accepted synthetic edges.

## Targets

Add `tests/dashboard_packages/theiss_v2_value_oracle.py` and focused synthetic tests. Operate on an explicitly supplied projected source slice and expected query context.

## Change

Use Polars for source projection and plain grouped arithmetic for independent expected values. Verify eligibility and audience, four supplied measures, full market denominator/Others, G03 observed comparable YTD cutoff, duration family ratio, channel suffix folding and G11 observed ISO weeks with zeros and full-market centres. Return numeric aggregates only. Compare against captured accepted API results; do not call production reducers or import data.

## Acceptance checks

Test literal synthetic examples including leap cutoff, absent vs zero, duration zero denominator, and 5/10-week scatter centres independent of selected marks. Codex runs the representative and all-35 UI imports under `G-REAL-DATA`.

Record exact changed paths, commands, and outcomes for Codex review. Follow the [queue contracts and gate register](../plans/26-theiss-dashboard-design-v2-execution.md#numbered-implementation-queue).

