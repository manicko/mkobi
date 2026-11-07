---
id: "026"
title: "Verify installed package artifacts"
type: implementation
executor: DeepSeek V4.1 Flash
status: blocked
priority: normal
depends_on: ["G-B07"]
blocked_by: ["G-B07"]
source_reference: ../plans/23-theiss-dashboard-implementation-execution.md
source_section: "B07-A"
---

# 026 · Verify installed package artifacts

## Outcome

Create a repeatable smoke check for the exact installed release artifacts.

## Targets

Add `tests/dashboard_packages/theiss_installed_release_check.py` and focused fixture tests. `pyproject.toml` or Docker changes require a separate Codex task if the smoke check finds a missing file or runtime seam.

## Change

From outside the checkout, import the wheel's trusted loader and processor, validate all resources and print sanitized version/hash evidence. Compare API and worker imports, processor, queue, migration head and shared staging probe against the same built candidate. Exercise real csv/csv.gz MIME with synthetic inputs on owned services. Use explicit timeouts and require a pinned artifact ID.

## Acceptance checks

Run the verifier against the installed wheel and a disposable matched API/worker build with the source mount absent. Check missing resource, processor mismatch, MIME refusal and sanitization using fixtures. No real input import.

Record exact changed paths, commands, and outcomes for Codex review. Follow the [queue contracts and gate register](../plans/26-theiss-dashboard-design-v2-execution.md#numbered-implementation-queue).

