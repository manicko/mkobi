# 386 — Publication path: Phase C validation and one decision (PERF-02)

- **Task:** `386` — audit, research, decide and apply the publication phase's dominant term.
- **Phase:** C only. This file is the Phase C deliverable. No source, test, migration or documentation file was edited; nothing was run against the stack.
- **Repo:** `C:\py_dev\mkobi\.worktrees\neon-pixel`, HEAD `6e29a202`, plus the three untracked lane reports. Phase A measured at `5a6fafe7`.
- **Inputs validated rather than accepted:** `.ai/research/386-publication-architecture.md` (Phase A), `.ai/research/386-publication-research/lane-{1,2,3}.md` (Phase B), `.ai/tasks/todo/386-re-derive-publication-dominant-term.yaml`, `.ai/plans/97-publication-capacity-and-test-environment.md`, and the retained Phase A captures under `.ai/tmp/386/` (`run1-result.json`, `run1.jsonl`, `clone_diag.sql`, `clone-diag.out`, `phase-a-b-tree-checks.log`, `run_import.ps1`).
- **Standing.** Phase A and the three lanes are treated as claim sets. A report is a claim; a measurement is evidence; the code is the source of truth. Every shared-surface claim below is resolved by reading the symbol named, not by citing a report.

**Evidence labels.** **[M]** measured (Phase A's retained capture, or a lane's in-process benchmark). **[D]** derived by arithmetic, with the arithmetic shown. **[C]** read from source, test or documentation in this tree. **[U]** unavailable without running the stack, which this phase does not do.

---

## 0. Ruling in one page

1. **Phase A's split is real and its three terms are correctly identified; its ranking and two of its attributions are not.** Within `store_ms` the work is split three ways — staging + record construction ≈ 37 %, Python write-side passes ≈ 29 %, DB round trip ≈ 29 % — and the reconciliation closes. But the *largest removable object is not the GIN*: it is per-row Python object construction on the publication record path (≈ 14–28 % of `store_ms`), followed by two write-side passes that are a provably dead lookup and a duplicated canonicalisation.
2. **The GIN may not be touched in this task, and that is a decision, not a deferral by convenience.** All three lanes independently reached the same conclusion from the code: none of the gates `386` names can detect a GIN regression, because the presence predicate is never issued for a package-bound dashboard (`data_service.py:702`, `dashboard_service.py:879`) and the T2 protocol carries no vocabulary-silent filter. The gate that must exist is specified in §4. It does not exist, so the candidate is outside the licence.
3. **The licensed scope for Phase D is four mechanism-level, exactness-preserving changes** (§5): the dead additive-key render, the per-row additive check re-implemented without a Pydantic re-parse, the per-row Pydantic record on the publication read path, and a one-slot staging/flush pipeline. Each carries its own oracle and its own rollback condition. Nothing in `alembic/`, no index, no conflict-key change, no resource, and no change to `atomicity`, `idempotency`, `completeness`, `exactness` or the `APPEND` additive semantics is licensed.
4. **A `no-go` is not warranted now, but its pre-condition is not yet met either.** Two of the four licensed changes are smaller than the best run-to-run spread this repository has ever recorded on this workload (8.1 % on publication, 8.6 % on T1 at `df0d98c9`), and Phase A's own spread (98.84 % on `store_ms`) is unusable because the host was contended. Phase D's first act is therefore not a code change but the re-establishment of an admissible baseline and spread in one exclusive host window. If that window is not granted, or the re-established spread does not fall below the smallest licensed effect, the licensed scope collapses to ∅ and the `no-go` clause in §5.4 applies verbatim.
5. **Two register rows are owed and are drafted verbatim in §6** — D1 (the closure-and-reopening rule) for `## Capacity and admission` and D2 (the test-harness-ceiling relationship to `PERF-R3`) for `## Performance and single-pass processing`.

---

## 1. Agreements (high confidence)

A finding is high-confidence here only when **at least two lanes reached it independently and the code or Phase A's measured artefact supports it**. Every entry below was re-derived in this tree; where a lane's number is derived rather than measured, that is stated and a measured figure or a range is adopted in its place.

### Agreement table

| # | Finding | Lanes | Adopted effect | Basis of the figure |
|---|---|---|---|---|
| A1 | The publication is not dominated by one term; it splits staging ≈ 37 % / write-side Python ≈ 29 % / DB round trip ≈ 29 % | 1, 2, 3 | shares, not absolutes | **[M]** Phase A §6.3, three runs; shares stable to a few points |
| A2 | `_aggregate_key` renders a canonical key for every row of every chunk even when it can never be read | 1, 2, 3 | **7.93 %** of `store_ms` | **[M]** `key_ms = 19,008.5` of `239,810.7` |
| A3 | `dims` is canonicalised and re-serialised up to three times per row | 1, 2, 3 | 18.88 % (5.90 + 7.93 + 5.05); after A2, **2.7–3.6 %** remains collapsible | **[M]** Phase A spans; **[D]** the residual |
| A4 | The publication record builds 7–9 Pydantic models per row | 1, 2, 3 | **14–28 %** of `store_ms` | **[M]** microbench ratios ×1.686 bridge; **[D]** closure; range because the decode/construction split is unmeasured (§2, D-4) |
| A5 | `validate_additive_metrics` re-parses the whole coverage object with Pydantic on every incoming row | 1, 2, 3 | **9.0–9.7 %** of `store_ms` | **[M]** `addval_ms = 23,192.8`; microbench 15.0–20.8× |
| A6 | **No gate `386` names can detect a GIN regression** | 1, 2, 3 | — | **[C]** `data_service.py:702`, `dashboard_service.py:879`, `effective_filters.py:361-372` |
| A7 | Phase A's "0.55 × 0.79 ≈ 43 %" double-counts; the ceiling is `0.546 × execute_share` | 1, 2, 3 | ≤ **11.8 %** (not 43 %, not 15.9 %) | **[D]** corrected below |
| A8 | A digest or surrogate conflict key is forbidden | 1, 2, 3 | rejected | **[C]** `D3`, `PERF-R2`, DP-103 injectivity rule |
| A9 | Two tests outside the named gates pin the GIN by name and would go red | 1, 2, 3 | — | **[C]** `tests/test_filter_values_consistency.py:1416`, `tests/dashboard_packages/test_audience_index_migration.py:274-280` |
| A10 | The Parquet staging boundary is not removable (confirmation contract + memory ceiling) | 2, 3 | — | **[C]** `publish_prepared` takes `prepared`/`staging` as durable inputs; 512 MiB ceiling |

### 1.1 The three "obvious" findings, checked against the code

The reports converge on three findings that a reviewer will be tempted to accept on sight. Each was verified at its call site.

**The dead key render (A2).** `StorageManager._write_set_based` calls `_merge_additive_chunk` per chunk (`manager.py:881-884`); the method validates every row, builds `probe`, reads `existing` only if `probe` is non-empty, and then calls `self._aggregate_key(aggregate)` **unconditionally** at `manager.py:1001`. `_aggregate_key` (`manager.py:1010-1016`) is `json.dumps(_canonicalize_dims(...), sort_keys=True)`. When `existing == {}` the lookup at `:1001` cannot return anything but `None`, so the render and the `{**aggregate, "metrics": metrics}` copy at `:1007` are provably dead. The measured span is `key_ms = 19,008.5` of `store_ms = 239,810.7` = **7.93 %** [M].

*Precision correction the reports blur.* The guard must be keyed on **`not existing`**, not on "the probe was skipped", and not on `graphs_empty_at_start`. `existing` is empty in two different situations: the probe was skipped (every graph in `graphs_empty_at_start`) *and* the probe ran and matched nothing. The corpus hits the first; a first-time APPEND into a partially-empty graph hits the second. `existing` being empty is the only condition under which the lookup is a no-op, and it is the condition the guard must test. Lane 2 states it correctly; lane 3 states it as a consequence of the skipped probe and would be right by accident.

*Honesty qualification the reports state and Phase D must repeat.* The saving is **100 % on a fresh dashboard and 0 % on an APPEND that matches stored rows**. The accepted protocol creates a fresh disposable dashboard per run, so the acceptance measurement is always the 100 % case. The effect on the product is bounded by how often a dashboard is loaded first, and the Phase D record must say so.

**The duplicated canonicalisation (A3).** Three call sites canonicalise the same `dims` per row inside `store_ms`:

1. `save_aggregates` → `_validate_aggregates` (`manager.py:449`) → `_validate_single_aggregate` (`:1116-1135`) → `_enforce_dims_byte_budget` (`:280-291`) → `_canonical_dims_text` (`:253-277`) → `_canonicalize_dims` + `json.dumps(..., ensure_ascii=False, separators=(", ", ": "))`;
2. `_merge_additive_chunk` → `_aggregate_key` (`:1010-1016`) → `_canonicalize_dims` + `json.dumps(sort_keys=True)`;
3. the document build in `_write_set_based` (`:891-898`) → `_canonicalize_dims`.

The three measured spans are `validate 14,140.3` (5.90 %), `key 19,008.5` (7.93 %) and `doc 12,099.9` (5.05 %) — **18.88 %** of `store_ms` [M]. Pass 1 must keep its *check* (the byte budget is measured on exactly the text PostgreSQL indexes — `_canonical_dims_text`'s docstring and `MAX_CANONICAL_DIMS_BYTES`), pass 3 must keep its *value* (it is the stored and indexed bytes), and pass 2 is dead in this configuration. What survives A2's removal is the collapse of passes 1 and 3 into one, priced by the lanes at 2.7 % / 3.3 % / 3.6 % — **2.7–3.6 %**.

*One consumer the reports miss.* `_canonicalize_dims` is also called at `ingestion_batch_worker.py:327`, inside `detect_append_overlap`, over the **whole prepared stream** (a second read of `iter_prepared_graph_chunks` at `:319`) whenever an overlap is detected. It does not run on a fresh dashboard, so it does not touch this corpus or `store_ms` — but it makes `_canonicalize_dims` a cross-boundary identity function with three consumers, and any change that alters its output or signature must satisfy that seam too. It is also the reason lane 3's statement that the record type has "exactly one consumer" is **false**; see §2, D-4.

**The Pydantic per-row cost (A4).** `package_batch.py::iter_prepared_graph_chunks` (`:1053-1100`) reads a prepared part with `pl.scan_parquet` → `CSVLoader.checked_batches` → `iter_slices(chunk_rows)`, then loops `for row in frame.iter_rows(named=True)` calling `aggregate_record` (`:1031-1050`), which calls `_stored_coverage` (`:999-1028`). Per row that constructs one `AggregateCoverage`, one `MeasureObservation` per declared measure and one `PairObservation` per declared pair — each a Pydantic model with an `after` validator (`AggregateCoverage.counts_within_their_population`, `models/ingestion_batch.py:621-646`), each `Field(ge=0)` — then `model_dump(mode="json")`, then one `PreparedAggregateRecord` (`:546-558`, `frozen`, `extra="forbid"`). For Theiss's 4 measures and 1–2 pairs that is **7–9 model constructions per row, 677,349 times**.

The measured staging span is `85,713.5 ms` = 126.5 µs wall/row = **63.3 µs CPU/row** under the 0.5-CPU quota [D: 85,713.5 ÷ 2 ÷ 677,349]. The lanes' in-process benchmarks put the record build alone at 58.2–81 µs host/row; at the 1.686× container bridge that is **50–90 % of the span**, and the decode residual is 4.0 µs/row (6.4 %) by lane 1's closure or up to 50 % by lane 3's more conservative bound. The disagreement is recorded as D-4; the agreement is that **Python construction dominates and Polars decode does not**, and that this is the single largest removable object in the split. Adopted range **14–28 %**.

### 1.2 The additive check (A5) — agreed in mechanism, and the reports' *remedy* needs a correction

`validate_additive_metrics` (`models/ingestion_batch.py:711-717`) calls `coverage_of(dict(metrics))`, which — for the write path, where `_stored_coverage` has already dumped the object to a dict — takes the `model_validate` branch at `:667`. That re-runs the whole nested validation including `counts_within_their_population`. Measured `23,192.8 ms` = 9.67 %; the equivalence ratio is 15.0× (lane 1's four-probe differential) to 20.8× (lane 3's hand-written walk).

**Correction, and it is a licence condition, not a nit.** All three lanes propose reading the two integers out of the dict. Lanes 1 and 2 state it as "a straight read of `metrics[COVERAGE_KEY]["measures"][name]["observed"]` and the existing two refusal arms". That removes the two **structural** refusals the model validator enforces on the store boundary today:

- `eligible_facts is not None and any(count > eligible_facts …)` → `"Observed count exceeds eligible facts"`;
- `pair.joint_observed > measures[measure].observed` → `"A joint pair count exceeds its measure observation count"`.

Those are not value/count checks; they are the `__mkobi_coverage` population invariants, and this `model_validate` is their only **store-boundary** enforcement on the `ADDITIVE` path — enforced a second time today by the producer, which is exactly why all three lanes call the store's parse a duplicate. Removing the Pydantic parse without re-implementing all four refusals would therefore leave the store boundary enforcing two of four rules, and would weaken the store-independent guarantee `validate_additive_metrics`'s own docstring claims. The licence in §5 therefore requires the dict-level implementation to keep **all four** refusals (value-without-observations, observations-without-value, eligible-facts bound, joint ≤ marginal) with unchanged verdicts and unchanged messages. Lane 1's verification corpus ("negated pairs") would catch this; its *mechanism* text would not produce it.

> **Correction, 2026-12-12 (found while implementing `L2`).** The enumeration above undercounts. The store boundary's `coverage_of → AggregateCoverage.model_validate` transitively validates every `PairObservation`, whose own `@model_validator` adds two arms this paragraph does not list, both reached through the same `model_validate`:
>
> - `models/ingestion_batch.py:592` — `"A pair without a joint observation has no pair sums"`
> - `models/ingestion_batch.py:595` — `"A jointly observed pair states both of its sums"`
>
> So this boundary enforces **six** semantic arms, not four: value-without-observations, observations-without-value, the eligible-facts bound, joint ≤ marginal, pair sums without a joint observation, and a jointly observed pair missing a sum. The paragraph's own argument therefore applies with double force to the enumeration it was written from: a dict-level re-implementation that kept only the four named here would drop two arms it never counted. The licence's **scope is unchanged** — it is still one mechanism, the additive check at dict level with no Pydantic parse — but its statement was incomplete, and `L2` must keep **six** arms.
>
> Incidental, from the same reading: `merge_additive_metrics` calls `validate_additive_metrics` on its own two inputs (`:746-747`), and `_merge_additive_chunk` calls it once more per incoming row before merging, so the append path runs the check **three times per row** today. A mechanism note for the append path (§5.3), not an additional licence.

### 1.3 The ranking correction (A7)

Phase A writes: *"if the GIN is ~55 % of that insert, removing it removes on the order of 0.55 × 0.79 ≈ 43 % of the server insert time"*. The 0.546 is already the GIN's share **of the clone insert**; multiplying it by the index-maintenance share **of the same insert** counts the same time twice. The ceiling is `0.546 × execute_share`. All three lanes catch this independently; the corrected figure is 15.9 % of `store_ms`.

**The validator's own correction, which lowers it again.** `execute_ms` is not all server work. The 8,000-row document is serialised **client-side** inside the timed `await self.db.execute(...)`: `_write_set_based` binds the Python list (`manager.py:904`, `947-950`), the session factory installs no custom `json_serializer` (`db/session.py:254`), so asyncpg's JSON codec `json.dumps`-es roughly 5.45 MB per flush [M, lane 3's emitted-shape measurement]. Lanes 1 and 3 price this at "≈ 4 % of `store_ms`" by dividing **host** µs by **container** µs — the same unit error their own 0.5-CPU closure forbids:

- encode `15.74 µs/row` (host) × **1.686** (their own host→container bridge) = `26.5 µs/row` container-wall;
- run-1 `execute` = `69,970.5 / 677,349` = `103.3 µs/row`;
- ⇒ encode ≈ **25.7 % of `execute`** ≈ **7.5 % of `store_ms`**, not 4 %;
- ⇒ server-side `execute` ≈ `76.8 µs/row` ≈ **21.7 % of `store_ms`**.

Consequences, and they are used throughout §2 and §5: the GIN's transferable ceiling is `0.546 × 21.7 % ≈ **11.8 %** of `store_ms`, not 15.9 %; and the window a one-slot prefetch can hide a read in is ≈ **21.7 %**, not the full 29.2 %. The lanes' *ranges* (GIN 8–12 %; overlap 15–25 %) happen to bracket the corrected figures, but their stated ceilings are too high because of this one conversion.

### 1.4 Evidence-hygiene facts this phase established

- The clone diagnostic is an `INSERT … SELECT` replay of 677,349 rows into disposable tables, **not** the production upsert shape (one separate 8,000-row `ON CONFLICT` demo statement is included). Every variant creates the GIN as `CREATE INDEX … USING gin (dims)` with **default `fastupdate = on`**. Phase A's four execution times reproduce exactly from `clone-diag.out` (367,597.942 / 167,004.780 / 90,322.140 / 75,730.777 ms; the one-flush upsert 2,510.417 ms; `Tuples Inserted: 8000`, `Conflicting Tuples: 0`). This is a valid measurement of *that* workload; transferring its 54.6 % to the live flush regime is a claim, not a measurement (§2, D-1).
- `.ai/tmp/386/phase-a-b-tree-checks.log` contains **one** entry (`5a6fafe7… 2026-12-12T13:40:32Z phase=A …`). A6 and G-PERF-A require **two** (end of Phase A *and* end of Phase B). The Phase B re-checkpoint was not appended. See §8, required fix R-3.
- `run1-result.json` records `wall_seconds = 292.146`, which the harness measures from **`finalize` to terminal status** (`run_import.ps1:92-100`), not from the first upload. It is therefore not PERF-01's T1. `store_ms` is 82.1 % of that window, against PERF-01's 69.2 % of T1. **Neither denominator may be substituted for the other**; all T1 projections below stay at the `× 0.692` bound and are labelled as bounds.

---

## 2. Disagreements (recorded questions)

Each entry states the positions, the evidence each rests on, and the measurement that would settle it. No third position is invented.

### D-1 — The GIN's licence

| Lane | Position | Rests on |
|---|---|---|
| **1** | Not load-bearing: the presence statement is bounded by the dashboard-keyed btrees and the planner applies `dims ? …` as a **filter**, so the GIN is already dead weight. Adoptable behind a new presence gate. Effect 8–12 %. | `tests/test_filter_values_consistency.py:1333-1338` (the test's own prose: *"the planner bounds the three existence subqueries with the existing `dashboard_id` index prefix and applies the jsonb key test as a filter"*); `docs/09-database/indexes.md:92-135` (the GIN is *"unreachable from the emitted predicate forms"*) |
| **2** | Same conclusion for a sharper reason: the probe is **never issued** for the measured dashboard at all, because both callers return early for a package-bound dashboard. Adoptable behind a new presence gate on a standalone dashboard. Effect 10–13 %. | `data_service.py:702`, `dashboard_service.py:879` — I verified both; plus the same test prose and docs page |
| **3** | **Load-bearing**: `dims ? key` is served by `jsonb_ops` and by no other index class, and it backs the readiness rule's **negative** branch. Dropping the GIN turns a bounded probe into a scan of the dashboard's slice (~800 MB of heap at this corpus), and because a *replacement* needs out-of-band DDL under a frozen policy page, a licensed drop is a two-release hole in the read path. Effect ≤ 15.9 % |

**What the evidence actually supports.** Lane 3 is right about the operator class and lane 3's read of the *consequence* is the conservative one. Lanes 1 and 2 are right that the probe never runs for a package-bound dashboard. But their "the plan is dashboard-prefix + filter, not the GIN" claim rests on a **test comment**, not on an assertion: the assertions at `:1410-1413` are `"Seq Scan" not in presence_plan`, `"Index" in presence_plan`, `"dashboard_id" in presence_plan`, `"dims ? " in presence_plan`. **All four are satisfied by a Bitmap Index Scan on the GIN**, in which `dashboard_id` appears as a filter and `dims ? ` as an index condition. Nothing in the gate asserts the GIN's absence, and the table is three rows with `enable_seqscan = off`, so it cannot price either plan. The reading is therefore unverified on both sides, and the disagreement is decided by no current evidence.

Note also the documentation is self-contradictory, and the code wins: `docs/09-database/indexes.md:92-95` says the backend *"emits no JSONB operator that a GIN index on a bare `dims` column can serve"*, while the same page at `:124-127` lists `?` among the six indexable operators and `aggregated_data_repo.py:860` emits `model.dims.op("?")(literal(key, Text))`. The page is stale (§8, DOC-1).

**Settling measurement.** `EXPLAIN (ANALYZE, BUFFERS)` of `AggregatedDataRepository.dimension_presence_statement(...)` in **both** branches — a field present in every row and a field absent from every row — on a **populated standalone** dashboard, with `enable_seqscan` at its **default**, with and without the index, in one session, same row count. Plus the live-regime GIN write cost, which the clone cannot supply (it replays an `INSERT`, not 89 upserts into an existing index inside one long transaction, and it leaves `fastupdate` on). Until that exists, neither "the GIN is already unused" nor "the GIN is 16 % of the phase" is a measured statement about this workload.

**Ruling.** Not licensed (§5.3). The gate does not exist, and two of the three lanes would have licensed a change whose premise they had not measured.

### D-2 — The cause of the 1.68 GB unique btree

| Lane | Position | Rests on |
|---|---|---|
| **1** | **Key width**, not the `::text` cast. 1,676 MB / ~4.3 M rows ≈ 390 B/row; a synthetic Theiss row canonicalises to 188 B. The `::text` form is a convention (the model comment at `aggregated_data.py:78` is false), and every faithful key carries the bytes. The only exact shrink is a surrogate dimension table. | **[D]** 1,676 MB ÷ ≈4.3 M; **[M]** a synthetic row |
| **2** | Same: a text-expression arbiter is the normal shape and is not abnormal. Adds the per-row cost the cast imposes — ≈ 240 MB of JSON→text rendering per publication inside `execute` — and the `~1/3 page` btree entry limit that `MAX_CANONICAL_DIMS_BYTES = 1024` is quietly keeping inserts under. | **[D]** from Phase A's size and row count; PG 19 btree limits |
| **3** | **Unexplained.** 390 B/entry against ≈204 B/entry expected for a 132 B canonical `dims` (8 B header + 16 + 16 + ≈134 B varlena + 4 B itemid, ÷0.9 fillfactor) is a **1.9× gap**: either a much wider average row (the channel-mix grain, Cyrillic at 2 B/char) or **~2× bloat** from deleted/replaced dashboard rows. If it is bloat, `REINDEX CONCURRENTLY` is an operator action with a direct arbiter-locality benefit and Phase A's whole "more rows" debt model changes shape. | **[D]** arithmetic from Phase A's sizes; **[M]** a 132 B canonical `dims` |

**Adjudication.** All three divide a **measured** size by an **estimated** row count ("~4.3 M", Phase A §6.6: *"~4.3 M rows"*), so 390 B/row is itself derived, and the spread of the lanes' own canonical-row measurements (132 B vs 188 B) is already 42 % — enough to explain a large part of the "gap" lane 3 computes. Neither "width" nor "bloat" is established. What *is* established: the index is the single largest relation, its live arbiter cost is unmeasured (the clone has no `ON CONFLICT` in the huge insert), and the `::text` cast is not the cause of the size.

**Settling measurement** (read-only, one query pair on the retained volume): `SELECT count(*), avg(octet_length(dims::text)) FROM aggregated_data` and `SELECT * FROM pgstattuple('uq_aggregated_data_dashboard_graph_dims')`. Three outcomes: avg text ≈ 350 B ⇒ width, and lane 1/2 stand; avg ≈ 140–200 B with `dead_tuple_percent` high ⇒ bloat, `REINDEX CONCURRENTLY` is the remedy and lane 3 stands; mixed ⇒ both. `pgstattuple` requires the extension, so the fallback is `pg_relation_size` plus `pg_stat_user_indexes.idx_tup_write` against `count(*)`.

**Ruling.** No licensed action either way (§5.3). The measurement is cheap and belongs to the successor that owns the arbiter.

### D-3 — The magnitude of the staging↔DB overlap

| Lane | Position |
|---|---|
| **2** | Ceiling `min(staging 85,713.5, execute 69,970.5)` = **29.2 %** of `store_ms`; achievable **17.5–23.4 %** "because most flushes can hide most of their read". Single largest addressable term in the split. |
| **3** | Bound **≤ 29.2 %**, realistic **15–25 %**, and the ceiling **falls once the record-construction change lands**, so it must be measured *after* it, never stacked with it. |
| **1** | Does not propose it. Absence, not opposition — its candidate 5 attacks the same term from the transport side instead. |

**Why both ceilings are too high.** 29.2 % is the whole `execute` span, but ≈ 7.5 % of `store_ms` inside that span is the client-side `json.dumps` (§1.3), which burns **worker** CPU and therefore cannot be overlapped with a worker-side read. The hideable window is the DB-busy part, ≈ **21.7 %**. Both lanes also treat the flush as "DB wait", but the flush runs `validate + addval + key + doc` = 28.55 % of `store_ms` (run 1) in Python *before* `execute`; during that stretch the worker is saturated and a prefetched read competes for the same 0.5 CPU. So the realisable band is **13–21.7 %** of `store_ms`, and the lower end is where lane 3's own caveat ("part of `execute` is client-side encode that also burns worker CPU") points.

**Settling measurement.** One instrumented run that splits `execute_ms` into client-encode / transfer / server, plus a single-chunk-lookahead prototype measured with the same per-flush timers, `n ≥ 3`, peak RSS sampled per run. The falsifier is structural and cheap: no overlap is realisable if the per-flush read/write ratio or the RSS ceiling refuses it.

**Ruling.** Licensed (§5, L4), last, with the corrected band and an explicit RSS rollback.

### D-4 — The staging decode/construction split (the falsifier for the largest licence)

Lane 1 closes it to **6.4 % decode / 93.6 % construction**; lane 2 says **≥ 80 % Python**, derived from `357`'s 12 µs CPU/fact against 63 µs/row; lane 3 says **50–90 % Python** and concedes it cannot separate the two without a run. The three closures are not the same measurement: lane 1 assumes the 0.5-CPU wall/CPU factor exactly, lane 2 compares against a different probe from a different task, lane 3 derives a 1.686× container bridge from the write-side functions.

**Settling measurement:** one instrumented run with `time.perf_counter()` around the `checked_batches` iteration versus the inner record loop — the instrumentation Phase A already had in place and did not split. Until then the *range* 14–28 % is the honest licensing basis, and the licence's falsifier is the one lane 3 names: **if staging is ≥ 70 % Polars decode, the effect collapses and the candidate must be reverted.** The same run falsifies or confirms lane 1's 0.5-CPU conversion, on which every other closure rests.

Also corrected: lane 3's justification for changing the record type — *"`PreparedAggregateRecord`/`PreparedGraphChunk` have exactly one consumer"* — is **false**. `iter_prepared_graph_chunks` has two consumers: `store_prepared` (`ingestion_batch_worker.py:1154`) and `detect_append_overlap` (`:319`), the latter materialising `_canonicalize_dims(record.dims)` and `record.metrics` for the segment-key probe. One producer, two consumers. This widens the oracle (the append-overlap seam must be exercised) without changing the conclusion.

### D-5 — Which secondary btrees are droppable

Lane 1: `idx_aggregated_data_dashboard_id` is a strict prefix of `idx_aggregated_data_dashboard_graph` (drop, 1.2 %, below the spread, "fold it in or leave it"); `idx_aggregated_data_graph_id` is **not** redundant. Lane 2: *neither* `dashboard_id` nor `graph_id` is candidate — both carry real scans and serve `delete_by_dashboard` (`manager.py:740-749`, verified) and the FK cascades; `dashboard_graph`'s 0 scans is the same window artefact that produced the GIN's 0, and it is the prefix every dashboard read uses. Lane 3: drop `dashboard_id` **and** `dashboard_graph` (2.4 %), keep `graph_id`.

Positions rest on the same `idx_scan` snapshot that all three lanes elsewhere agree is inadmissible evidence ("a zero scan count is a statement about the window, not about the workload"). The measurement is `EXPLAIN` of `delete_by_dashboard`, the two FK cascades, and each read that reported a scan, on a populated table.

**Ruling.** Not licensed (§5.3): premise unproven, effect 1.2–3 % below any plausible spread, and the census test at `tests/dashboard_packages/test_audience_index_migration.py:274-280` sits inside a `386` gate.

### D-6 — A Phase A evidence inconsistency

Phase A's §6.3 table reports a stored-row-probe span of `483.1 ms` (0.20 % of `store_ms`) while §6.6 states *"the additive probe was skipped because `graphs_empty_at_start` covered all eight graphs"*, and the code skips the call entirely when `probe` is empty (`manager.py:996-998`). A skipped call cannot consume 0.2 % of the phase. Either the instrumentation wrapped more than the call, or the probe ran on some flushes.

This does not weaken A2 (the key render is dead whenever `existing` is empty, whether or not the probe ran), but it is a hole in the reconciliation and it means **the "all eight graphs were empty at start" claim rests on the EXPLAIN's `Conflicting Tuples: 0`, not on the probe timer**. Settling measurement: the retained per-flush capture (`run1.jsonl`, present at `.ai/tmp/386/`) re-aggregated for the `probe_ms` field, or Phase D's re-run with the same instrumentation.

---

## 3. Rejected proposals, with the reason

Rejected because they trade a guarantee. The guarantee named is the one the proposal violates, with the governing rule.

| # | Proposal (lane) | Guarantee violated | Why it is refused |
|---|---|---|---|
| R-1 | Digest conflict key — `md5(dims::text)`, `hashtextextended`, truncated sha256 — as the arbiter (`ARCH` §7 cand. 5; considered by all three) | **Exactness / canonical `dims` identity** (`D3`; `PERF-R2`'s exactness gate; DP-103's injectivity rule) | A digest is collision-**resistant**, never collision-free. A collision silently merges two categories, and every later additive merge of that key then sums two unrelated rows with no reader able to see it. The guard variant `DO UPDATE … WHERE aggregated_data.dims = excluded.dims` converts silent corruption into a **silently dropped row** — a completeness break instead of a correctness break. `dims` values arrive from uploaded CSV, so this is also an adversarial path. Phase A's list must **withdraw** this candidate, not de-rank it (lanes 2 and 3 say so; I agree). |
| R-2 | Surrogate dimension table / `dims_id` integer FK (lane 1's "correct engineering") | **Scope**: the stored grain and the canonical aggregate identity are `386.out_of_scope` inputs, not variables | Exact and injective by construction, and the right long-term answer — which is exactly why it is a successor decision, not a Phase D change. Note lane 2's counter-evidence: 677 k facts over 677 k near-unique tuples means the dictionary's own text index carries the same bytes plus a join, so the win at **this** cardinality is not established either. |
| R-3 | Skipping, sampling, batching away or truncating `validate_additive_metrics` (named in every lane's do-not-take) | **APPEND additive semantics** / the value-and-count invariant (`D3`) | Its 9.67 % *is* the invariant. Re-implementing the same four refusals without a Pydantic parse is a different proposal (L2). |
| R-4 | The dict-level `validate_additive_metrics` **as lanes 1 and 2 state it** — read `["measures"][name]["observed"]`, keep "the existing two refusal arms" | **APPEND additive semantics / exactness**: drops the two `counts_within_their_population` refusals (eligible-facts bound, joint ≤ marginal) from the only write-time enforcement point (`models/ingestion_batch.py:621-646`, reached via `coverage_of` → `model_validate`) | Refused as stated. The *mechanism* is licensed only in the form that keeps all six arms with unchanged verdicts and messages (§5, L2; the surface is six, not four — correction 2026-12-12, §1.2). |
| R-5 | Removing `_stored_coverage`'s `AggregateCoverage` validation **without** moving the population invariants (the temptation lane 3 itself names) | **APPEND additive semantics / `__mkobi_coverage` contract** | Same as R-4 from the producer side. Licensed only with an equivalent frame-level refusal that names the offending row, and only while the store boundary keeps total enforcement. |
| R-6 | Plain `INSERT` for graphs in `graphs_empty_at_start` (lane 2 cand. 6) | **Idempotency / APPEND on a duplicate key** | Today a duplicate `(graph_id, dims)` across two flushes is additively merged; a plain `INSERT` makes it a unique violation that aborts the publication — a behaviour change for an input the current code tolerates. And the premise is false: lane 1 is right that the uniqueness check happens **inside the index insertion itself**, so the btree descent into the same 1.68 GB arbiter is still paid. |
| R-7 | `COPY` directly into `aggregated_data` (lane 3's do-not-take) | **Idempotency** | No `ON CONFLICT`, so a repeated Load duplicates rows. |
| R-8 | Splitting the publication into several transactions, committing between flushes, or parallelising flushes (all three) | **Publication atomicity**, the `graphs_empty_at_start` proof, the advisory-lock discipline | The single commit after the stage timers is the guarantee. The DB also has 1 CPU. |
| R-9 | Any CPU/memory/replica/timeout/cap/budget increase; `gin_pending_list_limit`, `maintenance_work_mem`, `work_mem`, `shared_buffers`; `PUBLICATION_ROWS_PER_WRITE` (8000 → 16383 is legal and still forbidden) | **`PERF-R3`** and plan §4.3 | A resource may be *named* as evidence of what a different envelope would buy; it may never be the remedy. Lane 3's own arithmetic prices the flush-size change at ≤ ~1.5 % — forbidden and pointless. |
| R-10 | `synchronous_commit = off`, `UNLOGGED`/`TEMPORARY` target, `fillfactor`, `jit` changes (lane 1) | **Durability / planning trades** for an unmeasured gain; the measured run had zero conflicting tuples, so the HOT-update argument does not apply | Rejected as a trade in product behaviour for an unpriced effect. |
| R-11 | Removing the `ON DELETE CASCADE` foreign keys to save per-row trigger events (lane 2's do-not-take) | **Referential integrity** | 677 k rows is far below the regime where PostgreSQL warns about the event queue. |
| R-12 | `jsonb_path_ops` as a drop-in GIN class (lane 1 suggests it as "the right class if any GIN is kept"; lane 3's do-not-take) | Not a guarantee trade — it **breaks the predicate**: `jsonb_path_ops` supports only `@>`, `@?`, `@@` and cannot answer `?` at all | Rejected: a silent plan regression in the readiness rule's cost, with the answer unchanged, is the hardest class of regression to notice. |
| R-13 | Merging preparation and publication into one pass to delete the staging read (lane 2's do-not-take) | **The Level-3 confirmation contract** and the batch lifecycle | Out of scope; a lifecycle change wearing a performance label. |

---

## 4. The gate that must exist before any GIN change

All three lanes found, independently and correctly, that the named gates are **structurally** blind to a GIN removal: a dropped index changes no answer on the path the gates assert, and the one predicate the GIN serves is never issued for the dashboard shape the protocol measures. Verified in this tree:

- `data_service.py:702` — `if package_binding(config) is not None: return`, before `filter_fields_readiness` is called at `:706`;
- `dashboard_service.py:879-880` — `if package_binding(config_data) is not None: return None`, before `publish_filter_readiness` at `:885`;
- `effective_filters.py:361-372` — the presence statement is issued **only** for a field `present_filter_names` left out; on a completed Theiss import every filter field has a published vocabulary, so the degraded arm is unreachable by construction;
- the T2 protocol's request carries audience `W 30-50` and no other filter, which is precisely a field with a published vocabulary.

So: for a package-bound dashboard the statement is never built, and for the T2 request it is skipped. `idx_scan = 0` is therefore consistent with "unused" **and** with "unmeasured", and no named gate can tell them apart.

### The gate, specified

**Name.** Presence-arm access-path and cost gate (the degraded readiness arm).

**Dashboard shape.** A **standalone, non-package** dashboard — `package_binding(config) is None` — so that neither `data_service.py:702` nor `dashboard_service.py:879` short-circuits. It must:
1. carry at least **100,000** stored `aggregated_data` rows for its own `dashboard_id` (lane 2's floor; the failure mode is scan cost scaling with the dashboard slice, so a fixture-sized table cannot show it), and be measured again at the corpus's own scale (677,349 rows on one standalone dashboard) because that is the number the deployment actually holds per managed dashboard;
2. declare a filter **present in every row's `dims`** with a **published option vocabulary left empty** (so `present_filter_names` omits it and the positive branch is issued);
3. declare a second filter **absent from every row's `dims`** with an empty vocabulary (the negative branch — the expensive one, and the one only the dashboard-prefixed path can serve);
4. optionally carry one pre-cutover bound-name key on a subset of rows, to exercise `legacy_key_present` and `GENERATION_MIXED`.

**Request.** Two levels, both required:
1. **Statement level.** `AggregatedDataRepository.dimension_presence_statement(dashboard_id, field=present_field, legacy_fields=(legacy_key,))` and the same for `absent_field`, each under `EXPLAIN (ANALYZE, BUFFERS)` with **`enable_seqscan` at its default** (the existing probe test sets it `off` at `tests/test_filter_values_consistency.py:1371`, which removes the planner's real choice and invalidates the measurement for this purpose).
2. **Service level.** One read through each public seam that issues the statement — the data-service filter-check seam (`data_service.py:702-713`) and the detail-read publication seam (`dashboard_service.py:879-892` → `publish_filter_readiness`), with a request carrying a filter bound to the vocabulary-silent field. Assert the **four verdicts** (`ready`, `no_data`, `dimension_absent`, `generation_mixed`) are unchanged before and after, and record `duration_ms`.

**Measurement.** For each branch, before and after, in one session on the same populated store, same settings, warm (≥ 3 reads, report the median):
- **rows examined** — per node `actual rows` from the plan, and the total heap tuples read for the `EXISTS` arms (this is the quantity that moves when the GIN is dropped);
- **buffers** — `shared hit` / `shared read` from `BUFFERS`;
- **latency** — `Execution Time` (statement level) and `duration_ms` (service level);
- and the access path itself: whether any node is a Bitmap/Index Scan on `idx_aggregated_data_dims_gin`, or a scan of the dashboard slice. **The path is the primary assertion; the numbers are the regression bound.**

**Where it belongs.** Not in `tests/dashboard_packages/` — every dashboard there is package-bound, which is the defect. It belongs next to the plan assertions that already speak to this statement, i.e. an extension of `tests/test_filter_values_consistency.py::TestReadinessProbePlans` (a sibling class in the same module, against a seeded populated volume, `enable_seqscan` default), plus a **T2 variant** carrying one filter bound to a vocabulary-silent field. The T2 variant is a manual measurement protocol under `.ai/tmp/386/` (as D6 already requires for T2), because the durable home for a *cost* assertion is a real-PostgreSQL test, and the durable home for the *request* protocol is the T2 record.

**Ownership.** The gate must be authored and accepted **before** the index change, by an owner who is not the lane that wants the change — plan §5: *"A lane never judges its own result"*. A gate written by the change's proponent and accepted by the change's proponent is not a gate.

**Two tests that will go red, and are not the gate.** `tests/test_filter_values_consistency.py:1416` asserts `idx_aggregated_data_dims_gin in key_plan` for a bare, dashboard-less `SELECT 1 WHERE dims ? :field LIMIT 1` that the application never issues; `tests/dashboard_packages/test_audience_index_migration.py:274-280` asserts the exact five-name pre-existing index set on downgrade. Both are **shape/inventory** assertions to be amended deliberately. The second is inside the `tests/dashboard_packages` gate, so a naive drop would go red for an inventory reason and be misread as a read regression. Neither is one of the four frozen artefacts (`tests/test_aggregate_row_caps.py`, `tests/test_migration_index_policy.py`, `tests/dashboard_packages/test_dashboard_query_coverage.py`, `docs/09-database/migration-index-policy.md`), so D7 is not the obstacle.

**What the gate cannot settle.** It prices the drop; it does not authorise it inside `386`. A `DROP INDEX` is expressible in-transaction, but any **replacement** (presence sidecar, `@?` + `jsonb_path_ops`, per-field partial indexes) needs the out-of-band operator route the frozen policy page pushes to a planner-authored successor task (§8, "out-of-band build"), and lane 3's point stands: licensing the drop while the replacement is a release away opens a read-path hole that no measured gate closes.

---

## 5. The licensed scope for Phase D

### 5.1 What the licence is, and the one precondition

Phase D may implement **four** changes, in this order, each as its own commit and its own before/after. Each is mechanism-level, preserves every stored byte and every guarantee, needs no schema, no migration and no index, and has an oracle that does not depend on the timer.

**Precondition, and it is not a formality.** Every acceptance below is a timing judgement, and D1's rule is that an effect which does not exceed the spread is *not demonstrated and reverted*. Two facts make the threshold the binding constraint:

- Phase A's recorded spread on `store_ms` is **98.84 %** (range 239,810.7–1,408,890.6 ms), because the host was contended; under the plan's measurement-window rule (§5) a contended run is *not admissible evidence*, so that spread is not a threshold this task may use;
- PERF-01's *accepted* spread, on a quiet host, was **8.1 % on publication and 8.6 % on T1**.

The smallest licensed effect (L1, ≈ 7.9 % of `store_ms`) sits *just below* the best spread this repository has ever recorded on this workload. Phase D's **first** deliverable is therefore not a code change: it is the re-establishment, inside **one exclusive host window** granted by the tech lead per plan §2, of an admissible before-baseline and its spread (`n ≥ 3`, same protocol, same policy, same envelope). Phase D then judges each change against that spread. **If the window is not granted, or the re-established spread is ≥ 28 % of `store_ms` (the top of L3's range), the licensed scope is empty and §5.4 applies.**

### 5.2 The licensed changes

Adopted effects are stated as shares of `store_ms` on run 1 [M] with the arithmetic, and as a T1 bound at ×0.692 [D]. The T1 column is a **bound** and must be reported as such (`store_ms` is not all of publication; the commit and the lock are outside it).

#### L1 — Guard the additive key render on an empty stored-row map

| | |
|---|---|
| **File / symbols** | `src/mkobi/data/storage/manager.py::_merge_additive_chunk` |
| **Change** | After the per-row `validate_additive_metrics` loop and the probe, when `existing` is empty, return the validated chunk unchanged: no `_aggregate_key` render, no per-row `{**aggregate, "metrics": metrics}` copy. **The guard tests `not existing`** — not `graphs_empty_at_start`, not whether the probe ran. |
| **Effect** | **7.93 %** of `store_ms` (19,008.5 ms of 239,810.7), 100 % of it on a fresh dashboard and 0 % on an APPEND that matches stored rows. T1 bound **5.5 %**. |
| **Oracle** | (a) identical stored rows and metrics: 677,349 aggregate rows, one `published_revision` increment, identical `octet_length(dims::text)` distribution; (b) `tests/dashboard_packages/test_batch_publication.py::test_populated_graph_still_probes_and_merges_through_the_gate` and `::test_append_after_reset_and_load_adds_not_replaces` green — they exercise the non-empty branch; (c) **one extra run the acceptance protocol does not perform**: a second publication onto an already-published dashboard, proving the merged totals are unchanged and that the guard's neutral branch is neutral. |
| **Rollback** | Any row, metric or revision difference; a guard keyed on anything other than `existing`; or a `store_ms` effect ≤ the re-established spread. |
| **Why first** | Smallest blast radius of any licensed change — one private method, no signature, no schema, and the removed computation is provably unused. It also settles the instrumentation before the larger changes. |

#### L2 — Implement the additive check at dict level, keeping all six refusals

*Corrected 2026-12-12: this row said "four". The store boundary's surface is six semantic arms — see the correction in §1.2 and the Change row below. The licensed mechanism and its scope are unchanged; only the count was wrong.*

| | |
|---|---|
| **File / symbols** | `src/mkobi/models/ingestion_batch.py::validate_additive_metrics` (signature unchanged; `coverage_of` unchanged — the read path keeps it) |
| **Change** | Read the observed count by key instead of `AggregateCoverage.model_validate`. **Keep, with unchanged verdicts and unchanged messages, all six arms:** value-with-zero-observations; observations-without-value; `max(observed counts, joint counts) <= eligible_facts`; `joint_observed <= measures[m].observed` for each pair; `"A pair without a joint observation has no pair sums"` (`:592`); `"A jointly observed pair states both of its sums"` (`:595`). Keep the `missing coverage ⇒ withhold the comparison` (legacy) behaviour. *The last two arms were missing from the first statement of this row (correction, 2026-12-12, cause: `AggregateCoverage` transitively validates `PairObservation`, whose own validator enforces them; found while implementing this change).* |
| **Effect** | **9.0–9.7 %** of `store_ms` (23,192.8 ms); measured equivalence ratios 15.0× (four-probe differential) to 20.8× (hand-written walk). T1 bound **6.2–6.7 %**. |
| **Oracle** | A differential that runs the old and new implementations over (i) a generated corpus covering every refusal arm — value with zero observations, observations without a value, `joint > marginal`, `count > eligible_facts`, a pair with no joint observation carrying a sum, a jointly observed pair missing a sum, a legacy row with no coverage, an empty coverage object, negated pairs — asserting **identical accept/refuse and identical messages**, and (ii) the corpus's own 677,349 stored coverage documents. `merge_additive_metrics` untouched. Identical 677,349 rows. |
| **Rollback** | One differing verdict or message; any of the six arms reaching a code path where the old one refused; effect ≤ spread. |
| **Note** | This is the proposal of §3 R-4 *in its widened form*. If the run budget does not allow L3, this still leaves the store boundary more expensive but strictly complete. |

#### L3 — Build the publication record without a Pydantic object per row

| | |
|---|---|
| **File / symbols** | `src/mkobi/data/processing/package_batch.py::_stored_coverage`, `::aggregate_record`, `::iter_prepared_graph_chunks`; `src/mkobi/models/ingestion_batch.py::PreparedAggregateRecord` / `::PreparedGraphChunk` **only if** the record type must change (`model_construct` keeps it unchanged, which is preferred) |
| **Change** | Construct the same `dims` / `metrics` / `__mkobi_coverage` dicts directly from the frame, and project into the **unchanged** record type. The structural invariants currently enforced per row by `AggregateCoverage.counts_within_their_population` move to **one vectorised assertion per chunk** over the frame, with an equivalent refusal that names the offending row — they must not be deleted. |
| **Effect** | **14–28 %** of `store_ms` [D: 58.2–81 µs host/row × 1.686 against a 126.5 µs/row span]. T1 bound **9.8–19.4 %**. The widest licensed band, because the decode/construction split is unmeasured (D-4). |
| **Oracle** | (a) `sha256` over the emitted record stream (`dims`, `metrics`, increment order) **byte-identical** over the full corpus, before vs after; (b) the `__mkobi_coverage` payload byte-identical for a fixed 20 k-row frame; (c) a malformed frame (`joint > marginal`, `count > eligible_facts`) still refused before publication, with the same error class; (d) the **second consumer** exercised: an append-overlap run on a populated dashboard with segment charts, so `detect_append_overlap` → `segment_key_overlap` is proven to receive the identical rendering (`ingestion_batch_worker.py:319-333`); (e) 677,349 rows; peak RSS inside 512 MiB. |
| **Rollback** | One differing record hash; one corrupt row accepted where it was refused; RSS above the ceiling; **effect ≤ spread — or staging measured at ≥ 70 % Polars decode, which falsifies the estimate and must revert the change**. |
| **Coupling** | If L2 landed, exactly one enforcement of the four refusals remains (the store's). If L2 was reverted, this change **must leave** `coverage_of` → `model_validate` in place at the store, and then only the producer's duplicate build is removed. Either way there is never a moment with no enforcement. |
| **Why before L4** | The prefetch ceiling is `min(staging, DB-busy window)`. Shrinking staging first lowers the ceiling; measuring it before would price a window that no longer exists (lane 3's sequencing constraint). |

#### L4 — One-slot prefetch: overlap the staging read with the flush

| | |
|---|---|
| **File / symbols** | `src/mkobi/workers/ingestion_batch_worker.py::store_prepared` |
| **Change** | Keep one `next_chunk` in flight (a single-slot producer, no queue) while the previous flush's `execute` is awaited; await it before the buffer needs it. Preserve exactly: graph contiguity (A-4), the `renew_publication` calls before each chunk read and each flush **with their count and order**, the `asyncio.shield`, the drain of an overdue reader on `except BaseException` (`:1216-1225`), and `iterator.close()` in `finally`. |
| **Effect** | **13–21.7 %** of `store_ms` [D: the DB-busy part of `execute` = `103.3 − 26.5 = 76.8 µs/row` = 21.7 %; the 29.2 % figure both lanes quote includes the client `json.dumps` that burns worker CPU and cannot be hidden]. T1 bound **9–15 %**. |
| **Oracle** | Identical rows and metrics; per-flush `flush_ms` and staging spans re-measured; peak RSS sampled per run on **every** run against 512 MiB; a forced-failure run proving the in-flight reader is drained and the transaction rolls back (`test_timed_out_reader_releases_database_locks_before_drain`, `test_any_late_failure_rolls_back_all_publication_state`); and an assertion that **no flush spans two graphs**, which the existing ceiling tests already make at the write-call level (`test_publication_coalesces_same_graph_parts_into_bounded_writes`, `::test_publication_splits_a_multi_ceiling_part_without_graph_spanning`). |
| **Rollback** | Any flush spanning two graphs; any renewal dropped or reordered; peak RSS above the ceiling in a single run; effect ≤ spread. |
| **Why last** | Largest blast radius of the four (concurrency, memory, failure path), and its ceiling depends on L3's result. |

### 5.3 What is **not** licensed, and why

| Not licensed | Reason |
|---|---|
| **Any GIN change** — drop, narrow, operator-class swap, replacement | **The gate does not exist** (§4). Two of the three lanes would have licensed it on a premise they had not measured; the two named gate families are structurally blind; the live-regime write cost is unmeasured because the clone replays an `INSERT` with default `fastupdate`, not 89 upserts into an existing index inside one long transaction; the real access path of the presence statement is unproven (§2, D-1); and a replacement needs out-of-band DDL under a frozen policy page. |
| **Any secondary btree drop** (`idx_aggregated_data_dashboard_id`, `dashboard_graph`, `graph_id`) | Same `idx_scan`-window blindness; the lanes disagree on which are covered prefixes (D-5); effect 1.2–3 % below any plausible spread; the index census test sits inside a `386` gate. |
| **Re-keying the unique conflict target** (`(dashboard_id, graph_id, dims)` instead of `((dims)::text)`) | Touches the conflict-key exactness — A-2 — and needs a 1.68 GB out-of-band rebuild the frozen policy page reserves to a separate task. Its write effect is unmeasured (the 4 % fresh-build figure is a lower bound the clone cannot raise) and may be negative on the arbiter. Lane 3's point that the text form is *defensible* (one collation rule, one byte string) means this is not even a proven improvement. |
| **Any digest / surrogate / `dims_hash`** | §3 R-1, R-2: exactness and scope. |
| **`COPY`/`pg_temp` transport replacing the JSONB document** (lanes 1 and 2's candidate 5) | Effect is a hypothesis (3–9 %), the atomicity blast radius is the worst in either list (a driver-level `COPY` must participate in the same transaction or the single-commit guarantee is gone), lane 3 explicitly says not to chase it, and no measurement exists of the server-side `jsonb_to_recordset` share. Deferred with its measurement named. |
| **Plain `INSERT` for empty graphs** | §3 R-6: behaviour change on a tolerated duplicate, and the premise is false. |
| **The duplicated-canonicalisation collapse** (A3's residual, 2.7–3.6 %) | Not licensed **because it cannot be demonstrated**: its effect is below every spread this workload has ever produced (8.1 % publication at PERF-01, 98.84 % at Phase A), so D1 would require it to be reverted after spending two run sets. It is recorded with its arithmetic and oracle (byte-identical canonical text) for the successor that re-opens the write path. |
| **`detect_append_overlap`'s second full staging pass** (`ingestion_batch_worker.py:307-335`) | A genuine second read of the whole prepared stream on the append path, measured nowhere: on a fresh dashboard it is skipped (`overlapping` empty), so this corpus cannot price it. Named as a next measurement, not licensed. |
| **The commit and the untimed publication remainder** (lock, `enter_publication`, `store_overlap_report`, deadline CAS, `complete_publication`, the single `await db.commit()`) | Outside `store_ms` by construction and never measured. The WAL flush of ~677 k rows against seven indexes plus the heap is plausibly a first-order *publication* cost that this split attributes to nothing. It is the named next measurement of a successor, and it is not licensed because there is no baseline to compare against. |
| **Partitioning by `dashboard_id`, a presence sidecar table, additive merge inside `ON CONFLICT`, a star schema, `REINDEX`/`VACUUM FULL`/`CLUSTER`** | Schema/operator decisions outside `386`'s write scope. All three lanes name at least one of them as the honest successor; all three agree none is a Phase D change. |
| **Every resource, cap, budget, deadline, flush-size, `work_mem`, `shared_buffers`, `gin_pending_list_limit` change** | `PERF-R3`. |

### 5.4 The `no-go` clause, pre-registered

A `no-go` becomes the terminal outcome, and Phase D applies nothing, if **any** of the following holds:

1. the exclusive host window of plan §2/§5 is not granted for the whole before/after set of at least one licensed change;
2. the re-established spread on `store_ms` in that window is **≥ the smallest licensed effect measured for that change** — the licence is then unspendable for that change, and an unspendable licence is not an implementation;
3. the re-established spread is ≥ 28 % of `store_ms`, in which case none of the four is demonstrable;
4. a licensed change's oracle fails and no narrower form preserves the guarantee.

The clause, with the three C3 conditions quoted:

> **Withdrawal.** `PERF-02` records a measured `no-go`: the publication phase's internal split is reproducible and the residual is reported, but no licensed change could be demonstrated above the run-to-run spread of the protocol that admits it. **(a) The split is reproducible:** staging + record construction **37.30 %**, Python write-side passes **29.29 %** (`validate` 5.90, `addval` 9.67, `key` 7.93, `doc` 5.05), worker dict assembly **1.05 %**, DB round-trip **29.18 %**, DB probes **0.26 %**, lease renewals **0.21 %**, the gate query **0.001 %**, explicitly unattributed remainder **2.52 %** of `store_ms` (median shares, three runs; the absolute magnitudes are not comparable across runs and are not used). **(b) The residual's share:** the same shares of T1 are bounded by `share × 0.692` — staging ≤ 25.8 %, write-side Python ≤ 20.3 %, DB round-trip ≤ 20.2 % — and the **untimed publication remainder** (the single `await db.commit()`, the advisory lock, `enter_publication`, `store_overlap_report`, the deadline CAS, `complete_publication`) is **unmeasured** and is the largest named unknown; no figure is assigned to it. **(c) The next decision is named:** the successor owns (i) the presence-arm gate of `386` §4 and, only behind it, the GIN question; (ii) the `pgstattuple` / `avg(octet_length(dims::text))` pair that decides whether the 1.68 GB arbiter is width or bloat; (iii) a measurement of `publication_ms − store_ms − options_ms − overlap_ms`; and (iv) a schema decision on partitioning or a surrogate dimension table. Capacity reopens when **(i) one of those measurements lands and (ii) an exclusive host window produces a spread below the effect it would license**.

---

## 6. The two register rows

Format follows `docs/00-overview/decision-register.md` — `| ID | Decision | Rejected alternative | Consequence | Status | Evidence |`. The **ID is the only editorial choice** (the register has `PERF-R1`–`PERF-R3` and no `R4`/`R5`); the owner may renumber, but the text must be inserted verbatim. D1 goes under `## Capacity and admission`, D2 under `## Performance and single-pass processing`. These are inserted by the documentation owner in a commit that stands **alone** before any code commit.

**Row 1 — `## Capacity and admission` (plan's D1):**

```
| `PERF-R4` | **D1 — a measured `no-go` closes a performance milestone as "explained, not improved", and only on three conditions.** A performance milestone may be closed without a shipped optimisation when (a) its internal split is reproducible from measurement, (b) the residual is reported with its measured share of the phase **and** of the milestone's dominant end-to-end metric, and (c) the next decision is named — the owner and the condition that would reopen capacity, or a named successor milestone. A `no-go` without the split is a failure, not a result. The audit, the independent research, the validation and the decision are gates inside **one** task, and the decision is a commit that stands alone before any code commit. | Closing a milestone on an argument, a single unconverged run or an estimate; or splitting the audit from the change it licenses, so a measurement is accepted while the change it would license is never judged. | A `no-go` is a terminal outcome, not an open question: the residual is named with its measured shares, the next measurement or schema decision is named with an owner, and reopening cites this row and the measurement that changed. Where the difference is real but cannot be demonstrated above the run-to-run spread of the comparison, that is a property of the measurement, and it is reported as such rather than converted into an effect. | active | maintainer ruling, 2026-12-12; [`r-05-dashboard-performance.md`](../roadmap/r-05-dashboard-performance.md#perf-01); task `386` |
```

**Row 2 — `## Performance and single-pass processing` (plan's D2):**

```
| `PERF-R5` | **D2 — a test-harness ceiling is not a `PERF-R3` precedent.** Raising a limit in the test stack so that an existing gate can finish at all is judged by what the resource buys: **completion of a gate that could not run**, not a shorter duration of a gate that ran. Such a value lives only in the test stack, is never cited as a product envelope, moves no production limit, and its own record states that it is not a precedent. | Reading `PERF-R3`'s "no compensation by resources" as a blanket prohibition on any limit change — it would leave a gate that cannot complete unfixed, and one rule would answer two different questions: why is this slow, and why does this not finish. | `PERF-R3` still governs every remedy for slowness, including any future test-stack slowness; only the gate-completion case is carved out, only for the value named in its own record, and only in the test stack. The distinction is per-value, not per-environment: no production ceiling and no measured slowness remedy is ever covered by this row. | active | maintainer ruling, 2026-12-12; [`testing.md`](../06-backend/testing.md#complete-and-integration-checks); [`docker.md`](../11-guides/docker.md#testing) |
```

The licensed scope of §5 is **not** a register row: it is this file's output and it is bounded by the run budget of one host window, so it must not be frozen as a durable ruling. C2's "exact licensed scope" is satisfied by §5 above, committed as a `research(PERF-02):` artefact after the `decision(PERF-02):` register commit.

---

## 7. The Phase D protocol

**7.1 One scope, one policy, one envelope, one window.** Every timed run of every change uses the recorded protocol verbatim (plan §4.1): one fresh disposable `theiss` dashboard per run (`POST /dashboards/packages/theiss/apply`); one managed batch of eleven members declared `extension: "csv.gz"`, uploaded sequentially, finalized, polled to terminal; one process, one attempt; the same images; the accepted policy byte-identical; the container envelope re-read at run time and recorded. **The before and after of one change must sit inside one exclusive host window** (plan §2/§5). A run taken while another lane's suite executes is *not run*, not a slow run.

**7.2 The baseline is the first deliverable.** Before any licensed change: `n ≥ 3` runs at the unchanged revision in the window, reporting for each run `store_ms`, `T1`, `options_ms`, `overlap_ms`, peak worker RSS, and the per-component spans with the temporary instrumentation of Phase A §6.2 (route 3, reverted before the checkpoint, proven by `git diff --quiet -- src tests alembic`). The **spread is recomputed here** as `(max − min) / median` on `store_ms` — the same statistic Phase A used, so the two are comparable — and it is stated in the record before any change is attempted. **Phase A's 98.84 % must not be carried forward as the threshold:** it is the signature of the contended window the plan declares inadmissible, and using it would revert every candidate by arithmetic.

**7.3 The significance threshold, and how it binds.** D1's rule: an effect that does not exceed the spread of the runs being compared is **not demonstrated and reverted**. Therefore:
- the comparison set is the `n ≥ 3` before runs *and* the `n ≥ 3` after runs of the same change, in the same window;
- the threshold is the **larger** of the two spreads and is stated with the decision;
- a change is **accepted** only if its `store_ms` reduction exceeds that threshold *and* every invariant holds;
- a change whose component span collapses but whose `store_ms` reduction is inside the threshold is **reverted** and reported as *mechanism confirmed, effect not demonstrated* — the mechanism evidence is kept, the code is not;
- the T1 effect is reported **absolutely (seconds) and in percent on a stated denominator**, with the denominator named explicitly (`store_ms`, run-1's `finalize→terminal` window, or PERF-01's T1 — never mixed, §1.4).

**7.4 One change at a time, in the licensed order.** L1 → L2 → L3 → L4. No second change is started before the first is accepted or reverted. A reverted change leaves the tree clean (`git diff --quiet -- src tests alembic` exits 0) before the next begins. Each change is one `perf(PERF-02):` commit; the register commit `decision(PERF-02):` is the first commit after the Phase A/B tree-check baseline and is followed only by `research(PERF-02):` artefacts commits and `perf(PERF-02):` code commits (D7's `git log` validation).

**7.5 The revert rule, stated as a trigger rather than a judgement.** Revert, without further argument, when any of these fires: `store_ms` effect ≤ threshold; a stored row count other than 677,349 on this corpus; more than one `published_revision` increment; more than one commit; a `complete_publication` result shape change; any byte difference in the stored `dims`, `metrics` or `__mkobi_coverage`; any acceptance where a refusal was the previous answer; peak worker RSS outside 512 MiB on any single run; `options_ms`/`overlap_ms` meaning moved; a stage-event field changed without the same-delivery documentation update; a prepared-record hash difference; or the falsifier named for that change in §5.2.

**7.6 Per-change invariants, proven by test and not by prose.** After every change: `.\Makefile.ps1 test-select tests/dashboard_packages/test_batch_publication.py tests/dashboard_packages/test_batch_stage_timing.py tests/dashboard_packages/test_batch_preparation.py tests/dashboard_packages/test_batch_null_aggregates.py`; the package suite; `tests/dashboard_packages/test_dashboard_query_coverage.py tests/test_aggregate_row_caps.py tests/test_migration_index_policy.py`; `lint`; `typecheck`; `check`. The four frozen artefacts stay byte-identical to `df0d98c9` (`git diff --quiet df0d98c9 -- …` with an explicit `$LASTEXITCODE` check). The licensed scope touches no index, so `test_migration_index_policy.py` and the migration policy page are expected to be untouched — and that expectation is itself checked.

**7.7 Commit classes D7 permits, in order.** (1) `decision(PERF-02):` — the two register rows alone, `git show --name-only --format=` exactly `docs/00-overview/decision-register.md`. (2) `research(PERF-02):` — Phase C artefacts (this file), and the Phase D measurement record as it is written. (3) `perf(PERF-02):` — one per licensed change, in the licensed order. Anything else in `git log --format=%s <baseline>..HEAD` fails the delivery check.

**7.8 The measurement record.** `.ai/research/386-publication-optimisation.md` carries: the licensed-scope plan as executed (with any licence left unspent and why), one before/after block per applied change with median, range, spread and the accept/revert decision, the rejected candidates with the measurement that rejected each, the falsifier result for each (including the decode/construction split from D-4), and the residual list with each component's measured share and the components the licence never touched.

---

## 8. Warnings, required fixes and advisory recommendations

### Warnings

| # | Warning |
|---|---|
| W-1 | **The threshold problem is structural, not incidental.** Two of the four licensed changes are below the best spread this workload has ever recorded (8.1 % publication). A protocol whose noise floor exceeds the effect it measures cannot accept small changes; the licence survives only because L3's band (14–28 %) and L4's (13–21.7 %) clear it. Any future `PERF` task on this path inherits the same constraint and must budget for a quiet window, not just for runs. |
| W-2 | **`execute_ms` is mislabelled in Phase A and in two of the three lanes.** It is not "DB upsert round-trip": ≈ 25.7 % of it (≈ 7.5 % of `store_ms`) is a client-side `json.dumps` on a half-core worker. Every arithmetic built on `execute` as "server time" — including the GIN share, the prefetch ceiling, and the index-maintenance attribution — is off by that amount. The label propagates into any document that restates it. |
| W-3 | **The clone diagnostic cannot price the arbiter or the live GIN.** It replays a bulk `INSERT` into a fresh table with default `fastupdate`, not the flush-shaped upsert into a populated 1.68 GB index inside one long transaction. Its ratios are valid for what they measured; its 54.6 % is not a transferable per-row constant, and all three lanes transfer it. |
| W-4 | **`store_ms` does not describe a re-publication.** Every flush inserted (`Conflicting Tuples: 0`), the additive probe was skipped on all eight graphs, and `merge_additive_metrics` never executed. The append path, its key rendering, `_existing_metrics_by_key`'s `dims::text` join and the second full staging read in `detect_append_overlap` are all unmeasured by this corpus. A Phase D conclusion drawn from fresh-dashboard runs does not extend to `TRR-R8`'s real workload. |
| W-5 | **`idx_scan = 0` is inadmissible evidence for any index decision**, by all three lanes' own reasoning. Two index candidates (the GIN and the secondary btrees) were ranked on it and one was ranked first on it. |
| W-6 | **A legacy decision record the index documentation cites does not exist.** `docs/09-database/indexes.md:96` states the GIN is *"retained by decision; a separate decision record (`D-14-B`, plan 14) owns that"*. A drop would supersede a record with no surviving text, so the successor must re-record the ruling rather than cite it. |
| W-7 | **The measurement record's absolute numbers are not comparable across runs.** 239.8 s vs 1,182.8 s for identical work, at identical policy and envelope, is a contended host, not a result. Only shares and within-window before/after comparisons may be quoted. |

### Required fixes (mandatory before Phase D is judged)

| # | Fix | Owner |
|---|---|---|
| R-1 | **Insert the two register rows of §6 verbatim** (`## Capacity and admission`, `## Performance and single-pass processing`) in a commit that stands alone, before any code commit. No implementation starts before they exist (C2, D1). | documentation owner dispatched by the tech lead |
| R-2 | **Re-establish the admissible baseline and spread** in one exclusive host window before the first licensed change (§7.2). Record the spread as the threshold; refuse to proceed under Phase A's 98.84 %. | `386` executor, window granted by the tech lead |
| R-3 | **Append the missing Phase B tree-check entry.** `.ai/tmp/386/phase-a-b-tree-checks.log` holds one entry (`phase=A`); A6 and G-PERF-A require an `phase=B` entry as well. Append it now (append-only; never overwrite), or record at the verdict that G-PERF-A is partially proven with the missing input named — it must not be silently counted as passed. | `386` executor, re-checked by the validator |
| R-4 | **Withdraw Phase A's ranked candidate 1 and 5 from the input list** in the optimisation record: the GIN ranking is superseded by §4's gate and §5.3's exclusion, and the digest key is rejected (§3 R-1), not de-ranked. A candidate list that still ranks a forbidden change invites its implementation. | Phase D record |
| R-5 | **Correct the `execute_ms` label** wherever the measured split is restated (the optimisation record; any `docs/` page that repeats it). The number stands; only the component it names is wrong. | Phase D record, and the docs owner if a page restates it |

### Advisory recommendations (optional, not conditions)

| # | Recommendation |
|---|---|
| A-1 | Run the D-4 split measurement (decode vs construction) **inside L3's before run**, using the instrumentation already in place. It costs nothing extra, it converts L3's 14–28 % band into a point estimate, and it falsifies or confirms lane 1's 0.5-CPU bridge, on which three other closures rest. |
| A-2 | Record the two `pgstattuple` / `avg(octet_length(dims::text))` queries of D-2 as an operator step in the successor's scope. They are read-only, they take seconds, and they decide whether the largest relation's growth debt is real or is bloat. |
| A-3 | When the presence gate of §4 is authored, seed its populated standalone dashboard **from the retained corpus** rather than from a synthetic generator, so the row width and dimension cardinality match the deployment the index has to serve. |
| A-4 | Add the `publication_ms − store_ms − options_ms − overlap_ms` figure to the stage event's reporting surface (or to the Phase D record, if a new field is out of scope). It is the only first-order publication cost the current split cannot see, and it is currently invisible by construction. |
| A-5 | Correct `docs/09-database/indexes.md` to name `?` as an emitted operator and to state that the presence statement's access path is unverified at scale (§8 DOC-1, below). A documentation page that contradicts the code is the cheapest possible defect to fix and the most expensive to inherit. |
| A-6 | Correct the `AggregatedData.__table_args__` comment at `aggregated_data.py:78` — *"JSONB requires cast to text for uniqueness"* is false as written; `jsonb` has btree and hash operator classes and a unique btree on the column is expressible. The text form is defensible for other reasons (one byte string, one collation rule, deterministic rendering), and a successor must inherit the reason, not the error. |

### Findings classification

| Type | Findings |
|---|---|
| **SPEC-DEVIATION** | The A6/G-PERF-A two-entry tree-check requirement is unmet (one entry, R-3). Phase D's significance threshold is not established at the required quality at the time of the decision — an A4/G-PERF-B consequence carried into §7.2 as a precondition (R-2). |
| **BEST-PRACTICE** | L1–L4 (§5.2); the presence gate of §4; the `execute_ms` attribution correction (§1.3); the four-refusal requirement for the additive check (§1.2). |
| **DOC-UPDATE** | `docs/09-database/indexes.md:92-135` contradicts `aggregated_data_repo.py:860` (A-5); `aggregated_data.py:78`'s comment is false in PostgreSQL 19 (A-6); the `execute_ms` label in Phase A (R-5); the `D-14-B` citation with no surviving record (W-6). |

---

## 9. Reproduction of this validation

Read-only. No stack, no container, no test run.

1. **Call sites** — `src/mkobi/data/storage/manager.py:449`, `:881-884`, `:891-898`, `:956-1016`, `:1037-1050`, `:1116-1135`, `:253-291`; `src/mkobi/data/processing/package_batch.py:999-1100`; `src/mkobi/models/ingestion_batch.py:546-558`, `:599-667`, `:691-717`; `src/mkobi/workers/ingestion_batch_worker.py:319-335`, `:382-429`, `:505-564`, `:1114-1227`; `src/mkobi/db/repositories/aggregated_data_repo.py:842-877`; `src/mkobi/services/data_service.py:702`; `src/mkobi/services/dashboard_service.py:879`; `src/mkobi/services/effective_filters.py:323-379`; `src/mkobi/db/models/aggregated_data.py:50-86`.
2. **Gates** — `tests/test_filter_values_consistency.py:1330-1416`; `tests/dashboard_packages/test_audience_index_migration.py:250-283`; `tests/dashboard_packages/test_batch_publication.py:378-511`, `:2195-2530`.
3. **Phase A evidence** — `.ai/tmp/386/run1-result.json` (counts, `wall_seconds = 292.146`), `run1.jsonl` (the 89-flush capture), `clone_diag.sql` (the `INSERT` replay and the default-`fastupdate` GIN), `clone-diag.out` (367,597.942 / 167,004.780 / 90,322.140 / 75,730.777 / 2,510.417 ms), `phase-a-b-tree-checks.log` (one entry), `run_import.ps1` (`wall_seconds` measured from `finalize` to terminal).
4. **Arithmetic** — every `[D]` figure above states its operands inline; the two that correct the reports are §1.3 (`15.74 µs × 1.686 = 26.5 µs = 25.7 % of a 103.3 µs/row `execute``) and its consequences (`0.546 × 21.7 % = 11.8 %`; `103.3 − 26.5 = 76.8 µs = 21.7 %` as the hideable window).
