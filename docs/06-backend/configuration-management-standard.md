---
id: configuration-management-standard
domain: backend
tags: [architecture, configuration, contracts]
related: [configuration, backend-architecture, frontend-architecture, deployment]
---

# Project-wide Configuration Management and Contract Synchronization

## Status

Approved architectural principles, 2026-12-03. Applies to backend, frontend,
workers, infrastructure, deployment and developer tooling. This standard is a
required target, not a claim that inventory generation, Runtime Capabilities or
CI enforcement already exist. DeepSeek audits 211–213 are delivered and their
[consolidated findings](../../.ai/research/configuration/consolidated-configuration-findings.md)
are validated at the recorded baseline. The user approved the consolidated
findings and final architecture on 2026-12-03. Implementation and enforcement
are tracked in [plan 79](../../.ai/plans/codex/79-configurable-limits-and-api-contracts.md).

## Classification and authority

Each meaningful setting has one owning module/subsystem and authoritative
definition. Consumers import, derive or generate projections of it. Do not add
a global variable bag or a separate configuration service.

| Class | Authority and override policy | Consumers |
| --- | --- | --- |
| Operational configuration | Existing typed backend settings. Supported deployment-varying controls must accept ENV with finite defaults and validated ranges. | Resolved settings; client-needed effective capabilities only. |
| Infrastructure settings | Existing deployment definitions or owning backend connection settings. Supported deployment-varying controls use ENV/private deployment mechanisms. | Explicit service propagation; validated resource and cross-service relationships. |
| Internal technical constants | Named, typed values in the owning module. Unsupported algorithm/protocol/implementation bounds have no ENV override. | Import or generate references; document safety-bound rationale. |
| Derived values | Pure computation beside authoritative inputs. No independent override without a justified operational need and coherence validation. | Derive effective minima, deadlines and labels instead of copying them. |
| API contracts | Backend DTOs and OpenAPI, with compatibility review. No ENV switch for shapes or enum vocabulary. | Generated TypeScript; runtime validation where needed. |
| Design tokens | Existing frontend theme/chart/design modules. Internal unless a product requirement explicitly makes them configurable. | Reuse named tokens; no arbitrary backend setting for presentation. |
| Secrets | Existing private settings/secret-file sources and their established precedence. | Never expose values/defaults in capabilities, inventories, logs or browser assets. |

Persistent integrity belongs in ORM definitions and versioned migrations.
Stable business rules belong in domain/package contracts. Neither becomes ENV
configuration merely to remove a repeated number. Avoid magic policy literals
and independently maintained defaults; ordinary identities, enum values,
documented protocol values and historical migration snapshots remain legitimate.
Use appropriate numeric types rather than string enums for every constant.

## Synchronization and validation

- Load ENV through validated settings; preserve precedence, units and secrets.
  Compose explicitly propagates supported keys to their intended services.
  Repeated deployment defaults/resource attributes are checked projections.
- Runtime Capabilities expose only typed, authorized, client-required effective
  policy. Server validation stays authoritative for UI, CLI and direct API.
- Generate TypeScript contracts from OpenAPI. Static shapes do not distribute
  runtime policy or automatically validate received JSON.
- Derive dependent values; fail fast on invalid ranges, unsupported lower-layer
  limits and timeout/lease/resource incompatibility. Validate locally at startup
  and cross-service relationships at deployment/preflight where inputs exist.
  Local settings validity alone does not establish API/worker agreement.
- Record runtime refresh, restart, recreation, rebuild or migration requirements.
  Do not promise hot reload; preserve accepted-operation semantics on changes.

## Inventory and CI

Generate inventory from authoritative definitions wherever possible. Record
concept ID, classification, owner, source, type, default, unit, valid range,
visibility, dependencies, restart requirements, ENV key, consumers and provenance.
Annotate missing metadata at its owner; do not create another registry of live
values. Record unknowns honestly and redact secret defaults/values.

CI must check inventory/documentation drift, ENV propagation/documentation,
OpenAPI/TypeScript synchronization and targeted policy-hardcoding regressions.
Use scoped semantic/syntax checks with justified exceptions, not a blanket
numeric-literal ban. Integration checks must exercise non-default settings
across boundaries; copied source text does not prove effective agreement.

Existing loading behavior is documented in [Configuration](configuration.md).
