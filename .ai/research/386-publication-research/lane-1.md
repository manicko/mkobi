# 386 — Publication path research, lane 1 (PERF-02, Phase B)

- **Task:** `386` — audit, research, decide and apply the publication phase's dominant term.
- **Phase:** B, lane 1 of 3. Independent session; no view of lanes 2 and 3.
- **Repository / tree:** `C:\py_dev\mkobi\.worktrees\neon-pixel` at `6e29a202`. Phase A measured at `5a6fafe7`.
- **Access:** read-only on source, tests and docs. Nothing under `src/`, `tests/`, `alembic/`, `docs/` was edited. The only files this lane wrote are this report and four microbenchmark scripts under `.ai/tmp/386/` (the task's declared scratch home).
- **Inputs verified rather than accepted:** `.ai/research/386-publication-architecture.md` (Phase A), `.ai/tasks/todo/386-re-derive-publication-dominant-term.yaml`, `.ai/plans/97-publication-capacity-and-test-environment.md`, `.ai/research/357-theiss-old-new-input-benchmark.md`.

**Evidence labels.** **[M]** measured this lane (microbenchmark or a command run here). **[D]** derived by arithmetic from Phase A's or this lane's measurements. **[C]** read from the code, tests or docs. **[V]** verified against official PostgreSQL 19 documentation (Context7 `/websites/postgresql/19`). **[I]** inference with its basis stated. **[U]** unavailable without running the stack, which this lane does not do.

---

## 0. Verdict in one paragraph

Phase A's split reconciles and its three top-level terms are real, but its **attribution inside two of them is wrong in a way that changes the ranking**. Measured here: **~65 % of the "staging read + record construction" term is not a read at all** — it is `aggregate_record` building **eight pydantic models per row** (53.9 µs/row, of which 41.4 µs disappears when the same byte-identical record is built as plain dicts and projected into the same pydantic type with `model_construct`) — and **~85 % of the "Python write-side" term is four per-row passes of which one is provably dead work, one is a duplicate of another, and the fourth re-parses with pydantic a structure the same process built and validated a few steps earlier**. Both closures are quantitative, not qualitative: the microbenchmarks account for **93.6 %** of the off-thread staging span and **103.8 %** of the four write-side spans once the cgroup's 0.5-CPU wall/CPU factor is applied (§3.3, §4). On that evidence **~46 % of `store_ms` is per-row Python object work that can be removed without changing one stored byte, one guarantee, one schema object or one resource limit** — which reorders Phase A's list: the GIN drops from first to fourth, and the arithmetic Phase A gives it (43 % of the insert) is 2.7× its actual ceiling (15.9 % of `store_ms`). The GIN ranking fails for a second, sharper reason: **the gates the task names cannot detect its removal** (§1.4), and two tests Phase A did not name *would* go red.

---

## 1. Required check 1 — the GIN ranking

**Phase A's claim.** `idx_aggregated_data_dims_gin` was never scanned (`idx_scan = 0`), GIN maintenance is 54.6 % of the clone insert, therefore drop it first.

**Verdict: partly agree, and the ranking must move to fourth.** The mechanism is real and the index is the largest measured index-maintenance object. The justification and the arithmetic are both weaker than stated, and the question the task actually asks — whether the named gates would catch a regression — has the answer *no*.

### 1.1 Is `dims ? key` served by the current `jsonb_ops` GIN?

**[V]** In the operator class, yes: `jsonb_ops` indexes exactly six operators — `@>`, `@?`, `@@`, **`?`**, `?|`, `?&`. **[C]** In the statement that actually runs, no. `dimension_presence_statement` builds three `EXISTS` subqueries that each carry `dashboard_id = :id` **and** the key test (`src/mkobi/db/repositories/aggregated_data_repo.py:841-877`). The dashboard predicate is available from three narrow btrees (`idx_aggregated_data_dashboard_id` 31 MB, `idx_aggregated_data_dashboard_graph` 35 MB) and bounds the scan to one dashboard's slice; the GIN is global and, for a key present in every row (the only keys the readiness rule can even ask about are dimension keys), its posting list is the whole 5 M-row table. The planner therefore takes the dashboard prefix and applies `dims ? …` as a filter — **[C]** which is exactly what the repository's own plan test asserts and what the index documentation records:

- `tests/test_filter_values_consistency.py:1408-1413` asserts of the real statement: `"Seq Scan" not in presence_plan`, `"Index" in presence_plan`, `"dashboard_id" in presence_plan`, `"dims ? " in presence_plan` — no GIN.
- `tests/test_filter_values_consistency.py:1399-1416` asserts the GIN **only** for a bare `SELECT 1 WHERE dims ? 'field' LIMIT 1` — a statement shape with no dashboard predicate that the application never issues.
- `docs/09-database/indexes.md:92-135` states: "*It is currently unused by the application, and that is a recorded, accepted state… The index is unreachable from the emitted predicate forms*", and that the negative branch of the presence probe "**scans the dashboard's slice, which the design records as the accepted cost**".

So the only consumer of `?` is the **degraded arm** of the readiness rule, reached only for a filter field whose published vocabulary is silent (`effective_filters.py:363-372`, gated by `present_filter_names`), and even it is served by the dashboard prefix. **[I, high]** `idx_scan = 0` is therefore consistent with the GIN being decision-retained rather than load-bearing, but it is *also* consistent with "no read ran", which Phase A already concedes. The stronger fact is the plan test: on the real statement the GIN is not in the plan.

### 1.2 Can any other index class serve the predicate?

| Candidate | Verdict |
|---|---|
| `jsonb_path_ops` GIN | **Cannot serve `?` at all [V]**: the class supports only `@>`, `@?`, `@@`. It would additionally be **smaller and better-selective than `jsonb_ops` [V]**, so it is the right class *if* any GIN is kept — but it cannot answer key existence by the `?` route. Whether a rewrite to `dims @? '$.key'` is index-extractable is **[U]/[I, medium]**: the docs state the index extracts `accessor_chain == constant` clauses from the pattern, and a bare existence path carries no such clause, so I would not assume it is reachable without a plan capture. |
| btree expression indexes over a bounded field set | Works but is the wrong trade: `(dims->>'f') IS NOT NULL` does not match the `?` predicate text, so the statement would have to be rewritten per field; a partial index `… WHERE dims ? 'f'` matches, but for a field present on every row it is as large as `idx_aggregated_data_dashboard_graph` and adds a maintained index per filter field. It converts one global index into N dashboard-local ones — better asymptotics, more write objects. |
| a maintained presence table | The only shape that is both **exact** and **O(1)**: `(dashboard_id, field)` rows written once per publication inside the same transaction, answering all three questions the statement asks (`has_rows`, `key_present`, `legacy_key_present`). Cost: a new derived structure that must be maintained on every write path and cleared on `OVERWRITE`; blast radius is the A-1 invariant and a new coupled surface. Not a `386`-sized change. |
| the dashboard-keyed btrees | What already happens. Positive branch: first match, cheap. Negative branch: scans the dashboard slice (~85 k rows on this corpus), which the design already records as the accepted cost. |

**Conclusion.** Nothing else is needed to serve the predicate *as it is emitted*. The GIN is not the only candidate because it is load-bearing; it is a candidate because it is the largest object the write path carries for no measured read return.

### 1.3 Phase A's arithmetic for this candidate is 2.7× too high

Phase A writes: "*if the GIN is ~55 % of that insert, removing it removes on the order of 0.55 × 0.79 ≈ 43 % of the server insert time*". That multiplies the GIN's share of the insert by the index-maintenance share **of the same insert** — a double count. The GIN's share of the clone insert is already 54.6 % of FULL (`200,593.2 / 367,597.9`), so the ceiling is

> **0.546 × 29.18 % = 15.9 % of `store_ms`** (run 1: 38.2 s of 239.8 s; median: 0.546 × 26.02 % × 1,182.8 s ≈ 168 s).

and that ceiling still overstates it, because `execute` is **not** all server work: the 8 000-row document is `json.dumps`-ed client-side inside the same span (measured here at **15.1 µs/row [M] ≈ 10.2 s of CPU over the corpus [D]**, and §5 item 2 argues it is ~4 % of run-1 `store_ms`). Subtracting it leaves **≤ 13.6 %**. A realistic expectation is 8–12 %.

### 1.4 Would the named read-path gates detect a regression if the GIN were dropped?

**No. None of them would.** This is the answer the task asks for, and it is a defect in the gate set rather than in the candidate:

| Named gate | What it asserts | Why it cannot see the GIN |
|---|---|---|
| `test_refusal_states_the_limit_and_coverage_follows_the_pre_count_census` | refusal text, grouped-row counts, coverage attachment | pure answer assertions; no plan, no latency, no presence probe |
| `test_refusal_states_the_same_coverage_as_the_complete_chart` | the same coverage either side of the row cap | same |
| `test_reduction_refusal_boundary_sits_exactly_at_the_true_count` | the `true − 1` / `true` boundary | same |
| `TestAggregateRowCaps` | allocation/bound arithmetic, statement **counts** (`tests/test_aggregate_row_caps.py:450-499`) | an index drop changes no statement count |
| T2 protocol | server `duration_ms` + payload bytes for one warm request, eleven charts, audience `W 30-50`, no other filters | **the presence arm is never issued**: `audience` has a published vocabulary, so `filter_fields_readiness` answers from `present_filter_names` and never calls `dimension_presence` (`effective_filters.py:361-366`) |

And the two tests that *do* pin the GIN are outside the named set:

- `tests/test_filter_values_consistency.py::TestReadinessProbePlans::test_both_probe_arms_reach_their_indexes` asserts `idx_aggregated_data_dims_gin in key_plan` (line 1416). It would fail. It is in no named gate and no `tests_to_run` line of `386`.
- `tests/dashboard_packages/test_audience_index_migration.py:274-280` asserts the exact set of pre-existing `aggregated_data` index names, including `idx_aggregated_data_dims_gin`. It would fail — and it **is** inside `.\Makefile.ps1 test-select tests/dashboard_packages`, which *is* a `386` gate, so the drop would go red there for an unrelated reason (an inventory fixture), not for a read regression.

**The gate that must be added** (this is the deliverable of check 1): *a presence-arm access-path and latency gate, run on a populated `aggregated_data`, with `enable_seqscan` at its default*. It must (a) execute `dimension_presence_statement` for a field whose vocabulary is silent so the degraded arm is actually reached, in **both** branches (key present / key absent — the negative branch is the expensive one), (b) capture `EXPLAIN (ANALYZE, BUFFERS)` before and after on the same row count, and (c) be joined by a T2 variant carrying one filter bound to a vocabulary-silent field. Without those three, `idx_scan = 0` and "the GIN was dropped" cannot be told apart from "the negative branch started scanning six times further".

### 1.5 The mechanism Phase A did not name, and why it matters for the estimate

**[V]** GIN has `fastupdate = on` and `gin_pending_list_limit = 4 MB` by default; when inserts push the pending list past the limit the cleanup runs **in the inserting backend** ("*foreground cleanup operations can be avoided by increasing `gin_pending_list_limit` or making autovacuum more aggressive*"), moving the entries into the main structure in bulk.

**[I, high]** The publication is one uncommitted transaction, so autovacuum cannot clean the pending list for the duration; every cleanup is foreground. At ~10 `jsonb_ops` entries per row (5 keys + 5 values for this package's `dims`) and ~10 bytes per pending entry, one 8 000-row flush adds ~0.8 MB and the 4 MB limit is crossed roughly **every fifth flush — ~17 forced cleanups in 89 flushes**. That predicts periodic tail spikes, which is the shape Phase A measured (`p50 1,399 ms`, `p90 2,427`, `p99 3,185`, `max 3,783`) and could not explain.

This matters twice: it says the GIN's cost is **not** proportional to the flush and cannot be inferred from a fresh-build clone, and it gives Phase A's own stored data a free falsifier — if the tail is pending-list cleanup, the `NO-GIN` clone's per-flush distribution should lose its tail while its median barely moves. Phase A has those distributions and did not compare them.

---

## 2. Required check 2 — the 1.68 GB `((dims)::text)` unique btree

**Verdict: disagree with the framing.** The size is not a symptom of the `::text` expression, and the digest Phase A proposes is a trade in exactness that the task forbids.

**Is it a normal shape?** **[V]** PostgreSQL 19's `jsonb` *does* support btree and hash indexes ("*usually useful only if it's important to check equality of complete JSON documents*"), and only B-tree indexes can be unique. So a `UNIQUE (dashboard_id, graph_id, dims)` is legal and `ON CONFLICT` can infer it, because inference matches a column or an expression exactly. The `::text` cast is therefore a **convention, not a requirement** — it is inherited from the model comment at `src/mkobi/db/models/aggregated_data.py:78` ("*JSONB requires cast to text for uniqueness*"), which is **false as written**. It costs a `jsonb_out` rendering per row on the arbiter path, but it is not what makes the index large.

**What makes it large is the key width.** 1,676 MB over ~4.3 M rows is ≈ 390 B/row **[D]** against a 1 KiB budget; my synthetic Theiss row canonicalises to **188 bytes [M]**, so the real average is the same order. Any faithful key — `dims` btree or `dims::text` — carries those bytes. There are exactly three ways to stop paying for them:

| Alternative | Exact? | Cost to `APPEND` semantics and `dims` identity | Verdict |
|---|---|---|---|
| unique btree on `(dashboard_id, graph_id, dims)` instead of the cast | **yes**, byte-for-byte the same identity: `jsonb =` and canonical-text `=` agree once every scalar has been canonicalised to a string (`_canonicalize_dim_scalar`), because no numeric normalisation can differ | conflict target text changes in three call sites; stored bytes unchanged; saves one `jsonb_out` per row | **acceptable as a micro-optimisation**, expected inside the noise; not worth a migration on its own |
| `(dashboard_id, graph_id, digest(dims::text))` | **no** — probabilistic identity | breaks the injectivity rule as written (`_canonicalize_dim_scalar` docstring: "*two logically distinct categories may never share one stored identity*"). A collision silently merges two categories and corrupts every later additive merge of that key — the exact failure DP-103 exists to prevent | **do not take** |
| surrogate dimension table (`dims_id` integer, uniqueness proved on a small dictionary, `dims` kept for reading) | **yes** — assigned by the database, injective by construction | the conflict target becomes `dims_id`; the *stored grain and canonical aggregate identity* move, which the task's `out_of_scope` names as an input, not a variable | **correct engineering, out of scope for `386`**; this is the shape a successor milestone should inherit |

The honest summary: the 1.68 GB btree is the **binding growth constraint** Phase A correctly identifies (its §4, "more rows") and it is **not** affordable to fix inside this task's licence. Phase A ranked it 5th, which is right; what is wrong is calling the `::text` form abnormal.

---

## 3. Required check 3 — staging at 37.3 %

**Verdict: agree it is the largest single term; disagree that it is a serialisation boundary in the sense that word implies.** The Polars side is cheap. The Python side is a per-row object factory.

### 3.1 What the code actually does per row

`iter_prepared_graph_chunks` (`src/mkobi/data/processing/package_batch.py:1053-1100`) reads a prepared part with `pl.scan_parquet` → `CSVLoader.checked_batches` → `collect_batches(chunk_size=2 000, engine="streaming")`, then for each row calls `aggregate_record` (`:1031-1050`), which calls `_stored_coverage` (`:999-1028`). Per row that constructs **[C]**:

- 2 × `PairObservation` (each with an `after` validator checking the sums/joint-count relation),
- 4 × `MeasureObservation` (each `Field(ge=0)`),
- 1 × `AggregateCoverage` (an `after` validator that materialises `marginals`, `joints`, and per-pair marginal lookups),
- `model_dump(mode="json")` of that object,
- 1 × `PreparedAggregateRecord` (`frozen`, `extra="forbid"`) whose `metrics` values are validated against the **union** `float | None | dict[str, Any]`.

Eight pydantic model instantiations, two multi-branch validators and one dump, per row, 677 349 times.

### 3.2 The measurement that separates decode from construction

**[M]** `.ai\tmp\386\lane1_microbench.py` and `lane1_bench_record.py`, CPython 3.13.14 / pydantic 2.13.4 / Polars 2.2.0 on this host, 20 000 calls, median of 5–7 batches:

| Shape | µs/row |
|---|---:|
| production `aggregate_record` (8 models) | **53.9** (2nd run 63.7, spread is host noise) |
| same coverage model, outer record via `model_construct` | 52.5 |
| plain dicts, projected into `PreparedAggregateRecord` via `model_construct` — **byte-identical, asserted** | **12.5** |
| `iter_rows(named=True)` projection alone | 5.4 |
| `to_dicts()` | 5.2–6.4 |
| columnar `to_dict(as_series=False)` + `zip` (dicts / tuples) | 4.7 / 2.4 |

**[M]** The plain-dict record is **byte-identical** to the production record (`dims`, `metrics` and type all compare equal) — so 41.4 µs/row of the 53.9 is *model machinery*, not contract content.

### 3.3 The closure that proves the attribution

**[D]** Run 1 (the least-contended run) staging span = **85 713.5 ms**. The worker cgroup is `NanoCpus=500 000 000`, so single-threaded Python is throttled to half a core and **wall ≈ 2 × CPU** for a CPU-bound span: 85.7 s wall ⇒ **≈ 42.9 s CPU**, i.e. **63.4 µs of CPU per row**. The microbenchmark's projection + record = (5.4 + 53.9) = **59.3 µs/row = 93.6 %** of that budget, leaving **~4.0 µs/row (6.4 %)** for parquet decode and frame handling.

**Therefore: 65.4 % of the staging term is pydantic record construction (41.4 / 63.4), 8.5 % is row projection, and 6.4 % is the actual read — 0.654 × 35.74 % = 23.4 % of `store_ms` is pydantic alone.** The staging term is not an I/O boundary waiting to be bulk-loaded away; it is an object factory.

### 3.4 What modern practice would actually change

Not "keep it columnar to the database" — the payload is 400 B/row and 677 k rows, which any columnar engine would carry without materialising objects. The change that fits *this* codebase is narrower and cheaper: **construct the record once, from plain dicts, and validate at the seam where the data is untrusted (the prepared-part boundary), not per row on a loop that runs four more times downstream.** The `PreparedAggregateRecord` type can stay exactly as it is — `model_construct` preserves `frozen`, the type and every consumer — so the change is one function plus a schema assertion.

---

## 4. Required check 4 — the 29.3 % inside the write loop

**Verdict: partly disagree.** Two of the four passes are duplicates, one is entirely dead in the common case, and the fourth is genuinely required **in meaning** but is implemented at 15× its necessary cost.

| Pass | Share of `store_ms` (Phase A) | Required per row? | Verdict |
|---|---:|---|---|
| `validate` (`_validate_aggregates` → `_enforce_dims_byte_budget`) | 5.90 % | **yes, once** — the budget must be measured on exactly the text PostgreSQL indexes, and that text depends on the full canonical form | keep the check, **remove the duplication**: this pass canonicalises, and so do the next two |
| `addval` (`validate_additive_metrics`) | 9.67 % | **yes, in meaning** — the value-vs-observation invariant is the APPEND contract | **artefact of the data model**: it calls `coverage_of(dict(metrics))` → `AggregateCoverage.model_validate`, a full pydantic re-parse of an object `_stored_coverage` built and validated **8 steps earlier in the same process** |
| `key` (`_aggregate_key`) | 7.93 % | **no** — not in the case Phase A actually measured | **entirely dead work.** `_merge_additive_chunk` calls `self._aggregate_key(aggregate)` for every row unconditionally (`manager.py:1000-1007`), but when the stored-row probe returned nothing the lookup can never hit. Phase A records the probe was **skipped for all eight graphs** in the measured run ("*Conflicting Tuples: 0 … the probe was skipped because `graphs_empty_at_start` covered all eight graphs*") — so **7.93 % of `store_ms` was spent computing keys for a dictionary that is empty by construction** |
| `doc` (`_canonicalize_dims` in the document builder) | 5.05 % | **yes, once** — this is the value PostgreSQL stores | keep, **fold into the single canonicalisation** |

**[M]** The alternative implementations, priced on the same row (`lane1_bench_checks.py`):

| Replacement | production | candidate | ratio |
|---|---:|---:|---:|
| `validate_additive_metrics` → a dict-level implementation of the same rule | 23.6 µs | **1.57 µs** | **15.0×** |
| three canonicalise passes → one pass returning `(canonical_dict, text)` | 26.3 µs | **10.0 µs** | **2.6×** |

**[M]** The dict-level rule was **behaviourally compared** on four probes — a value with zero observations, observations without a value, a legacy row with no coverage object, and a healthy row — and returns the identical verdict in all four (`refused / refused / accepted / accepted`). The check is never skipped, sampled or weakened; only its representation changes.

**[D]** The same closure as §3.3, applied to the write side: run-1 spans `validate 14 140.3 + addval 23 192.8 + key 19 008.5 + doc 12 099.9 = 68 441.5 ms` wall ÷ 2 = **34.2 s CPU**. The microbenchmark's four passes = 52.4 µs × 677 349 = **35.5 s CPU** — **104 %** of the span, i.e. the span is fully explained and the 0.5-CPU factor is confirmed. Every conclusion in this section therefore rests on a decomposition that reproduces Phase A's own numbers from first principles.

---

## 5. Required check 5 — what Phase A missed that matters at this scale

1. **The 0.5-CPU wall/CPU factor, which doubles the value of every Python second.** Phase A compares wall-time shares against CPU-shaped intuition and therefore systematically underprices the Python candidates and overprices the DB ones. The two closures above (§3.3, §4) are the proof that a CPU-second inside this worker is worth ~2 wall-seconds of `store_ms`. This is not a resource claim; it is a unit conversion, and it is what makes the Python candidates first-order.
2. **The client-side JSON encoding is inside `execute` and is not DB time.** `_write_set_based` binds the whole flush as one document (`manager.py:891-950`); SQLAlchemy serialises it client-side with no custom `json_serializer` (`src/mkobi/db/session.py:254`), i.e. one `json.dumps` of ~8 000 rows per flush. **[M]** priced at **15.1 µs/row** — **10.2 s of CPU over the corpus [D]**, ~4 % of run-1 `store_ms`, sitting inside the term Phase A labels "DB upsert round-trip" and then explains entirely by index maintenance. Phase A's `doc` timer measures `_canonicalize_dims`, not this.
3. **The per-row pydantic factory (checked above) is the single largest removable object in the split, at ~23 % of `store_ms`**, and Phase A's candidate 3 estimates 11–20 % by guessing at Polars-versus-Python before measuring which of the two it is.
4. **`_aggregate_key`'s dead pass (7.93 %)** — Phase A priced the `key` component correctly and never noticed the case in which it is 100 % waste.
5. **Foreground GIN pending-list cleanup** (§1.5) as the mechanism, which explains the per-flush tail Phase A could not and predicts a specific before/after signature in the clone it already ran.
6. **The commit is outside every timer.** `store_ms` ends before `await db.commit()` by design, so the WAL flush of ~677 k rows against eight index relations is attributed to the 16.9 s T1 residual and to nothing else. Defensible, but the split's "reconciles to T1" claim should name it, because at this row count it is the one server cost that is *not* in the 29 %.
7. **What a comparable system would not do at all**: carry a `jsonb_ops` GIN on the hot insert path of a 5 M-row analytical table whose reads never touch it; carry an index that is a strict prefix of another (`dashboard_id` under `(dashboard_id, graph_id)`); and rebuild a validated pydantic document per row on a path that has already validated the same document upstream.

---

## 6. Ranked candidates

Ranking is by **measured or closure-reproduced effect per unit of blast radius**. "Share" is from Phase A §6; "arithmetic" is labelled **[D]**. All four Python candidates leave every stored byte identical, so their blast radius is confined to the code that produces the bytes.

### 1. Remove the dead additive-key pass and collapse three canonicalisation passes into one

- **Mechanism.** (a) In `_merge_additive_chunk`, after the per-row `validate_additive_metrics` loop, if `existing` is empty return `chunk` unchanged: the following loop can only ever read `existing.get(...) is None`, so both the `_aggregate_key` rendering and the per-row dict copy are provably no-ops. (b) Canonicalise `dims` once per row into `(canonical_dict, canonical_text)` and thread both through `_enforce_dims_byte_budget`, `_aggregate_key` and the document builder instead of recomputing.
- **Effect + arithmetic.** `key` = 7.93 % and is **100 % dead** when the probe is empty (it was empty for all eight graphs in the measured run). `validate + doc` = 5.90 % + 5.05 % = 10.95 %, of which the microbenchmark says one pass replaces the pair at 10.0 µs against 14.99 µs (**33 % removable**). **[D]** total ≈ **7.93 + 3.6 = 11.5 % of `store_ms`** — 27.6 s of run-1's 239.8 s, ~136 s of the median 1,182.8 s.
- **Adoption cost.** Small; `src/mkobi/data/storage/manager.py` only; no schema, no migration, no constant moves. Part (a) is a four-line guard; part (b) adds an optional precomputed parameter so `upsert_aggregate` and every generic caller are untouched.
- **Blast radius.** **Canonical `dims` identity (A-2)** is the only guarantee in reach, and it is not endangered: the bytes are produced by the same function and the same `json.dumps` separators. Note the guard's true condition is "chunks whose keys do not overlap stored rows", so the saving is protocol-dependent — 100 % on a fresh dashboard, lower on a repeat APPEND, never negative.
- **Verification.** Golden test over a representative row set asserting `octet_length(canonical_text)` and the stored `dims` are byte-identical to today; identical 677,349 rows; one revision increment; `store_ms` before/after at the recorded policy and envelope with ≥3 runs.
- **Falsifier.** Any byte difference in the conflict key or the stored `dims`; any row-count change; or a `store_ms` effect that does not exceed Phase A's recorded spread.

### 2. Implement the value-vs-observation check at dict level (same rule, 15× cheaper)

- **Mechanism.** Replace the `coverage_of(...)` → `AggregateCoverage.model_validate(...)` round trip inside `validate_additive_metrics` with a straight read of `metrics[COVERAGE_KEY]["measures"][name]["observed"]` and the existing two refusal arms. The function's meaning, signature, call sites and refusal behaviour are unchanged; `coverage_of` remains for the read path.
- **Effect + arithmetic.** `addval` = 9.67 % of `store_ms`; measured 23.6 → 1.57 µs/row (**15.0×**), so **[D] ≈ 9.0 %** removable — 21.6 s of run 1, ~125 s of the median.
- **Adoption cost.** Small; `src/mkobi/models/ingestion_batch.py`; store-independent, so no schema and no call-site change.
- **Blast radius.** **APPEND additive semantics** — the invariant's *meaning* is the only thing near it, and it is preserved by construction; the differential comparison in §4 shows identical verdicts on both refusal arms and on a legacy row.
- **Verification.** A differential test that runs both implementations over a generated corpus (healthy, zero-observation, observations-without-value, legacy, empty-coverage, negated pairs) and asserts identical accept/refuse sets; the existing additive-merge module tests; identical 677,349 rows.
- **Falsifier.** Any row the two implementations judge differently, or a `store_ms` effect below the spread.

### 3. Stop constructing pydantic models per row on the publication record path

- **Mechanism.** Build the record from plain dicts inside `aggregate_record` / `_stored_coverage` and project it into the **unchanged** `PreparedAggregateRecord` with `model_construct`; keep the coverage *contract* enforcement where it belongs — at the prepared-part boundary and at the write boundary — instead of at every row on a cold loop.
- **Effect + arithmetic.** Staging is 37.30 % (median) / 35.74 % (run 1). Measured record cost 53.9 µs → 12.5 µs, **byte-identical**: 41.4 µs/row = 28.0 s CPU = **56.1 s wall** of run 1's 85.7 s staging span (§3.3 closure). **[D] ≈ 23 % of `store_ms`** (run-1: 56 s; median: 0.234 × 1 182.8 s ≈ 277 s). This is the largest single removable object in the whole split and it exceeds Phase A's own 11–20 % estimate for the same candidate.
- **Adoption cost.** Medium; `package_batch.py` plus the `__mkobi_coverage` contract documentation. It is the one candidate here that touches the prepared-record producer.
- **Blast radius.** **The `__mkobi_coverage` contract and prepared-record semantics.** Mitigation: `model_construct` keeps the type, the field types and every consumer; the byte-equality assertion in §3.2 is the proof that nothing downstream can observe the change.
- **Verification.** Hash the yielded record stream (`hashlib.sha256` over `repr` of each record's `dims`/`metrics` in order) before and after over the full corpus and require equality; identical 677,349 rows; T1.
- **Falsifier.** One differing record hash. Also: if Phase D measures the staging span unchanged, the 0.5-CPU factor is wrong and §3.3 must be re-derived — that would falsify the arithmetic in candidates 1 and 2 as well, so measure the unit factor once, first.

### 4. Drop `idx_aggregated_data_dims_gin` — with the gate it is missing

- **Mechanism.** `DROP INDEX` in a revision; remove the `Index(...)` entry from `AggregatedData.__table_args__`.
- **Effect + arithmetic.** **[D] ≈ 0.546 × (29.18 % − ~4 % client encode) ≈ 13.6 % ceiling**, realistically **8–12 % of `store_ms`**. Not the 43 % Phase A states (§1.3).
- **Adoption cost.** Medium, and **larger than Phase A says**: a revision under `docs/09-database/migration-index-policy.md` (which is frozen; `DROP INDEX` is ordinary transactional DDL so it fits, unlike a build), plus updates to `tests/test_filter_values_consistency.py::TestReadinessProbePlans` and `tests/dashboard_packages/test_audience_index_migration.py` — the second is inside a `386` gate, so its failure is an inventory assertion, not a read regression, and must be resolved by amending the fixture, not by loosening the gate.
- **Blast radius.** **The read path**, narrowly: the degraded presence arm's negative branch moves from "GIN says no globally" to "scan this dashboard's slice", which the design already records as the accepted cost. No completeness, exactness, atomicity, idempotency or APPEND exposure.
- **Verification.** The three named coverage/refusal cases, `TestAggregateRowCaps`, and T2 — **plus the new gate of §1.4**, which is the only evidence that can distinguish "no dependence" from "no read ran". `EXPLAIN (ANALYZE, BUFFERS)` of `dimension_presence_statement` in both branches on a populated table; `tests_to_run` green including `tests/dashboard_packages`.
- **Falsifier.** The negative branch of the presence statement becomes materially slower than the recorded per-request budget on a populated table, or any T2 variant with a vocabulary-silent filter regresses beyond the spread. Also: if the `NO-GIN` clone reproduces the same per-flush **tail** (p90/max) as `FULL`, the pending-list mechanism is wrong and the 54.6 % is not the GIN.

### 5. Move the flush to a temp-table stage and merge set-based (attack the `execute` term from the server)

- **Mechanism.** `CREATE TEMP TABLE … ON COMMIT DROP` in the publication transaction, `copy_records_to_table` the flush into it (binary COPY, one row per aggregate, columns typed), then a single `INSERT … SELECT … ON CONFLICT (dashboard_id, graph_id, ((dims)::text)) DO UPDATE SET metrics = excluded.metrics`. Removes the client `json.dumps` (15.1 µs/row) and the server's `jsonb_to_recordset` document parse; keeps one transaction, one commit, one conflict target, the same rows.
- **Effect + arithmetic.** Client encode ~4 % of `store_ms` **[D]** plus an unmeasured server-side JSON parse of ~270 MB across 89 flushes. Expect **3–8 %**, wide because neither the parse nor `jsonb_to_recordset`'s cost is separated in Phase A's captures. **This is a hypothesis with a named measurement, not an established effect.**
- **Adoption cost.** Medium–high: a new write shape in `_write_set_based` beside the existing one, plus the temp-relation lifecycle and its interaction with the retry/rollback path.
- **Blast radius.** **Publication atomicity** — a temp relation inside the same transaction is atomic with it, but the failure path must drop it deterministically, and `pg_temp` growth counts against the db container. No change to identity, conflict target or merge semantics.
- **Verification.** Capture `EXPLAIN (ANALYZE, BUFFERS)` of both shapes at 8 000 rows on the same populated state; separate client-encode time before/after; identical 677,349 rows; `store_ms` with ≥3 runs.
- **Falsifier.** `execute` moves less than the spread, or db-side RSS/`work_mem` spills appear, or the client encode is not in fact a material part of `execute`.

### 6. Rider on candidate 4, not a candidate of its own: drop `idx_aggregated_data_dashboard_id`

- **Mechanism.** It is a strict prefix of `idx_aggregated_data_dashboard_graph` for reads and for the `dashboard_id` foreign key's cascade; `idx_aggregated_data_graph_id` is **not** redundant (a graph alone is not a prefix).
- **Effect + arithmetic.** 31 MB of ~2 050 MB of index footprint ⇒ ~1.5 % of index maintenance ⇒ **~1.2 % of `store_ms`** **[D]** — below the baseline's 8.6 % T1 spread, so it cannot be demonstrated alone. Fold it into candidate 4's revision or leave it.
- **Blast radius / falsifier.** Read path and FK planning; falsified by any read whose plan loses an index it used.

---

## 7. Do not take

| Proposal | Why not |
|---|---|
| Any CPU, memory, replica, timeout, cap or budget increase; raising `gin_pending_list_limit`; raising `maintenance_work_mem` | `PERF-R3`. The pending-list limit may be *named* as evidence of what a different envelope would buy (§1.5); it may not be applied. |
| Digesting the conflict key (`md5(dims::text)`, `hashtextextended`, any hash) | Breaks the injectivity rule the whole APPEND semantics rest on: a collision merges two categories silently and corrupts every later additive merge of that key. The exact form is a surrogate dimension id, which re-opens the stored grain — `out_of_scope` for `386`. |
| Skipping, sampling or truncating `validate_additive_metrics` | It is the value/count invariant. Candidate 2 makes it 15× cheaper **without** removing a single comparison; that is the only acceptable direction. |
| Replacing `ON CONFLICT DO UPDATE` with a plain `INSERT` for `graphs_empty_at_start` graphs | Tempting — the licence already exists — but unusable: **[V]** the uniqueness check is performed **by the index insertion itself** (`UNIQUE_CHECK_YES`, "immediately"), so a plain insert performs the same btree descent into the same 1.68 GB arbiter. The clause adds bookkeeping, not the probe, and the saving is inside the noise. |
| `synchronous_commit = off`, `jit` changes, `UNLOGGED`/`TEMPORARY` for the *target* table, `fillfactor` tuning | Durability or planning trades for an unmeasured gain; the measured run had **zero conflicting tuples**, so the HOT-update argument does not apply to it. |
| Partitioning, `CLUSTER`, `VACUUM FULL` | Schema/operator changes that do not reduce per-row index work for a single-dashboard load, or are one-off maintenance that does not change the amortised cost. |
| Changing `PUBLICATION_ROWS_PER_WRITE`, `ROWS_PER_STATEMENT` or the flush shape to reduce statement count | 89 statements already amortise to ~0.28 % of `Σflush`; the coupling to the bind-document size and the statement bound is explicitly a must-land-together change for no measured return. |
| Dropping the GIN on `idx_scan = 0` alone, without §1.4's gate | The gate set the task names cannot tell "unused" from "unmeasured", and two unnamed tests pin the index. |
| Any change to the single commit, the advisory-lock discipline, `graphs_empty_at_start` or the `(dashboard_id, graph_id, dims)` identity | See §9. |

---

## 8. Where the accepted baseline's assumptions no longer hold at this scale

1. **A-6 ("the table's global indexes fit the working set well enough") is already false.** The arbiter is 1.68 GB against `shared_buffers = 128 MB` — 13× the cache. Phase A says so in its §4 and then still uses a fresh-build clone ratio as if the arbiter were cache-resident; the clone cannot reproduce the random-IO term, and Phase A itself labels the unique index's 4.0 % a lower bound. At this scale the DB term is **under-attributed**, exactly as the worker term was.
2. **The baseline treats the DB term as server execution.** It is server execution *plus* a client-side serialisation of the whole flush (~4 % of `store_ms`), on a worker with half a core. The 69.2 % / 29.2 % split is right; the label is not.
3. **The baseline treats the worker as waiting, not working, during publication.** At this scale the worker is the bottleneck for ~66 % of `store_ms`, and its half-core quota makes every Python second cost two wall-seconds. Phase A's ranking does not apply that conversion, which is why the Python candidates look small there and are first-order here.
4. **`357`'s scaling law no longer describes this phase.** Ingestion CPU scales with source rows (3.13× on elapsed, 3.17× on `prepare`), but *publication* scales with **published rows × per-row Python + per-row index work**. The published-row descriptor (1.78×) predicts publication; the eligible-fact ratio (2.43×) does not. Any capacity statement about publication must be derived from stored rows and per-row cost, not from input size.
5. **`MAX_CANONICAL_DIMS_BYTES = 1024` is not the growth driver, and treating it as one mislocates the future debt.** A representative row canonicalises to **188 bytes [M]** — well inside the budget — yet still yields ~390 B/index entry. The driver is the dimension *text itself* (Cyrillic, 2 bytes/char, five dimensions), not the ceiling on it. Raising or lowering the budget changes nothing at this corpus.
6. **"The GIN is declared, unused, and retained by decision" was formed at fixture scale**, where maintaining it was immaterial. At 89 flushes it is 54.6 % of the insert. The decision was right for its environment and is now the largest single object in the write.
7. **The bimodality question was asked on the wrong axis.** The per-flush distribution cannot separate index-maintenance regimes from page-cache pressure; the pending-list periodicity (§1.5) is a ~5-flush cycle, which is exactly the structure that would look like "one continuous right-skewed distribution" in an 89-point sample.

---

## 9. The one thing I would refuse to change

**The canonical `dims` identity and its exact conflict target — `(dashboard_id, graph_id, ((dims)::text))` over the byte-canonical dimension document.**

Every candidate in §6 is safe *only because* that identity is exact and provable. The dead-key guard is sound because the key is a function of bytes that never move. The single canonicalisation is sound because the text the budget measures is the text PostgreSQL indexes. The plain-record candidate is sound because the record's `dims`/`metrics` are byte-identical to the model's. And every schema-level speedup I was asked to evaluate — digest the key, shorten it, surrogate it — attacks precisely this property in exchange for write speed, and each one fails the injectivity rule or re-opens the stored grain.

So: I will make **the code that produces the identity** as cheap as it can be, and I will not make **the identity** smaller. If the 1.68 GB arbiter must eventually shrink, it shrinks by giving the dictionary its own table and proving injectivity by construction — not by hashing the tuple and hoping.

---

## 10. Reproducibility

All four harnesses are under `.ai/tmp/386/`, are pure functions of the installed packages, start no container and open no database.

| Purpose | Command |
|---|---|
| Per-row cost of the four write-side passes and the staging record | `.venv\Scripts\python.exe .ai\tmp\386\lane1_microbench.py` |
| Row-projection and document-serialisation shapes (Polars) | `.venv\Scripts\python.exe .ai\tmp\386\lane1_bench_staging.py` |
| Dict-level additive validation, with the four probe cases | `.venv\Scripts\python.exe .ai\tmp\386\lane1_bench_checks.py` |
| Plain-dict record projection, with the byte-equality assertions | `.venv\Scripts\python.exe .ai\tmp\386\lane1_bench_record.py` |

Environment: CPython 3.13.14, pydantic 2.13.4, Polars 2.2.0, AMD Ryzen 7 250 (the PERF-01 host), uncontended, no cgroup limit. Absolute figures vary ±20 % with host load (the production record measured 53.9 µs and 63.7 µs on two runs); every conclusion above is stated as a **ratio** (15.0×, 2.6×, 4.3×) or as a share of Phase A's own measured span, and both closures in §3.3 and §4 reproduce Phase A's numbers from those ratios.

**What this lane did not and could not measure [U]:** server-side `execute` time and its client/server separation on an uncontended host; the `NO-GIN` per-flush distribution; the negative branch of `dimension_presence_statement` on a populated table; the server-side cost of `jsonb_to_recordset` versus a COPY stage; and the commit. Each is named with the measurement that would settle it, not assumed.
