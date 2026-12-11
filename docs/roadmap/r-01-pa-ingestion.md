---
id: roadmap-pa-ingestion
domain: overview
tags:
  - roadmap
  - ingestion
  - capacity
related:
  - roadmap
  - processing-api
---

# Ingestion remediation (PA-ING)

## Purpose

The two PA-ING milestones that carry the ingestion audit remediation, with their acceptance conditions and the plan that decomposes the work.

## Milestones

### PA-ING-05

| ID | Milestone | Status | Owner | Accepts when | Evidence | Reviewed |
| --- | --- | --- | --- | --- | --- | --- |
| PA-ING-05 | Ingestion correctness and typed boundaries | in-progress | implementor | 8 conditions, listed below | [Plan 86 · blocks B01–B08](../../.ai/plans/86-ingestion-artifacts-execution-plan.md#dependency-ordered-blocks) | 2026-12-22 |

**Accepts when** all of the following hold:

- Every failure class carries one domain code from source through admission and durable detail.
- Year-over-year entity keys derive from the declared group-by keys.
- Graph preflight blocks both write tables being cleared when a declared dimension or measure is missing.
- One bounded vocabulary rebuild runs unconditionally in both write modes.
- APPEND refuses an incompatible stored measure-key set before any mutation. The measure-key contract remains beside the additive rule: a managed batch APPEND **adds** (merges the stored additive primitives for an existing key) and reports three overlap levels — Level 2 with an informational notice, Level 3 a possible-double-counting warning with **Append anyway** or **Cancel** — decided by keys at the segment-graph level, never by metric values. No correction or rewrite is classified or routed.
- Writer and reader share one numeric renderer; no legacy data repair is required because no legacy data exists.
- Legacy jobs carry a deterministic identity, refusal is inspected, claim is conditional and settlement is cohort-gated.
- Operator documentation matches the shipped keys, expressions and field list.

### PA-ING-06

| ID | Milestone | Status | Owner | Accepts when | Evidence | Reviewed |
| --- | --- | --- | --- | --- | --- | --- |
| PA-ING-06 | Ingestion capacity, locks and residence | in-progress | implementor | 9 conditions, listed below | [Plan 86 · blocks B09–B18](../../.ai/plans/86-ingestion-artifacts-execution-plan.md#dependency-ordered-blocks) | 2026-12-22 |

**Accepts when** all of the following hold:

- UPLOAD_STORAGE_UNAVAILABLE is published across every tier.
- One volume guard primitive with a positive reserve setting.
- Legacy uploads refuse above the reserve without leaving a partial.
- Fixed stripes serialize open and acquire only; the per-batch mutex stays non-blocking.
- Lock retirement is bounded and the historical pass is cursored and counted.
- Managed members and worker intermediates respect the same reserve and leave no partial.
- Staging residence resolves under the single configured root, with a non-creating resolver for the sweep.
- Capacity and lock runbooks exist and the counters are published on the existing component.
- Container and constrained-volume acceptance passes with plan 10 and plan 11. The
  container half now has a runnable, reusable entry point: `.\Makefile.ps1
  test-acceptance <module|--scenario edge-tls>` starts the base production compose
  under a worktree-derived acceptance project and runs a selected module through the
  Dockerfile `test` stage against it (task 367). That entry point proves the lane, not
  this milestone: the constrained-volume half is the procedure task 370 adds on top of
  the same override, and both halves are executed by task 282's single acceptance.

Both milestones decompose into dependency-ordered blocks in [Plan 86](../../.ai/plans/86-ingestion-artifacts-execution-plan.md).
