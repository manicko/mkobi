# Managed-only Dashboard Template Package cutover

**Milestone** MD-01 · **Objective** OBJ-027 · **Execution batch** 486

**Architecture baseline** `3bd0457ce87c66e4e59e57b23ccee48c3d790c21`

[ADR-009](../../docs/90-adr/adr-009-dashboard-template-package.md) · [Decision register](../../docs/00-overview/decision-register.md#ingestion-and-publication) · [Plan authoring](../../docs/00-overview/development-process.md#plan-authoring)

## Approved delivery

Every dashboard instance uses a registered Managed template. Template packages declare their own source fields, identity, retained grain, measures, calculations and visual definitions. The core retains provisioning, access, ingestion, progress, persistence, query, rendering and export mechanisms. Extend the existing registry, resource loader, package CLI, provisioning service and CI workflow.

Use a direct cutover. Upgrade an empty current database or replace the one proven disposable development test dashboard, regardless of its previous mode. Provision the distinct Managed demo using the existing package lifecycle. Any other retained dashboard stops the upgrade before mutation. The batch lands as one integrated product transition without a backfill or compatibility path.

Theiss is the maintained reference. Its APPEND policy compares bounds first, then represented dates within the intersection. Exact date hits warn of potential duplicate data and offer Cancel upload and Append anyway. Date-only mode works without row hashes. Full-key storage, Generic compatibility and new aggregate-state representations are outside this batch.

## Delivery order and split rationale

| Task | Lane | Prerequisites | Scope and handoff |
| --- | --- | --- | --- |
| 486 | Tech lead | — | Integrated batch for OBJ-027/C1–C4. The parent owns outcome evidence. |
| 487 | DeepSeek research | — | Pin direct writes, release authority, deployment ordering, and the disposable identity before high-risk changes. |
| 488 | DeepSeek implementor | 487 | Express the contract once, enforce registration and prove source/wheel parity. Gives scaffold and ingestion independent seams. |
| 489 | DeepSeek implementor | 488 | Author the scaffold and distinct reproducible demonstration package. Establishes a second reference for the cutover. |
| 490 | DeepSeek implementor | 488 | Route Theiss APPEND through the bounds/date policy. Verifies ingestion and warning outcomes independently of the demo. |
| 491 | DeepSeek implementor | 487, 489, 490 | Enforce the release reference, replace the certified disposable seed, and refuse unbound backend creation. Holds migrations and first-write correctness together. |
| 492 | DeepSeek implementor | 487, 491 | Remove Generic dashboard product routes and UI, align public contracts and prove the Admin path has one creation flow. Requires the bound service and database. |
| 493 | DeepSeek implementor | 492 | Wire focused common compliance tests into existing CI after the cutover surface is stable. |
| 494 | Codex validator | 493 | Independently exercise the combined result and map evidence to C1–C4 in one pinned run. |

Batch membership comes from `batch_parent`. The graph shows scheduling prerequisites.

```mermaid
flowchart LR
    R["487 · Cutover preflight · DeepSeek research"]
    C["488 · Contract / registry / wheel · DeepSeek"]
    S["489 · Scaffold / Managed demo · DeepSeek"]
    A["490 · Theiss date APPEND · DeepSeek"]
    D["491 · DB / backend enforcement · DeepSeek"]
    U["492 · API / Admin / Generic exit · DeepSeek"]
    G["493 · Required CI checks · DeepSeek"]
    V["494 · Integrated acceptance · Codex"]
    R --> C
    R --> D
    R --> U
    C --> S
    C --> A
    S --> D
    A --> D
    D --> U
    U --> G
    G --> V
```

## Acceptance and evidence

- **C1** Validate the full resource bundle, reviewed hooks and deterministic release digest against both a source checkout and an installed wheel. Scaffold refuses overwrite and remains registerable through the same trusted path. Exercise negative cases for bad references, hooks and release identifiers.
- **C2** A distinct demo template publishes deterministic synthetic data and queries its declared charts. Theiss retains its current managed behavior and shows exact-date risk with cancel and acknowledged continuation. Exercise disjoint ranges, intersecting bounds with no represented date in common and overlapping dates. Prove programmatic parity through shared services.
- **C3** Fresh and upgrade schemas enforce the required trusted release. Verify missing and invalid references, rollback on failed apply, fail-closed preflight for any unexpected dashboard, bound package creation and refusal of Generic entry points. Check Admin rendered selection, error and success. Verify programmatic authorization and no mutation during refusal.
- **C4** Required compliance in existing PR CI covers every publishable release, resource artifacts, architecture boundaries, persistence and callable behavior. Codex validates one revision using a focused installed-wheel check, PostgreSQL, API and frontend tests plus one rendered Admin and date-warning sample. Keep host-resource timings and hosted publication outside acceptance.

Objective documentation obligations are to publish the template authoring and release check in `docs/90-adr/adr-009-dashboard-template-package.md` and the template-first workflow in `docs/11-guides/create-dashboard.md`. Task 490 aligns `docs/07-frontend/upload-ui.md` with the date warning. Task 493 records the required CI command in the authoring guidance.

## Independent audit requests

451 covers the overlap stages and confirmation fences. 452 covers APPEND probe and merge batching. 365 covers the Managed read structure against Single Pass. These three read-only tasks run alongside the cutover without a dependency edge. Task 362 retains the capacity verification obligation and waits on the 365 audit plus a PO decision if further load measurement is warranted. Task 338 was cancelled per TRR-R14. [PO decisions](../research/po-append-and-managed-read-audits.md)

## Replan after the independent audit

[Audit findings](../tasks/validation/486-implementation-validation.md) at `373f4d335437d429f5bd3f55bbe7aeb992d55d79` leave the approved decisions and integrated C1–C4 intact. Historical members 488–493 remain recorded. Corrections enter batch 486 as members. Independent 494 follows every correction below and the original 493 prerequisite.

| Task | Finding | Correction and split rationale |
| --- | --- | --- |
| 499 | R1 | Enforce actual runtime-role read-only privileges. Independent safety oracle on fresh, previously migrated and reconciled installs. First dispatch priority within 486. |
| 500 | R2 | Freeze migration 000014 projection and preserve append-only admissions. Independent reproducibility oracle. Follows 499 because projection and migration tests overlap. |
| 501 | R4 | Share period-source validation and overlap lookup in one correction so admission and execution cannot diverge. |
| 502 | R7 | Correct draft/apply for non-entity templates and test the actual Demo binding. Requires a separate rendered behavior oracle. |
| 503 | R3 | Add the actual built artifact as evidence in the existing required command. Independently validate the packaging seam. |
| 494 | R1–R4, R7 | Repeat integrated acceptance at the corrected pin. This gate has no dependency on 382 or 504. |

R5 remains an advisory about retired chart-limit guidance. R6 still needs the maintainer's disposition of 413. Neither adds a correction task. The DAI-01 options performance correction is outside 486. The accepted 200 ms target and blocked 362 capacity criterion are unchanged.

Tasks 499, 501, 502 and 503 may start through the active batch coordinator. Keep their code work independent and serialize any overlapping ADR-009 edits at integration. Task 504 may start through DAI-01 without waiting for the batch.

Objective documentation obligations: update ADR-009 for release authority, frozen migration projection, the date-only period-source contract and mandatory wheel verification. Update the frontend architecture's known gaps and interaction section for the current Demo binding. One existing compliance workflow and one integrated acceptance report remain the delivery boundary.
