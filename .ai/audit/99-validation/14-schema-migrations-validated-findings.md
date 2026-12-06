---
phase: "14"
phase_name: "schema-migrations"
id_prefix: "MIG"
mode: "problems-only"
report_status: "validated"
executor: "validator"
severity_taxonomy: ".kilo/commands/audit/phases/14-audit-schema-migrations.md#severity-taxonomy"
code_ref: "d7ff8516"
---

# Audit Findings — Validation Report

## Summary

Seven audited findings (`MIG-001`–`MIG-007`) were re-derived from this tree at `d7ff8516`, the
commit the input names. The working tree differs from that commit only in line endings on two
configuration documents that no finding touches, so the audit's `code_ref` is honest. No finding is
rejected, merged, recorded as not substantiated or left unsettled; the limits on the support behind
them are listed in Appendix B. Two are confirmed in place
(`MIG-003`, `MIG-004`); four are confirmed with a recorded correction to their supporting evidence
(`MIG-001`, `MIG-005`, `MIG-006`, `MIG-007`); one is re-graded from MEDIUM to LOW (`MIG-002`)
because the only environment that would need the documented backfill is the pre-consolidation store
that `docs/SPEC.md` row 3.48 explicitly declares unsupported.

The highest audited band remains HIGH (`MIG-001`): no index in the chain or in the model leads with
`updated_at`, so the reconciliation sweep's keyset predicate and its `(updated_at, id)` ordering
have no access path. The mechanism the report attaches to that defect is weaker than stated: the
"scan of the table with a sort on top" and the unbounded-growth narrative were not observed (the
input's own Scope says no plan was observed), and the status predicates behind the sweep are
indexed. The defect survives; the cost belongs to phase 11.

Three supporting claims were corrected rather than confirmed as written: the plan shape of the
reconciliation pages (above); the assertion that the offline chain emits "no statement of any kind"
against `aggregated_data` (it emits its DDL; it emits no DML); and the assertion that a
metadata-created schema lets `alembic upgrade head` stamp HEAD silently (revision `000000000002`
fails on its unguarded `CREATE TABLE`, and the migration transaction rolls back). The input's own
output carries six validation-level defects (`VAL-14-001`–`VAL-14-006`), one MEDIUM and five LOW.

## Scope

**Examined:** all 15 anchors and 7 disambiguators of `MIG-001`–`MIG-007`; the six tracked revisions
and their declared predecessor graph; each cited revision's forward and reverse; the
`IngestionBatch` model and the two reconciliation candidate queries; the reconciler tick and its
worker call site; the default sweep interval and every retention/cleanup path in `src/`;
`docs/SPEC.md` row 3.48 (the migration-reset ruling), `docs/09-database/*` and
`docs/03-processing/processing-api.md`; `src/mkobi/db/session.py` and the `mkobi.db` export list;
the referenced rollout tests (`test_scatter_migration.py`, `test_batch_migration.py`,
`test_theiss_installed_release_check.py`) and `PINNED_MIGRATION_HEAD`; the phase-14 rubric; the
shared `.codex/templates/audit-findings.md`; the sixteen raw reports (the input is raw, `15` and `16`
are raw) and the thirteen already-validated reports (`01`–`13`).

**Tools:** static reading with `read`/`grep`; `git ls-files`, `git log`, `git show`,
`git rev-parse`; `uv run alembic heads`; `uv run alembic upgrade head --sql`;
`uv run alembic downgrade 000000000001:000000000000 --sql`;
`uv run alembic upgrade d4e5f6a7b8c9 --sql`; `Select-String` and `Get-ChildItem`.

**Not verified:** no database was created, migrated, downgraded or stamped, so no plan shape
(`EXPLAIN`) was observed and no populated store was exercised. The unknown-revision refusal is
reproduced in offline SQL generation and derived from Alembic's resolver, not observed against a
stamped pre-consolidation database. No runtime growth or scan cost was measured; that consequence
is phase 11's. The shared `bidb_test` database was not touched. No source, test, documentation,
`.kilo`/`.agents`/`.codex` file or the raw findings report was modified; this report is the only
artefact written.

## Distribution

| Severity | Audited | Confirmed in place | Confirmed with adjustment | Re-graded | Merged | Rejected | Not substantiated | Unsettled |
|---|---|---|---|---|---|---|---|---|
| CRITICAL | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| HIGH | 1 | 0 | 1 (`MIG-001`) | 0 | 0 | 0 | 0 | 0 |
| MEDIUM | 1 | 0 | 0 | 1 (`MIG-002` → LOW) | 0 | 0 | 0 | 0 |
| LOW | 5 | 2 (`MIG-003`, `MIG-004`) | 3 (`MIG-005`, `MIG-006`, `MIG-007`) | 0 | 0 | 0 | 0 | 0 |
| **Total** | **7** | **2** | **4** | **1** | **0** | **0** | **0** | **0** |

After adjudication the actionable bands are HIGH 1 (`MIG-001`) and LOW 6 (`MIG-002`–`MIG-007`). The
MEDIUM band is empty by ruling, not by omission. Validation-level defects are counted separately in
the `VAL-14-` section and never interleaved with these bands.

## Findings

| ID | Audited band | Disposition | Final band | Anchors resolved |
|---|---|---|---|---|
| MIG-001 | HIGH | confirmed (supporting claims corrected) | HIGH | yes (4/4) |
| MIG-002 | MEDIUM | re-graded (MEDIUM → LOW) | LOW | yes (4/4) |
| MIG-003 | LOW | confirmed in place (reproduced offline) | LOW | yes (1/1) |
| MIG-004 | LOW | confirmed in place | LOW | yes (1/1) |
| MIG-005 | LOW | confirmed (fix scope corrected) | LOW | yes (1/1) |
| MIG-006 | LOW | confirmed (impact corrected) | LOW | yes (3/3) |
| MIG-007 | LOW | confirmed (provenance claim corrected) | LOW | yes (1/1) |

### MIG-001 — [HIGH] — CONFIRMED (supporting claims corrected)

**Anchor:** all four resolve:
`src/mkobi/db/repositories/ingestion_batch_repo.py::IngestionBatchRepository.recovery_candidates`,
`src/mkobi/db/repositories/ingestion_batch_repo.py::IngestionBatchRepository.cleanup_candidates`,
`alembic/versions/000000000002_add_ingestion_batches.py::upgrade`,
`src/mkobi/db/models/ingestion_batch.py::IngestionBatch.__table_args__`.
**Disambiguator:** `Batch.updated_at > after[0]` occurs in both queries (repo lines 642, 673).
**Checked:** static, re-derived here.

**Re-derived:** the model declares exactly three secondary indexes on `ingestion_batches`
(`ix_ingestion_recovery (status, expires_at, lease_deadline)`, `ix_ingestion_dashboard
(dashboard_id, created_at)`, `ix_ingestion_cleanup (cleanup_status, cleanup_deadline)`), and the
revision declares the same three; the primary key is `id` and `job_id` is unique, so none leads with
`updated_at`. Both candidate queries build a keyset predicate on `Batch.updated_at` and order by
`(Batch.updated_at, Batch.id)`; `tick` drains them to `recovery_candidates_per_tick` /
`cleanup_candidates_per_tick` by passing the last row's pair as `after`, and the worker calls
`tick` on the shipped 300-second interval (`data_worker.py:1638`, `1762`). No production code
deletes a batch row: a recursive search of `src/` finds no `delete(Batch)`, `delete(IngestionBatch)`
or `DELETE FROM ingestion_batches`; the only retention setting is `LOGS_RETENTION_DAYS`, consumed
by `DatabaseStarter.cleanup_old_logs` for `processing_logs`. Rows deleted in `tests/` are test
fixtures, not a runtime sweep.

**Band:** HIGH retained under the phase rubric ("a live predicate has no access path that can serve
it"). The keyset range on `updated_at` has no index in either declaration, and the mandatory
`(updated_at, id)` order cannot be supplied by any declared access path. Not CRITICAL: no row is
corrupted or lost. Not MEDIUM: the gap is inside the chain's schema, not a chain-record gap.

**Limit:** the input's Problem states each page is "a scan of the table with a sort on top". No plan
was observed, and the input's own Scope says the access-path statements are "a static reading of
the declared indexes against the compiled predicates". `status NOT IN (terminal)` can be served by
`ix_ingestion_recovery` and `cleanup_status <> completed` by `ix_ingestion_cleanup`, so a full-table
scan is not a static consequence. What is static is that the planner cannot obtain the `(updated_at,
id)` order from any index, so it must sort whatever the filters return; the claim that the sort
"grows with every managed upload" is unproven and partly contradicted by those filters. The defect
does not depend on the corrected wording.

**Disposition:** confirmed; the missing access path is phase 14's, the cost consequence is phase
11's (and phase 11's validated report files no duplicate). The primary remedy is executable: add a
B-tree on `(updated_at, id)` to `IngestionBatch.__table_args__` and create it in a new revision
(plain form serves both sweeps; a partial index can serve only one predicate family). The fallback
("move the pagination onto a column an existing index leads with") is a repository-contract change
and is not the smallest executable path.

```text
src/mkobi/db/models/ingestion_batch.py:114-116
Index("ix_ingestion_recovery", "status", "expires_at", "lease_deadline")
Index("ix_ingestion_dashboard", "dashboard_id", "created_at")
Index("ix_ingestion_cleanup", "cleanup_status", "cleanup_deadline")

src/mkobi/db/repositories/ingestion_batch_repo.py:626-684
642/673  Batch.updated_at > after[0]
650/681  .order_by(Batch.updated_at, Batch.id)

src/mkobi/services/ingestion_batch_reconciliation.py:226-264  (tick: while processed < cap, after = (candidate.updated_at, candidate.id))
src/mkobi/workers/data_worker.py:1638  interval_seconds: int = 300
src/mkobi/workers/data_worker.py:1762  await managed_reconciler.tick()

Get-ChildItem src -Recurse -Filter *.py | Select-String "DELETE FROM ingestion_batch|delete\(IngestionBatch|delete\(Batch\)"  -> no match
Get-ChildItem src -Recurse -Filter *.py | Select-String "retention|purge|prune" -> only LOGS_RETENTION_DAYS / processing-log cleanup
```
*(supports: three indexes, none leading with `updated_at`; two live keyset predicates; no production delete path)*

### MIG-002 — [MEDIUM → LOW] — RE-GRADED

**Anchor:** all four resolve: `alembic/versions/000000000000_initial_schema.py::upgrade`,
`docs/09-database/schema-processing.md::"d4e5f6a7b8c9"`,
`docs/03-processing/processing-api.md::"Dimension-identity migration and rollout"`,
`docs/00-overview/data-flow.md::"Existing rows are normalised by a lossy migration"`.
**Disambiguator:** `CREATE TABLE IF NOT EXISTS aggregated_data` occurs at baseline line 205.
**Checked:** static, re-derived here.

**Re-derived:** the three documents cite revision `d4e5f6a7b8c9` (`down_revision =
c3d4e5f6b8`) exactly where the input says, one of them as a `[HIGH-RISK]` rollout with a maintenance
window, backup and roll-forward-only rule. `git ls-files alembic/versions` lists six revisions and
none is `d4e5f6a7b8c9`; `git log --all -- alembic/versions/d4e5f6a7b8c9*` shows the revision existed
before the consolidation commit `d1fb147e`, and the baseline docstring says the rewrite "is
omitted, because a fresh database has no `aggregated_data` rows to migrate". The rendered chain
contains no `UPDATE`/`INSERT`/`DELETE` outside `alembic_version`. `uv run alembic upgrade
d4e5f6a7b8c9 --sql` fails with `Can't locate revision identified by 'd4e5f6a7b8c9'`, and no runbook
in `docs/` or `Makefile.ps1` names an `alembic stamp` procedure.

**Band:** re-graded MEDIUM → LOW. The rubric's MEDIUM trigger is "the schema state depends on
something outside the chain's record: an environment whose schema the chain does not describe". The
only environment that could depend on the missing rewrite is a store stamped by the old
thirteen-revision chain, and `docs/SPEC.md` row 3.48 records the Product Owner decision that "the
project is in development, carries no valuable data and requires no backward compatibility with the
prior 13-revision chain, so the chain is reset to the single baseline." No such environment is
supported or in evidence; the input's own "Why this band" concedes "no populated store is in
evidence in this tree". By present state the live defect is stale schema documentation that names a
revision the chain no longer contains and a rollout that cannot be executed. That is the LOW
residue class ("a comment that is the only record of a decision"), not MEDIUM. The defect and the
documentation fix stand; the band was too high because the report did not consult the decision
record.

**Limit:** a stamped pre-consolidation database was not built; the refusal is reproduced in
offline SQL generation and is Alembic's documented resolver behaviour, not an observed run.

**Disposition:** re-graded and confirmed in substance. The documentation branch is the executable
one: correct the three pages and record the disposition of a pre-consolidation volume (drop and
recreate) beside the baseline's omission. The restore-revision branch is not executable as written:
a new data-only revision at HEAD cannot resolve a database stamped with a removed id (the whole
thirteen-revision ancestry is absent), and re-introducing the old ids contradicts SPEC 3.48. The
input's Verify test (`test_every_revision_id_cited_in_docs_resolves_in_the_chain`) is the right
guard for the documentation branch.

```text
docs/00-overview/data-flow.md:154
docs/03-processing/processing-api.md:166
docs/09-database/schema-processing.md:172
  -> "Alembic revision `d4e5f6a7b8c9` (`down_revision = c3d4e5f6b8`) backfills ... `""` dims values to JSON `null`"

git ls-files alembic/versions  -> 000000000000, 001, 002, 003, 005, 006 (no d4e5f6a7b8c9)
git log --all --oneline -- alembic/versions/d4e5f6a7b8c9* -> present before d1fb147e (consolidation)
docs/SPEC.md:252  "requires no backward compatibility with the prior 13-revision chain, so the chain is reset to the single baseline"

PS> uv run alembic upgrade d4e5f6a7b8c9 --sql
ERROR [alembic.util.messaging] Can't locate revision identified by 'd4e5f6a7b8c9'
```
*(supports: three docs cite a revision absent from the chain; the Product Owner closed backward compatibility)*

### MIG-003 — [LOW] — CONFIRMED IN PLACE (reproduced offline)

**Anchor:** `alembic/versions/000000000001_add_scatter_graph_type.py::downgrade` resolves; the body is a docstring
only (the file ends after it). **Disambiguator:** `Retain the additive label` is that docstring.
**Checked:** ran (offline SQL generation), and re-run here.

**Re-derived:** `upgrade()` issues `ALTER TYPE graph_type ADD VALUE IF NOT EXISTS 'scatter'`;
`downgrade()` issues nothing. The rendered reverse from `000000000001` to `000000000000` contains one
`UPDATE alembic_version` and no DDL, so a downgraded store keeps the `scatter` label. The reason in
the docstring is sound (PostgreSQL cannot remove an enum label in place), and revision
`000000000006` provides the project's named-refusal precedent
(`IncompatibleDowngradeRefused`). The input's band reasoning is correct: the rubric's MEDIUM
example is "a revision whose reverse cannot restore what its forward removed", and this forward
removed nothing (it added one label), so the LOW "revision that asserts nothing" class applies to
the reverse.

**Limit:** the reverse was rendered offline; no store was downgraded.

**Disposition:** confirmed in place. The refusal remedy is executable and does not disturb the
shipped rehearsals: no test downgrades through this revision (`test_batch_migration.py` stops at
`000000000001`; `test_scatter_migration.py` upgrades only; `test_audience_index_migration.py`
downgrades to its parent `000000000002`). The alternative (record the asymmetry in the index-DDL
policy) is documentation-only.

```text
PS> uv run alembic downgrade 000000000001:000000000000 --sql
UPDATE alembic_version SET version_num='000000000000' WHERE alembic_version.version_num = '000000000001';
(no other statement)
```
*(supports: the reverse moves the stamp and changes nothing)*

### MIG-004 — [LOW] — CONFIRMED IN PLACE

**Anchor:** `src/mkobi/db/models/dashboard_filter_values.py::"both are created by revision"` resolves.
**Disambiguator:** `000000000002` occurs in that docstring. **Checked:** static, re-derived.

**Re-derived:** the module docstring says the two indexes "are created by revision
`000000000002`, which is the authority for this table's index inventory". Revision `000000000002`
contains no mention of `dashboard_filter_values`; the baseline creates both
`uq_dashboard_filter_values` and `idx_dashboard_filter_values_lookup`, and
`docs/09-database/indexes.md` states the baseline correctly. The model's `__table_args__` matches
both indexes, so the schema and model agree; only the provenance sentence is wrong, which cannot
be seen by `alembic check` or any test. LOW is the correct band ("a comment that is the only record
of a decision" — here a wrong one).

**Disposition:** confirmed; the one-sentence docstring correction in
`DashboardFilterValue`'s module docstring is executable and disturbs nothing.

```text
src/mkobi/db/models/dashboard_filter_values.py:6-11
  "both are created by revision ``000000000002``, which is the authority for this table's index inventory"

alembic/versions/000000000002_add_ingestion_batches.py  -> no `dashboard_filter_values` match
alembic/versions/000000000000_initial_schema.py:288/291  -> CREATE UNIQUE INDEX uq_dashboard_filter_values / CREATE INDEX idx_dashboard_filter_values_lookup
docs/09-database/indexes.md:294  -> both created by the baseline
```
*(supports: the provenance sentence names the wrong revision)*

### MIG-005 — [LOW] — CONFIRMED (fix scope corrected)

**Anchor:** `docs/09-database/enums.md::"GraphType"` resolves (section heading line 112).
**Disambiguator:** `` `bar`, `line`, `pie`, `table` `` occurs at lines 35 and 577. **Checked:**
static, re-derived.

**Re-derived:** the application declares `GraphType.SCATTER` and `ProcessingStatus.QUEUED`. The
store holds both: the baseline creates `graph_type` with four labels and
`processing_status` with `queued` between `started` and `uploaded`, and revision `000000000001`
adds `scatter`. `docs/09-database/enums.md` omits both values at every declaration site, and its
`4479eb53fd4e` citation names a revision absent from the chain (removed by the consolidation).
`docs/09-database/schema-processing.md` already states the correct six-value lifecycle and the
retirement history, so the stale page is the outlier. LOW is correct: no write is refused, no row
is unreadable, and the two authoritative declarations (code and store) agree.

**Disposition:** confirmed; the defect is real and the remedy is a documentation edit. The
input's Fix says "regenerate the two value rows", but the stale sets recur at eight declaration
sites: the reference-table rows for `GraphType` and `ProcessingStatus` (lines 35, 39), the
`GraphType` code block and value table (lines 116–130), the `ProcessingStatus` code block and value
table (lines 227–243), and the PostgreSQL ENUM Types table (lines 577, 579). A literal
"two rows" edit leaves six of the eight stale. Recorded as `VAL-14-004`. The fix should also keep
the `FilterType` retirement note intact (`C14-17`, see `VAL-14-006`).

```text
docs/09-database/enums.md:35   | 3 | GraphType | `bar`, `line`, `pie`, `table` | ...
docs/09-database/enums.md:39   | 7 | ProcessingStatus | `started`, `uploaded`, `processing`, `completed`, `failed` | ...
docs/09-database/enums.md:577  | graph_type | GraphType | `bar`, `line`, `pie`, `table` |
docs/09-database/enums.md:579  | processing_status | ProcessingStatus | `started`, `uploaded`, `processing`, `completed`, `failed` |
Select-String docs/09-database/enums.md "scatter|queued" -> no match
src/mkobi/models/enums.py  GraphType.SCATTER; ProcessingStatus.QUEUED
000000000000_initial_schema.py:47/53  ENUM("bar","line","pie","table") / queued in processing_status
000000000001_add_scatter_graph_type.py:13  ALTER TYPE graph_type ADD VALUE IF NOT EXISTS 'scatter'
```
*(supports: the page omits two live values at every site and cites an absent revision)*

### MIG-006 — [LOW] — CONFIRMED (impact corrected)

**Anchor:** all three resolve: `src/mkobi/db/session.py::init_db` (line 343),
`src/mkobi/db/session.py::drop_db` (line 357), `src/mkobi/db/__init__.py::"init_db"`
(import/`__all__`). **Disambiguator:** `Base.metadata.create_all`
occurs inside `init_db`. **Checked:** static, re-derived.

**Re-derived:** both helpers build/drop the schema from ORM metadata and are re-exported from
`mkobi.db`. A recursive search of `src/`, `tests/`, `docs/`, `scripts/`, `docker/`, `alembic/`,
`.github/` and `Makefile.ps1` returns exactly four hits — the two definitions and the import and
`__all__` entries — so nothing calls them. Every environment reaches the chain instead: the base
Compose and dev overlay run a one-shot `migrate` service (`alembic upgrade head`) as `postgres`,
the app/worker carry `AUTO_MIGRATE: "false"`, and the test tier recreates and migrates. The
documents are silent on `init_db`, so the specification corpus does not expect it; the dead-code
label is substantiated.

**Band:** LOW retained. No environment uses it today, so no live store is produced outside the
chain; the rubric's higher MEDIUM example ("an environment whose schema the chain does not
describe") is not met until a caller appears.

**Limit / correction:** the input's impact chain ("`alembic upgrade head` would accept the
pre-existing objects and stamp HEAD over a schema it never verified") does not reproduce. The
baseline is deliberately idempotent (`CREATE TABLE IF NOT EXISTS`, enum `checkfirst=True`, index
`IF NOT EXISTS`, conditional trigger creation), but revision `000000000002` is not: it calls
`op.create_table` twice and `op.create_index` three times with no guard, and the rendered chain
emits `CREATE TABLE ingestion_batches (` without `IF NOT EXISTS`. `alembic/env.py` wraps the whole
run in one `context.begin_transaction()`, so the duplicate-table failure rolls the baseline's
`alembic_version` insert back; no revision is recorded, and
`DatabaseStarter.startup` then raises `SchemaNotFoundError`. The real hazard is an unrevisioned
HEAD schema that the chain cannot apply onto without a manual drop (or an undocumented
`alembic stamp`), not a silent stamp. Recorded as `VAL-14-001`.

**Disposition:** confirmed; the remedy still needs the intent ruling the input asks for (remove the
exports, or keep them and refuse when `alembic_version` exists). Both branches are executable; no
test imports either symbol (`tests/` grep returns no hit), so removal disturbs no shipped test.

```text
src/mkobi/db/session.py:343/357  async def init_db / async def drop_db; Base.metadata.create_all / drop_all
src/mkobi/db/__init__.py:4,11,12  import + __all__ entries

uv run alembic upgrade head --sql:
248:CREATE TABLE ingestion_batches (        <- 000000000002, no IF NOT EXISTS
124-130:CREATE ... IF NOT EXISTS ... aggregated_data ...   <- baseline, idempotent

alembic/env.py:95-96  with context.begin_transaction(): context.run_migrations()
src/mkobi/db/starter.py:265-269  if not current_rev: raise SchemaNotFoundError(...)
```
*(supports: the helper is unused; the chain's rev 002 is not idempotent, so no silent stamp)*

### MIG-007 — [LOW] — CONFIRMED (provenance claim corrected)

**Anchor:** `alembic/versions/000000000000_initial_schema.py::".ai/tmp/schema-delta-report.md"` resolves (docstring
lines 8–11). **Disambiguator:** `reproduces the HEAD schema object-by-object` occurs there.
**Checked:** static, re-derived.

**Re-derived:** the docstring says the baseline "reproduces the HEAD schema object-by-object as
captured in `.ai/tmp/schema-delta-report.md`: 6 enum types, 12 tables, every index ... and its 4
triggers". The cited file is absent, and `.ai/tmp/*` is ignored by `.gitignore`, so the derivation
report is genuinely outside the tree. The baseline itself creates 12 tables and 6 enum types; the
rendered HEAD creates 14 tables and 9 enum types (revision 002 adds the two ingestion tables and
their three enums; revision 006 adds `accepted_execution_policy`; revision 003 adds the audience
index), so the sentence is stale as a description of HEAD. The revision enumeration is
000, 001, 002, 003, 005, 006; `git show --name-status 9e4d5690 -- alembic/versions` records the
renumber (`D 000000000004...`, `A 000000000005...`), and no file in the tree mentions
`000000000004`, so the reserved number is recorded only in the commit message.

**Band:** LOW retained ("a comment that is the only record of a decision" / dangling provenance).
The chain itself is single-headed and sound.

**Correction:** the finding's title says "the consolidation's provenance and its numbering gap are
recorded only outside the tree". The consolidation *decision* is recorded in the tree at
`docs/SPEC.md` row 3.48 (`d1fb147`, TOPO-106, single baseline, reset ruling); only the
object-by-object derivation and the reserved `000000000004` are outside. Recorded as
`VAL-14-005`; the remedy stands and should be scoped to the derivation and the reserved number.

**Disposition:** confirmed; replace the dangling reference with the checkable derivation (this file
plus revisions 001–006 equal HEAD) and record the reserved `000000000004` beside the chain or in
`docs/09-database/migration-index-policy.md`. Docstring/documentation only.

```text
alembic/versions/000000000000_initial_schema.py:8-11  cites .ai/tmp/schema-delta-report.md
Test-Path .ai/tmp/schema-delta-report.md -> MISSING
.gitignore:259  .ai/tmp/*
uv run alembic upgrade head --sql: 14 CREATE TABLE (excl. alembic_version), 9 CREATE TYPE
git show --name-status 9e4d5690 -- alembic/versions
D 000000000004_cascade_processing_logs_on_dashboard_delete.py
A 000000000005_cascade_processing_logs_on_dashboard_delete.py
Get-ChildItem docs,src,tests,alembic -Recurse | Select-String "000000000004" -> no match
docs/SPEC.md:252  records the consolidation decision (commit d1fb147, TOPO-106)
```
*(supports: the derivation report and the reserved number are outside the tree; the consolidation decision is not)*

## Validation-Level Findings

These are defects in the audit's own output, graded by the phase-99 scale. They are not part of the
`MIG-` bands above.

### VAL-14-001 — [LOW] `MIG-006`'s stated consequence does not reproduce

**Observation:** the input says the first caller of `init_db` produces a schema "the chain does not
describe and that no revision can subsequently upgrade ... `alembic upgrade head` would accept the
pre-existing objects and stamp HEAD over a schema it never verified". The baseline is idempotent,
but revision `000000000002` is not: `op.create_table` (twice) and `op.create_index` (three times)
are unguarded, and the rendered chain emits `CREATE TABLE ingestion_batches (` without `IF NOT
EXISTS`. Running the upgrade against a metadata-created HEAD schema therefore fails at `002` inside
`env.py`'s single transaction, which rolls the baseline's `alembic_version` insert back; the
starter then raises `SchemaNotFoundError` rather than serving against a stamped schema. The real
consequence is an unrevisioned schema the chain cannot apply onto without a manual drop or an
undocumented stamp — a latent operational trap, not a silent HEAD stamp.

**Effect:** a reader could design the guard against the wrong failure mode (checking for a revision
when the failure occurs before one is written), and the input's stated "stamp HEAD" hazard
overstates what the chain permits.

**Disposition:** recorded, not repaired. `MIG-006`'s verdict and remedy are unaffected; the impact
paragraph is corrected in this report. The raw report is not edited.

```text
uv run alembic upgrade head --sql
248:CREATE TABLE ingestion_batches (
124:CREATE INDEX IF NOT EXISTS idx_aggregated_data_dashboard_id ON aggregated_data (dashboard_id);
alembic/versions/000000000002_add_ingestion_batches.py:15,115  op.create_table(...)
alembic/versions/000000000002_add_ingestion_batches.py:102,107,110  op.create_index(...)
alembic/env.py:95-96  with context.begin_transaction(): context.run_migrations()
src/mkobi/db/starter.py:265-269  if not current_rev: raise SchemaNotFoundError(...)
```
*(supports: 002 is unguarded; the migration is one transaction; no revision survives a failure)*

### VAL-14-002 — [MEDIUM] `MIG-002` is graded above its rubric and its first remedy contradicts a recorded ruling

**Observation:** `docs/SPEC.md` row 3.48 records the Product Owner decision that the project "carries
no valuable data and requires no backward compatibility with the prior 13-revision chain, so the
chain is reset to the single baseline". `MIG-002` grades MEDIUM on "the schema state depends on
something outside the chain's record" while itself conceding "no populated store is in evidence";
the only state that depends on the missing rewrite is the pre-consolidation store the ruling
abandons. The report did not consult `docs/SPEC.md` (its Scope names only the schema references
under `docs/09-database/` and `docs/03-processing/`, plus the data-flow anchor). Separately, the
evidence sentence "rendering the whole chain offline produces no statement of any kind against
`aggregated_data`" is false: the rendered chain creates the table and all six of its indexes; what
it never emits is DML.

**Effect:** the band over-prioritises a closed environment, and the first remedy branch ("restore a
data-only revision that performs the rewrite") cannot resolve a database stamped with a removed
id — the whole thirteen-revision ancestry is absent — so it would not help the store it names and
would re-open a path the ruling closed. A reader choosing that branch would spend work on a
non-solution.

**Disposition:** re-grade applied (MEDIUM → LOW) in this report; the documentation branch is the
only executable one, and it should also record what an operator does with a pre-consolidation
volume (drop and recreate), which `MIG-002`'s fix does not name. The "no statement of any kind"
wording is corrected in the finding above. Raw report not edited.

```text
docs/SPEC.md:252  "the project is in development, carries no valuable data and requires no backward compatibility with the prior 13-revision chain, so the chain is reset to the single baseline."
uv run alembic upgrade head --sql | Select-String "aggregated_data"
CREATE TABLE IF NOT EXISTS aggregated_data (
CREATE INDEX IF NOT EXISTS idx_aggregated_data_dashboard_id ...
CREATE INDEX IF NOT EXISTS idx_aggregated_data_graph_id ...
CREATE INDEX IF NOT EXISTS idx_aggregated_data_dashboard_graph ...
CREATE INDEX IF NOT EXISTS idx_aggregated_data_dims_gin ...
CREATE UNIQUE INDEX IF NOT EXISTS uq_aggregated_data_dashboard_graph_dims ...
CREATE INDEX IF NOT EXISTS idx_aggregated_data_dashboard_graph_audience ...
```
*(supports: the ruling closes backward compatibility; the chain emits DDL, not DML)*

### VAL-14-003 — [LOW] `MIG-001`'s plan shape and growth are not established

**Observation:** the input states "each page is a scan of the table with a sort on top" and "the
sort grows with every managed upload while the sweep runs forever", while its own Scope states that
no plan was observed and every access-path statement is "a static reading of the declared indexes
against the compiled predicates". The filters behind both queries are indexed (`ix_ingestion_recovery`
leads with `status`; `ix_ingestion_cleanup` leads with `cleanup_status`), so the planner can narrow
the set before sorting; a full-table scan is not a static consequence. What is static is that no
index supplies the `(updated_at, id)` order, so a sort is required over the filtered rows.

**Effect:** the mechanism reads as measured when it is not, and the growth narrative attributes a
cost to history that the status filters may exclude. The band (HIGH for the unserved predicate/order)
is not affected, but the reader cannot tell which half is proved.

**Disposition:** recorded, not repaired; the finding above carries the corrected wording. If the
cost is the point, `EXPLAIN` at a populated scale belongs to phase 11, which files no duplicate.

```text
src/mkobi/db/models/ingestion_batch.py:114  Index("ix_ingestion_recovery", "status", "expires_at", "lease_deadline")
src/mkobi/db/models/ingestion_batch.py:116  Index("ix_ingestion_cleanup", "cleanup_status", "cleanup_deadline")
.ai/audit/14-schema-migrations/findings.md:37-45  "no plan shape was observed ... static reading"
.ai/audit/14-schema-migrations/findings.md:72-82  "each page is a scan of the table with a sort on top"
```
*(supports: the scan/growth claim exceeds the stated evidence; the filters are indexed)*

### VAL-14-004 — [LOW] `MIG-005`'s fix covers two of eight stale declaration sites

**Observation:** the input's Fix says "regenerate the two value rows and the `success`/`4479eb53fd4e`
sentence". The stale `GraphType`/`ProcessingStatus` sets occur at eight sites: the reference-table
rows (lines 35, 39), the `GraphType` code block and value table (116–130), the `ProcessingStatus`
code block and value table (227–243), and the PostgreSQL ENUM Types table (577, 579). An edit that
changes only two rows leaves the page self-contradictory.

**Effect:** the remediation the report authorises does not remove the defect it describes unless
the implementer independently searches the page.

**Disposition:** recorded; the `MIG-005` disposition expands the fix to all eight sites.

```text
Select-String docs/09-database/enums.md "bar\`, \`line\`, \`pie\`, \`table" -> 35, 577
Select-String docs/09-database/enums.md "started\`, \`uploaded\`, \`processing" -> 39, 579
docs/09-database/enums.md:116-130  GraphType code block + value table (no SCATTER)
docs/09-database/enums.md:227-243  ProcessingStatus code block + value table (no QUEUED)
```
*(supports: eight stale sites, not two rows)*

### VAL-14-005 — [LOW] `MIG-007`'s provenance claim is broader than the evidence

**Observation:** `MIG-007` is titled "The consolidation's provenance and its numbering gap are
recorded only outside the tree". The consolidation decision is recorded in the tree at
`docs/SPEC.md` row 3.48 (commit `d1fb147`, TOPO-106, single baseline, reset ruling). Only the
object-by-object derivation report (`.ai/tmp`) and the reserved `000000000004` are outside the
tree.

**Effect:** a reader may treat the whole consolidation as unrecorded and rebuild a provenance the
specification already carries. The dangling `.ai/tmp` reference and the unrecorded reserved number
remain real defects.

**Disposition:** recorded; the `MIG-007` finding above narrows the claim and keeps the remedy.

```text
docs/SPEC.md:252  records the consolidation decision (commit d1fb147, TOPO-106)
alembic/versions/000000000000_initial_schema.py:8-11  cites missing .ai/tmp/schema-delta-report.md
git show --name-status 9e4d5690 -- alembic/versions  -> D 000000000004 / A 000000000005
```
*(supports: the decision is in-tree; only the derivation and the reserved number are not)*

### VAL-14-006 — [LOW] The report omits the `C14-17` hand-over it is the named owner of

**Observation:** the report's Appendix C records `filter_type` as having identical value sets on
both sides and therefore "no parity defect". That is true, but `docs/SPEC.md` row 3.44, six
documentation files (seven mentions) and two source comments defer the removal of the retired
inert `range` label (and the migration of stored rows) to phase 14 under `C14-17`. The input's
blocks never mention the hand-over, and no finding or roadmap row carries it.

**Effect:** the one schema-cleanup task explicitly assigned to this phase is invisible in the
phase's output, so the roadmap cannot schedule it and a later reader cannot tell whether phase 14
declined it or missed it.

**Disposition:** recorded; a `MIG-` finding or a roadmap row should record `C14-17` as phase 14's
deferred work, with the stored-row migration and the `FilterType.RANGE`/`filter_type` removal
scoped together.

```text
docs/SPEC.md:247  "FilterType.RANGE and the filter_type PostgreSQL label remain and are inert; their removal is deferred to phase 14 (C14-17)"
docs/09-database/enums.md:168
docs/11-guides/extend-filters.md:60,128
src/mkobi/models/dashboard.py:25
src/mkobi/models/types.py:228
src/mkobi/models/enums.py  FilterType.RANGE = "range"
000000000000_initial_schema.py:50  ENUM("select", "multiselect", "range", "date", ...)
```
*(supports: a documented phase-14 obligation is absent from the phase-14 report)*

## Rejected and Merged Findings

**Rejected:** none. Every audited claim has a static or reproduced basis at `d7ff8516`.

**Merged:** none. Candidates considered and declined:

- `MIG-002`, `MIG-004`, `MIG-005` and `MIG-007` share the process cause "prose about the chain was
  not updated at consolidation", and the input itself lists them as one documentation pass. They are
  kept distinct because each names a different artefact, a different wrong statement and a different
  correction; merging would lose the anchor-specific fixes and the re-grade record.
- `MIG-003` and `MIG-007` both concern recording an irreversible/historical decision beside the
  chain. They are adjacent, not duplicates: one is a reverse step, the other a provenance note.
- `MIG-006` and phase 08's validated `QLT-011` are both "exported symbol with no production caller",
  but the symbols, owners and remedies differ; no merge.
- `MIG-001` and phase 11 are not duplicates: phase 14 files the missing access path; phase 11's
  validated report files no `ingestion_batches` cost finding. The input explicitly defers cost to 11.

## Cross-Finding Analysis

- **`MIG-001` ↔ phase 11 (validated).** The missing access path is phase 14's; the growth/scan cost
  is phase 11's and is not filed there. No conflict. The input's deferral is correct; its own cost
  wording (`VAL-14-003`) should not be read as a phase-11 measurement.
- **`MIG-005` ↔ `CHT-009` (phase 16, raw).** `CHT-009` is the frontend defect that a `scatter` graph
  is drawn as a bar; `MIG-005` is the database page that says `scatter` cannot exist. Same symptom
  family, different artefacts and owners; cross-reference, not duplicate. The phase-16 report notes
  `docs/09-database/enums.md` still lists four graph types, which corroborates `MIG-005`.
- **`MIG-006` ↔ `QLT-011` (phase 08, validated).** Adjacent dead-export class, different symbols.
  `QLT-011` concerns validators; `MIG-006` concerns a schema builder outside the chain. No merge.
- **`MIG-002` ↔ `docs/SPEC.md` 3.48.** The report's MEDIUM premise conflicts with the recorded
  no-backward-compatibility ruling; the conflict is resolved by the re-grade and `VAL-14-002`, not by
  editing the raw report.
- **`C14-17` seam (phase 16 → phase 14).** Phase 16's `SPEC.md` 3.44 defers the `range` label removal
  to phase 14; phase 14's report is silent. This is an ownership seam, recorded as `VAL-14-006`, not
  a cross-phase duplicate.
- **Template contract (set-wide).** Phase 14's Report Output names `.ai/audit/templates/audit-findings.md`,
  which does not exist; the template actually used is `.codex/templates/audit-findings.md`, and phase
  99's block-8 description (six front-matter fields, six per-finding fields, a `zone` field) matches
  neither. This is the same root cause already recorded as `VAL-11-010` in the phase-11 validated
  report, so no duplicate `VAL-14` identifier is minted; the phase-14 consequence is that the input's
  seven front-matter fields and eleven per-finding fields match the `.codex` template, not the path
  its own phase file names.
- **Sibling state.** The input is raw. Raw reports exist for `14`, `15`, `16`; validated reports exist
  for `01`–`13`. No sibling makes a rival claim about any `MIG-` subject, and no sibling uses the
  `MIG-` prefix.

## Fix Order and Roadmap

- **Dependencies:** `MIG-007` before `MIG-001` is a numbering-hygiene dependency, not a build
  dependency: the new index revision should not be minted as `000000000004`, because `MIG-007`
  records that number as reserved for the unmerged P3 candidate. Neither change blocks the other's
  code; the reservation can be recorded first at trivial cost.
- **Documentation pass (one edit):** `MIG-002` (documentation branch only), `MIG-004`, `MIG-005` (all
  eight sites) and `MIG-007` are independent of the code and of each other. `MIG-002`'s doc branch
  must state the disposition of a pre-consolidation volume; `MIG-005`'s must not disturb the
  `FilterType` retirement note.
- **`MIG-006`:** needs an intent ruling (remove the exports, or keep them and refuse when
  `alembic_version` exists) before any edit. Removal is safe for shipped tests; the corpus is silent.
- **`MIG-001`:** the only schema change. Add the index to the model and a new revision; on a populated
  deployment build it out of band per `docs/09-database/migration-index-policy.md` sections 1 and 5;
  move `PINNED_MIGRATION_HEAD` in `tests/dashboard_packages/theiss_installed_release_check.py` from
  `000000000006` to the new head and keep
  `test_pinned_migration_head_is_the_tracked_head_revision` green; `.\Makefile.ps1 migration-check`
  must stay clean.
- **`C14-17`:** record it as phase 14 work (retire `FilterType.RANGE`, remove the `filter_type` label,
  migrate stored `range` rows). It is independent of the seven findings and should not be folded into
  the `MIG-005` documentation edit beyond keeping the existing retirement note.
- **Merge/conflict summary:** no conflicting evidence among the seven; the only conflict is
  `MIG-002`'s MEDIUM premise against `docs/SPEC.md` 3.48, resolved by re-grade.

## Rollout Safety

- **`MIG-001`:** the index build on a populated `ingestion_batches` takes a table-wide write lock if
  run in-transaction, so the policy's out-of-band `CREATE INDEX CONCURRENTLY` precedes the revision
  and the revision lands as a state no-op (policy 1.4, 5.1). The new revision moves
  `PINNED_MIGRATION_HEAD` (`000000000006` today) and both candidate queries are unchanged, so
  `test_pinned_migration_head_is_the_tracked_head_revision` must be updated with the pin, not
  weakened. `.\Makefile.ps1 migration-check` must remain clean, which requires the index in both the
  model and the chain. No shipped test asserts the absence of the index.
- **`MIG-002`:** documentation only. Do not add a data revision. `test_batch_migration.py` downgrades
  to `000000000001`; a doc edit does not touch the reverse chain, so it stays green.
- **`MIG-003`:** a named refusal in `downgrade()` executes only on a downgrade that crosses
  `000000000001`; no shipped test does (`test_batch_migration.py` stops at `000000000001`;
  `test_scatter_migration.py` upgrades only; `test_audience_index_migration.py` downgrades to
  `000000000002`). A full downgrade to base would now refuse while `scatter` rows exist, which is the
  intended behaviour and should be documented as one-way. The doc-only alternative disturbs nothing.
- **`MIG-004`/`MIG-005`/`MIG-007`:** documentation only; no test asserts the stale statements.
- **`MIG-006`:** removing the two exports touches `mkobi/db/__init__.py`; no test imports them. If
  the keep-and-refuse branch is chosen, the refusal must be exercised in a unit test (no database
  required if it checks for the table/revision through the injected engine).
- **`C14-17`:** removal of a stored enum label requires a type rebuild or a retained inert label;
  test rows with `range` must be migrated or the removal refused. This is a separate rollout, not a
  side effect of the documentation pass.

## Execution Validation

| Finding | Target resolved | Remedy executable | Dependencies / order | What executing it disturbs |
|---|---|---|---|---|
| MIG-001 | yes (`IngestionBatch.__table_args__`, new revision slot 007) | yes (primary), fallback is a repository contract change | after `MIG-007` records 004; out-of-band build on populated stores | `PINNED_MIGRATION_HEAD`, `migration-check`, any DB-plan assumptions in tests; no data change |
| MIG-002 | yes (three docs + baseline docstring) | doc branch yes; restore branch no (unresolvable id, contradicts SPEC 3.48) | independent; doc pass | nothing (documentation); do not touch the reverse chain |
| MIG-003 | yes (`downgrade` + policy) | yes (refusal) or doc-only | independent | full downgrade now refuses on `scatter` rows; no shipped test crosses 001 |
| MIG-004 | yes (module docstring) | yes | independent | nothing |
| MIG-005 | yes (`docs/09-database/enums.md`, eight sites) | yes, once scoped to all eight | independent; keep `C14-17` note | nothing |
| MIG-006 | yes (`session.py`, `db/__init__.py`) | yes, after an intent ruling | before any new entrypoint adopts `mkobi.db` | removes/keeps public symbols; no test imports them |
| MIG-007 | yes (baseline docstring, policy doc) | yes | before `MIG-001` mints a revision | nothing; the reserved number becomes visible |
| C14-17 | yes (enum member, stored label, stored rows) | yes, as a separate migration | after the stored-row census | enum rebuild or retained label; seeded/test rows with `range` |

No recommendation in the input is a bare "be more careful": every fix names a symbol or a document.
`MIG-002`, `MIG-003`, `MIG-006` and `MIG-001` offer alternatives; in each case the primary branch is
executable, but only `MIG-002`'s alternative is *not* executable and must not be chosen.

## Warnings

- **`MIG-002` re-grade changes the priority, not the defect.** The three schema references are still
  wrong and an operator can still be sent to a non-existent `[HIGH-RISK]` revision. The fix is a
  documentation edit plus a recorded drop-and-recreate disposition; adding a data revision is not
  executable and contradicts the ruling.
- **The MEDIUM band is now empty.** That is a valid outcome, not an omission; the input's single
  MEDIUM was graded on a closed environment.
- **`MIG-001`'s cost narrative is unmeasured.** The missing access path is real; the "grows with
  every upload" claim is phase 11's and is not established. A future reader should not treat the
  narrative as a measurement.
- **`MIG-006` is a live latent trap.** The unused helper is one import away and produces a schema the
  chain cannot apply onto (`VAL-14-001`). LOW reflects that no environment calls it today, not that
  a caller would be harmless.
- **The phase's `C14-17` obligation is unrecorded** (`VAL-14-006`). The retired `range` label and its
  stored rows are phase 14 work; the phase's report neither schedules nor declines it.
- **Template-path drift (set-wide).** The phase file names `.ai/audit/templates/audit-findings.md`,
  which does not resolve; the usable template is `.codex/templates/audit-findings.md`. Same root
  cause as `VAL-11-010`; no duplicate identifier minted here.
- **Working tree.** `git status --porcelain` reports only line-ending differences on
  `docs/06-backend/configuration.md` and `docs/99-reference/configuration-reference.md`; neither is
  in any finding's evidence, so `code_ref: d7ff8516` remains accurate.

## Required Fixes

1. **Apply the `MIG-002` re-grade** in the validated record (done here); in remediation, implement
   only the documentation branch and record the disposition of a pre-consolidation volume.
2. **Correct `MIG-005` at all eight sites**, not "the two value rows" (`VAL-14-004`).
3. **Correct `MIG-006`'s impact** in the planning copy: the chain fails at `000000000002`; it does
   not stamp HEAD silently (`VAL-14-001`).
4. **Correct `MIG-001`'s plan shape/growth wording**; keep the missing-access-path finding
   (`VAL-14-003`).
5. **Narrow `MIG-007`'s provenance claim**: the consolidation decision is in `docs/SPEC.md` 3.48;
   only the derivation report and the reserved `000000000004` are outside (`VAL-14-005`).
6. **Record `C14-17`** as phase 14's deferred schema cleanup (`VAL-14-006`).
7. **Do not edit the raw report from this validation**; every correction above is recorded here and
   the raw file is preserved.

## Advisory Recommendations

- Add the two tests the input proposes: `test_recovery_candidates_plan_uses_updated_at_index`
  (assert the access path in the model/chain or via `EXPLAIN` on a scratch database) and
  `test_every_revision_id_cited_in_docs_resolves_in_the_chain` (a documentation guard that would
  have caught `MIG-002`, `MIG-005` and `MIG-007`'s dangling references in one pass).
- Prefer the plain composite `(updated_at, id)` index over a partial one: one access path serves both
  `recovery_candidates` (non-terminal) and `cleanup_candidates` (terminal + not-completed), whereas a
  partial index can serve only one predicate family.
- Keep `init_db`/`drop_db` out of `mkobi.db`'s public API even if they are retained; if retained,
  make them refuse against a chain-owned database and name them test-only.
- Record the reserved `000000000004` beside the chain (baseline docstring or the index policy) so the
  next author does not mint it by collision.
- Regenerate the enum reference from `src/mkobi/models/enums.py` and the rendered `CREATE TYPE`
  statements rather than editing it by hand; add a doc-parity test.
- Note the seam with phase 16 on `scatter`: the doc fix (`MIG-005`) and the renderer fix (`CHT-009`)
  are independent but should land together so the documentation and the product agree.

## Appendices

### Appendix A — Reproductions performed by this validation

```text
PS> uv run alembic heads
000000000006 (head)

PS> uv run alembic upgrade head --sql
(lines: 378; DML against application tables: none)
INSERT INTO alembic_version (version_num) VALUES ('000000000000') RETURNING alembic_version.version_num;
UPDATE alembic_version SET version_num='000000000001' WHERE alembic_version.version_num = '000000000000';
UPDATE alembic_version SET version_num='000000000002' WHERE alembic_version.version_num = '000000000001';
UPDATE alembic_version SET version_num='000000000003' WHERE alembic_version.version_num = '000000000002';
UPDATE alembic_version SET version_num='000000000005' WHERE alembic_version.version_num = '000000000003';
UPDATE alembic_version SET version_num='000000000006' WHERE alembic_version.version_num = '000000000005';

PS> uv run alembic downgrade 000000000001:000000000000 --sql
-- Running downgrade 000000000001 -> 000000000000
UPDATE alembic_version SET version_num='000000000000' WHERE alembic_version.version_num = '000000000001';
(no DDL)

PS> uv run alembic upgrade d4e5f6a7b8c9 --sql
ERROR [alembic.util.messaging] Can't locate revision identified by 'd4e5f6a7b8c9'
FAILED: Can't locate revision identified by 'd4e5f6a7b8c9'

PS> uv run alembic upgrade head --sql | Select-String "CREATE TABLE|CREATE TYPE"
15 CREATE TABLE (12 baseline application tables + 2 ingestion tables + alembic_version)
9  CREATE TYPE (6 baseline + ingestion_batch_status + ingestion_cleanup_status + ingestion_member_status)
```
*(supports: single head; no DML in the chain; the enum reverse is stamp-only; the cited revision cannot resolve; HEAD's object count)*

```text
Get-ChildItem src -Recurse -Filter *.py | Select-String "DELETE FROM ingestion_batch|delete\(IngestionBatch|delete\(Batch\)"
-> no match (tests only: test_batch_preparation.py, test_batch_publication.py, test_batch_repository.py, test_dashboard_deletion_retention.py, theiss_v2_package_rollback.py)

Get-ChildItem src -Recurse -Filter *.py | Select-String "retention|purge|prune"
-> app.py:103, config.py:82/85/1727-1729, db/starter.py:31/143/152/287/772-783, workers/data_worker.py:1083
   (processing_logs only)

Get-ChildItem src -Recurse -Filter *.py | Select-String "from mkobi\.db\.models|import mkobi\.db\.models"
-> the models package imports every model; `mkobi.db.__init__` imports dev_seeders -> models,
   so Base.metadata is fully populated by the time the re-exported init_db is reachable

Get-ChildItem src,tests,docs,... | Select-String "init_db|drop_db"
-> src\mkobi\db\__init__.py:4,11,12; src\mkobi\db\session.py:343,357 (no call site)
```
*(supports: no production batch delete or retention; the metadata builder sees all models; no caller)*

### Appendix B — Coverage ledger (residual footer)

| Block | What was examined | Items reached | Unsettled |
|---|---|---|---|
| 1. Claim re-derived from the executing path | 7 findings, 15 anchors, 7 disambiguators | 15/15 anchors resolve; 7/7 disambiguators present | none |
| 2. Vacuous-control angle | every check/gate a finding leans on | 0 shipped gates used as proof; `alembic check` deliberately not claimed; all Verify entries are "new test needed" | none |
| 3. Grade against the phase rubric | 7 bands against the 4-band rubric | 7/7; 1 re-grade (`MIG-002`) | none |
| 4. Which side moves | code vs docs per finding | 2 code/schema (`MIG-001`, `MIG-006`), 1 code-or-doc (`MIG-003`), 4 doc/comment (`MIG-002`, `MIG-004`, `MIG-005`, `MIG-007`) | none |
| 5. Recommendation executability | 7 recommendations + 1 hand-over | 7/7 targets resolve; `MIG-002`'s restore branch is not executable; `MIG-005`'s scope is incomplete | none |
| 6. Cross-phase conflict/ownership | 16 raw, 13 validated sibling reports | 3 adjacent claims (`CHT-009`, `QLT-011`, phase 11); 1 seam (`C14-17`); 0 conflicts | none |
| 7. Finding-ID namespace | `MIG-` declared; in-tree markers | 7 IDs minted; 0 in-source `MIG-` markers; 0 reuse; `VAL-14-` had 0 markers | none |
| 8. Shared template as controlled artefact | 7 front-matter fields, 11 per-finding fields × 7 | all present; no line-number locators; summary violates the "no mechanism" style note (advisory) | template path does not resolve (set-wide, `VAL-11-010`) |
| 9. Input rests on its own declared blocks | per finding support class | 6 static, 1 reproduced offline (`MIG-003`); no finding relies on an unnamed angle | none |
| 10. Validated report as artefact | this report | disposition tally matches 7 verdicts; IDs preserved; `MIG-` and `VAL-14-` never share a table | see Appendix B "Unsettled" below |
| 11. Shared angles | vacuous-control, cross-resource side-effect | vacuous-control applied to every gate; no cross-resource side-effect claim in the input binds the second angle | none |

**Unsettled claims and limits:** (i) the query plan for the two reconciliation pages was not observed
(`EXPLAIN` not run); the finding's band does not depend on it. (ii) No populated store was migrated or
downgraded; `MIG-002`'s unknown-revision refusal and `MIG-003`'s reverse were reproduced in offline
SQL generation. (iii) `MIG-006`'s duplicate-table failure is a static consequence of the rendered
unguarded `CREATE TABLE`, not an observed run. (iv) Table growth and sweep cost were not measured
(phase 11's). (v) The shared `bidb_test` database was not read or written.

### Appendix C — Finding-ID namespace record

| Prefix | Declared in | Minted by this pass | In-source markers | Reuse across phases | Ruling |
|---|---|---|---|---|---|
| `MIG-` | `.kilo/commands/audit/phases/14-audit-schema-migrations.md` Report Output; input front matter `id_prefix: "MIG"` | `MIG-001`–`MIG-007` (preserved, not renumbered) | none found in `src/`, `tests/`, `docs/`, `alembic/`, `docker/`, `scripts/`, `Makefile.ps1` | none; no sibling report uses `MIG-` | the first run of this phase mints `MIG-`; a future run continues at `MIG-008` |
| `VAL-14-` | phase-99 output contract; `VAL-` is the validation-level prefix | `VAL-14-001`–`VAL-14-006` | none found in the tree before this pass | no `VAL-14-` in any sibling | minted from `001`; no collision |

The compound form is phase `"14"` + `MIG-` (audited) and `VAL-14-` (validation-level). The two
prefixes never share a table: the `MIG-` index carries the phase-14 severity scale, the `VAL-14-`
section carries the phase-99 scale.

### Appendix D — Anchor resolution inventory

| Finding | Anchors | Disambiguator | Result |
|---|---|---|---|
| MIG-001 | `IngestionBatchRepository.recovery_candidates`, `cleanup_candidates`, `000000000002::upgrade`, `IngestionBatch.__table_args__` | `Batch.updated_at > after[0]` | 4/4, token at repo 642/673 |
| MIG-002 | `000000000000::upgrade`, `schema-processing.md::"d4e5f6a7b8c9"`, `processing-api.md::"Dimension-identity migration and rollout"`, `data-flow.md::"Existing rows are normalised by a lossy migration"` | `CREATE TABLE IF NOT EXISTS aggregated_data` | 4/4, token at baseline 205 |
| MIG-003 | `000000000001::downgrade` | `Retain the additive label` | 1/1, token in the downgrade docstring |
| MIG-004 | `dashboard_filter_values.py::"both are created by revision"` | `000000000002` | 1/1, token in the module docstring |
| MIG-005 | `docs/09-database/enums.md::"GraphType"` | `` `bar`, `line`, `pie`, `table` `` | 1/1, token at 35/577 |
| MIG-006 | `session.py::init_db`, `session.py::drop_db`, `db/__init__.py::"init_db"` | `Base.metadata.create_all` | 3/3, token at session 353 |
| MIG-007 | `000000000000::".ai/tmp/schema-delta-report.md"` | `reproduces the HEAD schema object-by-object` | 1/1, token in the baseline docstring |

No anchor in the input is a line number; every locator is a `path::symbol` or
`path::"exact token"`, and every line number in this report appears only inside pasted output.

