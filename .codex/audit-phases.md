# Audit Phase Registry

Single source of truth for the multi-phase audit pipeline (`audit-multi-phase`).
The coordinator reads this file to resolve phase numbers, names, task paths, and
output paths. Do not duplicate this table in a skill.

## Resolution order (per phase)

1. `spec` — a refined phase spec at `.agents/audit-phases/{NN}-{name}.md`, **only if the file exists on disk**.
2. `phase_task` — the preserved legacy phase task, otherwise.

A `Phase task` cell of `—` means the phase exists only as a refined spec: resolution yields
its spec and there is no fallback, so a `—` row whose spec is absent is a preflight failure,
never a reason to invent a definition.

Refined specs are produced only by the `audit-phases-refinement` skill, and a refinement is
committed before an audit run. The path is a convention, so refining an existing phase changes
no row in this file, and only a new phase adds one.

`phase_task` files live under `.kilo/commands/audit/phases/` and are **read-only**: never edit
`.kilo/`. They are kept as provenance even after a refined spec exists.

## Canonical paths

- Report template: `.codex/templates/audit-findings.md` (always; ignore any template
  path named inside a phase task).
- Findings: `.ai/audit/{NN}-{name}/findings.md`.
- Validation: `.ai/audit/99-validation/{NN}-{name}-validated-findings.md`.

## Content phases (selectable)

| # | Name | Title | Phase task |
|---|------|-------|------------|
| 01 | process-architecture | Process Topology & Lifecycle | `.kilo/commands/audit/phases/01-audit-process-architecture.md` |
| 02 | configuration-secrets | Configuration & Secret Material | `.kilo/commands/audit/phases/02-audit-configuration-secrets.md` |
| 03 | db-concurrency | Transaction & Concurrency Semantics | `.kilo/commands/audit/phases/03-audit-db-concurrency.md` |
| 04 | authentication | Credential Lifecycle | `.kilo/commands/audit/phases/04-audit-authentication.md` |
| 05 | data-pipeline | Ingestion and Aggregation | `.kilo/commands/audit/phases/05-audit-data-pipeline.md` |
| 06 | file-artifacts | Stored File Artefacts | `.kilo/commands/audit/phases/06-audit-file-artifacts.md` |
| 07 | external-boundary | External Boundary | `.kilo/commands/audit/phases/07-audit-external-boundary.md` |
| 08 | code-quality | Code Quality | `.kilo/commands/audit/phases/08-audit-code-quality.md` |
| 09 | test-coverage | Test Coverage | `.kilo/commands/audit/phases/09-audit-test-coverage.md` |
| 10 | production-ops | Production Operations | `.kilo/commands/audit/phases/10-audit-production-ops.md` |
| 11 | performance | Performance | `.kilo/commands/audit/phases/11-audit-performance.md` |
| 12 | authorization | Authorization | `.kilo/commands/audit/phases/12-audit-authorization.md` |
| 13 | client-tier | Client Tier | `.kilo/commands/audit/phases/13-audit-client-tier.md` |
| 14 | schema-migrations | Schema And Migration Integrity | `.kilo/commands/audit/phases/14-audit-schema-migrations.md` |
| 15 | security-baseline | Security Baseline | `.kilo/commands/audit/phases/15-audit-security-baseline.md` |
| 16 | chart-presentation-contract | Chart Presentation Contract | `.kilo/commands/audit/phases/16-chart-presentation-contract.md` |

## Validation phase (reserved, never selectable)

| # | Name | Title | Phase task |
|---|------|-------|------------|
| 99 | 99-validate | Findings Adjudication | `.kilo/commands/audit/phases/99-audit-validate.md` |

`# 99` is adjudication and is never refined: the validator always resolves the `99`
`phase_task` above, with no spec lookup. `# 99` is reserved for the validator and is never
selectable.

## Change policy

- Add a new phase with the lowest unused number, never `99`.
- Give it a distinct responsibility; keep scope minimal and non-overlapping.
- A created phase gets `—` in its `Phase task` cell; its definition is the conventional spec
  path `.agents/audit-phases/{NN}-{name}.md`, which the resolution order already names.
- Add one row here in the same change; the registry is the only phase list.
- Write a refined existing phase in place at its conventional spec path; it adds no row.
- Add a new phase only when the refinement process concludes a surface has no owning
  phase, with its row in the same change.
- Mint a finding-ID prefix not already used by any phase in this file.
- Block numbers are an interface between phases: renaming, removing, or renumbering a
  block requires updating every phase that cites it in the same change.
