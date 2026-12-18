---
id: migration-index-policy
domain: database
tags:
  - migrations
  - alembic
  - index-ddl
  - create-index-concurrently
  - drift
  - rehearsal
  - downgrade
related:
  - indexes
  - schema-core
  - schema-processing
  - enums
---

# Migration Index-DDL Policy and Head Rehearsal

This document records two operating rules for schema change in this repository:
how index DDL must be written under the current Alembic setup, and how to
rehearse a new revision forward from the current head on a disposable database.
It is a policy document. It creates no database object by itself.

The two canonical quality-gate and database targets it relies on are:

- `.\Makefile.ps1 migration-check` — the mandatory post-landing drift assertion
  (defined in `Makefile.ps1`, target `Invoke-MigrationCheck`).
- `.\Makefile.ps1 test-up` — starts the hermetic test stack
  (`test-db` on host port 15434) that the rehearsal below targets.

---

## 1. Index DDL under this setup

**`CREATE INDEX CONCURRENTLY` is not expressible in a revision under this
project's async `alembic/env.py` today.** Every plausible way to reach an
out-of-transaction connection fails, and this document records the failures as
measured, not as assumed. The project therefore uses the same in-transaction
`CREATE INDEX IF NOT EXISTS` shape as every other index revision in the chain.

### 1.1 Why the naive form cannot work

`alembic/env.py` runs migrations through a sync connection proxy
(`Connection.run_sync(do_run_migrations)`), and `do_run_migrations` wraps the run
(`alembic/env.py:88-96`):

```python
def do_run_migrations(sync_connection: Connection) -> None:
    context.configure(connection=sync_connection, target_metadata=target_metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()
```

The offline path (`run_migrations_offline`, `alembic/env.py:84-85`) wraps the run
in `context.begin_transaction()` too. So every statement in an `op.execute(...)`
runs inside that open transaction. PostgreSQL refuses `CREATE INDEX
CONCURRENTLY` when a transaction block is in progress:

```
asyncpg.exceptions.ActiveSQLTransactionError:
  CREATE INDEX CONCURRENTLY cannot run inside a transaction block
```

That refusal is not cosmetic: it aborts the transaction, and the advisory-lock
release that follows then fails too (`InFailedSQLTransactionError`), because the
connection is in an aborted transaction. The migration process exits non-zero and
`alembic_version` stays at the previous revision.

### 1.2 The escape that was tried, and why it does not work here

An earlier revision of this document published a recipe: end Alembic's migration
transaction with `op.get_context().begin_transaction().commit()`, then run the
one concurrent statement through the bound connection's driver, then commit. **It
was proven not to work and must not be re-published as working.** The three
failure modes, each measured on this repository's stack:

1. **`op.get_context().begin_transaction()` is not the transaction.** In this
   async setup the call returns Alembic's `nullcontext`, not a transactional
   context with a `commit()` method:
   `AttributeError: 'nullcontext' object has no attribute 'commit'`. The recipe's
   first line raises before any concurrent statement is reached.
2. **Committing on the bound SQLAlchemy connection does not end the driver's
   transaction.** The async migration connection holds the transaction on the
   driver, so `op.get_bind().commit()` followed by
   `op.get_bind().exec_driver_sql("CREATE INDEX CONCURRENTLY ...")` still raises
   `asyncpg.exceptions.ActiveSQLTransactionError: CREATE INDEX CONCURRENTLY
   cannot run inside a transaction block`. The driver transaction is still open.
3. **The raw-driver and fresh-engine routes deadlock or cannot see the chain's
   work.** Reaching the raw asyncpg connection directly raises
   `ActiveSQLTransactionError` for the same reason; opening a fresh engine
   deadlocks against the connection `run_sync` is holding; and a separate
   autocommit connection cannot see a table the chain has created but not yet
   committed.

No variant of the recipe is a working escape under the current `env.py`.

### 1.3 What the project does instead

Every index revision in this chain uses the same in-transaction shape:

```python
from alembic import op

def upgrade() -> None:
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_example "
        "ON some_table (some_column)"
    )

def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_example")
```

This is transactional, so it participates in the migration's transaction and is
rolled back with it on failure. The `IF NOT EXISTS` / `IF EXISTS` guards keep the
statement idempotent when a database already carries the object.

### 1.4 The cost, stated honestly

A non-concurrent `CREATE INDEX` takes a **write lock on the table for the
duration of the build**. On an empty or low-traffic table that lock is
imperceptible and the in-transaction form is the right choice. On a large, live
table the lock blocks writes for the whole build and is **not** acceptable during
traffic.

That trade-off is the operator's decision, and this document exists to give them
the information to make it:

- Applying a non-concurrent index revision on a large live table means a write
  outage for the build's duration, inside the migration's transaction.
- There is currently no in-revision way to avoid that with `CONCURRENTLY` (see
  1.2). Building the index out of band — via `psql` with `CREATE INDEX
  CONCURRENTLY` outside Alembic, then landing a revision that only records the
  state — is the only concurrent route available today, and it is a manual
  operation with its own supervision and idempotency requirements.

### 1.5 What would have to change for the concurrent path to become possible

Enabling `CREATE INDEX CONCURRENTLY` in a revision is **not a small change**. It
requires at least:

- `alembic/env.py` to stop wrapping every run in `context.begin_transaction()`
  (or to expose a migration mode in which the transaction is not opened for a
  revision that needs autocommit), and
- the async connection lifecycle to expose a genuinely autocommit driver
  connection that is the same session that sees the chain's uncommitted work, so
  a concurrent build can run against a schema the chain has just created.

Until both hold, the in-transaction form in 1.3 remains the only expressible
shape, and any document or revision claiming otherwise is wrong.

---

## 2. Rehearsal: apply the chain forward from the current head

Run this against a **uniquely named, disposable database on the test stack's
PostgreSQL** (host port 15434), never against any live database. It applies the
chain **from the current head forward**, not from `base`, so it exercises the
incremental step a new revision adds.

### 2.1 Forbidden targets

These names are forbidden as rehearsal targets and must never be created,
dropped, migrated, or restored into by this procedure:

- `bidb` — the shared development database.
- **every** `bidb_test*` name, explicitly including `bidb_test` and every
  per-run `bidb_test_<token>` database.
- `postgres`, `template0`, `template1` — PostgreSQL's own system databases.

The only database this procedure writes is its own disposably-named scratch
database, dropped on every exit path.

### 2.2 Copy-pasteable procedure

Prerequisites: `.\Makefile.ps1 test-up` has run (test stack healthy), and the new
revision is committed and is the chain head.

```powershell
# 2.2.1 — Pick a unique scratch name. This symbol never collides with bidb,
#         bidb_test, or bidb_test_<token>.
$scratch = "mkobi_migrehearse_$([guid]::NewGuid().ToString('N').Substring(0, 8))"
$dc = 'docker compose -p mkobi-test -f docker/docker-compose.test.yml'

# 2.2.2 — Resolve the current head from the committed chain (source of truth,
#         read from Alembic, not from the database).
$head = (uv run alembic heads | Select-String -Pattern '^\w+' | ForEach-Object {
    ($_ -split '\s+')[0]
}) | Select-Object -First 1
Write-Host "Current head: $head"

# 2.2.3 — Create the disposable database on the test cluster.
& $dc exec -T test-db psql -U postgres -d postgres -c "CREATE DATABASE `"$scratch`""
if ($LASTEXITCODE -ne 0) { throw "scratch create failed" }

try {
    # 2.2.4 — Apply the chain FROM THE CURRENT HEAD FORWARD. Do NOT use `base`.
    #         A deliberate, narrow escape: MKOBI_TEST_RUN_ID is unique so this
    #         run never shares a per-run database with another run.
    $env:MKOBI_TEST_RUN_ID = "migrehearse_$([guid]::NewGuid().ToString('N').Substring(0, 8))"
    & $dc run --rm --no-deps `
        -e MKOBI_TEST_RUN_ID=$env:MKOBI_TEST_RUN_ID `
        -e DATABASE_URL="postgresql+asyncpg://postgres:postgres@test-db:5432/$scratch" `
        test-migrate alembic upgrade head
    if ($LASTEXITCODE -ne 0) { throw "upgrade head failed" }

    # 2.2.5 — Verify alembic_version equals the head resolved in 2.2.2.
    $rev = (& $dc exec -T test-db psql -U postgres -d $scratch -tAc `
        "SELECT version_num FROM alembic_version") -join ''
    if ($rev.Trim() -ne $head) { throw "version $($rev.Trim()) != head $head" }
    Write-Host "alembic_version = $($rev.Trim()) (expected $head)"

    # 2.2.6 — Verify the objects THIS revision creates actually exist. Replace
    #         the query with the index/column/table the new revision adds.
    & $dc exec -T test-db psql -U postgres -d $scratch -c `
        "SELECT indexname FROM pg_indexes WHERE tablename = 'processing_logs' ORDER BY indexname"
    if ($LASTEXITCODE -ne 0) { throw "object verification failed" }
}
finally {
    # 2.2.7 — Drop the disposable database on EVERY exit path, including failure.
    & $dc exec -T test-db psql -U postgres -d postgres -c `
        "DROP DATABASE IF EXISTS `"$scratch`" WITH (FORCE)" | Out-Null
    Remove-Item Env:\MKOBI_TEST_RUN_ID -ErrorAction SilentlyContinue
}

# 2.2.8 — Post-landing drift assertion (mandatory, see section 4).
.\Makefile.ps1 migration-check
```

Notes on the copy-pasteable form:

- Steps 2.2.4 and 2.2.7 mirror the scratch-database create/drop shape already
  used by `Invoke-RehearseRestore` in `Makefile.ps1` (`CREATE DATABASE`, then
  `DROP DATABASE IF EXISTS ... WITH (FORCE)` in a `finally`).
- Setting `MKOBI_TEST_RUN_ID` to a fresh value for this run is required: it is
  the documented contract for a per-run test database, and reusing another run's
  value would share — and let this run drop — that run's database.
- The `try/finally` is the guarantee that step 2.2.7 runs even when 2.2.4–2.2.6
  throw.

---

### 2.3 Revision numbering: the reserved `000000000004`

The chain's revision ids are not contiguous: `000000000004` is deliberately unused. It is reserved for an unmerged candidate revision, and the cascade revision that would otherwise have taken that id was renumbered to `000000000005` in commit `9e4d5690` so the reservation stays free. It must not be minted.

The operative rule for a new revision is to resolve the next free id from the committed chain with `uv run alembic heads`, never from a guessed literal and never from the reserved `000000000004`. The next revision takes the successor of the current head; when the head is `000000000007`, that id is `000000000008`.

---

## 3. The half-migration hazard

A migration body is not atomic across every revision in this chain. When a
migration **succeeds on some of its objects and fails on others**, the chain
stops at the previous revision — `alembic_version` still shows the **old**
revision — while part of the new work **is already applied to the database**. The
version table tells you where Alembic thinks it is; it does **not** tell you what
the previous attempt actually did.

This is exactly the situation a partially applied `CREATE TYPE` or
`DROP TYPE` can leave (see `4479eb53fd4e`), and exactly what `CONCURRENTLY`
makes possible by design, since it cannot be rolled back.

Before re-running `alembic upgrade head`, the operator must check the objects the
failed revision creates or drops, not just the revision number:

```sql
-- Did the new table/column/index land?
SELECT indexname FROM pg_indexes WHERE tablename = '<table>';
SELECT column_name FROM information_schema.columns WHERE table_name = '<table>';
-- Did an enum recreate half-succeed?
SELECT enumlabel FROM pg_enum
  JOIN pg_type ON pg_enum.enumtypid = pg_type.oid
 WHERE pg_type.typname = '<type>'
 ORDER BY pg_enum.enumsortorder;
-- Did a concurrent build leave an INVALID index behind?
SELECT indexrelid::regclass, indisvalid FROM pg_index WHERE NOT indisvalid;
```

If any of those show a partially applied state, the remedy is **a new forward
revision** that reconciles the type to the desired shape — never `alembic
downgrade`. Downgrade assumes the previous revision's work is fully applied,
which a half-applied upgrade has already falsified.

---

## 4. Drift assertion: `.\Makefile.ps1 migration-check`

The mandatory post-landing drift assertion is:

```powershell
.\Makefile.ps1 migration-check
```

Not `uv run alembic check`. This repository does not run Alembic from the host
against an unset `sqlalchemy.url`; `Invoke-MigrationCheck` runs
`alembic check` as a one-shot inside the hermetic test compose
(`docker compose -p mkobi-test ... run --rm test-migrate alembic check`), which
pins the target to `bidb_test` and makes a request against the dev `bidb`
structurally impossible.

### 4.1 Current verdict: clean

`.\Makefile.ps1 migration-check` reports **"No new upgrade operations
detected."** The model metadata and the migrated schema match: the two
filter-value indexes (`uq_dashboard_filter_values`,
`idx_dashboard_filter_values_lookup`, both created by the baseline (`alembic/versions/000000000000_initial_schema.py`)
are declared in `src/mkobi/db/models/dashboard_filter_values.py::__table_args__`,
so an index that exists in the database but is declared by no model does not
surface as drift. The one index not declared by a model is
`alembic_version_pkc`, which belongs to Alembic's own version table, not to the
application schema.

The measured census at revision `000000000014` - 16 base tables, 15 application
tables, 17 foreign-key constraints, 9 PostgreSQL ENUM types, 53 indexes (every index
in the `public` schema, primary keys included) - is recorded in
[Database Indexes](./indexes.md#modelchain-index-census). Revision
`000000000014` adds the `dashboard_template_releases` projection and
`idx_dashboards_template_release_id`; unlike the expression-index revisions it is
in-transaction and has no populated-table operator build path because its cutover
preflight permits only an empty `dashboards` table.

The drift assertion is still mandatory before every landing, not because it is
expected to fail but because a schema-only revision that forgets its matching
model change (or its inverse) would be caught here.

---

## 5. The audience expression index: operator path and retry

Two revisions add managed expression indexes over `aggregated_data`, and both use the
single operator path in this section:

| Revision | Index | Expression |
| --- | --- | --- |
| `000000000003` | `idx_aggregated_data_dashboard_graph_audience` | `(dashboard_id, graph_id, (dims ->> 'audience'))` |
| `000000000013` | `idx_aggregated_data_dashboard_graph_audience_date` | `(dashboard_id, graph_id, (dims ->> 'audience'), (dims ->> 'date'))` |

Both are the predicate forms the managed dashboard query emits when the trusted
`audience` and `date` keys are rendered as SQL literals, so a generic prepared plan
can include them in the **Index Cond** instead of filtering heap rows the
dashboard/graph prefix already returned. Only the index name, statement and refusal
class differ; 5.1–5.3 apply to either index.

Shape (per 1.3): both revisions run in-transaction and issue
`CREATE INDEX IF NOT EXISTS`. Neither ever issues the concurrent form (1.1-1.2), and
both are a **state no-op** when the valid index already exists.

### 5.1 Populated deployment: build out of band first

A non-concurrent build on the populated inventory takes a **table-wide write lock
for the whole build** (1.4). On a populated deployment build the index out of band
against the live database, outside Alembic, then land the revision (a no-op). Use the
statement for the index that deployment carries:

```sql
-- Out of band against the populated database, outside any transaction block:
-- Revision 000000000003:
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_aggregated_data_dashboard_graph_audience
  ON aggregated_data (dashboard_id, graph_id, (dims ->> 'audience'));

-- Revision 000000000013:
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_aggregated_data_dashboard_graph_audience_date
  ON aggregated_data (dashboard_id, graph_id, (dims ->> 'audience'), (dims ->> 'date'));
```

Then assert no model/schema drift:

```powershell
.\Makefile.ps1 migration-check
```

The reverse is also out of band, per index:

```sql
DROP INDEX CONCURRENTLY IF EXISTS idx_aggregated_data_dashboard_graph_audience;
DROP INDEX CONCURRENTLY IF EXISTS idx_aggregated_data_dashboard_graph_audience_date;
```

### 5.2 Populated table with the index absent or INVALID: the revision refuses

If an operator skips 5.1 and runs either revision against a populated table, the
revision **does not build under lock and does not accept an INVALID index**: each
raises its own typed error — `AudienceIndexRequiresOutOfBandBuild` for
`000000000003`, `AudienceDateIndexRequiresOutOfBandBuild` for `000000000013` — and
its message prints the exact statement in 5.1 for that index, so the operator applies
the right one. Its probe, for the index the revision owns:

```sql
SELECT to_regclass('idx_aggregated_data_dashboard_graph_audience');       -- 000000000003
SELECT to_regclass('idx_aggregated_data_dashboard_graph_audience_date');  -- 000000000013
SELECT c.relname, i.indisvalid, i.indisready
  FROM pg_index i
  JOIN pg_class c ON c.oid = i.indexrelid
 WHERE c.relname IN ('idx_aggregated_data_dashboard_graph_audience',
                     'idx_aggregated_data_dashboard_graph_audience_date');
```

### 5.3 Invalid-index retry (interrupted concurrent build)

An interrupted `CREATE INDEX CONCURRENTLY` leaves the named index with
`indisvalid = false` (the fingerprint in section 3). The revision refuses that
state. The retry lives in the operator path — **never accept an invalid index**:

1. Probe `indisvalid` / `indisready` for that index (5.2). Accept only when **both are
   true**.
2. Index absent → build it with 5.1.
3. Index present and `indisvalid IS FALSE` → `DROP INDEX CONCURRENTLY IF EXISTS` that
   index, then rebuild with 5.1.
4. Re-probe; only `indisvalid IS TRUE AND indisready IS TRUE` is acceptance. Then
   land the revision (`.\Makefile.ps1 migration-check`).

The evidence for the access path is structural for both indexes (a forced generic
plan puts the audience expression in the Index Cond; the composite's plan change at
the shipped `random_page_cost` is recorded with
[`TRR-R9`](../00-overview/decision-register.md#capacity-and-admission)). Live
acceptance of the two concurrent UI requests, exports and publication overhead on the
real inventory is a separate, Codex-owned measurement.

---

## 6. Constraint replacement and a refusing downgrade (`000000000006`)

Revision `000000000006` is the worked example of replacing a bound the schema no
longer owns. It changes two `CHECK` expressions and adds one nullable column; it
creates no table or index.

- `ck_ingestion_members_count` changes from `expected_members BETWEEN 1 AND 64`
  to `expected_members >= 1`.
- `ck_ingestion_member_ordinal` changes from `ordinal BETWEEN 0 AND 63` to
  `ordinal >= 0`.
- `ingestion_batches.accepted_execution_policy` is added as nullable `JSONB`,
  with no server default and no backfill. A historical row stays `NULL` and is
  read through the explicit legacy path.

The member ceiling is now configuration, not an integrity rule; the revision
deliberately stops the schema from encoding the deployment default. Nothing else
is touched, and the earlier revisions stay byte-identical.

### 6.1 Transactional DDL, not `NOT VALID`

`upgrade` uses plain `DROP CONSTRAINT` / `ADD CONSTRAINT` inside the single
migration transaction that `alembic/env.py::do_run_migrations` opens (section
1.3). A `NOT VALID` / `VALIDATE` pair would buy no concurrency inside that
transaction and would only leave a window in which both definitions coexist.
Because the DDL is transactional, a failure rolls the whole replacement back.

### 6.2 The downgrade refuses before it reverses anything

`downgrade` is lossy by construction, so it does not drop rows the previous
schema cannot represent. Its shape is the one to copy for any future refusing
rehearsal:

1. Take `ACCESS EXCLUSIVE` on both relations. This is the lock the reversing DDL
   needs anyway, and it prevents a concurrent writer from inserting a
   disallowed row between the probe and the reversal.
2. Probe the retained rows: `expected_members` outside `1..64`, `ordinal`
   outside `0..63`, or any non-null `accepted_execution_policy`.
3. If any such row exists, raise `IncompatibleDowngradeRefused` **before issuing
   a single reversing statement**.
4. Only a clean probe proceeds to restore the two legacy expressions and drop
   the policy column.

A refusal aborts the migration transaction. The schema and the data are left
exactly as they were; nothing is truncated, deleted or partially reversed.

### 6.3 The one-way consequence

After the first admission that carries an `accepted_execution_policy` snapshot,
the downgrade can no longer succeed, because the probe refuses every
policy-bearing row. The same is true of any batch above 64 members or any member
ordinal above 63. This is intended: dropping a policy snapshot would silently
change the bounds an accepted batch was admitted under.

Operationally, a rollback of this release is effectively one-way once such data
exists. Restoring `000000000005` requires exporting or clearing those batches
first, and that is a deliberate data decision, not a migration step. Record it in
the release handoff before deploying the revision.

### 6.4 Rehearsal shape

Rehearse on the disposable database from section 2, never on a shared one:

1. Apply the chain forward from the current head and verify `alembic_version`
   equals `000000000006`.
2. Rehearse `alembic downgrade -1` against a dataset the previous schema can
   still represent, and verify the two legacy constraints return and the column
   is gone.
3. Insert or admit one policy-bearing row (or a >64-member batch) on a fresh
   scratch database, run the downgrade again, and verify it exits non-zero with
   `IncompatibleDowngradeRefused` while `alembic_version`, both constraint
   expressions and every row are unchanged.
4. Drop the scratch database and run `.\Makefile.ps1 migration-check`.

---

## 7. Deferred: retiring the stored `range` type (`C14-17`)

The retired `range` member of `FilterType` and the live `filter_type` PostgreSQL label are **inert but still present**. Their removal is deferred out of this release and assigned to `C14-17`: nothing in the current release executes it, opens a migration, or changes a stored row. This section records the gate a later release must pass first.

### 7.1 Read-only inventory (run first)

Before any decision, take a read-only inventory of what a removal would have to move:

```sql
-- How many filters of each type are stored, and how many are `range`?
SELECT type, count(*) FROM filters GROUP BY type;
-- Which dashboards bind a `range` filter?
SELECT df.dashboard_id, df.filter_id
  FROM dashboard_filters df
  JOIN filters f ON f.id = df.filter_id
 WHERE f.type = 'range';
```

Also enumerate any config or option values a `range` filter carries through the supported store, so the disposition covers the whole footprint and not only the `filters.type` column.

### 7.2 Sign-off and the populated-deployment risk

Removing a stored enum label needs either a PostgreSQL enum narrowing (a type rebuild) or a deliberately retained inert label. A populated deployment whose inventory still holds `range` rows may therefore **refuse** the removal until those rows are disposed of. The decision requires the Product Owner and the database owner, and it is taken outside a migration.

### 7.3 Eventual sequence (a later release)

1. An approved data disposition for the inventoried `range` rows (delete, retype, or keep).
2. PostgreSQL enum narrowing, or a retained inert label when narrowing is unsafe.
3. Remove `FilterType.RANGE` and the transitional read/UI paths, with the OpenAPI update in the same change.

### 7.4 Coordination points

- [Plan 16 — chart-presentation contract](../../.ai/plans/postaudit/dashboard-chart-performance/16-chart-presentation-contract-remediation-plan.md) owns the canonical filter binding.
- [Plan 13 — client tier](../../.ai/plans/postaudit/dashboard-chart-performance/13-client-tier-remediation-plan.md) owns the compatibility tests.

Until that release lands the member must stay: a stored `range` row still has to round-trip through `FilterType` on the read path, and deleting the label would make the read model assert something the database still allows. The full retirement note lives in [Enums](./enums.md).

---

## 8. The ingestion paging index (`000000000007`)

Revision `000000000007` adds the managed-batch paging access path — a plain
composite B-tree over `updated_at` and `id`, named `ix_ingestion_paging`. Both
reconciler keyset sweeps (`IngestionBatchRepository.recovery_candidates` and
`.cleanup_candidates`) filter a page and order it by `(updated_at, id)`, carrying
the previous page's last pair as the cursor, so this is the ordered access path
neither the chain nor the model provided before.

Shape (per 1.3): the revision runs in-transaction and issues
`CREATE INDEX IF NOT EXISTS`. It never issues the concurrent form (1.1-1.2). It is
a **state no-op** when the valid index already exists.

### 8.1 Populated deployment: build out of band first

A non-concurrent build on the populated `ingestion_batches` takes a **table-wide
write lock for the whole build** (1.4). On a populated deployment build the index
out of band against the live database, outside Alembic, then land the revision
(a no-op):

```sql
-- Out of band against the populated database, outside any transaction block:
CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_ingestion_paging
  ON ingestion_batches (updated_at, id);
```

Then assert no model/schema drift:

```powershell
.\Makefile.ps1 migration-check
```

The reverse is also out of band:

```sql
DROP INDEX CONCURRENTLY IF EXISTS ix_ingestion_paging;
```

### 8.2 Populated table with the index absent or INVALID: the revision refuses

If an operator skips 8.1 and runs the revision against a populated table, the
revision **does not build under lock and does not accept an INVALID index**: it
raises the typed `PagingIndexRequiresOutOfBandBuild` error whose message names
the exact statement in 8.1. Its probe:

```sql
SELECT to_regclass('ix_ingestion_paging');
SELECT i.indisvalid, i.indisready FROM pg_index i
  JOIN pg_class c ON c.oid = i.indexrelid
 WHERE c.relname = 'ix_ingestion_paging';
```

### 8.3 Invalid-index retry (interrupted concurrent build)

An interrupted `CREATE INDEX CONCURRENTLY` leaves the named index with
`indisvalid = false` (the fingerprint in section 3). The revision refuses that
state. The retry lives in the operator path — **never accept an invalid index**:

1. Probe `indisvalid` / `indisready` (8.2). Accept only when **both are true**.
2. Index absent → build with 8.1.
3. Index present and `indisvalid IS FALSE` → `DROP INDEX CONCURRENTLY IF EXISTS
   ix_ingestion_paging`, then rebuild with 8.1.
4. Re-probe; only `indisvalid IS TRUE AND indisready IS TRUE` is acceptance. Then
   land the revision (`.\Makefile.ps1 migration-check`).

---

## 9. The rollback floor while `scatter` graphs exist

Revision `000000000001` added the `scatter` label to the `graph_type` enum. PostgreSQL cannot remove an enum label in place, so the reverse of that revision can only move the stamp: the label is retained. The chain's rollback floor is therefore `000000000001` while any row still uses the label.

`000000000001`'s `downgrade` takes `ACCESS EXCLUSIVE` on `graphs`, probes `SELECT count(*) FROM graphs WHERE type = 'scatter'`, and raises a revision-local `IncompatibleDowngradeRefused` **before any reversing statement** when the count is not zero. The migration transaction then rolls back, so the stamp and every object are unchanged and the process exits non-zero. The refusal is covered by that transaction because `alembic/env.py` commits the lock-acquisition transaction before `run_sync`, so a Python-level refusal rolls back every earlier reverse.

- `alembic downgrade base` fails while a `graphs.type = 'scatter'` row exists and succeeds when none does. Target `base`, not revision `000000000000`: targeting the baseline stops above it and leaves the baseline schema in place.
- The remedy is a deliberate data decision taken outside a migration: delete or retype the scatter graphs, then downgrade. The refusal does not do it for the operator, and nothing is truncated or deleted.
- Offline `alembic downgrade ... --sql` rendering stays available and renders the stamp-only reverse: the guard returns without probing, and Alembic still emits its `UPDATE alembic_version`.

---

## 10. Canonical account identities and a no-op downgrade (`000000000008`)

Revision `000000000008` is a **data-only** rewrite of `users.email` and
`registration_requests.email`. It creates no table, column, constraint or index;
it only rewrites stored values to the one canonical account identity the
canonicalizing application writers use (strip surrounding whitespace, lower-case
the validated address). The rule is frozen in the revision file and derived from
the validated address, so `EmailStr`'s punycode normalization cannot leave a
second identity behind; the revision never imports the application function and
never uses SQL `lower()`, whose collation is not guaranteed to match Python.

### 10.1 Read-only preflight before any `UPDATE`

`upgrade` first takes `SHARE ROW EXCLUSIVE` on both tables (blocking concurrent
writes for the migration transaction) and reads every `(id, email)` row. It then
plans the rewrite and refuses, before writing anything, when:

- two rows in the **same** table canonicalize to the same value — a case-variant
  collision inside a byte-exact unique index;
- a stored value is not a structurally valid address (the same `EmailStr`
  predicate the writers use).

The refusal names the offending **row identifiers only**, never the addresses,
and states that no rows were written. The migration transaction rolls back, so
`alembic_version` stays at `000000000007` and every row is untouched. Operators
resolve collisions with the account owners and correct invalid legacy addresses,
then re-run.

### 10.2 Coordinated window

Apply the revision **together with** the canonicalizing writers (B11) and
exclude old writers for the window. An old writer could insert a non-canonical
address after the preflight read. The table lock closes the gap inside the
migration, but it does not replace the deployment rule.

### 10.3 Downgrade is an explicit no-op

Original case cannot be reconstructed from canonical values, so `downgrade`
changes nothing: it does not attempt a lossy "restore". `alembic downgrade`
moves the version marker back to `000000000007` while the data stays canonical,
which the canonicalizing writers read correctly. Restoring the pre-revision
values requires the **case-preserving backup** taken before the upgrade.

### 10.4 Rehearsal shape

1. Take the backup before the upgrade and confirm it preserves original case.
2. Rehearse on a disposable database from section 2: seed mixed-case rows in both
   tables, upgrade to `000000000008`, and verify the values are canonical while
   ids, hashes, roles, foreign keys and registration history are unchanged.
3. Seed a case-variant collision (or an invalid address) on a fresh scratch
   database and verify the upgrade aborts with the named refusal, zero rows
   written and `alembic_version` still at `000000000007`.
4. Drop the scratch database and run `.\Makefile.ps1 migration-check`.

### 10.5 Linearization (plan 14)

The merged chain is `... → 000000000006 → 000000000007 (plan 14 ingestion paging
index) → 000000000008 (identity)`. `000000000007` is the plan-14 paging-index
revision `ix_ingestion_paging` authored against the integrated head; the identity
revision lands **after** it as `000000000008` with
`down_revision = "000000000007"` and becomes the single head. Revision
`000000000004` stays reserved and untouched. No functional index is added for
either identity column: the existing byte-exact unique indexes over canonical
values remain the concurrency guard.

### 10.6 Transitional read-only lookup fallback

Canonical writes and canonical lookups are the rule. Every identity writer
stores the canonical address, and every lookup compares the canonical value
**exactly** first, using the existing byte-exact unique index. A read-only
case-insensitive fallback exists **only** to resolve a row written before the
canonical writers and before revision `000000000008` reached that database: the
same second statement, in the two user lookups and the registration-request
lookup, matches `lower(email)` against the canonical value.

- The fallback **never rewrites** a row, adds no index and is not a second
  storage rule. It becomes a no-op once the migration has canonicalized every
  row, and the intended end state is its removal.
- A case-insensitive read can match two legacy rows that differ only by case.
  The migration preflight refuses such a collision before any `UPDATE`; if one is
  nevertheless present, the lookup **refuses to choose arbitrarily**, logs the
  ambiguity and resolves to no account.
- It is a **transitional** rule, not a permanent lookup contract: it stays only
  until the `000000000008` migration is universal across the deployment, then it
  must be removed or explicitly retained under one stated lookup rule.

---

## 11. Forward-only nullable APPEND overlap columns (`000000000010`, `000000000011`)

Two forward-only revisions add the APPEND overlap contract's storage. Neither
backfills and neither rewrites an aggregate row:

- **`000000000010`** adds `ingestion_batches.overlap_report` as a **nullable
  `JSONB`** column, with no server default and no backfill. The report is computed
  after preparation and before publication and persisted on both the pause
  (`AWAITING_CONFIRMATION`) path and the proceed path, so a status reload can show
  the persisted notice or warning again after completion.
- **`000000000011`** adds `ingestion_batches.confirmed_report_digest` as a
  **nullable** column, with no server default and no backfill. It records the
  digest of the report the user confirmed; `load` compare-and-sets
  `(generation, warning_revision, report_digest)` against it.

A historical batch keeps `NULL` in both columns and is read through the model's
optional fields (`BatchStatus.overlap` absent, no confirmed digest), so an older
row is valid. `upgrade` only adds the columns; `downgrade` drops them, which is
lossless for the report/digest because they are derived from the batch's own
prepared and published state.

**This is not a data migration.** A definition change that moves the
data-contract fingerprint is recovered by **Reset data** (delete every aggregate row,
status `EMPTY`, `reset_epoch` + 1) followed by a full Theiss reimport — a separate DEV
scenario, not a step of the upload contract — and never by rewriting retained rows or
a data-migration revision. The two columns describe a *new* batch's overlap decision;
they carry no retained aggregate and backfill nothing. See [Clear incompatible dashboard data before
uploading](../03-processing/processing-api.md#clear-incompatible-dashboard-data-before-uploading).

Rehearsal follows section 2: apply forward from `000000000009` to
`000000000011` on a disposable database, confirm the two nullable columns exist
and no row was written, then `.\Makefile.ps1 migration-check`.

---

## 12. Forward-only nullable batch stage instants (`000000000012`)

Revision **`000000000012`** adds the managed-batch stage observability storage.
It follows the same narrow forward-only pattern as section 11: nullable columns,
no server default, no backfill and no index.

- **`ingestion_batches`** gains five nullable `timestamptz` instants:
  `queued_at`, `preparation_started_at`, `preparation_completed_at`,
  `finalizing_started_at` and `confirmation_started_at`.
- **`ingestion_batch_members`** gains two nullable `timestamptz` instants:
  `preparing_started_at` and `prepared_at`.

Owned-artifact cleanup is not among them: it runs only after a terminal
settlement, so the stage projection can never publish it, and its own
`cleanup_status`/token columns already describe it.

Each instant is written by the compare-and-set statement that already performs
the transition, except the single fenced best-effort `finalizing` marker, which is
the one new statement before the publication transaction. `updated_at` cannot
serve this role: every CAS and the 20-second lease heartbeat overwrite it.

A historical batch or member keeps `NULL` in every new column and is read through
the model's optional fields, so an older row is valid and the projection falls
back to `status`. `upgrade` only adds the columns; `downgrade` drops them, which
is lossless because every instant is observational and derivable from the batch
lifecycle. The columns ride existing rows and publish no new table.

Rehearsal follows section 2: apply forward from `000000000011` to
`000000000012` on a disposable database, confirm the seven nullable columns exist
and no row was written, then `.\Makefile.ps1 migration-check`.

---

## Cross-References

- [Database Indexes](./indexes.md) — index inventory
- [Enums](./enums.md) — StrEnum definitions
- [Core Schema](./schema-core.md) — table definitions
- `Makefile.ps1` — `migration-check`, `test-up`, `rehearse-restore`
- `alembic/env.py` — migration transaction and lock ownership
