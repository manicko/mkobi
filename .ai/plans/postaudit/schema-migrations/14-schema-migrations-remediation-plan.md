# 14 — Schema Migrations Remediation Plan

[Validated schema migrations report](../../../audit/99-validation/14-schema-migrations-validated-findings.md)

## Source and coverage

| Finding | Disposition | Implementation handoff |
| --- | --- | --- |
| MIG-001 | Fix here | Add an ordered ingestion-batch paging index in the model and a forward revision. |
| MIG-002 | Fix here | Correct the three stale guides and document the reset procedure already decided in SPEC 3.48. |
| MIG-003 | Fix here | Make crossing the scatter revision backwards fail explicitly, using revision 006's refusal convention. |
| MIG-004 | Fix here | Correct the model docstring to name the baseline as the source of both filter-value indexes. |
| MIG-005 | Fix here | Fix all eight enum declaration sites and the unsupported old-revision reference. |
| MIG-006 | Fix here | Remove the two unused metadata bootstrap helpers and their package exports. |
| MIG-007 | Fix here | Replace the scratch reference with the reproducible chain and record the reserved revision number in the index policy. |
| VAL-14-001 | Superseded | Revision 002 fails on duplicate objects and the transaction rolls back. MIG-006 protects against an unrevisioned schema, and closure assumes no silent stamp. |
| VAL-14-002 | Incorporated | Deliver MIG-002 as documentation under the existing reset ruling. |
| VAL-14-003 | Incorporated | MIG-001 verifies actual plans on populated data. The report establishes an ordering gap, with scan choice and growth left to measurement. |
| VAL-14-004 | Incorporated | MIG-005 covers every declaration listed below. |
| VAL-14-005 | Incorporated | MIG-007 preserves the consolidation decision in SPEC and repairs only the derivation and numbering record. |
| VAL-14-006 / C14-17 | Deferred, owned here | Record a follow-on retirement gate for the stored `range` type. Existing rows still have an intentional warning and refusal contract. Retiring them safely requires the deployment inventory and an approved treatment of populated stores. |
| VAL-12-004, creator-index handoff | Superseded | Retain `idx_dashboards_created_by`. The current `Dashboard.created_by` foreign key uses `ON DELETE SET NULL`; the index supports locating referring dashboards, even when the API issues no creator-filtered SELECT. Repository test support also filters by creator. [Plan 03](../identity-access/03-db-concurrency-remediation-plan.md) will rely on the FK actions directly. |

## Decision and rationale

- Add a single B-tree on `ingestion_batches(updated_at, id)`. Both recovery and cleanup queries use this keyset, with distinct eligibility predicates. Keep their existing eligibility indexes, ordering, cursor and per-tick limits. A partial index for one sweep would leave the other with the same gap. The new index adds write and storage overhead on a frequently updated table. Measure both candidate sets and the write cost before deployment. Neither validated report establishes that every page scans the entire table.
- Keep Alembic as the only schema authority. The current chain is single-headed, with a consolidated baseline and additive revisions. Remove the unused `create_all` and `drop_all` entry points. Preserve the existing reset ruling for retired pre-consolidation volumes and keep the newer retained-data rollback safeguards.
- Refuse the scatter downgrade explicitly. The current reverse advances the revision stamp without removing the enum label. A type rebuild would introduce avoidable locking and an unresolved mapping for stored scatter values. Changing the historical downgrade guard alone is sufficient.
- Keep C14-17 tracked here while the active enum remains aligned with PostgreSQL and the documented legacy read behavior. Changing a retired range into select or multiselect would alter its meaning and could silently change chart results. The gate is a read-only inventory of affected rows and dashboard bindings, followed by sign-off on disposition for populated deployments. Proceed with MIG-001 through MIG-007 independently.

## Implementation sequence

1. Add a named index to `src/mkobi/db/models/ingestion_batch.py` and a new revision from the actual head. Use the transactional DDL policy in `docs/09-database/migration-index-policy.md` and document the index in `docs/09-database/indexes.md`. Validate matching index definition if a deploy prebuilt it. Measure the build and query plans on representative disposable data before scheduling live deployment. Coordinate with Operations on a write window or the policy's supervised prebuild path where needed. Keep pagination code in `db/repositories/ingestion_batch_repo.py` stable. Share the measurements with [plan 11](../dashboard-chart-performance/11-performance-remediation-plan.md) and coordinate with the lease work in plan 03 for realistic backlog scenarios.
2. Add explicit refusal to `alembic/versions/000000000001_add_scatter_graph_type.py::downgrade` using a revision-local exception patterned after 006. Record the rollback floor in the migration policy. Keep the forward migration and adjacent downgrade paths intact. Remove `init_db` and `drop_db` from `src/mkobi/db/session.py` and `src/mkobi/db/__init__.py` after a caller check covering application, tests and scripts. Keep the provisioned environment's migrate and startup checks.
3. In `docs/00-overview/data-flow.md`, `docs/03-processing/processing-api.md`, and `docs/09-database/schema-processing.md`, describe fresh-head aggregate dimension identity and the intentionally omitted historical DML. Record that a confirmed disposable pre-consolidation volume follows the reset procedure in SPEC 3.48. Remove obsolete executable migration instructions. In `src/mkobi/db/models/dashboard_filter_values.py`, cite revision 000 as the authority for `uq_dashboard_filter_values` and `idx_dashboard_filter_values_lookup`.
4. Update `docs/09-database/enums.md` with `scatter` and `queued` in both overview rows, both snippets, both value tables and both PostgreSQL ENUM rows. Remove the obsolete `4479eb53fd4e` citation and describe the current processing status from the baseline, while retaining the C14-17 note. Update the baseline docstring to distinguish what 000 builds from what its successors contribute. Document the 004 gap using the renumber record in commit `9e4d5690` and cite SPEC 3.48 for the reset decision.
5. Track C14-17 in the migration policy with its inventory and safe deployment gate. When the decision is approved, coordinate [plan 16](../dashboard-chart-performance/16-chart-presentation-contract-remediation-plan.md)'s canonical filter binding and [plan 13](../dashboard-chart-performance/13-client-tier-remediation-plan.md)'s compatibility tests. Inventory `filters.type`, `dashboard_filters`, relevant config and option values through the supported store. In the eventual release, clean up the approved legacy data and bindings before narrowing PostgreSQL's enum, then remove the Python enum member and the transitional read/UI paths together with OpenAPI updates. Rehearse mixed-version deployment or schedule a coordinated cutover, with an explicit rollback floor for any irreversible data disposition.

The index revision, downgrade guard and documentation can be developed in parallel. Merge the index revision and [plan 04](../identity-access/04-authentication-remediation-plan.md)'s account identity revision linearly and rehearse the combined head after integration. Coordinate the logging-only change from [plan 10](../deployment-runtime/10-production-ops-remediation-plan.md) in `alembic/env.py` and preserve the migration transaction.

## Acceptance criteria

- Run the repository migration check and the clean-install and previous-head rehearsals against PostgreSQL. Verify the ordered index in the catalog and the expected index inventory on both paths. Downgrade the new index revision to its parent and re-upgrade successfully.
- Exercise both candidate queries across several pages with tied timestamps and mixed eligible and terminal rows. Membership, ordering, cursors and caps match the pre-change result. Capture old and new populated plans and elapsed time for sparse and backlog-heavy data. Demonstrate that the intended ordered path is available and improves representative bounded sweeps. A planner choice to use the old eligibility index plus a bounded sort may remain optimal for selective cases.
- The scatter revision upgrades normally. A downgrade across it refuses before moving the stamp or changing data, including from populated fixtures. Existing downgrade tests that stop at 001 or later still pass.
- Application, local and test startup still use the migration chain. No production or test caller references the removed exports. The published revision inventory, enum labels, and index provenance agree with code and rendered schema. Distinguish historic identifiers from commands an operator can run today.
- The C14-17 handoff states the still-supported behavior and migration prerequisites. When implemented separately, verify historical dashboard disposition, supported filter results and order, and migration refusal or recovery for unhandled stored rows.

## Open decisions

C14-17 deployment only. The Product Owner and database owner must decide how to dispose of legacy definitions if the inventory shows live `range` rows, using dashboard bindings, operator ownership and export/recovery requirements. The index, downgrade guard, schema entry-point cleanup and documentation can start now.
