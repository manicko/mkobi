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

Status: blocked. `.ai/roadmap.yaml` records the blocker as: "Maintainer publishes the PR workflow, runs the hosted pilot, and supplies the registry and rollback inputs".

## Open tasks

| ID | Title |
| --- | --- |
| 210 | Accept the maintainer-run GitHub Actions PR pilot |
| 252 | Qualify release image digests and the isolated rollback path |

## Missing inputs

- A confirmed target branch and `ubuntu-24.04` runner, with the reviewed workflow published by the maintainer.
- Passing and controlled failing pull-request run receipts, and the three observed check names for branch rules.
- A registry namespace with enforced immutable tags, plus approved publish and pull identities.
- An isolated previously qualified digest set, or a separate first-pilot rollback baseline.

## Plan detail

[Plan 78 · Hosted CI prerequisites and rollout](../../.ai/plans/codex/78-dependency-upgrade-roadmap.md#hosted-ci-prerequisites-and-rollout)
