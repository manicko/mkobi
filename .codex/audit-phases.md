# Audit Phase Registry

Single source of truth for the multi-phase audit pipeline (`audit-multi-phase`).
The coordinator reads this file to resolve phase numbers, names, task paths, and
output paths. Do not duplicate this table in a skill.

## Resolution order (per phase)

1. `skill` — a migrated per-phase `SKILL.md`, **only if the file exists on disk**.
2. `phase_task` — the preserved legacy phase task, otherwise.

`phase_task` files live under `.kilo/commands/audit/phases/` and are **read-only**:
never edit `.kilo/`. When a phase is migrated, point `skill` at the new file and keep
`phase_task` as provenance.

The conventional migrated skill path is `.agents/skills/{NN}-{name}/SKILL.md`.

## Canonical paths

- Report template: `.codex/templates/audit-findings.md` (always; ignore any template
  path named inside a phase task).
- Findings: `.ai/audit/{NN}-{name}/findings.md`.
- Validation: `.ai/audit/99-validation/{NN}-{name}-validated-findings.md`.

## Content phases (selectable)

| # | Name | Title | Phase task | Skill |
|---|------|-------|------------|-------|
| 01 | process-architecture | Process Topology & Lifecycle | `.kilo/commands/audit/phases/01-audit-process-architecture.md` | — |
| 02 | configuration-secrets | Configuration & Secret Material | `.kilo/commands/audit/phases/02-audit-configuration-secrets.md` | — |
| 03 | db-concurrency | Transaction & Concurrency Semantics | `.kilo/commands/audit/phases/03-audit-db-concurrency.md` | — |
| 04 | authentication | Credential Lifecycle | `.kilo/commands/audit/phases/04-audit-authentication.md` | — |
| 05 | data-pipeline | Ingestion and Aggregation | `.kilo/commands/audit/phases/05-audit-data-pipeline.md` | — |
| 06 | file-artifacts | Stored File Artefacts | `.kilo/commands/audit/phases/06-audit-file-artifacts.md` | — |
| 07 | external-boundary | External Boundary | `.kilo/commands/audit/phases/07-audit-external-boundary.md` | — |
| 08 | code-quality | Code Quality | `.kilo/commands/audit/phases/08-audit-code-quality.md` | — |
| 09 | test-coverage | Test Coverage | `.kilo/commands/audit/phases/09-audit-test-coverage.md` | — |
| 10 | production-ops | Production Operations | `.kilo/commands/audit/phases/10-audit-production-ops.md` | — |
| 11 | performance | Performance | `.kilo/commands/audit/phases/11-audit-performance.md` | — |
| 12 | authorization | Authorization | `.kilo/commands/audit/phases/12-audit-authorization.md` | — |
| 13 | client-tier | Client Tier | `.kilo/commands/audit/phases/13-audit-client-tier.md` | — |
| 14 | schema-migrations | Schema And Migration Integrity | `.kilo/commands/audit/phases/14-audit-schema-migrations.md` | — |
| 15 | security-baseline | Security Baseline | `.kilo/commands/audit/phases/15-audit-security-baseline.md` | — |
| 16 | chart-presentation-contract | Chart Presentation Contract | `.kilo/commands/audit/phases/16-chart-presentation-contract.md` | — |

## Validation phase (reserved, never selectable)

| # | Name | Title | Phase task | Skill |
|---|------|-------|------------|-------|
| 99 | 99-validate | Findings Adjudication | `.kilo/commands/audit/phases/99-audit-validate.md` | `.agents/skills/99-validate/SKILL.md` (absent in this checkpoint) |

The pipeline resolves the validation task as the `99` skill when it exists, else this
`phase_task`. `# 99` is reserved for the validator and is excluded from phase selection.

## Change policy

- Add a new phase with the lowest unused number, never `99`.
- Give it a distinct responsibility; keep scope minimal and non-overlapping.
- Add one row here in the same change; the registry is the only phase list.
