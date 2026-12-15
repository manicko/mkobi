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

# Ingestion (PA-ING)

## Purpose

The PA-ING milestones cover ingestion audit remediation and the shared managed upload experience.

## Milestones

### PA-ING-05

Carries the correctness half of the ingestion audit remediation: one domain code per failure class,
entity keys derived from the declared group-by keys, graph preflight, the bounded vocabulary rebuild,
the APPEND measure-key contract, one numeric renderer shared by writer and reader, and legacy job
identity. This page carries no state and restates no condition:

- [`roadmap.yaml`](../../.ai/roadmap.yaml) — the `PA-ING-05` row: status, owner, `review_by` and every
  `accepts_when` condition.
- [Plan 86 · dependency-ordered blocks](../../.ai/plans/86-ingestion-artifacts-execution-plan.md#dependency-ordered-blocks)
  — the ordered blocks that decompose the milestone.
- [The generated roadmap](../ROADMAP.md) — the milestone's current state, its open tasks and its
  dependency edges.

### PA-ING-06

Carries the capacity half: publication of `UPLOAD_STORAGE_UNAVAILABLE` across every tier, the volume
reserve guard, bounded lock retirement, staging residence under the single configured root and the
capacity and lock runbooks.

- [`roadmap.yaml`](../../.ai/roadmap.yaml) — the `PA-ING-06` row: status, owner, `review_by` and every
  `accepts_when` condition.
- [Plan 86 · dependency-ordered blocks](../../.ai/plans/86-ingestion-artifacts-execution-plan.md#dependency-ordered-blocks)
  — the ordered blocks, including the container and constrained-volume acceptance that closes the
  milestone.
- [The generated roadmap](../ROADMAP.md) — the milestone's open tasks and its dependency edges.

The container half of the acceptance that closes this milestone has a runnable, reusable entry point:
`.\Makefile.ps1 test-acceptance <module|--scenario edge-tls>` starts the base production compose under
a worktree-derived acceptance project and runs a selected module through the Dockerfile `test` stage
against it (task `367`). That entry point proves the lane, not this milestone: the constrained-volume
half is the procedure task `458` adds on top of the same override, and both halves are executed by task
`282`'s single acceptance. The lane is documented in the
[Docker Guide · Production acceptance lane](../11-guides/docker.md#production-acceptance-lane).

### PA-ING-07

The shared Import Monitor for dashboard packages presents the managed upload from
file selection through the published result or recovery. It uses the existing
managed batch commands and status observation.

- [Milestone registry](../../.ai/roadmap.yaml)
- [Import Monitor plan](../../.ai/plans/107-managed-import-monitor.md)
- [Generated roadmap](../ROADMAP.md)
