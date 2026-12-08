---
id: roadmap-identity-access
domain: overview
tags:
  - roadmap
  - identity
  - access
  - security
related:
  - roadmap
  - roadmap-pa-ingestion
  - roadmap-m03-release
---

# Identity and access remediation (IA)

## Purpose

The identity-and-access track converts four already validated remediation plans — database concurrency, authentication, authorization and the security baseline — into a block-ordered execution sequence, and carries the one milestone that sequence serves. The block order, the per-block scope and the deferred items are in [Plan 86](../../.ai/plans/86-identity-access-remediation-execution.md).

## IA-01

| ID | Milestone | Status | Owner | Accepts when | Evidence | Reviewed |
| --- | --- | --- | --- | --- | --- | --- |
| IA-01 | Identity and access remediation | planned | tech-lead | 5 conditions, listed below | [Plan 86](../../.ai/plans/86-identity-access-remediation-execution.md) | 2026-12-22 |

**Accepts when** all of the following hold:

- Database concurrency remediation lands with its isolation and lock evidence.
- Authentication remediation lands: token handling, refresh, logout and session boundaries enforced.
- Authorization remediation lands: dashboard access, admin audience and refusal normalisation.
- Security baseline remediation lands: rate limits, headers, secret handling and admin gating.
- Every numbered step of the four source plans is accounted for, with deferred items named and owned.

The status above is a mirror of `.ai/roadmap.yaml`, which wins on any disagreement. Task state lives in the task queue and is never recorded here.
