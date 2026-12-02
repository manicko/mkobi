# Task 195 — bounded dashboard deletion and its retention contract

**Investigator:** DeepSeek V4.1 Flash (subagent), 2026-12-02.
**Task:** `.ai/tasks/todo/195-decide-bounded-dashboard-deletion.yaml` (research, P08).
**Origin:** `.ai/tmp/validate-194.md` F7 (HIGH, pre-existing, same class as 189/190/192/194).
**Decision required:** the retention contract and *one* narrow implementation. No production code,
test, migration, task file or commit was changed by this investigation.

**Verdict: `RESEARCH_COMPLETE`.** The defect is real and, on a managed package, larger than 194
reported: the user-reachable `DELETE /dashboards/{id}` hydrates the whole retained aggregate volume
**seven times** for the captured package (once in the lock read, five times inside the ownership
capture — one per owned global — and once in the repository read; an unmanaged dashboard is
hydrated twice, 194's figure), and then deletes it one row at a time. The retention contract today
is "deleting a dashboard destroys its processing logs", which contradicts the deployed
`ON DELETE SET NULL`; the behaviour is derivable from a single ORM cascade and must be preserved
explicitly if the delete becomes set-based. A three-seam implementation is recommended (lock
metadata-only, projected ownership capture, set-based delete + explicit log cleanup). Measured on a
synthetic 1,980-row managed fixture: 146 statements and 27,874 graph/aggregate rows fetched today
versus 2 statements and 0 rows with the candidate.

---

## Decision of record — Tech Lead / verification owner, 2026-12-02

These decisions are binding on the implementation task this research schedules; where they differ
from the investigator's recommendation below, they prevail.

**D1 — `processing_logs` retention: preserve the observed behaviour (logs are deleted).**
Deleting a dashboard destroys its `processing_logs` in the same transaction as the dashboard, and
that is the contract the implementation must preserve. The deployment models otherwise
(`ON DELETE SET NULL`, `processing_logs.py:37-41`, `initial_schema.py:235`) while the mapper
declares `cascade="all, delete-orphan"` (`dashboard.py:144-149`), so the schema and the mapper
state opposite intentions; this contradiction is **recorded as a defect to be resolved in its own
task** — not in the implementation this research schedules. Rationale: the retained-but-detached
form is unattributable today (nothing reads a detached log through the dashboard surface, and the
log stores no dashboard-name snapshot, so it renders as `dashboard_name = None`), and changing
retention is a product decision that this task expressly forbids smuggling into a performance
change. **Concrete follow-up (not now):** decide whether the FK becomes `ON DELETE CASCADE` (so the
schema tells the truth) or the mapper becomes `passive_deletes=True` with deliberate retention —
and then something must consume detached logs (the admin log list already can; attribution and a
retention window would still have to be decided). Neither the FK nor the mapper changes now.

**D2 — FK-dependent SQL: approved, for `DashboardRepository.delete` only.**
Replacing the unit of work in that one method with an explicit `DELETE FROM processing_logs …`
followed by a Core `delete(Dashboard)` is approved, conditional on:
(a) a **bidirectional** schema↔mapper test — for every FK whose `confrelid` is `dashboards`, the
live `pg_constraint.confdeltype` must equal the model's declared `ondelete`, the reverse direction
must hold as well, and the child-table set must equal the expected allowlist; and
(b) a **post-delete orphan assertion** proving that no child row anywhere still references the
deleted parent.
Rationale: the unit of work's `delete-orphan` cascade is precisely what forces the hydration, so no
metadata trick can fix it, while the deployed FKs already encode the intended disposition — and
(a)+(b) are what make that dependence safe.

**D3 — the implementation must be the composite A+B+C, keeping `cleanup_owned_globals`.**
A+C alone, and any variant that drops the service cleanup, **leaks** package-owned filters and
layouts (measured: 4 filters + 1 layout left with no referrer). Only A+B+C reproduces every current
disposition. The candidate measured in §3.3 is the **repository seam alone** and is not the
implementation.

---

## 1. Method, environment, and what is actually measured

* **Database:** a disposable PostgreSQL 18.7 container `mkobi-195-evidence-db` (port 15499,
  `postgres:18-bookworm`, init script `docker/init-scripts/01-create-app-role.sh` applied), its
  own migrated database created per run by the real `tests/conftest.py` harness
  (`recreate_test_database` → `alembic upgrade head`, head = `000000000003`). No reference
  dashboard, no private-data replay, no import; **synthetic records only**.
* **Code under test:** the working tree mounted into the project's own app image
  (`mkobi/app:local`, Python 3.12, SQLAlchemy 2.0.50) with `tests/` and the probe from
  `.ai/tmp/195-evidence/` mounted at `/app/tests/evidence195`. `src/` and `alembic/` are the
  worktree, not the image's baked copies.
* **Execution path:** the real FastAPI app through `httpx.ASGITransport` (`authenticated_client`),
  the real `DashboardService`, the real `ManagedDashboardGuard`, the real repositories, the real
  ORM, and PostgreSQL — not SQLite, not mocks.
* **Statement capture:** a `before_cursor_execute` / `after_cursor_execute` listener on the exact
  sync connection the request session uses, with phase marks emitted by wrappers around
  `mkobi.api.deps.check_dashboard_access`, `managed_dashboard_guard.acquire_dashboard_rebuild_lock`,
  `ManagedDashboardGuard.{lock_dashboard, authorize, capture_owned_globals, cleanup_owned_globals}`
  and `DashboardRepository.delete`. Wrappers mark phases only; they change no behaviour.
* **Row materialisation, two measures:** (a) the session identity map counted per class at every
  phase mark — the ORM objects the app allocated; (b) `cursor.rowcount` per SELECT — the rows the
  server returned per statement. `pg_stat_user_tables` `seq_tup_read`/`idx_tup_fetch` deltas are
  quoted only as corroboration (they count heap tuples per index access, so they can exceed rows).
* **Fixture per scenario:** one package-owned dashboard (`DashboardPackageService.apply("theiss")`)
  with 11 package graphs, 4 package-owned filters and 1 package-owned layout; `rows_per_graph`
  retained aggregate rows; 1 processing config; 3 processing logs; 5 dashboard filter values;
  2 access rows beyond the owner; 1 settled and 1 in-flight ingestion batch with 2 members each;
  a plain **sibling dashboard** with its own graph, 4 aggregate rows, access row, log and batch.
  The shared-globals variant additionally points the sibling's `layout_id` at the owned layout and
  binds one owned filter to the sibling.

Reproduce:

```powershell
docker run --rm --name t195-probe -e ENV=test -e DATABASE__HOST=host.docker.internal \
  -e DATABASE__PORT=15499 -e DATABASE__USER=mkobi_app -e DATABASE__PASSWORD=test_app_password \
  -e DATABASE__ADMIN_USER=postgres -e DATABASE__ADMIN_PASSWORD=test_password \
  -e MKOBI_TEST_RUN_ID=t195a1 -e JWT__SECRET_KEY=test_secret_key_change_in_production \
  -v "${PWD}\tests:/app/tests" -v "${PWD}\.ai\tmp\195-evidence:/app/tests/evidence195" \
  -v "${PWD}\src:/app/src" -v "${PWD}\alembic:/app/alembic" \
  -v "${PWD}\pyproject.toml:/app/pyproject.toml" \
  --entrypoint python mkobi/app:local -m pytest tests/evidence195/test_195_probe.py \
  -o "addopts=-ra -v" -q -p no:cacheprovider
# 6 passed in 65.9 s (last full run)
```

All outputs are in `.ai/tmp/195-evidence/out/*.json` (statement list with phase, `executemany`
flag, parameter-set count, returned rows; identity map per phase mark; per-table before/after
counts and identities).

---

## 2. Full path trace, in execution order

Route: `src/mkobi/api/routes/dashboards_crud.py:430-489`
(`DELETE /api/v1/dashboards/{dashboard_id}`, `status_code=204`, errors mapped to RFC 9457).
Request actor in the captured run: a **non-admin** user (`editor` role) holding `admin`
permission on the target, so the route gate and the guard both take their non-admin ACL branch.

| # | Phase | Owner (file:line) | Statements | Role of the phase |
|---|---|---|---|---|
| 1 | dependency: authenticated user | `deps.py:701-745` → `get_current_user_dependency` | 1 (`SELECT users … WHERE id = $1`) | resolve the JWT subject |
| 2 | **route authorization** | `deps.py:727-732` → `core/permissions.py:118-149,169-199` | 2 (`SELECT users … id=$1`; `SELECT dashboard_access.permission … user_id=$1 AND dashboard_id=$2`) | `require_dashboard_admin_access`, ADMIN level; admin bypass first, ACL scalar second |
| 3 | **advisory lock** | `managed_dashboard_guard.py:133-136` → `db/advisory_lock.py:130-157` | 2 (`set_config('lock_timeout', …, true)`; `pg_advisory_xact_lock($1)`) | transaction-scoped per-dashboard exclusion, bounded wait |
| 4 | **package ownership capture, part 1: the lock read** | `managed_dashboard_guard.py:126-146` (`lock_dashboard`, `load_relationships` defaults to **True** at `:130`), then `authorize` at `:144-145` | 14 reads (dashboard row; 9 `selectin` relationship loads: logs, filter values, users×access, filters, **aggregated_data**, accesses, processing config, layout, **graphs**; then `graphs … id IN`, **aggregated_data … graph_id IN**, access rows, registration requests), plus the 2 authorize scalars counted in the next row | full entity hydration of the dashboard **and its whole aggregate volume** |
| 5 | **package ownership capture, part 2** | `managed_dashboard_guard.py:252-271` → `filter_repo.get`, `layout_repo.get`, `db.refresh` | 80 statements: **five** repetitions (4 owned filters + 1 owned layout) of a full Dashboard tree load; the nested `authorize` pair is counted in the next row (see §5.2) | verify each owned object's `name == pkg.<id>.<key>` |
| 6 | **repository deletion** | `dashboard_repo.py:268-300` (bare `select(Dashboard)` at `:279-283`, `db.delete` at `:291`, `flush` at `:292`) | 23 statements = 14 reads (dashboard row + the same 9 relationship loads + `graphs … id IN` + **aggregated_data … graph_id IN**) + 9 `DELETE` statements carrying 2,011 parameter sets | ORM unit-of-work cascade deletes, row by row |
| 7 | **unreferenced package object cleanup** | `managed_dashboard_guard.py:273-283` (`get_filter_dashboards`, `get_dashboard_ids_for_layout`, then `filter_repo.delete` / `layout_repo.delete`) | 20 statements, 5 `DELETE`s (4 filters, 1 layout) | delete owned globals that no dashboard still references |
| 8 | **commit** | `dashboard_service.py:380` (rollback on any exception, `:382-384`) | 0 statements (flush already happened in phase 6) | release the advisory lock at transaction end |

The route adds nothing else: `delete_dashboard_endpoint` logs, calls the service and maps
`False → 404 DASHBOARD_NOT_FOUND`, any other exception → `500 INTERNAL_ERROR`
(`dashboards_crud.py:471-489`).

Lock ordering is unchanged by any candidate: acquisition (phase 3) precedes the first read
(phase 4) and is held to commit. The **publication** path takes the same lock (`lock=True` at
`ingestion_batch_service.py:131-138`), so delete and publish exclude each other; the worker's
heartbeat and status reads call `managed_target` without `lock=True` and therefore read without
the advisory lock (pre-existing, and unchanged by any candidate).

---

## 3. Row-disposition matrix

Legend: **deleted** = row gone; **detached** = row retained with the FK nulled; **untouched** =
row and FK unchanged. "*by ORM*" = the unit of work emitted a `DELETE`; "*by FK*" = the deployed
`ON DELETE` action performed it; "*by service*" = `cleanup_owned_globals` deleted it.

### 3.1 Current path (measured, `.ai/tmp/195-evidence/out/current_route_non_admin.json`)

Fixture identity (final run, `out/current_route_non_admin.json`): target
`36d26e9c-f5b0-4f49-8811-87c5a21d91f9`, sibling `31619123-8296-45dc-997a-41dfc22f1923`,
11 graphs, 1,980 aggregate rows, 4 owned filters (`d5faa03c…`, `2da6e8b2…`, `c52e69d9…`,
`c33dc2fa…`), 1 owned layout `d9865127-5349-5545-b704-fa2f381ed580`, settled batch
`7a6c0dbc…`, in-flight batch `464e3a2c…`.

| Table | Before | After | Mechanism | State |
|---|---|---|---|---|
| `dashboards` (target) | 1 | 0 | ORM `DELETE` (`[125]`), FK `CASCADE` unreachable | deleted |
| `graphs` (target, 11 ids listed in JSON) | 11 | 0 | ORM `DELETE` executemany 11 params (`[124]`) | deleted |
| `aggregated_data` (target) | 1,980 | 0 | ORM `DELETE` executemany **1,980** params (`[123]`) | deleted |
| `dashboard_access` (target: owner + editor + viewer) | 3 | 0 | ORM `DELETE` (`[118]`, `[119]`, two executemany of 3) | deleted |
| `dashboard_filters` links (4) | 4 | 0 | ORM `DELETE` executemany 4 (`[117]`) | link rows deleted; `filters` rows below |
| `dashboard_filter_values` | 5 | 0 | ORM `DELETE` executemany 5 (`[120]`) | deleted |
| `processing_configs` | 1 | 0 | ORM `DELETE` (`[121]`) | deleted |
| **`processing_logs`** | 3 attached | **0 attached, 0 detached** | **ORM `DELETE` executemany 3 (`[122]`)** — the deployed `SET NULL` never fires | **deleted** |
| **`ingestion_batches`** (settled `completed`, in-flight `preparing`) | 2 attached | 2 with `dashboard_id = NULL`; `status` `completed`/`preparing` unchanged | **FK `SET NULL`** (no ORM relationship exists) | **detached** |
| `ingestion_batch_members` | 2 + 2 | 2 + 2 | none | untouched |
| package-owned `filters` (4, names `pkg.<id>.{audience,category,period,profile-year}`) | 4 present | 0 | **service** (`DELETE FROM filters WHERE id=$1` ×4) | deleted (unreferenced) |
| package-owned `layouts` (1, `pkg.<id>.layout`, referenced by the target only) | 1 present | 0, zero referencing dashboards | **service** (`DELETE FROM layouts WHERE id=$1`) | deleted (unreferenced) |
| **sibling dashboard** and its graph, 4 aggregates, 1 access row, 1 log, 1 batch | all present | all present, `dashboard_id` intact | — | **untouched** |

Full before/after JSON: `out/current_route_non_admin.json` (`before`, `after` objects).
`sibling_exists: true`, `sibling_layout_id: null`, `aggregated_data.sibling: 4` on both sides.

### 3.2 Current path with the owned globals still referenced (shared globals variant)

`out/current_route_shared_globals.json`. The sibling points `layout_id` at the owned layout and
binds the owned `category` filter.

| Object | Before | After | Disposition |
|---|---|---|---|
| owned layout (2 referencing dashboards) | present | **present**, now referenced only by the sibling | retained (detached from the deleted dashboard, still referenced) |
| owned filter `category` (sibling link) | present, sibling link 1 | **present**, sibling link 1 | retained |
| other 3 owned filters | present | deleted | service cleanup |
| target's own links / values / logs / config / access / graphs / aggregates | present | 0 | as §3.1 |
| batches | 2 attached | 2 detached | as §3.1 |

**Retention remnant:** the survivors keep names `pkg.<deleted-dashboard-uuid>.<key>`. No other
code path can create that namespace again (`reject_reserved_name` refuses `pkg.` for generic
operations, `managed_dashboard_guard.py:147-151`), and the surviving layout is now attached to a
dashboard the package system does not own. This is the pre-existing "shared owned global"
behaviour, not introduced by this investigation; a set-based delete must not lose the reference
check that produces it.

### 3.3 Candidate path — throwaway Core `delete(Dashboard)` (`.ai/tmp/195-evidence/out/candidate_*.json`)

Probe only; nothing in `src/` was changed. Variants: `no_log_cleanup`, `with_log_cleanup`
(`DELETE FROM processing_logs WHERE dashboard_id = $1` **before** the dashboard delete), and
`wrong_order` (the same statement **after**, to expose the ordering trap).

Both candidate columns measure the **repository seam only**: the probe executes `delete(Dashboard)`
directly and never calls `capture_owned_globals` / `cleanup_owned_globals`, so the owned-globals
row below shows what a repository-only change leaves behind.

| Table | `no_log_cleanup` | `with_log_cleanup` | `wrong_order` |
|---|---|---|---|
| `dashboards` | deleted (1 statement) | deleted | deleted |
| `graphs` (11) | FK `CASCADE` | FK `CASCADE` | FK `CASCADE` |
| `aggregated_data` (1,980) | FK `CASCADE` | FK `CASCADE` | FK `CASCADE` |
| `dashboard_access` | FK `CASCADE` | FK `CASCADE` | FK `CASCADE` |
| `dashboard_filters` links | FK `CASCADE` | FK `CASCADE` | FK `CASCADE` |
| `dashboard_filter_values` | FK `CASCADE` | FK `CASCADE` | FK `CASCADE` |
| `processing_configs` | FK `CASCADE` | FK `CASCADE` | FK `CASCADE` |
| **`processing_logs`** | **3 detached (retained)** | **3 deleted** (0 detached) | **3 detached** — the late statement matched **0 rows** (`late_log_delete_rows: 0`) |
| `ingestion_batches` | detached (2) | detached (2) | detached (2) |
| `ingestion_batch_members` | untouched (4) | untouched (4) | untouched (4) |
| owned filters / layout | **leaked**: 4 filters + 1 layout remain, 0 referencing dashboards | leaked | leaked |
| sibling | untouched | untouched | untouched |

So the set-based delete **changes the processing-log disposition** unless the explicit statement runs
first, and it does **not** by itself preserve the owned-globals disposition. **Only the composite
A+B+C reproduces today's matrix**: A and B bound the reads, C performs the delete, and the guard's
`capture_owned_globals` / `cleanup_owned_globals` calls stay. `with_log_cleanup` matches today for
the dashboard-owned tables and, on its own, **leaks 4 owned filters + 1 layout** because the probe
never calls `cleanup_owned_globals`; the service cleanup is mandatory, not an optimisation.

### 3.4 Deployed foreign keys (authority for the candidate), from the migrated schema

```
 child_table             | confdeltype            (c = CASCADE, n = SET NULL)
 graphs                  | c
 dashboard_access        | c
 dashboard_filters       | c
 processing_configs      | c
 aggregated_data         | c
 processing_logs         | n
 dashboard_filter_values | c
 ingestion_batches       | n
```

`SELECT … FROM pg_constraint WHERE confrelid='dashboards'::regclass` on a database migrated to
`000000000003`. Every child FK column is indexed (`aggregated_data` dashboard_id and graph_id;
`graphs.dashboard_id`; `processing_logs.dashboard_id`; `dashboard_access.dashboard_id`;
`dashboard_filter_values.dashboard_id`; `processing_configs` PK; `dashboard_filters` PK prefix;
`ingestion_batches (dashboard_id, created_at)`), so cascade work is index-driven.

**Superseded by 197 §12:** the ratified policy changes `processing_logs` to `CASCADE`; the table above records the deployed schema measured on `000000000003` and is retained as historical evidence.

### 3.5 The three mechanisms, distinguished

* **Deployed FK actions** are reached today only for `ingestion_batches` (no ORM relationship).
  Everything else is deleted by the ORM *before* the parent row, so the FK rule is never
  exercised. The bare candidate inverts that: every rule is exercised, and the two `SET NULL`
  rules become observable.
* **ORM cascades** (`dashboard.py:87-157`): `accesses`, `graphs`, `aggregated_data`,
  `processing_config`, `processing_logs`, `filter_values` are `cascade="all, delete-orphan"`;
  `filters` and `users` are association collections (link rows deleted by the unit of work);
  `layout` has no cascade (the FK is `SET NULL` on the *dashboard's* column). The unit of work
  must load each collection to delete it row by row — proved by the statements.
  `GraphRepository.delete` documents this exact mechanism (`graph_repo.py:274-280`) and accepts
  it because one graph's rows are a bounded set; a dashboard's are not.
* **Service-level cleanup** is `cleanup_owned_globals` only: it deletes captured owned
  filters/layouts when no dashboard references them anymore. It is independent of the delete
  mechanism and must be preserved.

---

## 4. `processing_logs` vs `ingestion_batches`

Both FKs are `SET NULL`, but they are not the same kind of row and the current code treats them
differently for reasons that are not accidental:

| | `processing_logs` | `ingestion_batches` |
|---|---|---|
| ORM relationship on `Dashboard` | yes, `cascade="all, delete-orphan"` (`dashboard.py:144-149`) | **none** |
| Deployed FK | `SET NULL` (`processing_logs.py:37-41`) | `SET NULL` (`ingestion_batch.py:35-37`) |
| Today's outcome | **deleted** (ORM wins) | **detached** (FK wins) |
| Meaning of the row | per-dashboard processing history (`started_at`, `finished_at`, `status`, `message`, `error_code`, `detail`) | durable delivery intent, execution fence, member diagnostics, staging locator, cleanup responsibility (`ingestion_batch.py:29-84`) |
| Reachable when detached? | yes: `GET /api/v1/admin/logs/` is admin-only and its `dashboard_id` filter is optional; `get_filtered` applies no dashboard predicate when the filter is `None` (`processing_log_repo.py:163-190`), and `get_by_dashboard(None)` deliberately selects `dashboard_id IS NULL` (`:138-145`) | **no**: `IngestionBatchService._batch` rejects the row when `batch.dashboard_id != dashboard_id` (`ingestion_batch_service.py:265-277`) — proved: `status(...)` on a detached batch returns `NOT_FOUND "Ingestion batch not found"` |
| Cleanup owner when detached | none needed (history) | `IngestionBatchReconciler.cleanup` keyed on `cleanup_status`/`cleanup_deadline`, dashboard-independent (`ingestion_batch_repo.py:652-681`, `ingestion_batch_reconciliation.py:113-205`) — proved: a detached completed batch with `cleanup_status = pending` is still returned by `cleanup_candidates` |
| Ageing | `DatabaseStarter.cleanup_old_logs` deletes terminal rows older than the configured retention window, dashboard-independent (`starter.py:771-802`) | `expires_at`, lease/deadline fences, reconciliation |

**The worker's error after the dashboard is gone is actor-dependent.** The worker constructs
`ManagedDashboardGuard(context.uploader_id)` (`ingestion_batch_worker.py:142-143,253-254,379-380`)
— normally an editor — and `managed_target` runs `guard.authorize(db, dashboard_id, EDIT,
required=True)` **before** its `None` check (`ingestion_batch_service.py:146-152`). The delete
cascades the uploader's `dashboard_access` rows away, so a real (non-admin) uploader gets
`PERMISSION_DENIED`, not `DASHBOARD_NOT_FOUND`; only a system-admin uploader reaches the `None`
branch — which is what the probe measured (its actor is `UserRole.ADMIN`). Disposition is
unaffected (the batch fails either way and remains a cleanup candidate), but the operator-visible
code and message are not what an uploader sees. Moving the `None` check above `authorize` is a
separate, small follow-up — not part of 195.

**Reading.** `ingestion_batches` retention under `SET NULL` is a deliberate design: the batch must
survive to finish its failure/cleanup duties even if the dashboard disappears, and it carries its
own `context.dashboard_id` in JSONB so the worker can still name the target (`ingestion_batch.py`
`context`; used at `ingestion_batch_worker.py:187,258,382`). Detaching is correct and must not be
changed.

`processing_logs` is ambiguous *by construction*: the schema says "history outlives the
dashboard" (NULL-able FK, a NULL-listing repository branch, a retention sweep), the mapper says
"logs die with the dashboard" (`delete-orphan`), and the mapper wins at runtime. Today's contract
is **deletion**. Because a set-based delete flips that silently, the retention question is exactly
the one the task asked the lead to record: **D1 in the Decision section** preserves deletion and
records the schema/mapper contradiction as a defect for its own task.

---

## 5. App-side hydration vs database work

### 5.1 Statement shape per phase (fixture: 1,980 retained rows, 11 graphs)

| Phase | Statements | Rows returned by `aggregated_data`/`graphs` SELECTs | What it is |
|---|---|---|---|
| `route:auth` | 2 | 0 | user + `dashboard_access.permission` scalar |
| `lock:advisory` | 2 | 0 | `set_config`, `pg_advisory_xact_lock` |
| `service:lock-and-read` | 14 | **3,982** (1,980 + 11 + 11 + 1,980) | 1 dashboard row + 9 eager relationship loads + transitive user/access/registration/graph loads |
| `service:authorize` | 4 | 0 | `users.role` + `dashboard_access.permission`, twice — once inside the lock read, once inside the ownership capture |
| `service:capture-owned` | 80 | **19,910** (five × 3,982) | 4 filters + 1 layout, each pulling a full dashboard tree |
| `repo:delete` | 23 | **3,982** | bare `select(Dashboard)` re-runs the same eager tree |
| `service:cleanup-owned` | 20 | 0 | reference checks + 5 deletes |
| commit | 0 | — | flush already done |

* **Aggregate SELECT statements:** 14 (`SELECT … FROM aggregated_data …`) plus 14 `SELECT … FROM graphs …`; one `DELETE FROM aggregated_data` and one `DELETE FROM graphs`.
* **Total rows fetched for graph/aggregate data: 27,874** for a 1,980-row dashboard — **14.1× the
  retained volume**. (The sum of the recorded per-statement `rowcount`s; the two `DELETE`s report
  `rowcount = -1` and must not be included.)
* **App objects allocated (identity map peak): 1,980 `AggregatedData` + 11 `Graph`**, measured at
  `repo:delete:enter` (already reached by `service:lock-and-read:exit`). The identity map stays at
  1,980 because every additional pass overwrites the same objects — the app does not allocate
  14× the objects, it **re-reads and re-populates them 7 times**.
* **Row-by-row DELETE:** 9 statements, 2,011 parameter sets (1,980 aggregates, 11 graphs, 4 links,
  3+3 access, 5 values, 3 logs, 1 config, 1 dashboard), in `executemany` form. The double
  `dashboard_access` statement is not a miscount: `Dashboard.users` (secondary table) and
  `Dashboard.accesses` both map to `dashboard_access`, so the ORM emits
  `DELETE FROM dashboard_access WHERE user_id = $1 AND dashboard_id = $2` **twice** with 3
  parameter sets each; the second deletes 0 rows. One of the 2,011 sets is that no-op, and a
  future test must not "correct" the arithmetic to 2,010.
* Total for one HTTP DELETE: **146 statements, 2,016 delete parameter sets, 1.68 s** on this
  fixture (`out/current_route_non_admin.json`).

### 5.2 Why `capture_owned_globals` costs five extra hydrations

`capture_owned_globals` (`managed_dashboard_guard.py:252-271`) loops over the binding's runtime
ids and, for each, calls `repo.get(object_id, db)` and then `db.refresh(obj)`. `Filter.dashboards`
and `Layout.dashboards` are `lazy="selectin"` (`filters.py:68-73`, `layout.py:62-67`), so loading
either object loads the **Dashboard** entity, and every `Dashboard` load fires the mapper's nine
`selectin` relationships (`dashboard.py:87-157`), including `aggregated_data` and `graphs` →
`Graph.aggregated_data`. Five owned objects (4 filters + 1 layout) therefore produce five
repetitions of the full tree (statements `[023]-[036]`, `[037]-[052]`, … in the capture), and
`db.refresh` adds a second partial load per filter. This is the part 194's "hydrated twice" did
not see. The count is not a constant: `capture_owned_globals` returns immediately when the
dashboard has no package binding (`managed_dashboard_guard.py:254-257`), so an **unmanaged**
dashboard is hydrated exactly twice (lock read + repository read — 194's figure), while this
managed package with 4 filters and 1 layout is hydrated **seven** times, and the number grows with
the package's filter count.

### 5.3 Scaling (synthetic, same fixture shape, 10× rows)

| Path | Rows | Elapsed | Statements | Graph/aggregate rows fetched | Delete parameter sets | Identity map peak | tracemalloc peak |
|---|---|---|---|---|---|---|---|
| current (service seam) | 19,800 | **34.15 s** | 141 | **277,354** | 19,836 | 19,800 `AggregatedData` + 11 `Graph` | **77.4 MB** |
| candidate + log cleanup | 19,800 | **0.043 s** | 2 | **0** | 2 | none (empty) | 284 KB |
| current (HTTP) | 1,980 | 1.68 s | 146 | 27,874 | 2,016 | 1,980 + 11 | — |
| candidate + log cleanup | 1,980 | 0.027 s | 2 | 0 | 2 | none | — |

Rows fetched scale exactly with the volume — **14× the retained row count** (7 hydrations × 2
collections: the dashboard's own aggregates and the graphs' aggregates); the candidate is flat.

### 5.4 Estimate at the 189 profile (571,683 retained rows) — **estimate, not measured**

Arithmetic from the measured per-row cost (19,800 rows), clearly marked as an estimate:

* app objects: **571,683 `AggregatedData` + ~11 `Graph`** (identity-map count equals rows, measured
  linearity);
* rows fetched: 7 hydrations × (571,683 dashboard aggregates + 571,683 graph aggregates) ≈
  **8.0 M rows** (measured 277,354 at 19,800 rows, ×28.9);
* per-row DELETEs: **571,683** parameter sets in one `executemany`;
* wall clock: 34.15 s × 28.9 ≈ **~16 minutes** for the delete alone, on this fixture shape and
  hardware, with no HTTP overhead;
* memory: my traced peak at 19,800 rows was 77.4 MB (≈3.9 KB per live row, which includes the
  19,800-entry delete parameter list). For the incident fixture, 189 measured arm C's anonymous
  memory going **118.8 MiB → 925.8 MiB in 9.3 s** with an **arm peak anon of 1018.3 MiB** (and a
  1 GiB cap) on the real 571,683-row dashboard
  (`.ai/research/189-dashboard-read-app-oom.md:36-42,441,446`; 584 MB of column data,
  1,071 B/row at `:120-121`). The two measurements are of different things; for the incident scale
  **189's 1018.3 MiB arm peak (925.8 MiB mid-series) is the anchor**, and this probe adds only the
  linearity check. Under the 1 GiB production cap, one pass of the tree already reaches the 189
  incident shape; seven passes plus 571,683 delete statements is strictly worse in time and churn,
  and cannot be rescued by a time budget because the work is synchronous inside the request.

---

## 6. Atomicity, in-flight work, sibling preservation, permissions, lock ordering, ownership

* **Atomicity — measured.** `test_atomicity_cleanup_failure` forces `cleanup_owned_globals` to raise
  after the repository flush. Result: HTTP **500** with the RFC 9457 body
  (`type .../internal_error`, `code INTERNAL_ERROR`, `detail "Dashboard deletion error"`), and a
  before/after comparison that is **equal field for field** for every table in the matrix (the
  artifact stores the two snapshots; the comparison is the one made here and in acceptance test #6,
  not a field the probe writes):
  dashboard, 11 graphs, 44 aggregates (11 graphs × 4), access, links, values, config, 3 logs, both
  batches, 4 members, 4 owned filters, 1 owned layout. `dashboard_service.py:382-384` rolls back and
  re-raises. The existing suite already pins the same seam from the other side
  (`tests/dashboard_packages/test_package_managed_guards.py:160-183`, a *late* cleanup failure).
* **In-flight batch — measured.** A `PREPARING` batch with an execution token and members:
  after the dashboard delete it survives with `dashboard_id = NULL`, `status = preparing`,
  `execution_token` intact. The worker's `managed_target` on the missing dashboard raises
  `DASHBOARD_NOT_FOUND` for the probe's **system-admin** actor
  (`ingestion_batch_service.py:149-152`; the heartbeat path calls it too,
  `ingestion_batch_worker.py:112-151`); a production (non-admin) uploader gets
  `PERMISSION_DENIED` first, because `authorize` runs before the `None` check and the delete
  cascaded the uploader's ACL rows away (§4). The batch fails either way. The publication
  transaction rolls back (`:324-326`), the failure handler records the terminal failure by
  **batch id** (`:487-524`), and I executed that call on the detached row: `fail_recorded: true`,
  `status: failed`, `execution_token: NULL`, `dashboard_id: NULL`. The batch is then returned by
  `cleanup_candidates` (dashboard-independent), so **the reconciler still owns the staging
  cleanup**. Detachment is not abandonment.
* **Sibling preservation — measured.** Every sibling row is unchanged in both current variants
  (`graphs.sibling 1`, `aggregated_data.sibling 4`, `dashboard_access.sibling 1`,
  `processing_logs.sibling 1`, `ingestion_batches.sibling 1`, `dashboards.sibling_exists true`).
* **Permissions — measured.** A non-admin with `admin` permission passes the route gate (2
  statements: user entity, ACL scalar) and the guard's `authorize` (role + ACL scalar); an admin
  would short-circuit the ACL scalar and issue the role read only.
  `require_dashboard_admin_access` maps a refusal to `PERMISSION_DENIED` (`deps.py:727-745`); the
  existing suite covers the 403/404 paths (`tests/test_dashboards_api.py:450-604`,
  `tests/test_refusal_code_normalisation.py:99-130`).
* **Lock ordering — measured.** `set_config('lock_timeout', …, true)` → `pg_advisory_xact_lock` →
  first dashboard read, all inside the caller's transaction; the transaction ends at
  `dashboard_service.py:380`. The commit issues no SQL after the last cleanup `DELETE`. The
  publication path takes the same lock before its own target read
  (`ingestion_batch_service.py:131-138`, `load_relationships=False`), so delete and publish
  serialise; the worker's heartbeat and status reads do not take it (pre-existing), and a slow
  delete holds the lock for its whole duration — today up to the 189-scale estimate above.
* **Package ownership — measured.** Ownership verification compares each runtime id's stored
  `name` with `pkg.<dashboard_id>.<key>` and raises `VALIDATION_ERROR "Package ownership drift"`
  on a mismatch (`managed_dashboard_guard.py:263-270`). The cleanup deletes only captured ids with
  no remaining references (`:273-283`), which is what preserves the shared layout/filter in §3.2.

---

## 7. The candidate, assessed

A single Core `DELETE FROM dashboards WHERE id = $1`:
**2 statements** with the explicit log cleanup, **zero** graph/aggregate SELECTs, **zero** ORM
objects allocated, 0.043 s at 19,800 rows, and — with the explicit log cleanup — rows
disposition-identical to today for every **dashboard-owned** table. It does **not** reproduce the
owned-globals disposition on its own: the probe measures the repository seam, so the 4 owned
filters and 1 layout are left behind (§3.3), which is why the composite keeps the guard's cleanup.
It does **not** avoid the database cascade work (the DB still deletes 1,980/19,800 child rows;
`pg_stat` shows the same tuples touched), but it removes all application materialisation, all
row-by-row `DELETE` traffic, and all seven passes.

Three things must be added for it to be behaviour-preserving, and each is small:

1. `DELETE FROM processing_logs WHERE dashboard_id = :id` **before** the dashboard delete. Ordering
   is load-bearing: after the FK has nulled the column the same statement matches **0 rows**
   (`candidate_wrong_order`, `late_log_delete_rows: 0`) and the logs stay detached.
2. The advisory lock must remain taken before the delete and held to commit (unchanged if the
   service keeps calling `lock_dashboard`).
3. `capture_owned_globals` / `cleanup_owned_globals` must remain, or owned globals leak
   (`candidate_*`: 4 filters + 1 layout remain with no reference). Keeping them is also what
   preserves the shared-global case.

The candidate does **not** require `passive_deletes=True` on the mapper, and no mapper cascade
should be changed: a Core `delete()` bypasses the unit of work entirely. No `after_delete` /
`before_delete` listener exists anywhere in `src/` (grep: no matches), so nothing depends on ORM
delete events.

Two facts the implementer must have before writing the change:

* **No existing test pins any delete disposition today.** `tests/test_dashboards_api.py:448-604`
  asserts status codes only; no test asserts graphs, aggregates, logs, batches or owned globals
  after a delete. The acceptance suite in §8 is therefore **net-new coverage, not a regression
  fence**: its disposition half already passes on today's code, and only its statement-profile half
  fails there.
* The ORM's redundant double `dashboard_access` delete (§5.1) makes one of the 2,011 delete
  parameter sets a no-op; do not "fix" that arithmetic to 2,010 in a future test.

---

## 8. Recommended narrow implementation (one candidate)

Three files, no schema, no mapper, no route, no response change.

**A. `src/mkobi/services/dashboard_service.py:373` — bound the lock read.**

```python
dashboard = await self.guard.lock_dashboard(dashboard_id, db, load_relationships=False)
```

`delete_dashboard` reads only the returned object's scalars (`id`, `config`), and
`load_relationships=False` is the established metadata contract
(`managed_dashboard_guard.py:138-139`, used by package apply and the worker). This removes the
14-statement, 3,982-row hydration in phase 4 and its four transitive loads. The instance then raises
`InvalidRequestError` on relationship access — the guard's documented contract — which is safe here
because nothing in the delete flow touches a relationship. Note that `capture_owned_globals` never
reads a dashboard relationship either: the tree arrives **indirectly**, because `repo.get(Filter)`
and `repo.get(Layout)` fire the `lazy="selectin"` back-reference `Filter.dashboards` /
`Layout.dashboards`, and each freshly loaded `Dashboard` re-fires its nine `selectin` loads. B is
therefore the fix for the five extra hydrations, for that reason; whether A *alone* would already
suppress them (the identity-mapped instance carries the `raiseload` state) is **unmeasured** — the
observed identity-map behaviour suggests it would not, and the composite statement-count test
(#1/#9) is what settles it. A cannot break anything functionally in this path: nothing reads a
refused attribute, and C replaces the entity read in the repository.

**B. `src/mkobi/services/managed_dashboard_guard.py:252-271` — project the ownership check.**

Replace `repo.get(object_id, db)` + `db.refresh(obj)` with a one-row `(id, name)` projection per
owned id (`select(Filter.id, Filter.name).where(Filter.id == object_id)` and the `Layout`
equivalent), keeping the identical ownership-drift exception and the same captured lists. This
removes the five extra full-tree loads (19,910 rows). No relationship is touched, so it is
compatible with A. `authorize(db, dashboard.id)` and the `package_binding(dashboard.config)` read
stay as they are.

**C. `src/mkobi/db/repositories/dashboard_repo.py:268-300` — set-based delete with an explicit
retention statement.**

```python
async def delete(self, id: UUID, db: AsyncSession) -> bool:
    """Delete a dashboard through the deployed foreign keys, row-by-row-free.

    The dashboard's graphs, aggregates, access rows, filter values, processing
    config and M2M filter links are removed by the deployed ``ON DELETE
    CASCADE`` rules; the ORM's ``delete-orphan`` cascades are deliberately not
    used here because they would load the whole retained volume first.

    ``processing_logs`` is deleted explicitly and *before* the dashboard row:
    its deployed rule is ``SET NULL``, which would retain the history, and the
    delete path's contract is that a dashboard's processing history dies with
    it. The statement must run first because the FK nulls the column.
    """
    try:
        await db.execute(
            delete(ProcessingLog)
            .where(ProcessingLog.dashboard_id == id)
            .execution_options(synchronize_session=False)
        )
        deleted = await db.execute(
            delete(Dashboard)
            .where(Dashboard.id == id)
            .execution_options(synchronize_session=False)
        )
        await db.flush()
        ...
        return deleted.rowcount == 1
```

Semantics preserved: `True`/`False` for found/not-found (route still maps `False` to 404), the
`SQLAlchemyError` logging-and-reraise wrapper, no commit (the service owns it), the advisory lock
and cleanup phases unchanged. `ingestion_batches` keep their `SET NULL` disposition; owned-global
cleanup runs after the dashboard row is gone, exactly as today, and its own reference checks
return the same answers. New imports in `dashboard_repo.py`: `delete` from `sqlalchemy` and
`ProcessingLog` from `mkobi.db.models.processing_logs`.

`synchronize_session=False` is prescribed, not cosmetic. `session.execute(delete(Entity))` defaults
to `'auto'`, which today *evaluates* these simple predicates in Python; a future non-evaluable
predicate would silently switch to `'fetch'` and add a `SELECT` that the DELETE-only assertions
cannot see. Pinning `False` (nothing in this path needs in-session synchronisation; the service
commits and returns a bool) plus the total-statement-count assertion in test #9 is what keeps the
statement profile honest.

Why A+B+C and not A+C: A+C alone leaves five full hydrations (19,910 of the 27,874 rows) and the
delete still costs seconds on a large dashboard — this is an **inference** from the indirect-load
mechanism, not a measurement, and test #1 on the composite settles it. B alone leaves the lock
read. C alone leaves both reads and only removes the third. The three changes are independent and
each is individually testable, but D3 makes the composite mandatory.

**Acceptance tests (statement-shape based).** Use the existing recorder
(`tests/test_aggregated_read_path.py::_StatementCounter`/`_normalize`) and the existing
atomicity/shared-global fixtures (`tests/dashboard_packages/test_package_managed_guards.py:160-202`).
Tests 1–3, 9 and 10 are profile/schema assertions; 4–8 and 11–13 are disposition and behaviour
coverage (net-new: nothing pins any disposition today, §7).

1. **Composite profile, whole route (A+B+C).** Populate a managed dashboard with 3 graphs × 50
   aggregate rows, access rows, filter values, config, 3 logs, one settled and one in-flight batch,
   and a sibling; run `DELETE /dashboards/{id}` through `authenticated_client`. Assert (a) zero
   statements after the advisory lock match `from aggregated_data` or `from graphs` (today: 14
   each); (b) every `FROM dashboards` statement is either the metadata lock read
   (`SELECT dashboards.<scalar columns> … WHERE dashboards.id = $1`) or the cleanup's
   layout-reference read (`… FROM dashboards WHERE dashboards.layout_id IN (…)`, **any**
   projection — the real statement selects all columns); (c) the total statement count is
   `<= N` with `N` pinned from the first green composite capture (test #9).
2. **No collection-loading shape between the advisory lock and the first `DELETE`.** Forbid
   `dashboard_id IN (`, `graph_id IN (`, `layout_id IN (`, the three association-collection joins
   (`JOIN dashboards AS`, `JOIN dashboard_access AS`, `JOIN users ON users.id =
   dashboard_access_1.user_id`), and `FROM processing_logs WHERE … IN` /
   `FROM dashboard_filter_values WHERE … IN`. **Explicitly allowed:** the two single-row
   `authorize` scalars — `SELECT users.role, users.is_active, users.force_password_change …
   WHERE users.id = $1` and `SELECT dashboard_access.permission … WHERE user_id = $1 AND
   dashboard_id = $2` — which `capture_owned_globals`' own `authorize` must keep.
3. **Delete shape:** exactly two `DELETE` statements against the dashboard's own rows, in this
   order — `DELETE FROM processing_logs WHERE processing_logs.dashboard_id = $1`,
   `DELETE FROM dashboards WHERE dashboards.id = $1`; the only other `DELETE`s are the
   package-global ones for unreferenced owned filters/layouts, all single-row; no `executemany`
   anywhere in the capture.
4. **Disposition matrix (pinned, not inferred):** after the call, `graphs`,
   `aggregated_data`, `dashboard_access`, `dashboard_filter_values`, `processing_configs`,
   `dashboard_filters` links and `processing_logs` counts for the target are 0;
   `ingestion_batches` rows still exist with `dashboard_id IS NULL` and unchanged `status`;
   `ingestion_batch_members` unchanged; the sibling is untouched row-for-row. This half passes on
   today's code; it is the **first** fence on these dispositions, not a regression fence.
5. **Shared globals:** with the sibling referencing the owned layout and one owned filter, both
   survive, the other owned filters are deleted, and the surviving layout keeps exactly the
   sibling as its referrer.
6. **Atomicity, both directions:** reuse `test_owned_global_delete_is_atomic` (late cleanup
   failure) unchanged; add the mirror case (failure before cleanup) — already demonstrated by this
   probe — and assert the before/after snapshots are equal field for field.
7. **Retention fence for the ordering trap:** a unit test that asserts the log statement is issued
   before the dashboard statement (order assertion on the capture), so a refactor cannot silently
   turn "logs deleted" into "logs detached".
8. **Non-owned globals (the legacy case).** A plain dashboard (no package binding) with a
   `layout_id` and one bound ordinary filter: after the delete, the dashboard and its
   `dashboard_filters` link are gone, and **both the filter and the layout are retained**
   (capture/cleanup do nothing without a binding). The package fixtures never cover this; the
   candidate must reproduce it.
9. **Total statement count.** Assert the whole request issues `<= N` statements, with `N` pinned
   for the fixture, so an injected `synchronize_session='fetch'` `SELECT` or a re-introduced
   hydration fails even when the DELETE assertions still pass.
10. **Bidirectional FK inventory.** For every FK whose `confrelid` is `'dashboards'::regclass`, the
    live `pg_constraint.confdeltype` equals the model column's declared `ondelete`; the reverse
    asserts every declared `ondelete` exists in the database; the referencing-table set equals the
    expected 8-table allowlist. The model side is read from `Base.metadata`, not a hand-written
    table.
11. **Post-delete orphan assertion.** Over the populated fixture: after the delete, no row in any
    of the eight child tables (and no member through its batch) references the deleted id; batches
    are detached, not orphaned. No schema assertion can express this, which is why it is separate
    from #10.
12. **Non-admin uploader on a detached batch.** With an `editor` uploader whose ACL rows the delete
    cascaded away, `managed_target` raises `PERMISSION_DENIED` (not `DASHBOARD_NOT_FOUND`); the
    batch still settles to `failed` and remains in `cleanup_candidates`.
13. Keep `tests/test_aggregated_read_path.py:1358-1396` green (graph delete still cascades its own
    rows; unchanged).

---

## 9. Retention contract (the paragraph a maintainer can rely on)

> Deleting a dashboard removes, in one transaction that holds the dashboard's advisory rebuild lock
> from before the first read to commit: its row, all of its graphs and every retained
> `aggregated_data` row, its `dashboard_access` rows, its `dashboard_filters` links and
> `dashboard_filter_values`, its `processing_configs` row, and all of its `processing_logs`; it also
> removes the dashboard's package-owned filters and layout when no other dashboard references them,
> and leaves any shared one in place under its `pkg.<dashboard-uuid>.<key>` name. It never deletes
> `ingestion_batches` or `ingestion_batch_members`: those rows survive with `dashboard_id` set to
> `NULL`, keep their frozen `context` and status, remain unavailable through the dashboard-scoped
> batch API, and remain owned by the reconciler for staging cleanup and terminal settlement. A
> missing dashboard yields `404 DASHBOARD_NOT_FOUND` and touches nothing; any failure after the
> deletes have been issued rolls the whole transaction back. The delete is the only place that
> removes a dashboard's processing logs *together with the dashboard* (the age-based
> `cleanup_old_logs` sweep is a separate, retention-window rule); the schema's
> `ON DELETE SET NULL` on `processing_logs` is therefore *not* the retention rule for dashboard
> deletion — the explicit statement in `DashboardRepository.delete` is.

**Superseded by 197 §12:** the deployed FK is now `ON DELETE CASCADE` (ratified policy); the `SET NULL` sentence above describes the schema as measured on `000000000003`, not the shipped contract.

**If the lead instead wants the deployed `SET NULL` to be honoured** (logs survive, appear on
`GET /api/v1/admin/logs/` with a null dashboard name, and are then aged out by
`DatabaseStarter.cleanup_old_logs`), that is a **retention change**, not a bug fix — and dropping
the `DELETE FROM processing_logs` statement is necessary but **not sufficient**, because
`Dashboard.processing_logs` stays `cascade="all, delete-orphan"` and any other ORM delete of a
`Dashboard` would still destroy the history. Retention also has to settle attribution: the log row
stores no dashboard-name snapshot, so a retained row renders as `dashboard_name = None`
(`processing_log_repo.py:155-158`). That is why D1 records it as its own task, with a mapper
decision (FK `CASCADE` so the schema tells the truth, or `passive_deletes=True` plus a deliberate
retention consumer) and an explicit approval.

**What the change does not buy.** The database work is unchanged: the deployed cascade still
touches the same child rows (at 19,800 rows the candidate's `pg_stat` shows 19,800 tuples touched,
against 277,354 rows read *and* the same deletes by the ORM today). The win is application
materialisation and round trips, not database I/O.

**One race worth stating.** A `processing_logs` row inserted between the explicit log `DELETE` and
the parent `DELETE` is `SET NULL`-ed and survives. Today's ORM has the same window (it deletes a
loaded set by id, then the parent), so this is unchanged by the recommendation and not a
regression.

---

## 10. Strongest argument against the recommendation

The change replaces the ORM unit of work with raw SQL, so correctness now depends on the
*deployed* foreign keys rather than on the mapper — and the two ways that can break are not the
same. A future child table **with** a FK but **no** `ON DELETE` action makes the parent delete
**fail loudly** (NO ACTION/RESTRICT raises at statement end): a 500 on a user path, visible
immediately. A future child table **without any FK** leaves **silent orphans**, and no
FK-inventory test can see a constraint that does not exist. The explicit `processing_logs`
statement is a second coupling: it must stay in sync with the FK's action and with its own
ordering before the parent delete; if that FK ever becomes `CASCADE` the statement is
redundant-but-harmless, while `RESTRICT` would break the delete.

D2's two conditions are therefore mandatory and complementary. The **bidirectional**
schema↔mapper test catches a new FK whose action is undeclared (and a declared action the database
lacks). The **post-delete orphan assertion** is the only check that can catch the missing-FK case,
because it asks the database what rows remain rather than what constraints exist. An inventory
test alone is insufficient in both directions: it cannot see an absent constraint, and it says
nothing about rows.

A reviewer could instead prefer mapper-level `passive_deletes="all"` on the six `Dashboard`
collections plus `db.delete(obj)`; that also avoids the load and keeps the unit of work, but it
rewrites declared cascade semantics on the model instead of one call site, still leaves
`processing_logs` detached (the FK rule applies, so the explicit statement is needed anyway), and
silently changes any future delete of a `Dashboard`. It remains a legitimate variant if the lead
prefers the ORM to own the delete; C is narrower because it changes only the one method that
performs this delete and leaves the mapper untouched.

---

## 11. Limits of this evidence

* **Synthetic data, one fixture shape.** A managed `theiss` dashboard with 11 graphs, 4 filters,
  1 layout, 3 access rows, 5 filter values, 3 logs and 2 batches. Real dashboards vary in graph
  count and package complexity; the per-owned-global multiplier is fixture-dependent (it equals
  the number of runtime ids in the binding plus one for the layout, and it grows with the
  package's filter count). The 571,683-row number is an **estimate** extrapolated from 19,800
  measured rows plus 189's measurement of the same tree; I did not run the incident fixture (no
  reference dashboard, no private-data replay, by instruction).
* **Delivered as one sequential run.** All load-generating checks ran sequentially in one
  container against one disposable database; nothing was measured under concurrency. The
  advisory-lock contention between a delete and a publish was reasoned from the shared
  `lock=True` call, not measured with two live sessions.
* **The composite A+B+C was not measured end-to-end.** Only the repository seam was executed. The
  composite's disposition identity is inferred from two verified facts (cleanup reads only
  `dashboard_filters`/`dashboards.layout_id` scalars and deletes by id; it runs after the dashboard
  row is already gone today), and must be measured by acceptance tests #1, #4 and #10–#12.
* **Memory.** `tracemalloc` covers only allocations made inside the delete window; the traced
  77.4 MB at 19,800 rows includes transient delete parameter lists and is not a direct measurement
  of steady-state RSS. The 1018.3 MiB arm peak / 925.8 MiB mid-series figures are borrowed from
  189, not re-measured.
* **Worker behaviour** was executed at the service/repository seam (`managed_target`,
  `repo.fail`, `cleanup_candidates`, `status`), not by running an RQ worker. The queue-level
  delivery behaviour is unchanged by any candidate and was not re-tested.
* **Permissions**: the route gate and the guard were exercised with an `editor` holding `admin`
  ACL (both issue the ACL scalar); the guard's admin short-circuit was exercised by the scaling
  scenario, whose actor is a system admin. The route's admin-bypass branch was not traced on this
  path; the existing suite covers the refusal paths.
* **Not measured:** the exact postgres plan of the cascade delete at 571k rows; the effect of the
  delete on concurrent readers; the win of `VACUUM`/bloat. The candidate's database work is
  genuine (same child rows deleted), only the application hydration and per-row round trips
  disappear.

---

## 12. What I could not resolve

* **Product intent for processing-log retention — settled for 195 by D1, open as its own task.**
  The schema, the repository's NULL branch and the ageing sweep all read as "retain history"; the
  mapper's cascade reads as "destroy it". D1 preserves today's destruction and records the
  contradiction as a separate decision (FK `CASCADE` so the schema tells the truth, or
  `passive_deletes=True` plus a deliberate retention consumer). What is still missing is that
  product decision itself, plus the attribution question a retained log would raise (no dashboard
  name is stored, so it would render as `dashboard_name = None`).
* **A batch listing for detached batches.** `GET /api/v1/admin/logs/` (admin) shows detached logs,
  but I found no admin listing for ingestion batches, so "the batch is still visible to operators"
  is **unverified**; only "still present, still cleanable, no longer reachable per dashboard" is
  demonstrated.
* **Large-volume delete traffic at 571k rows.** SQLAlchemy chunks `IN` lists by primary key, but
  this path's IN lists carry one or eleven keys, so nothing chunks there; the unmeasured risk is on
  the write side, where 571,683 delete parameters must cross the driver. The 19,800-row run stayed
  inside one `executemany`; at 571,683 rows the driver's per-statement parameter ceiling may force
  batching, adding round trips not present in this measurement (so the 146-statement and ~16-minute
  figures are lower bounds in shape). The candidate is unaffected: it sends one parameter.

---

## 13. Teardown and workspace integrity

* Before removal, the container held exactly the expected databases —
  `bidb_t195_schema` (my migrated-schema check, 0 dashboard rows), `bidb_test` (the container's
  template DB) and the PostgreSQL defaults — i.e. the harness had already dropped every per-run
  `bidb_test_*` database. The container was started without a data volume, so removing it removes
  the cluster.
* `docker rm -f mkobi-195-evidence-db` → `docker inspect mkobi-195-evidence-db` now returns
  `error: no such object`; `docker ps -a --filter name=195` and `--filter label=task=195` both
  return nothing; `Test-NetConnection 127.0.0.1 -Port 15499` → `False`. No volume was created for
  this work (`docker volume ls` has no task-195 volume; the single name containing "195" is an
  unrelated hash from another project).
* At research time no production file had changed: `git status --porcelain` was exactly
  ` M .ai/plans/codex/72-managed-import-performance.md` (pre-existing, not mine),
  `?? .ai/research/195-dashboard-delete-retention.md` (this report) and `?? .ai/tasks/todo/`
  (pre-existing). `git status --porcelain -- src tests alembic docs Makefile.ps1 pyproject.toml`
  was empty, so those trees were byte-identical to `HEAD`, and `git log -1` was still `0a7b3dfa`.
* **Closure (2026-12-02).** After the lead's review, the decision section above was added and this
  report corrected; the task file was then moved **byte-unchanged** to
  `.ai/tasks/done/195-decide-bounded-dashboard-deletion_DONE.yaml` and committed alone as
  `c3a0771d74f653502d5362741747fad7384e5679` (`docs(tasks): record 195 dashboard deletion retention
  decision`, one file, 75 insertions). The file's SHA-256 is
  `9034CF62F727C109A84DF2C201B3ED50544F341BBA2CEC003E0850ED79A49229` before and after the move,
  and the staged blob hash equals the working-tree hash (`bece0978…`), so no line-ending
  normalisation intervened. The research document stays untracked, like 184/185/188/189/191. No
  file under `src/`, `tests/`, `docs/`, `alembic/` or `.ai/plans/` was modified by this
  investigation or by the closure.

---

## 14. Evidence index

| File | Contents |
|---|---|
| `.ai/tmp/195-evidence/test_195_probe.py` | the six scenarios, recorder, phase marks, fixture, snapshots |
| `.ai/tmp/195-evidence/out/current_route_non_admin.json` | full HTTP DELETE, 1,980 rows: 146 statements with phase/params/rows, identity map per mark, before/after matrix |
| `.ai/tmp/195-evidence/out/current_route_shared_globals.json` | owned layout + one filter referenced by the sibling |
| `.ai/tmp/195-evidence/out/atomicity_cleanup_failure.json` | injected cleanup failure: 500, before == after |
| `.ai/tmp/195-evidence/out/candidate_no_log_cleanup.json` | bare set-based delete: logs detached, globals leaked |
| `.ai/tmp/195-evidence/out/candidate_with_log_cleanup.json` | set-based delete + explicit log cleanup: dashboard-owned rows identical, owned globals leaked (repository seam only) |
| `.ai/tmp/195-evidence/out/candidate_wrong_order.json` | cleanup after the parent delete matches 0 rows |
| `.ai/tmp/195-evidence/out/scaling_current.json` | 19,800 rows: 34.15 s, 277,354 rows fetched, 77.4 MB traced |
| `.ai/tmp/195-evidence/out/scaling_candidate_with_log_cleanup.json` | 19,800 rows: 0.043 s, 2 statements |
| `.ai/tmp/195-evidence/out/worker_detached_batch.json` | missing-target error, detached-batch status error, failure settlement, cleanup candidates |
| `.ai/tmp/195-evidence/{numbers,summarise,profile,range,head,inspect,verify_sums}.py` | deterministic extractors used for the tables above |

*Signed: DeepSeek V4.1 Flash (investigator), 2026-12-02. Every claim above names the file, line,
artifact or executed check that supports it.*
