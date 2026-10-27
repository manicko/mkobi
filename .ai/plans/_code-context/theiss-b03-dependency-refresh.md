# Theiss B03 dependency refresh

Independent Auditor, 2026-10-27. Coordinator preserved the returned stage-0 context. Static inspection only; no tests, production edits or real-data reads. B03 remains the next unfinished block. B01/B02 match the execution plan, and the preparatory B03 audit/research remain applicable.

## Accepted B02 interfaces

- `models/dashboard_package.py::DashboardPackageBinding` carries the validated snapshot, processor identity/version, full/data fingerprints, definition revision and runtime UUID maps.
- `DashboardPackageDataState` carries nullable published revision (at least 1 when present), reset epoch (at least 0), published-contract fingerprint and status. Planning must define first-publication and reset revision semantics explicitly.
- `ManagedDashboardGuard.lock_dashboard` takes the transaction advisory lock and then reloads with `populate_existing=True`.
- `ManagedDashboardGuard.authorize` queries fresh user/ACL state and accepts `DashboardPermission.EDIT`. Worker publication/reset must authorize the frozen actor explicitly. An actorless guard with `required=False` supplies no authorization.
- `package_binding` uses JSON-mode validation. `canonical_filter_fields` resolves owned filter names to canonical dimensions; option keys remain owned names.
- Legacy admission and `data_worker._store_aggregates` reject managed dashboards. Preserve these fences while adding the dedicated managed batch path.
- `DashboardPackageService.apply` is commit-free; the authenticated route owns commit/rollback. Incompatible synchronization advances epoch and sets `REUPLOAD_REQUIRED`; no-op preserves state and IDs.
- Existing aggregation still emits `_sum` metrics/materialized records, not the required exact-measure daily-base contract.
- Existing periodic reconciliation handles legacy states/files only. No durable batch/member ingestion or delivery/execution recovery exists.
- Current Alembic head is `000000000001`; schema changes require a forward migration.

## Remaining execution gates

Durable admission/delivery and fenced execution; one merged APPEND publication; date-only confirmation after concurrent revisions; reset/sync epoch fencing; owned cleanup; bounded preparation and actual shared staging visibility. The representative expansion exceeds the legacy 100 MiB ceiling; capacity for all 35 files is unmeasured.

Next sequence: refreshed Researcher, Planner, independent pre-implementation Validator, one Implementor, independent implementation validation. No business clarification is needed.

## Environment and preservation

Test PostgreSQL/Redis are healthy and test-app is running, as checked by the coordinator. `.ai/builders/build.bat` is absent; its historical mandatory command cannot run in this checkout. Preserve unrelated deleted audits/plans, the `.gitignore` modification, untracked user task YAML files and `.kilo/`.

No B03 runtime acceptance is claimed.
