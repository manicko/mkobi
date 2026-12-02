# Task 197 — processing-log retention policy after dashboard deletion

**Investigator:** DeepSeek V4.1 Flash (subagent), 2026-12-02.
**Task:** `.ai/tasks/todo/197-decide-processing-log-retention-policy.yaml` (research, P09).
**Resolves:** `.ai/research/195-dashboard-delete-retention.md` — Decision of record **D1**, §4 and §9;
`.ai/tmp/validate-195.md` — F3/F4, F11, warnings 1–2, Q1.
**Decision required:** one retention policy for `processing_logs` when a dashboard is deleted, with one
named owner who must approve it. No production code, migration, data, test or task file was changed by
this investigation.

**Verdict: `RESEARCH_COMPLETE`.** Recommend **Option A — the deployed foreign key becomes
`ON DELETE CASCADE` and the schema is made to tell the truth**, implemented as one constraint swap plus
one model `ondelete=` change. Recommendation in one paragraph and the strongest argument against it are
in §7 and §10.

**Coordination note.** Task 196 was implementing in this working tree throughout. It has already landed
(`git status --porcelain` at the time of writing: ` M src/mkobi/db/repositories/dashboard_repo.py`,
` M src/mkobi/services/dashboard_service.py`, ` M src/mkobi/services/managed_dashboard_guard.py`) the
explicit `DELETE FROM processing_logs … WHERE dashboard_id = :id` **before** the Core `delete(Dashboard)`
in `DashboardRepository.delete` — i.e. 195's §8 C. No load-generating check, container, database, import
or test run was performed by this investigation, and no file 196 is editing was written to (§9).

---

## 1. What is being decided, and what is not

The question is narrow and has one sentence: **when a dashboard row is deleted, do its
`processing_logs` rows die with it, or survive with `dashboard_id = NULL`?**

Three things are *not* part of it and are recorded here only to keep them out:

* **The processing-log age window.** Its size is not being decided here — it is already ruled and
  implemented at 90 days (`LOGS_RETENTION_DAYS`, `config.py:78-81,802-804`). But the **fact that the
  Product Owner has called retention windows "policy rather than implementation detail"**
  (`.ai/plans/decisions/PO-2026-10-03-product-owner-rulings.md:83-96`) is material and is treated in
  §7.2: a dashboard deletion ends a log row's life *before* that window, so the exception is a
  policy statement, not a code detail.
* **`ingestion_batches` retention.** A different contract with its own attribution and cleanup owner
  (§6). Its `SET NULL` is correct and must not be touched.
* **Bounded-delete performance.** 195/196 own that. This decision changes *what the schema says*, not
  how many rows are touched; the database work of a dashboard delete is identical under both options.

## 2. The contradiction, precisely, and which side has ever fired

Two declarations, opposite intents, one table:

| Where | Declaration | Intent it states |
|---|---|---|
| Deployed DDL, `alembic/versions/000000000000_initial_schema.py:233-244` (FK at `:235`) | `dashboard_id UUID REFERENCES dashboards(id) ON DELETE SET NULL` | history outlives the dashboard |
| ORM, `src/mkobi/db/models/processing_logs.py:37-41` | `ForeignKey("dashboards.id", ondelete="SET NULL")` | (same — the mapper agrees with the DDL here) |
| ORM, `src/mkobi/db/models/dashboard.py:143-149` | `processing_logs = relationship(…, cascade="all, delete-orphan")` | history dies with the dashboard |

(The task text cites `alembic/versions/010_initial_schema.py`; the file in this tree is
`alembic/versions/000000000000_initial_schema.py` — the chain was collapsed into a single baseline,
`000000000000` → `000000000001` → `000000000002` → `000000000003`, head `000000000003`.)

**Which side has ever fired.** `ON DELETE` actions in PostgreSQL apply only to child rows that exist at
the instant of the parent `DELETE` statement. The application's only dashboard-delete path has always
removed the child rows *first*, in the same transaction, so the rule has had nothing to act on:

* Before 196 (committed `HEAD` behaviour): `db.delete(dashboard_obj)` → the unit of work loads the
  `processing_logs` collection and emits `DELETE FROM processing_logs WHERE processing_logs.id = $1`
  (executemany, one parameter set per log) *before* the parent `DELETE`. 195 measured exactly this
  (`195:168`, evidence `out/current_route_non_admin.json:1470-1474`; after snapshot: 0 attached **and**
  0 detached). `validate-195.md` ("Rejected as findings") tried to break that reading and could not:
  the claim "`processing_logs` are actually retained today; the ORM delete evidence is misread" was
  rejected against the statement text and the after-snapshot.
* After 196 (working tree, uncommitted): `DashboardRepository.delete` issues
  `delete(ProcessingLog).where(ProcessingLog.dashboard_id == id)` first, then
  `delete(Dashboard).where(Dashboard.id == id)` (`dashboard_repo.py:297-307`). Same outcome, same
  ordering, now explicit and documented in the method docstring.

So the `SET NULL` rule has **never** fired for a log in a production path. It is exercised only where
something deletes a dashboard row *without* going through `DashboardRepository.delete`:

* test teardown, which uses Core deletes against the real schema — `tests/test_dashboards_api.py:268-277`
  and `tests/test_graphs.py:38-51`. These are the only places in the tree where the deployed
  `SET NULL` for `processing_logs` actually runs. Consequence: test databases accumulate detached log
  rows, which is why `tests/test_processing_logs.py` creates rows with `dashboard_id=None` in 14 places
  and why the retention test plants them deliberately (`tests/test_starter.py:1155-1183`). **Detached
  logs existing in a test database proves nothing about production.**
* There is no other production path. Grep of `src/` for `DELETE FROM dashboards`,
  `delete(Dashboard)`, `db.delete(dashboard…` and `dashboard_repo.delete` yields exactly one production
  statement pair (the repository method above) and no raw-SQL dashboard delete anywhere; no
  `before_delete`/`after_delete` listener exists (`195:466-469`).

**Can a detached log exist today?** Yes, but only through one residual window, and only transiently:

1. A `processing_logs` row is inserted for dashboard *X* and committed **after** the delete's
   `DELETE FROM processing_logs …` statement and **before** its `DELETE FROM dashboards …` statement.
   The parent row still exists at that moment, so the insert succeeds; the parent `DELETE` then nulls
   the column. 195 documented the same window for the ORM implementation (`195:672-675`) and for the
   candidate. It is now the only producer, because `legacy_upload` — the admission path that creates
   log rows (`data_service.py:206`) — does **not** take the dashboard advisory lock
   (`managed_dashboard_guard.py:239-250`, no `acquire_dashboard_rebuild_lock`), so delete and admission
   are not mutually excluded (contrast the publication path, which does take it, `195:137-141`).
2. An out-of-band `DELETE FROM dashboards` by an operator or a future script. None exists in the tree.

The window is two statements wide, so the expected population is near zero but not provably zero. It
cannot be measured from the repository; the check is a single read-only query (§7.4).

**Real-world effect of the contradiction.** It is not a live misbehaviour; it is a live *trap*:

* The schema, the docs (`docs/09-database/schema-processing.md:234-260`, "Processing History",
  "Associated dashboard (optional)") and the repository's NULL branch all promise retention that has
  never happened.
* A future caller that deletes a dashboard without the ORM cascade silently changes the retention
  contract — this is not hypothetical: 195 **measured** it happening when a Core
  `delete(Dashboard)` was tried (`195:217-221`, `out/candidate_no_log_cleanup.json`: 3 logs detached).
  196 now depends on an ordering that the schema does not express: "the log statement must run before
  the parent delete, because after the FK has nulled the column the same statement matches 0 rows"
  (`195:457-459`, `out/candidate_wrong_order.json`, `late_log_delete_rows: 0`).
* The mapper still says `delete-orphan`, so any future ORM `db.delete(dashboard)` destroys logs again —
  and 196's path no longer consults the mapper at all, so the two mechanisms now live in different
  code bases (schema vs mapper) with nothing testing their agreement. 195 D2(a)'s bidirectional FK
  inventory test is the fence that does not exist yet.

**Anything 196 changes about this analysis.** One thing, and it matters: after 196 the delete path is a
**Core** `delete(Dashboard)`, which bypasses the unit of work entirely. So `cascade="all, delete-orphan"`
on `Dashboard.processing_logs` has **no effect on dashboard deletion any more**; the only thing that
destroys logs on that path is 196's explicit statement, and the only thing that would retain them if
that statement were dropped is the FK. The contradiction is therefore now *between the schema's
`SET NULL` and a hand-written statement*, and the mapper cascade is a dormant second contradiction
waiting for the next ORM delete.

## 3. Readers and attribution: does retention have a consumer?

Every code path that reads `processing_logs`, and what it does with a detached row:

| Reader | Entry point | Reaches a detached row? | Attribution it can show |
|---|---|---|---|
| Admin log list | `GET /api/v1/admin/logs/` → `ProcessingLogRepository.get_filtered` (`api/routes/processing_logs.py:33-96`; `processing_log_repo.py:163-225`) | **Yes, mixed into the unfiltered list.** When `dashboard_id` is absent the repository applies **no** dashboard predicate (`:183-187`), so detached rows appear among attached ones. There is **no filter that selects them**: the query parameter is `UUID \| None` (`routes:41-44`), so "no dashboard" is unexpressible through the API. | `dashboard_name = None` (`:223`, `ProcessingLogRead.dashboard_name` is derived from the relationship, `models/processing_logs.py:82`; the frontend renders `'N/A'`, `frontend/src/features/admin/ui/LogViewer.tsx:28,66`). `dashboard_id` is `None` too. Nothing else on the row identifies the dashboard. |
| Admin log detail | `GET /api/v1/admin/logs/{log_id}` → `get_by_id` (`processing_log_repo.py:271-302`) | Yes, by id | same: name `None` |
| Uploader status poll | `GET /api/v1/upload/status/{task_id}` → `DataService.get_processing_status` (`data_service.py:526-544`) | **No — it refuses.** `if log.dashboard_id is None: raise AppException(VALIDATION_ERROR, "Processing log has no associated dashboard")` (`:536-540`) | n/a |
| Worker | `_update_processing_log_status(task_id, …)` (`workers/data_worker.py:391-463`) | **Writes** to a detached row without objection (it selects by log id only) | n/a (write path) |
| Reconciler, terminalisation | `cleanup_stale_processing_logs`, `mark_orphaned_uploaded_logs_failed` (`data_worker.py:476-542,545-…`) | **Writes**: dashboard-independent `UPDATE … WHERE status = … AND started_at < cutoff` | n/a |
| Reconciler, age-out | `DatabaseStarter.cleanup_old_logs` (`db/starter.py:771-802`) | **Deletes** terminal rows, dashboard-independent | n/a |
| Dashboard detail / any dashboard-scoped surface | — | **No such reader exists.** There is no `GET /dashboards/{id}/logs`; grep of `api/routes/dashboards*.py` for log reads returns nothing; `get_by_dashboard`, `get_latest_by_dashboard`, `get_processing_logs_by_dashboard`, `get_processing_logs_by_status` are declared on the service/repository interfaces and implemented, with **no production caller** (`interfaces/service_interfaces.py:636,645`; `processing_log_service.py:76-88`). | n/a |
| Single-log delete | `ProcessingLogService.delete_processing_log` (`processing_log_service.py:126-143`) | **No — it refuses** (`VALIDATION_ERROR`, `:135-139`) — and it has **no route caller** at all; the log router exposes only two `GET`s. | n/a |
| Repository bulk delete | `ProcessingLogRepository.delete(dashboard_id, db)` (`:304-333`) | keyed by `dashboard_id`, so it can never match a detached row | n/a |

**Statement, plainly, with the citations above: retention as currently modelled has no consumer.**
The only surface that can display a retained log is the admin list, and what it can display is a row
whose dashboard is `None` in both the column and the derived name — the `SET NULL` action destroys the
single identifier the row had. The log table stores no dashboard-name snapshot and no other
attribution: its full column set is `id, dashboard_id, status, message, started_at, finished_at,
error_code, detail` (`schema-processing.md:251-260`; `docs/03-processing/processing-api.md:331` —
"There is **no durable filename anywhere**. `processing_logs` stores no name and no path";
`docs/03-processing/file-cleanup.md:140-146` — "**No name or path column is being added** to
`processing_logs`, and none exists"). The uploader who produced the row cannot read it
(`data_service.py:536-540`), and no API can delete it individually.

This is the decisive asymmetry with `ingestion_batches`, and it is not an accident of implementation:
a batch **copies its dashboard identity into `context` JSONB** so the worker can still name the target
after the FK is nulled (`195:295-299`), and it hands cleanup to a dashboard-independent reconciler
(`ingestion_batch_repo.py:652-681`). Nobody built either half for logs. The schema models the retention
*shape* (nullable FK) without the retention *content* (attribution) or the retention *owner* (a
pruner). That is why D1 calls the retained form "unattributable today" (`195:33-37`).

## 4. The age-based cleanup that already exists

A retention decision that ignores this would duplicate it, so it is stated first.

**The rule, in code.** `DatabaseStarter.cleanup_old_logs` (`db/starter.py:771-802`):

```sql
DELETE FROM processing_logs
WHERE status IN ('completed','failed')
  AND (finished_at < :cutoff
       OR (finished_at IS NULL AND started_at < :cutoff))
```

* **Window:** `logs_retention_days`, default **90**, `LOGS_RETENTION_DAYS_DEFAULT` (`config.py:78-81`,
  field `:802-804`, wired at `app.py:103`). `<= 0` disables the sweep (`starter.py:780-781`). The figure
  is attributed to the Product Owner in the deployment derivation (`docs/10-deployment/deployment.md:629-632`,
  "processing logs 90 days … ruled (`DP-10-7` / `DP-11-H`, Product Owner, 2026-10-03)").
* **Scope:** **terminal rows only.** A row in `started`, `queued`, `uploaded` or `processing` is never
  deleted by it, at any age.
* **Dashboard-independent:** no `dashboard_id` predicate at all. Attached and detached rows age out
  identically — the sweep is the one mechanism that already treats a detached log as a first-class row.
* **When:** from `DatabaseStarter.startup()` (`starter.py:287-288`) — i.e. **once per application
  process start**, not on a timer. A deployment that never restarts never runs it.
* **Test fence:** `tests/test_starter.py:1121-1249` pins terminal-scoping and the null-`finished_at`
  arm (and plants rows with `dashboard_id=None`); `tests/test_config.py:2620-2650` pins the 90 default.

**What else touches log rows on a timer (and does not delete them).** Two sweeps on the lease-guarded
reconciler tick (`STALE_PROCESSING_CLEANUP_INTERVAL_SECONDS`, 300 s):
`cleanup_stale_processing_logs` flips `processing` → `failed` past
`STALE_PROCESSING_TIMEOUT_MINUTES` (30) — `data_worker.py:476-542`; `mark_orphaned_uploaded_logs_failed`
flips legacy `uploaded` → `failed` on the same horizon — `:545-…`; `queued` is deliberately **never**
swept (`:550-557`, "ageing a queued row to FAILED is the defect TOPO-103 fixes"). Documented at
`docs/06-backend/architecture.md:373-400` and `docs/03-processing/file-cleanup.md:184-233`.

**Net effect — the pruning story that actually exists:**

| Row state | Reached by any age mechanism? |
|---|---|
| `completed` / `failed`, older than 90 d | **yes** — deleted by `cleanup_old_logs` **at the next process start** |
| `processing` / `uploaded` older than 30 min | not deleted; it is *terminalised* (`failed`), and then deleted 90 days later at a restart |
| `started` / `queued`, any age | **no mechanism deletes it, ever.** Not terminalised by the two sweeps, not age-deleted by the retention sweep. (`started` is normally rewritten to `queued` inside the same admission transaction, `file_processing.py:199-227`, so **`queued` is the realistic case**: the accept path commits it, then moves the file and enqueues — a delete in that window leaves a `queued` row) |

That last row of the table is the fact that decides Option B (§5.2): a detached `started`/`queued` row
would be **immortal**, and the codebase has no owner for it.

## 5. The two options, on the required dimensions

Both options start from the post-196 code: an explicit log `DELETE` before a Core dashboard `DELETE`.

### 5.1 Option A — schema-enforced deletion

**Change:** `ALTER TABLE processing_logs` swaps the FK to `ON DELETE CASCADE`; the model's
`ForeignKey(..., ondelete="CASCADE")` follows so the mapper agrees; 196's explicit statement becomes
redundant.

| Dimension | A |
|---|---|
| **User-facing behaviour** | **None.** Today's runtime disposition is deletion (measured, `195:168`); A makes the database perform the same deletion instead of the application. No endpoint, status code, payload or UI changes. The admin log list loses nothing, because no row for a deleted dashboard exists today either. |
| **Already-detached logs** | **Untouched by the swap.** `CASCADE` never acts on a row whose FK is already `NULL` (there is no parent to cascade from). Existing detached rows therefore survive the migration and stay exactly as unattributable as they are now. A therefore needs an explicit data decision (§7.4): count them, then either delete them once or accept them. If the count is 0 — which the single producer in §2 makes plausible — the migration is a pure no-op constraint swap. |
| **Attribution** | Unchanged and no longer needed: there is no detached population left to attribute. The invariant is "a log row always names a live dashboard", which is what every reader already assumes (the status endpoint's `dashboard_id is None` refusal becomes unreachable except for rows predating the migration). |
| **Retention window** | Logs live as long as their dashboard, **and no longer than the existing 90-day terminal cap** for `completed`/`failed` rows — the existing sweep, unchanged, un-duplicated. Deleting a dashboard removes whatever remains of its history, immediately and atomically. |
| **Migration compatibility** | No backfill is required *to change the constraint*: every non-null `dashboard_id` satisfies the current FK (guaranteed by it), and `NULL`s are legal under both actions, so `ADD FOREIGN KEY … ON DELETE CASCADE` cannot fail validation. It is one `DROP CONSTRAINT` + `ADD CONSTRAINT` pair (`processing_logs_dashboard_id_fkey`, the default name created by the inline reference at `initial_schema.py:235`), applied by the existing `alembic upgrade head` path (`starter.py:604-625`), with the same privileges the current migrations already need. Cost: one `ACCESS EXCLUSIVE` lock on `processing_logs` for the duration of the FK validation scan — proportional to the 90-day-bounded table size, and it blocks concurrent log insert/update for that instant. Existing detached rows are the *only* data question, and they are a separate one-time statement, not a backfill. |
| **Operator impact** | One migration on a bounded table; no new setting, no new job, no new failure mode, no change to the 90-day sweep, no change to `ingestion_batches`. Requires a **release-ordering rule** (§8) because 196's explicit statement is what keeps an un-migrated database correct. |
| **Smallest acceptance check** | One test that bypasses the ORM entirely: insert a dashboard with two logs, `await db.execute(delete(Dashboard).where(id == X))`, then assert `count(processing_logs WHERE dashboard_id = X) == 0` **and** that the global `count(WHERE dashboard_id IS NULL)` did not change; plus `SELECT confdeltype FROM pg_constraint WHERE conname='processing_logs_dashboard_id_fkey'` is `'c'` and `Base.metadata` declares `ondelete="CASCADE"` for that column. This fails today (2 detached), passes after the migration, and does not involve the route, the service, 196's code, or any fixture beyond a dashboard and two logs. |

### 5.2 Option B — deliberate detached retention

**Change:** keep `SET NULL`; remove 196's explicit statement; make the mapper stop destroying logs on
any ORM delete (`passive_deletes=True` on `Dashboard.processing_logs`, or equivalent). Then supply a
consumer and a pruner for detached rows.

| Dimension | B |
|---|---|
| **User-facing behaviour** | **A new, visible behaviour, and a mixed one.** Deleting a dashboard starts leaving log rows behind. The admin log list shows them as `Dashboard = N/A` (`LogViewer.tsx:66`). The uploader who was polling `GET /upload/status/{task_id}` for an in-flight run stops getting a status and starts getting **`422 VALIDATION_ERROR` "Processing log has no associated dashboard"** (`data_service.py:536-540`) — a *new* error for a user who was mid-upload when someone deleted the dashboard. Today that user gets `404 NOT_FOUND "Task not found"` (row deleted) or, if the row survives the race, the same 422. Neither is good; B makes the 422 the normal outcome. |
| **Already-detached logs** | Become visible, but only the terminal ones gain a defined lifetime: they age out with the existing sweep. Non-terminal ones become permanent (see the retention-window row). B's one genuine benefit for existing data is that a human can read a failure message that is currently impossible to produce. |
| **Attribution** | **None is added by the modelled change.** The FK action is the *thing that erases* the identifier, so "keep `SET NULL`" cannot retain attribution; the row keeps no dashboard name and no dashboard id. B therefore delivers retention **volume**, not retention **value**. A real retention feature needs a schema addition in the same task — a dashboard-name/uuid snapshot column populated at `create_log` time, or a soft-delete/archive row — plus a decision about whether a deleted dashboard's name may still be displayed (it may have been the point of deleting it). That is beyond "keep `SET NULL`", and it is not in either option as posed. |
| **Retention window** | **Not 90 days.** Terminal detached rows age out with the existing sweep (90 days, at a restart). **Non-terminal** detached rows — `started`, `queued`, and `processing`/`uploaded` whose worker never comes back — are reached by **no deleting mechanism at all** (§4, last table row). Today that is masked because the ORM destroys them; under B they accumulate permanently, and the only surfaces that can see them are the unfiltered admin list and a direct SQL query. B must therefore *add* a pruning rule (e.g. extend `cleanup_old_logs` to non-terminal detached rows past the horizon) and an owner for it. |
| **Migration compatibility** | No schema change, so no migration — the cheapest migration story of the two. But the mapper change is a **behaviour change for every future `db.delete(dashboard)`**, not just this call site, and it must be reconciled with `cascade="all, delete-orphan"` (`dashboard.py:143-149`) or the two keep contradicting each other while now both being reachable. Also: existing detached rows (if any) become permanent unless the new pruning rule reaches non-terminal ones. |
| **Operator impact** | A new unbounded table population with no dashboard to bound it; the admin list slowly fills with `N/A` rows that cannot be filtered, linked or deleted individually; the 90-day figure in the deployment budget (`deployment.md:629-642`) stops being a bound for this table. No migration, but a standing data-hygiene obligation. |
| **Smallest acceptance check** | Two assertions in one test: (1) Core `delete(Dashboard)` leaves both logs with `dashboard_id IS NULL` (fails today); (2) an ORM `db.delete(dashboard)` on a second dashboard also leaves its logs (fails today without `passive_deletes`). Plus a third that pins the pruning rule, which must be **written** — `cleanup_old_logs` with an old `finished_at` deletes the terminal detached row and, by policy, does X with the `queued` one. X does not exist yet. |

### 5.3 Comparison in one line each

* **A** = "make the schema say what the system has always done", one migration, zero user-visible
  change, no new data population, no new consumer, no new pruner.
* **B** = "start retaining processing history", no migration, one new user-visible error, a permanently
  unattributable row population, and a pruning rule plus an attribution column that the option as posed
  does not include.

## 6. `ingestion_batches` — deliberately out of scope

Kept separate because the contract is genuinely different, and because its `SET NULL` must not be
collateral damage of this decision (`195:269-306`):

| | `processing_logs` | `ingestion_batches` |
|---|---|---|
| ORM relationship on `Dashboard` | yes, `delete-orphan` (`dashboard.py:143-149`) | **none** |
| Deployed FK | `SET NULL` | `SET NULL` (`db/models/ingestion_batch.py:35-36`) |
| Attribution after detach | **none** — the column is the only identifier | **`context` JSONB carries `dashboard_id`** (`195:295-299`) |
| Reachable when detached | admin list only, unattributable; the uploader's status poll refuses | per-dashboard batch API refuses (by design); the reconciler reaches it |
| Cleanup owner | nobody (age sweep, terminal only) | `IngestionBatchReconciler`, `cleanup_status`/`cleanup_deadline`, dashboard-independent |
| Why detached | never intended; an accident of the two declarations disagreeing | **by design**: the batch must finish its failure/cleanup duties after the dashboard is gone |

The contrast is the argument, not a precedent to copy: the one table in this schema that deliberately
retains across dashboard deletion carries its own attribution and its own cleanup owner. `processing_logs`
carries neither, so "do what the batches do" is not available as a retention story.

## 7. Recommendation

### 7.1 The policy

**Adopt Option A.** `processing_logs.dashboard_id` becomes `ON DELETE CASCADE` in both the deployed
schema and the model; deleting a dashboard destroys its processing history, in the same transaction,
with the database enforcing it and the schema saying it. Retention for a live dashboard is unchanged
and stays bounded by the existing 90-day terminal sweep. 196's explicit log `DELETE` becomes redundant
and is kept for one release as the deploy-order safety net, then removed (or kept permanently with a
comment — it is one statement; see §8).

This is the **conservative** choice in the sense that matters here: it changes no observable behaviour,
adds no data population, adds no obligation, and is reversible at the schema level (a later task can
swap back to `SET NULL` and add attribution). Option B is the opposite: it is a *new feature*
("retain a deleted dashboard's processing history"), and the form modelled in the schema does not
deliver the feature's value — it delivers rows nobody can attribute and, for non-terminal states,
nobody can delete.

**Until this is ruled, nothing changes.** 196's explicit log `DELETE` and the deployed `SET NULL` stand
as they are; the acceptance criterion for this task is that the decision is *recorded* before any code
or migration is scheduled, not that it is implemented now.

### 7.2 The owner who must say yes — and the honest state of the intent

**The Product Owner** must say yes. The recorded intent is easy to over-read and easy to under-read, so
it is stated exactly:

* **A Product Owner has ruled the retention *window*, and has ruled that it is policy.**
  `.ai/plans/decisions/PO-2026-10-03-product-owner-rulings.md:83-96`, **Q2 — Disk budget and retention**:
  "Retention: temporary files **24 hours**, processing logs **90 days**", with the **verbatim intent**
  "the budget is a commitment, enforced at the point of admission, and **the retention windows are
  policy rather than implementation detail**". Decision `D-05-J` on the same page adds that
  `cleanup_old_processing_logs` "is retained with a **90-day** window and **must actually run**".
  Propagated as `DP-10-7` / `DP-11-H` (`ADJUDICATED-2026-10-03-product-owner-rulings.md:421-440`) and
  quoted downstream in `docs/10-deployment/deployment.md:629-632` and `config.py:78-81`.
* **No Product Owner has ruled the *deletion trigger*.** Q2 is a disk-budget question and `D-05-J` is
  "do not delete these two cleanup functions"; neither asks or answers what happens to a dashboard's
  logs when the dashboard is deleted. Neither names dashboards, deletion, retention-on-delete or
  cascades. The code that implements the deletion carries no PO attribution anywhere: the deletion
  contract is stated only in 195 D1 and, since 196, in a repository docstring.
* **What that means, honestly.** The PO's sentence creates a *presumption* that a processing-log row
  lives for 90 days, and dashboard-lifetime deletion is an **exception** to it. That exception is what
  the system has done since its first commit and it is what D1 preserves, but it is a deviation from a
  window the PO has called policy, and it is currently written down nowhere except in this evidence
  chain. It must be **ratified explicitly**, in the same register, as a one-line exception
  ("deleting a dashboard is an explicit deletion trigger that overrides the 90-day window for that
  dashboard's logs"), not left as an engineering default. Note also that Option B as posed does not
  honour the 90-day policy either: non-terminal detached rows are never pruned (§5.2), so it trades a
  documented early-deletion exception for an unbounded population.
* **The engineering decision of record already answers the deletion half:** 195 D1 (`195:28-41`) records
  "logs are deleted; the schema/mapper contradiction is a defect to be resolved in its own task … decide
  whether the FK becomes `ON DELETE CASCADE` (so the schema tells the truth) or the mapper becomes
  `passive_deletes=True` with deliberate retention — and then something must consume detached logs".

Therefore: **Option A is the schema-level completion of D1's recorded decision, and it keeps the PO's
90-day policy for every log that has a living dashboard. It needs one narrow PO ratification** — the
exception sentence above. **Option B needs a considerably larger product decision:** a new retention
feature, an attribution decision (the FK action destroys the only identifier and no name is stored,
§5.2), a pruning owner and rule for non-terminal rows, and acceptance of an unbounded tail. If no PO
statement is obtainable, A stands on D1 and on the fact that it changes no observable behaviour; it
must not, however, be shipped as if the PO had never spoken about log retention.

### 7.3 Smallest acceptance check for the recommended policy

One test, real PostgreSQL, migrated schema, no fixture heavier than a dashboard and two rows:

1. insert dashboard *X*, one `completed` log and one `processing` log for *X*;
2. record `n_null = count(*) FROM processing_logs WHERE dashboard_id IS NULL`;
3. `await db.execute(delete(Dashboard).where(Dashboard.id == X))` — a Core delete, i.e. **no ORM
   cascade, no route, no service**;
4. assert `count(*) FROM processing_logs WHERE dashboard_id = X` is `0`;
5. assert `count(*) FROM processing_logs WHERE dashboard_id IS NULL` is still `n_null` (nothing was
   detached instead of deleted);
6. assert `confdeltype = 'c'` for `processing_logs_dashboard_id_fkey` and that `Base.metadata` declares
   `ondelete="CASCADE"` for that column (the bidirectional half that stops the two declarations drifting
   apart again).

It fails on today's tree at steps 4/5 (2 detached) and at step 6; it passes after the migration. It is
also the check that makes 196's implicit ordering dependency safe to relax.

### 7.4 What existing data needs under Option A

1. **Measure first** (read-only, no locks beyond a scan, safe to run on the deployed database):
   ```sql
   SELECT status, count(*) AS rows, min(started_at) AS oldest
   FROM processing_logs WHERE dashboard_id IS NULL GROUP BY status ORDER BY status;
   ```
   This is the one fact this investigation could not obtain (§9). It decides whether the next step is
   needed at all.
2. **If the count is 0** — likely, given the two-statement window is the only producer — the migration
   is a pure constraint swap and no backfill exists.
3. **If the count is > 0**, two approved choices; neither is a schema backfill:
   * **delete them once** in the release that carries the migration, as a separate, separately approved
     statement (`DELETE FROM processing_logs WHERE dashboard_id IS NULL`). Defensible: no reader can
     attribute them, the uploader's status endpoint refuses them, no API can delete them individually,
     and they are invisible except as `N/A` rows in an unfiltered admin list. This is a
     **data-destruction** step whose approval is distinct from the constraint swap's — keep it out of
     the schema migration file and out of the migration's transaction.
   * **accept and leave them**: they are then inert until the 90-day sweep takes the terminal ones;
     non-terminal ones would remain forever, so this arm should be time-boxed by an explicit follow-up.
   Recommendation: measure, and if non-zero delete them once with recorded approval, because otherwise
   A's invariant ("a log row always names a live dashboard") is false for an unbounded tail.
4. **No other data work exists.** No column, index, trigger or enum changes; `idx_processing_logs_dashboard_id`
   stays (it serves the cascade and the repository filters).

## 8. Rollout sequencing for Option A (the only non-trivial part)

The FK swap and 196's explicit statement are *both* deletions, so they are temporarily redundant — which
is exactly what makes the deploy safe in either order, **as long as the statement is not removed in the
same release as the migration**:

* **Keep** `delete(ProcessingLog).where(dashboard_id == id)` in `DashboardRepository.delete` for the
  release that introduces the migration. New app code against an un-migrated database deletes logs via
  the statement (correct); old app code against a migrated database is ORM-explicit and never reaches
  the FK (correct). Neither order detaches.
* **Remove it afterwards** (or not at all) only once the migration is confirmed applied in every
  environment. If it is removed in the same release, an app instance that starts before the migration
  runs will silently detach logs for the whole window — a correct-by-luck deploy.
* **Remove or update, in the same follow-up:** the docstring in `DashboardRepository.delete` that says the
  deployed rule is `SET NULL` and that the history "dies with the dashboard" because of it (the sentence
  becomes stale — the reason will be the FK); 195's acceptance test #7 (the statement-order fence) and
  #3's ordering assertion, if the statement goes; and `docs/09-database/schema-processing.md:241,254`
  plus the `schema/mapper` claim in `docs/09-database/` and `195` §9.
* **Do not** change the mapper's `cascade="all, delete-orphan"` on `Dashboard.processing_logs`
  (`dashboard.py:143-149`) as part of A. It agrees with the new FK action (both destroy), it is what any
  future ORM delete will do, and 195 D2 leaves the mapper untouched. Option A's own invariant is that the
  two declarations finally say the same thing.
* **The only test edits A needs, once 196 lands** (196's suite is uncommitted and in flux; read at the
  time of writing): 196 has already built the bidirectional FK fence 195 D2 demanded, and it pins the
  current action by name — `tests/test_dashboard_deletion_retention.py:83-92`
  (`EXPECTED_CHILD_TABLES["processing_logs"] = "SET NULL"`) and `:822` (`test_bidirectional_fk_inventory`).
  A flips that one value to `"CASCADE"`; the test's own model-side comparison then agrees with the
  changed `ForeignKey(ondelete=…)`, which is exactly the property A wants enforced from then on. The
  delete-shape assertions (`:618-622`, `len(deletes) == 5` with `processing_logs` first) stay green only
  while the explicit statement is kept — another reason §8's sequencing keeps it for one release. The
  disposition assertion (`:680`, `target_attached == 0`) and the orphan assertion (`:718`) are true under
  both A and 196 and need no edit.

One small, real consequence to schedule: A makes the "history dies with the dashboard" contract
*database-enforced*, so 195 D2(b)'s post-delete orphan assertion gains a clean statement — the only
child row legitimately left pointing nowhere is a detached `ingestion_batches` row, which is not
orphaned by design.

## 9. Limits of this evidence

* **No execution of any kind.** No container, database, migration, import or test run: 196 was
  implementing in the same tree and the task forbade load-generating or fixture checks while it ran.
  Every claim above is a read-only code trace plus the 195 evidence already on disk. Where a claim
  needed execution it is marked as an inference, and the check that would settle it is named.
* **Specifically not run, and why:**
  * `SELECT … WHERE dashboard_id IS NULL` against a live database — the one fact that decides §7.4.
    It would be a read-only, index-only scan, but it needs a database this session must not start and
    production data this session must not read. **The lead/ops should run it**; it is the only input to
    A that is still missing.
  * A fixture check of `ALTER TABLE … SET NULL → CASCADE` on a migrated test database (does the swap
    validate cleanly and how long does it lock?). Expected to be trivial — `NULL` and
    pointing-at-a-live-parent are the only existing states, both legal under `CASCADE` — but unmeasured.
  * The detached-race reproduction (a log INSERT committed between 196's two statements). 195 already
    measured the *outcome* of the same ordering trap (`late_log_delete_rows: 0`, 3 detached), so the
    race is arithmetically possible from recorded behaviour; I did not attempt to schedule it.
* **196 is uncommitted and in flux.** `dashboard_repo.py`, `dashboard_service.py` and
  `managed_dashboard_guard.py` were modified while this ran (`git status --porcelain`), and
  `tests/test_dashboard_deletion_retention.py` appeared during it. I read them but did not write them,
  and the line numbers cited from them may move. The substantive reads are `DashboardRepository.delete`
  (`:269-322`) having already adopted the explicit log `DELETE` — the state §5 and §8 are written
  against — and that new suite's `EXPECTED_CHILD_TABLES` map (`:83-92`), which is the state §8's test
  note is written against. If 196 changes either, §8's sequencing advice moves and the policy does not.
  One consequence worth stating: 196's suite is the **first** fence on the log disposition (195 §7 and
  `validate-195.md` F12 both note that no test pinned it before), so the contract A would change is,
  for the first time, enforced by a test — which is why A's test delta is one dictionary value and not
  a new suite.
* **Production history is not observable from this repository.** "The `SET NULL` has never fired in a
  production path" is an argument from code structure (PostgreSQL applies `ON DELETE` actions only to
  rows present at the parent `DELETE`; the app removes them earlier in the transaction) plus the two
  residual windows named in §2 — not from production logs or a production query.
* **No `processing_logs` volume was measured.** The migration's lock duration depends on the 90-day
  table size, which depends on the deployment's upload rate. Bounded in principle, unknown in practice.
* **The 90-day figure's citation is a shorthand in one place.** `config.py:78-81` attributes it directly
  to `DP-10-7`, while the register rules it in Q2 and records `DP-10-7` / `DP-11-H` (budget) and `D-05-J`
  (the sweep must run) as the effects. The number is consistent across all four documents; only the code
  comment's attribution is abbreviated. It does not affect either option, but it means a reader who
  follows the code comment alone reaches the 50 GB budget ruling and not the retention sentence.
* **Frontend behaviour** was read, not exercised: `LogViewer.tsx` renders `'N/A'` for a null
  `dashboard_name` (`:66`), and the `dashboard_id` filter in that component is a `TODO` with no options
  loaded (`:85`). The admin UI therefore cannot filter detached logs either, which strengthens §3 but is
  a read of a component, not a browser observation.
* **Product intent was read from the ruling registers, not from a Product Owner.** The two relevant
  statements (`Q2`/`DP-10-7`/`DP-11-H` and `D-05-J` in
  `.ai/plans/decisions/PO-2026-10-03-product-owner-rulings.md:83-96`) are the only PO text in the tree
  about processing-log retention. The reading that they decide the *window* and not the *deletion
  trigger* is my interpretation of their scope (a disk-budget question and a "do not delete these
  functions" question); a PO asked directly could answer differently, and §7.2 is written so that the
  ratification, not the interpretation, carries the decision.
* **`cleanup_old_logs` runs only at process start** (`starter.py:287-288`); whether the deployment
  restarts often enough for the 90-day bound to be tight is an operational fact this investigation
  could not observe.

## 10. Strongest argument against the recommendation

**The Product Owner has already said, in their own words, that the processing-log retention window is
"policy rather than implementation detail" — and A deletes log rows before that window expires.**
That is the strongest form of the objection, because it does not depend on speculation about future
users: the PO's ruling (`PO-2026-10-03-product-owner-rulings.md:83-96`, Q2 + `D-05-J`) states 90 days as
the retention period for processing logs and singles the window out as a policy commitment. Under A, an
administrator deleting a dashboard ends that retention early, silently, and irreversibly — and A's own
implementation requires a one-time destructive statement for the rows already detached (§7.4). A
reviewer can therefore argue that A is engineering deciding a policy question, which is precisely what
the PO said must not happen, and that the correct output of this task is not "make the schema say
delete" but "get the exception ruled, or implement retention properly".

The concrete, human version of the same objection: an editor starts a large upload, an administrator
deletes the dashboard while it runs, the job dies, and under A the operator investigating "what happened
to Thursday afternoon's import?" finds nothing — no row, no message, no timestamp, no code. Under B the
row survives with its failure message, and a human can at least reconstruct the shape of the incident.
Deleting data is the one action a later decision cannot undo; retaining it can always be reversed.

**Why the recommendation still stands.** The retained record is *not readable today either*: the
uploader's own status poll refuses a detached row with `VALIDATION_ERROR` (`data_service.py:536-540`), the
admin API cannot filter for one (`processing_log_repo.py:183-187` + `routes/processing_logs.py:41-44`),
no surface links it to a dashboard (the FK action erased the only identifier and no name is stored), no
API can delete it individually (`processing_log_service.py:135-139`, no route), and its non-terminal
states have no pruner at all (§4). A does not take away a working feature; it stops a half-built one
from pretending, and it converts a silent accident into a stated rule. B as posed does not implement the
PO's 90-day policy either — it implements "90 days for terminal rows and forever for the rest". And the
PO's policy concern is answered by the ratification A requires, not by shipping an unattributable
population: if the PO says the history matters, the answer is **B-plus** — snapshot the dashboard name at
`create_log` time, extend the sweep to non-terminal rows, and make the admin surface attribute them —
which is a feature with a schema change, not a mapper keyword. That is why the recommendation is A *with
the exception ruled*, and why refusing to decide would leave the contradiction, the ordering dependency
in `DashboardRepository.delete`, and the dormant mapper cascade exactly as they are.

## 11. Evidence index

| Claim | Source |
|---|---|
| Deployed FK is `SET NULL`; constraint is inline, default name | `alembic/versions/000000000000_initial_schema.py:230-244`; head chain `000000000003` |
| Mapper agrees with the DDL, relationship destroys | `db/models/processing_logs.py:37-41`; `db/models/dashboard.py:143-149` |
| Logs are deleted today, `SET NULL` never fires | `195:168,217-221`; `out/current_route_non_admin.json:1470-1474,1831-1835`; `validate-195.md` "Rejected as findings" |
| Post-196 delete is Core and explicit, ordered log-first | `db/repositories/dashboard_repo.py:269-322` (working tree, uncommitted) |
| 196's new suite pins the current contract and is its first fence | `tests/test_dashboard_deletion_retention.py:83-92,618-622,680,718,822` (untracked, in flux) |
| Only production dashboard delete is the repository method | grep `src/` for `delete(Dashboard)`/`DELETE FROM dashboards`/`dashboard_repo.delete` |
| `SET NULL` runs only in test teardown | `tests/test_dashboards_api.py:268-277`; `tests/test_graphs.py:38-51` |
| Readers, and the refusal of a detached row by the uploader's status poll | `api/routes/processing_logs.py:28-131`; `db/repositories/processing_log_repo.py:138-158,163-225`; `services/data_service.py:526-544`; `services/processing_log_service.py:126-143` |
| No dashboard-scoped log reader exists | grep `api/routes/dashboards*.py`; `interfaces/service_interfaces.py:636,645` with no caller |
| Frontend renders a null name as `N/A` | `frontend/src/features/admin/ui/LogViewer.tsx:28,66,85`; `features/admin/api/adminApi.ts:138` |
| Retention window 90 days, terminal-only, startup-only, dashboard-independent | `db/starter.py:287-288,771-802`; `config.py:78-81,802-804`; `app.py:103`; `tests/test_starter.py:1121-1249`; `tests/test_config.py:2620-2650` |
| Non-terminal rows are never deleted | `workers/data_worker.py:476-542,545-…`; `docs/03-processing/file-cleanup.md:184-233`; `docs/06-backend/architecture.md:373-400` |
| Logs carry no attribution; none is planned | `docs/09-database/schema-processing.md:234-282`; `docs/03-processing/processing-api.md:331`; `docs/03-processing/file-cleanup.md:140-146` |
| Log admission does not take the advisory lock | `services/data_service.py:206`; `services/managed_dashboard_guard.py:239-250` |
| Batch retention is a different contract | `195:269-306`; `db/models/ingestion_batch.py:35-36`; `ingestion_batch_repo.py:652-681` |
| The 90-day window is PO policy, and the PO called retention "policy rather than implementation detail" | `.ai/plans/decisions/PO-2026-10-03-product-owner-rulings.md:83-96` (Q2, `DP-10-7`, `DP-11-H`, `D-05-J`); `ADJUDICATED-2026-10-03-product-owner-rulings.md:421-440`; `docs/10-deployment/deployment.md:625-642`; `config.py:78-81` |
| No PO ruling addresses the dashboard-deletion trigger; D1 answers the engineering half | `PO-2026-10-03-product-owner-rulings.md:83-96` (neither Q2 nor `D-05-J` names dashboards or deletion); `195:28-41,745-751`; `validate-195.md` Q1 |

*Signed: DeepSeek V4.1 Flash (investigator), 2026-12-02. Every claim above names the file, line, artifact
or recorded check that supports it; nothing is assumed from another report's prose, and no claim rests on
an execution this session did not perform.*

---

## 12. Recorded decision — Product Owner ratification, 2026-12-02

**Decision owner:** the Product Owner, ratified through the Tech Lead / verification owner on
2026-12-02. This section is the decision of record; where it differs from the recommendation in §7, it
prevails (the same convention as 195's Decision of record).

**D1-PO — Option A is adopted.** `processing_logs.dashboard_id` becomes `ON DELETE CASCADE` in both the
deployed schema and the model, so deleting a dashboard destroys its processing history and the schema
stops contradicting the ORM.

**Ratified policy sentence, verbatim:**

> dashboard deletion is an explicit deletion trigger that overrides the 90-day retention window for that
> dashboard's logs. The 90-day `cleanup_old_logs` sweep remains the bound for logs of dashboards that
> still exist.

**Behavioural status: this changes no observable behaviour.** Every production delete has always removed
those rows — the ORM did it before task 196, and 196's explicit statement does it now — so the deployed
`SET NULL` has never fired in an application path. That is the reason the ratification is safe: the
change corrects a declaration, it does not change what a user, an operator or a reader of the admin log
list observes.

**What the later code change must contain** (a separate task; not this one, and not 196):

* the model change — `ForeignKey("dashboards.id", ondelete="CASCADE")` in
  `src/mkobi/db/models/processing_logs.py:37-41`;
* a migration swapping the constraint (`processing_logs_dashboard_id_fkey`, currently `ON DELETE SET
  NULL`, created inline at `alembic/versions/000000000000_initial_schema.py:235`);
* flipping the single value `EXPECTED_CHILD_TABLES["processing_logs"]` in
  `tests/test_dashboard_deletion_retention.py:91` from `"SET NULL"` to `"CASCADE"`.

Nothing else in that suite should need to change, and that unchanged remainder is the test proving the
policy did not drift. §8 records the one sequencing rule that survives the ratification: keep 196's
explicit log `DELETE` for the release that carries the migration (mixed-fleet safety), and consider
removing it only afterwards.

**Precondition before that code ships — measure, do not assume.**

```sql
SELECT status, count(*) FROM processing_logs WHERE dashboard_id IS NULL GROUP BY status;
```

If the count is zero, the migration is a pure constraint swap. If it is non-zero, a one-time deletion of
those rows requires **separate approval**. Recorded explicitly here so the deletion is never assumed as
part of the schema change (detail in §7.4).

**Dormant contradiction to clean up in the same follow-up.** After 196 the delete path is a Core
`delete(Dashboard)`, so the mapper's `cascade="all, delete-orphan"` on `Dashboard.processing_logs`
(`src/mkobi/db/models/dashboard.py:143-149`) no longer participates in dashboard deletion. That cascade
must be removed, or documented as inert, in the same follow-up, so the codebase does not carry two
contradictory declarations. It is not changed now, and not by 196.

**Scope guard — task 196 must not change the schema, the mapper cascade or this policy.** 196 preserves
the deletion of target logs explicitly and pins the deployed schema as it is today. Any 196 change to the
FK action, to `Dashboard.processing_logs`'s cascade, or to the retention contract is out of scope and
must be rejected in review.
