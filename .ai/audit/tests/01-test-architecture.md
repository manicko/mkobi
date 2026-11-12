---
phase: 01-test-architecture
executed: 2026-11-12
executor: researcher
problems-only: true
findings: 4
by-severity:
  CRITICAL: 0
  HIGH: 1
  MEDIUM: 3
  LOW: 0
---

# Phase 01 — Findings

## Summary

The audit mapped the FastAPI backend, PostgreSQL and Redis test harness, managed dashboard operator tools, and React/Vitest frontend in the working tree at `c2868c85`. Static inventory found 139 Python test modules and 73 frontend test files, grouped into 12 independent audit blocks. This phase verified source, configuration, documentation, and test entry points through repository reads. The most consequential architecture gap is the absence of a named fast gate alongside the canonical full gate.

## Findings

### ARCH-001 — Routine feature checks have no named fast backend gate

**Severity** — HIGH

**Zone** — "Repository test entry points"

**Observation** — The documented default is a full, serial Docker pytest invocation. `test-select` forwards user-supplied pytest arguments to the same test container without presets, and `release` is the sole registered project marker. The aggregate `check` runs a full frontend coverage suite, migration drift, lint and type checking, and excludes backend pytest.

**Evidence** — `Makefile.ps1` functions `Invoke-Test`, `Invoke-TestAll`, `Invoke-TestSelect` and `Invoke-Check`. See also `pyproject.toml` section `[tool.pytest.ini_options]` and `.ai/context/commands.md` sections on tests and quality gates. No tracked pipeline configuration was found in the standard workflow locations searched in this checkout. Remote merge rules and external CI configuration are unverified.

**Consequence** — Contributors must select pytest nodes or paths manually to shorten routine feedback. The repository offers no stable name for running a service-free backend suite or a feature-specific contract suite.

**Recommendation** — Define reviewed local fast and feature integration entry points, with a separate full validation path and explicit escalation for cross-cutting changes. Verify service requirements and test membership using collection and representative runs before documenting the commands.

### ARCH-002 — An explicit common run token defeats per-worker upload staging isolation

**Severity** — MEDIUM

**Zone** — "Backend test harness"

**Observation** — `TEST_DB_NAME` includes the xdist worker ID. `TEST_RUN_ROOT` uses only `RUN_TOKEN`. All workers inheriting one explicit `MKOBI_TEST_RUN_ID` compute the same staging directory, and `pytest_sessionfinish` calls the stale-file cleanup with zero maximum age.

**Evidence** — `tests/conftest.py` symbols `_get_worker_db_suffix`, `RUN_TOKEN`, `_compute_test_db_name`, `TEST_RUN_ROOT`, `_configure_upload_staging_isolation` and `pytest_sessionfinish`. This collision is established by the path calculation and sweep call. A failing parallel execution was not needed to establish shared ownership, and worker interference was not reproduced.

**Consequence** — With that environment setting, independent workers share staged artifacts and a finished worker can delete artifacts while another worker is using them. An unset token is independently generated per process by the current harness.

**Recommendation** — Gate initial parallel trials on unique scratch identities. If a common run token is required, put the worker suffix into the staging ownership path and prove both normal and aborted cleanup only touch owned paths before enabling parallel gates.

### ARCH-003 — The README omits the prerequisites for its backend test command

**Severity** — MEDIUM

**Zone** — "Repository test entry points"

**Observation** — The README's testing section gives `uv run pytest` without the test-stack prerequisite. The host conftest defaults to the test PostgreSQL published port for DB-backed tests, and the detailed testing guide distinguishes the Compose and host paths.

**Evidence** — `README.md` testing section, `.ai/context/commands.md` section on host pytest, and `tests/conftest.py` functions `_host_test_database_port` and `setup_test_database`.

**Consequence** — A contributor following the README on a fresh checkout can start the full runner without a test database available. It also leaves the documented first action as a full run after routine edits.

**Recommendation** — Link the README to the testing guide, put the reviewed fast command first after it exists, and state the prerequisites for Compose and host integration.

### ARCH-004 — Concurrent real queue tests can count or remove another run's jobs

**Severity** — MEDIUM

**Zone** — "Backend test harness"

**Observation** — The live queue test records a starting length for the shared default RQ queue, expects a one-job increase, and pops jobs above its initial count during teardown. Its connection uses the configured Redis host, port and logical database.

**Evidence** — [Queue fixture and assertion](../../../tests/test_task_queue.py:54) and [queue implementation](../../../src/mkobi/core/task_queue.py:107). This is static proof of shared ownership under the same Redis configuration.

**Consequence** — A concurrent enqueue to the same queue can change the assertion result or have its job removed by the other test's teardown.

**Recommendation** — Keep real queue tests serial until each worker or job owns an isolated Redis service, database or verified namespace across every connection path. Verify job and key cleanup under parallel runs and interrupted jobs.

## Distribution

Two findings affect developer entry points. Two affect backend test harness ownership under concurrency.

## Cross-Finding Analysis

ARCH-001 and ARCH-003 share incomplete presentation of local test choices. ARCH-002 and ARCH-004 concern ownership of mutable resources under parallel execution.

## Roadmap

1. Baseline canonical, focused and collection-only invocations on each supported execution mode before changing their defaults. This supplies acceptance evidence for ARCH-001.
2. Correct or enforce worker-owned staging and real queue namespaces before trying a parallel gate. Verify no survivors or cross-worker deletes after a partial failure before relying on parallel output. This closes ARCH-002 and ARCH-004.
3. Publish verified developer commands and expected prerequisites together in the README, commands index, and testing guide. Verify the fast lane on a clean environment and the full lane on the configured test stack. This closes ARCH-001 and ARCH-003.

## Rollout Safety

Keep the serial Compose suite available throughout rollout. If a shortcut omits a representative changed contract or a parallel run changes the verdict, fall back to the canonical full serial command and retain the original fixtures while reproducing the difference. Confirm that DB and staging cleanup operate against disposable test resources only.

## Appendices

### Architecture and runtime taxonomy

| Boundary | Implementation and contract | Current verification paths |
| --- | --- | --- |
| Browser and UI | React, TypeScript, Vite, TanStack Query and Axios. UI owns rendering, interaction, local state and HTTP calls. | Vitest + Testing Library under global jsdom. API adapters, hooks, page behavior, storage, chart/export and binary artifact inspection are tested at their existing boundaries. The global 30-second timeout comment records historical contention. |
| HTTP and business services | FastAPI routes and Pydantic boundaries call services and repositories. Agent-first API parity applies to authentication, scoped queries and batch state. | In-process HTTPX ASGI requests, dependency overrides, JWT and mocked Redis in `async_client`. Tests using the shared fixture hit real PostgreSQL. A successful HTTP test through this fixture alone does not exercise real Redis, a bound HTTP socket or automatic app lifespan. |
| Persistence | Async SQLAlchemy with asyncpg and PostgreSQL. Alembic owns schema changes. | Lazy session fixture recreates and migrates one database per process/worker. The session engine uses `NullPool`. The function session SAVEPOINT does not undo root commits. Tests making committed writes require explicit cleanup until equivalent isolation is proven. |
| Processing and asynchronous jobs | CSV admission, Polars processing, RQ and Redis orchestration, managed batch prepare/publish/recovery, and file staging. | Pure transforms and validation, worker tests with doubles, and DB-backed workflow tests. Root autouse fixtures reset config and mock Redis even for tests that do not need the DB. |
| Managed dashboards and installed artifact | JSON-driven package contract, package service/API, data query/read models and operator-facing Theiss verification harnesses. | Package validation and fixture data, authenticated API parity, real DB query fixtures, operator adapters and an explicit offline installed-wheel test deselected by default. A test filename containing `browser` or `e2e` does not establish what infrastructure that test actually uses. |

**Entry points.** `pwsh -File .\Makefile.ps1 test` starts PostgreSQL and Redis and runs the default non-release Python suite. `test-all` requests backend coverage with a 65% floor. Its default coverage data path fails in the current Linux image diagnostic. `test-select` expects prerequisites to have been prepared if its selected tests use them. `npm --prefix frontend run test` runs covered Vitest. `npm --prefix frontend run test:watch` is available for iteration. Coverage configuration scans the full frontend source include and enforces statements/branches/functions/lines floors of 42/47/31/42. CI architecture here describes versioned entry points. Hosted policy remains unverified. [Coverage data-path diagnostic](02-performance.md#covered-command-diagnostic).

**Taxonomy used for the plan.** Unit and static-contract checks verify pure business logic, wiring or schema shape without services. In-process API tests are service-free only if their dependency closure permits it. Integration tests exercise PostgreSQL, migrations, transactions, filesystem or the worker boundary. User-journey checks span an authenticated workflow and can remain headless. Installed-artifact, full live-browser and release smoke checks prove runtime integration requiring explicit prerequisites. Assign smoke, critical and regression status independently from those layers. Measured slow and fast categories belong to individual cases and fixture phases, even where this appendix groups by business zone. Test filenames provide inventory ownership only.

**Inventory method.** Enumerate Python using `rg --files tests -g 'test_*.py'` and frontend using `rg --files frontend/src -g '*.test.*'`. The lists below are exact and disjoint for this checkout. They exclude shared fixture modules, helper modules outside the test pattern, and generated output. Backend core groups total 96 files, managed groups total 43, and frontend groups total 73. The named groups are thematic audit ownership, not proposed pytest markers.

### BE-AUTH · Identity, authorization, password, users and abuse resistance (25 files)

- `tests/api/test_temp_password_retrieval.py`
- `tests/core/test_temp_password_store.py`
- `tests/test_access_grant_conflict.py`
- `tests/test_accessible_dashboard_filter.py`
- `tests/test_admin_user_management.py`
- `tests/test_auth.py`
- `tests/test_auth_api.py`
- `tests/test_auth_service.py`
- `tests/test_dashboard_access.py`
- `tests/test_dashboard_scope_access_sweep.py`
- `tests/test_dashboards_access_api.py`
- `tests/test_force_password_change_backend.py`
- `tests/test_force_password_change_enforcement.py`
- `tests/test_permissions.py`
- `tests/test_rate_limiting.py`
- `tests/test_registration_flow.py`
- `tests/test_resource_access_control.py`
- `tests/test_revocation_store_outage.py`
- `tests/test_security.py`
- `tests/test_security_headers_500.py`
- `tests/test_token_revocation.py`
- `tests/test_user_service.py`
- `tests/test_user_token_revocation_marker.py`
- `tests/test_users_api.py`
- `tests/test_validation_password_echo.py`

### BE-DASH · Dashboard configuration, graph/layout and filters (10 files)

- `tests/test_dashboards_api.py`
- `tests/test_dashboards_filters_api.py`
- `tests/test_filter_payload_bounds.py`
- `tests/test_filter_persistence.py`
- `tests/test_filter_values_consistency.py`
- `tests/test_graph_name_boundary.py`
- `tests/test_graph_service.py`
- `tests/test_graphs.py`
- `tests/test_layout_service.py`
- `tests/test_layouts.py`

### BE-DATA · Upload, aggregation, processing, storage and background jobs (22 files)

- `tests/test_aggregate_row_caps.py`
- `tests/test_aggregated_read_path.py`
- `tests/test_aggregation_service.py`
- `tests/test_data_csv_loader.py`
- `tests/test_data_endpoint.py`
- `tests/test_data_service.py`
- `tests/test_data_transformations.py`
- `tests/test_data_validator.py`
- `tests/test_data_worker.py`
- `tests/test_e2e_upload.py`
- `tests/test_file_cleanup.py`
- `tests/test_mime_admission_contract.py`
- `tests/test_mime_validation.py`
- `tests/test_processing_config_boundary.py`
- `tests/test_processing_logs.py`
- `tests/test_rq_worker.py`
- `tests/test_storage_manager.py`
- `tests/test_storage_set_based_write.py`
- `tests/test_streaming_size_limit.py`
- `tests/test_task_queue.py`
- `tests/test_upload_api.py`
- `tests/test_upload_error_classification.py`

### BE-PLATFORM · Application wiring, documentation, schema/migrations, HTTP and infrastructure (39 files)

- `tests/test_advisory_lock.py`
- `tests/test_agent_entry_documentation.py`
- `tests/test_api_layering.py`
- `tests/test_app_lifespan.py`
- `tests/test_app_role_grants_artefact.py`
- `tests/test_client_errors.py`
- `tests/test_collection_route_bounds.py`
- `tests/test_config.py`
- `tests/test_cors.py`
- `tests/test_db_pool.py`
- `tests/test_deps.py`
- `tests/test_dev_seeders.py`
- `tests/test_enum_db_consistency.py`
- `tests/test_error_code_vocabulary_guards.py`
- `tests/test_error_response_format.py`
- `tests/test_health.py`
- `tests/test_makefile_dev_env_guard.py`
- `tests/test_migration_index_policy.py`
- `tests/test_migration_lock.py`
- `tests/test_no_pandas.py`
- `tests/test_openapi.py`
- `tests/test_pydantic_models.py`
- `tests/test_redis_client_bound.py`
- `tests/test_redis_client_sharing.py`
- `tests/test_refusal_code_normalisation.py`
- `tests/test_repositories.py`
- `tests/test_request_boundary_extra_forbid.py`
- `tests/test_route_error_detail_vocabulary.py`
- `tests/test_route_response_shapes.py`
- `tests/test_router_declarations.py`
- `tests/test_services_integration.py`
- `tests/test_slash_routing.py`
- `tests/test_starter.py`
- `tests/test_starter_recreate_lock.py`
- `tests/test_startup_dependency_gate.py`
- `tests/test_static_bundle.py`
- `tests/test_time_utils.py`
- `tests/test_validation_warning_logging.py`
- `tests/test_validators.py`

### PK-BATCH · Batch ingestion API, orchestration, repositories and recovery (10 files)

- `tests/dashboard_packages/test_batch_api.py`
- `tests/dashboard_packages/test_batch_lazy_loader.py`
- `tests/dashboard_packages/test_batch_migration.py`
- `tests/dashboard_packages/test_batch_namespace_cleanup.py`
- `tests/dashboard_packages/test_batch_preparation.py`
- `tests/dashboard_packages/test_batch_publication.py`
- `tests/dashboard_packages/test_batch_recovery.py`
- `tests/dashboard_packages/test_batch_repository.py`
- `tests/dashboard_packages/test_batch_staging.py`
- `tests/dashboard_packages/test_batch_transport.py`

### PK-QUERY · Managed query contracts and client parity (9 files)

- `tests/dashboard_packages/test_agent_parity_scenarios.py`
- `tests/dashboard_packages/test_dashboard_query_api.py`
- `tests/dashboard_packages/test_dashboard_query_calculations.py`
- `tests/dashboard_packages/test_dashboard_query_comparable_ytd.py`
- `tests/dashboard_packages/test_dashboard_query_deadline.py`
- `tests/dashboard_packages/test_dashboard_query_entity_scope.py`
- `tests/dashboard_packages/test_dashboard_query_options.py`
- `tests/dashboard_packages/test_dashboard_query_snapshot.py`
- `tests/dashboard_packages/test_dashboard_query_structure.py`

### PK-PACKAGE · Package lifecycle, provisioning, upgrades, concurrency and resources (8 files)

- `tests/dashboard_packages/test_package_concurrency.py`
- `tests/dashboard_packages/test_package_data_boundaries.py`
- `tests/dashboard_packages/test_package_lifecycle.py`
- `tests/dashboard_packages/test_package_managed_guards.py`
- `tests/dashboard_packages/test_package_provisioning_api.py`
- `tests/dashboard_packages/test_package_v2_resource.py`
- `tests/dashboard_packages/test_resource_contracts.py`
- `tests/dashboard_packages/test_scatter_migration.py`

### PK-HARNESS · Theiss operator tooling, data oracle, rehearsals, browser adapters and release checks (16 files)

- `tests/dashboard_packages/test_theiss_installed_release_check.py`
- `tests/dashboard_packages/test_theiss_measure_sources.py`
- `tests/dashboard_packages/test_theiss_prepare_capacity.py`
- `tests/dashboard_packages/test_theiss_preprocessing.py`
- `tests/dashboard_packages/test_theiss_sizing_cli.py`
- `tests/dashboard_packages/test_theiss_sizing_inventory.py`
- `tests/dashboard_packages/test_theiss_v2_browser_lifetime.py`
- `tests/dashboard_packages/test_theiss_v2_browser_seeding.py`
- `tests/dashboard_packages/test_theiss_v2_browser_stage.py`
- `tests/dashboard_packages/test_theiss_v2_browser_targets.py`
- `tests/dashboard_packages/test_theiss_v2_live_checks.py`
- `tests/dashboard_packages/test_theiss_v2_live_fixture.py`
- `tests/dashboard_packages/test_theiss_v2_managed_batch_rehearsal.py`
- `tests/dashboard_packages/test_theiss_v2_managed_batch_rehearsal_stage.py`
- `tests/dashboard_packages/test_theiss_v2_package_rollback.py`
- `tests/dashboard_packages/test_theiss_v2_value_oracle.py`

### FE-DASH · Dashboard views, filters, chart rendering, export and artifact inspection (32 files)

- `frontend/src/features/dashboards/__tests__/DashboardView.test.tsx`
- `frontend/src/features/dashboards/__tests__/DashboardView.upload-invalidation.test.tsx`
- `frontend/src/features/dashboards/__tests__/ManagedChartCard.test.tsx`
- `frontend/src/features/dashboards/__tests__/ManagedDashboardFilters.test.tsx`
- `frontend/src/features/dashboards/__tests__/ManagedDashboardLayout.test.tsx`
- `frontend/src/features/dashboards/__tests__/ManagedDashboardView.test.tsx`
- `frontend/src/features/dashboards/__tests__/aggregated-stale-data.test.tsx`
- `frontend/src/features/dashboards/__tests__/dashboardApi.queryKey.test.tsx`
- `frontend/src/features/dashboards/__tests__/filter-persistence.test.tsx`
- `frontend/src/features/dashboards/__tests__/filter-range-removal.test.tsx`
- `frontend/src/features/dashboards/__tests__/managedDashboardActions.test.tsx`
- `frontend/src/features/dashboards/__tests__/managedDashboardApi.test.tsx`
- `frontend/src/features/dashboards/__tests__/managedDashboardFence.test.tsx`
- `frontend/src/features/dashboards/inspection/pdf/inspectManagedDashboardPdf.test.ts`
- `frontend/src/features/dashboards/inspection/png/inspectManagedChartPng.test.ts`
- `frontend/src/features/dashboards/model/__tests__/errorMessages.test.ts`
- `frontend/src/features/dashboards/model/__tests__/managedV2SelectionScope.test.ts`
- `frontend/src/features/dashboards/model/managedDashboardExport.test.ts`
- `frontend/src/features/dashboards/model/managedDashboardExportSnapshot.test.ts`
- `frontend/src/features/dashboards/model/managedDashboardPdfPlan.test.ts`
- `frontend/src/features/dashboards/model/managedPngMetadata.test.ts`
- `frontend/src/features/dashboards/ui/charts/ChartRenderer.test.tsx`
- `frontend/src/features/dashboards/ui/charts/ManagedChartRenderer.test.tsx`
- `frontend/src/features/dashboards/ui/charts/PlotlyChart.test.tsx`
- `frontend/src/features/dashboards/ui/charts/TableChart.test.tsx`
- `frontend/src/features/dashboards/ui/charts/chartStates.test.ts`
- `frontend/src/features/dashboards/ui/charts/managedChartConversion.test.ts`
- `frontend/src/features/dashboards/ui/charts/managedChartExportRenderer.test.ts`
- `frontend/src/features/dashboards/ui/managed/ManagedChartPngAction.test.tsx`
- `frontend/src/features/dashboards/ui/managed/managedDashboardPdf.test.ts`
- `frontend/src/features/dashboards/ui/managed/managedDashboardPdfTypography.test.ts`
- `frontend/src/features/dashboards/ui/managed/useManagedDashboardPdfAction.test.tsx`

### FE-UPLOAD · Upload UI, API, persistence and controller behavior (13 files)

- `frontend/src/features/upload/__tests__/BatchProgress.test.tsx`
- `frontend/src/features/upload/__tests__/FileDropzone.test.tsx`
- `frontend/src/features/upload/__tests__/ManagedBatchUploadModal.test.tsx`
- `frontend/src/features/upload/api/__tests__/ingestionBatchApi.test.ts`
- `frontend/src/features/upload/model/__tests__/errorMessages.test.ts`
- `frontend/src/features/upload/model/__tests__/managedBatchAdmission.test.ts`
- `frontend/src/features/upload/model/__tests__/managedBatchClear.test.ts`
- `frontend/src/features/upload/model/__tests__/managedBatchObservation.test.ts`
- `frontend/src/features/upload/model/__tests__/managedBatchObservationPolicy.test.ts`
- `frontend/src/features/upload/model/__tests__/managedBatchOverlapAndStop.test.ts`
- `frontend/src/features/upload/model/__tests__/managedBatchPersistence.test.ts`
- `frontend/src/features/upload/model/__tests__/managedBatchState.test.ts`
- `frontend/src/features/upload/model/__tests__/useManagedBatchController.test.ts`

### FE-ACCOUNT · Auth, admin and user-management behavior (12 files)

- `frontend/src/features/admin/__tests__/DashboardManagement.test.tsx`
- `frontend/src/features/admin/__tests__/LogViewer.test.tsx`
- `frontend/src/features/admin/__tests__/RegistrationRequests.test.tsx`
- `frontend/src/features/admin/__tests__/UserManagement.test.tsx`
- `frontend/src/features/admin/model/__tests__/errorMessages.test.ts`
- `frontend/src/features/auth/__tests__/authApi.test.ts`
- `frontend/src/features/auth/__tests__/authFlow.test.tsx`
- `frontend/src/features/auth/model/__tests__/errorMessages.test.ts`
- `frontend/src/features/auth/model/__tests__/useAuth.test.tsx`
- `frontend/src/features/users/model/__tests__/errorMessages.test.ts`
- `frontend/src/features/users/ui/__tests__/ChangePasswordPage.test.tsx`
- `frontend/src/features/users/ui/__tests__/UserProfile.test.tsx`

### FE-SHARED · Application provider, shared HTTP, auth, components, schemas and layering (16 files)

- `frontend/src/app/__tests__/providers.staleTime.test.tsx`
- `frontend/src/shared/__tests__/layering.test.ts`
- `frontend/src/shared/api/__tests__/axiosInstance.test.ts`
- `frontend/src/shared/api/__tests__/errorHandler.test.ts`
- `frontend/src/shared/api/__tests__/errorMessages.test.ts`
- `frontend/src/shared/api/__tests__/errorSurfaces.test.ts`
- `frontend/src/shared/auth/__tests__/actions.test.ts`
- `frontend/src/shared/auth/__tests__/sessionStorage.test.ts`
- `frontend/src/shared/auth/__tests__/tokenStore.test.ts`
- `frontend/src/shared/components/ErrorBoundary.test.tsx`
- `frontend/src/shared/components/Layout/Header.test.tsx`
- `frontend/src/shared/components/ProtectedRoute.test.tsx`
- `frontend/src/shared/components/RoleBasedAccess.test.tsx`
- `frontend/src/shared/config/env.test.ts`
- `frontend/src/shared/types/__tests__/enums.test.ts`
- `frontend/src/shared/types/__tests__/formSchemas.test.ts`

