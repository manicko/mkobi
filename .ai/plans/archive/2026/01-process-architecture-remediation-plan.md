# 01 — Process architecture remediation plan

## Source and coverage

Source report: [01-process-architecture-validated-findings.md](../../../audit/99-validation/01-process-architecture-validated-findings.md).

| Finding | Disposition | Implementation or closure |
| --- | --- | --- |
| TOPO-201 | Handled in [06](../ingestion-artifacts/06-file-artifacts-remediation-plan.md) | Plan 06 owns the configured, shared per-user upload residence and old-path transition. [10](10-production-ops-remediation-plan.md) OPS-017 owns the independent multipart spool and must land for joint large-upload acceptance. |
| TOPO-202 | Fix here | Run one Uvicorn process in the default production app container with terminal startup failure and a deliberate Compose restart policy. |
| TOPO-203 | Handled in [05](../ingestion-artifacts/05-data-pipeline-remediation-plan.md) | Plan 05 owns legacy queued-task identity, broker-verified reconciliation, and DB-first artifact retention. Land 06's residence change for joint upload-to-recovery acceptance. |
| TOPO-204 | Fix here | Give each periodic operation its own failure boundary, classify results separately and retain a full-success signal. |
| TOPO-205 | Handled in [10](10-production-ops-remediation-plan.md) | Plan 10 owns the holder heartbeat and admin detailed-health contract. Its integration consumes the per-operation snapshot from TOPO-204. |
| TOPO-206 | Fix here | Let API method/slash matching complete before the SPA fallback and centralize RFC 9457 mapping for method errors. |
| TOPO-207 | Fix here | Update the startup sequence in architecture docs to reflect the existing periodic sweep. |
| TOPO-208 | Fix here | Document the existing PostgreSQL session advisory lock and bounded wait for test database recreation. |
| VAL-001 | Fix here with TOPO-202 | Make container restart behavior part of the deployment contract and remove the inaccurate startup-failure docstring claim. |
| VAL-002 | Fix here | Correct the raw finding locator to `src/mkobi/app.py::create_app.detailed_health_check` and validate its disambiguator inside that nested definition. |
| VAL-003 | Fix here | Include `docs/11-guides` and `docs/99-reference` in the phase 01 examined paths. |
| VAL-004 | Fix here, shared audit tooling owner | Align template, taxonomy and validation workflow references with tracked artifacts. Decide the zone rule centrally and verify the cross-phase links. |
| VAL-005 | Fix here | Relabel the distinct causes in the raw report as related change sets and retain one disposition per finding. |
| VAL-006 | Handled in [06](../ingestion-artifacts/06-file-artifacts-remediation-plan.md) | Plan 06 will pass the configured root explicitly or resolve it on invocation. A module-level config import from the current file helper would re-enter the models/utils import path. |

## Decision and rationale

`docker/Dockerfile` starts a four-worker Uvicorn parent, while `app.lifespan` exits only the failed child. The parent replaces failed children and Compose currently restarts an exited container indefinitely. Ship a single Uvicorn process for the production app and make its default Compose restart policy `"no"`. Preserve startup failure teardown and a nonzero process exit. This trades automatic restart after a runtime crash for an unambiguous failed deployment on the default Compose path. Document explicit operator recovery after correcting the failure. Keep the dev reload and RQ worker models. Plan 10 sizes the database budget against the chosen app process count and plan 11 records the changed throughput.

`start_stale_processing_cleanup_task` currently treats independent sweeps as one exception scope. Keep a single lease-owner decision and give each DB, filesystem and managed reconciliation step its own outcome. Track the last observed tick, the last fully successful tick, operation results and the existing successful-tick counters independently. A partial success remains visible as partial. Preserve cancellation propagation, fail-open Redis outage policy for RQ-independent work, and the same lease ownership rules. The new broker-dependent recovery in 05 must stop on unavailable or inconclusive broker state.

With a bundle present, the full-match root static mount outranks API partial matches and Starlette's slash check. Use an unmatched-route fallback on `application.router.default` to dispatch to the configured SPA handler once real and partial routes have been considered. Keep exact root identification, API/docs/health routes and client-side deep links. Serve static or SPA responses only for eligible GET/HEAD paths, reject unknown paths consistently and preserve framework method headers on known paths. Keep the existing frontend bundle availability predicate and route-segment allowlist. Verify the fallback against the project's locked Starlette behavior.

## Implementation sequence

1. **Production process.** Change the production Dockerfile command, app service restart policy, `app.py::_terminate_process` documentation and the deployment/runbook configuration. Preserve the current startup teardown path and app readiness checks. Give [10](10-production-ops-remediation-plan.md) the process-count and worker concurrency contract before finalizing the Compose DB budget. Rebuild the app image, run migrate then app through the production Compose `up --wait` path, and record successful start and terminal failed start.
2. **Reconciler execution.** In `src/mkobi/workers/data_worker.py` and `src/mkobi/core/reconciler_lease.py`, retain the lease stage, wrap each operation individually, and record bounded outcomes by operation name with timestamps and counts. Keep successful-tick count semantics for existing consumers. Catch operational errors while letting shutdown cancellation abort immediately. Publish the snapshot interface to plan 10 before it adds Redis heartbeat serialization or changes `app.create_app.detailed_health_check`. Let plan 05 attach its queue-safe reclaimer as its own operation after its rollout gate.
3. **HTTP fallback.** In `src/mkobi/app.py`, replace the root catch-all mount with the post-routing static dispatch and use Starlette ASGI types. Check usages of the static route name before removing its registration. In `src/mkobi/utils/exceptions.py` and its problem-code vocabulary, map method errors to a stable `METHOD_NOT_ALLOWED` code and preserve `Allow`. Keep OpenAPI and backend exception handling centralized. This lane can run in parallel with the reconciler and with the Docker-only edits. Coordinate any concurrent `app.py` edits with plans 02 and 10.
4. **Documents.** Update `docs/06-backend/architecture.md`, `docs/10-deployment/deployment.md`, the health guide and agent-verification playbook at the affected contracts. Clarify periodic cleanup and the test-database lock separately. Record operator restart/rollback against the same release's environment settings and image. Application rollout needs no schema change. Plan 05 owns any recovery data compatibility work and plan 14 owns migration policy.
5. **Audit tooling.** Independently align tracked `.kilo/commands/audit/phases/*` declarations with `.codex/templates/audit-findings.md` and the tracked phase-99 workflow. Make the phase taxonomy link explicit and resolvable, define exact zone metadata in the shared template and validator instructions, and require primary-anchor disambiguators to resolve within their named symbols. Verify all affected phase pointers as one tooling change. Update the phase 01 raw report's locator, examined docs and grouping metadata without changing the validated report or historical IDs.

## Acceptance criteria

- The built default production app reaches readiness with valid settings. An ordinary invalid startup configuration yields a nonzero app exit after startup teardown, failed Compose readiness and no respawn loop. A normal stop still drains resources. An operator can correct configuration and start the same deployment again.
- For each reconciler operation, isolate a failure and verify later steps still run. A partial tick advances the attempt timestamp and records the failure without advancing full success. A subsequent idle successful tick advances full success and retains its established totals. Verify lease non-holder behavior, fail-open and cancellation, and leave aggregate health assertions to plan 10.
- With and without a bundle, known API paths with unsupported methods return RFC 9457 405 and the registered `Allow` value, while missing API paths and unowned paths return RFC 9457 404. With a bundle, existing assets and owned GET/HEAD deep links still resolve, and canonical slash behavior and exact `/` and health endpoints remain covered. Use `tests/test_static_bundle.py` and existing API route tests.
- With 05, 06 and 10 available, a normal legacy upload is accepted under the read-only production app, visible at the same shared path from RQ, and its queued recovery handles a verified orphan while protecting live work.
- Phase references, taxonomy fragments and the phase-99 workflow resolve in a clean checkout. A phase 01 anchor check resolves the nested health method and its disambiguator. Architecture docs describe the existing lock and cleanup owner accurately.

## Open decisions

None. The single-process and terminal Compose failure contracts are the delivery baseline. Compare the production-shaped performance results from plan 11 against the prior configuration before enabling traffic.
