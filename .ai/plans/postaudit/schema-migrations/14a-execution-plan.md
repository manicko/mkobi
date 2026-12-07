# 14a — Schema Migrations: Execution Plan

**Plan:** 14a · **Lane:** `postaudit/schema-migrations` · **Source:** [14 — Schema Migrations Remediation Plan](./14-schema-migrations-remediation-plan.md)
**Date:** 2026-12-06 · **Author role:** planner (dependency-aware task specification)

---

## 0. Provenance and scope guard

| Item | Value |
| --- | --- |
| Worktree | `C:\py_dev\mkobi\.worktrees\misty-wizard` |
| Branch | `worktree/mkobi-misty-wizard-1875be4f` |
| HEAD at planning time | `39d477a6` (`docs(ai): add post-audit remediation plans by worktree`) |
| Working tree | clean (`git status --porcelain` empty) |
| Validated findings | [`.ai/audit/99-validation/14-schema-migrations-validated-findings.md`](../../../audit/99-validation/14-schema-migrations-validated-findings.md) (re-derived at `d7ff8516`) |
| Pre-execution audit | [`.ai/tmp/14-schema-migrations-preaudit.md`](../../../tmp/14-schema-migrations-preaudit.md) (defects P-1…P-6, risks R-1…R-12) |
| Program integration order | [`.ai/plans/postaudit/README.md`](../README.md) item 5 ("Migrations") |

**Exemplar note (provenance).** The task names `.ai/plans/postaudit/http-boundaries/07a-execution-plan.md`
as the shape reference. That file **does not exist** at `39d477a6` (`git ls-files .ai/plans/postaudit`
lists only the remediation plans plus this folder's `14-…` plan). This execution plan therefore follows
the shape requirements stated in the planning brief and the repository's own plan/task conventions
([`.ai/plans/85-multi-task-batch-210-252.md`](../../85-multi-task-batch-210-252.md) for block structure and
evidence labelling; [`.ai/tasks/done/003-verify-scoped-http-fixture.md`](../../../tasks/done/003-verify-scoped-http-fixture.md)
for the task YAML template fields). If `07a` appears before execution, reconcile section names only; the
block content is independent of it.

**This document is the only artefact this planning pass writes.** No source, test, Alembic, documentation
or audit file is modified. Everything below is a specification for an implementor.

**Evidence labels used in this plan:** **[S]** stated by the source plan / validated findings · **[B]**
re-derived from this tree at `39d477a6` (path given) · **[D1]–[D8]** binding Tech Lead decision (the eight
numbered decisions in the planning brief) · **[A]** planning assumption, stated so it can be falsified.

---

## 1. Scope

| Finding | Band | Change class | Block |
| --- | --- | --- | --- |
| MIG-001 | HIGH | schema: model index + hand-written revision `000000000007` + head move + docs + measurements | 2 |
| MIG-003 | LOW | schema: refusing `downgrade` in revision `000000000001` + policy/runbook floor | 3 |
| MIG-006 | LOW | code: remove two unused exports and their dead import | 4 |
| MIG-002 | LOW | documentation (three pages) | 1 |
| MIG-004 | LOW | documentation (one module docstring) | 1 |
| MIG-005 | LOW | documentation (`docs/09-database/enums.md`, eight sites + one citation) | 1 |
| MIG-007 | LOW | documentation (baseline docstring derivation + reserved `000000000004`) | 1 |
| C14-17 | deferred | record-only gate in the migration policy; no code, no data, no enum change | 1 |

**Out of scope by decision:** `FilterType.RANGE`, the `filter_type` PostgreSQL label, stored `range`
rows and every transitional read/UI path (`[D4]`, SPEC row 3.44). Regenerating `enums.md` from code and
the rendered `CREATE TYPE` set (`[D4]`). Any `alembic/env.py` change **beyond** the §6/`[D9]`
transaction-ownership fix — log configuration remains plan 10's
(`tests/test_migration_lock.py` pins both; pre-audit §8). Pagination code, the reconciler tick, the worker,
and any repository/service/worker behaviour (pre-audit §8; plans 01/03).

---

## 2. Architecture check and assumption classification

### 2.1 Invariants this plan must not break

| # | Invariant | Evidence |
| --- | --- | --- |
| INV-1 | Alembic is the only schema authority; no ORM `create_all`/`drop_all` entry point survives | `[S]` source plan; `[B]` `src/mkobi/db/session.py::init_db`, `::drop_db` are the last two |
| INV-2 | Every application index is both declared in a model and created by the chain | `[B]` `docs/09-database/indexes.md::"Model/chain index census"`; enforced by `.\Makefile.ps1 migration-check` |
| INV-3 | Index DDL is in-transaction `CREATE INDEX IF NOT EXISTS`; `CREATE INDEX CONCURRENTLY` is never issued from a revision | `[B]` `docs/09-database/migration-index-policy.md` §1.1–1.3; `[B]` `tests/test_migration_index_policy.py` |
| INV-4 | `alembic/env.py` keeps its lock SQL, retry helper, key, logging, unlock and `finally` structure; this lane makes only the scoped transaction-ownership fix in §6 (commit the lock-acquisition transaction before `run_sync`). Plan 10's logging change remains independent. | `[B]` `tests/test_migration_lock.py::TestMigrationLockSourceContract` |
| INV-5 | A revision file's `revision:` / `down_revision:` stay at column 0 in the annotated form | `[B]` `tests/dashboard_packages/test_theiss_installed_release_check.py::test_pinned_migration_head_is_the_tracked_head_revision` parses `line.startswith("revision:")` |
| INV-6 | `000000000004` is never minted (reserved for an unmerged candidate) | `[B]` `git show --name-status 9e4d5690 -- alembic/versions`; no in-tree mention |
| INV-7 | Tests are adjusted where they hard-code the chain head; production code is not distorted for tests | `AGENTS.md` rule 2; `[B]` pre-audit P-1 |
| INV-8 | No role DDL (`GRANT`, `REVOKE`, `CREATE ROLE`, `ALTER DEFAULT PRIVILEGES`) appears under `alembic/` | `[B]` `tests/test_app_role_grants_artefact.py::test_alembic_contains_no_role_ddl` |

### 2.2 Binding decisions incorporated (not re-opened)

| Decision | Content | Where it lands |
| --- | --- | --- |
| `[D1]` | `Index("ix_ingestion_paging", "updated_at", "id")` + hand-written `000000000007_add_ingestion_batch_paging_index.py`, `down_revision = "000000000006"`, 003-shaped offline branch and typed `PagingIndexRequiresOutOfBandBuild`; `alembic heads` re-run immediately before authoring; never 004 | Block 2 |
| `[D2]` | MIG-003 is probe-based (006 convention), revision-local `IncompatibleDowngradeRefused`, 003-style `context.is_offline_mode()` guard, stamp-only otherwise; floor 001 documented | Block 3 |
| `[D3]` | MIG-006 removes `init_db`/`drop_db`, their `mkobi.db` imports/`__all__` entries and the then-unused `Base` import | Block 4 |
| `[D4]` | Documentation scope: MIG-002 three docs, MIG-004 docstring, MIG-005 eight sites + `4479eb53fd4e`, MIG-007 derivation + 004; C14-17 as a gate only; no `enums.md` regeneration, drift recorded as residue | Block 1 |
| `[D5]` | `indexes.md` itemizes the seven ingestion indexes; both censuses 46 → 47; no other restructuring | Block 2 |
| `[D6]` | Head literals: `PINNED_MIGRATION_HEAD`, `deployment.md` head literal, `test_batch_migration.py` `"head"` → `_SUBJECT_REVISION` | Block 2 |
| `[D7]` | MIG-003 runbooks: `deployment.md` rollback section + `run-guide.md` | Block 3 |
| `[D8]` | Raw `EXPLAIN (ANALYZE, BUFFERS)` evidence for both candidate queries on sparse and backlog-heavy disposable data into `.ai/tmp/14-index-measurements.md`; hand to plan 11; no cost verdict | Block 2 |
| `[D9]` | Authorise the one-line `alembic/env.py` transaction-ownership fix: `pg_try_advisory_lock` autobegins a transaction, so Alembic's `begin_transaction()` is a no-op and a Python-level refusal otherwise commits partial reverses. Commit the lock transaction before `run_sync`; the session-scoped lock survives the commit. Separate commit from the MIG-003 refusal. | Block 3 (separate commit) |

### 2.3 Assumptions (falsifiable; re-check at execution)

- `[A1]` At execution time the chain is still single-headed at `000000000006` and `000000000007` is free.
  Falsified by plan 04 landing first (see §8); the renumber procedure is specified there.
- `[A2]` The isolated test stack can hold a 250 000-row `ingestion_batches` seed. Minimum acceptable
  backlog size is 100 000 rows; the measurement artefact must record the achieved count.
- `[A3]` Plan 10's `alembic/env.py` logging change has not landed in this worktree. If it has, re-run
  `tests/test_migration_lock.py` before rehearsing; this plan edits `env.py` only for the `[D9]`
  transaction-ownership fix.
- `[A4]` Plans 01/03 have not yet changed `ingestion_batch_repo.py`/the reconciler in this worktree, so the
  parity and measurement baselines describe the current pagination contract (pre-audit R-11).
- `[A5]` No consumer imports `mkobi.db.init_db`/`drop_db` outside the four hits recorded in the validated
  report (`[B]` recursive search of `src/`, `tests/`, `docs/`, `docker/`, `alembic/`, `.github/`,
  `Makefile.ps1`; `scripts/` does not exist).

---

## 3. Execution DAG, ordering and serialization

```
B1 docs (004 reserved, MIG-002/004/005/007)
        |
        v
B2 index 007 + head move + rehearsals + measurements
        |
        v
B3 scatter refusal (001) + rollback floor
        |
        v
B4 remove metadata bootstrap helpers
```

**Hard rules.**

1. **One implementor per block. Never two implementors in parallel**, even where the file sets are disjoint
   (B4 is file-disjoint from B1–B3 but still runs last by decision).
2. **B1 must land before B2** so the reserved `000000000004` record exists in-tree before a new revision id
   is minted (`[S]` fix order; `[D4]`).
3. **`docs/09-database/migration-index-policy.md` is written by B1, B2 and B3 in that order.** It is the only
   file shared by three blocks. Each block's commit must pass
   `tests/test_migration_index_policy.py` on its own.
4. **`docs/10-deployment/deployment.md` is written by B2 and B3 in that order.** B2's edit is the head
   literal; B3's edit is the rollback floor. They must not be merged into one commit.
5. Each block is one conventional commit; no block stages files another block owns.

**File-disjointness map.**

| Block | Files (all paths under the worktree root) |
| --- | --- |
| B1 | `alembic/versions/000000000000_initial_schema.py` (docstring only), `docs/00-overview/data-flow.md`, `docs/03-processing/processing-api.md`, `docs/09-database/schema-processing.md`, `docs/09-database/enums.md`, `docs/09-database/migration-index-policy.md`, `src/mkobi/db/models/dashboard_filter_values.py` (docstring only) |
| B2 | `src/mkobi/db/models/ingestion_batch.py`, `alembic/versions/000000000007_add_ingestion_batch_paging_index.py` (new), `tests/dashboard_packages/test_ingestion_paging_index_migration.py` (new), `tests/dashboard_packages/test_batch_migration.py`, `tests/dashboard_packages/theiss_installed_release_check.py`, `docs/09-database/indexes.md`, `docs/09-database/migration-index-policy.md`, `docs/10-deployment/deployment.md`, `.ai/tmp/14-index-measurements.md` (not committed) |
| B3 | `alembic/versions/000000000001_add_scatter_graph_type.py`, `tests/dashboard_packages/test_scatter_migration.py`, `docs/09-database/migration-index-policy.md`, `docs/10-deployment/deployment.md`, `docs/99-reference/run-guide.md` |
| B4 | `src/mkobi/db/session.py`, `src/mkobi/db/__init__.py` |

---

## 4. Block 1 — Documentation corrections (MIG-002, MIG-004, MIG-005, MIG-007, C14-17 gate)

**Goal.** Remove every stale, unexecutable schema reference the audit named; record the consolidation
derivation and the reserved revision number in-tree; record the C14-17 gate. No executable schema change.

**Owning agent.** `implementor` (docs-and-docstring pass). Review: `validator` for anchor/link preservation.

### 4.1 In-scope files and semantic units

| Unit (semantic anchor) | Change | Finding |
| --- | --- | --- |
| `alembic/versions/000000000000_initial_schema.py::<module docstring>` — sentence "It reproduces the HEAD schema object-by-object as captured in `.ai/tmp/schema-delta-report.md`: 6 enum types, 12 tables, every index … and its 4 triggers" | Replace with an in-tree derivation that is durable: (a) `000000000000` is the sole base and its own object set is unchanged (6 enum types, 12 tables, all baseline indexes, the `update_updated_at_column()` trigger function and its 4 triggers); (b) later revisions are additive and each states the object it contributes, so HEAD is this baseline plus its successors — rendered and counted by `alembic upgrade head --sql` (currently 14 application tables and 9 PostgreSQL enum types at HEAD, **not** 12 and 6); (c) do **not** restate an index total (it changes with every index revision). Keep the accurate paragraphs: the `processing_status` order `started, queued, uploaded, processing, completed, failed`, the deliberate absence of `users_email_length_check` and `idx_dashboard_filters_dashboard_id`, and the omission of the `d4e5f6a7b8c9` dims rewrite. The remaining `d4e5f6a7b8c9` mention stays as the historical *omission* record and must not read as a runnable command. | MIG-007 |
| Same docstring — new short paragraph | Record: revision id `000000000004` is deliberately unused, reserved for an unmerged candidate (renumbered in commit `9e4d5690`); it must not be minted. | MIG-007 |
| `docs/09-database/migration-index-policy.md` — new §2.3 "Revision numbering: the reserved `000000000004`" at the end of §2 | State the same reservation, why it exists (renumber commit), and the operative rule: the next revision takes the next free id resolved from `alembic heads`, never the reserved one. No new Makefile target, no fenced `def upgrade` block. | MIG-007 |
| `docs/09-database/migration-index-policy.md` — new closing §7 "Deferred: retiring the stored `range` type (`C14-17`)" | Record the gate only: the read-only inventory to run before any decision (`SELECT type, count(*) FROM filters GROUP BY type;` plus the `dashboard_filters` bindings for `range` filters and any config/option values through the supported store); the sign-off required (Product Owner + database owner) and the fact that a populated deployment may refuse removal; the eventual sequence (approved data disposition → PostgreSQL enum narrowing or retained label → remove `FilterType.RANGE` and the transitional read/UI paths with OpenAPI in the same change); the coordination points ([plan 16](../dashboard-chart-performance/16-chart-presentation-contract-remediation-plan.md) canonical filter binding, [plan 13](../dashboard-chart-performance/13-client-tier-remediation-plan.md) compatibility tests); and explicitly: nothing in this release executes it. | C14-17 |
| `docs/00-overview/data-flow.md::"Existing rows are normalised by a lossy migration"` | Rewrite without naming `d4e5f6a7b8c9` as a runnable revision: the lossy dims rewrite belonged to the pre-consolidation chain and is **omitted** from the consolidated baseline (a fresh database has no `aggregated_data` rows to backfill); a confirmed disposable pre-consolidation volume follows the reset procedure in SPEC row 3.48 (drop and recreate), which is the only supported disposition. Keep the lossiness statement (the original identities cannot be recovered) and keep both outbound anchors unchanged (see 4.2). | MIG-002 |
| `docs/03-processing/processing-api.md::"#### Dimension-identity migration and rollout [HIGH-RISK]"` | Keep the heading **byte-identical** (it is the fragment target). Replace the body: the injective identity rule is what a fresh head produces; the chain contains no historical DML for `aggregated_data`, so there is no migration to schedule; a pre-consolidation volume is unsupported and is reset per SPEC row 3.48; the previously published maintenance-window/roll-back-by-revision instructions are withdrawn because the revision they name is not in the chain. Retain the `APPEND` duplicate-risk explanation as behaviour, not as a rollout step. | MIG-002 |
| `docs/09-database/schema-processing.md::"**Migration:** The Alembic revision `d4e5f6a7b8c9` …"` | Replace with the same fresh-head statement: the baseline creates the table and all six indexes; no revision rewrites stored rows; the historical rewrite is why pre-consolidation volumes are unsupported and reset. Keep the lossiness explanation and the pointer to the processing API page. | MIG-002 |
| `src/mkobi/db/models/dashboard_filter_values.py::<module docstring>` — sentence "both are created by revision ``000000000002``, which is the authority for this table's index inventory" | Cite revision `000000000000` (the baseline creates `uq_dashboard_filter_values` and `idx_dashboard_filter_values_lookup`; `000000000002` contains no `dashboard_filter_values` object). No code change. | MIG-004 |
| `docs/09-database/enums.md` — site 1, Reference Table row `GraphType` | Values become `bar`, `line`, `pie`, `table`, `scatter`. | MIG-005 |
| `docs/09-database/enums.md` — site 2, Reference Table row `ProcessingStatus` | Values become `started`, `uploaded`, `queued`, `processing`, `completed`, `failed` (source order, matching the code block below and the table's own class-mirror convention). | MIG-005 |
| `docs/09-database/enums.md` — site 3, `### 3. GraphType` code block | Add `SCATTER = "scatter"` mirroring `src/mkobi/models/enums.py::GraphType`. | MIG-005 |
| `docs/09-database/enums.md` — site 4, `GraphType` value/Plotly table | Add `scatter` → `plotly.graph_objects.Scatter` (mode=markers). | MIG-005 |
| `docs/09-database/enums.md` — site 5, `### 7. ProcessingStatus` code block | Add `QUEUED = "queued"` in the **source** order (`STARTED`, `UPLOADED`, `QUEUED`, `PROCESSING`, `COMPLETED`, `FAILED`). | MIG-005 |
| `docs/09-database/enums.md` — site 6, `ProcessingStatus` value table | Add the `queued` row (admitted, awaiting processing). | MIG-005 |
| `docs/09-database/enums.md` — site 7, PostgreSQL ENUM Types row `graph_type` | Values become `bar`, `line`, `pie`, `table`, `scatter`; state that `scatter` is added by revision `000000000001` (a live chain id). | MIG-005 |
| `docs/09-database/enums.md` — site 8, PostgreSQL ENUM Types row `processing_status` | Values become `started`, `queued`, `uploaded`, `processing`, `completed`, `failed` (the baseline's declaration order). | MIG-005 |
| `docs/09-database/enums.md` — the `success` note beneath `### 7` | Remove the `4479eb53fd4e` citation and the sentence about that revision's reverse; state that `success` does not exist, that it was a legacy alias of `completed`, and that the baseline declares the current six-value set. Keep the note's substance ("the code writes `completed`, never `success`"). | MIG-005 |
| `docs/09-database/enums.md::"The `range` member and the `filter_type` label are retired but still present"` block | **Do not edit.** The C14-17 retirement note must survive byte-identical (pre-audit §8; `[D4]`). | constraint |

**Do not touch in this pass:** the `## Overview` "Total StrEnum classes: 24" line and the
"The following 6 StrEnum classes have corresponding PostgreSQL ENUM types" line in `enums.md`. Both are
known false at HEAD and are deliberately left as recorded residue (§10, item 2). Also leave
`docs/09-database/migration-index-policy.md` §3's `4479eb53fd4e` mention and the legacy ids on
`docs/09-database/schema-processing.md` (`c3d4e5f6b8`, `4479eb53fd4e`, `82739c97fde1`, `e5f6a7b8c9d0`).

### 4.2 Link and anchor preservation

Inbound fragments that must keep resolving after the edits:

- `docs/09-database/schema-processing.md#dimension-identity` — used from `docs/00-overview/data-flow.md`
  and twice inside `schema-processing.md`. Keep the `### Dimension identity` heading.
- `docs/03-processing/processing-api.md#dimension-identity-migration-and-rollout-high-risk` — used from
  `docs/00-overview/data-flow.md` and from within `processing-api.md`. Keeping the heading is mandatory
  (simpler and safer than editing four inbound links).

### 4.3 Required tests / verification (B1)

- `tests/test_migration_index_policy.py` — the whole module (the policy gained §2.3 and §7; the
  "not expressible" verdict and the forbidden-target/shape rules must still hold).
- `tests/test_app_role_grants_artefact.py::test_deployment_doc_records_the_restore_contract` is unaffected
  by B1 but is the guard that constrains B2/B3's `deployment.md` edits; run it in B2/B3.
- No new test. Statement-level documentation fixes are verified by the greps below, not by pinning prose.

### 4.4 Acceptance evidence (B1)

1. `git diff --name-only` returns exactly the seven B1 files in §3 (no chain, test, or compose file).
2. `uv run alembic heads` still prints `000000000006 (head)` (no revision minted in this block).
3. `rg -n "d4e5f6a7b8c9" docs` returns zero hits. `rg -n "d4e5f6a7b8c9" alembic` returns only the
   baseline docstring's *omission* record, which must not read as a runnable command.
4. `rg -n "4479eb53fd4e" docs/09-database/enums.md` returns zero hits; the remaining occurrences in the
   tree are the two recorded residue locations (§10).
5. `rg -n "scatter" docs/09-database/enums.md` returns exactly the four `GraphType` sites and
   `rg -n "queued" docs/09-database/enums.md` exactly the four `ProcessingStatus` sites; neither appears
   anywhere else on the page.
6. `rg -n "000000000004" alembic docs` returns the baseline docstring and policy §2.3 (and nothing else).
7. `rg -n "schema-delta-report" alembic docs` returns zero hits.
8. `rg -n "C14-17" docs/09-database/migration-index-policy.md` returns the new §7 gate.
9. Link check by hand: the four fragments in §4.2 still resolve in a Markdown preview.
10. `uv run ruff check src/mkobi/db/models/dashboard_filter_values.py` (docstring-only edit must not
    disturb the file).

### 4.5 Risks / rollback (B1)

- Risk: an over-broad rewrite of `processing-api.md` breaks the `-high-risk` fragment. Mitigation: heading
  frozen; only the body changes.
- Risk: the `enums.md` edit collides with the C14-17 note because both discuss `range`. Mitigation: the
  note is out of scope and byte-identical; the `queued`/`scatter` edit is confined to the eight named
  sites.
- Rollback: `git revert <commit>` (documentation-only; no schema state).

### 4.6 Commit

```
docs(db): record the chain derivation and correct stale schema references
```

---

## 5. Block 2 — MIG-001: paging index, head move, rehearsals and measurements

**Goal.** Give the two reconciliation keyset pages an access path on `(updated_at, id)` without changing a
single query, land it as revision `000000000007` in the chain's own 003 shape, move the head literals and
the head-coupled test, itemize the ingestion index group, and capture raw planner evidence for plan 11.

**Owning agent.** `implementor` for the revision/model/test/doc edits; the same implementor produces the
measurement artefact (no second implementor). Review: `validator` (chain/head/doc parity) and the
`test-engineer` for the parity test design.

### 5.1 Pre-authoring gate (do this first, in this order)

1. Read the local tree. Run `uv run alembic heads` **immediately before creating the revision file**.
   Expected: `000000000006 (head)`.
2. If the head is not `000000000006`, stop and apply §8 (plan-04 collision) before writing anything.
3. Confirm `alembic/versions/000000000007_*` does not exist and `000000000004` is still absent.
4. Do **not** run `.\Makefile.ps1 migration-new` / `alembic revision --autogenerate` (pre-audit R-12): the
   chain's index revisions are hand-written.

### 5.2 In-scope files and semantic units

| Unit | Change |
| --- | --- |
| `src/mkobi/db/models/ingestion_batch.py::IngestionBatch.__table_args__` | Add `Index("ix_ingestion_paging", "updated_at", "id")` as the fourth ingestion index, after `Index("ix_ingestion_cleanup", …)`. Plain composite B-tree, no partial predicate, no expression. |
| `alembic/versions/000000000007_add_ingestion_batch_paging_index.py` (new) | Hand-written revision mirroring `000000000003_add_aggregate_audience_index.py` exactly: module docstring (what the index serves, the in-transaction policy, the populated/INVALID refusal, the out-of-band step); `revision: str = "000000000007"` and `down_revision: str | None = "000000000006"` at column 0; constants `INDEX_NAME = "ix_ingestion_paging"`, `TABLE_NAME = "ingestion_batches"`, `OUT_OF_BAND_STEP` naming the `CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_ingestion_paging ON ingestion_batches (updated_at, id)` statement plus the `DROP INDEX CONCURRENTLY IF EXISTS` retry and the policy path; `class PagingIndexRequiresOutOfBandBuild(RuntimeError)`; `upgrade()` with (a) `context.is_offline_mode()` → emit `_create_statement()` and return, (b) `_index_state(bind)` present-and-`not indisvalid` → raise naming INVALID, (c) absent-and-`_table_is_populated(bind)` → raise naming the write-lock cost, (d) otherwise `op.execute(_create_statement())`; `downgrade()` = `op.execute(f"DROP INDEX IF EXISTS {INDEX_NAME}")`; helpers `_create_statement()`, `_index_state()`, `_table_is_populated()` copied in shape from 003. No `CONCURRENTLY` in executable DDL. |
| `tests/dashboard_packages/test_ingestion_paging_index_migration.py` (new) | The 007 test module (see 5.3). |
| `tests/dashboard_packages/test_batch_migration.py` | Replace the seven `"head"` upgrade targets (`command.upgrade(..., "head")` in the cross-revision test and the six `_upgrade(scratch.migration, "head")` calls) with `_SUBJECT_REVISION`. Keep `_PREVIOUS_HEAD = "000000000005"`, keep `_SUBJECT_REVISION = "000000000006"` (it also builds `_VERSION_FILE`), keep all five `_version(...) == _SUBJECT_REVISION` assertions. |
| `tests/dashboard_packages/theiss_installed_release_check.py::PINNED_MIGRATION_HEAD` | Set to the **integrated** head (`000000000007` when this block is the last revision). Update the neighbouring explanatory comment only if it now states a wrong number. |
| `docs/09-database/indexes.md` | (a) Overview sentence "revisions `000000000002` and `000000000003` add the remainder" → include `000000000007`; (b) "**Total indexes:** 46" → 47, naming the new paging index; (c) "Additional Indexes" table gains the full ingestion group: `ix_ingestion_recovery`, `ix_ingestion_dashboard`, `ix_ingestion_cleanup`, `ix_ingestion_paging` (B-tree, `updated_at`, `id`, "Ordered recovery/cleanup keyset sweep"), `uq_ingestion_member_order`, `uq_ingestion_member_original`, `ingestion_batches_job_id_key`; (d) the census table row "Indexes (all, incl. primary keys) | 46" → 47; (e) extend the census explanation paragraph to say `ingestion_batches` now carries four B-trees plus its primary key and unique `job_id` key. Do not restructure the rest of the page. |
| `docs/09-database/migration-index-policy.md` — §4.1 census sentence "… 46 indexes" | → 47 (second touch of this file). |
| `docs/09-database/migration-index-policy.md` — new §8 "The ingestion paging index (`000000000007`)" | The operator path 003 already has: the exact out-of-band `CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_ingestion_paging ON ingestion_batches (updated_at, id);`, the `indisvalid`/`indisready` probe, the invalid-index drop-and-rebuild retry, and the statement that the revision is a state no-op when the valid index exists and refuses a populated table without it. Must not introduce a fenced `def upgrade` block and must not name a destructive Makefile target. |
| `docs/10-deployment/deployment.md::"from an empty cluster to `000000000006`"` | → the integrated head (`000000000007`). First touch of this file. |
| `.ai/tmp/14-index-measurements.md` | Raw measurement artefact (not committed; `.ai/tmp/*` is ignored). |

**Explicitly unchanged:** `src/mkobi/db/repositories/ingestion_batch_repo.py` (`recovery_candidates`,
`cleanup_candidates`), `src/mkobi/services/ingestion_batch_reconciliation.py` (`tick`),
`src/mkobi/workers/data_worker.py`, `alembic/env.py`, `alembic/versions/000000000002…`,
`…003…`, `…005…`, `…006…`.

### 5.3 Required tests (B2)

The new module imports the revision by path (same `_migration_module()` pattern as
`test_audience_index_migration.py`), uses `pytestmark = pytest.mark.usefixtures("setup_test_database")`,
and provisions disposable databases through `DatabaseStarter(...recreate_test_db=True)` with uniquely named
`bidb_test_pagingidx<hex>` databases on the shared compose cluster (never testcontainers, never the shared
`bidb_test`, never `bidb`).

| # | Test | Asserts (behaviour, not implementation trivia) |
| --- | --- | --- |
| T2-1 | Chain contract | `revision == "000000000007"`, `down_revision == "000000000006"`; `_create_statement()` normalises to exactly `CREATE INDEX IF NOT EXISTS ix_ingestion_paging ON ingestion_batches (updated_at, id)`; no executable `CONCURRENTLY`. |
| T2-2 | Model/chain parity | `IngestionBatch.__table__` declares `ix_ingestion_paging` over columns `("updated_at", "id")`; the model's declaration and the revision's statement describe the same index (the `migration-check` precondition). |
| T2-3 | Forward on empty table | Starting at `000000000006` with zero batch rows, upgrade to `000000000007` creates a valid+ready index, `alembic_version` is `000000000007`; the populated guard does **not** fire. |
| T2-4 | Downgrade / re-upgrade | Downgrade to `000000000006` drops exactly `ix_ingestion_paging` and leaves the three pre-existing ingestion indexes and both unique constraints intact; `alembic_version` is `000000000006`; re-upgrading restores a valid index. |
| T2-5 | Populated refusal | With one inserted batch row at `000000000006` (the 13-column insert shape already used in `test_batch_migration.py`), upgrade to `000000000007` raises a `RuntimeError` whose class **name** equals the revision module's `PagingIndexRequiresOutOfBandBuild`; the message contains the index name, `CREATE INDEX CONCURRENTLY`, and `docs/09-database/migration-index-policy.md`; the index is absent and `alembic_version` is still `000000000006`. |
| T2-6 | INVALID leftover refusal | Seed ≥2 batch rows, create an INVALID leftover with the same name via a failing `CREATE UNIQUE INDEX CONCURRENTLY ix_ingestion_paging ON ingestion_batches (status)` (autocommit); upgrade refuses (typed, message contains `INVALID`) and never accepts it; version unchanged. |
| T2-7 | Pagination parity | Two scratch databases seeded with **identical, deterministic** rows (fixed UUIDs; `updated_at` with 50 rows sharing each timestamp; mixed statuses so `recovery_candidates` sees non-terminal rows and `cleanup_candidates` sees terminal-with-unfinished-cleanup rows, plus terminal-completed rows excluded by both): one at `000000000006`, one at `000000000007`. `IngestionBatchRepository().recovery_candidates` and `.cleanup_candidates` produce **identical ordered `(updated_at, id)` sequences for every page** in both cursor-less and cursored runs (`after` = the previous page's last pair, including a cursor taken from the middle of a timestamp tie), for `limit` values 1, 3 and 100; page sizes never exceed the cap and concatenating pages never duplicates or skips a row. This is the regression that proves an access-path-only change. |
| T2-8 | Head pin | `test_theiss_installed_release_check.py::test_pinned_migration_head_is_the_tracked_head_revision` passes (pin equals the single tracked head). |
| T2-9 | 006 subject preserved | `test_batch_migration.py` still asserts the 006 contract (five `_version == _SUBJECT_REVISION` checks, the 64/65-member and policy cases) while no longer depending on the chain head. |

### 5.4 Measurements (D8) — procedure and artefact

Artefact: `.ai/tmp/14-index-measurements.md` (raw output, headings, no interpretation).

1. **Datasets**: four disposable databases — sparse at `000000000006`, sparse at `000000000007`,
   backlog-heavy at `000000000006`, backlog-heavy at `000000000007`. Each carries the **same** seed for the
   same size, so the only difference between the two databases of a scenario is the index.
   - *sparse*: 2 000 batches — 200 non-terminal, 300 terminal with `cleanup_status` in
     `pending`/`failed`, 1 500 terminal with `cleanup_status = completed`.
   - *backlog-heavy*: 250 000 batches — 25 000 non-terminal, 40 000 terminal-unfinished-cleanup,
     185 000 terminal-completed. Minimum acceptable backlog size 100 000; record the achieved count.
   - Deterministic UUIDs and `updated_at = timestamptz '2026-01-01 00:00:00+00' + ((i / 50) || ' seconds')::interval`
     so ties are explicit (50 rows per timestamp).
   - Satisfy every live CHECK: `admission_deadline <= expires_at`, `created_at < expires_at`,
     `generation >= 1`, `attempts >= 0`, both token/deadline pairs NULL, unique `job_id`.
   - `ANALYZE ingestion_batches` on both databases before any `EXPLAIN`.
2. **Statements** (recovery uses `status NOT IN ('completed','failed','cancelled','expired')`; cleanup
   uses `status IN (…) AND cleanup_status <> 'completed'`; both order by `updated_at, id`):
   - Q1 recovery, no cursor; Q2 recovery, cursor (`updated_at > :t OR (updated_at = :t AND id > :i)`).
   - Q3 cleanup, no cursor; Q4 cleanup, cursor.
   - Run each on the `000000000006` database (baseline) and the `000000000007` database (with the index),
     for both dataset sizes, with `LIMIT 100`.
   - Choose the cursor pair from the **middle** of a 50-row timestamp tie.
3. **Capture** verbatim `EXPLAIN (ANALYZE, BUFFERS)` output per (statement × dataset × revision), plus the
   chosen cursor pair and its row's `updated_at`/`id`.
4. **Build cost facts** (raw, no verdict): wall time of the plain `CREATE INDEX` on the populated backlog
   database (measure on a throwaway copy, because the revision refuses that path) and of the out-of-band
   `CREATE INDEX CONCURRENTLY` on the same data; `pg_indexes_size('ingestion_batches')` before and after.
5. **Explicitly not measured here:** write-throughput impact, bloat, and sweep wall-clock over a live
   worker. Those belong to [plan 11](../dashboard-chart-performance/11-performance-remediation-plan.md).
6. Label every number with the environment (isolated compose project, PostgreSQL image, dataset size) and
   the revision it was taken at. No sentence may claim an improvement is "proven".

### 5.5 Acceptance evidence (B2)

1. `.\Makefile.ps1 test-up` succeeds (isolated project, test DB healthy).
2. `docker compose -p <isolated> -f docker/docker-compose.test.yml run --rm test-migrate` applies the chain
   `000000000000 → 000000000007` on the test database, then `.\Makefile.ps1 migration-check` reports
   **"No new upgrade operations detected."** (on an isolated worktree, `test-migrate` must run first;
   `.\Makefile.ps1 check` passes `-PrepareWorktree`).
3. `uv run alembic heads` prints a single head equal to `PINNED_MIGRATION_HEAD` and to the
   `deployment.md` literal.
4. Clean-install rehearsal (per policy §2.2, `mkobi_migrehearse_*` scratch DB): `alembic upgrade head`
   from `base` → `alembic_version` equals the head; `SELECT indexname FROM pg_indexes WHERE tablename =
   'ingestion_batches'` lists `ix_ingestion_paging`; the scratch DB is dropped in `finally`.
5. Previous-head rehearsal: start at `000000000006` (empty table), upgrade to `000000000007`, verify the
   index and the stamp; `alembic downgrade 000000000006` removes only that index; re-upgrade restores it.
6. Populated-guard rehearsal: insert one batch row at `000000000006`, run `alembic upgrade
   000000000007`; expect the typed refusal, exit non-zero, unchanged `alembic_version`, absent index.
   State explicitly that the same upgrade on an **empty** table succeeds (T2-3).
7. Catalog: `SELECT indexname, indexdef FROM pg_indexes WHERE tablename = 'ingestion_batches'` shows
   `ix_ingestion_paging` as `CREATE INDEX ix_ingestion_paging ON public.ingestion_batches USING btree
   (updated_at, id)`, plus the previous five objects.
8. `.\Makefile.ps1 test-select tests/dashboard_packages/test_ingestion_paging_index_migration.py
   tests/dashboard_packages/test_batch_migration.py tests/dashboard_packages/test_scatter_migration.py
   tests/dashboard_packages/test_audience_index_migration.py tests/dashboard_packages/test_theiss_installed_release_check.py
   tests/test_migration_index_policy.py tests/test_migration_lock.py -q` is green.
9. `.\Makefile.ps1 test-up` + `migration-check` still clean after `test-down`/`test-up` (idempotent build).
10. `.ai/tmp/14-index-measurements.md` exists with the 16 `EXPLAIN` captures (4 statements × 2 datasets ×
    2 revisions), the build timings and sizes, and the achieved row counts.
11. `rg -n "ix_ingestion_paging" docs` shows the `indexes.md` row(s) and the policy §8 mentions only.

### 5.6 Risks / rollback (B2)

- **Populated stores refuse the upgrade** (intended, 003 precedent). Operator remedy is the policy's §8
  concurrent prebuild. Document it in the release handoff before deploying.
- **`test_batch_migration.py` interaction** (pre-audit P-1/R-1): the 006 subject test upgrades to `"head"`
  after inserting a 64-member batch, so with a 007 head the new populated guard would fail it *and* its
  version assertions. Both are removed by targeting `_SUBJECT_REVISION`; do not weaken any assertion.
- **Snapshot statistics**: the measurement must use `EXPLAIN (ANALYZE, BUFFERS)` (real execution), not
  `EXPLAIN` alone, and `ANALYZE` after seeding, or the plans are plan-time guesses.
- **`.ai/tmp` is git-ignored**: the raw artefact will not survive the merge. Copy the measurement table into
  plan 11's receipt when that lane consumes it (recorded in §10).
- **Renumber collision**: see §8; a stale pin fails `test_pinned_migration_head_is_the_tracked_head_revision`
  immediately, which is the intended alarm.
- Rollback: `git revert <commit>` removes the model index and the revision, restoring a 006 head; a database
  already at 007 must be downgraded to 006 first (`alembic downgrade 000000000006`, index-only, no data
  change). If the index was prebuilt out of band, drop it separately with
  `DROP INDEX CONCURRENTLY IF EXISTS ix_ingestion_paging`.

### 5.7 Commit

```
feat(db): add the ingestion batch paging index revision
```

---

## 6. Block 3 — MIG-003: refuse the scatter downgrade, document the floor

**Goal.** A downgrade that would cross `000000000001` while any `graphs.type = 'scatter'` row exists must
fail explicitly, before the stamp moves and before any reversing statement, leaving schema and data
identical. A downgrade with no scatter rows and offline rendering must keep working.

**Owning agent.** `implementor`. Review: `validator` (transaction/rollback proof) and `test-engineer`
(fingerprint test design).

### 6.1 In-scope files and semantic units

| Unit | Change |
| --- | --- |
| `alembic/versions/000000000001_add_scatter_graph_type.py::downgrade` | Replace the docstring-only body with the 006-shaped refusal, revision-local. Add `from alembic import context, op` and `from sqlalchemy import text`. Order: (1) `if context.is_offline_mode(): return` with a comment that offline generation cannot probe and therefore renders the stamp-only reverse (Alembic still emits its `UPDATE alembic_version`); (2) `op.execute("LOCK TABLE graphs IN ACCESS EXCLUSIVE MODE")`; (3) `_refuse_scatter_rows()` — `SELECT count(*) FROM graphs WHERE type = 'scatter'` — raising `IncompatibleDowngradeRefused` with a message that names `000000000001 → 000000000000`, the row count, the reason (PostgreSQL cannot remove an enum label in place, and the label is retained), and "No schema or data was changed."; (4) clean probe returns without issuing DDL. |
| Same file — module-local `class IncompatibleDowngradeRefused(RuntimeError)` | Match 006's convention: defined in the revision file, never shared/imported; tests match it by class **name** against a separately loaded module. |
| Same file — `upgrade()` | **Unchanged**, byte-identical. |
| `alembic/env.py::run_async_migrations` | Commit the advisory-lock acquisition transaction (`await connection.commit()`) immediately after the success log and before the `try:`/`run_sync`, with a comment explaining that `pg_try_advisory_lock` autobegins a transaction. This restores Alembic's transaction ownership so a Python-level refusal in 001 rolls back every earlier reverse instead of being committed by the `finally`. The lock SQL, retry helper, key, logging, unlock and `finally` structure are unchanged. Why: the refusal cannot meet "before moving the stamp" while `context.begin_transaction()` is a no-op. Separate commit `fix(migrations): let Alembic own the migration transaction`, with one source-contract test in `tests/test_migration_lock.py`. |
| `docs/09-database/migration-index-policy.md` — new §9 "The rollback floor while `scatter` graphs exist" | State: the floor is `000000000001`; why (the reverse of 001 can only move the stamp — the enum label is retained by PostgreSQL); what refuses (`IncompatibleDowngradeRefused` from 001 when any `graphs.type='scatter'` row exists, before any reversing statement); that `alembic downgrade base` therefore fails while such rows exist and succeeds when they do not; that the remedy is a deliberate data decision (delete or retype the scatter graphs) taken outside a migration; that offline `--sql` rendering stays available and renders the stamp-only reverse. Third touch of this file; no destructive Makefile target, no fenced `def upgrade` block. |
| `docs/10-deployment/deployment.md::"### Database Migration Rollback"` | Add a short paragraph before the command block: the chain's rollback floor is `000000000001` while any `graphs.type = 'scatter'` row exists; a downgrade across that revision exits non-zero with `IncompatibleDowngradeRefused` and changes nothing; `alembic downgrade -1` from the head remains valid (it does not cross 001). Keep the existing backup/staging cautions. Second touch of this file; keep the three strings `app-role-grants.sql`, "not part of a database dump", "failed grants" intact. |
| `docs/99-reference/run-guide.md::"### Database Migrations (Manual)"` — the `# Rollback migration` line | Add the floor note beside `uv run alembic downgrade -1`: the single-step rollback stays valid; a rollback past `000000000001` is refused while scatter graphs exist, with the reason. No command text change. |
| `tests/dashboard_packages/test_scatter_migration.py` | Add the three tests in 6.2 (same disposable-DB pattern as the existing test; extract the fixture helper). |

### 6.2 Required tests (B3)

| # | Test | Asserts |
| --- | --- | --- |
| T3-1 | Refusal fingerprint | Scratch DB at head with one dashboard + one `graphs` row of `type = 'scatter'` (and no batch rows, so the 006 probe cannot fire first). Capture a fingerprint = (`alembic_version`, every `graphs` row, `pg_enum` labels of `graph_type`, the relation list, and the `ingestion_batches` index list). Run `alembic downgrade base`. Expect a `RuntimeError` whose class **name** equals the 001 module's `IncompatibleDowngradeRefused`; the message names `graphs`, the scatter row, and "No schema or data was changed"; **the whole fingerprint is unchanged** — including `ingestion_batches` and `ix_ingestion_paging`, proving the single migration transaction rolled back every earlier reverse. |
| T3-2 | Clean probe | Fresh scratch DB at head with **no** scatter graph (bar graph only). `alembic downgrade base` succeeds; `alembic_version` is empty; `graphs`, `dashboards`, `ingestion_batches` are gone; `graph_type` is gone. Proves the refusal is a probe, not unconditional. (Target `base`, not revision `000000000000`: targeting `000000000000` stops at the baseline and leaves its schema in place, which would not prove a reset.) |
| T3-3 | Offline guard ordering | Source contract on the 001 module: `downgrade()` consults `context.is_offline_mode()` and returns **before** any `op.get_bind()`/`LOCK`/probe call. Guards the operational property that `alembic downgrade … --sql` must not crash in a new way (pre-audit §4: 006's reverse already fails in offline mode; 001 must not add another failure). |

### 6.3 Acceptance evidence (B3)

1. `.\Makefile.ps1 test-up` then
   `.\Makefile.ps1 test-select tests/dashboard_packages/test_scatter_migration.py
   tests/dashboard_packages/test_batch_migration.py tests/dashboard_packages/test_audience_index_migration.py
   tests/dashboard_packages/test_ingestion_paging_index_migration.py tests/test_migration_index_policy.py
   tests/test_migration_lock.py -q` is green.
2. CLI reference for T3-1 on a scratch `mkobi_migrehearse_*`/`bidb_test_*` database: `alembic current`
   before and after the refused downgrade shows the same revision; `\d graphs` and
   `SELECT enumlabel FROM pg_enum …` are unchanged; the process exits non-zero.
3. CLI reference for T3-2: `alembic downgrade base` on a no-scatter fixture succeeds and
   `SELECT version_num FROM alembic_version` returns no row.
4. `uv run alembic downgrade 000000000001:000000000000 --sql` still renders exactly the
   `UPDATE alembic_version …` statement and no DDL (the offline guard returns silently).
5. `uv run alembic heads` unchanged (001 is not a head; no renumber).
6. `.\Makefile.ps1 migration-check` still clean.
7. `rg -n "000000000001" docs/09-database/migration-index-policy.md docs/10-deployment/deployment.md docs/99-reference/run-guide.md`
   shows the floor statement in all three.
8. `tests/test_app_role_grants_artefact.py::test_deployment_doc_records_the_restore_contract` still passes
   (the three pinned strings survive).
9. `tests/test_migration_index_policy.py` still passes (no "not expressible" regression, no forbidden
   Makefile target, no fenced `def upgrade` + `CONCURRENTLY` block).

### 6.4 Risks / rollback (B3)

- Risk: the refusal fires when an operator legitimately wants to reset a deployment. That is the intended
  one-way property; the remedy (delete/retype scatter graphs) is a deliberate data decision documented in
  §9 and both runbooks.
- Risk: 006's own downgrade probe may refuse first when a fixture also carries policy/oversized rows. The
  test fixture deliberately creates **no** batch rows, so 001 is always the refusing revision.
- Risk: `LOCK TABLE graphs` inside the migration transaction blocks writers while the probe runs. Acceptable
  for a downgrade; the lock is what 006 does.
- **Discovered partial-commit defect (fixed in this block).** Before the `env.py` fix, `pg_try_advisory_lock`
  autobegan a transaction, Alembic saw an external transaction and `begin_transaction()` returned a no-op,
  so a Python-level refusal had its earlier reverses committed by the `finally`. This contradicted the
  source plan's "refuses before moving the stamp or changing data". The one-line fix (commit the lock
  transaction before `run_sync`; the session-scoped lock survives) restores Alembic ownership. T3-1 is the
  end-to-end proof: after `downgrade base` exits non-zero, the stamp, every `graphs` row, the enum labels,
  the relation list and the `ingestion_batches` index list are all unchanged.
- Rollback: `git revert <commit>` restores the stamp-only reverse; no data is touched by the revert.

### 6.5 Commit

```
fix(db): refuse the scatter downgrade while scatter graphs exist
```

---

## 7. Block 4 — MIG-006: remove the unused metadata bootstrap helpers

**Goal.** Delete the two ORM-metadata bootstrap entry points and their exports so the chain is the only way
to produce a schema from this package.

**Owning agent.** `implementor`. Review: `validator` (no caller, no export, lint clean).

### 7.1 In-scope files and semantic units

| Unit | Change |
| --- | --- |
| `src/mkobi/db/session.py::init_db` | Delete the function (`Base.metadata.create_all`). |
| `src/mkobi/db/session.py::drop_db` | Delete the function (`Base.metadata.drop_all`). |
| `src/mkobi/db/session.py` — module import `from mkobi.db.base import Base` | Delete (used only by the two removed functions; leaving it fails `ruff` `F401`, pre-audit R-7). Nothing else in the module references `Base`. |
| `src/mkobi/db/__init__.py` — import line and `__all__` | Remove `init_db` and `drop_db` from both. Keep `run_dev_seeders`, `get_async_engine`, `get_session`, `DatabaseStarter`, `DatabaseStarterConfig` in the same order. |

No keep-and-refuse branch (`[D3]`). No other symbol moves.

### 7.2 Required verification (B4)

No new test: the validated record shows zero call sites and no shipped test imports either symbol
(`[B]`, re-checked at `39d477a6`). The meaningful evidence is behavioural — application/local/test startup
still reaches the chain:

| # | Check | Expectation |
| --- | --- | --- |
| T4-1 | Recursive search for `init_db|drop_db` across `src/`, `tests/`, `docs/`, `docker/`, `alembic/`, `.github/`, `Makefile.ps1` | zero hits |
| T4-2 | `uv run ruff check src/mkobi/db` | clean (no `F401`) |
| T4-3 | `uv run python -c "import mkobi.db, json; print(sorted(mkobi.db.__all__))"` | imports cleanly; list has no `init_db`/`drop_db` |
| T4-4 | `.\Makefile.ps1 test-select tests/test_starter.py tests/test_starter_recreate_lock.py tests/dashboard_packages/test_batch_migration.py -q` | green (startup/migration path unaffected) |
| T4-5 | `.\Makefile.ps1 migration-check` | "No new upgrade operations detected." (no schema impact) |

### 7.3 Risks / rollback (B4)

- Risk: an out-of-tree caller (a notebook, a local script) imported `mkobi.db.init_db`. It was never
  documented, no environment uses it, and it produces a schema the chain cannot apply onto (VAL-14-001).
  Removing it is the decision (`[D3]`); a caller that breaks is a caller relying on an undocumented
  bootstrap that already fails at revision `000000000002`.
- Rollback: `git revert <commit>` restores both helpers and the export.

### 7.4 Commit

```
refactor(db): remove the unused metadata bootstrap helpers
```

---

## 8. Integration: plan-04 revision collision and the head literal

Plan 04's step 4 sends its `users.email`/`registration_requests.email` revision into this lane's migration
work, so **both lanes race for `000000000007`** (pre-audit R-2). Rules:

1. **Resolve from the actual chain, never a guessed literal.** `uv run alembic heads` immediately before
   authoring the revision (§5.1). The id in this plan (`000000000007`) is what the chain allows *today*.
2. **If plan 04's revision landed first**, renumber this work before review: file
   `000000000008_add_ingestion_batch_paging_index.py`, `revision: str = "000000000008"`,
   `down_revision` = plan 04's revision id, and set `PINNED_MIGRATION_HEAD` and
   `docs/10-deployment/deployment.md` to the resulting single head. The index name and every test fixture
   name (`bidb_test_pagingidx<hex>`) are unaffected; the chain-contract test (T2-1) asserts the resolved
   ids, so update those expected values in the same edit.
3. **If this lane lands first**, plan 04 must renumber; leave a one-line note in the release handoff that
   the 14 lane's head is now the parent.
4. **Integration gate (mandatory, whoever merges second):**
   - `uv run alembic heads` returns exactly one head, and it equals `PINNED_MIGRATION_HEAD`.
   - `test_pinned_migration_head_is_the_tracked_head_revision` passes.
   - `docs/10-deployment/deployment.md` head literal equals the same value.
   - `.\Makefile.ps1 migration-check` clean on the merged chain.
   - Clean-install (`base → head`) and previous-head rehearsals are re-run on the **merged** chain, not on
     either lane's pre-merge chain.
5. `000000000004` stays unused in every outcome. If a renumber ever lands on 004, stop: that is a
   reservation violation, not a merge choice.

---

## 9. Test matrix (consolidated)

| # | Surface | Type | Where | Asserts | Block |
| --- | --- | --- | --- | --- | --- |
| 1 | Revision `000000000007` contract | component/source | new `test_ingestion_paging_index_migration.py` | ids, exact DDL text, no executable `CONCURRENTLY` | B2 |
| 2 | Model/chain index parity | component | same module | `ix_ingestion_paging (updated_at, id)` declared; matches the revision | B2 |
| 3 | Forward on empty table | integration (PostgreSQL) | same module | valid+ready index; stamp 007; guard silent | B2 |
| 4 | 007 downgrade / re-upgrade | integration | same module | only the new index dropped; neighbours intact; stamp back and forward | B2 |
| 5 | Populated refusal | integration | same module | typed refusal by class name; message names the concurrent statement + policy path; no index; stamp unchanged | B2 |
| 6 | INVALID leftover | integration | same module | refused, never accepted | B2 |
| 7 | Pagination parity | behaviour/component | same module | identical ordered sequences across 006/007 for both queries, cursor-less and cursored, ties across page boundaries, caps honoured, mixed eligibility | B2 |
| 8 | Head pin | contract | `test_theiss_installed_release_check.py` | pin == single tracked head | B2 |
| 9 | 006 subject regression | integration | `test_batch_migration.py` | five revision assertions still hold at 006; no dependence on the head | B2 |
| 10 | Documented rehearsal | procedure | policy §2.2 on scratch DB | head applied; index present; scratch dropped | B2 |
| 11 | Scatter refusal fingerprint | integration | `test_scatter_migration.py` | typed refusal; version, rows, enums, relations, ingestion indexes all unchanged | B3 |
| 12 | Scatter clean probe | integration | `test_scatter_migration.py` | downgrade to base succeeds with no scatter rows | B3 |
| 13 | Offline guard ordering | source contract | `test_scatter_migration.py` | `is_offline_mode()` returns before any bind/lock/probe | B3 |
| 14 | Existing downgrade paths | regression | `test_audience_index_migration.py`, `test_batch_migration.py` | 003 still stops at 002; 006 cases unchanged | B3 |
| 15 | Helper removal | smoke/static | shell + `ruff` | no call sites; import clean; `__all__` updated | B4 |
| 16 | Startup path | regression | `test_starter.py`, `test_starter_recreate_lock.py` | startup/migrate unchanged | B4 |
| 17 | Policy source contract | source contract | `test_migration_index_policy.py` | "not expressible" retained; no forbidden target; no fenced concurrent `upgrade()` | B1, B2, B3 |
| 18 | `env.py` transaction fix present | source contract | `test_migration_lock.py` | `env.py` transaction-ownership fix present; lock SQL, logging, unlock and `finally` unchanged; the acquire→commit→run_sync ordering contract holds | B1–B4 |
| 19 | Deployment doc contract | source contract | `test_app_role_grants_artefact.py` | three restore-contract strings survive the `deployment.md` edits | B2, B3 |
| 20 | Drift | integration | `.\Makefile.ps1 migration-check` | "No new upgrade operations detected." | B2, B3, B4 |

---

## 10. Bounded residual uncertainty

1. **Plan-04 collision** (§8). The revision id and both head literals are resolved at integration; this
   plan cannot pre-state them. Mitigation is the gate, not a guess. The scatter refusal test no longer
   hardcodes `000000000007`: it asserts a single-row stamp against a `head`-migrated fixture, so the
   plan-04 renumber touches only the revision ids, `PINNED_MIGRATION_HEAD` and the `deployment.md` literal.
2. **`docs/09-database/enums.md` remains incomplete by decision.** The page documents 6 of the 9 live
   PostgreSQL enum types, has no ingestion section, and claims "Total StrEnum classes: 24" against 49
   declared in `src/mkobi/models/enums.py`. `[D4]` scopes this release to the eight `scatter`/`queued`
   sites plus the `4479eb53fd4e` citation. The two counts stay false until a later regeneration pass from
   code + rendered `CREATE TYPE`.
3. **Other dangling revision citations remain.** `docs/09-database/schema-processing.md` still names
   `c3d4e5f6b8`, `4479eb53fd4e`, `82739c97fde1`, `e5f6a7b8c9d0`; `docs/09-database/migration-index-policy.md`
   §3 still names `4479eb53fd4e`. No finding names them and `[D4]` does not authorise a second documentation
   pass, so they are recorded, not fixed. A reviewer may prefer to fold them into Block 1; doing so exceeds
   the binding scope.
4. **`indexes.md` itemises only the ingestion group.** The page's "lists all indexes" claim was already
   approximate (six ingestion indexes were missing before this plan). `[D5]` fixes the ingestion group and
   both censuses only.
5. **Offline reverse of `000000000006` is already broken** (`AttributeError: 'NoneType' object has no
   attribute 'one'` when the 006 probe runs offline). Block 3 only guarantees that `000000000001` adds no
   new failure; `alembic downgrade base --sql` remains unusable from 006 downward. Fixing 006's offline
   branch is not authorised (006's body stays byte-identical).
6. **Planner outcome is not guaranteed.** The measurements are raw. A bounded sort over an eligibility index
   may remain optimal for selective cases; the acceptance claim is "the ordered path is reachable and
   chosen for a bounded slice of a large eligible set", and the cost verdict belongs to plan 11.
7. **Measurement provenance.** `.ai/tmp/*` is git-ignored, so the raw artefact is not versioned. Plan 11 must
   copy the table into its own receipt if the numbers are to survive the merge. Numbers are
   environment-specific (compose cluster, image, dataset size) and are labelled as such.
8. **Write cost is unmeasured here.** The source plan asks for it; `[D8]` scopes this release to query plans
   plus raw build time/size. Write-throughput impact on a live reconciler is handed to plan 11 and plan 03's
   lease work.
9. **C14-17 is a gate only.** No inventory has been run, no disposition is approved, and no enum member or
   stored label changes. If the inventory later shows live `range` rows, the removal path needs a separate,
   approved rollout.
10. **The advisory doc-parity test is not authorised.** The validated report suggests
    `test_every_revision_id_cited_in_docs_resolves_in_the_chain`. `[D4]` does not include it, so it is not
    written here; it remains the cheapest follow-up guard for items 2–3.
11. **`enums.md`'s `D-14-B` decision reference** for `idx_aggregated_data_dims_gin` is unrelated and
    untouched; it is a recorded decision, not a defect.
12. **`000000000004` stays an intentional gap** in every outcome; its reservation is now in-tree, which is
    the whole point of MIG-007.
13. **`docs/SPEC.md` gains no completed-remediation version row** — a follow-up documentation decision, not
    a defect. The source plan does not require one, the lane treats rows 3.44/3.48 as do-not-touch, and
    both are correct as written; if the repository's convention still requires such a row, it is owed at
    program close, outside this lane.
14. **The build-cost timings are not self-explanatory.** `.ai/tmp/14-index-measurements.md` records
    identical `pg_indexes_size` readings for the plain and concurrent builds and a lower concurrent wall
    time, with no recorded index drop between the two builds. The artefact is raw and plan 11 owns the cost
    verdict, but plan 11 must re-measure (dropping the plain-built index first) before relying on those
    timings.

---

## 11. Task alignment (execution records)

Inline YAML using the repository task template fields
([`.ai/tasks/done/003-verify-scoped-http-fixture.md`](../../../tasks/done/003-verify-scoped-http-fixture.md)),
plus `commit` and `acceptance_gate` as plan extensions.

```yaml
tasks:
  - id: "14a-1"
    title: "Correct migration documentation and record the reserved revision"
    type: implementation
    executor: implementor
    status: done
    priority: high
    depends_on: []
    blocked_by: []
    source_reference: "../14-schema-migrations-remediation-plan.md"
    source_section: "Implementation sequence / MIG-002, MIG-004, MIG-005, MIG-007, C14-17"
    commit: "docs(db): record the chain derivation and correct stale schema references"
    acceptance_gate: "Seven-file diff; no revision minted; d4e5f6a7b8c9 absent from the three guides; 4479eb53fd4e absent from enums.md; scatter/queued present at all eight sites; 000000000004 recorded in the baseline docstring and policy section 2.3; C14-17 gate recorded; policy source contract green."

  - id: "14a-2"
    title: "Add the ingestion paging index revision and move the head"
    type: implementation
    executor: implementor
    status: done
    priority: high
    depends_on: ["14a-1"]
    blocked_by: ["14a-1"]
    source_reference: "../14-schema-migrations-remediation-plan.md"
    source_section: "Implementation sequence step 1 / MIG-001"
    commit: "feat(db): add the ingestion batch paging index revision"
    acceptance_gate: "alembic heads resolved before authoring; single head; migration-check clean; clean-install and previous-head rehearsals pass; 007 downgrade/re-upgrade pass; populated guard fires on populated and not on empty; index catalog row is btree(updated_at, id); pagination parity green; PINNED_MIGRATION_HEAD and the deployment literal equal the head; both censuses 47; raw EXPLAIN artefact written."

  - id: "14a-3"
    title: "Refuse the scatter downgrade and document the rollback floor"
    type: implementation
    executor: implementor
    status: done
    priority: normal
    depends_on: ["14a-2"]
    blocked_by: ["14a-2"]
    source_reference: "../14-schema-migrations-remediation-plan.md"
    source_section: "Implementation sequence step 2 / MIG-003"
    commit: "fix(db): refuse the scatter downgrade while scatter graphs exist"
    acceptance_gate: "Typed refusal by class name with scatter rows; version, rows, enum labels, relations and ingestion indexes unchanged; downgrade to base succeeds without scatter rows; offline reverse renders the stamp-only statement; floor documented in policy, deployment rollback section and run guide; existing downgrade suites green."

  - id: "14a-4"
    title: "Remove the unused metadata bootstrap helpers"
    type: implementation
    executor: implementor
    status: done
    priority: normal
    depends_on: ["14a-3"]
    blocked_by: ["14a-3"]
    source_reference: "../14-schema-migrations-remediation-plan.md"
    source_section: "Implementation sequence step 2 / MIG-006"
    commit: "refactor(db): remove the unused metadata bootstrap helpers"
    acceptance_gate: "Zero call sites; mkobi.db imports clean with no init_db/drop_db in __all__; ruff F401 clean; starter and migration suites green; migration-check clean."

integration_gate:
  id: "14a-int"
  depends_on: ["14a-2", "04-authentication-migration"]
  blocked_by: ["14a-2", "04-authentication-migration"]
  commit: null
  acceptance_gate: "alembic heads is a single head on the merged chain; PINNED_MIGRATION_HEAD and the deployment guide literal equal it; migration-check clean; clean-install and previous-head rehearsals re-run on the merged chain; 000000000004 unused."
```

---

## 12. Implementation order and commit boundaries

| Order | Block | Commit | Files touched (count) | Merge risk |
| --- | --- | --- | --- | --- |
| 1 | B1 docs | `docs(db): record the chain derivation and correct stale schema references` | 7 | low (docs/docstrings) |
| 2 | B2 index + head | `feat(db): add the ingestion batch paging index revision` | 8 committed + 1 ignored | medium (head literal, chain, shared docs) |
| 3 | B3 refusal + floor | `fix(db): refuse the scatter downgrade while scatter graphs exist` | 5 | medium (shared docs, transaction semantics) |
| 4 | B4 helpers | `refactor(db): remove the unused metadata bootstrap helpers` | 2 | low |
| — | Integration | merge commit / rebase only; no new content commit | — | the head literal and pin are resolved here if plan 04 landed first |

Staging rule: explicit paths only (`git add <path>`); never `git add -A` in this shared-checkout worktree.

---

## 13. Do-not-touch surfaces (pre-audit §8)

| Surface | Owner / reason |
| --- | --- |
| `alembic/env.py` | Plan 10 owns logging (OPS-026). This lane makes only the transaction-ownership fix recorded in §6 (commit the lock-acquisition transaction before `run_sync`); the lock SQL, retry, key, logging, unlock and `finally` are untouched. Pinned by `tests/test_migration_lock.py` |
| `src/mkobi/db/repositories/ingestion_batch_repo.py`, `src/mkobi/services/ingestion_batch_reconciliation.py`, `src/mkobi/workers/data_worker.py` | Plans 01 (reconciler isolation) / 03 (lease). MIG-001 is an access-path change only |
| `src/mkobi/models/enums.py::FilterType.RANGE`, the `filter_type` PostgreSQL label, stored `range` rows | C14-17 is deferred; changing them now contradicts SPEC row 3.44 |
| `docs/09-database/enums.md::"The `range` member and the `filter_type` label are retired but still present"` | Must survive the MIG-005 edit byte-identical |
| `alembic/versions/000000000002…`, `…003…`, `…005…`, `…006…` | Only `000000000001`'s `downgrade` and `000000000000`'s docstring are edited in this lane |
| Revision id `000000000004` | Never mint this id (reserved; recorded in the baseline docstring and policy §2.3) |
| `docker/**`, `.github/workflows/**`, `Makefile.ps1` | Plans 01/02/10; no target change is required for this work |
| `frontend/**` | Plans 13/16 (scatter rendering, filter bindings) |
| `docs/SPEC.md` rows 3.44 / 3.48 | Historical rulings; correct as written |
| `.ai/audit/**` (raw and validated 14 reports) | Never edited by remediation |
| `tests/dashboard_packages/test_audience_index_migration.py`, `tests/dashboard_packages/test_theiss_installed_release_check.py` (beyond `PINNED_MIGRATION_HEAD`) | They assert 003's and the release harness's own contracts |
| `docs/09-database/migration-index-policy.md` §1.1–1.5 measured claims | Do not re-publish a concurrent recipe; `tests/test_migration_index_policy.py` guards the verdict |

---

## 14. Progress log

| Block | Status | Implementor | Commit | Evidence | Notes |
| --- | --- | --- | --- | --- | --- |
| B1 — documentation corrections | done | implementor | `docs(db): record the chain derivation and correct stale schema references` (this commit) | 7-file diff; `alembic heads` still `000000000006`; `d4e5f6a7b8c9` zero in `docs/` (only the baseline omission record in `alembic/`); `4479eb53fd4e` zero in `enums.md`; `scatter`/`queued` exactly 4 sites each; `000000000004` in the baseline docstring and policy §2.3; policy §7 `C14-17` gate; `test_migration_index_policy.py` + `test_app_role_grants_artefact.py` 13 passed | must land before B2 (004 reservation) |
| B2 — MIG-001 index, head, rehearsals, measurements | done | implementor | `feat(db): add the ingestion batch paging index revision` (this commit) | 8 files + this row; pre-authoring `alembic heads` = `000000000006 (head)`; authored head `000000000007`; `PINNED_MIGRATION_HEAD` and the `deployment.md` literal both `000000000007`; `.\Makefile.ps1 migration-check` "No new upgrade operations detected."; clean-install `base → 000000000007` stamp 007 with `ix_ingestion_paging` btree `(updated_at, id)`, scratch dropped; previous-head 006→007→006→007 (downgrade drops only the paging index, neighbours intact); populated-guard refusal typed (`PagingIndexRequiresOutOfBandBuild`, exit 1, stamp 006, index absent) while the empty-table path succeeds; `test-select` 312 passed (7 new paging tests); raw measurements `.ai/tmp/14-index-measurements.md` (ignored): sparse 2 000, backlog-heavy 250 000 rows (25 000 recovery / 40 000 cleanup), 16 `EXPLAIN (ANALYZE, BUFFERS)` captures with the Q2/Q4 cursors taken from the middle of a tie inside each query's eligible set (a non-terminal row for recovery, a terminal-unfinished-cleanup row for cleanup; 50 rows per tie), build timings and `pg_indexes_size` before/after | measurement DBs seeded only after the 007 upgrade on an empty table (populated guard silent) |
| B3 — MIG-003 refusal + rollback floor | done | implementor | `fix(migrations): let Alembic own the migration transaction` (`7341c830`) then `fix(db): refuse the scatter downgrade while scatter graphs exist` (this commit) | env.py commits the advisory-lock acquisition transaction before `run_sync`; new source contract asserts acquire→commit→run_sync, `test_migration_lock.py` + `test_starter.py` 70 passed. T3-1: refused `downgrade base` from `000000000007` exits 1 with `IncompatibleDowngradeRefused` ("graphs holds 1 row(s)… No schema or data was changed"); fingerprint identical before/after — stamp `000000000007`, every `graphs` row, enum labels `bar,line,pie,table,scatter`, the 17-relation public list, all six `ingestion_batches` indexes including `ix_ingestion_paging`. T3-2: bar-only fixture `downgrade base` exits 0, `alembic_version` has zero rows, `graphs`/`dashboards`/`ingestion_batches` and `graph_type` gone. T3-3: AST contract proves `context.is_offline_mode()` returns before lock/probe; `alembic downgrade 000000000001:000000000000 --sql` renders only the `UPDATE alembic_version` statement. Seven-module test selection 44 passed; `migration-check` clean; `alembic heads` still `000000000007`. Policy §9, deployment rollback section and run-guide floor note added. | partial-commit defect found by T3-1 and fixed first (D9) |
| B4 — MIG-006 helper removal | done | implementor | `refactor(db): remove the unused metadata bootstrap helpers` (this commit) | `rg "init_db|drop_db"` over `src tests docs docker alembic .github Makefile.ps1` = zero hits (was 6: two defs, import, two `__all__` entries); `rg "\bBase\b" src/mkobi/db/session.py` = zero (the `from mkobi.db.base import Base` import removed; `BaseException` builtin untouched); `ruff check src/mkobi/db/session.py src/mkobi/db/__init__.py` clean; `import mkobi.db` → `['DatabaseStarter', 'DatabaseStarterConfig', 'get_async_engine', 'get_session', 'run_dev_seeders']`; `test-select tests/test_starter.py tests/test_starter_recreate_lock.py tests/dashboard_packages/test_batch_migration.py -q` 77 passed; `migration-check` "No new upgrade operations detected."; `alembic heads` still `000000000007 (head)` | no caller found beyond the removed exports; 2 files + this row |
| Integration gate | pending | — | — | — | resolve plan-04 head collision; pin == merged head |
| Validation | passed | validator | — | PASS at `5d0a2835`; F-1..F-5 closed (`d1de1760`, `5d0a2835`); focused migration/startup suites 395 passed before the fix and 24 passed after; `migration-check` clean; single head `000000000007`; full `test-all` completed: 1 failed, 3854 passed, 106 skipped, 1 deselected in 1470.64 s. The single failure is out-of-lane: `tests/dashboard_packages/test_batch_recovery.py::test_initial_and_recovery_delivery_have_the_same_admitted_timeout` (`assert 899 == 900`), reproduced in isolation; `git diff 39d477a6..HEAD` is empty for that test and every implementation file on its path. Lane gates green. | report: `.ai/tmp/14-postimplementation-validation.md` (git-ignored) |

---

## 15. Handoff and next actions

- **Plan 04 — account identity.** Plan 04 owns the `users.email`/`registration_requests.email` revision.
  If it lands before integration, renumber this lane per §8 (revision `000000000008`, `down_revision` = plan
  04's id) and re-run the merged-chain rehearsals. The scatter refusal test no longer hardcodes the head
  (`d1de1760`), so only the revision ids, `PINNED_MIGRATION_HEAD` and the `deployment.md` literal move.
- **Plan 10 — `alembic/env.py` logging.** Plan 10 owns the logging change (OPS-026). Preserve this lane's
  transaction-ownership commit (`7341c830`) when rebasing or integrating: `env.py` must still commit the
  advisory-lock acquisition transaction before `run_sync`.
- **Plan 11 — cost verdict.** Plan 11 owns the index cost verdict. Because `.ai/tmp` is git-ignored, copy the
  raw measurement table from `.ai/tmp/14-index-measurements.md` into plan 11's receipt, and re-measure the
  build timings first: the artefact records no drop between the plain and concurrent builds, so the two
  readings are not comparable as recorded (§10 item 14).
- **C14-17 — gate only.** No `FilterType.RANGE`, `filter_type` label or stored `range` row was changed in this
  lane; the retirement remains a recorded, unapproved gate (§4, §13).
- **`docs/SPEC.md` — no row in this lane.** This lane adds no completed-remediation row to `docs/SPEC.md`
  (§10 item 13); program close may decide to add one outside this lane.
- **Full-suite blocker (out of lane).** `test_initial_and_recovery_delivery_have_the_same_admitted_timeout`
  fails 899 vs 900 in `tests/dashboard_packages/test_batch_recovery.py`; it is a timing-sensitive
  exact-equality assertion over the remaining admitted lifetime, owned by the ingestion/queue/recovery lane.
  This lane's diff does not touch that test or its implementation path. Do not weaken the assertion here;
  route it to the owning lane. The rest of `test-all` is green (3854 passed).
