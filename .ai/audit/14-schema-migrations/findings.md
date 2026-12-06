---
phase: "14"
phase_name: "schema-migrations"
id_prefix: "MIG"
mode: "problems-only"
report_status: "draft"
severity_taxonomy: ".kilo/commands/audit/phases/14-audit-schema-migrations.md#severity-taxonomy"
code_ref: "d7ff8516"
---

# Audit Findings — Schema And Migration Integrity

## Summary

Seven findings. One is high: the durable ingestion-batch history is swept every five minutes
through an ordering no declared index can serve, and nothing ever deletes those rows, so the
sweep only gets more expensive as the system is used. One is medium: the schema documentation
still directs an operator to a data-normalising revision that is no longer in the chain, so a
database that predates the chain's consolidation has no recorded path forward. The remaining five
are low and mostly documentary: a reverse step that changes the recorded revision without changing
the store, three stale statements in the schema reference and in a model comment, and an
unused schema builder that would bypass the chain entirely if anything called it.

## Scope

**Examined:** the six tracked revisions and the graph their declared predecessors form; each
revision's forward and reverse rendered from the chain itself; the ORM model layer against the
chain as two declarations of one schema; enumerated types in `src/mkobi/models/enums.py` against
the stored types; the index inventory against the predicates issued by the repositories and by the
reconciliation worker; referential actions per relationship; the schema source per environment
(compose services, `DatabaseStarter`, the test-tier recreation path, docker init scripts); and the
schema reference documentation under `docs/09-database/` and `docs/03-processing/`.

**Tools:** `git`, `uv run alembic heads`, `uv run alembic upgrade head --sql`,
`uv run alembic downgrade <from>:<to> --sql`, `Select-String` (content search), `Get-ChildItem`.

**Not verified:** no database was created, migrated or downgraded during this audit, so no plan
shape was observed from `EXPLAIN` and every access-path statement below is a static reading of the
declared indexes against the compiled predicates. `alembic check` (model-versus-chain drift) was
not run because it needs the hermetic test stack (`.\Makefile.ps1 migration-check`); the existence
and wiring of that gate belongs to phase 08. Transaction boundaries and lock semantics belong to
phase 03; the cost consequence of any missing access path and of table growth belongs to phase 11.
The staged deployment of a pre-consolidation volume was not rehearsed, so the "cannot upgrade"
reading of MIG-002 is derived from `alembic`'s unknown-revision behaviour, not from an observed
run.

## Findings

| ID | Severity | Anchor | Title |
|---|---|---|---|
| MIG-001 | HIGH | `src/mkobi/db/repositories/ingestion_batch_repo.py::IngestionBatchRepository.recovery_candidates` | Batch reconciliation pages on `updated_at` with no index for it, over a table nothing deletes |
| MIG-002 | MEDIUM | `alembic/versions/000000000000_initial_schema.py::upgrade` | The documented dims backfill revision is not in the chain, so a pre-collapse store has no recorded path |
| MIG-003 | LOW | `alembic/versions/000000000001_add_scatter_graph_type.py::downgrade` | The additive enum revision's reverse moves the stamp and changes nothing |
| MIG-004 | LOW | `src/mkobi/db/models/dashboard_filter_values.py::"both are created by revision"` | The filter-value model's index provenance names the wrong revision |
| MIG-005 | LOW | `docs/09-database/enums.md::"GraphType"` | The vocabulary reference omits two live values and cites an absent revision |
| MIG-006 | LOW | `src/mkobi/db/session.py::init_db` | A metadata-driven schema builder is exported and unused, outside the chain |
| MIG-007 | LOW | `alembic/versions/000000000000_initial_schema.py::".ai/tmp/schema-delta-report.md"` | The consolidation's provenance and its numbering gap are recorded only outside the tree |

#### MIG-001 — [HIGH] Batch reconciliation pages on `updated_at` with no index for it, over a table nothing deletes

**Anchor:** `src/mkobi/db/repositories/ingestion_batch_repo.py::IngestionBatchRepository.recovery_candidates`
**Anchor:** `src/mkobi/db/repositories/ingestion_batch_repo.py::IngestionBatchRepository.cleanup_candidates`
**Anchor:** `alembic/versions/000000000002_add_ingestion_batches.py::upgrade`
**Anchor:** `src/mkobi/db/models/ingestion_batch.py::IngestionBatch.__table_args__`
**Disambiguator:** `Batch.updated_at > after[0]`
**Checked:** static
**Why this band:** HIGH is the band for "a live predicate has no access path that can serve it".
Two live predicates have none: the keyset range on `updated_at` and the mandatory
`ORDER BY updated_at, id`. Not CRITICAL — no row is corrupted or lost. Not MEDIUM — the schema is
fully described by the chain; what is missing is an access path inside it, which is this block's
subject rather than a chain-record gap.
**Problem:** `recovery_candidates` and `cleanup_candidates` implement keyset pagination over the
pair `(updated_at, id)` and are drained to their configured cap by
`IngestionBatchReconciler.tick`, which the worker loop calls on every sweep interval. The chain and
the model declare three indexes on `ingestion_batches` — `(status, expires_at, lease_deadline)`,
`(dashboard_id, created_at)`, `(cleanup_status, cleanup_deadline)` — plus the primary key and the
unique `job_id`; none of them leads with `updated_at`, so no page boundary and no ordering can be
served from an index and each page is a scan of the table with a sort on top. Nothing anywhere
deletes `ingestion_batches` rows: there is no `delete(Batch)` or `DELETE FROM ingestion_batches` in
`src/`, and no retention window applies to these two tables (the only retention sweep in the code
covers `processing_logs`). The table is therefore monotonic, and the sort grows with every managed
upload while the sweep runs forever.
**Repro:** static — (1) list the index declarations on `ingestion_batches` in the revision and in
the model; (2) read the two candidate queries; (3) read the tick loop, which passes `after=` from
the last returned row and repeats until the per-tick cap is reached; (4) confirm no deletion path
for the table exists in `src/`.
**Impact:** the reconciler is the only sweeper of abandoned managed batches and the only driver of
owned-artifact cleanup. As the retained history grows, each sweep spends longer scanning and sorting
before it can renew its lease, so a batch stranded by a dead worker — and the files it owns — is
recovered and cleaned later on every subsequent tick. The on-call developer sees batches sitting in
a non-terminal state with no error to explain it.
**Root cause:** the keyset column was chosen for a stable sweep order while the index inventory was
derived from the state predicates the same queries filter on; nothing in the chain, in the model or
in a check reconciles an ordering with an access path.
**Fix:** declare one access path that covers the sweep order — a B-tree on
`(updated_at, id)` (optionally partial over the non-terminal or non-completed states the predicates
already select) in `IngestionBatch.__table_args__`, created by a new revision — or move the
pagination onto a column an existing index already leads with. On a populated table the index must
be built out of band following `docs/09-database/migration-index-policy.md` sections 1 and 5, the
same constraint revision `000000000003` already encodes.
**Verify:** new test needed: test_recovery_candidates_plan_uses_updated_at_index
**Related:** MIG-002

**Evidence — `Select-String -Path alembic/versions/*.py -Pattern "^revision|^down_revision"`
*(supports: one linear chain, single head, and the hole at 004)*:
```text
000000000000_initial_schema.py:29:revision: str = "000000000000"
000000000000_initial_schema.py:30:down_revision: str | Sequence[str] | None = None
000000000001_add_scatter_graph_type.py:5:revision: str = "000000000001"
000000000001_add_scatter_graph_type.py:6:down_revision: str | None = "000000000000"
000000000002_add_ingestion_batches.py:7:revision: str = "000000000002"
000000000002_add_ingestion_batches.py:8:down_revision: str | None = "000000000001"
000000000003_add_aggregate_audience_index.py:31:revision: str = "000000000003"
000000000003_add_aggregate_audience_index.py:32:down_revision: str | None = "000000000002"
000000000005_cascade_processing_logs_on_dashboard_delete.py:36:revision: str = "000000000005"
000000000005_cascade_processing_logs_on_dashboard_delete.py:37:down_revision: str | None = "000000000003"
000000000006_relax_managed_batch_inventory_constraints.py:41:revision: str = "000000000006"
000000000006_relax_managed_batch_inventory_constraints.py:42:down_revision: str | None = "000000000005"
```

**Evidence — `Select-String -Path alembic/versions/000000000002_add_ingestion_batches.py,src/mkobi/db/models/ingestion_batch.py -Pattern "ix_ingestion"`**
*(supports: the inventory has no `updated_at` entry)*:
```text
000000000002_add_ingestion_batches.py:103:"ix_ingestion_recovery",
000000000002_add_ingestion_batches.py:108:"ix_ingestion_dashboard", "ingestion_batches", ["dashboard_id", "created_at"]
000000000002_add_ingestion_batches.py:111:"ix_ingestion_cleanup",
ingestion_batch.py:114:Index("ix_ingestion_recovery", "status", "expires_at", "lease_deadline"),
ingestion_batch.py:115:Index("ix_ingestion_dashboard", "dashboard_id", "created_at"),
ingestion_batch.py:116:Index("ix_ingestion_cleanup", "cleanup_status", "cleanup_deadline"),
```

**Evidence — `Select-String -Path src/mkobi/db/repositories/ingestion_batch_repo.py -Pattern "Batch\.updated_at|order_by\(Batch\.updated_at"`**
*(supports: two live keyset predicates plus their required ordering)*:
```text
637:predicate = and_(predicate, Batch.updated_at <= upper)
642:Batch.updated_at > after[0],
643:and_(Batch.updated_at == after[0], Batch.id > after[1]),
650:.order_by(Batch.updated_at, Batch.id)
668:predicate = and_(predicate, Batch.updated_at <= upper)
673:Batch.updated_at > after[0],
674:and_(Batch.updated_at == after[0], Batch.id > after[1]),
681:.order_by(Batch.updated_at, Batch.id)
```

**Evidence — `Select-String -Path src/mkobi/**/*.py -Pattern "tick\("`** *(supports: the sweep runs from the worker loop)*:
```text
src\mkobi\services\ingestion_batch_reconciliation.py:226:async def tick(
src\mkobi\workers\data_worker.py:1762:await managed_reconciler.tick()
```

#### MIG-002 — [MEDIUM] The documented dims backfill revision is not in the chain, so a pre-collapse store has no recorded path

**Anchor:** `alembic/versions/000000000000_initial_schema.py::upgrade`
**Anchor:** `docs/09-database/schema-processing.md::"d4e5f6a7b8c9"`
**Anchor:** `docs/03-processing/processing-api.md::"Dimension-identity migration and rollout"`
**Anchor:** `docs/00-overview/data-flow.md::"Existing rows are normalised by a lossy migration"`
**Disambiguator:** `CREATE TABLE IF NOT EXISTS aggregated_data`
**Checked:** static
**Why this band:** MEDIUM is the band for "the schema state depends on something outside the
chain's record": the normalisation of retained `dims` identities was performed by a revision the
current chain does not contain, and nothing in the chain performs it now. Not HIGH — no populated
store is in evidence in this tree, so no live write is being refused or mis-defaulted today. Not
CRITICAL — no revision rewrites or deletes rows.
**Problem:** three schema references describe Alembic revision `d4e5f6a7b8c9`
(`down_revision = c3d4e5f6b8`) as the backfill that rewrites `""` `dims` identities to JSON `null`,
one of them as a HIGH-RISK rollout with a maintenance window, a backup step and a
roll-forward-only rule. That revision is not in `alembic/versions/`, and rendering the whole chain
offline produces no statement of any kind against `aggregated_data` — the only data-modifying
statements in the entire chain are the six `alembic_version` bookkeeping rows. The baseline's own
docstring states the reason: the rewrite "is omitted, because a fresh database has no
`aggregated_data` rows to migrate". Two consequences follow. First, the documented operator step
cannot be executed: the revision does not exist, and a database whose `alembic_version` still names
a pre-consolidation revision cannot be brought forward at all, because `alembic` refuses an unknown
revision id and no runbook in the tree names a stamp procedure. Second, a store whose
`aggregated_data` rows predate the consolidation keeps the non-injective identity the same
documents call the DP-103 defect: a legacy row that stored `""` for a missing category is now read
as a real empty-string category, and the read path's null arm never matches it.
**Repro:** static — (1) enumerate the revisions that exist; (2) search the whole tree for the cited
revision id: only a documentation mention and the baseline docstring's note that it was omitted
remain; (3) render `alembic upgrade head --sql` and observe that no statement touches
`aggregated_data`.
**Impact:** a developer who follows the processing schema reference to repair legacy dimension
identities finds nothing to run and no statement that the step was withdrawn; on any store created
before the consolidation, the missing-value and empty-string categories stay silently merged, which
under `APPEND` is precisely the cross-upload aggregate replacement the same pages describe.
**Root cause:** the consolidation into a single baseline dropped a data migration while the schema
references kept describing it as available, and no check ties a revision id cited in docs to a
revision in the chain.
**Fix:** pick one and make the other impossible — restore a data-only revision that performs the
rewrite (no DDL, refusing when two rows of one `(dashboard_id, graph_id)` would collapse), or
update `docs/09-database/schema-processing.md`, `docs/03-processing/processing-api.md` and
`docs/00-overview/data-flow.md` to state that no backfill exists in the chain and to name the
recovery path for a pre-consolidation volume. Either way the baseline docstring in
`000000000000_initial_schema.py::upgrade` should carry the decision beside the omission it
explains.
**Verify:** new test needed: test_every_revision_id_cited_in_docs_resolves_in_the_chain
**Related:** MIG-007

**Evidence — `Select-String -Path docs/*/*.md -Pattern "d4e5f6a7b8c9"`** *(supports: three documentation sites cite the revision)*:
```text
docs\00-overview\data-flow.md:154
docs\03-processing\processing-api.md:166
docs\09-database\schema-processing.md:172
```

**Evidence — `git ls-files alembic/versions`** *(supports: the cited revision is absent from the chain)*:
```text
alembic/versions/000000000000_initial_schema.py
alembic/versions/000000000001_add_scatter_graph_type.py
alembic/versions/000000000002_add_ingestion_batches.py
alembic/versions/000000000003_add_aggregate_audience_index.py
alembic/versions/000000000005_cascade_processing_logs_on_dashboard_delete.py
alembic/versions/000000000006_relax_managed_batch_inventory_constraints.py
```

**Evidence — `Select-String -Path up.sql -Pattern "^UPDATE|^INSERT|^DELETE"`** *(supports: the whole chain performs no data rewrite; rendered with `uv run alembic upgrade head --sql`)*:
```text
INSERT INTO alembic_version (version_num) VALUES ('000000000000') RETURNING alembic_version.version_num;
UPDATE alembic_version SET version_num='000000000001' WHERE alembic_version.version_num = '000000000000';
UPDATE alembic_version SET version_num='000000000002' WHERE alembic_version.version_num = '000000000001';
UPDATE alembic_version SET version_num='000000000003' WHERE alembic_version.version_num = '000000000002';
UPDATE alembic_version SET version_num='000000000005' WHERE alembic_version.version_num = '000000000003';
UPDATE alembic_version SET version_num='000000000006' WHERE alembic_version.version_num = '000000000005';
```

#### MIG-003 — [LOW] The additive enum revision's reverse moves the stamp and changes nothing

**Anchor:** `alembic/versions/000000000001_add_scatter_graph_type.py::downgrade`
**Disambiguator:** `Retain the additive label`
**Checked:** ran
**Why this band:** LOW — the phase's MEDIUM band is reserved for "a revision whose reverse cannot
restore what its forward removed", and this forward removed nothing: it added one enum label, so no
object is missing after the reverse. Not higher — the label is additive and harmless on its own.
**Problem:** `downgrade()` of revision `000000000001` is a docstring with no statement in it.
Rendered from the chain, the reverse to `000000000000` emits only the `alembic_version` update and
leaves the `scatter` label in `graph_type`, so a downgraded store's enumerated vocabulary is a
superset of the vocabulary the recorded revision declares. The docstring states the reason
(PostgreSQL cannot remove an enum label without rebuilding the type) and that reason is sound; what
is missing is any record that the pair is intentionally asymmetric, so the chain's contract — the
stamped revision describes the store — is broken silently and only in prose.
**Repro:** ran — `uv run alembic downgrade 000000000001:000000000000 --sql`; the rendered script
contains one `UPDATE alembic_version` and no DDL.
**Impact:** a reversibility rehearsal that steps the chain back and forward proves nothing about
this revision, and an environment that was rolled back one step still accepts `scatter` rows that
the application at that revision could not have produced, so a "rolled back" deployment is not the
schema it claims.
**Root cause:** an additive enum change cannot be reversed in place, and the chain has no
convention — such as the named refusal already used by revision `000000000006` — for recording an
irreversible step other than a docstring.
**Fix:** keep the irreversible behaviour and make it explicit in
`000000000001_add_scatter_graph_type.py::downgrade`: refuse when any `graphs` row carries
`scatter` (the same shape as
`000000000006_relax_managed_batch_inventory_constraints.py::_refuse_incompatible_retained_rows`),
or record the asymmetry in the index-DDL policy beside the other reverse-step rules so a rehearsal
cannot read a stamp-only reverse as a schema reverse.
**Verify:** new test needed: test_downgrade_of_the_enum_revision_refuses_retained_scatter_rows
**Related:** MIG-007

**Evidence — `uv run alembic downgrade 000000000001:000000000000 --sql`** *(supports: the reverse performs nothing)*:
```text
BEGIN;

-- Running downgrade 000000000001 -> 000000000000

UPDATE alembic_version SET version_num='000000000000' WHERE alembic_version.version_num = '000000000001';

COMMIT;
```

#### MIG-004 — [LOW] The filter-value model's index provenance names the wrong revision

**Anchor:** `src/mkobi/db/models/dashboard_filter_values.py::"both are created by revision"`
**Disambiguator:** `000000000002`
**Checked:** static
**Why this band:** LOW — "a comment that is the only record of a decision", and in this case the
record is wrong. Nothing observable changes; the schema and the model agree.
**Problem:** the module docstring says the two indexes in `__table_args__` "are created by revision
``000000000002``, which is the authority for this table's index inventory". Revision `000000000002`
creates only the two ingestion tables; both `uq_dashboard_filter_values` and
`idx_dashboard_filter_values_lookup` are created by the baseline `000000000000`, which
`docs/09-database/indexes.md` states correctly. The comment therefore sends the next reader to a
revision that drops the table whose indexes they are looking for.
**Repro:** static — read the docstring, then read the two revisions named: `000000000002` contains
no statement mentioning `dashboard_filter_values`.
**Impact:** the next person to change these indexes edits the wrong revision or treats a false
authority as the record, and neither the drift gate nor any test can see a docstring.
**Root cause:** the consolidation moved the index creation into the baseline and updated the
documentation, but not the model comment that had recorded the pre-consolidation provenance.
**Fix:** correct the provenance sentence in the module docstring of
`src/mkobi/db/models/dashboard_filter_values.py` to name `000000000000`.
**Verify:** new test needed: test_index_provenance_comments_name_an_existing_revision
**Related:** MIG-005, MIG-007

**Evidence — `Select-String -Path alembic/versions/000000000002_add_ingestion_batches.py -Pattern "dashboard_filter_values"`** *(supports: revision 002 touches no filter-value object)*:
```text
(no matches)
```

#### MIG-005 — [LOW] The vocabulary reference omits two live values and cites an absent revision

**Anchor:** `docs/09-database/enums.md::"GraphType"`
**Disambiguator:** `` `bar`, `line`, `pie`, `table` ``
**Checked:** static
**Why this band:** LOW — a documentation declaration that disagrees with both the application and
the store. The two authoritative declarations (process vocabulary and stored vocabulary) agree, so
no write is refused and no row is unreadable; what is wrong is the page people read instead.
**Problem:** `docs/09-database/enums.md` declares `graph_type` as `bar, line, pie, table` and
`processing_status` as `started, uploaded, processing, completed, failed`. The application declares
`GraphType.SCATTER` and `ProcessingStatus.QUEUED`, and the store holds both: revision
`000000000001` adds `scatter` to `graph_type`, and the baseline creates `processing_status` with
`queued` between `started` and `uploaded`. The same section explains the removal of `success` by
revision `4479eb53fd4e`, which is also not in the chain — the consolidation removed it.
**Repro:** static — compare the two tables in `docs/09-database/enums.md` against
`src/mkobi/models/enums.py` and against the two `CREATE TYPE` statements the chain renders.
**Impact:** the page a developer consults before writing an enum comparison or a report query says
`scatter` charts and `queued` rows cannot exist, while managed dashboards store both; an auditor or
a new maintainer reading it would conclude the stored vocabulary is a subset of the code's.
**Root cause:** the enum reference is maintained by hand while the enumerated types moved with the
chain and with the application vocabulary.
**Fix:** regenerate the two value rows and the `success`/`4479eb53fd4e` sentence in
`docs/09-database/enums.md` from `src/mkobi/models/enums.py` and from the `CREATE TYPE` statements
in `000000000000_initial_schema.py` and `000000000001_add_scatter_graph_type.py`.
**Verify:** new test needed: test_enum_reference_matches_application_and_stored_vocabulary
**Related:** MIG-004, MIG-007

**Evidence — `Select-String -Path docs/09-database/enums.md -Pattern "bar., .line|4479eb53fd4e|queued"`** *(supports: neither `scatter` nor `queued` appears; the cited revision appears once)*:
```text
247:> removed from the PostgreSQL ENUM by revision `4479eb53fd4e`; that revision's
```

#### MIG-006 — [LOW] A metadata-driven schema builder is exported and unused, outside the chain

**Anchor:** `src/mkobi/db/session.py::init_db`
**Anchor:** `src/mkobi/db/session.py::drop_db`
**Anchor:** `src/mkobi/db/__init__.py::"init_db"`
**Disambiguator:** `Base.metadata.create_all`
**Checked:** static
**Why this band:** LOW — no environment uses it today, so no store's schema is actually produced
outside the chain; what exists is a latent second declaration of the schema that would never write
`alembic_version`. Not MEDIUM — MEDIUM is for an environment whose schema the chain does not
describe, and no environment reaches this code.
**Problem:** `init_db()` builds the whole schema from the ORM metadata and `drop_db()` destroys it;
both are re-exported from `mkobi.db` and called by nothing — not by `src/`, not by `tests/`, not by
`Makefile.ps1`, not by any document. Every environment in the tree obtains its schema from the
chain instead: the development and production stacks run a dedicated `migrate` service executing
`alembic upgrade head` as the database owner with `AUTO_MIGRATE` false on the application and
worker, and the test tier recreates its database and applies the same chain. The helper is
nevertheless one import away from any module that already imports `mkobi.db`.
**Repro:** static — search the repository for `init_db` and `drop_db`: four hits, all definition or
re-export, no call site.
**Impact:** the first caller (a script, a benchmark, a new entrypoint) produces a schema the chain
does not describe and that no revision can subsequently upgrade: the tables already exist, and the
baseline is written with `CREATE TABLE IF NOT EXISTS`, so `alembic upgrade head` would accept the
pre-existing objects and stamp HEAD over a schema it never verified — after which
`DatabaseStarter.startup` sees a revision and serves requests against it.
**Root cause:** a convenience helper from before the migration tool existed survived the move to
the chain, and nothing in the tree records that it must not be used against a chain-owned database.
**Fix:** establish the intent, then act on it — remove `init_db` and `drop_db` from
`src/mkobi/db/session.py` and from the `mkobi.db` export list, or keep them and document them as
test-only with an explicit refusal when `alembic_version` exists. (Dead-code rule: the purpose is
established before removal, so this is an investigation, not a deletion order.)
**Verify:** new test needed: test_no_application_module_calls_metadata_create_all
**Related:** MIG-002

**Evidence — `Select-String -Path <all *.py,*.md,*.ps1 excluding .venv> -Pattern "init_db|drop_db"`** *(supports: definition and export only)*:
```text
src\mkobi\db\__init__.py:4: from mkobi.db.session import get_async_engine, get_session, init_db, drop_db
src\mkobi\db\__init__.py:11: "init_db",
src\mkobi\db\__init__.py:12: "drop_db",
src\mkobi\db\session.py:343: async def init_db() -> None:
src\mkobi\db\session.py:357: async def drop_db() -> None:
```

#### MIG-007 — [LOW] The consolidation's provenance and its numbering gap are recorded only outside the tree

**Anchor:** `alembic/versions/000000000000_initial_schema.py::".ai/tmp/schema-delta-report.md"`
**Disambiguator:** `reproduces the HEAD schema object-by-object`
**Checked:** static
**Why this band:** LOW — docstring and history residue; the chain itself is sound and single-headed.
**Problem:** the baseline's docstring says it "reproduces the HEAD schema object-by-object as
captured in ``.ai/tmp/schema-delta-report.md``" and then enumerates "6 enum types, 12 tables, every
index". The cited file does not exist — `.ai/tmp` is disposable by project rule — and the claim is
no longer true of this file alone: HEAD adds two ingestion tables, three enumerated types, the
audience expression index and `accepted_execution_policy` through later revisions. Separately, the
enumeration runs 000, 001, 002, 003, 005, 006: the gap exists because a revision was renumbered
from `000000000004` to `000000000005` to avoid colliding with a reserved number, and the only
record of that decision is a commit message, so a reader of the tree cannot tell whether `004` is
reserved or an accident.
**Repro:** static — read the baseline docstring; test for the cited path (absent); read the
revision enumeration; read the commit that renamed the file.
**Impact:** the derivation of the single baseline — the one revision whose correctness every other
revision rests on — is unauditable from the tree, and the reserved number is invisible to whoever
creates the next revision under this sequential-id convention, which is exactly the collision the
renumber was made to avoid.
**Root cause:** the consolidation recorded its derivation and its renumbering in transient
artefacts (a disposable `.ai/tmp` report and a commit message) rather than beside the chain.
**Fix:** replace the dangling reference in the docstring of
`alembic/versions/000000000000_initial_schema.py::upgrade` with the derivation that can still be
checked (this file plus revisions 001–006 equal HEAD), and record the reserved `000000000004`
where the next author looks — the revision's own docstring or
`docs/09-database/migration-index-policy.md`.
**Verify:** new test needed: test_migration_provenance_references_resolve
**Related:** MIG-002, MIG-004, MIG-005

**Evidence — `git show --stat --oneline 9e4d5690 -- alembic/versions`** *(supports: the renumber is recorded only in a commit)*:
```text
9e4d5690 fix(db): harden the cascade migration and pin the new head
 ..._cascade_processing_logs_on_dashboard_delete.py | 53 ------------
 ..._cascade_processing_logs_on_dashboard_delete.py | 93 ++++++++++++++++++++++
 2 files changed, 93 insertions(+), 53 deletions(-)
```

**Evidence — existence check for the cited derivation report** *(supports: the only record of how the baseline was derived is gone)*:
```text
PS> if (Test-Path .ai/tmp/schema-delta-report.md) { "EXISTS" } else { "MISSING .ai/tmp/schema-delta-report.md" }
MISSING .ai/tmp/schema-delta-report.md
```

## Distribution

| Severity | Count | Findings |
|---|---|---|
| CRITICAL | 0 | — (no enumerated value the application can emit and the column refuses, no undeclared delete action, no relationship held by one declaration only) |
| HIGH | 1 | MIG-001 |
| MEDIUM | 1 | MIG-002 |
| LOW | 5 | MIG-003, MIG-004, MIG-005, MIG-006, MIG-007 |

The empty CRITICAL band is the result, not an omission: the process and stored vocabularies have an
empty symmetric difference, every relationship's delete action is declared identically on both sides,
and every constraint the application writes through exists in both declarations.

## Fix Order

- **Dependencies:** MIG-007 before MIG-001 — the new index needs a revision number, and the reserved
  `000000000004` must be recorded before anyone mints it by collision. MIG-004, MIG-005 and MIG-002's
  documentation branch are independent of both and of each other. MIG-006's decision (remove or
  mark test-only) must land before any new entrypoint adopts `mkobi.db` wholesale.
- **Merge candidates:** MIG-004, MIG-005 and MIG-002's documentation branch share one root cause —
  statements about the chain were not updated when the chain was consolidated — and are one pass
  over the schema references. MIG-003 and MIG-007 share the "record an irreversible/historical
  decision beside the chain" cause.
- **Conflicting evidence:** None. MIG-002's "no backfill exists" and MIG-003's "the reverse performs
  nothing" are independent statements about different revisions.
- **Cross-phase conflicts:** MIG-001's cost consequence — unbounded growth of `ingestion_batches` and
  the scan cost of the sweep — is phase 11's and is not duplicated here; this report files only the
  missing access path. The drift gate (`alembic check` via `.\Makefile.ps1 migration-check`) is
  phase 08's and was not assessed; the start-up schema gate is phase 01's.
- **Rollout risk:** MIG-001's index must be built out of band on a populated deployment following
  `docs/09-database/migration-index-policy.md` sections 1 and 5 — an in-transaction build takes a
  table-wide write lock — and `PINNED_MIGRATION_HEAD` in
  `tests/dashboard_packages/theiss_installed_release_check.py` must move with the new revision,
  keeping `test_pinned_migration_head_is_the_tracked_head_revision` green. MIG-003's
  refusal, if adopted, must keep `tests/dashboard_packages/test_scatter_migration.py` green (it
  exercises upgrade only). MIG-002's documentation branch must not contradict
  `tests/dashboard_packages/test_batch_migration.py`, which downgrades to `000000000001` and
  therefore depends on the current reverse chain. MIG-006 removes an exported symbol: check that no
  test imports `mkobi.db.init_db` before deleting the export.

## Appendices

### Appendix A — The chain as a graph

`uv run alembic heads` plus the declared predecessors in MIG-001's first fence: six revisions, one
head (`000000000006`), one base (`000000000000`, `down_revision = None`), no branch point, and no
revision whose declared predecessor resolves to nothing. The only irregularity is the missing
`000000000004`, which is a numbering convention gap rather than a graph gap: `000000000005` declares
`000000000003` as its predecessor. *(supports: block 1's head count and edge resolution; MIG-007 for
the gap's only record.)*

```text
PS> uv run alembic heads
000000000006 (head)
```

### Appendix B — Where each environment's schema comes from

Recorded for block 8; every row reaches the chain, which is why this produced no finding. The
development and production stacks run a one-shot `migrate` service that applies the chain as the
database owner, with `AUTO_MIGRATE` disabled on the application and worker so neither can mutate
the schema at start-up; the test tier recreates its own database and applies the same chain; the
cluster role and its grants are established by the docker init script before any migration runs,
which `docker/init-scripts/shared/app-role-grants.sql` states as its explicit purpose (roles are
cluster-global and deliberately not a revision's business). *(supports: the environment ×
schema-source matrix, and the `starter.auto_migrate` default of `False`.)*

```text
62:migrate:
80:command: ["alembic", "upgrade", "head"]
87:DATABASE__USER: postgres
153:DATABASE__USER: mkobi_app
237:# AUTO_MIGRATE removed - migrations handled by dedicated migrate service
310:DATABASE__USER: mkobi_app
342:AUTO_MIGRATE: "false"
```
```text
tests/conftest.py:178:os.environ.setdefault("RECREATE_TEST_DB", "true")
tests/conftest.py:767:recreate_test_db=True,
src/mkobi/db/starter.py:140:auto_migrate: bool = False,
src/mkobi/db/starter.py:476:await self._apply_migrations(test_url)
```

### Appendix C — Vocabulary parity, both directions

The process vocabulary and the stored vocabulary agree on every stored enumerated type, so block 5
produced no finding against the code: `user_role`, `dashboard_permission_level`, `filter_type`,
`registration_status`, `processing_status`, `graph_type` (including `scatter` from revision
`000000000001`) and the three ingestion types have identical value sets on both sides. The only
parity defect found is documentary (MIG-005), and the only ordering difference — the application
declares `uploaded` before `queued` while the stored type lists `queued` first — changes only the
sort order of the type itself, which no live query orders by. *(supports: the symmetric difference
is empty for code-versus-store.)*

### Appendix D — Referential actions per relationship

Both declarations state the same action for every relationship, so block 7 produced no finding:
`dashboards.layout_id` and `dashboards.created_by` → `SET NULL`; `graphs.dashboard_id`,
`aggregated_data.dashboard_id`/`graph_id`, `dashboard_access.user_id`/`dashboard_id`,
`dashboard_filters.dashboard_id`/`filter_id`, `processing_configs.dashboard_id` and
`ingestion_batch_members.batch_id` → `CASCADE`; `registration_requests.reviewed_by` and
`ingestion_batches.dashboard_id`/`uploader_id` → `SET NULL`; `processing_logs.dashboard_id` →
`CASCADE` after revision `000000000005`, which is the one relationship whose declaration the chain
had to correct and whose data loss the ratification record and `docs/09-database/schema-processing.md`
both state. *(supports: no relationship is constrained on one side only.)*
