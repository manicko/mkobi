---
id: "003"
title: "Verify scoped http fixture"
type: implementation
executor: DeepSeek V4.1 Flash
status: blocked
priority: normal
depends_on: ["002"]
blocked_by: ["002"]
source_reference: ../plans/26-theiss-dashboard-design-v2-execution.md
source_section: "DV2-3-VERIFY / B05"
---

# 003 · Verify scoped http fixture

## Outcome

Make the browser gates reproducible through the public HTTP routes before opening a browser.

## Targets

Add `tests/dashboard_packages/theiss_v2_live_checks.py` and targeted tests for its pure assertions.

## Change

Accept explicit isolated base URL, authorized dashboard IDs and credentials from environment only. Use public create/member upload/finalize/status commands on the V2 fixture and bounded waits; refuse an unresolved overlap warning. Probe options-only, market G01–G04 and structure G05–G11, V1 without V2 fields, wrong generation 409, literal search/paging, V2 centres, and independent request row budgets. Keep a separately configured low-budget target for the two-scopes-vs-combined check. Print sanitized statuses, chart IDs, generation and numeric evidence only.

## Acceptance checks

Test exact request construction, deadline and failure exits with synthetic responses. Report the actual public API result to Codex when supplied an isolated target; leave browser geometry to `G-PRESENTATION`.

Record exact changed paths, commands, and outcomes for Codex review. Follow the [queue contracts and gate register](../plans/26-theiss-dashboard-design-v2-execution.md#numbered-implementation-queue).

