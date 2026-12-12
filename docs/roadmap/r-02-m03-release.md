---
id: roadmap-m03-release
domain: overview
tags:
  - roadmap
  - hosted-ci
  - release
related:
  - roadmap
  - dependency-maintenance
---

# Hosted CI and release qualification (M03)

## Purpose

The M03 milestone: the hosted pull-request gate, weekly dependency candidates and release-image qualification with rollback.

## M03

Carries the hosted pull-request gate, weekly dependency candidates, release-image qualification and
the isolated rollback path. The inputs it waits on are the registry's `blocked_by`; this page records
no state of its own:

- [`roadmap.yaml`](../../.ai/roadmap.yaml) — the `M03` row: status, owner, `blocked_by` (the exact
  missing inputs), `review_by` and every `accepts_when` condition.
- [Plan 78 · Hosted CI prerequisites and rollout](../../.ai/plans/codex/78-dependency-upgrade-roadmap.md#hosted-ci-prerequisites-and-rollout)
  — the rollout order and the qualification procedure.
- [The generated roadmap](../ROADMAP.md) — the milestone's open tasks, its external gate and its
  dependency edges.
- [Dependency maintenance](../10-deployment/dependency-maintenance.md) — the scanning and update
  policy the milestone qualifies.
