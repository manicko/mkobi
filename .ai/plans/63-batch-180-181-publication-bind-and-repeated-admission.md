# Plan 63 — Batch 180 → 181: single JSON publication bind and repeated managed admission

Owner: Tech Lead. Author: `planner` subagent (read-only outside `.ai/plans`). Repo `C:\py_dev\mkobi`, branch `feat/react`.
Purpose: sequence two already-settled, file-disjoint tasks without reinterpreting them, and carry the Tech Lead's
scope rulings into a form later agents can execute and audit against.

Canonical (authoritative, never edited by this batch):
- [180 — single JSON recordset bind](../../tasks/todo/180-use-single-json-bind-for-aggregate-publication.yaml)
- [181 — fresh attempt after a terminal batch](../../tasks/todo/181-reset-settled-state-before-a-new-managed-admission.yaml)
- Signed audit (verified seams, line numbers, environment evidence): `.ai/tmp/audit-180-181.md`
- Authorization: [Plan 72 §Review of batch 62 and task 180 authorization](codex/72-managed-import-performance.md), [theiss-roadmap](codex/theiss-roadmap.md)
- Prototype statement shape: `.ai/research/176-managed-import-performance/reproduce.py` (`RECORDSET_UPSERT`, `recordset` arm)

Status legend: `pending` · `in_progress` · `done` · `blocked` (= IMPLEMENTATION_BLOCKED, evidence returned, task stays in `todo/`) · `deferred`.
Owners: **Implementor** (edits + focused evidence), **Validator** (checkpoint and batch acceptance), **docs-specialist** (prose),
**Tech Lead** (scope of record, rulings), **Codex** (external verification owner; never claimed by any agent here).
Order is fixed **180 → 181** for review clarity only — no file, symbol or data dependency exists between them.

## 1. Tech Lead rulings (binding constraints, verbatim in substance)

**R-180-a — accepted.** Batch scope additionally authorizes `tests/test_storage_set_based_write.py` (it directly pins
`_write_set_based`: statement-count bound, multi-statement seam) and permits touching `tests/test_repositories.py` only if a
test there is genuinely broken by the change. The task YAML stays unmodified; **this roadmap is the scope of record**.
`tests/test_storage_manager.py:755-779` is a brittle source-text guard: the rewrite must keep **exactly two**
`on_conflict_do_update` occurrences in `manager.py`.

**R-180-b — accepted.** Prove the JSON-document path by *outcome* (real read-back, conflict, rollback, ceilings), never by
asserting `jsonb_to_recordset` text presence. Do not delete or weaken existing outcome tests.

**Benchmark harness.** Do **not** grow `.ai/research/176-managed-import-performance/reproduce.py` into a benchmark framework
and do not commit it. Prefer a small focused script under gitignored `.ai/tmp/` derived from it (module `logging`, not `print`).
Editing `reproduce.py` is optional, only if genuinely reused, and then only `print` → module logging.

**Measurement protocol (180 criteria 3-4) is mandatory** and is planned as the explicit sequence in §3.5. Owned disposable
PostgreSQL sandbox with the deployed schema + indexes (never `mkobi-test`, never the user's dev containers/data), ≥3 matched
A/B comparisons on identical rows/transaction/index state/resource limits, empty and with ~250000 retained rows, ≥20 % lower
median write wall time, consistent direction per pair, identical stored values, bounded memory, no material WAL amplification;
record samples, CPU/memory, codec/driver versions, concurrent load; prove teardown. **Stop-and-report branch:** if the
production driver path does not reproduce ≥20 %, the Implementor must **not** land the production change and must return
IMPLEMENTATION_BLOCKED with evidence (task stays in `todo/`). **This is not a failed task.**

**R-181-a — OUT OF SCOPE.** The post-`clearData` path (`useManagedBatchController.ts:2813`, completion `:2882-2886`) carries the
same stale `state.batchId`/`state.view`, but different preconditions (reset authority, preserved reset state) and no acceptance
criteria in 181. Do not change `clearData` behaviour in this batch. Instead (a) the new-attempt transition must be **one named,
reusable controller seam** so the later follow-up is a one-call-site change, and (b) the follow-up is recorded in §7 with its
rationale and exact call site. Basis: task 181 `architectural_decision.state` — "Preserve the dashboard's actual
publication/reset state."

**R-181-c — accepted.** The new regression file must pin the `'names another batch.'` mismatch guard in **both** directions:
a new id accepted after a terminal settled attempt, and a foreign/malformed id still refused. Five production sites produce
that string (`:1228, :1650, :2437, :2529, :2639`).

**Typecheck (R-180-c / R-181-d).** No standalone frontend `typecheck` script exists. Per-task evidence = `npm --prefix frontend exec tsc -b`
plus `.\Makefile.ps1 fe-lint`; do **not** add a `package.json` script in these tasks. Batch close may run `npm --prefix frontend run build`.

**Runners.** Backend tests run through the container path (`.\Makefile.ps1 test-select ...`), never host pytest (libmagic
collection failure). Backend gates: `.\Makefile.ps1 lint` and `.\Makefile.ps1 typecheck`.

**Working-tree discipline.** HEAD is moving (concurrent agents commit to this branch). Each Implementor re-checks
`git status --porcelain` **and** `git diff --cached` immediately before committing, stages explicit paths only, never
`git add -A`/`.`, never `reset`/`restore`, and never sweeps an unowned modification into any commit. The list below is the
snapshot taken for r2 at HEAD `3d4da7b4`; it is an example of the expected shape, **not** a remembered list — re-derive it
at commit time:

```
 M frontend/src/features/dashboards/model/managedDashboardPdfPlan.test.ts   # whitespace-only, pre-existing, never staged
 M .opencode/opencode.jsonc                                                 # tool-managed runtime config; observed clean again
                                                                            # between sessions and dirty at this HEAD — volatile,
                                                                            # never staged either way
?? .ai/plans/63-batch-180-181-publication-bind-and-repeated-admission.md     # this plan, untracked; never staged by an Implementor
```

## 2. Status table

| Task | Status | Commit | Checks (definition of done) | Docs | Notes (append signed progress here) |
|---|---|---|---|---|---|
| **180** — single JSON document bind in `_write_set_based` | `done` | `5a48a014` (+ `0c9214a6`, `b6a715bc`, `a8a2266f`) | New outcome cases in `tests/test_storage_set_based_write.py`; existing storage/publication suites green; measured ≥20 % median gain through the real writer or IMPLEMENTATION_BLOCKED; `lint`, `typecheck` | none (internal write path) | **Tech Lead 2026-11-28:** plan r2 accepted; implemented and committed. Prep A/A control showed up to 26 % single-run drift, so the gate required **≥5 interleaved pairs per size** instead of ≥3. Measured on a fresh owned sandbox (`mkobi-180-bench-a7k2`, alembic `000000000003`, fsync/synchronous_commit on): empty 5.2919 → 3.3538 s (**−36.6 %**, 5/5 pairs), 250 000 retained 5.9414 → 3.9854 s (**−32.9 %**, 5/5 pairs); stored bytes, row counts and WAL/row identical; client CPU 3.00 → 0.95 s. Checks: 10 / 31 / 38 tests green, lint clean, typecheck 148 files. Task move verified byte-identical (digest `8d83b73d…`). Teardown proven. **Checkpoint Validator (`.ai/tmp/validate-180-checkpoint.md`):** writer change, scope, gates, tests and all measurement arithmetic verified independently and **accepted**; verdict `CHANGES_REQUIRED` limited to documentation. Routed as separate comment/test-only commits: `0c9214a6` (stale `unnest` comment in `ingestion_batch_worker.py:70`), plus a corrected `src/mkobi/data/loaders/validator.py:194` ("`ARRAY(JSONB)` bind") and a per-document-bound-at-scale test (`[16383, 1]` vs `[1, 16383]` was indistinguishable from statement count alone). Corrections recorded: the commit message's "WAL per row identical" overstates (medians 3858.3 → 3853.2, overlapping ranges — no amplification, not identical); pooled statement medians relabelled with per-run values (1101.3 → 594.2 / 1207.3 → 761.5). Plan §3.4's "record failing-before in the YAML" is superseded by the Tech Lead's rule: the YAML moves byte-identical and evidence lives in `.ai/tmp`. |
| **181** — new-attempt transition in the managed batch controller | `done` | `197bea82` (+ `c7062f5b`) | New `managedBatchController.repeatedAdmission.test.ts` failing-before/passing-after, guard pinned both ways; focused controller/action suites green; `tsc -b`, `fe-lint` | `docs/07-frontend/upload-ui.md` via docs-specialist (§8) | **Tech Lead 2026-11-28:** implemented and committed; move verified byte-identical (digest `02e251e4…`). Seam `retireSettledAttempt()` matches plan §4.3 exactly (no `token` term, `endObservation()` first, `intentsFrozen` documented as permanent); call sites `applyDraft` (non-empty) and `start` before `beginOperation`. 17 model cases (`13 failed | 4 passed` before the fix) + mandatory rendered Start → terminal → new files → Start (`35 passed`, new case shows A's "Publication revision 9" over B's draft before the fix); five model suites 130 passed; `tsc -b` exit 0, `fe-lint` clean. Tech Lead independently ran `npm run build` (`tsc -b && vite build`) → exit 0, because `npm --prefix frontend exec tsc -b` silently drops `-b` (recorded as FU-2 evidence). Batch Validator (`validate-batch-180-181.md`): `BATCH_ACCEPTED_WITH_FOLLOWUPS`. Seam verified term-for-term, continuation audit found no reachable cross-attempt gap, guard byte-identical at all 5 sites, controller diff additions-only, `clearData` untouched. Pre-fix reproduction **13 failed / 4 passed** with the exact defect messages; rendered case showed "Publication revision 9" over B's draft; `managedDashboardActions.test.tsx` +185/−0. Full frontend suite 93 files / 1807 tests exit 0. Gap it found and the Tech Lead sent back: no case exercised the `start` call site without `setFiles`, so removing that call kept all 18 tests green. Closed by `c7062f5b` (test-only, +51/−2): headless case proves one create for B on the unchanged draft, and the removal experiment reproduces exactly one failure. Vacuous case-6 `statusReads` assertion replaced by counting recorded `status` dispatches. Rejected claims recorded: "WAL per row identical" (no material amplification, not identical) and `operationId`/`sequence` strict-increase (structural only → FU-5). |
| **docs** — attempt-lifetime rule (R-181-b) | `done` | `525dab0f` | Doc commit separate from code commits | `docs/07-frontend/upload-ui.md:358-362` + new lifetime paragraph | **Tech Lead 2026-11-28:** docs-specialist updated five files (upload-ui, frontend/architecture, schema-processing, api-capability-inventory, agent-verification-playbook); committed separately as `525dab0f` with only those paths. Tech Lead rejected one draft claim (read cap described as per-attempt; the code resets it per observation run — `:2242-2248`, `:2160`) and required the bind form to be documented as a design fact with its reason and no benchmark numbers. Playbook now 995 lines → FU-6. Pre-existing count/wording drift in `api-capability-inventory.md` and `indexes.md` left untouched → FU-7. |

## 3. Task 180 — replace four array binds with one typed JSON recordset document

### 3.1 Objective and dependencies

`StorageManager._write_set_based` (`src/mkobi/data/storage/manager.py`) currently binds four arrays
(`ARRAY(PG_UUID)`, `ARRAY(JSONB)` ×2) into `select(func.unnest(...)…)` fed to `insert(...).from_select(...)`. Replace that with
**one JSONB document bind + one typed dashboard UUID bind**, expanded by `jsonb_to_recordset` into the same insert-from-select.
Callers, public APIs, transaction ownership, chunk bound, conflict semantics and stored values are unchanged. Dependencies 176
(research, accepted) and 179 (accepted) are verified complete; audit state: no `jsonb_to_recordset` exists anywhere in `src/`,
and the unnest form is one site used by both the managed and general workers.

### 3.2 Semantic units in implementation order (all inside `_write_set_based` unless stated)

1. **Chunk loop and canonicalisation stay where they are.** `for start in range(0, len(aggregates), self.ROWS_PER_STATEMENT)`;
   `_canonicalize_dims` (module-level, `manager.py:116`) **must remain a Python call at the write surface, inside the chunk
   loop**, before the document is built. It guarantees the bytes PostgreSQL indexes are the bytes stored, and that
   integer/string-equivalent dims address the same key. It must never be replaced by a SQL expression or by trusting
   upstream Pydantic records.
2. **Build one bounded document.** Per chunk, a Python list of dicts:
   `{"graph_id": str(agg["graph_id"]), "dims": _canonicalize_dims(agg["dims"]), "metrics": agg["metrics"]}` — graph id as a
   UUID string, canonical dims, metrics passed through unchanged (nested JSON, measure/coverage values, real nulls).
   Document length is exactly `len(chunk)`; duplicates are preserved, never deduplicated, summed or last-wins-filtered.
3. **Binds.** Exactly two named binds: `bindparam("dashboard_id", type_=PG_UUID(as_uuid=True))` with the scalar dashboard UUID,
   and `bindparam("document", type_=JSONB)` passed the Python **list object**. Do **not** `json.dumps` first: SQLAlchemy's JSONB
   codec serialises once (the asyncpg bind processor returns a single JSON `str`; feeding that string back through the processor
   double-encodes it into a JSON string literal). **No explicit `CAST(... AS uuid)` / `CAST(... AS jsonb)` is needed or wanted:**
   the bindparam **types** render the casts — `PG_UUID(as_uuid=True)` gives `$1::UUID`, `JSONB` gives `$2::JSONB` (SQLAlchemy
   2.0.50 typed-bind rendering) — so the `type_=` arguments are load-bearing, not stylistic; dropping them drops the casts. The
   parameter count is two per statement regardless of row count.
4. **Record projection — typed `column()` objects are mandatory.** One table-valued call exposing the declared projection
   `graph_id UUID, dims JSONB, metrics JSONB`:

   ```python
   recordset = (
       func.jsonb_to_recordset(document_param)
       .table_valued(
           column("graph_id", PG_UUID(as_uuid=True)),
           column("dims", JSONB),
           column("metrics", JSONB),
       )
       .render_derived(with_types=True)
   )
   ```

   `render_derived` is a **`TableValuedAlias` method** (`table_valued(...)` already returns that object), so this is one chained
   call — not a choice between `table_valued` and `render_derived`. `with_types=True` is required because PostgreSQL demands the
   `AS alias(col type, ...)` column-definition list for `jsonb_to_recordset`, and that is exactly why the columns must be typed:
   with plain string names, `table_valued("graph_id", "dims", "metrics")` builds `NullType` columns and rendering raises
   `sqlalchemy.exc.CompileError: Can't generate DDL for NullType()` (verified on SQLAlchemy 2.0.50). The alias is auto-generated
   (`anon_1` here; `anon_N` in general) — pass `render_derived(name="r", with_types=True)` only if a deterministic alias helps
   review; the outcome is identical, but any SQL-shape assertion must expect `anon_N`, not `r`. **No user value may enter SQL text
   or identifier construction.** **The `text()` fragment alternative is rejected — it is not equivalent:** it renders an extra
   subquery wrapper (`FROM (jsonb_to_recordset($2) AS r(...)) AS anon_1`), loses the `$2::JSONB` cast (type inference only) and
   emits `SADeprecationWarning`s from `.columns(...)`. It works, and it is strictly worse; do not use it.
5. **Insert from select.** `insert(table_model.__table__).from_select([...4 columns...], select(<dashboard bind> AS dashboard_id,
   recordset.c.graph_id, recordset.c.dims, recordset.c.metrics).select_from(recordset))`. The dashboard bind needs **no** explicit
   `CAST` (its `PG_UUID(as_uuid=True)` type renders `$1::UUID`). `select_from(recordset)` is what pins the FROM deterministically:
   the dashboard element is a bare bind with no FROM of its own, so without it the FROM would merely be implied by the first
   `recordset.c.*` column. Keep `select_from`. One dashboard value per chunk — all rows share it, which is what makes a single
   scalar bind possible. The insert must stay the **postgresql** `insert` (as today, `manager.py:34`); the generic
   `sqlalchemy.insert` has no `on_conflict_do_update`.
6. **Conflict clause — byte-identical.** Only in the `on_conflict=True` branch:
   `index_elements=[table_model.dashboard_id, table_model.graph_id, text("((dims)::text)")]`,
   `set_={"metrics": stmt.excluded.metrics}` — metrics only; dims/graph/dashboard never updated. Must still match
   `uq_aggregated_data_dashboard_graph_dims` (`src/mkobi/db/models/aggregated_data.py`, migration `000000000000_initial_schema.py`).
   The `on_conflict=False` plain-insert path keeps the same select with no conflict clause (OVERWRITE via `_bulk_insert`).
7. **Ceilings and constants untouched; their stale prose must be corrected.** `MAX_BIND_PARAMS = 65535`, `COLUMNS_PER_ROW = 4`,
   `ROWS_PER_STATEMENT = 16383` keep their **values** — no value may change. Their explanatory prose describes the removed form
   and becomes false, so it **must** be corrected in the same commit; these three blocks are authorized scope (see §8 step 2):
   the `ROWS_PER_STATEMENT` comment block (`manager.py:182-189`, "The ``unnest`` form uses a fixed four array parameters per
   statement …"), `_bulk_insert`'s docstring (`:501-507`, "``INSERT ... SELECT ... FROM unnest(...)``", "a fixed four bind
   parameters") and `_bulk_upsert`'s docstring (`:522-528`, "Same ``unnest`` shape"). After the change the chunking rule is still
   `MAX_BIND_PARAMS // COLUMNS_PER_ROW` rows, but a statement binds **two** parameters whatever the row count — say that, keep
   every number byte-identical. Managed ceiling
   `PUBLICATION_ROWS_PER_WRITE = 8000` in `src/mkobi/workers/ingestion_batch_worker.py` is untouched; note the import-time
   coupling `ingestion_batch_worker.py:71-76` (`AssertionError` when `PUBLICATION_ROWS_PER_WRITE >=
   StorageManager.ROWS_PER_STATEMENT`) — changing the constant's value or meaning breaks worker import, not a test.
8. **Cardinality-refusal semantics preserved.** Two rows whose canonical `dims::text` collide inside one statement must still
   raise `CardinalityViolationError` ("cannot affect row a second time") and roll back the statement. Separate statements may
   still update an existing key. This is the contract Plan 72 (line 85) corrected; it is not softened.
9. **Return counts and `clear_old` unchanged.** `total += len(chunk)`; `save_aggregates` delete-then-insert and the
   empty-list + `clear_old=True` early path are outside the writer and untouched. `upsert_aggregate` (single-row path) untouched.

### 3.3 Constraints from the task's `architectural_decision`

No double encoding (never bind a stringified document as JSONB); declared record projection; exact conflict target with
metrics-only replacement; plain-insert path and `clear_old` equivalence; no user value in SQL text/identifiers; SQLAlchemy Core
composition and transaction ownership stay at their current boundaries. No schema/grain change, no index removal, no staging
table, no COPY, no caching guard, no parallel writes, no raised limits/deadlines, no per-chunk commit, no feature flag, no
parallel writer, no deduplication.

### 3.4 Required tests and what each must prove

| Test artifact | Must prove |
|---|---|
| **New cases in `tests/test_storage_set_based_write.py`** (authorized by R-180-a) | (a) *Outcome read-back:* write through the real writer, read back with SQL: stored `dims::text` equals the canonical expected text and every metric value equals the sent value for numeric, boolean, text, Unicode, quoted/escaped strings, nested mappings/lists and real JSON null; a double-encoded bind makes this case fail. **Passes on both forms by design — equivalence guard, not failing-before evidence.** (b) *Bind shape without SQL-text assertions:* capture the statement's `before_cursor_execute` parameters and assert it was executed with exactly **two positional** parameters of types UUID (dashboard) and JSONB (document), then prove the row bound from the payload actually bound: `len(json.loads(parameters[1])) <= StorageManager.ROWS_PER_STATEMENT`. Under asyncpg (`numeric_dollar` ⇒ positional dialect) the hook receives a **tuple** of **post-bind-processor** values with **no key names**, and `parameters[1]` is already the JSON **string** — so never assert dict keys and never take `len()` of the raw element (a character count, not a row count). **This is the only case that genuinely fails on today's `unnest` form,** which binds four arrays. (c) *Multi-chunk seam:* ≥16 384 general-storage rows and an 8 000 + 1 999 managed shape each emit `ceil(N / 16383)` / `ceil(N / 8000)` aggregate statements and persist exactly `N` rows. **Passes on both forms by design — equivalence guard.** (d) *Duplicate-in-one-document* raises `DBAPIError(CardinalityViolationError)` and writes nothing. **Passes on both forms by design — equivalence guard** (same PostgreSQL statement-level behaviour, different source projection). |
| `tests/test_storage_manager.py` (unchanged behaviour, must stay green) | `TestDimsCanonicalisation` (stored scalars are JSON strings, key-order independence, null vs `""`, ISO datetime), duplicate identity cases `IntegrityError`/`CardinalityViolationError`, and the source-text guard `test_conflict_target_is_identical_on_every_site` (`on_conflict_do_update` count == 2). A rewrite that adds a third conflict site or changes the target fails here — that is intended. |
| `tests/dashboard_packages/test_batch_publication.py` (existing) | 8 000-row ceiling, ceiling-aligned and uneven-tail splits `[2000,2000,2000,1999,2000] → [8000,1999]`, residual flush at graph change, late multi-graph publication failure leaves prior revision/data/options intact. |
| `tests/test_repositories.py:1328` | Only if genuinely broken by the change (permitted, not authorized as scope creep): bulk insert still refuses to bypass canonicalisation. |

**Expected compiled statement (fixture: SQLAlchemy 2.0.50 + asyncpg 0.31.0).** This is documentation of the compiled shape, so the
implementor can compare what the ORM builds against what was designed; it is **not** the behavioural proof (R-180-b still
governs, and no test may assert the presence of `jsonb_to_recordset` text):

```
INSERT INTO aggregated_data (dashboard_id, graph_id, dims, metrics)
SELECT $1::UUID AS dashboard_id, anon_1.graph_id, anon_1.dims, anon_1.metrics
FROM jsonb_to_recordset($2::JSONB) AS anon_1(graph_id UUID, dims JSONB, metrics JSONB)
ON CONFLICT (dashboard_id, graph_id, ((dims)::text)) DO UPDATE SET metrics = excluded.metrics
```

Two parameters total. The `::UUID` and `::JSONB` casts are supplied by the bindparam types, not written into the statement. The
alias is `anon_1` (`anon_N` in general) — any shape assertion must not hard-code `r`. The `ON CONFLICT` target and the
`((dims)::text)` expression-index key are unchanged.

Failing-before evidence: **only (b) fails on the `unnest` form** — the two-positional-parameter assertion sees four array
parameters instead of one UUID plus one JSONB. (a) read-back, (c) multi-chunk and (d) duplicate-in-one-document **pass on both
forms by design**: they pin outcomes that must be *preserved*, so they are equivalence/regression guards, not failing-before
evidence, and no Validator may be asked to show them failing. Record the exact pre-change failure text of (b) in the task YAML.

### 3.5 Measurement protocol (mandatory, in this order)

1. **Pin baseline.** `git rev-parse HEAD`, Python/SQLAlchemy/asyncpg/PostgreSQL versions, container image tag.
2. **Owned sandbox.** `postgres:18-bookworm` (or the deployed tag), name `mkobi-180-bench-<token>`, label `mkobi.task=180`,
   loopback-only port, `--cpus 2 --memory 4g --memory-swap 4g`; **deployed schema via Alembic** (`alembic upgrade head`) with the
   seven `pg_indexes` definitions asserted; `fsync=on`, `synchronous_commit=on` asserted, never relaxed. **Never** `mkobi-test`,
   never a user dev container or volume.
3. **Harness.** New focused script under `.ai/tmp/180-managed-import-bind/` (gitignored), derived from `reproduce.py`: module
   `logging`, no `print`, JSON evidence beside it; `reproduce.py` untouched unless genuinely reused, then only `print`→`logging`.
   Two arms through **one real `AsyncSession`**, one atomic transaction per run: *arrays* (baseline statement byte-identical to
   today's `_write_set_based` SQL) and *document* (the **imported real `StorageManager._write_set_based`**). No framework, no
   extra arms, no other stages.
4. **Matched conditions.** Identical deterministic payload (SHA-256 digest recorded), same indexes/durability/resource limits,
   fresh database per repetition (recreate + `CHECKPOINT`, seed + `ANALYZE`), nothing else running; ambient load recorded.
   **Before the first sample, stop and remove any owned sandbox left by an earlier attempt** — `docker ps -a --filter
   label=mkobi.task=180` must list nothing of this task, otherwise a preparation container silently contends with the runs.
   **The final A/B measurement runs must execute on an uncontended host, after any preparation container is stopped.** Samples
   taken while preparing (schema build, seeding, index creation, harness bring-up) are **baseline orientation only** and must be
   re-measured inside the final matched run; never carry a preparation-phase sample into the ≥3 pairs or into the median.
5. **Matrices.** Empty and ~250 000 retained rows; **≥3 matched pairs per size**. Per pair the document median write wall time
   must be below the array median (consistent direction), and ≥20 % lower overall. Report every sample, per-run CPU (client
   `process_time` and container), memory peak, WAL bytes/row (no material amplification), commit seconds, row counts and a full
   row/value read-back equality check.
6. **Stop-and-report.** If the production driver path does not show ≥20 % median improvement, **do not land** the writer
   change: return IMPLEMENTATION_BLOCKED with full evidence, leave task 180 in `todo/`, and state that this is a correct,
   non-failing outcome.
7. **Teardown proof.** Remove container + anonymous volumes; show `docker ps -a` and `docker volume ls` filtered by
   `label=mkobi.task=180` empty. Paste commands and outputs into the task YAML.

### 3.6 Commands and gates

```powershell
.\Makefile.ps1 test-select tests/test_storage_set_based_write.py -q                                  # writer contract
.\Makefile.ps1 test-select tests/test_storage_manager.py tests/test_storage_set_based_write.py -q     # storage surface
.\Makefile.ps1 test-select tests/dashboard_packages/test_batch_publication.py -q                      # publication regressions
.\Makefile.ps1 lint ; .\Makefile.ps1 typecheck                                                        # backend gates
git status --porcelain ; git diff --cached --name-only                                                # immediately before commit
git add src/mkobi/data/storage/manager.py tests/test_storage_set_based_write.py   # explicit paths only
```

### 3.7 Acceptance mapping

| Criterion | Evidence artifact |
|---|---|
| 1 — read-back identical for canonical `dims::text` and every metric; canonicalisation, Unicode, nesting, JSON null; int/string-equivalent keys; no zero/empty substitution; isolation and blank-measure coverage | New §3.4(a) cases + `TestDimsCanonicalisation` and coverage suites green |
| 2 — APPEND metrics-only; plain insert; OVERWRITE/empty; duplicate and invalid data refuse atomically; late multi-graph failure keeps prior revision/data/options; cancellation/lease/generation and 8000/1999 checks pass | New §3.4(d) + existing `test_storage_manager.py`, `test_batch_publication.py` selections green |
| 3 — real writer at 8 000-row managed shape, uneven tail, general storage spanning the per-statement ceiling; no statement exceeds bounds; stored rows verified | New §3.4(b)/(c) (row bound derived from the captured JSON payload) + publication split cases |
| 4 — ≥3 matched actual-driver comparisons, empty and ~250 000 retained, ≥20 % lower median, per-pair direction, unchanged values, bounded memory, no WAL amplification, recorded versions/CPU/load, teardown proven — **or** IMPLEMENTATION_BLOCKED | `.ai/tmp/180-managed-import-bind/*.json` + task YAML measurement block |
| 5 — meaningful regressions, backend lint/typecheck, user services and unrelated dirty files untouched, benchmark output uses logging | §3.6 runs + `git status` evidence + no `print` in the harness |

## 4. Task 181 — a fresh managed admission after a terminal batch

### 4.1 Objective and dependencies

After batch A reaches a terminal status in a lane that survives dialog close/reopen
(`useManagedBatchLane.ts` keys the controller by actor/session/dashboard), choosing file B calls `setFiles` → `applyDraft`,
which changes only `draft` and `phase`; `state.batchId` still holds A, so `runAdmission` (`:1631`) rejects B's own create id
with `'The create response names another batch.'`, sends no member PUT and no finalize, leaves the server batch admitting, and
renders A's completed outcome. The fix is a **missing attempt-lifetime transition**, not removal of the mismatch guard;
dependency 177 is accepted and verified complete.

### 4.2 The transition seam (single named function)

One private function (suggested `retireSettledAttempt()`; name is the implementor's choice but must be **one symbol**, placed
beside `settleTerminal`/`beginOperation` and documented as the attempt-lifetime boundary). Idempotent, synchronous, publishes
nothing by itself, called from exactly two places in this batch:
- `applyDraft` — at the top, only when `members.length > 0`, so a new draft is never presented as the old batch's success
  (`ManagedBatchUploadModal.tsx:226` renders `snapshot.view !== null`);
- `start` — after the admission refusals and before `beginOperation`, so an explicit new admission retires an attempt even when
  a caller outside React starts again with the unchanged old draft.
The later `clearData` follow-up adds the third call site and nothing else (§7).

**Tech Lead ruling Q1 (2026-11-28) — confirmed as planned.** Both call sites stay. Basis: task 181
`architectural_decision.state` — "A new draft must not be presented as the old batch's success" — and the prior-outcome
transcript is host-owned, so nothing the host owns is lost when the lane's own terminal `view` is retired. An existing test that
encodes A's view remaining over a new draft may be corrected, must be itemised in the returned evidence, and **no
outcome/refusal assertion may be weakened.**

### 4.3 Precondition predicate (all terms required — scope of record)

Four groups, all required:

| Group | Terms |
|---|---|
| definitively terminal | `state.view !== null && state.view.ok === true && isBatchTerminal(state.view.status)` |
| settled | `(state.phase === 'idle' \|\| state.phase === 'draft')` && `!admission.intentsFrozen` && `admission.ambiguous === null` |
| no in-flight operation | `state.inFlight === null` && `observation.readOperationId === null` |
| current authority | `isAuthorityCurrent() && !state.disposed && !state.revoked` |

`isBatchTerminal` is `BATCH_CODES[...].terminal`, so **`AWAITING_CONFIRMATION` is not terminal** and is refused; a legacy
`retryable` flag never authorises discarding it. When any term fails the function returns without touching state — the existing
refusal path stays exactly as it is (no new refusal kind, no new message).

**Known permanence — `admission.intentsFrozen`.** `intentsFrozen` is set once (`:1664`) and is **never** cleared, so a lane whose
intent persistence broke can never satisfy the predicate and never retires an attempt. That is a truthful, documented refusal,
**not a silent no-op**: the same lane cannot persist B's intent either (`recordIntent`, `:1302-1315` fails identically) and `start`
fails at `:1638-1639` for the same reason. It must stay that way — clearing `intentsFrozen` to "unlock" a new attempt would delete
unreconciled intent, which is exactly what the task forbids. §4.6 case 6 pins it.

**Tech Lead ruling Q2 (2026-11-28).** `!admission.intentsFrozen` **is** the task's "no unresolved dispatched write" condition and
stays. `observation.token === 0` is **removed**: it is a fencing artifact, not a settledness signal, and it would open a
silent-no-op path in which the defect survives. Two compensating requirements are therefore binding:
(a) when the predicate passes, the seam calls **`endObservation()` unconditionally** before clearing the other observation
fields, so the token is zeroed, the timer cancelled and an A-owned read aborted;
(b) §4.6 case 1 additionally asserts that immediately after `setFiles([b])` — before `start` — the published `view` is no longer
A's. That assertion is what makes a silent no-op fail the suite.

### 4.4 Reset vs preserve (from audit §3.2)

**Reset (attempt-scoped).** `LaneState`: `batchId → null`, `view → null`, `fault → null`, `overlap → null`,
`indexedDates → empty`, `progress → empty`, `transfer → empty` (start re-seeds via `seedLedger`). `draft` and `phase` are left
to the caller (`applyDraft` assigns both; `start` keeps them). `AdmissionState`: `loadDecisions → new empty map` — required,
because the key is `"<generation>:<warningRevision>"` and a new batch restarts at generation 1, so a reused decision would let
B skip the mandatory Load confirmation. `ObservationState`: reuse **`endObservation()`**, called **unconditionally** whenever
the §4.3 predicate passes (sets `token = 0`, cancels `observation.timer`, drops `foreground`, aborts the read that still owns
`state.operationId`); only then clear `pollArmed → false`,
`reads → 0`, `startedAt → null`, `windowMs → null`, `retries → 0`, `stop → null`, `signal → null`, `uncertain → null`.
**Correction (r2) on `uncertain`:** the earlier justification — that it is reachable "only because `ambiguous === null` was
required" — is **false**. `beginUncertainWrite`/`afterUncertainWrite` (`:2247-2262`) arm `observation.uncertain` with
`admission.ambiguous === null`. Clearing it at the seam is still correct, for the real reason: after `batchId → null` every read
refuses `zero_owner` (`:1883`, `:1896`) and `loadAmbiguity()` (`:1579-1581`) no longer feeds `resolveOverlapReport`
(`:1240-1244`), so B starts from an unwarped overlap computation. It must never be cleared **as a way to unlock** or instead of
a reconciliation.

**Preserve.** `epoch` and `operationId` (monotonic fences, never reset to zero — `publish()` and `beginOperation` own them);
`observation.sequence` (monotonic run counter; the next run increments it, `endObservation` already zeroes only `token`);
`observation.visible` (host announce, not attempt state); `admission.spentClearTokens` (lane-lifetime per its own doc comment);
`disposed`, `revoked`, `abort`/`abortSignal`/`inFlight` (owned by `beginOperation`/`abortInFlight`); `admission.startedAt`
(already attempt-scoped by `start`'s `.finally`, and it is the live budget window — the seam must not clear it);
`admission.ambiguous` (never cleared — unknown intent stays until reconciled); `admission.intentsFrozen` (set once at `:1664`,
never cleared — see §4.3, a frozen lane can never retire an attempt and that refusal is truthful).
The admission window is `startedAt: { at } | null` (`:786`) and nothing else: `AdmissionState` is exactly
`{ startedAt, ambiguous, intentsFrozen, loadDecisions, spentClearTokens }` (`:779-803`) — **there is no `admission.amount` field**
and none may be introduced; treat any such reference as a transcription error.
New batch id/generation/view/fault/ledger are then **produced by B's own create/member/finalize responses**, not copied.

### 4.5 Late-response and timer isolation

Because `endObservation` zeroes `observation.token` before any A-owned continuation can match, a pending A timer or in-flight
A `getStatus` resolution finds `token !== current` (or `delay === null`) and publishes nothing; `publishResponse` (`:1222`) and
the read continuation's `observation.token !== token` guard (`:2126`) already drop stale answers, and `state.operationId` has
advanced, so A's `finishOperation` is a no-op. A's `settleTerminal` cannot empty B's `progress`, and A's completion never
rewrites B's persisted intent (`readBatchWriteIntent`).

### 4.6 Required tests

**New file `frontend/src/features/upload/model/__tests__/managedBatchController.repeatedAdmission.test.ts`** (does not exist
today; model the harness on `managedBatchAdmission.test.ts` — real `createManagedBatchController`, fake `ManagedBatchApiPort`,
injected clock, `sessionStorage`; no React, no wall clock, no real timers):

| Case | Must prove |
|---|---|
| 1. A → terminal → `setFiles([b])` → `start` | **Failing before / passing after.** Before: `start` rejects with `invalid_response` / `'The create response names another batch.'`, zero PUT, zero finalize, and `snapshot.view` still A's. After: immediately after `setFiles([b])` and **before** `start`, the published `view` is no longer A's (Q2(b): a silent no-op fails here); then `create` once for B, B's own member PUTs in ordinal order, one finalize with B's id; the recorded call log contains **no** A batch id, member ids or file/date evidence; the published snapshot shows B (or nothing), never A's result. |
| 2. Guard both directions (R-181-c) | (a) a new id is accepted after a terminal settled attempt (case 1); (b) a status read naming a foreign batch id is still refused with `'The response names another batch.'` (site `:1228`) and a finalize response naming a foreign id is refused (`:2639`), with B's intent preserved. |
| 3. Terminal variants | New admission succeeds after `COMPLETED`, `FAILED`, `CANCELLED`, `EXPIRED` (parameterised). `AWAITING_CONFIRMATION` is refused with the pre-existing refusal and `batchId`/`view`/intent unchanged. |
| 4. Late A response/timer | After B is admitted, resolve A's deferred read/timer: B's `batchId`, `view` and persisted intent are unchanged; no extra create/PUT/finalize; no B state cleared. |
| 5. Budget and single-send | A's admission window long spent, B's `start` still succeeds (fresh bounded window from B's own dispatch); two concurrent `start` calls send exactly one create. |
| 6. Preserved lane state | A clear token spent in A is still refused in B; `setVisible(false)` then a new attempt keeps `observation.visible === false` (no poll); `epoch`/`operationId`/`observation.sequence` strictly increase across the transition and never restart at 0; `disposed`/`revoked` lanes refuse the transition; **a lane whose `intentsFrozen` is set refuses the transition *and* refuses `start` for the same persistence failure** — the refusal is explicit, and no state is silently discarded (§4.3). |
| 7. Load decisions | A records a decision for `<generation>:<warningRevision>`; B reports the same tuple → B still owes a fresh explicit Load (no silently reused decision). |
| 8. Lost/failed create after retirement (YAML criterion 3) | After A is retired, B's `create` is lost (no response) or definitively refused: `admission.ambiguous === 'create'` (or the definite refusal kind), `state.view === null` — never A's view, never A's status/result — zero member PUT, zero finalize, B's written intent still in `sessionStorage`, and **no automatic replay**; a later explicit `start` sends exactly one create. The completed batch A must never be rendered as the outcome of B's failed attempt. |

**Mandatory** rendered case in `frontend/src/features/dashboards/__tests__/managedDashboardActions.test.tsx` (reuse the existing
composition case at `:998`): Start → terminal → new files → Start proves the normal user path. This is YAML acceptance criterion 4
("A rendered Start -> terminal -> new files -> Start flow proves the normal user path") and is **not optional** — no ruling in
this plan downgrades it. `upload-ui.md` is **not** edited by the Implementor (separate docs commit, §8); an existing assertion that
encodes the defect (A's view/result over a new draft) may be corrected and must be itemised, but no outcome/refusal assertion may
be weakened.

### 4.7 Commands and gates

```powershell
.\Makefile.ps1 fe-test-fast src/features/upload/model/__tests__/managedBatchController.repeatedAdmission.test.ts   # pre-fix, then post-fix
.\Makefile.ps1 fe-test-fast src/features/upload/model/__tests__/managedBatchAdmission.test.ts src/features/upload/model/__tests__/useManagedBatchController.test.ts src/features/upload/model/__tests__/managedBatchOverlapAndStop.test.ts src/features/upload/model/__tests__/managedBatchClear.test.ts src/features/upload/model/__tests__/managedBatchObservation.test.ts
.\Makefile.ps1 fe-test-fast src/features/dashboards/__tests__/managedDashboardActions.test.tsx                 # mandatory rendered case (criterion 4)
npm --prefix frontend exec tsc -b
.\Makefile.ps1 fe-lint
```

### 4.8 Acceptance mapping

| Criterion | Evidence artifact |
|---|---|
| 1 — A completes, B starts without reload: exactly one create, B's own PUTs, one finalize, no A ids/evidence; overlap still gated by the explicit Load; prior data survives any refusal | Cases 1 and 7 + existing overlap/confirm suites green |
| 2 — eligible admissions after completed/failed/cancelled/expired with a fresh bounded clock and unchanged scope; active/awaiting/unresolved/revoked/in-flight refused preserving intent; mismatched ids still rejected | Cases 2, 3, 5, 6 |
| 3 — a late A response/timer cannot change or clear B; lost/failed create truthful, never replayed, never shown as A's completion; double Start single-send; Strict Mode lifecycle safe | Cases 4, 5, **8** + `useManagedBatchController.test.ts` green |
| 4 — failing-before/passing-after sequential regression on real controller logic; rendered Start → terminal → new files → Start; focused tests, lint, typecheck | Case 1 pre/post evidence recorded in the task YAML + **mandatory** rendered case in `managedDashboardActions.test.tsx` (§4.6) + §4.7 |

## 5. Risk register

| Finding | Disposition | Ruling / handling |
|---|---|---|
| **R-180-a** tests pinning the writer are missing from the task's `files` | **In scope** | Roadmap authorizes `tests/test_storage_set_based_write.py`; `test_repositories.py` only if genuinely broken; keep exactly two `on_conflict_do_update`; source guard at `test_storage_manager.py:755-779` is brittle but stays untouched. |
| **R-180-b** JSON form must be outcome-pinned | **In scope** | §3.4 proves read-back/conflict/rollback/ceilings; no `jsonb_to_recordset` text assertions; existing outcome tests not weakened. |
| **R-180-c** no frontend typecheck script | **Advisory / deferred (FU-2)** | Use `npm --prefix frontend exec tsc -b` + `fe-lint`; no `package.json` change in these tasks. |
| **R-180-d** benchmark harness prints | **In scope (harness only)** | New `.ai/tmp/180-managed-import-bind/` script uses `logging`; `reproduce.py` untouched unless reused, then print→logging only; never committed. |
| **R-181-a** post-`clearData` path has the same stale identity | **Closed, not deferred (FU-1)** | No code change was needed: `runClear` leaves `view`/`batchId` intact, so the next draft selection or `start` retires the settled attempt through the 181 seam. Do not add a `clearData` call site. Only an ambiguous/unresolved clear keeps the old identity, and that is already refused truthfully. |
| **R-181-b** `docs/07-frontend/upload-ui.md:358-362` describes intended, not current, behaviour | **In scope, docs phase** | Corrected by docs-specialist in a separate commit (§8) after the batch Validator. |
| **R-181-c** the mismatch guard is untested | **In scope** | New regression file pins it both directions (§4.6 case 2). |
| **R-181-d** no standalone frontend typecheck script | **Advisory / deferred (FU-2)** | Same as R-180-c. |
| **R-env-a** brief/`AGENTS.md` still call the project Django | **Advisory, out of batch (FU-3)** | Stack is FastAPI + SQLAlchemy 2 async + Alembic; noted only, no edit here. |

Additional execution risks: (i) HEAD moves under the Implementors — §1 working-tree discipline; (ii) 180's benchmark contends
with the running dev/test stacks — the sandbox is loopback-only and the comparison is A/B, so ambient load is recorded, not
assumed away; (iii) 181's reset could be too eager — the §4.3 predicate plus §4.6 cases 3/6; (iv) an existing test could encode
the stale-view defect — corrections allowed, must be itemised.

## 6. Verification matrix

| Task | Command | Passing evidence | Mandatory |
|---|---|---|---|
| 180 | `.\Makefile.ps1 test-select tests/test_storage_set_based_write.py -q` | all cases green incl. new (§3.4) | yes |
| 180 | `.\Makefile.ps1 test-select tests/test_storage_manager.py tests/test_storage_set_based_write.py -q` | all green; source guard unchanged | yes |
| 180 | `.\Makefile.ps1 test-select tests/dashboard_packages/test_batch_publication.py -q` | all green | yes |
| 180 | `.\Makefile.ps1 lint` / `.\Makefile.ps1 typecheck` | `All checks passed!` / `Success: no issues found` | yes |
| 180 | sandbox measurement run (§3.5) | JSON evidence + ≥20 % median or IMPLEMENTATION_BLOCKED | yes |
| 180 | `git status --porcelain`; `docker ps -a --filter label=mkobi.task=180` | only intended files; sandbox gone | yes |
| 181 | `.\Makefile.ps1 fe-test-fast src/features/upload/model/__tests__/managedBatchController.repeatedAdmission.test.ts` | fails before, green after | yes |
| 181 | `.\Makefile.ps1 fe-test-fast <the five model suites>` | green, no weakened assertions | yes |
| 181 | `.\Makefile.ps1 fe-test-fast src/features/dashboards/__tests__/managedDashboardActions.test.tsx` | green incl. the rendered Start → terminal → new files → Start case (criterion 4) | yes |
| 181 | `npm --prefix frontend exec tsc -b` + `.\Makefile.ps1 fe-lint` | exit 0 | yes |
| batch | `npm --prefix frontend run build` | build passes | optional (batch close) |

## 7. Deferred follow-ups

| ID | Item | Why deferred | Exact anchors |
|---|---|---|---|
| **FU-1** | ~~Retire attempt identity after a confirmed `clearData`~~ **CLOSED 2026-11-29 — no code change needed.** The reset path is already covered: `runClear` leaves `state.view`/`state.batchId` intact (`finishOperation`, `:1282-1288`, touches neither), so the prior attempt is still a settled terminal attempt and the next draft selection or `start` retires it through `retireSettledAttempt()`. The one remaining case is an **ambiguous/unresolved clear**, which the predicate already refuses truthfully (`admission.ambiguous === null` required) rather than silently starting. | The original ruling assumed `clearData` was the only seam that could retire the attempt; task 181's `applyDraft`/`start` seams in fact reach it first. | `useManagedBatchController.ts` `clearData` (`:2813`), `runClear` completion (`:2882-2886`), `finishOperation` (`:1282-1288`); doc corrected in `docs/07-frontend/upload-ui.md`. |
| **FU-9** | Two untested edges of the attempt-lifetime seam found after acceptance. (a) `applyDraft` is reached from four call sites, so editing the draft after a terminal batch (removing or reordering a member) retires that batch's outcome view — consistent with "a new draft is never the old batch's success", but unrecorded and untested. (b) A lane whose `intentsFrozen` latched permanently cannot retire an attempt, while the modal still offers Start; pressing it dispatches a create and then fails with `'The create response names another batch.'` rather than a reason that names the real cause. | Both are truthful refusals, not data loss, and neither is reachable without an already-degraded lane; changing Start availability is a UI task of its own. Pinned by a test only if (a) is to stay intended behaviour. | `useManagedBatchController.ts` `applyDraft` (`:1491`), `removeDraftMember`/`reorderDraftMembers` (`:1518`, `:1532`), `intentsFrozen` (`:1196`), `ManagedBatchUploadModal.tsx` `startEnabled` (`:203-212`). |
| **FU-2** | Add a documented standalone frontend typecheck script (`tsc -b`) or a Makefile target. | R-180-c / R-181-d advisory; adding a `package.json` script inside these tasks would widen their surface. | `frontend/package.json` scripts block; `.ai/context/commands.md` quality-gate table. |
| **FU-3** | Correct the stale "Django" framing of the repository. | R-env-a advisory, outside both tasks. | `AGENTS.md` rule 11; external briefs. |
| **FU-4** | Harden the two remaining unguarded mutation points the batch Validator found: `markClearUncertain`/`markFinalizeUncertain` mutate `admission.ambiguous` without an ownership fence, and `stopTransfer` leaves a window where `state.inFlight === null` while a transfer continuation is still live. | **Unreachable today**, so not a defect in this batch: retirement requires `inFlight === null` and those paths are only entered from an owned operation. Recorded because the reasoning is what makes it safe, and a future change to the fencing could quietly make it reachable. | `useManagedBatchController.ts` `markClearUncertain`/`markFinalizeUncertain` and `stopTransfer`. |
| **FU-5** | Make `operationId` / `observation.sequence` monotonicity observable so it can be asserted instead of argued structurally. | The batch Validator confirmed `ManagedBatchSnapshot` cannot express it; plan §4.6 case 6's strict-increase claim is therefore structural only. Exposing it would change the public snapshot contract, which is out of scope here. | `ManagedBatchSnapshot` type and its projection. |
| **FU-6** | Split `docs/99-reference/agent-verification-playbook.md` (995 lines after this batch's 5-line addition; soft threshold 800, hard limit 1000). | Pre-existing size problem that this batch pushed within 5 lines of the hard limit; a split is an editorial decision, not a task deliverable. | `docs/99-reference/agent-verification-playbook.md`. |
| **FU-7** | Correct `docs/99-reference/api-capability-inventory.md` → *Test-Module Counts* (says 95 root / 44 `dashboard_packages`; actual 96 / 53) and the pre-existing key-sort wording in `docs/09-database/indexes.md` that `SPEC.md`/`schema-processing.md` have already narrowed. | Pre-existing documentation drift, unrelated to 180/181; fixing it would turn a scoped docs commit into an unrelated factual audit. Reported per the "unrelated defects separately" rule. | `docs/99-reference/api-capability-inventory.md:428-436`, `docs/09-database/indexes.md`. |
| — | Benchmark harness | Not a follow-up: permanently gitignored, no framework, no committed CLI. | `.ai/tmp/180-managed-import-bind/` |

## 8. Agent sequence

1. **Implementor — 180.** Implement §3.2; add §3.4 tests; run §3.5 on an owned sandbox; run §3.6. If the improvement does
   not reproduce, return IMPLEMENTATION_BLOCKED with evidence and land nothing. Commit only `manager.py` and
   `tests/test_storage_set_based_write.py` (+ `tests/test_storage_manager.py` if a case genuinely belongs there), explicit paths.
2. **Validator checkpoint — 180 (high-risk production write path).** Check: diff confined to `_write_set_based`, its own
   docstring/comment, **and** the three stale blocks §3.2.7 explicitly authorizes — `ROWS_PER_STATEMENT`'s comment
   (`manager.py:182-189`), `_bulk_insert`'s docstring (`:501-507`) and `_bulk_upsert`'s docstring (`:522-528`), which describe
   the removed `unnest` form and **must be permitted to change** while every constant value stays byte-identical;
   `ROWS_PER_STATEMENT`/`MAX_BIND_PARAMS`/`COLUMNS_PER_ROW` values unchanged, `ingestion_batch_worker.py`
   untouched; exactly two `on_conflict_do_update` sites with a byte-identical conflict target; metrics-only `set_`;
   `on_conflict=false` path present; `_canonicalize_dims` still a Python call in the chunk loop; exactly two bound parameters
   per statement — asserted as a positional UUID + JSONB pair with the row bound derived from `json.loads(parameters[1])`, never
   from dict keys or a character count — and no value in SQL text; a typed `column()` projection, no string-name
   `table_valued(...)`, no `text()` fragment; **only** the two-parameter test is required to fail on the `unnest` form — the
   read-back, multi-chunk and duplicate-refusal cases pass in both forms by design and are equivalence guards, so do not require
   them to fail; the measurement matches §3.5 point by point (protocol completeness, final runs uncontended and re-measured
   after any preparation container is stopped, honest numbers, teardown proof, no `print`, nothing committed from `.ai/tmp` or
   `reproduce.py`); commit hygiene (no `managedDashboardPdfPlan.test.ts`, no `.opencode/**`, no `.ai/plans/**`, no `-A`).
3. **Implementor — 181.** Implement §4.2–4.5; add §4.6 tests (cases 1–8 plus the **mandatory** rendered case) and record the
   pre-fix failure; run §4.7; commit only `useManagedBatchController.ts`, the new test file and
   `managedDashboardActions.test.tsx` (required by criterion 4), explicit paths.
4. **Validator — batch.** Check: 181's predicate contains every §4.3 term and nothing weaker, and **has no `observation.token`
   term** (Q2); the seam calls **`endObservation()` unconditionally** when the predicate passes, before the other observation
   fields are cleared (Q2); reset/preserve lists match §4.4 (no fence reset, `spentClearTokens` intact, `visible` intact,
   `ambiguous`/`intentsFrozen` never cleared as unlock, no invented `admission.amount`); `AWAITING_CONFIRMATION` still refused;
   a frozen-intent lane refuses the transition explicitly rather than silently (§4.3); the guard is pinned both directions and
   still present at all five sites; §4.6 case 1 asserts the post-`setFiles` view retirement; §4.6 case 8 pins criterion 3's
   lost/failed create (never A's view, no replay, intent retained); the **mandatory** rendered criterion-4 case is present and
   green and `upload-ui.md` is untouched by the Implementor; `clearData`
   untouched; two clean single-concern commits; all §6 gates green; FU-1/FU-2/FU-3 recorded.
5. **docs-specialist.** Update `docs/07-frontend/upload-ui.md` (§"Terminal status re-enables what is allowed", `:358-362`) with
   the attempt-lifetime rule: a prior attempt's batch id/view/ledger/read budget are retired only on a definitively terminal,
   settled, non-ambiguous attempt under current authority; a new draft is never presented as the previous batch's outcome; ~~the
   reset path is not yet covered (FU-1)~~ **corrected 2026-11-29: the reset path is covered by the same rule, because `runClear`
   leaves the attempt settled and the next draft/Start retires it (FU-1 closed).** Verify-not-rewrite every other doc.
6. **Implementor — docs commit.** Commit the doc change separately, explicit path, no code mixed in.

Codex then performs the external G-IMPORT-PERF and G-BATCH-CONTROLS verification; no agent in this batch may claim either.

## 9. Revision log

| Rev | Date | Change | Signature |
|---|---|---|---|
| r0 | 2026-11-28 | Initial roadmap (batch 180 → 181), including the four open scope questions put to the Tech Lead. | `planner` |
| r1 | 2026-11-28 | Q1 confirmed: seam fires in `applyDraft` (+ `start`), host transcript preserved, defective-view tests may be corrected but never weakened (§4.2). Q2 applied: `observation.token === 0` removed from the §4.3 predicate, `!admission.intentsFrozen` retained as "no unresolved dispatched write", predicate restated as the four-group scope of record with compensating requirements — unconditional `endObservation()` (§4.4) and the post-`setFiles([b])` view-retirement assertion (§4.6 case 1); batch Validator checklist extended (§8 step 4). No other section changed. | `planner` |
| r2 | 2026-11-28 | Validator `PLAN_ACCEPTED_WITH_CHANGES` applied (`.ai/tmp/validate-plan-63-b.md`). §3.2.4: typed `column(...)` projection replaces string names (which raise `CompileError: Can't generate DDL for NullType()` on SQLAlchemy 2.0.50), `render_derived` documented as a chained `TableValuedAlias` method, alias `anon_N`, `text()` fragment recorded as non-equivalent and rejected. §3.2.3/§3.2.5: casts come from the bindparam types (`$1::UUID`, `$2::JSONB`), `select_from` arrangement stated, postgresql-`insert` requirement recorded. §3.4: expected compiled SQL added as a shape fixture. §3.4(b)/§8.2: parameter capture corrected to the positional two-tuple of post-processor values with a `json.loads` row bound, and failing-before narrowed to that case alone (read-back/multi-chunk/duplicate cases are equivalence guards). §3.2.7/§8.2: the three stale `unnest` comments/docstrings (`manager.py:182-189`, `:501-507`, `:522-528`) authorized, values still frozen. §4.6/§4.7/§4.8/§6/§8: rendered Start → terminal → new files → Start made mandatory (criterion 4), new case 8 for criterion 3's lost/failed create, `upload-ui.md` still out of Implementor scope. §4.4: `uncertain` rationale corrected (`beginUncertainWrite`/`afterUncertainWrite`, `:2247-2262`), and the non-existent `admission.amount` explicitly ruled out. §4.3/§4.4/§4.6 case 6/§8.4: `intentsFrozen` permanence and its truthful refusal recorded. §3.5: final runs uncontended and re-measured after preparation containers are stopped. §1: working-tree snapshot refreshed at `3d4da7b4` (volatile `.opencode/opencode.jsonc`, untracked plan file). No task YAML, source or test was changed. | `planner` |
| r3 | 2026-11-28 | Batch closed. §2 statuses set to `done` with commit hashes; FU-4…FU-7 added to §7 from the batch Validator and docs review. Final ladder: `5a48a014` (180 writer), `0c9214a6` (worker comment), `197bea82` (181 seam + tests + rendered flow), `b6a715bc` (loader comment), `a8a2266f` (per-document chunk bound), `c7062f5b` (headless `start`-site test), `525dab0f` (docs). Both task YAMLs moved byte-identical to `done/` and verified with the bundled helper. No acceptance criterion left unproven except the two structural-only claims recorded as FU-5. | Tech Lead |
| r4 | 2026-11-29 | Post-close correction from a late, stale review of this plan. **FU-1 closed with no code change:** `runClear` leaves `state.view`/`state.batchId` intact (`finishOperation`, `:1282-1288`), so the prior attempt is still settled and the 181 `applyDraft`/`start` seams retire it before the new admission; only an ambiguous/unresolved clear keeps the old identity, and that is already refused by `admission.ambiguous === null`. Risk row R-181-a and §8 step 5 corrected to match; `docs/07-frontend/upload-ui.md` rewritten accordingly. **FU-9 added** for two untested edges: draft edits after a terminal batch retire its outcome view (four `applyDraft` call sites), and a permanently `intentsFrozen` lane still offers Start and then fails with a batch-id message. No source or test changed. | Tech Lead |
