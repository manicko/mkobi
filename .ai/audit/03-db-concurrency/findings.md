---
phase: "03"
phase_name: "db-concurrency"
id_prefix: "TXN"
mode: "problems-only"
report_status: "draft"
severity_taxonomy: ".kilo/commands/audit/phases/03-audit-db-concurrency.md#severity-taxonomy"
code_ref: "d7ff8516"
---

# Audit Findings — Transaction & Concurrency Semantics

## Summary

Five problems were found in how the system lets several users and several processes share one database. One is high severity: the check that stops the last administrator from being deleted loads every administrator's entire stored data set before it decides, while holding row locks that the database is given no deadline to break, so on a populated system a second administrator can wait forever and the process can run out of memory. The others concern two administrators' decisions on one signup request that can silently overwrite each other, a dashboard read that consumes two database connections where one is held idle for the whole calculation, a duplicate signup answered as a server fault, and a scheduled cleanup whose "only one runner" guarantee lapses while a long run is still working. The broadest business consequence is that concurrent operators and concurrent signups can produce an outcome that neither the audit trail nor the response explains.

## Scope

**Examined:** how every process reaches the store and what each checkout costs (`src/mkobi/db/session.py`, `db/starter.py`, `db/advisory_lock.py`, `db/migration_lock.py`, `db/test_database_lock.py`); who opens and ends each unit of work (`api/deps.py`, `services/*.py`, `api/routes/*.py`); multi-row and multi-resource writes in the repository and service layers (`db/repositories/*.py`, `data/storage/manager.py`); the exclusion inventory and the background/one-shot operations (`workers/data_worker.py`, `workers/ingestion_batch_worker.py`, `services/ingestion_batch_reconciliation.py`, `core/reconciler_lease.py`, `core/task_queue.py`); the ordered startup schema and reference-data steps (`db/starter.py`, `db/dev_seeders.py`, `db/seeders/test_media_dash.py`, `alembic/env.py`, `alembic/versions/`); and the concurrency, transaction and pool sections of `docs/06-backend/architecture.md`, `docs/02-dashboards/dashboards-managed-query-api.md` and `docs/04-admin/admin-api.md`.

**Tools:** `rg`, `git grep`, `docker compose` (test stack, PostgreSQL 19), `docker run` of the project test image with this tree's `src/` and `alembic/` mounted, `alembic upgrade head`, and two throwaway probe scripts executed inside that image against a dedicated migrated database that was dropped afterwards.

**Not verified:** a live multi-replica deployment; a real HTTP request for the package-query double-checkout (TXN-203 is derived from the dependency graph, not observed on the wire); any production data volume; broker (Redis) behaviour; the connection-pool ceiling and its PostgreSQL `max_connections` relation (phase 11); the managed-query connection-ownership machinery under cancellation (only inspected); `ruff`, `mypy` and the test suites (other phases). No finding rests on a runtime observation that was not performed; each finding's `Checked:` field states the method.

## Distribution

| Severity | Count |
|---|---|
| CRITICAL | 0 |
| HIGH | 1 |
| MEDIUM | 2 |
| LOW | 2 |

## Findings

| ID | Severity | Anchor | Title |
|---|---|---|---|
| TXN-201 | HIGH | `src/mkobi/db/repositories/user_repo.py::UserRepository.get_admins_for_update` | Last-admin guard loads the whole retained data volume under unbounded row locks |
| TXN-202 | MEDIUM | `src/mkobi/db/repositories/registration_request_repo.py::RegistrationRequestRepository.update_status` | A registration decision is written by id without re-asserting the pending state |
| TXN-203 | MEDIUM | `src/mkobi/services/dashboard_query_service.py::DashboardQueryService._run_snapshot` | A managed query holds two pooled connections for its whole budget, one idle in transaction |
| TXN-204 | LOW | `src/mkobi/db/repositories/registration_request_repo.py::RegistrationRequestRepository.create` | A concurrent duplicate signup is answered as an internal fault by the unique index |
| TXN-205 | LOW | `src/mkobi/workers/data_worker.py::start_stale_processing_cleanup_task` | The reconciler lease is not renewed during a tick, so single-sweeper lapses mid-run |

#### TXN-201 — [HIGH] Last-admin guard loads the whole retained data volume under unbounded row locks

**Anchor:** `src/mkobi/db/repositories/user_repo.py::UserRepository.get_admins_for_update`
**Anchor:** `src/mkobi/db/repositories/user_repo.py::UserRepository.get_all`
**Anchor:** `src/mkobi/db/repositories/user_repo.py::UserRepository.delete`
**Anchor:** `src/mkobi/services/user_service.py::_check_admin_deletion_allowed`
**Disambiguator:** `"with_for_update"`
**Checked:** ran
**Why this band:** taxonomy HIGH covers availability loss and store work serialised behind an unbounded resource. It is not CRITICAL: the guard's decision is correct and no row is lost; the defect is the cost and the duration of the lock it takes. It is not MEDIUM: the added work scales with retained aggregate volume (measured at ~352 MiB of extra resident memory for 120,000 stored rows), it runs inside the `FOR UPDATE` transaction so the row locks are held for that whole time, and nothing on this path installs a `lock_timeout`, so a second deleter's wait has no bound.
**Problem:** `delete_user` calls `_check_admin_deletion_allowed`, which reads the *whole* user table and then the admin rows `FOR UPDATE`; both reads use a plain `select(User)` with the mapper's eager `lazy="selectin"` defaults, so SQLAlchemy fans out into every user relationship and, through `User.dashboards`, into each dashboard's own eager tree. The user repository already owns the fix (`_identity_select()` with `raiseload("*")`) and applies it to `get`, `get_by_email` and `get_with_hash`, but not to `get_all`, `get_admins_for_update` or `delete`, which are exactly the reads the deletion path uses. The result is 14 statements for one guard call, including two full `aggregated_data` loads, while `SELECT … FOR UPDATE` holds every admin row. The repository's own docstring promises the opposite — it says the `FOR UPDATE` "locks every admin row … so a concurrent last-admin deletion serializes behind this read" — and `docs/04-admin/admin-api.md` presents the guard as one locked read of the admin set, which materially understates what the transaction holds.
**Repro:** in the project test image, against a dedicated migrated database, with `src/` mounted from this tree:
1. create two admin users, each owning a dashboard with two graphs and 30,000 aggregate rows per graph (120,000 rows total);
2. instrument `before_cursor_execute`, then call `UserRepository().get_admins_for_update(db)` inside a transaction whose `lock_timeout` is 5,000 ms;
3. read `resource.getrusage(RUSAGE_SELF).ru_maxrss` immediately before and after the call.
Observed: `admins_locked 2`, `statements_during_get_admins_for_update 14`, `maxrss_delta_kib 359856`; the statement list includes `SELECT … FROM users WHERE users.role …`, the `dashboards` and `dashboard_access` selectin loads, `processing_logs`, `dashboard_filter_values`, `processing_configs`, `filters`, `graphs`, and **two** `aggregated_data` loads.
**Impact:** an administrator deleting an administrator holds `FOR UPDATE` locks for a data-volume-dependent time and can allocate hundreds of megabytes in one request. A second administrator deleting an administrator meanwhile blocks on those locks with no database-side deadline and no application-side cutoff, so the request can hang indefinitely (the client may time out; the connection and lock do not). On a deployment with a 1 GiB cgroup limit the load is an out-of-memory candidate for the worker serving the request. The last-admin invariant itself still holds; what fails is the cost at which it is enforced.
**Root cause:** the `_identity_select`/`raiseload` discipline was added to the identity reads of the same repository but not to the two reads that back the last-admin guard, and the guard's transaction installs no wait bound because it was written for a one-row check.
**Fix:** give `UserRepository.get_admins_for_update`, `get_all` and `delete` the same `_identity_select()` (or `.options(raiseload("*"))`) the identity reads use — the guard consumes only `len()` and the callers only `role`/`email` — and install a transaction-local `lock_timeout` on the admin-deletion path (reuse `set_config(…, true)` as `services/ingestion_batch_service.py::install_timeouts` does) so a queued deleter fails boundedly instead of waiting forever.
**Verify:** new test needed: `test_last_admin_guard_reads_only_the_users_table`
**Related:** TXN-202; `tests/test_user_service.py::test_concurrent_admin_deletions_leave_one_admin` asserts the guard's correctness and must stay green.

**Evidence — statements and memory cost of one guard read (`get_admins_for_update`)** *(supports: "14 statements, two aggregate loads, ~352 MiB for 120k rows, lock held throughout")*:
```text
aggregate_rows 120000
admins_locked 2
statements_during_get_admins_for_update 14
STMT SELECT set_config('lock_timeout', '5000ms', true)
STMT SELECT users.id, users.email, users.password_hash, users.role, users.is_active, users.force_password_change, users.created_at, users.updated_at FROM users WHERE users.rol
STMT SELECT users_1.id AS users_1_id, dashboards.id AS dashboards_id, dashboards.name AS dashboards_name, dashboards.description AS dashboards_description, dashboards.config A
STMT SELECT registration_requests.reviewed_by AS registration_requests_reviewed_by, registration_requests.id AS registration_requests_id, registration_requests.email AS regist
STMT SELECT dashboard_access.user_id AS dashboard_access_user_id, dashboard_access.dashboard_id AS dashboard_access_dashboard_id, dashboard_access.permission AS dashboard_acce
STMT SELECT dashboard_access.dashboard_id AS dashboard_access_dashboard_id, dashboard_access.user_id AS dashboard_access_user_id, dashboard_access.permission AS dashboard_acce
STMT SELECT processing_configs.dashboard_id AS processing_configs_dashboard_id, processing_configs.settings AS processing_configs_settings, processing_configs.updated_at AS pr
STMT SELECT graphs.dashboard_id AS graphs_dashboard_id, graphs.id AS graphs_id, graphs.name AS graphs_name, graphs.type AS graphs_type, graphs.config AS graphs_config, graphs.
STMT SELECT processing_logs.dashboard_id AS processing_logs_dashboard_id, processing_logs.id AS processing_logs_id, processing_logs.status AS processing_logs_status, processin
STMT SELECT aggregated_data.dashboard_id AS aggregated_data_dashboard_id, aggregated_data.id AS aggregated_data_id, aggregated_data.graph_id AS aggregated_data_graph_id, aggre
STMT SELECT dashboard_filter_values.dashboard_id AS dashboard_filter_values_dashboard_id, dashboard_filter_values.id AS dashboard_filter_values_id, dashboard_filter_values.fil
STMT SELECT dashboards_1.id AS dashboards_1_id, filters.id AS filters_id, filters.name AS filters_name, filters.type AS filters_type, filters.config AS filters_config, filters
STMT SELECT aggregated_data.graph_id AS aggregated_data_graph_id, aggregated_data.id AS aggregated_data_id, aggregated_data.dashboard_id AS aggregated_data_dashboard_id, aggre
STMT SELECT graphs.id AS graphs_id, graphs.dashboard_id AS graphs_dashboard_id, graphs.name AS graphs_name, graphs.type AS graphs_type, graphs.config AS graphs_config, graphs.
maxrss_delta_kib 359856
```
*(probe run in `mkobi-test-clever-mountain-f2abc7a1-test-app:latest` with `src/` mounted; database `bidb_test_txn` on `test-db`; the probe and database were removed after the run)*

**Evidence — the guarded reads omit the repository's own isolation helper** *(supports: "get/get_by_email/get_with_hash isolate; get_all/get_admins_for_update/delete do not")*:
```text
src/mkobi/db/repositories/user_repo.py:24:def _identity_select():
src/mkobi/db/repositories/user_repo.py:63:                _identity_select().where(user_model.User.id == id)
src/mkobi/db/repositories/user_repo.py:86:                _identity_select().where(user_model.User.email == email)
src/mkobi/db/repositories/user_repo.py:109:                _identity_select().where(user_model.User.email == email)
src/mkobi/db/repositories/user_repo.py:133:                _identity_select().where(user_model.User.id == id)
src/mkobi/db/repositories/user_repo.py:145:    async def get_all(
src/mkobi/db/repositories/user_repo.py:170:    async def get_admins_for_update(self, db: AsyncSession) -> list[user_model.User]:
src/mkobi/db/repositories/user_repo.py:190:                select(user_model.User)
src/mkobi/db/repositories/user_repo.py:255:    async def delete(self, id: UUID, db: AsyncSession) -> bool:
```

**Evidence — the eager fan-out is the mapper default** *(supports: "the selectin tree is not opt-in")*:
```text
src/mkobi/db/models/user.py:93:        lazy="selectin",
src/mkobi/db/models/user.py:102:        lazy="selectin",
src/mkobi/db/models/user.py:110:        lazy="selectin",
src/mkobi/db/models/dashboard.py:115:        lazy="selectin",
src/mkobi/db/models/dashboard.py:123:        lazy="selectin",
src/mkobi/db/models/graphs.py:100:        lazy="selectin",
```

#### TXN-202 — [MEDIUM] A registration decision is written by id without re-asserting the pending state

**Anchor:** `src/mkobi/db/repositories/registration_request_repo.py::RegistrationRequestRepository.update_status`
**Anchor:** `src/mkobi/services/auth_service.py::AuthService.approve_registration_request`
**Anchor:** `src/mkobi/api/routes/admin.py::reject_registration_request_admin_endpoint`
**Disambiguator:** `"req.status = status"`
**Checked:** ran
**Why this band:** taxonomy MEDIUM covers a mutation acting on rows the selection predicate no longer justifies and a bounded correctness gap. It is not HIGH: the account it can create is one the approving administrator asked for, no privilege is escalated, and no permission is exceeded. It is not LOW: the refusal contract documented for a non-pending request (409 `DUPLICATE_RESOURCE`, `docs/99-reference/agent-verification-playbook.md`) is bypassed under concurrency, and the durable audit row can end `rejected` beside a user the same request created.
**Problem:** both decisions read the row, test `status == PENDING`, and then write the new status through an ORM attribute assignment; the emitted `UPDATE` names only the primary key. There is no `SELECT … FOR UPDATE`, no compare-and-set and no revision column, so the "pending" decision is not part of the write. Approve additionally creates the user *before* writing the status, so the two writers are not serialised by the `users.email` unique index either when one of them is a reject. Whichever request commits last wins the row.
**Repro:** in the project test image against the dedicated migrated database, with the real repository:
1. create a request (`txn202-a@example.com`) → `pending`;
2. `update_status(APPROVED)` and commit; repeat the capture of emitted `UPDATE` statements;
3. `update_status(REJECTED)` on the same row and commit.
Observed: both calls emit `UPDATE registration_requests SET status=$1::registration_status WHERE registration_requests.id = $2::UUID`; the second call succeeds and the stored status becomes `rejected` — a transition the endpoint's own PENDING guard is supposed to forbid.
**Impact:** two administrators acting on the same pending request within the race window can end with the request `rejected` while a user account (with a temporary password already handed to the second administrator) exists, or with a "not pending" approval overwritten by a rejection. Nothing surfaces the conflict: the losing administrator is told the action succeeded, and the audit columns (`reviewed_by`, `reviewed_at`) name the last writer only. The documented 409 for a non-pending request is unreachable in that interleaving.
**Root cause:** the decision is a read-then-write over an ORM entity, and the repository's update helper re-selects by id before mutating, which removes even the possibility of a conditional write.
**Fix:** make `RegistrationRequestRepository.update_status` conditional — `UPDATE registration_requests SET status=…, reviewed_by=…, reviewed_at=… WHERE id = … AND status = :expected RETURNING id` (or `with_for_update()` on the decision read) — and have `AuthService.approve_registration_request` and `admin.reject_registration_request_admin_endpoint` treat a zero-row outcome as "not pending" (409) and roll back the user creation on that outcome.
**Verify:** new test needed: `test_approve_and_reject_of_one_pending_request_cannot_both_win`
**Related:** TXN-204 (the same table's other concurrency edge); TXN-201 (the same admin surface).

**Evidence — the write carries no status predicate, and a conflicting second transition succeeds** *(supports: "the pending decision is not part of the write")*:
```text
created_status pending
transition1_emitted ['UPDATE registration_requests SET status=$1::registration_status WHERE registration_requests.id = $2::UUID']
transition2_emitted ['UPDATE registration_requests SET status=$1::registration_status WHERE registration_requests.id = $2::UUID']
transition2_succeeded True final rejected
stored_status rejected
```
*(transition 1 was PENDING → APPROVED; transition 2 was the same row APPROVED → REJECTED, executed without a `FOR UPDATE` and without re-reading the status)*

**Evidence — the write is an attribute assignment on a re-selected row** *(supports: "read, then mutate by primary key")*:
```text
src/mkobi/db/repositories/registration_request_repo.py:220:            result = await db.execute(
src/mkobi/db/repositories/registration_request_repo.py:221:                select(RegistrationRequest).where(RegistrationRequest.id == request_id)
src/mkobi/db/repositories/registration_request_repo.py:230:            req.status = status
src/mkobi/db/repositories/registration_request_repo.py:234:            await db.flush()
```

#### TXN-203 — [MEDIUM] A managed query holds two pooled connections for its whole budget, one idle in transaction

**Anchor:** `src/mkobi/services/dashboard_query_service.py::DashboardQueryService._run_snapshot`
**Anchor:** `src/mkobi/api/deps.py::get_db_dependency`
**Anchor:** `src/mkobi/api/deps.py::get_current_user_dependency`
**Anchor:** `src/mkobi/api/routes/dashboard_queries.py::package_query_endpoint`
**Disambiguator:** `"get_dashboard_query_session"`
**Checked:** static
**Why this band:** MEDIUM covers degraded operability and the phase's own rule that a request opening a second unit of work inside a request that already has one is a finding. It is not HIGH: no single request fails and the pool ceiling itself is phase 11's. It is not LOW: the path reliably holds one connection idle inside an open transaction for up to the query budget, which doubles the pool demand of a 30-second-budget read endpoint and is not counted in the documented pool arithmetic.
**Problem:** the package-query route declares `current_user: CurrentUser`; that dependency resolves `get_current_user_dependency`, which declares `db: AsyncSession = Depends(get_db_dependency)`, executes the user lookup on it, and never commits, rolls back or closes it — by contract the dependency "does not commit and does not roll back". The route body then calls `DashboardQueryService.query`, which opens a **second** session (`get_dashboard_query_session`) for the Repeatable Read snapshot. The first session's transaction therefore stays open, holding a checked-out connection (idle in transaction) for as long as the snapshot runs, up to `DATA__MANAGED_QUERY_TIMEOUT_SECONDS` (30 s default) plus teardown grace, and the auth session's connection is never used again during the request.
**Repro:** static: `package_query_endpoint` (`current_user: CurrentUser`, no `db` parameter) → `deps.CurrentUser` = `Annotated[UserRead, Depends(get_current_user_dependency)]` → `get_current_user_dependency(db: AsyncSession = Depends(get_db_dependency))` performs `auth_service.get_user_by_id(user_id, db)` and ends there → `DashboardQueryService._run_snapshot` opens `get_dashboard_query_session(ownership)`. No site between the two ends the first transaction, and FastAPI keeps a `yield` dependency open until the response is finished.
**Impact:** every managed query checks out two pool slots for its whole duration, one of them idle in transaction. Under a burst of dashboard reads the pool is exhausted at half the concurrency a one-checkout path would allow, and further requests wait up to `DATABASE__POOL_TIMEOUT` (30 s) before failing, so a read-heavy period degrades into simultaneous query timeouts. The idle-in-transaction backend also holds a transaction open for the whole query, which is the posture connection-pool operational guidance warns against and is visible in `pg_stat_activity`. The pool-budget table in `docs/06-backend/architecture.md` counts one application-engine connection per concurrent request and therefore understates this endpoint's demand.
**Root cause:** the service deliberately owns a dedicated snapshot session (correct for isolation), but the transport-level session that authenticated the request is left open instead of being released once the actor UUID has been taken from it.
**Fix:** release the auth checkout before the snapshot opens — for example `await db.rollback()` at the end of `get_current_user_dependency` once the `UserRead` projection is built (the session stays usable and re-checks out on the next statement), or move the actor extraction to a dependency that yields and closes. Keep the snapshot session exactly as it is. Record the two-checkout cost in the connection-pool budget so phase 11's arithmetic accounts for it.
**Verify:** new test needed: `test_package_query_holds_one_pooled_connection`
**Related:** phase 11 (pool sizing/ceiling); the snapshot's isolation and teardown machinery are not implicated.

**Evidence — the second checkout is opened after the auth session is already live** *(supports: "two sessions, one request")*:
```text
src/mkobi/api/routes/dashboard_queries.py:43:    current_user: CurrentUser,
src/mkobi/api/deps.py:410:    db: AsyncSession = Depends(get_db_dependency),
src/mkobi/api/deps.py:478:        user = await auth_service.get_user_by_id(user_id, db)
src/mkobi/services/dashboard_query_service.py:501:            context = factory() if factory is not None else get_dashboard_query_session(ownership)
src/mkobi/services/dashboard_query_service.py:502:            async with context as db:
```

**Evidence — the transport session neither commits nor rolls back** *(supports: "the first transaction stays open")*:
```text
src/mkobi/api/deps.py:133:    Creates a new session for each request and closes it after completion. It
src/mkobi/api/deps.py:134:    does not commit and does not roll back: closing the session is not a
src/mkobi/api/deps.py:147:    async with get_session() as db:
src/mkobi/api/deps.py:148:        yield db
```

#### TXN-204 — [LOW] A concurrent duplicate signup is answered as an internal fault by the unique index

**Anchor:** `src/mkobi/db/repositories/registration_request_repo.py::RegistrationRequestRepository.create`
**Anchor:** `src/mkobi/services/auth_service.py::AuthService.register_request`
**Anchor:** `src/mkobi/api/routes/auth.py::register_request`
**Disambiguator:** `"RegistrationRequest(email=email"`
**Checked:** static
**Why this band:** LOW: the end state is correct (exactly one request row) and a retry returns the defined refusal; the only defect is the status class the loser receives on a lost race. It is not MEDIUM: no data is wrong, no control is bypassed, and the duplicate is rejected either way.
**Problem:** `register_request` performs a `get_by_email` pre-check and then a plain `INSERT`. The pre-check cannot see a concurrent uncommitted row, so the `registration_requests.email` unique index is the only detector; the flush raises `IntegrityError`, the service does not translate it, and the route's blanket `except Exception` answers `500 INTERNAL_ERROR`. The same logical insert elsewhere in the system is written conflict-tolerantly (`db/starter.py::ensure_admin_user` uses `ON CONFLICT (email) DO NOTHING`; `AccessRepository.grant_access` uses `ON CONFLICT … DO UPDATE`), so this is the one path where a constraint is both the last line of defence and the user-visible outcome.
**Repro:** at the repository boundary (observed): in the project test image against the dedicated migrated database, create `txn202-a@example.com`, then call `create` again with the same address → `IntegrityError 23505`. The response mapping is static: `services/auth_service.py::register_request` lets the error escape its `try`, and `api/routes/auth.py::register_request`'s `except Exception` raises `AppException(INTERNAL_ERROR)` (500).
**Impact:** a duplicate signup that races the first one (or a retry that arrives while the first transaction is still open) is reported to the user and to monitoring as a server fault rather than the validation/conflict refusal the pre-check produces. `/health` is unaffected; the signal that matters is the error-code split, which makes a self-inflicted client race look like a backend defect.
**Root cause:** the TOCTOU pre-check was kept as the only duplicate handling, while the dominating constraint was assumed unreachable.
**Fix:** make `RegistrationRequestRepository.create` conflict-tolerant — `pg_insert(RegistrationRequest).values(...).on_conflict_do_nothing(index_elements=["email"]).returning(RegistrationRequest.id)` and return `None` when no row comes back — and let `AuthService.register_request` raise its existing `ValueError` for `None`, so the route answers the defined 422/409. Do not rely on the pre-check.
**Verify:** new test needed: `test_concurrent_duplicate_registration_request_is_a_defined_refusal`
**Related:** TXN-202; the conflict-tolerant pattern already used by `ensure_admin_user`.

**Evidence — the duplicate is caught by the index, not by the service** *(supports: "the constraint is the user-visible outcome")*:
```text
created_status pending
duplicate_insert_raised IntegrityError 23505
Error creating registration request
```

**Evidence — pre-check, then plain insert** *(supports: "TOCTOU with no conflict clause")*:
```text
src/mkobi/services/auth_service.py:334:        existing_request = await self.reg_request_repo.get_by_email(email, db)
src/mkobi/services/auth_service.py:367:            req = await self.reg_request_repo.create(email, ip, db)
src/mkobi/db/repositories/registration_request_repo.py:46:            req = RegistrationRequest(email=email, requested_by_ip=ip)
```

#### TXN-205 — [LOW] The reconciler lease is not renewed during a tick, so single-sweeper lapses mid-run

**Anchor:** `src/mkobi/workers/data_worker.py::start_stale_processing_cleanup_task`
**Anchor:** `src/mkobi/workers/data_worker.py::_sleep_with_lease_renewal`
**Anchor:** `src/mkobi/services/ingestion_batch_reconciliation.py::IngestionBatchReconciler.tick`
**Disambiguator:** `"renew_or_reelect"`
**Checked:** static
**Why this band:** LOW: every sweep is idempotent or compare-and-set guarded and per-batch file cleanup carries its own token, so a second sweeper duplicates work without corrupting state; what fails is the documented exclusivity and the published holder state. It is not MEDIUM: no row, file or batch ends in a wrong state.
**Problem:** the lease is renewed at the top of a loop iteration and, while sleeping between ticks, in slices; it is not renewed while the tick's four operations run. The TTL is `min(90 s, interval // 3)` (90 s at the shipped 300 s interval), while one tick can run up to `cleanup_candidates_per_tick` (100) cleanup passes of up to `cleanup_pass_seconds` (5 s) each, plus the row sweeps, the temp-file sweep and `IngestionBatchReconciler.tick` (which itself walks up to 200 candidates). A tick that outlives the TTL lets another replica's `SET NX` succeed on the next election, so both sweep until the original tick finishes; the original replica's `lease_state` still reads `holder` on `/health/detailed` while it no longer holds the lease. `docs/06-backend/architecture.md` and `docs/05-health/health-api.md` both state the lease "elects exactly one replica".
**Repro:** static: the only renewal sites are `lease.renew_or_reelect()` before the tick and `lease.renew()` inside `_sleep_with_lease_renewal`; the four operations between them run inside one `try` with no lease activity; TTL/interval derivation is in `app.py::lifespan` (`min(DEFAULT_LEASE_TTL_SECONDS, interval // 3)`).
**Impact:** after a backlog of managed batches or stale files, two replicas sweep concurrently: duplicated database sweeps, duplicated file passes (safe but wasteful), duplicated log lines, and a `/health/detailed` holder state that is no longer true. On-call reading `lease_state` cannot tell that exclusivity lapsed.
**Root cause:** the lease is renewed on the sleep schedule around the work rather than around the work itself.
**Fix:** renew (or extend) the lease between the tick's operations, or run a renewal task for the tick's duration as the managed worker does with `execution_heartbeat`, and set `status.lease_state` from the renewal outcome so the published state matches the actual hold.
**Verify:** new test needed: `test_tick_renews_lease_while_work_runs`
**Related:** TOPO-204 and TOPO-205 (phase 01 owns the tick's exception coupling and the published per-replica signal); the recognition/deduplication itself is correct.

**Evidence — renewal happens only around the work** *(supports: "no renewal during the four operations")*:
```text
src/mkobi/workers/data_worker.py:1698:                    lease_state = await lease.renew_or_reelect()
src/mkobi/workers/data_worker.py:1741:            count = await cleanup_stale_processing_logs(timeout_minutes=timeout_minutes)
src/mkobi/workers/data_worker.py:1750:            orphaned = await mark_orphaned_uploaded_logs_failed(
src/mkobi/workers/data_worker.py:1761:            files = cleanup_stale_temp_files()
src/mkobi/workers/data_worker.py:1762:            await managed_reconciler.tick()
src/mkobi/workers/data_worker.py:1770:            await _sleep_with_lease_renewal(lease, status, interval_seconds)
src/mkobi/services/ingestion_batch_reconciliation.py:193:                        self.config.managed_batch.cleanup_pass_seconds,
src/mkobi/services/ingestion_batch_reconciliation.py:234:        for cleanup in (False, True):
```

## Fix Order

- **Dependencies:** none are strictly ordered. TXN-201 and TXN-202 share the administrative surface and the same "admin action under concurrency" review, and should be reviewed together even though they touch different modules. TXN-203 is independent (read path). TXN-204 depends on the same repository as TXN-202 but is a separate change. TXN-205 is independent (scheduler).
- **Merge candidates:** TXN-202 + TXN-204 (one registration-request repository change set: conditional status write and conflict-tolerant create, one fixture for both). TXN-201 and TXN-202 are one review topic but not one patch.
- **Conflicting evidence:** `tests/test_user_service.py::test_concurrent_admin_deletions_leave_one_admin` pins the guard's FOR UPDATE behaviour and must stay green after TXN-201's `raiseload` change (it reads only `role`/`email` off the returned rows). No shipped test asserts that `get_all`/`get_admins_for_update`/`delete` load relationships, and none asserts that a second status transition on a non-pending request is allowed, so TXN-202 and TXN-204 have no shipped blocker. Nothing contradicts TXN-203 or TXN-205.
- **Cross-phase conflicts:** the pool ceiling and `max_connections` arithmetic are phase 11's; TXN-203 files only the per-request connection count and the idle transaction, and hands the arithmetic to 11. The reconciler's tick coupling and its published per-replica liveness are phase 01's (TOPO-204/TOPO-205); TXN-205 files only the lease lifetime versus the work it guards. The stale-sweep-as-false-failure trade-off is documented and accepted in `docs/06-backend/architecture.md`, so it is not filed here. The upload record-and-file effect and the temp-file lifetime are phases 05/06's and are not filed here.
- **Rollout risk:** TXN-201: adding `raiseload` to `get_all` must not break the user-list response (it serialises scalar fields only) and must keep the last-admin test green; adding a `lock_timeout` changes a rare unbounded wait into a bounded error the endpoint should map. TXN-202: a compare-and-set turns a silent overwrite into a 409; any client that retries a rejected request must be checked. TXN-203: releasing the auth transaction before the route body must not break dependencies that read the session after the handler (none do today) or the forced-password-change gate (the projection is already built). TXN-204: returning `None` instead of raising changes the route's error path from 500 to 422/409. TXN-205: renewing mid-tick adds Redis round trips to the tick; a Redis outage must still fail open.

## Cross-Finding Analysis

The findings cluster into two mechanisms. First, **conditional decisions that are enforced by a separate read**: TXN-202 (a request's pending state) and TXN-204 (a request's email uniqueness) are the same table and the same shape — the decision is taken by a `SELECT` and the write does not carry it, so the database's constraint or the last writer decides. A single change set that makes both writes conditional removes the cluster. Second, **work done under a lock or a lease whose cost is not bounded by the thing it protects**: TXN-201 holds row locks across a data-volume-dependent eager load with no wait bound, and TXN-205 holds an election lease that is not renewed across the work it is supposed to cover. In both, a mechanism that is correct in the single-writer case degrades when a second writer arrives, and neither publishes the degradation. TXN-203 is the read-side counterpart: one request takes two bounded pool slots for a single calculation and leaves one of them idle, so a read path consumes capacity it does not use.

## Roadmap

1. **Now (availability under an administrative action).** TXN-201: isolate the user reads and bound the admin-deletion lock wait. This is the only finding whose cost scales with production data.
2. **Next (silent administrative overwrite).** TXN-202: make the registration decision a compare-and-set and map the loser to 409.
3. **Next (pool cost of the read path).** TXN-203: release the auth checkout before the snapshot; record the two-checkout cost with phase 11.
4. **Then (defined refusals).** TXN-204: write the request insert conflict-tolerantly.
5. **Then (scheduler honesty).** TXN-205: renew the lease across the tick and make `lease_state` reflect it.

## Appendices

### Appendix A — TXN-201 probe (reproduction script)

Run inside `mkobi-test-clever-mountain-f2abc7a1-test-app:latest` with `src/` mounted, against a dedicated migrated database; it creates two admins, two dashboards, two graphs each and 30,000 aggregate rows per graph.
```python
STATEMENTS = []
def _before(conn, cursor, statement, parameters, context, executemany):
    STATEMENTS.append(" ".join(statement.split()))

async def main():
    engine = await get_async_engine()
    maker = await get_async_sessionlocal()
    event.listen(engine.sync_engine, "before_cursor_execute", _before)
    async with maker() as db:                      # create admins/dashboards/graphs
        ...                                        # INSERT ... SELECT generate_series(1, 30000)
        await db.commit()
    STATEMENTS.clear()
    before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    async with maker() as db:
        await db.execute(text("SELECT set_config('lock_timeout', '5000ms', true)"))
        rows = await UserRepository().get_admins_for_update(db)
        after = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        await db.rollback()
    print("admins_locked", len(rows))
    print("statements_during_get_admins_for_update", len(STATEMENTS))
    print("maxrss_delta_kib", after - before)
```
*(supports: TXN-201's "14 statements, two aggregate loads, ~352 MiB for 120k rows"; full output is in the finding)*

### Appendix B — TXN-202 / TXN-204 probe

```python
repo = RegistrationRequestRepository()
req = await repo.create("txn202-a@example.com", None, db); await db.commit()
await repo.update_status(req.id, RegistrationStatus.APPROVED, db)   # emitted UPDATE shown in finding
await db.commit()
updated = await repo.update_status(req.id, RegistrationStatus.REJECTED, db)
await db.commit()                                                    # succeeds: APPROVED -> REJECTED
try:
    await repo.create("txn202-a@example.com", None, db)
except IntegrityError as exc:
    print(type(exc).__name__, exc.orig.sqlstate)                     # IntegrityError 23505
```
Observed: `transition1_emitted ['UPDATE registration_requests SET status=$1::registration_status WHERE registration_requests.id = $2::UUID']`; the same statement again for the second write; `transition2_succeeded True final rejected`; `duplicate_insert_raised IntegrityError 23505`.
*(supports: TXN-202 "no status predicate"; TXN-204 "the index is the only detector")*

### Appendix C — Store access-path inventory (methodology, not findings)

| Path | Client lifetime | Pool parameters |
|---|---|---|
| Request sessions (`get_db` / `get_db_dependency`) | per request; one checkout held from the first statement until close | application engine: `POOL_SIZE`/`MAX_OVERFLOW`/`POOL_TIMEOUT`/`POOL_RECYCLE` configurable, `pool_pre_ping` pinned |
| Managed query snapshot (`get_dashboard_query_session`) | per call, REPEATABLE READ, reset on return | same engine/pool |
| Background/one-shot job (`process_csv_background_sync`, `process_ingestion_batch`) | per job, engine disposed at the end | same engine, recreated per job |
| Periodic reconciler (`start_stale_processing_cleanup_task`, `IngestionBatchReconciler`) | per tick, sessions per operation | same engine |
| Startup (`DatabaseStarter`) | per process, engine disposed at shutdown | own engine, pinned literals `5+10`, recycle 300 s, timeout 30 s |
| Migrations (`alembic/env.py`) | per run | `NullPool` |
| Test recreation (`recreate_test_database`, `drop_test_database`) | per call, disposed | AUTOCOMMIT, SQLAlchemy defaults, test tier only |
| Health (`/health`, `/health/detailed`) | per request | application engine |
| Dev seeders (`run_dev_seeders`) | per startup, own session | application engine |

The starter engine's literals are a documented, deliberate divergence whose reason is stated in `db/starter.py` and `docs/06-backend/architecture.md`; no finding is raised against that asymmetry.

### Appendix D — Identifier namespace

Historical identifiers `TXN-001`, `TXN-003`, `TXN-005`–`TXN-007`, `TXN-010` and `TXN-104`–`TXN-107` are referenced by `tests/test_starter.py`, `tests/test_user_service.py`, `docs/06-backend/configuration.md` and `.ai/plans/_code-context/theiss-task-cleanup.md`. This pass therefore mints `TXN-201`–`TXN-205`; the `TXN-` prefix is preserved and no identifier above collides with an existing reference.

### Appendix E — What could not be verified

No multi-replica deployment was available: the lease-lapse window (TXN-205) and the second-deleter's unbounded wait (TXN-201) are derived from the code, with the *cost* of the guard measured but the *concurrent wait* not observed. TXN-203's two checkouts are derived from the FastAPI dependency graph and SQLAlchemy session lifecycle, not from a request on the wire. No production-volume data existed, so the memory figure is extrapolated from a 120,000-row probe, not from a representative deployment. The interaction of the managed-query connection-ownership hooks with client cancellation was inspected but not exercised. Broker (Redis) behaviour, pool sizing versus `max_connections`, and the test/type gates belong to other phases and are not asserted.

