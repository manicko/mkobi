---
id: "002"
title: "Generate live v2 fixture"
type: implementation
executor: DeepSeek V4.1 Flash
status: pending
priority: normal
depends_on: []
source_reference: ../plans/26-theiss-dashboard-design-v2-execution.md
source_section: "DV2-3-VERIFY / B05"
---

# 002 · Generate live v2 fixture

## Outcome

Provide a deterministic synthetic CSV and an expected-value manifest for the isolated browser gates.

## Targets

Add `tests/dashboard_packages/theiss_v2_live_fixture.py` and a small deterministic unit test. Use the trusted fixture under `tests/dashboard_packages/fixtures/theiss_design_v2/` as-is.

## Change

Generate semicolon UTF-8 source with the actual Theiss headers. Put A=500 rating over 5 ISO weeks and B=800 over 10 in a separate geometry category for one audience/year. Add a second year, observed zero and a separate large paging/search category with 201+ eligible labels, including literal `OTHERS` and escaped search characters. Use fixed dates/seed, write only to an explicit owned output directory and emit a manifest of expected chart inputs and counts. Do not start services or write to a database.

## Acceptance checks

Unit-test repeated output, required headers, eligibility, literal expected x=7.5 and y=1300/15, and paging/geometry isolation. Confirm the live fixture's four overrides preserve the V1 data fingerprint when loaded.

Record exact changed paths, commands, and outcomes for Codex review. Follow the [queue contracts and gate register](../plans/26-theiss-dashboard-design-v2-execution.md#numbered-implementation-queue).

