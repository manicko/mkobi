---
phase: 03-db-concurrency
source_plan: .ai/audit/99-validation/03-db-concurrency-validated-findings.md
source_head: eba2348
verified_head: 6a8b52a
verified_at: 2026-10-24
author: auditor
authority: overrides every stale line anchor in the source plan
---

# `{code_context}` — Phase 03: DB Concurrency (Step 0)

> Authoritative code context for phase-03 remediation. Where the source plan and this report
> disagree, **this report wins**. The source plan is never edited.

## HEAD Identity

| Field | Value |
|---|---|
| **Commit SHA** | `6a8b52a` (branch `feat/react`) |
| **Date verified** | 2026-10-24 |
| **Source plan** | `.ai/audit/99-validation/03-db-concurrency-validated-findings.md` |
| **Diff `eba2348` → `6a8b52a` (Python)** | Only `api/deps.py` (user-fetch refactor), `api/routes/data.py`, `api/routes/processing_logs.py` changed. **None of the 12 TXN anchors are in these files.** |

## Per-Finding Table

| ID | Sev | Still present? | Definition (one line) | Current anchor (symbols) |
|---|---|---|---|---|
| **TXN-101** | CRITICAL | **PRESENT** | `approve_registration_request` documented as one transaction over three writes; `create_user` commits on its own, splitting the boundary. | `services/auth_service.py::AuthService.approve_registration_request`, `::register_user`, `::create_user`; `interfaces/service_interfaces.py::IAuthService.approve_registration_request`; `docs/04-admin/admin-api.md` |
| **TXN-102** | HIGH | **PRESENT** | `ProcessingConfigService.upsert`/`.delete` never commit; `get_db_dependency` is commit-free → PUT/DELETE discard writes while returning success. | `services/processing_config_service.py::upsert`,`::delete`, interface aliases `create_processing_config`/`update_processing_config`/`delete_processing_config`; `api/routes/processing_configs.py` PUT/DELETE handlers; `api/deps.py::get_db_dependency` |
| **TXN-103** | MEDIUM | **PRESENT** | Duplicate `dashboards.name` surfaces as 500 `INTERNAL_ERROR`; route has no `IntegrityError` arm. | `api/routes/dashboards_crud.py::create_dashboard_endpoint`; `services/dashboard_service.py::create_dashboard` (instance method); `db/repositories/dashboard_repo.py::create` (flush) |
| **TXN-104** | MEDIUM | **PRESENT** | Last-admin guard is read-then-act with no lock; two concurrent admin deletions can leave zero admins. | `services/user_service.py::delete_user` (guard inline); `db/repositories/user_repo.py::get_all` (no lock); zero `with_for_update` in `src/` |
| **TXN-105** | MEDIUM | **PRESENT** | `recreate_test_database` releases its per-name advisory lock before `_apply_migrations`. | `db/starter.py::DatabaseStarter.recreate_test_database`, `::_apply_migrations`; `db/migration_lock.py::MIGRATION_ADVISORY_LOCK_KEY`; `alembic/env.py` |
| **TXN-106** | LOW | **PRESENT** | `cleanup_old_logs` raw interpolated DELETE at boot (wired) vs a correct layered implementation that nothing calls. | `db/starter.py::cleanup_old_logs`; `services/processing_log_service.py::cleanup_old_logs`; `db/repositories/processing_log_repo.py::delete_old_logs` |
| **TXN-107** | LOW | **PRESENT** | RQ submission client inherits redis-py 8.0.0 default transport (~59 s) instead of the project's pinned bound. | `core/task_queue.py::get_rq_queue`; `core/redis_client.py::_NO_RETRY`, `::get_redis_client`, `::get_async_redis_client`; `rq_worker_wrapper.py` (3 `Redis.from_url`); `docs/SPEC.md` HO-9 row |
| **TXN-108** | LOW | **PRESENT (doc)** | `health-api.md` documents a short-lived Redis client; code pings the process-wide shared cached one. | `docs/05-health/health-api.md` (2 sites); `app.py::detailed_health_check` (Redis probe) |
| **TXN-109** | LOW | **PRESENT (doc)** | `architecture.md` describes the orphan sweep as boot-only; it runs on the periodic reconciler loop. | `docs/06-backend/architecture.md` (2 sites); `workers/data_worker.py::mark_orphaned_uploaded_logs_failed` call; `docs/03-processing/file-cleanup.md` (already correct) |
| **TXN-110** | LOW | **PRESENT** | Admin bootstrap reaches for the application sessionmaker, not the starter engine. | `db/starter.py::DatabaseStarter.ensure_admin_user` (uses `get_async_sessionlocal()`; raw `INSERT … ON CONFLICT`); `docs/06-backend/architecture.md` cold-start rationale |
| **TXN-111** | LOW | **PRESENT** | `core/base_repository.py` is a 204-line generic repository with no importer. | `core/base_repository.py::BaseRepository`; contrast `db/repositories/dashboard_repo.py` (per-method `db`) |
| **TXN-112** | LOW | **PRESENT** | `FilterService.create_filter` has no transaction owner and no production caller. | `services/filter_service.py::create_filter`; `api/routes/filters.py` (placeholder); `interfaces/__init__.py::IFilterService`; `api/deps.py::get_filter_service` |

**All 12 findings remain present at `6a8b52a`.** No finding was fixed by work since `eba2348`.

### Report corrections (already recorded by validation; carry into tasks)

- **TXN-103**: `create_dashboard` is an **instance method** (`dashboard_service.py`), not `@staticmethod` as the report claimed. The route `dashboards_crud.py::create_dashboard_endpoint` does contain its own `await db.commit()` and a broad `except Exception → INTERNAL_ERROR` with no `IntegrityError` arm.
- **TXN-110**: the report's quoted transcript (`get_by_username`, `_create_admin_user`) is **stale** — `get_by_username` does not exist; the real code is raw `INSERT … ON CONFLICT (email) DO NOTHING`. Re-derive from the tree; do not copy the transient code.
- **TXN-112**: `tests/test_filters.py` does **not** exist; the blanket "no commit anywhere in filter_service.py" is false (`update_filter`/`delete_filter` do commit). `routes/filters.py` is a **deliberate placeholder**, not dead code. Callers: `tests/test_services_integration.py::TestFilterServiceIntegration`, `tests/test_deps.py`.
- **TXN-107**: `task_queue.py:86-88` anchor is imprecise (a docstring), but the conclusion stands.

## Execution-Readiness Re-check

| ID | Ready? | Precondition |
|---|---|---|
| TXN-101 | **BLOCKED** | Needs explicit ownership ruling vs `.ai/tasks/B1-txn-001-transaction-ownership.yaml` ("Do not touch AuthService") + deliberate update of two auth tests encoding the two-commit shape. |
| TXN-102 | Ready | Strengthen `test_services_integration.py::test_create_config_with_db`; verify via fresh-session re-read. |
| TXN-103 | Ready | Add `IntegrityError` arm (mirror `routes/graphs.py`); must NOT add a name pre-check (`layout_service.py` ruling). |
| TXN-104 | Ready | `SELECT … FOR UPDATE` in the repository layer (new precedent; no `with_for_update` exists). |
| TXN-105 | Ready | Re-read `tests/test_starter.py` engine-order assertion first. |
| TXN-106 | Ready | Delete dead path + de-duplicate predicate; add a test for the survivor. |
| TXN-107 | Ready | Attach to HO-9; add transport bounds to `get_rq_queue`. |
| TXN-108 | Ready | Doc-only, both `health-api.md` sites. |
| TXN-109 | Ready | Doc-only, both `architecture.md` sites. |
| TXN-110 | Ready | Doc-only; do not re-point the bootstrap. |
| TXN-111 | Ready | Delete `core/base_repository.py`. |
| TXN-112 | Ready | Reconcile `IFilterService` deliberately; keep `routes/filters.py`; correct the test-path reference. |

## Discrepancies & Risks

1. **TXN-101 is gated three ways** — the `B1:609` scope rule, the two tests that encode the two-commit shape as intended, and the parallel-agent cap. Widening the boundary in `register_user` alone would break `POST /auth/register` and `UserService.create_user`. The suppression must be scoped to the approval path.
2. **`get_db_dependency` is commit-free by contract** (`api/deps.py`) — repository/service ownership is the pattern; fixes must add commits in the service layer, not the route (except TXN-103's classification arm).
3. **TXN-103 route already commits** on an aborted transaction — the fix is classification, not commit ownership.
4. **Zero `with_for_update` precedent** in `src/` — TXN-104 sets a new pattern that must live in the repository layer.
5. **TXN-106's survivor choice matters** — the layered implementation opens its own session via `get_session()` (application engine), which the architecture says startup must avoid; de-duplicate deliberately.
6. **Doc-only findings (TXN-108, 109, 110)** are three independent, cheap edits; none touch code.

## Blocking Owner Questions (resolved to recommended option)

| # | Finding | Question | **Selected (recommended)** |
|---|---|---|---|
| 1 | TXN-101 | Ownership ruling vs `B1:609` | **Grant a scoped exception.** Suppress the nested commit in `approve_registration_request` via an explicit flag; keep `register_user`'s commit for `POST /auth/register`. Update the two tests to single-commit approval semantics. |
| 2 | TXN-104 | Lock mechanism | **`SELECT … FOR UPDATE`** over the admin rows in the repository layer (new precedent). |
| 3 | TXN-106 | Which retention path survives | **Keep the wired startup path**, delete the unreachable service/repo path, de-duplicate the predicate, add a test. Do not wire the service (app-engine at startup). |
| 4 | TXN-107 | Close independently or with HO-9 | **Attach to HO-9** — fix `get_rq_queue` transport bounds now as part of closing the hand-over. |
| 5 | TXN-111 | Delete or keep `base_repository.py` | **Delete** — no importer; contradicts the live per-method-`db` convention. |
| 6 | TXN-112 | Reconcile direction | **Keep `IFilterService` + the placeholder module; add commit ownership to `create_filter`** (same shape as TXN-102) so the write method is correct if ever mounted. |

## Test-Coverage Notes

| ID | Test file | Current coverage | Required change |
|---|---|---|---|
| TXN-101 | `tests/test_auth_service.py` | two tests encode the two-commit shape as intended | rewrite to single-commit approval semantics |
| TXN-102 | `tests/test_services_integration.py` | `test_create_config_with_db` cannot detect a discarded write | strengthen to fresh-session re-read |
| TXN-103 | `tests/test_dashboards_api.py` | covers only 201/403 | add duplicate-name → 409 test for `POST /api/v1/dashboards/` |
| TXN-104 | — | none | add a concurrent two-deletion test asserting ≥1 admin survives |
| TXN-105 | `tests/test_starter.py` | asserts grant engine is 2nd engine | re-read before fix; keep assertion |
| TXN-106 | — | none | add a test for the surviving retention path |
| TXN-107 | — | none | add a transport-bound test for `get_rq_queue` |
| TXN-108/109/110 | — | doc-only | none |
| TXN-111 | — | none | deletion is safe |
| TXN-112 | `tests/test_services_integration.py::TestFilterServiceIntegration` | asserts returned fields only | add durability assertion if commit is added |

## Semantic Anchors

- **TXN-101**: `AuthService.approve_registration_request`, `AuthService.register_user`, `AuthService.create_user`, `IAuthService` contract; `docs/04-admin/admin-api.md`.
- **TXN-102**: `ProcessingConfigService.upsert`, `.delete`, interface aliases; `api/routes/processing_configs.py` handlers; `api/deps.py::get_db_dependency`.
- **TXN-103**: `api/routes/dashboards_crud.py::create_dashboard_endpoint`; mirror `api/routes/graphs.py`; `services/layout_service.py` (no-pre-check ruling).
- **TXN-104**: `UserService.delete_user`; `UserRepository.get_all`; architecture repository-layer rule.
- **TXN-105**: `DatabaseStarter.recreate_test_database`, `._apply_migrations`; `db/test_database_lock.py`.
- **TXN-106**: `DatabaseStarter.cleanup_old_logs`; `ProcessingLogService.cleanup_old_logs`; `ProcessingLogRepository.delete_old_logs`.
- **TXN-107**: `core/task_queue.py::get_rq_queue`; `core/redis_client.py::_NO_RETRY`; `config.py::RedisSettings`; `docs/SPEC.md` HO-9.
- **TXN-108**: `docs/05-health/health-api.md`; `app.py::detailed_health_check`.
- **TXN-109**: `docs/06-backend/architecture.md`; `workers/data_worker.py`.
- **TXN-110**: `DatabaseStarter.ensure_admin_user`; `docs/06-backend/architecture.md`.
- **TXN-111**: `core/base_repository.py`.
- **TXN-112**: `services/filter_service.py::create_filter`; `api/routes/filters.py`; `interfaces/__init__.py::IFilterService`; `api/deps.py::get_filter_service`.
