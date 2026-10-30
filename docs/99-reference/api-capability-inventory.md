---
id: api-capability-inventory
domain: reference
tags:
  - api
  - agent-first
  - capability-inventory
  - authorization
  - reference
related:
  - swagger-guide
  - error-handling-guide
  - agent-verification-playbook
  - testing
  - access-control
  - backend-architecture
---

# API Capability Inventory

## Purpose

This is the single map from a capability to its endpoint, authorization gate,
response contract, and the pytest module that verifies it without a browser. A
coding agent should never have to hand-audit the route modules or the test tree
to learn what is callable, how it is gated, or how to verify it. Every mounted
operation of the FastAPI application is listed here, grouped by API area.

The tables are curated from a generator that walks the live application
(`create_app()`); the companion machine-readable file
[`.ai/context/api-inventory.json`](../../.ai/context/api-inventory.json) is
produced by the same generator and must be regenerated, never hand-edited.

## Main Concepts

- **Complete coverage.** Every operation returned by the application's route
  table (`app.routes` of `APIRoute` instances) appears here; there is no
  capability reachable only through the UI.
- **Raw path templates.** Paths are the raw FastAPI route templates exactly as
  registered, including the shared `/api/v1` prefix and the exact path-parameter
  spellings (`{dashboard_id}`, `{batch_id}`, `{member_id}`, `{user_id}`,
  `{graph_id}`, `{layout_id}`, `{log_id}`, `{task_id}`, `{package_key}`,
  `{request_id}`, `{retrieval_token}`, `{filter_id}`).
- **Single authorization surface.** Humans and agents use the same JWT auth,
  RBAC, and rate limits. Agents receive no privileged access.
- **Browserless verification.** The "verified by" column names the pytest
  module(s) that exercise each capability without a browser.

## Classification Key

| Code | Meaning |
|---|---|
| **BO** | Business Operation — creates, mutates, or deletes state |
| **DQ** | Data Query — reads or derives data |
| **SI** | State Inspection — exposes runtime/processing state |
| **P** | Presentation Interaction — client-side only; no API parity obligation |

## Authorization Gates

The gate column uses the classifications derived from each route's resolved
dependency graph (see `.ai/context/api-inventory.json`). The mapping from the
dependency callables in `src/mkobi/api/deps.py` is:

| Gate | Resolved dependency |
|---|---|
| `anonymous` | no auth callable in the dependency graph; rate limiting only |
| `authenticated` | `get_current_user_dependency`, or `require_editor_role` (editor or higher) |
| `admin` | `require_admin_role` |
| `dashboard:view` | `require_dashboard_read_access` (VIEW) |
| `dashboard:edit` | `require_dashboard_write_access` (EDIT) |
| `dashboard:admin` | `require_dashboard_admin_access` (ADMIN) |
| `service:ingestion-batch(edit)` | `get_ingestion_batch_service`; EDIT enforced inside `IngestionBatchService.managed_target()` / the shared `_batch(...)` default; `clear()` authorizes EDIT directly |
| `service:ingestion-batch(view)` | `get_ingestion_batch_service`; the batch status read enforces VIEW via `_batch(..., DashboardPermission.VIEW)` |

> The seven ingestion-batch operations declare only the batch service on the
> route; authorization is enforced inside the service, before any mutation.
> This is the service-level pattern documented as GAP-8 in the migration plan
> and recorded as tracked debt in
> [`tests/test_dashboard_scope_access_sweep.py`](../../tests/test_dashboard_scope_access_sweep.py).

## Capability Inventory

### Auth

| Method | Path (relative to the host) | Gate | Response model | Class | Verified by |
|---|---|---|---|---|---|
| POST | `/api/v1/auth/login` | anonymous | `TokenWithUser` | BO | `tests/test_auth_api.py` |
| POST | `/api/v1/auth/login/form` | anonymous | `TokenWithUser` | BO | `tests/test_auth_api.py` |
| POST | `/api/v1/auth/register` | admin | `Token` | BO | `tests/test_auth_api.py` |
| POST | `/api/v1/auth/refresh` | anonymous | `Token` | BO | `tests/test_auth.py` |
| GET | `/api/v1/auth/me` | authenticated | `UserRead` | SI | `tests/test_auth_api.py` |
| POST | `/api/v1/auth/logout` | authenticated | `SuccessResponse` | BO | `tests/test_token_revocation.py` |
| POST | `/api/v1/auth/change-password` | authenticated | `SuccessResponse` | BO | `tests/test_force_password_change_backend.py`, `tests/test_user_token_revocation_marker.py` |
| POST | `/api/v1/auth/register-request` | anonymous | `RegistrationRequestResponse` | BO | `tests/test_registration_flow.py` |

### Users

| Method | Path (relative to the host) | Gate | Response model | Class | Verified by |
|---|---|---|---|---|---|
| POST | `/api/v1/users/` | admin | `UserRead` | BO | `tests/test_users_api.py` |
| GET | `/api/v1/users/` | admin | `list[UserRead]` | DQ | `tests/test_users_api.py` |
| GET | `/api/v1/users/{user_id}` | authenticated | `UserRead` | DQ | `tests/test_users_api.py` |
| PUT | `/api/v1/users/{user_id}` | admin | `UserRead` | BO | `tests/test_users_api.py` |
| DELETE | `/api/v1/users/{user_id}` | admin | — | BO | `tests/test_users_api.py` |
| DELETE | `/api/v1/users/me` | authenticated | — | BO | `tests/test_users_api.py` |

> **MG-2** — admin user creation is routed through `POST /users/` (the same path
> the self-service/admin user-management flow uses; see
> [`docs/04-admin/admin-api.md`](../04-admin/admin-api.md)), while every other
> admin user operation lives under `/admin/users/{user_id}/*`. This asymmetry is
> the existing design, recorded here to preempt false "missing capability"
> findings.

### Admin users, registration, temp passwords

| Method | Path (relative to the host) | Gate | Response model | Class | Verified by |
|---|---|---|---|---|---|
| GET | `/api/v1/admin/users` | admin | `list[UserRead]` | DQ | `tests/test_admin_user_management.py` |
| PATCH | `/api/v1/admin/users/{user_id}/role` | admin | `UserRead` | BO | `tests/test_admin_user_management.py` |
| PATCH | `/api/v1/admin/users/{user_id}/active` | admin | `UserRead` | BO | `tests/test_admin_user_management.py` |
| DELETE | `/api/v1/admin/users/{user_id}` | admin | — | BO | `tests/test_admin_user_management.py` |
| POST | `/api/v1/admin/users/{user_id}/reset-password` | admin | `CredentialIssuedResponse` | BO | `tests/test_admin_user_management.py` |
| GET | `/api/v1/admin/registration-requests` | admin | `list[RegistrationRequestItem]` | DQ | `tests/test_registration_flow.py` |
| POST | `/api/v1/admin/registration-requests/{request_id}/approve` | admin | `CredentialIssuedResponse` | BO | `tests/test_registration_flow.py` |
| POST | `/api/v1/admin/registration-requests/{request_id}/reject` | admin | `SuccessResponse` | BO | `tests/test_registration_flow.py` |
| GET | `/api/v1/admin/temp-passwords/{retrieval_token}` | admin | `TempPasswordResponse` | SI | `tests/api/test_temp_password_retrieval.py` |
| POST | `/api/v1/admin/temp-passwords` | admin | `TempPasswordResponse` | BO | `tests/api/test_temp_password_retrieval.py` |

### Dashboards

| Method | Path (relative to the host) | Gate | Response model | Class | Verified by |
|---|---|---|---|---|---|
| GET | `/api/v1/dashboards/` | admin | `list[DashboardAdmin]` | DQ | `tests/test_dashboards_api.py` |
| POST | `/api/v1/dashboards/` | admin | `DashboardRead` | BO | `tests/test_dashboards_api.py` |
| GET | `/api/v1/dashboards/my` | authenticated | `list[DashboardSummary]` | DQ | `tests/test_accessible_dashboard_filter.py` |
| GET | `/api/v1/dashboards/{dashboard_id}` | authenticated | `DashboardRead` | DQ | `tests/test_dashboards_api.py` |
| PUT | `/api/v1/dashboards/{dashboard_id}` | dashboard:edit | `DashboardRead` | BO | `tests/test_dashboards_api.py` |
| DELETE | `/api/v1/dashboards/{dashboard_id}` | dashboard:admin | — | BO | `tests/test_dashboards_api.py` |

> The `GET /api/v1/dashboards/{dashboard_id}` route enforces VIEW inside
> `DashboardService.get_dashboard` rather than through a route-level `Depends`
> gate; the service is the enforcement site (tracked debt in the access sweep).
> `PUT` and `DELETE` resolve the shared `require_dashboard_write_access` /
> `require_dashboard_admin_access` gates.

### Dashboard access control

| Method | Path (relative to the host) | Gate | Response model | Class | Verified by |
|---|---|---|---|---|---|
| POST | `/api/v1/dashboards/{dashboard_id}/access` | dashboard:admin | `AccessGrantResponse` | BO | `tests/test_dashboards_access_api.py`, `tests/test_access_grant_conflict.py` |
| GET | `/api/v1/dashboards/{dashboard_id}/access` | dashboard:admin | `list[dict]` | DQ | `tests/test_dashboards_access_api.py` |
| DELETE | `/api/v1/dashboards/{dashboard_id}/access/{user_id}` | dashboard:admin | `SuccessResponse` | BO | `tests/test_dashboards_access_api.py`, `tests/test_dashboard_access.py` |

### Dashboard filters (binding)

| Method | Path (relative to the host) | Gate | Response model | Class | Verified by |
|---|---|---|---|---|---|
| POST | `/api/v1/dashboards/{dashboard_id}/filters` | dashboard:admin | `DashboardFilterBindResponse` | BO | `tests/test_dashboards_filters_api.py` |
| DELETE | `/api/v1/dashboards/{dashboard_id}/filters/{filter_id}` | dashboard:admin | `SuccessResponse` | BO | `tests/test_dashboards_filters_api.py`, `tests/test_filter_persistence.py` |
| GET | `/api/v1/dashboards/{dashboard_id}/filters` | dashboard:view | `list[dict]` | DQ | `tests/test_dashboards_filters_api.py` |

### Filter values

| Method | Path (relative to the host) | Gate | Response model | Class | Verified by |
|---|---|---|---|---|---|
| GET | `/api/v1/dashboards/{dashboard_id}/filter-values` | dashboard:view | `FilterValuesResponse` | DQ | `tests/test_filter_values_consistency.py` |

### Dashboard graphs

| Method | Path (relative to the host) | Gate | Response model | Class | Verified by |
|---|---|---|---|---|---|
| POST | `/api/v1/dashboards/{dashboard_id}/graphs` | dashboard:admin | `GraphRead` | BO | `tests/test_graphs.py` |
| GET | `/api/v1/dashboards/{dashboard_id}/graphs` | dashboard:view | `list[GraphRead]` | DQ | `tests/test_graphs.py` |

### Graphs (global)

| Method | Path (relative to the host) | Gate | Response model | Class | Verified by |
|---|---|---|---|---|---|
| POST | `/api/v1/graphs/` | authenticated | `GraphRead` | BO | `tests/test_graphs.py`, `tests/test_graph_service.py` |
| GET | `/api/v1/graphs/` | authenticated | `list[GraphRead]` | DQ | `tests/test_graphs.py` |
| GET | `/api/v1/graphs/{graph_id}` | authenticated | `GraphRead` | DQ | `tests/test_graphs.py` |
| PUT | `/api/v1/graphs/{graph_id}` | authenticated | `GraphRead` | BO | `tests/test_graphs.py` |
| DELETE | `/api/v1/graphs/{graph_id}` | authenticated | — | BO | `tests/test_graphs.py` |

> **MG-1** — global graphs CRUD (`/graphs/...`) is an API-driven admin surface by
> design. It has no UI consumer; that absence is intentional and is distinct
> from a missing capability.

### Layouts

| Method | Path (relative to the host) | Gate | Response model | Class | Verified by |
|---|---|---|---|---|---|
| POST | `/api/v1/layouts` | authenticated | `LayoutRead` | BO | `tests/test_layouts.py`, `tests/test_layout_service.py` |
| GET | `/api/v1/layouts` | authenticated | `list[LayoutRead]` | DQ | `tests/test_layouts.py` |
| GET | `/api/v1/layouts/{layout_id}` | authenticated | `LayoutRead` | DQ | `tests/test_layouts.py` |
| PUT | `/api/v1/layouts/{layout_id}` | authenticated | `LayoutRead` | BO | `tests/test_layouts.py` |
| DELETE | `/api/v1/layouts/{layout_id}` | authenticated | — | BO | `tests/test_layouts.py` |

### Package provisioning

| Method | Path (relative to the host) | Gate | Response model | Class | Verified by |
|---|---|---|---|---|---|
| POST | `/api/v1/dashboards/packages/{package_key}/preview` | authenticated | `DashboardPackagePreview` | DQ | `tests/dashboard_packages/test_package_provisioning_api.py`, `tests/dashboard_packages/test_package_lifecycle.py`, `tests/dashboard_packages/test_agent_parity_scenarios.py` |
| POST | `/api/v1/dashboards/packages/{package_key}/apply` | authenticated | `DashboardPackageApplyResult` | BO | `tests/dashboard_packages/test_package_provisioning_api.py`, `tests/dashboard_packages/test_package_managed_guards.py`, `tests/dashboard_packages/test_agent_parity_scenarios.py` |

> **MG-1** — package provisioning (`preview`/`apply`) is an API-only admin surface
> by design (no UI provisioning screen; the packaged definitions are provisioned
> by callers, not by a frontend screen). It is not a "missing" capability.
> Managed-field mutation is blocked by `ManagedDashboardGuard`.

### Managed query (per-dashboard package query)

| Method | Path (relative to the host) | Gate | Response model | Class | Verified by |
|---|---|---|---|---|---|
| POST | `/api/v1/dashboards/{dashboard_id}/package-query` | authenticated | `DashboardPackageQueryResponse` | DQ | `tests/dashboard_packages/test_dashboard_query_api.py`, `tests/dashboard_packages/test_dashboard_query_snapshot.py`, `tests/dashboard_packages/test_dashboard_query_calculations.py`, `tests/dashboard_packages/test_dashboard_query_options.py`, `tests/dashboard_packages/test_agent_parity_scenarios.py` |

### Ingestion batches (managed, seven operations)

| Method | Path (relative to the host) | Gate | Response model | Class | Verified by |
|---|---|---|---|---|---|
| POST | `/api/v1/dashboards/{dashboard_id}/ingestion-batches` | service:ingestion-batch(edit) | `BatchStatus` | BO | `tests/dashboard_packages/test_batch_api.py`, `tests/dashboard_packages/test_agent_parity_scenarios.py` |
| GET | `/api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}` | service:ingestion-batch(view) | `BatchStatus` | SI | `tests/dashboard_packages/test_batch_api.py`, `tests/dashboard_packages/test_agent_parity_scenarios.py` |
| PUT | `/api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}/members/{member_id}` | service:ingestion-batch(edit) | `BatchStatus` | BO | `tests/dashboard_packages/test_batch_api.py`, `tests/dashboard_packages/test_batch_transport.py`, `tests/dashboard_packages/test_agent_parity_scenarios.py` |
| POST | `/api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}/finalize` | service:ingestion-batch(edit) | `BatchStatus` | BO | `tests/dashboard_packages/test_batch_api.py`, `tests/dashboard_packages/test_batch_preparation.py`, `tests/dashboard_packages/test_agent_parity_scenarios.py` |
| POST | `/api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}/load` | service:ingestion-batch(edit) | `BatchStatus` | BO | `tests/dashboard_packages/test_batch_api.py`, `tests/dashboard_packages/test_batch_publication.py`, `tests/dashboard_packages/test_batch_recovery.py`, `tests/dashboard_packages/test_agent_parity_scenarios.py` |
| POST | `/api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}/cancel` | service:ingestion-batch(edit) | `BatchStatus` | BO | `tests/dashboard_packages/test_batch_api.py`, `tests/dashboard_packages/test_agent_parity_scenarios.py` |
| DELETE | `/api/v1/dashboards/{dashboard_id}/data` | service:ingestion-batch(edit) | `BatchClearResult` | BO | `tests/dashboard_packages/test_batch_api.py`, `tests/dashboard_packages/test_agent_parity_scenarios.py` |

### Legacy upload and processing status

| Method | Path (relative to the host) | Gate | Response model | Class | Verified by |
|---|---|---|---|---|---|
| POST | `/api/v1/upload/{dashboard_id}` | authenticated | `UploadResponse` | BO | `tests/test_upload_api.py`, `tests/test_mime_validation.py`, `tests/test_e2e_upload.py` |
| GET | `/api/v1/upload/status/{task_id}` | authenticated | `ProcessingStatusResponse` | SI | `tests/test_data_worker.py`, `tests/test_upload_error_classification.py` |
| GET | `/api/v1/upload/result/{task_id}` | authenticated | `ProcessingResult` | SI | `tests/test_upload_error_classification.py` |

### Data read

| Method | Path (relative to the host) | Gate | Response model | Class | Verified by |
|---|---|---|---|---|---|
| GET | `/api/v1/data/aggregated` | authenticated | `AggregatedDataResponse` | DQ | `tests/test_data_endpoint.py`, `tests/test_aggregated_read_path.py`, `tests/test_filter_payload_bounds.py`, `tests/test_aggregate_row_caps.py` |

### Processing config

| Method | Path (relative to the host) | Gate | Response model | Class | Verified by |
|---|---|---|---|---|---|
| GET | `/api/v1/processing-configs/{dashboard_id}` | dashboard:view | `ProcessingConfigRead` | DQ | `tests/test_processing_config_boundary.py` |
| PUT | `/api/v1/processing-configs/{dashboard_id}` | dashboard:edit | `ProcessingConfigRead` | BO | `tests/test_processing_config_boundary.py` |
| DELETE | `/api/v1/processing-configs/{dashboard_id}` | dashboard:edit | — | BO | `tests/test_processing_config_boundary.py` |

### Processing logs

| Method | Path (relative to the host) | Gate | Response model | Class | Verified by |
|---|---|---|---|---|---|
| GET | `/api/v1/admin/logs/` | admin | `list[ProcessingLogRead]` | DQ | `tests/test_processing_logs.py` |
| GET | `/api/v1/admin/logs/{log_id}` | admin | `ProcessingLogRead` | DQ | `tests/test_processing_logs.py` |

### Client errors

| Method | Path (relative to the host) | Gate | Response model | Class | Verified by |
|---|---|---|---|---|---|
| POST | `/api/v1/client-errors` | anonymous (rate-limited) | — | SI | `tests/test_client_errors.py` |

### Health and root (inline application routes)

| Method | Path (relative to the host) | Gate | Response model | Class | Verified by |
|---|---|---|---|---|---|
| GET | `/health` | anonymous | — | SI | `tests/test_health.py` |
| GET | `/health/detailed` | admin | `dict[str, Any]` | SI | `tests/test_health.py` |
| GET | `/` | anonymous | `dict[str, str]` | SI | `tests/test_health.py` |

> All three inline routes are `APIRoute` objects and are documented in the
> OpenAPI schema (`/openapi.json` in non-production tiers) because they are
> registered with `@application.get` and carry the `health` tag. They are listed
> in the machine-readable companion exactly as the router-owned operations are.
> The SPA is mounted as a Starlette `Mount` (not an `APIRoute`) and is therefore
> outside this inventory; it is the client-side landing/catch-all, not an API
> capability.

## Design Annotations Required by the Audit

These two annotations are recorded so future audits do not misreport existing
design as a gap (migration plan validation §C.4).

- **MG-1 — API-only admin surfaces by design.** Package provisioning
  (`POST /api/v1/dashboards/packages/{package_key}/preview|apply`) and the global
  graphs CRUD (`/api/v1/graphs/...`) have no UI consumer. Their absence from the
  UI is deliberate; they are API-only admin surfaces, not missing capabilities.
- **MG-2 — admin user-creation path asymmetry.** Admin user creation lives at
  `POST /api/v1/users/`, shared with the user-management flow, while the other
  admin user operations live under `/api/v1/admin/users/{user_id}/*`. This is the
  existing routing design, recorded to preempt false gap findings.

## Test-Module Counts

Current counts (for cross-reference; corrected per the migration plan validation):

| Location | Count |
|---|---|
| `tests/test_*.py` (root) | 93 |
| `tests/dashboard_packages/test_*.py` | 24 (plus `conftest.py`, `query_fixtures.py`) |
| `tests/api/` | 1 |
| `tests/core/` | 1 |

## Machine-Readable Companion

[`.ai/context/api-inventory.json`](../../.ai/context/api-inventory.json) carries
the same operation set: `schema_version`, `generated_at`, `generator`, and an
`operations` array sorted by `(path, method)` for stable diffs. Each record holds
the raw path template (with the `/api/v1` prefix), HTTP method, tags, `auth`
classification, and `response_model` class name (or `null`).

## Maintenance

The JSON is generated, never hand-edited. Whenever a route is added, renamed, or
removed, regenerate it and commit the result; the drift guard
`tests/test_agent_entry_documentation.py` asserts that every mounted `APIRoute`
appears in the committed inventory and that every inventory entry corresponds to
a real route.

Generation runs inside the `test-app` container image because the Windows host
has no `libmagic` (importing `mkobi.app` fails on the host). The one-command
recipe, from the repository root after `.\Makefile.ps1 test-up`:

```powershell
# 1. Scratch the generator (never committed; the source is preserved below).
#    Path: .ai/tmp/gen_api_inventory.py
# 2. Run it inside a scratch container. The test-app service mounts the .ai tree
#    read-only at /app/.ai (decision D-5, docker/docker-compose.test.yml), so the
#    generator is reachable at /app/.ai/tmp/gen_api_inventory.py without a copy-in:
docker compose -p mkobi-test -f docker/docker-compose.test.yml run --rm --no-deps -d --name mkobi-gen-scratch test-app tail -f /dev/null
docker exec mkobi-gen-scratch python -c "import json,sys,logging; logging.disable(logging.CRITICAL); sys.path.insert(0,'/app'); exec(open('/app/.ai/tmp/gen_api_inventory.py').read().replace('if __name__','if False and __name__')); print(json.dumps(collect(), indent=2, sort_keys=True))" > .ai\tmp\api-inventory.raw.json
# 3. Wrap the raw operation array with the schema_version / generated_at /
#    generator metadata and write .ai/context/api-inventory.json.
docker rm -f mkobi-gen-scratch
```

The generator itself sets `ENV=development` and `JWT__SECRET_KEY` (the same
in-process recipe [`tests/test_openapi.py`](../../tests/test_openapi.py) uses:
`clear_config_cache()` then `create_app()`), walks `app.routes` for `APIRoute`
objects, classifies each operation's authorization from the resolved
`route.dependant` graph (the technique
[`tests/test_dashboard_scope_access_sweep.py`](../../tests/test_dashboard_scope_access_sweep.py)
uses), reads the Pydantic `response_model`, and emits the operation list sorted
by `(path, method)`. Two consecutive runs produce byte-identical output.

## Related Docs

- [Swagger UI guide](swagger.md) — the interactive OpenAPI surface per tier.
- [Error handling guide](error-handling-guide.md) — RFC 7807 error contracts.
- [Agent verification playbook](agent-verification-playbook.md) — the executable
  recipes for calling each capability end-to-end without a browser.
- [Testing](../06-backend/testing.md) — the browserless verification tiers and
  per-run test databases.
- [Access control](../08-security/access-control.md) — the authorization model
  behind the gates above.
