# 57 — Managed audience access path (task 149)

- **Task:** `.ai/tasks/todo/149-index-managed-audience-queries.yaml` (roadmap B07, depends_on 146)
- **Audit:** `.ai/tmp/audit-149.md` (B1/B2 critical)
- **Evidence:** `.ai/tmp/codex-b07-3f8ae528/query-*.json`
- **Policy (SSOT):** `docs/09-database/migration-index-policy.md` + guard `tests/test_migration_index_policy.py`
- **Author:** Planner (read-only outside `.ai/plans`, `.ai/tasks`)
- **Status:** Ready for implementation — the critical conflict is resolved below (see D1).

This is a living roadmap. Append progress to the Progress log; never rewrite a
decided section. Numbers are path-free; anchors are symbols/modules.

---

## 1. Problem, verified

On the published inventory (task states 7,112,420 rows; the dev `bidb` currently
holds 7,765,699 — audit §8 B4) a valid audience selection makes both normal UI
chart requests exceed the 30-second bound. Refreshing statistics alone does not
help. Measured evidence:

- `query-profile.json` — `refused`, 30.13 s, `SERVICE_UNAVAILABLE` (baseline).
- `query-fresh-stats.json` — `refused`, 30.12 s; statistics refreshed, no index.
- `query-generic-bound.json` — `passed`, 2 charts, **28.09 s**, `literal_audience_key: false`.
- `query-generic-literal.json` — `passed`, 2 charts, **5.93 s**, `literal_audience_key: true`.

The only difference between the last two is the **key rendering** in the audience
predicate. Root cause (audit §1.4): PostgreSQL can only use the expression index
`(dims ->> 'audience')` when the indexed expression appears structurally
identical in the query. A generic prepared plan keeps the JSON **key** a bind
parameter (`dims ->> $1`), which does not match the index expression, so the
audience filters heap rows the `dashboard_id, graph_id` prefix already returned.

**Fix (two coupled parts):**
1. A B-tree expression index over `(dashboard_id, graph_id, (dims ->> 'audience'))`.
2. One typed repository expression that renders the **trusted key** as a SQL
   **literal** so the generic plan matches the index — while every **client value**
   stays a bind parameter.

---

## 2. Resolved design

### 2.1 The index (model declaration)

`src/mkobi/db/models/aggregated_data.py` — `AggregatedData.__table_args__`, using
the existing `text(...)` idiom already used by `uq_aggregated_data_dashboard_graph_dims`:

```python
Index(
    "idx_aggregated_data_dashboard_graph_audience",
    "dashboard_id",
    "graph_id",
    text("(dims ->> 'audience')"),
),
```

The `text(...)` form is deliberate: it mirrors the existing `text("dims::text")`
unique index and makes the expression `alembic check` (i.e. `migration-check`)-visible.
The name must be unique and stable; the `idx_aggregated_data_dashboard_graph_audience`
name above is the plan's canonical choice.

### 2.2 The typed repository expression (D3)

`src/mkobi/db/repositories/dashboard_query_repo.py` — add **one** static helper on
`DashboardQueryRepository` (no new abstraction beyond it):

```python
@staticmethod
def _audience_key() -> Any:
    """The trusted, server-derived audience dimension value as text.

    The KEY is a module constant (``_AUDIENCE``), never a client value, so it is
    rendered as a SQL literal. PostgreSQL can then match the expression index
    ``(dims ->> 'audience')`` even under a generic prepared plan. The audience
    VALUE compared against it stays a bind parameter.
    """
    return Model.dims[literal(_AUDIENCE)].astext
```

Route the **three** audience use sites through it (audit §3.2):

| # | Site | Symbol | Becomes |
|---|---|---|---|
| 1 | Audience predicate | `row_conditions` | `self._audience_key() == scope.audience` |
| 2 | Observed coverage predicate | `observed_range` | `self._audience_key() == audience` |
| 3 | Audience option expression | `option_page` (the `dim_key == _AUDIENCE` branch of the value selection) | `self._audience_key()` |

Everything else (`row_conditions`' transitive users: `scope_census`,
`latest_profile_year`, `comparable_ytd_*`, `_observed_bounds`) is covered by #1.

**Invariants that must not change (audit §3.3):**
- Extraction stays `->>` on the audience key → `text`.
- Equality stays plain `=` against the bound client value (no `LIKE`/`ILIKE`/casing).
- `scope.audience is None` still means "no predicate" — keep `if ... is not None`.
- Grouping, denominators, sorting, coverage and refusal are untouched; the
  audience is a predicate, never a group key.
- **Only the key** becomes literal. Audience value, entity ids, categories,
  advertisers and dates stay bound (AGENTS.md rule 9; repo docstring contract).

**Literal-identity requirement:** the executor must verify the rendered SQL of
`_audience_key()` is byte-equivalent to the index expression `(dims ->> 'audience')`
in the emitted plan (the generic-plan test in §6.3 is the falsifier; the migration
policy guard only checks shape).

### 2.3 Migration shape (D1) — decision

**Chosen: option (a)** — an in-transaction revision that creates the index with
`CREATE INDEX IF NOT EXISTS`, **plus** a documented out-of-band
`CREATE INDEX CONCURRENTLY` operator path for the populated production deployment.

Falsified premise: changes[0]'s "concurrent creation and removal inside the
required autocommit block for an existing populated PostgreSQL deployment" is
**not expressible in a revision** under the current async `alembic/env.py`
(audit B1; policy §1.1–1.5; guarded by
`tests/test_migration_index_policy.py::test_policy_states_concurrent_index_is_not_expressible`
and `::test_no_fenced_upgrade_body_issues_a_concurrent_create`). Any revision
containing `CREATE INDEX CONCURRENTLY` aborts with
`asyncpg.exceptions.ActiveSQLTransactionError`. Option (c) (change `env.py`) is
rejected: the policy (§1.5) states it is **not a small change** and it is outside
task 149's declared files.

New file `alembic/versions/000000000003_add_aggregate_audience_index.py`:

```python
revision: str = "000000000003"
down_revision: str | None = "000000000002"

def upgrade() -> None:
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_aggregated_data_dashboard_graph_audience "
        "ON aggregated_data (dashboard_id, graph_id, (dims ->> 'audience'))"
    )

def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_aggregated_data_dashboard_graph_audience")
```

**Trade-offs recorded.**
- *Write-lock risk:* a non-concurrent build takes a **write lock on the whole
  table for the build duration**. On a populated deployment that is a write
  outage. This is why the operator path below is documented and why the revision
  is a **no-op when the valid index already exists** (`IF NOT EXISTS`): production
  builds out of band first, then the revision lands as a state no-op.
- *Operator-skip hazard:* if an operator skips the out-of-band step and runs
  `alembic upgrade head` against a populated table, the revision would take the
  write lock. The revision **detects** this: if the table is populated and the
  named index is absent/INVALID at `upgrade` time, it raises a **typed refusal**
  naming the out-of-band operator step instead of silently building under lock.
  (Refusal guard lives in the revision; see §3 unit U1.)

**Documented operator path** (lands as a paragraph in
`docs/09-database/migration-index-policy.md`, matching audit §2.3/§2.4):
```sql
-- Out of band, against the populated database, outside Alembic:
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_aggregated_data_dashboard_graph_audience
  ON aggregated_data (dashboard_id, graph_id, (dims ->> 'audience'));
-- Then land the revision (state no-op) and assert drift:
--   .\Makefile.ps1 migration-check
-- Downgrade path (out of band):
DROP INDEX CONCURRENTLY IF EXISTS idx_aggregated_data_dashboard_graph_audience;
```
The revision's `downgrade` uses in-transaction `DROP INDEX IF EXISTS`; the
concurrent drop is documented out of band exactly as the create is.

### 2.4 Invalid-index retry (D2) — decision

**Lives in the out-of-band operator path, not the revision.** An in-transaction
failure rolls back and leaves nothing, so the retry requirement has meaning only
on the concurrent path (audit §2.3/§2.5). The operator path (and the migration
guard's populated-table refusal) probes:

```sql
SELECT to_regclass('idx_aggregated_data_dashboard_graph_audience');
SELECT indisvalid, indisready FROM pg_index
 WHERE indexrelid = 'idx_aggregated_data_dashboard_graph_audience'::regclass;
```

Rules:
- Index absent → build concurrently.
- Index present and `indisvalid IS FALSE` (the fingerprint an interrupted
  `CREATE INDEX CONCURRENTLY` leaves, policy §3) → `DROP INDEX CONCURRENTLY IF
  EXISTS` then rebuild concurrently. **Never** silently accept an INVALID index.
- Accept the state only when `indisvalid IS TRUE` **and** `indisready IS TRUE`.
- The migration revision itself refuses (typed error naming the operator step)
  when the table is populated and the index is missing/INVALID — it does not
  build under lock and does not accept an INVALID index as done.

### 2.5 Role-parity expectation and head coherence (D4)

`tests/dashboard_packages/theiss_installed_release_check.py`:
- `PINNED_MIGRATION_HEAD` `"000000000002"` → `"000000000003"`.

`tests/dashboard_packages/test_theiss_installed_release_check.py`:
- Only the fixture default `migration_head: str = "000000000002"` (the parametrized
  role-parity fixture) → `"000000000003"`. The assertion in
  `test_pinned_migration_head_is_the_tracked_head_revision` already derives the
  head by walking `alembic/versions/*.py` and compares against
  `check.PINNED_MIGRATION_HEAD`, so it needs **no** edit — it flips to Green once
  the new revision lands and both pins move in lock-step.
- The mismatch case `{"migration_head": "000000000001"}` still holds (it still
  disagrees with the new pinned head).

**Falsifiable first:** with the new revision landed but the pin stale,
`test_pinned_migration_head_is_the_tracked_head_revision` must fail (Red); it
passes (Green) once §2.5 is applied. The new candidate requires Codex
installation and role acceptance **at the new head `000000000003`**.

### 2.6 Evidence ownership (D6)

- **Implementor can produce locally:** structural evidence only — the
  `EXPLAIN (FORMAT JSON)` generic-plan test proving `(dims ->> 'audience')` is in
  the **Index Cond** for two audience values; the PostgreSQL upgrade/downgrade/
  retry test; the model-vs-migration match via `migration-check`; response-parity
  tests. A synthetic query or a forced planner flag is **structural evidence, not
  acceptance** (task criterion 4; audit B3).
- **Outstanding for Codex (must not be claimed locally):** verify both concurrent
  UI requests, exports and publication overhead on the **real 7.1M-row inventory**
  under the approved profile; requalify the exact candidate; and check whether the
  extra index changes the measured 2400-second publication allowance. Preserve
  the explicit live handoff in the task (currently recorded in `handoff`).

---

## 3. Unit sequence

Dependencies are stated per unit; `U1→U4` are the implementation spine,
`U5→U6` verification, `U7` documentation, `U8` local evidence.

**U1 — Model index declaration.** `src/mkobi/db/models/aggregated_data.py`,
`AggregatedData.__table_args__`: add the `Index("idx_aggregated_data_dashboard_graph_audience", "dashboard_id", "graph_id", text("(dims ->> 'audience')"))`.
Constraint: do not touch any other index/column; keep the existing `text(...)` idiom.
Depends on: none.

**U2 — Migration `000000000003`.** `alembic/versions/000000000003_add_aggregate_audience_index.py`:
`revision = "000000000003"`, `down_revision = "000000000002"`; in-transaction
`CREATE INDEX IF NOT EXISTS` / `DROP INDEX IF EXISTS` (policy §1.3 shape);
populated-table + missing/INVALID-index **typed refusal** naming the out-of-band
operator step. Constraint: **no `CREATE INDEX CONCURRENTLY` in the revision**
(the policy guard `tests/test_migration_index_policy.py` must keep passing).
Depends on: U1 (same object).

**U3 — Typed audience expression.** `src/mkobi/db/repositories/dashboard_query_repo.py`:
add `_audience_key()`; route `row_conditions`, `observed_range`, `option_page`
(audience branch per §2.2) through it. Constraint: only the key is literal; every
client value stays bound; keep `if ... is not None` guards; no semantic change to
extraction/equality/grouping/denominators/sorting/coverage/refusal.
Depends on: none (independent of U1/U2).

**U4 — Release-check head parity.** `tests/dashboard_packages/theiss_installed_release_check.py`
(`PINNED_MIGRATION_HEAD`) and `tests/dashboard_packages/test_theiss_installed_release_check.py`
(fixture default `migration_head`). Constraint: edit only those two literals.
Depends on: U2 (the revision must exist for the derived head to match).

**U5 — PostgreSQL upgrade/downgrade/retry + plan tests.** New
`tests/dashboard_packages/test_audience_index_migration.py` (modelled on
`tests/dashboard_packages/test_batch_migration.py`'s
`DatabaseStarter`/`command.upgrade`/`command.downgrade` pattern) and new
`tests/dashboard_packages/test_dashboard_query_generic_plan.py` (see §6.1, §6.3).
Depends on: U1, U2, U3.

**U6 — Response parity + option + policy-guard tests.** Extend
`test_dashboard_query_coverage.py`, `test_dashboard_query_api.py`,
`test_dashboard_query_structure.py`, `test_dashboard_query_options.py`,
`test_dashboard_query_deadline.py`; keep `tests/test_migration_index_policy.py`
green (add a paragraph only if the policy doc gains the audience-index section).
Depends on: U3.

**U7 — Documentation.** Extend `docs/09-database/migration-index-policy.md` with
the audience-index out-of-band operator path + invalid-index retry (§2.3/§2.4);
update `docs/09-database/indexes.md` index inventory (if it enumerates indexes).
Depends on: U2 (shape) — can be drafted in parallel.

**U8 — Local evidence handoff.** Produce the structural plan artifacts and a
written statement of what stays outstanding for Codex (§2.6). Lane `.ai/tmp` only.
Depends on: U5.

---

## 4. Risks the implementor must not miss

1. **The 7.7M-row write lock.** A non-concurrent `CREATE INDEX` on the populated
   table is a write outage for the whole build. Production builds out of band
   first; the revision is a no-op when the valid index exists and **refuses** on
   populated + missing/INVALID rather than building under lock.
2. **INVALID index.** An interrupted `CREATE INDEX CONCURRENTLY` leaves
   `pg_index.indisvalid = false`. The retry path must detect and **replace** it,
   never accept it (§2.4).
3. **Prepared-plan literal rendering.** Only the trusted key may be literalized.
   If the rendered expression is not structurally identical to `(dims ->> 'audience')`,
   the generic plan misses the index and the 28 s path returns. The Index Cond
   assertion (not the index name) is the falsifier.
4. **Client-value binding.** No client value (audience value, ids, categories,
   advertisers, dates) may become a literal (repo contract lines 24–26; AGENTS.md 9).
5. **Parity regressions.** Observed zero, missing ratings, Others, selected
   entities, ordering, coverage, refusal, row caps and the request deadline must
   not move.
6. **Migration head coherence.** Landing the revision without moving both pins
   fails `test_pinned_migration_head_is_the_tracked_head_revision` (and, if the
   model change is forgotten, `migration-check` drift). Move them in lock-step.
7. **Publication overhead.** The extra index may change the measured 2400-second
   publication allowance; only Codex requalification settles this (D6).

---

## 5. Verification strategy

- **Migration up/down/retry** on PostgreSQL (real DB, not a stub).
- **Model-vs-migration match** via `migration-check` (`alembic check`), plus the
  head-coherence test.
- **Generic prepared plan** proves the audience predicate is in the **Index Cond**
  with two audience values, value bound.
- **Response parity** vs baseline (observed zero, missing ratings, Others,
  selected entities, ordering), deadline and row caps unchanged.
- **Out-of-band path** documented and probed for INVALID-index detection.
- **Acceptance is Codex-measured** on the real inventory (D6).

### Exact verification commands

```powershell
# 0. Test stack up (PostgreSQL 18 on host port 15434).
.\Makefile.ps1 test-up

# 1. Migration forward/reverse rehearsal from head on a disposable DB
#    (procedure: docs/09-database/migration-index-policy.md §2.2), then:
.\Makefile.ps1 migration-check          # alembic check: "No new upgrade operations detected."

# 2. Focused new tests (container path; forwards args to pytest verbatim).
.\Makefile.ps1 test-select -k audience_index_migration -v
.\Makefile.ps1 test-select -k dashboard_query_generic_plan -v

# 3. Head coherence + role parity pins.
.\Makefile.ps1 test-select -k pinned_migration_head_is_the_tracked_head_revision -v
.\Makefile.ps1 test-select -k theiss_installed_release_check -v

# 4. Response parity families.
.\Makefile.ps1 test-select -k dashboard_query_coverage -v
.\Makefile.ps1 test-select -k dashboard_query_api -v
.\Makefile.ps1 test-select -k dashboard_query_structure -v
.\Makefile.ps1 test-select -k dashboard_query_options -v
.\Makefile.ps1 test-select -k dashboard_query_deadline -v

# 5. Policy guard must stay green.
.\Makefile.ps1 test-select -k migration_index_policy -v

# 6. Lint + typecheck, then full backend suite as feasible.
.\Makefile.ps1 lint
.\Makefile.ps1 typecheck
.\Makefile.ps1 test
```

Host caveat: any module whose import graph reaches
`src/mkobi/services/file_processing.py` fails to collect on Windows (no
`libmagic`); the new audience-index/plan tests do not reach it, but the canonical
path is the container via `test-select`.

---

## 6. New / extended tests (D5)

### 6.1 `tests/dashboard_packages/test_audience_index_migration.py` (new)
Modelled on `test_batch_migration.py` (`DatabaseStarter`, `command.upgrade`,
`command.downgrade`):
- Upgrade from `000000000002` → `head` on an isolated DB with representative
  `aggregated_data` rows; assert the index exists (`inspect(...).get_indexes`)
  and `pg_index.indisvalid IS TRUE` / `indisready IS TRUE`.
- Downgrade `head` → `000000000002`; assert the index is gone and the rest of the
  schema/data contract is unchanged; re-upgrade to `head`.
- **Retry:** create the index then force it INVALID (or build it INVALID via a
  simulated interrupted concurrent build); assert the guard **detects**
  `indisvalid = false` and refuses/replaces rather than silently accepting it.
  Real PostgreSQL, not a stub.

### 6.2 Model-vs-migration match
`.\Makefile.ps1 migration-check` reports "No new upgrade operations detected."
The `Index(...)` in `aggregated_data.py.__table_args__` and the migration must
create the same object. Extend `tests/test_migration_index_policy.py` only if the
policy doc gains a new paragraph about the audience index.

### 6.3 `tests/dashboard_packages/test_dashboard_query_generic_plan.py` (new)
- Force the generic plan (execute the audience-filtered query past the custom-plan
  threshold, or `SET plan_cache_mode = force_generic_plan`), then
  `EXPLAIN (FORMAT JSON)`.
- Assert the plan's **Index Cond contains `(dims ->> 'audience')`** — the
  expression, **not merely the index name** (a dashboard/graph-prefix scan can
  name the index while filtering audience from heap rows).
- **Two audience values** (real values; the audit cites `"W 30-50"` and
  `"all 18+"`), both selecting the expression index, with the value **bound**.
No existing EXPLAIN test exists in the repo; this file owns it.

### 6.4 Response parity (extended)
`test_dashboard_query_coverage.py` (`test_explicit_zero_is_an_observation_not_missing`,
`test_entirely_unrated_entity_contributes_no_point`), `test_dashboard_query_api.py`,
`test_dashboard_query_structure.py` (`test_selection_does_not_move_the_market_centres`):
compare responses to baseline for observed zero, missing ratings, Others, selected
entities, ordering. `test_dashboard_query_deadline.py`: request deadline and row
caps unchanged.

### 6.5 Options (extended)
`test_dashboard_query_options.py`: the audience option page returns the same
candidates and selected membership (exercises the option expression seam, §2.2 #3).

### 6.6 Release-check pin (extended)
`test_theiss_installed_release_check.py::test_pinned_migration_head_is_the_tracked_head_revision`:
(a) fails if the pin is stale, (b) passes after §2.5.

---

## 7. Agent notes

- **Single implementor** (`.kilo/rules/commands.md`): one implementor at a time;
  do not launch background agents.
- **No new abstractions** beyond `_audience_key()`; follow the existing repo and
  migration patterns.
- **Do not touch source outside** the files listed in the task's `files:` block
  plus the two release-check pins and the policy/index docs.
- **Never attempt in-revision `CREATE INDEX CONCURRENTLY`** (audit B1; policy);
  the only concurrent route is out-of-band `psql`.
- **Production code is king:** if a test conflicts with the resolved shape, fix
  the test, not the shape.
- **English only**; no `print()`; no line numbers in any artifact.
- **Handoff:** leave the Codex live-measurement handoff explicit (task `handoff`);
  do not claim live acceptance from structural evidence.

---

## Progress log

Append-only. Format: `YYYY-MM-DD — unit — note`.

- 2026-11-21 — planning — Roadmap created; D1 resolved to option (a) with an
  out-of-band operator path and a populated-table typed refusal; addendum recorded
  in the task YAML. No implementation performed (planner is read-only outside
  `.ai/plans`, `.ai/tasks`).
