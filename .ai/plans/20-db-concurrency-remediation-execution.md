---
audit_phase: 03-db-concurrency
source_plan: .ai/audit/99-validation/03-db-concurrency-validated-findings.md
code_context: .ai/plans/_code-context/20-db-concurrency-code-context.md
code_context_authority: verified at HEAD 6a8b52a; overrides every stale line anchor in the source plan
source_head: eba2348
findings_discharged: TXN-101 … TXN-112 (12 validated findings)
blocks: 9
status: complete
outcome: PASS (final validator, 2026-10-24)
---

# Phase 03 — DB Concurrency: Remediation Execution Plan

- **Status:** **COMPLETE — PASS.** All nine blocks landed and validated; doc pass committed.
- **Commits:** T3-1 `fe5a62c` · T3-2 `8d1c6c2` · T3-3 `b6a9215` · T3-4 `17313ff` · T3-5 `b7557fe` · T3-6 `594f4dc` · T3-7 `a08f5b6` · T3-8 `dd639d8` · T3-9 `39b71d9` (+doc `123d434`) · docs `17dc584`.
- **Final gates:** `test` 1709 passed · `lint` clean · `typecheck` clean.
- **Deviation accepted:** T3-4 moved the schema-grant block under the recreate lock (required so the migration, run as `mkobi_app`, can create `alembic_version`); T3-6 declared a sync `_NO_RETRY` (the `redis_client` singleton is an async `Retry`, invalid for the sync RQ client).
- **Residual (out of phase-03 scope, untracked):** `src/mkobi/core/redis_client.py::get_redis_client` (sync factory) passes the **async** `_NO_RETRY` to a sync `redis.Redis`, so a sync command's failure path returns a coroutine + `RuntimeWarning` instead of raising. Real, active; not covered by any TXN finding or HO-9. Fixed in a follow-up (see §(h)).
- **Written:** 2026-10-24 · **Source plan HEAD:** `eba2348` · **Verified HEAD:** `6a8b52a`.
- **Source of truth:** `.ai/audit/99-validation/03-db-concurrency-validated-findings.md`.
- **Code context:** `.ai/plans/_code-context/20-db-concurrency-code-context.md`.
- **Read-only inputs:** everything under `.ai/audit/**`. **No audit file is edited.**
- **Scope rule:** every target is a **symbol, module, class, function, method, config key or file — never a line number.**

---

## (a) Owner decisions (pre-selected, recommended options)

All six owner questions from the code context are resolved to the recommended option:

| # | Finding | Selected option |
|---|---|---|
| 1 | TXN-101 | Grant a scoped exception vs `B1:609`; suppress the nested commit in `approve_registration_request` via an explicit flag; keep `register_user`'s commit for `POST /auth/register`; update the two auth tests to single-commit approval semantics. |
| 2 | TXN-104 | `SELECT … FOR UPDATE` over the admin rows in the repository layer. |
| 3 | TXN-106 | Keep the wired startup path; delete the unreachable service/repo path; de-duplicate the predicate; add a test. |
| 4 | TXN-107 | Attach to HO-9; fix `get_rq_queue` transport bounds now. |
| 5 | TXN-111 | Delete `core/base_repository.py`. |
| 6 | TXN-112 | Keep `IFilterService` + the placeholder module; add commit ownership to `create_filter`. |

---

## (b) Execution DAG

```
T3-1  TXN-102  processing-config commits            (services/processing_config_service.py, routes, tests)
T3-2  TXN-103  dashboard duplicate → 409            (api/routes/dashboards_crud.py, tests)
T3-3  TXN-104  last-admin lock                      (services/user_service.py, db/repositories/user_repo.py, tests)
T3-4  TXN-105  recreate-lock lifetime               (db/starter.py, tests)   ─┐ serialized: both touch
T3-5  TXN-106  retention de-duplication             (db/starter.py, services/, db/repositories/) ─┘ db/starter.py
T3-6  TXN-107  RQ transport bounds                  (core/task_queue.py, tests)
T3-7  TXN-111 + TXN-112  dead code + filter commit  (core/base_repository.py, services/filter_service.py, tests)
T3-8  TXN-108 + 109 + 110  doc-only                 (docs/05-health, docs/06-backend, docs/03-processing)
T3-9  TXN-101  approval transaction boundary        (services/auth_service.py, tests)  [CRITICAL, gated]
```

**Edges:**

1. **`T3-4 → T3-5`** (hard): both edit `db/starter.py`; serialize to avoid conflict.
2. **`T3-9` (TXN-101) last** — the CRITICAL, gated block. It is independent of the rest, but it carries the highest review burden; landing it last keeps earlier blocks reviewable and avoids holding a CRITICAL edit open while other `db/starter.py`/service work proceeds.
3. **`T3-1, T3-2, T3-3, T3-6, T3-7, T3-8`** are mutually independent (disjoint files) but all run through **one Implementor at a time** (rules cap). Linear order: `T3-1 → T3-2 → T3-3 → T3-4 → T3-5 → T3-6 → T3-7 → T3-8 → T3-9`.
4. **TXN-102 (T3-1) before TXN-112 (T3-7)** (soft): both are the same "service write has no transaction owner" shape; do the live-endpoint one first so the pattern is settled, then apply it to the unmounted `create_filter`.

---

## (c) Block definitions

### T3-1 — Processing-config writes must persist (TXN-102, HIGH)

- **Semantic scope:** `services/processing_config_service.py` (`upsert`, `delete`, the three interface aliases); optionally verify `api/routes/processing_configs.py` needs no change; `tests/test_services_integration.py`.
- **Change:** add `await db.commit()` to `upsert` and `delete` (the service owns the unit of work, matching `UserService.delete_user`). The three aliases inherit it.
- **Tests:** strengthen `test_create_config_with_db` (and add an upsert/delete durability test) to read the row back from a **fresh session**.
- **Roles:** Implementor + Validator (the report's first HIGH; the write path is live and admin-scoped).
- **Acceptance:** a PUT persists and is visible from a fresh session; a DELETE removes the row durably; the strengthened test fails if the commit is removed.

### T3-2 — Duplicate dashboard name → 409 (TXN-103, MEDIUM)

- **Semantic scope:** `api/routes/dashboards_crud.py::create_dashboard_endpoint`; mirror `api/routes/graphs.py`'s `IntegrityError` arm.
- **Change:** add `except IntegrityError` → `AppException(code=ErrorCode.DUPLICATE_RESOURCE)` (with rollback). **Do NOT add a name pre-check** (per `layout_service.py` ruling: classification at flush is the atomic pattern).
- **Tests:** add a duplicate-name → 409 test for `POST /api/v1/dashboards/`.
- **Roles:** Implementor + Validator.
- **Acceptance:** duplicate name returns 409 `DUPLICATE_RESOURCE`, not 500; no pre-check added.

### T3-3 — Last-admin deletion race (TXN-104, MEDIUM)

- **Semantic scope:** `db/repositories/user_repo.py` (add a locked admin-count/select), `services/user_service.py::delete_user` (use the locked read).
- **Change:** `SELECT … FOR UPDATE` over the admin rows in the repository layer so the count-then-delete is serialized. New precedent — keep it in the repository, not the service.
- **Tests:** a concurrent two-deletion test asserting ≥1 admin survives.
- **Roles:** Implementor + Validator.
- **Acceptance:** two concurrent admin deletions cannot leave zero admins; lock lives in the repository layer.

### T3-4 — Recreate lock lifetime (TXN-105, MEDIUM, test-tier)

- **Semantic scope:** `db/starter.py::recreate_test_database` (hold the recreate lock across `_apply_migrations`).
- **Change:** move `_apply_migrations` inside the guarded region so the per-name recreate lock is held until the migration completes.
- **Tests:** re-read `tests/test_starter.py` engine-order assertion first; keep it valid.
- **Roles:** Implementor + Validator.
- **Acceptance:** the recreate lock is held across `_apply_migrations`; engine-order test still passes.

### T3-5 — Retention de-duplication (TXN-106, LOW)

- **Semantic scope:** `db/starter.py::cleanup_old_logs` (wired), `services/processing_log_service.py::cleanup_old_logs` (dead), `db/repositories/processing_log_repo.py::delete_old_logs`, `interfaces/repository_interfaces.py`.
- **Change:** keep the wired startup path; delete the unreachable service/repo path; de-duplicate the predicate; ensure the surviving path does not interpolate and handles null `finished_at` per policy. Add a test for the survivor.
- **Roles:** Implementor + Validator.
- **Acceptance:** one retention implementation; a test covers it; no interpolation vulnerability.

### T3-6 — RQ transport bounds (TXN-107, LOW, HO-9)

- **Semantic scope:** `core/task_queue.py::get_rq_queue` (add `socket_timeout`, `socket_connect_timeout`, `_NO_RETRY`); reference `core/redis_client.py`.
- **Change:** pass the project's pinned transport bounds to the RQ client, matching the health/rate-limit factories.
- **Tests:** a test asserting `get_rq_queue`'s connection carries the project's timeout/retry policy.
- **Roles:** Implementor + Validator.
- **Acceptance:** the RQ client carries the pinned bounds; HO-9 note updated if needed.

### T3-7 — Dead code + filter commit ownership (TXN-111, TXN-112, LOW)

- **Semantic scope:** delete `core/base_repository.py`; `services/filter_service.py::create_filter` (add commit); keep `api/routes/filters.py` placeholder and `IFilterService`.
- **Change:** delete the unused generic repository; add `await db.commit()` to `create_filter` so the write has an owner (same shape as TXN-102).
- **Tests:** extend `TestFilterServiceIntegration` with a durability assertion if a commit is added.
- **Roles:** Implementor + Validator.
- **Acceptance:** `base_repository.py` gone with no broken import; `create_filter` commits; placeholder module retained.

### T3-8 — Documentation corrections (TXN-108, TXN-109, TXN-110, LOW)

- **Semantic scope:** `docs/05-health/health-api.md` (2 sites); `docs/06-backend/architecture.md` (2 sites + the cold-start rationale note for TXN-110).
- **Change:** describe the shared cached Redis client; describe the orphan sweep as periodic; record the admin-bootstrap application-engine exception explicitly.
- **Roles:** Implementor (doc-light) — docs-specialist at the phase doc pass.
- **Acceptance:** the three docs match the code; no code change.

### T3-9 — Approval transaction boundary (TXN-101, CRITICAL, gated)

- **Semantic scope:** `services/auth_service.py` (`approve_registration_request`, `register_user`, `create_user`), `interfaces/service_interfaces.py::IAuthService` docstring, `docs/04-admin/admin-api.md`, `tests/test_auth_service.py`.
- **Change:** suppress the nested commit in the approval path only (explicit flag threaded from `approve_registration_request` → `create_user` → `register_user`), so the whole three-row write commits once, before the Redis store. `register_user` keeps its own commit for `POST /auth/register` and `UserService.create_user`. Update the IAuthService docstring to match.
- **Tests:** rewrite the two tests that encode the two-commit shape to assert single-commit approval semantics (nothing durable until the final commit; the Redis store is called after the commit).
- **Roles:** Implementor + Validator (**mandatory** — CRITICAL, changes an interrupted-approval account state).
- **Rollout:** the direction of change is strictly better (nothing committed rather than half-committed). No published contract changes.
- **Acceptance:** a fault between the writes leaves NO durable row (not a partial one); the Redis store is called only after the single commit; the two tests assert single-commit semantics; both `POST /auth/register` and `UserService.create_user` still commit for themselves.

---

## (d) Agent-role summary

| Block | Investigator | Validator | Implementor |
|---|---|---|---|
| T3-1 (TXN-102 HIGH) | — | yes | 1 |
| T3-2 (TXN-103) | — | yes | 1 |
| T3-3 (TXN-104) | — | yes | 1 |
| T3-4 (TXN-105) | — | yes | 1 |
| T3-5 (TXN-106) | — | yes | 1 |
| T3-6 (TXN-107) | — | yes | 1 |
| T3-7 (TXN-111/112) | — | yes | 1 |
| T3-8 (docs) | — | — | 1 (docs) |
| T3-9 (TXN-101 CRITICAL) | — | **yes (mandatory)** | 1 |

Auditor already used for the global Step-0 code context. No Researcher needed — every fix is specified and the owner decisions are made.

---

## (e) Rollout safety

- **TXN-103** tightens an already-declared response (`500` → `409`), matching `graphs.py`/`layouts.py`. Rollback is a source revert.
- **TXN-101** changes which account state an interrupted approval leaves behind (nothing committed rather than half). No published contract change.
- No block touches a schema; no Alembic migration; no database rollback involved anywhere in this phase.
- **TXN-104** introduces a new `FOR UPDATE` precedent — keep it in the repository layer per the architecture rule.

---

## (f) Per-finding disposition ledger

| Finding | Sev | Block | Disposition |
|---|---|---|---|
| TXN-101 | CRITICAL | T3-9 | widen the approval boundary; update the two encoding tests |
| TXN-102 | HIGH | T3-1 | add service-level commits to `upsert`/`delete`; strengthen test |
| TXN-103 | MEDIUM | T3-2 | add `IntegrityError` → 409 arm; no pre-check |
| TXN-104 | MEDIUM | T3-3 | `SELECT … FOR UPDATE` in the repository |
| TXN-105 | MEDIUM | T3-4 | hold the recreate lock across `_apply_migrations` |
| TXN-106 | LOW | T3-5 | keep wired path; delete dead path; de-duplicate |
| TXN-107 | LOW | T3-6 | pinned transport bounds on the RQ client (HO-9) |
| TXN-108 | LOW | T3-8 | doc: shared cached Redis client |
| TXN-109 | LOW | T3-8 | doc: periodic orphan sweep |
| TXN-110 | LOW | T3-8 | doc: admin-bootstrap engine exception |
| TXN-111 | LOW | T3-7 | delete `core/base_repository.py` |
| TXN-112 | LOW | T3-7 | commit ownership for `create_filter`; keep placeholder |

---

## (g) Definition of done

1. All twelve `TXN-*` findings discharged per §(f).
2. Each block implemented, locally validated, committed **separately** with a conventional message.
3. Documentation updated per `docs/00-overview/doc-maintenance-rules.md`, committed separately.
4. Final independent validation passed.

---

## (h) Out-of-scope residual — `redis_client.py` sync/async Retry mismatch

Found during T3-6 / final validation; **not** a phase-03 finding and **not** covered by HO-9.

- **Location:** `src/mkobi/core/redis_client.py` — `get_redis_client()` (sync factory) passes the module-level `_NO_RETRY` (an `redis.asyncio.retry.Retry`) to a synchronous `redis.Redis`, so a sync command's error path returns an un-awaited coroutine and emits `RuntimeWarning: coroutine 'Retry.call_with_retry' was never awaited` instead of raising.
- **Reality:** reproduced in the test image (redis-py 8.0.0). The happy path is unaffected (the retry wrapper is only entered on a retryable error); the failure path is broken.
- **Disposition:** fixed in follow-up commit `0a08b7e` (`fix(redis): use a synchronous retry pin for the sync client`), splitting the retry pin into sync/async counterparts and keeping the async factory unchanged. Not part of phase-03's TXN findings.
