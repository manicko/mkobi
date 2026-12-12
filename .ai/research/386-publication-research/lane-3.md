# 386 — Phase B, lane 3: how an analytical publication path of this kind is built

- **Task:** `386` (PERF-02), Phase B, independent researcher lane 3. Two sibling lanes received the same brief in separate sessions; this lane saw neither their reports nor their working notes.
- **Repository / revision read:** `C:\py_dev\mkobi\.worktrees\neon-pixel`, HEAD `6e29a202`; tree clean over `src tests alembic`.
- **Mode:** read-only on source, tests and docs. No edit, no stack, no migration, no file written outside this report. Optional routers that are not raw-file tools remain irrelevant because every claim below is either read from the tree, re-derived from Phase A's retained captures, or measured by an in-process benchmark of **this worktree's own functions** (no database, no container, no network).
- **Question:** how is an analytical publication path of this kind built in modern practice so that it is both reliable and fast — and what should this repository adopt?
- **What this lane was asked to do:** verify Phase A (`.ai/research/386-publication-architecture.md`) rather than accept it.

Evidence labels: **[M]** measured (this lane, or re-derived from Phase A's retained captures), **[D]** derived by arithmetic from a measurement, **[C]** read from source, **[I]** inferred, **[U]** unavailable without a stack.

---

## 0. Verdicts on the five required checks, in one place

| # | Check | Verdict | One-line reason |
|---|---|---|---|
| 1 | The GIN ranking (`idx_scan = 0` ⇒ drop/narrow first) | **Disagree with the ranking; agree with the measurement** | The GIN is not write-only decoration. `dims ? key` is served by `jsonb_ops` and by **no other index class** (PG 19: `jsonb_path_ops` does not support `?`). It backs the readiness predicate's *negative* branch, and **none of the named read-path gates executes that predicate** — so a GIN drop would pass every named gate while turning a bounded probe into a scan of a 677 k-row dashboard slice. |
| 2 | Is a 1.68 GB `((dims)::text)` unique btree normal? | **Its shape is normal; its cause is not diagnosed; the digest remedy is forbidden by D3** | Text-expression arbiters are the ordinary JSONB upsert shape and the only order-insensitive exact key PG offers without a schema change. But 390 B/row against ≈204 B/row expected from a 132 B canonical `dims` is unexplained (wider average row *or* ~2× bloat). A hash digest is a **trade in injectivity** — exactness — and dims values are untrusted CSV input, so a collision is both a data-corruption and an adversarial path. Phase A's #5 must be withdrawn as a candidate, not ranked. |
| 3 | Is staging (37.3 %) the right architecture for 677 k rows? | **Disagree with the framing** | It is not a Polars decode cost and it is not a serialisation boundary that should be *removed*; it is **per-row Pydantic object construction on the critical path**, plus the fact that it is strictly serialised with the DB round trip. `to_dicts()` — Phase A's proposed mechanism — is worth 0.5 µs/row, i.e. nothing. Two different fixes are worth 15–29 % each. |
| 4 | Which of the four per-row passes are genuinely required? | **`addval` required; `validate` required but duplicated; `key` is dead in the measured workload; `doc` is a second copy of `validate`** | `_aggregate_key` renders for every row even when `existing == {}` — measured **19,008.5 ms = 7.93 % of `store_ms`** of provably unused work. `validate` and `doc` canonicalise the same `dims` twice. `addval` is a 20.8× Pydantic tax over an equivalent hand-written check, but skipping it is forbidden and wrong. |
| 5 | What Phase A missed | **Five items, one of which is the largest single lever in the whole path** | See §6. The headline: the publication serialises 37 % of CPU-bound staging against 29 % of DB wait on a 0.5-CPU worker, so `store_ms` is a **sum of phases that could overlap**; and the largest measurable object is a per-row coverage object built twice per row. |

**Total verified weight of Phase A's split:** the run-1 table reproduces *exactly* from the retained capture (§1). Phase A's arithmetic is sound. Its **ranking** and one of its two remedy mechanisms are not.

---

## 1. Verification of Phase A's measurement before using it

Phase A's run-1 component table was re-aggregated independently by this lane from `.ai/tmp/386/run1.jsonl` (89 `flush` records + 1 `gate` record, 677,349 rows):

| Component | Phase A | this lane | Agreement |
|---|---:|---:|---|
| `flush_ms` (89) | 140,744.1 | 140,744.1 | exact |
| `validate_ms` | 14,140.3 | 14,140.3 | exact |
| `addval_ms` | 23,192.8 | 23,192.8 | exact |
| `key_ms` | 19,008.5 | 19,008.5 | exact |
| `doc_ms` | 12,099.9 | 12,099.9 | exact |
| `execute_ms` | 69,970.5 | 69,970.5 | exact |
| `probe_ms` | 483.1 | 483.1 | exact |
| `graphs_exist_ms` | 479.6 | 479.6 | exact |
| `flush_lease_ms` | 686.4 | 686.4 | exact |
| staging (`staging_ms_cum` final) | 85,713.5 | 85,713.5 | exact |
| assembly (`assembly_ms_cum` final) | 4,724.4 | 4,724.4 | exact |
| gate | 3.0 | 2.97 | exact |

**[M] The split is real and Phase A's median shares are the right reproducible quantity.** So this report treats the *shares* as fixed and argues only about mechanism, attribution and ranking.

Per-row unit costs implied by run 1 (677,349 rows), used throughout this report:

| Component | ms (run 1) | µs/row | share of `store_ms` |
|---|---:|---:|---:|
| staging read + record construction | 85,713.5 | **126.5** | 37.3 % |
| `_validate_aggregates` (`validate`) | 14,140.3 | 20.9 | 5.9 % |
| `validate_additive_metrics` (`addval`) | 23,192.8 | 34.2 | 9.7 % |
| `_aggregate_key` (`key`) | 19,008.5 | 28.1 | **7.9 %** |
| document assembly (`doc`) | 12,099.9 | 17.9 | 5.1 % |
| upsert round trip (`execute`) | 69,970.5 | 103.3 | 29.2 % |
| everything else | 24,685.5 | 36.4 | 10.3 % |

**No absolute number below is compared across environments.** Savings are quoted as a share of `store_ms` first; a T1 projection is always written as `≤ share × 69.2 %` and labelled a bound, because a saving inside `store_ms` can never move more of T1 than the publication owns.

### 1.1 An in-process measurement of the per-row functions (this lane)

The split cannot separate Polars decode from Python record construction, and it cannot price a remedy without a change. This lane therefore benchmarked **the repository's own functions** in-process (CPython 3.13.14, Polars 2.2.0, Pydantic 2.13.4, this worktree's code), with a representative Theiss row: 5 dimensions (Cyrillic category/advertiser/brand), 4 measures, 4 observed-count columns, 2 duration pairs, `__mkobi_eligible_facts`. Best of 3 × 20,000 iterations.

| Function (exact symbol) | µs/row (host, 1 thread) |
|---|---:|
| `iter_rows(named=True)` → list of dicts | 5.31 |
| `to_dicts()` | 4.81 |
| `aggregate_record(row, dims, measures)` *(dims + metrics + `_stored_coverage`)* | **58.2** (67.0 inside the decode loop) |
| `PreparedAggregateRecord(dims=…, metrics=…)` | 5.4 (8.6 inside the loop) |
| `_enforce_dims_byte_budget` | 12.87 |
| `_canonicalize_dims` alone | 5.29 |
| `_canonicalize_dims` + `json.dumps` | 12.56 |
| `StorageManager._aggregate_key` | 13.52 |
| `validate_additive_metrics` | **28.23** |
| same value/count check, hand-written dict walk (§6.2) | **1.36** |
| `dict(metrics)` copy alone | 0.24 |
| `json.dumps(metrics)` | 13.35 |
| document list build (8,000 rows) | 0.65 |
| `json.dumps` of the 8,000-row document | 15.74 |
| Emitted shapes | coverage 374 B · metrics 500 B · dims 132 B · 8,000-row document **5,451,560 B** |

**How to read these:** the host is not the 0.5-CPU cgroup, so the *absolute* values do not transfer. Two things do:

1. **Ratios between functions** — they are all CPU-bound Python on the same interpreter, so the container multiplies them by one common factor. Calibration: the four write-side functions measured 59.9 µs/row on the host versus **101.0 µs/row** measured in run 1 — a container factor of **≈1.7×**. That factor is the bridge this report uses, and it is a *derived* bridge, not a measured one.
2. **Structural attribution** — the record-build functions (`aggregate_record` + `PreparedAggregateRecord` + `iter_rows`) sum to **81.0 µs/row host**, which at the calibrated 1.7× is **≈138 µs/row** against a measured staging component of **126.5 µs/row**. That is an over-estimate, so the honest claim is a *bound*: **per-row Python object construction is 50–90 % of staging, and Polars decode is the minority.** Phase A's framing — "Polars decode plus per-row Python record construction" — names the two halves without ordering them; the ordering is the whole decision, and the ordering is Python.

**[U] Not separable without a run:** the exact decode/construction split inside `iter_prepared_graph_chunks`. The measurement that settles it is one instrumented run with `time.perf_counter()` around `checked_batches` iteration versus the inner record loop; Phase A had the instrumentation in place and did not split this component. This report does not assign the difference by guess.

---

## 2. Check 1 — the GIN ranking

### 2.1 What the predicate actually is

`aggregated_data_repo.py:842-877` builds

```
SELECT EXISTS(SELECT 1 FROM aggregated_data WHERE dashboard_id = :d AND dims ? :field) ...
```

with an explicit comment (`:857-860`) that the `?` operator is bound as text **specifically so the `jsonb_ops` GIN can serve it**. Its only caller on the read path is `effective_filters.py:367`, inside `filter_fields_readiness`, and only for a field whose **published filter vocabulary is silent** (`:361-372`). So:

- On a healthy, fully published dashboard the presence statement **never executes**: `present_filter_names` names every requested field and the loop `continue`s.
- It executes on the **degraded arm**: a legacy row, a mixed-generation dashboard, a field stored under a pre-cutover name, a field present with a JSON `null`, or a refusal/absence probe.

`_dashboard_filter_conditions` (`:528-530`) records that the *filter* predicates use `->>`, which "leaves `idx_aggregated_data_dims_gin` unreached". So the GIN has exactly one consumer in the entire codebase, and it is the readiness rule's negative branch.

### 2.2 Can any other index class serve it? (verified against the PG 19 manual)

**[C] Official PostgreSQL 19 documentation, `8.14.4 jsonb Indexing` and `65.4.2 Built-in Operator Classes`, fetched for this report:**

- `jsonb_ops` (default) supports `?`, `?|`, `?&`, `@>`, `@?`, `@@`.
- `jsonb_path_ops` **"does not support the key-exists operators"** — only `@>`, `@?`, `@@`.

So:

| Alternative | Serves `dims ? key`? | Verdict |
|---|---|---|
| `jsonb_path_ops` GIN (narrower, "usually much smaller") | **No** — `?` is unindexable under it | A silent plan regression: correct answer, unbounded cost. |
| Expression index per bounded field, `(dims ->> 'f')` | **No** — `->>` returns SQL `NULL` both for an absent key and for a present JSON `null`, and the readiness rule deliberately distinguishes those (`aggregated_data_repo.py:799-801`) | Cannot be faithful. |
| Expression index per bounded field, `(dims -> 'f') IS NOT NULL` | Yes, per field | One index per declared field, maintained on every row, and the field set grows with every new template (Phase A §4 already flags that debt). Rejected: it trades one GIN for *n* btrees. |
| `@? '$.field'` jsonpath + `jsonb_path_ops` GIN | **Possibly** (jsonpath existence returns true for a JSON `null` value; `@?` is index-supported) | **MEDIUM/LOW confidence — unverified.** Requires a bound constant jsonpath per key, correct quoting/escaping for arbitrary field names, and an `EXPLAIN` proving the index is used for existence rather than falling back to a scan. Cheap to test (seconds on the retained DB), not established here. |
| Maintained presence table `(dashboard_id, graph_id, field)` | Yes — and it answers *faster* than the GIN | The only option that removes the write cost **and** keeps the read cheap. Cost: a new writer obligation (A-1), a migration, and a read-contract change. |

### 2.3 Would the named read-path gates detect a regression if the GIN were dropped?

**No — not one of them exercises the predicate.**

| Gate named in `386` | Exercises `dims ? key`? | Why it passes after a GIN drop |
|---|---|---|
| `test_refusal_states_the_limit_and_coverage_follows_the_pre_count_census` | No | Asserts value *coverage* (`unavailable_reason`, counts) on materialised rows; never calls `dimension_presence`. |
| `test_refusal_states_the_same_coverage_as_the_complete_chart` | No | Same. |
| `test_reduction_refusal_boundary_sits_exactly_at_the_true_count` | No | Asserts the refusal boundary against the true count. |
| `tests/test_aggregate_row_caps.py::TestAggregateRowCaps` | No | Caps, pagination and filtered/unfiltered totals; no silent-vocabulary case. |
| **T2 protocol** (11 charts, audience `W 30-50`, empty brand scope, warm) | **No** | Its filter fields all have a published vocabulary on a completed Theiss import, so `present_filter_names` names them and the presence arm is skipped by construction. |
| `tests/test_migration_index_policy.py` | No | Policy/drift only; a dropped index that the model still declares would surface as drift *if* the model is not changed in the same delivery — a schema-consistency check, not a read-cost check. |

Two tests *outside* the named set would fail on a naive drop, and both are **shape assertions, not regression gates**:

- `tests/test_filter_values_consistency.py:1328-1416` (`TestReadinessProbePlans`) asserts `"idx_aggregated_data_dims_gin" in key_plan` with `enable_seqscan = off`. It proves the index exists and is reachable, on a **three-row table**.
- `tests/dashboard_packages/test_audience_index_migration.py:274-280` asserts the exact pre-existing index-name set includes the GIN.

Both would be "fixed" by editing the expectation, and neither would tell anyone that the readiness probe now scans a dashboard's whole slice.

### 2.4 What the drop would actually cost, and why the number matters anyway

**The GIN's write cost is first-order and its read cost is a cliff.**

- Write side: **54.6 % of the clone insert** (Phase A §6.6, `FULL 367,597.9 − NO-GIN 167,004.8 = 200,593.2 ms`) ⇒ **≤ 0.546 × 29.18 % ≈ 15.9 % of `store_ms`** [D], of which only the server portion of `execute` is affected, so this is an upper bound.
- Why so expensive for so small an index: **107 MB / 4.3 M rows ≈ 25 B/row** [D, from Phase A's own table]. A 25 B/row index cannot be expensive because of page I/O; it is expensive because `jsonb_ops` **constructs one hashed entry per key and per value** — roughly ten per row for a canonical 5-dimension document — on every insert. The cost is a **flat per-row CPU constant**, which is exactly the shape the clone measured. That also corrects Phase A's "more rows" debt model: the GIN's cost is *per row*, not *per accumulated row*.
- Read side: for a field **absent** from the dashboard (the negative branch, which the docstring itself calls "the accepted cost of the readiness rule"), the alternatives are (a) GIN: look up `? = 'field'`, return nothing — bounded, milliseconds; or (b) dashboard-prefixed btree + filter: read every heap tuple of that dashboard to test `?`, because `dims` is not in the index. At this corpus one dashboard is **677 k rows × ≈1.2 KB/row ≈ 800 MB of heap** [D, 5.2 GB / 4.3 M rows] on a 1-CPU database. That is the difference between a millisecond and tens of seconds, in the path whose entire purpose is to answer "is this field addressable?".

**So Phase A's #1 is a correct measurement attached to an unproven premise** (`idx_scan = 0` was sampled in a window with no dashboard read — Phase A says so itself), and the remedy is gated by a read path no named gate touches.

### 2.5 The gate that must be added

A GIN licence needs a gate that **executes and prices** the degraded arm, not one that asserts an index name exists:

1. **A T2 variant with one silent field.** Same eleven-chart request, plus one filter field that has no published vocabulary (a field present in `dims` with only JSON `null` values, or a legacy pre-cutover key). Assert the same payload bytes and record `duration_ms`. Without this, T2 cannot see the presence arm at all.
2. **A cost gate on the statement itself, at corpus scale.** `EXPLAIN (ANALYZE, BUFFERS)` of `AggregatedDataRepository.dimension_presence_statement(...)` against a populated 677 k-row dashboard for (a) a present field and (b) an absent field, asserting **rows examined and shared buffers** remain bounded — not that an index name appears. Cost regressions on the negative branch are what a drop produces; the existing test asserts the opposite property (that *some* index is reachable) and cannot catch it.
3. Run both **before** and **after** any index change, inside the same exclusive host window, on the same populated store.

Note that even a perfect gate would not license the *replacement* inside `386`: `docs/09-database/migration-index-policy.md` §1/§5 is frozen and any populated-deployment index **build** needs the out-of-band operator route, which the task explicitly pushes to a planner-authored successor task. A GIN **drop** is expressible in-transaction; a replacement is not. That asymmetry makes "drop now, replace later" a two-release hole in the read path, which is exactly the thing D3's "no trade" clause exists to prevent.

---

## 3. Check 2 — the 1.68 GB `((dims)::text)` unique btree

### 3.1 Is the shape normal?

**Yes.** A unique expression index on `((dims)::text)` is the ordinary way to give a JSONB column a deterministic, order-insensitive document identity that `ON CONFLICT` can infer, and the code is explicit about why the key must be the *stored* bytes (`manager.py:253-277`, `:842-845`). Nothing here is exotic.

Two corrections to the premises recorded around it, though:

- **The model comment is inaccurate.** `aggregated_data.py:78` says *"JSONB requires cast to text for uniqueness"*. It does not: the PG 19 manual states *"`jsonb` also supports `btree` and `hash` indexes. These are usually useful only if it's important to check equality of complete JSON documents"* [C]. `UNIQUE (dashboard_id, graph_id, dims)` is expressible and its equality is complete-document equality. Whether the text form is *better* is genuinely arguable — text comparison is a single byte string under one collation rule, while jsonb btree compares element-wise with per-element collation rules and numeric equality (`1 = 1.0`), which is a *weaker* identity under a nondeterministic collation. So the text form is defensible; the *stated reason* is wrong. That matters because a successor decision that inherits the wrong reason will "fix" a non-problem.
- **The size is undiagnosed.** 1,676 MB / 4.3 M rows = **390 B/row** [D]. A btree leaf entry for a 132-byte canonical `dims` — 8 B header + 16 B `dashboard_id` + 16 B `graph_id` + ≈134 B varlena text + 4 B itemid, × 1/0.9 fillfactor — is **≈204 B/row** [D]. The gap is either a much wider average row (the channel-mix grain carries more keys, and Cyrillic values are 2 B/char in UTF-8 — plausible) or **≈2× bloat** from deleted/replaced dashboard rows never reclaimed. Phase A attributed the whole 1.68 GB to "more rows" without separating the two. The separating measurement is one read-only query pair: `SELECT avg(octet_length(dims::text)) FROM aggregated_data` and `pgstattuple('uq_aggregated_data_dashboard_graph_dims')`. If it is bloat, `REINDEX CONCURRENTLY` is an *operator* action with no code change and a direct arbiter-locality benefit — and it would change Phase A's whole "more rows" debt model.

### 3.2 The alternatives and what they cost

| Alternative | Smaller key? | Cost to `APPEND` semantics | Cost to `dims` identity (injectivity) |
|---|---|---|---|
| **Digest column** `dims_hash` (md5/sha256-16) unique on `(dashboard_id, graph_id, dims_hash)` | Yes, ~90 % | `ON CONFLICT` still merges the right row *unless a collision occurs*; on collision, `DO UPDATE` silently adds one category's measures into another's row | **Breaks the injectivity rule.** A digest is collision-resistant, never collision-free, and `dims` values arrive from uploaded CSVs — untrusted input. md5 collisions are constructible; even 128-bit sha256-truncation leaves a *legal* (if astronomically unlikely) silent merge. Adding `... WHERE aggregated_data.dims = excluded.dims` converts corruption into a **silently dropped row** — a completeness break instead of a correctness break. Both are forbidden by D3. |
| **Normalised array key** `text[]` of `key=value` pairs, unique on `(dashboard_id, graph_id, dims_pairs)` | ~20 % | None — exact element equality | Exact and injective, but needs an `IMMUTABLE` SQL function behind a generated column, and saves ~20 % of an artifact whose *fresh-build* share is 4 %. Not worth the migration risk. |
| **Surrogate dimension table** (`dims_id` integer FK) | Yes | None | Exact. But it re-introduces a join on every read (`dims->>` predicates would need the JSON back, so you keep both copies) or a rewrite of the whole read path. A star-schema shape is right for a warehouse; it is wrong for a key-value aggregate table read through JSONB predicates. |
| **Partition `aggregated_data` by `dashboard_id`** | No, but **shrinks the index each publication probes** to one dashboard's share | None — the unique key already contains `dashboard_id`, so the constraint stays exact on a partitioned table | None — `dims` identity untouched | 
| **Do nothing (keep `((dims)::text)`)** | — | — | — |

**The decisive point for `386` is not size, it is the arbiter probe.** Phase A's clone diagnostic measures the unique btree at **4.0 % of a fresh build** — an artificially cheap number, because a clone builds into a growing, cache-resident structure, while the live publication probes a 1.68 GB index against `shared_buffers = 128 MB` once per row (677,349 arbiter probes). Partitioning is the only alternative above that reduces **the index actually probed**, it is exact, and it endangers none of the six guarantees — but it is a schema decision, not an index revision, and it is far outside `386`'s licensed scope.

**Verdict on check 2:** the shape is normal, the size is not yet explained, and **the digest remedy must be withdrawn** (not merely de-ranked) because it is a trade in exactness under D3. The partitioning direction is the honest successor decision, and it should be recorded with the `pgstattuple` measurement that says how much of the 1.68 GB is real.

---

## 4. Check 3 — staging (37.3 %)

### 4.1 What the 85.7 s actually is

`iter_prepared_graph_chunks` (`package_batch.py:1053-1100`) per 2,000-row frame does:

```
for row in frame.iter_rows(named=True):
    records.append(aggregate_record(row, graph.dimensions, graph.measure_ids))
```

and `aggregate_record` (`:1031-1050`) per row builds a `dims` dict, a `metrics` dict, and `_stored_coverage(row, measures)`, which (`:999-1028`) constructs **1 `AggregateCoverage` + 4 `MeasureObservation` + 2 `PairObservation` = 7 Pydantic models**, runs the `counts_within_their_population` model validator over them, then `model_dump(mode="json")` — and then `PreparedAggregateRecord`, itself a `BatchContract(BaseModel)` with two union-typed dicts (`ingestion_batch.py:546-558`), validates the result again. **Nine Pydantic objects per row, × 677,349 = 6.1 M model constructions and validations, all to produce a dict that is immediately re-validated at the store.**

### 4.2 It is not decode, and it is not a boundary that should be removed

- **[M]** `aggregate_record` alone is **58.2 µs/row** on the host; the whole record build with `iter_rows` and `PreparedAggregateRecord` is **81 µs/row**. Calibrated at the measured 1.7× container factor that is ~138 µs/row against staging's measured **126.5 µs/row** — i.e. the Python construction plausibly accounts for **all** of staging, and certainly for its majority. Polars decode of a 3 MB / 20 k × 20 frame is a small fraction.
- **[M]** The proposed substitute in Phase A's candidate #3 — `frame.to_dicts()` instead of `iter_rows(named=True)` — is worth **0.50 µs/row**, i.e. **≈0.34 s of a 239.8 s `store_ms` = 0.14 %**. It is a real micro-optimisation and a rounding error at this scale. Phase A's stated mechanism would not move the component it targets.
- **[C]** The boundary is *not* a real serialisation boundary between subsystems: `PreparedAggregateRecord`/`PreparedGraphChunk` have exactly one producer (`iter_prepared_graph_chunks`) and one consumer (`store_prepared`, confirmed by `grep` across `src`), they exist only in process, and no other caller ever sees them. Modern practice validates a stream **against a frame-level schema**, not by materialising a validated object per row: the columnar engine can assert the same invariants vectorised, in Rust, and can name the offending row.

### 4.3 The structural finding Phase A missed: the phases do not overlap

`store_prepared` (`ingestion_batch_worker.py:1188-1214`) awaits `to_thread(next_chunk)` and then awaits the flush **sequentially**, with `asyncio.shield` and a per-chunk timeout. On the 0.5-CPU worker:

- During staging (37.3 %), the database is idle.
- During `execute` (29.2 %), the worker's CPU is idle — it is awaiting a socket.

`store_ms` is therefore a **sum of two phases that could run concurrently**, on two different containers, using resources each already owns. Modern practice for a producer/consumer load is a **one-slot prefetch**: one staging chunk in flight while the current flush executes. This is not a resource increase (`PERF-R3`): no quota, limit or cap changes; it uses the existing 0.5 CPU during wall-clock time it already pays for. The bound is `min(staging, execute)` = **≤ 29.2 % of `store_ms`**.

The blast radius is confined to the loop's existing concurrency discipline, which is already written for this: the reader is `shield`ed and drained on every exception path (`:1216-1225`), so a prefetch must (a) never cross a graph boundary, (b) be drained on the same path, (c) keep the lease renewal order (`renew_publication` before each chunk read and each flush). One 2,000-row chunk is on the order of **3 MB** [D, 1.5 KB/row], against the 107 MiB of RSS headroom Phase A measured.

---

## 5. Check 4 — the four per-row passes in the write loop

| Pass | Symbol | Genuinely required per row? | Verdict |
|---|---|---|---|
| `validate` | `_validate_aggregates` → `_validate_single_aggregate` → `_enforce_dims_byte_budget` | **Yes** (`dims`/`metrics` type guards are the public-surface contract; the 1 KiB byte bound is the *only* refusal that keeps an over-budget overwrite from leaving a cleared dashboard). But it **renders the full canonical text + UTF-8 encodes it** to compare with 1,024, and the document then canonicalises the same `dims` again. | Required; **duplicated**. 20.9 µs/row measured. |
| `addval` | `validate_additive_metrics` (`_merge_additive_chunk`, `manager.py:989-990`) | **Yes, unskippable** — it is the value/count invariant, and D3 forbids sampling it. | Required; **20.8× more expensive than an equivalent check** (§6.2). |
| `key` | `_aggregate_key` (`manager.py:1001`, `:1010-1016`) | **No.** It renders canonical `dims` + `json.dumps(sort_keys=True)` for every row to look the row up in `existing` — and `existing` is `{}` whenever the publication's `graphs_empty_at_start` covers the graph. | **Dead work in the measured workload.** 19,008.5 ms measured = 7.93 % of `store_ms`. |
| `doc` | `_write_set_based` document assembly (`manager.py:891-898`) | The canonicalisation is required (the stored bytes must be the indexed bytes), but it is a **second** canonicalisation of a value already canonicalised by `validate`. | Required; **duplicated**. |

### 5.1 The two-line removal: `_aggregate_key` is provably unused when `existing` is empty

`_merge_additive_chunk` validates every row, computes `probe`, and then:

```python
existing = (await self._existing_metrics_by_key(...)) if probe else {}
merged = []
for aggregate in chunk:
    stored = existing.get(self._aggregate_key(aggregate))   # ← unconditional
```

When `existing == {}` the lookup can only return `None`, so every `_aggregate_key` call in that branch is a no-op that still costs 28.1 µs/row. Phase A's own run had **`graphs_empty_at_start` covering all eight graphs** and `Conflicting Tuples: 0` on every flush (§6.6), so `probe` was empty for all 89 flushes and **`key_ms = 19,008.5` is entirely wasted**. `test_batch_publication` already covers the non-empty branch, so the hoist's falsifier is a repeat APPEND onto a populated graph, which is an existing test.

Honest bound: this removes dead work **only where the additive probe is skipped** — the first publication of a graph, or a publication into graphs that were empty. That is the dominant case for the measured corpus (and for a fresh dashboard per run, which is the acceptance protocol), and it is a no-op otherwise. It is not a fix for the append case; the append case needs the merge folded into the `ON CONFLICT` clause, which is a structural change (§6.5).

### 5.2 `addval` is right and 20× too expensive

`validate_additive_metrics` (`ingestion_batch.py:711-717`) is a **four-line comparison** — for each measure, a non-null value requires `observed > 0` and a null value requires `observed == 0` — wrapped around `coverage_of(...)`, which is `AggregateCoverage.model_validate`, which rebuilds and re-validates the entire nested structure (7 models, plus the `counts_within_their_population` validator) **for every incoming row**.

- **[M]** `validate_additive_metrics`: **28.23 µs/row**; the identical comparison over the same dict: **1.36 µs/row**. Ratio **20.8×**.
- **[D]** At the measured 34.2 µs/row in the container, ~26.9 µs/row of it is Pydantic. Removing that tax is worth **≈22 s of 239.8 s = 9 % of `store_ms`**.

This is *not* a proposal to weaken the check: the comparison, the refusals, and their messages stay identical. It is a proposal to stop rebuilding a validated object in order to read two integers out of it. The structural invariants (`joint ≤ marginal`, `count ≤ eligible_facts`) live in `AggregateCoverage`'s validators and must keep executing — which is an argument for **moving them, not deleting them** (§6.2).

---

## 6. Check 5 — what Phase A missed

### 6.1 The phases are serialised (largest structural lever) — §4.3

`store_ms` = staging + flush, strictly sequential, on two containers that could work at once. This is the single biggest item Phase A's candidate list does not contain at all, and its bound (29.2 %) exceeds Phase A's #2 and #3.

### 6.2 The coverage object is built twice per row (largest CPU object)

Per row, the coverage contract is enforced **three times**: constructed+validated in `_stored_coverage` (staging), structurally re-validated in `validate_additive_metrics` (write), and (on a conflicting key only) re-validated twice more in `merge_additive_metrics`. On the measured workload the merge path never ran, so the cost is **two full Pydantic constructions of the same 374-byte object per row** — **≈81 µs/row of Python**, i.e. **≈57 % of all Python per row** (staging 81 µs + write-side 60 µs = **≈141 µs/row** host).

The guarantee does not need two of them. `PreparedAggregateRecord` has exactly one consumer (`store_prepared`), and the managed path is the ADDITIVE path, where `validate_additive_metrics` runs on **every** row and `coverage_of` re-runs the full structural validation at the store boundary. A malformed coverage therefore cannot reach the store even if the producer only *shapes* it. That is the split modern practice makes: **the writer boundary owns the guarantee; the producer owns the shape**, and the shape is checked vectorised at the frame level (where a Polars expression can assert `joint ≤ marginal` and `count ≤ eligible_facts` for every row and name the offending row index) rather than 677,349 times in Python.

This is not a trade: nothing that is refused today becomes admissible — provided the store-side check stays exactly as it is, which D3 already requires.

### 6.3 The document is a 5.4 MB JSON serialisation per flush — and it is *not* worth attacking

`_write_set_based` binds one JSONB document per flush. Measured shape: **5,451,560 B per 8,000-row flush** [M]; `json.dumps` of it costs **15.74 µs/row** [M] and happens **inside `execute`** (SQLAlchemy's JSONB processor / asyncpg codec), i.e. part of the 29.2 % round-trip. That is **≈15 % of the `execute` share ≈ 4.4 % of `store_ms`** [D].

It is a real cost, and `jsonb_to_recordset` re-parses every row server-side. But the alternatives (array binds, `COPY` into a `pg_temp` staging table) replace one serialisation with another or add a temp-table write inside the one transaction, for a bounded low-single-digit gain. **Flagged so it is not chased.**

### 6.4 Two of the five secondary btrees are covered prefixes

`idx_aggregated_data_dashboard_id` and `idx_aggregated_data_dashboard_graph` are both prefixes of `idx_aggregated_data_dashboard_graph_audience` (`(dashboard_id, graph_id, (dims->>'audience'))`) and of the unique arbiter. `idx_aggregated_data_graph_id` is **not** redundant — no index leads with `graph_id`, and the `graphs` FK is `ON DELETE CASCADE`. So Phase A's #4 ("up to 20.9 %, realistically 3–8 %") is optimistic by construction: exactly **two** of five are droppable, worth ≤ 20.9 % × 2/5 ≈ 8.4 % of the insert ⇒ **≈2.4 % of `store_ms`** [D]. Cheap (a `DROP INDEX` is in-transaction and instant) and low-risk (the replacement access path is a strict prefix), but small.

### 6.5 What a "modern" publication path would look like, for the record

The shape that would be adopted by a greenfield system, none of it in `386`'s scope:

1. **Columnar ingest, not JSON documents** — `COPY` the frame's columns into a transaction-local staging table, build `dims`/`metrics` with `jsonb_build_object` server-side, then one `INSERT … SELECT … ORDER BY (graph_id, dims::text) ON CONFLICT`. This removes the Python per-row construction *and* gives the unique btree sequential leaf inserts (which the 512 MiB ceiling makes impossible in Python memory — a per-graph sort of 200 k rows is ~60–80 MB, more than the measured 107 MiB of headroom).
2. **Partition by `dashboard_id`** — exact, and it shrinks the arbiter each publication probes; `TRUNCATE PARTITION` replaces `delete_by_dashboard`.
3. **A presence sidecar** instead of a GIN on `dims` — the only shape that removes 16 % of `store_ms` from the write while making the readiness probe cheaper than it is today.
4. **Additive merge in the statement** (`ON CONFLICT DO UPDATE SET metrics = merge(existing.metrics, excluded.metrics)` behind one `IMMUTABLE` SQL function) — removes the read-then-write merge and its key rendering for the append case, which this corpus never exercised.

---

## 7. Ranked candidates

Ranked by **measured effect per unit of risk**, not novelty. "Effect" is the run-1 `store_ms` share; every derived figure says so. Nothing here is licensed by this report — Phase C decides.

### C1 — Hoist the additive key render when there is nothing to probe *(land first)*

- **Mechanism:** in `_merge_additive_chunk`, when `existing` is empty (the graph was empty at publication start, so the probe was skipped), return the validated chunk unchanged and never call `_aggregate_key`. Also skip the per-row `{**aggregate, "metrics": metrics}` copy in that branch.
- **Effect:** **19,008.5 ms = 7.9 % of `store_ms`** [M, Phase A capture, reproduced exactly], removed with no behavioural change. T1 bound ≤ 5.5 %.
- **Adoption cost:** two lines inside one private method; no schema, no migration, no constant.
- **Blast radius:** **none of the six guarantees.** The additive merge itself is untouched; only a provably-unreachable lookup is removed. Liveness: nothing.
- **Verification:** the existing `test_batch_publication` append-onto-populated-graph case stays green; `677,349` rows and one revision increment unchanged.
- **Falsifier:** any row-count change, or any stored `metrics` differing from today on a populated-graph APPEND. (If a change appears there, the hoist was wrong.)

### C2 — Stop building a Pydantic coverage object per row at the record boundary

- **Mechanism:** replace `_stored_coverage`'s 7 Pydantic constructions + `model_dump` with a direct dict construction of the same shape, and make `PreparedAggregateRecord`/`PreparedGraphChunk` plain frozen structures (the construction sites already use keywords). Keep **`validate_additive_metrics` exactly as it is** at the store boundary — that is where the guarantee lives. Add one vectorised Polars assertion per frame for the structural invariants currently enforced by `AggregateCoverage`'s validator (`joint ≤ marginal`, `count ≤ eligible_facts`), which also names the offending row.
- **Effect:** **15–28 % of `store_ms`** [D]. Basis: 81 µs/row host of per-row construction, of which ~90 % is the coverage/wrapper models; staging measured at 126.5 µs/row; calibrated 1.7× container factor. The bound is wide **because Phase A could not separate decode from construction** — see the falsifier.
- **Adoption cost:** one module (`package_batch.py` record assembly), one model class, one golden test. No schema.
- **Blast radius:** the `__mkobi_coverage` **contract** — the guarantee is preserved *only* because the store-side structural validation stays; the recorded invariant is "a malformed coverage never reaches the store", and it still holds. Not touched: atomicity, idempotency, APPEND arithmetic, completeness.
- **Verification:** a golden test that emits a record stream from a fixed 20 k-row frame with both implementations and asserts the JSON is **byte-identical**; a malformed-coverage frame is refused at the store; `677,349` rows; T1.
- **Falsifier:** any byte difference in the emitted stream, **or** an instrumented run showing staging is ≥ 70 % Polars decode — in which case this candidate's effect collapses and Phase A's `to_dicts` idea is the whole of it (≈0.1 %), which would be a `no-go` for the component.

### C3 — One-slot prefetch: overlap the staging read with the flush

- **Mechanism:** keep one `next_chunk` in flight while the previous flush's `execute` is awaited; flush at the graph boundary only after the in-flight chunk is consumed; drain the prefetch on the existing `except BaseException` path.
- **Effect:** **≤ 29.2 % of `store_ms`** [D, bound = the `execute` share, the smaller of the two serialised phases]; realistic 15–25 % (part of `execute` is client-side encode that also burns worker CPU). After C2 lands, staging shrinks and this candidate's ceiling drops with it — so it must be measured **after** C2, never stacked with it.
- **Adoption cost:** medium: one async loop, cancellation semantics, one extra buffer. No new connection, no new task.
- **Blast radius:** **memory** (one ≈3 MB chunk against 107 MiB headroom), **graph contiguity** (A-4), and the **rollback drain** — all three are already modelled by the current `shield`/drain code and must be preserved exactly. No guarantee is traded.
- **Verification:** identical `677,349` rows; per-flush `flush_ms` and `staging` re-measured; peak RSS sampled per run against 512 MiB; a forced-failure test proving the in-flight reader is drained and the transaction rolls back.
- **Falsifier:** `store_ms` not improved beyond the recorded spread, **or** peak RSS above 512 MiB, **or** any stage where a flush spans two graphs.

### C4 — Collapse the duplicated `dims` canonicalisation into one pass per row

- **Mechanism:** canonicalise once at the caller (or in `_validate_aggregates`) and thread the canonical dict **and** its JSON text through the budget check and the document, instead of `_canonicalize_dims` running in `validate` and again in `doc`.
- **Effect:** **≈2.7 % of `store_ms`** [D]: one `_canonicalize_dims` (5.29 µs host) plus the enclosing dumps/encode removed, × 1.7 container factor × 677,349 ≈ 6.4 s.
- **Adoption cost:** small, but it threads a new value through a public method signature — sequence it **after** C2 so the record shape is already settled.
- **Blast radius:** **canonical `dims` identity (A-2)** — the stored bytes must remain byte-identical, including key order and numeric spelling.
- **Verification:** the existing canonicalisation golden cases (`test_storage_manager.py` around `:1289`, `:1549`) plus an assertion that `octet_length(dims::text)` is unchanged for a representative row set.
- **Falsifier:** any byte difference in the stored `dims` or in the conflict key.

### C5 — Drop the GIN, *conditionally*, only after the presence gate exists

- **Mechanism:** `DROP INDEX idx_aggregated_data_dims_gin` plus the matching model change, licensed only by the §2.5 gate.
- **Effect:** **≤ 15.9 % of `store_ms`** [D: 54.6 % of the clone insert × 29.18 % `execute` share], the largest single measured object in the whole path.
- **Adoption cost:** a `DROP` is in-transaction and instant, so it *is* expressible inside `386`. But any **replacement** (presence sidecar, `@?`/`jsonb_path_ops`, per-field partial indexes) needs the populated-deployment out-of-band build that the frozen policy page pushes to a planner-authored successor task — so a licensed drop leaves the readiness rule on a full dashboard scan for at least one release.
- **Blast radius:** **the read path**, specifically the refusal/absence branch, on a 1-CPU database; not completeness, not exactness, not atomicity. `idx_scan = 0` is **not** evidence of no dependence — it is evidence of no read in the sampled window.
- **Verification:** the added gate (T2-with-a-silent-field, plus `EXPLAIN (ANALYZE, BUFFERS)` rows-examined/buffers on `dimension_presence_statement` against a populated dashboard, before and after). Note the two existing plan tests (`test_filter_values_consistency.py:1416`, `test_audience_index_migration.py:274`) will fail on a drop; they assert an index *name*, not a cost, and neither is in the frozen four.
- **Falsifier:** any measurable increase in the negative-branch probe's rows examined or buffers at corpus scale, **or** any T2 variant `duration_ms` regression.

### C6 — Drop the two covered-prefix btrees

- **Mechanism:** remove `idx_aggregated_data_dashboard_id` and `idx_aggregated_data_dashboard_graph`; both `(dashboard_id)` and `(dashboard_id, graph_id)` access paths remain served by the audience expression index and by the unique arbiter's prefix. `idx_aggregated_data_graph_id` **must stay** (leads with `graph_id`; serves the `graphs` FK cascade and `delete_by_graph`).
- **Effect:** **≈2.4 % of `store_ms`** [D: two of five secondary btrees at 20.9 % of the insert × 0.292].
- **Adoption cost:** migration + model change; `DROP` is in-transaction.
- **Blast radius:** read-path **plans** (a scan that used the narrow index now uses a wider one) — not answers. The T2 `duration_ms`/payload comparison and the existing plan tests cover it.
- **Verification:** `EXPLAIN` of each query that had `idx_scan` on the dropped names in Phase A's table (179 and 34 scans), showing the composite is chosen; T2.
- **Falsifier:** any read whose plan falls back to a sequential scan or whose T2 `duration_ms` exceeds the spread.

### Not a candidate in `386`, but the next decision

| Direction | Why it is the right long-term answer | Why not now |
|---|---|---|
| **Partition `aggregated_data` by `dashboard_id`** | Exact (the unique key already contains `dashboard_id`); shrinks the arbiter each publication probes; makes dashboard deletion a `TRUNCATE PARTITION` | Schema decision; needs its own migration plan, FK review and read-path proof. Record it as the successor to C5/C6. |
| **Presence sidecar** | The only shape that removes the GIN's **16 %** from the write *and* makes the readiness probe cheaper than today | New writer obligation (breaks A-1's two-writer invariant unless added to it), plus a read-contract change in the frozen gate family. |
| **`COPY` into a `pg_temp` table + `INSERT … ORDER BY key`** | Removes the per-row Python construction *and* the random arbiter inserts in one move; the sorted load is the classic way to build a btree cheaply | A temp table inside the one publication transaction, a large rewrite of `_write_set_based`, and the sort must stream (a Python-side sort of 200 k rows exceeds the 512 MiB ceiling). |
| **Additive merge inside `ON CONFLICT`** | Removes the read-then-write merge and its key rendering **for the append case**, which this corpus never exercised | New `IMMUTABLE` SQL function = a second owner of the additive rule; the Python `merge_additive_metrics` and the SQL function could diverge. Not without a differential test over a large corpus. |

---

## 8. Do not take

1. **Raising the worker 0.5 CPU / 512 MiB, the DB 1.0 CPU, `shared_buffers`, `work_mem`, the 3,600 s deadline, any budget, cap or timeout.** `PERF-R3` and plan §4.3. They may appear only as evidence of a different envelope, never as a remedy.
2. **Raising `PUBLICATION_ROWS_PER_WRITE`** (8000 → 16,383 is legal — the writer binds *two* parameters, not four per row, so `ROWS_PER_STATEMENT` is a conservative bound, not a protocol limit). It is explicitly frozen, and it is not even a good trade: it halves 89 statements to 45 and saves only per-statement fixed cost (the measured per-flush bookkeeping is 0.28 % of the flush, plus part of the 2.5 % remainder) while doubling the in-flight 5.4 MB document and the buffer RSS. **Effect ≤ ~1.5 % of `store_ms`; forbidden.**
3. **Dropping or narrowing the GIN on the strength of `idx_scan = 0`.** The measurement is real and the GIN is 16 % of `store_ms`, but the premise is unproven and the named gates are structurally blind to the predicate it serves (§2.3). It may be taken **only** behind the §2.5 gate.
4. **Digesting the conflict key (`dims_hash`, md5 or truncated sha256).** A hash is collision-resistant, never injective; `dims` values arrive from untrusted CSV uploads; both failure modes (silent additive corruption, or a silently dropped row via `DO UPDATE … WHERE dims = excluded.dims`) violate D3 and the DP-103 injectivity rule. Its measured insert share is also only ~4 % in a fresh build, so it is not even the win it looks like.
5. **Splitting the publication into more than one transaction, committing between flushes, or parallelising flushes across connections.** Atomicity, the `graphs_empty_at_start` proof, the lease discipline and the per-dashboard advisory lock all assume one transaction and one writer. The DB also has 1 CPU.
6. **`COPY` directly into `aggregated_data`.** No `ON CONFLICT`, so a repeated Load inserts duplicates — an idempotency break, not a speed-up.
7. **Skipping, sampling or truncating `validate_additive_metrics`,** or "validating a sample". Its 9.7 % is the value/count invariant. (Re-implementing the *same* comparison without a Pydantic rebuild is C2's legitimate sibling — a different proposal with a byte-identical refusal set.)
8. **Sorting the publication in Python memory to make the arbiter sequential.** 200 k rows × ~300 B of key plus object overhead exceeds the 107 MiB of measured RSS headroom on a 512 MiB worker. Only a server-side or file-streamed sort could do it.
9. **Chasing the JSON document transport** (array binds, smaller flushes, `jsonb_to_recordset` replacement). Bounded at ≈4.4 % of `store_ms` and every alternative trades one serialisation for another.
10. **Dropping `idx_aggregated_data_graph_id`.** It leads with `graph_id`; it is the `graphs` FK cascade path and `delete_by_graph`'s only access path. Only the two covered prefixes are droppable (C6).
11. **`jsonb_path_ops` as a drop-in replacement for the GIN.** It does not support `?` (PG 19 manual, §2.2). Adopting it silently removes the index from the only predicate that uses it.
12. **Retiring the `((dims)::text)` expression index without a measured replacement.** The 4 % fresh-build figure cannot price the live arbiter probe, and any build on a populated table needs the out-of-band operator route that the frozen policy page keeps outside `386`.

---

## 9. Where the accepted baseline's assumptions no longer hold at this scale

1. **"Publication is an index problem."** At `store_ms` level, index maintenance is **≈23 %** (`0.794 × 29.18 %`) of the phase, not a majority. The 79.4 % figure is a share of a *fresh insert*, and the insert is 29 % of the phase. Two-thirds of `store_ms` is Python and staging, and neither is an index.
2. **Assumption A-6, "the table's global indexes fit the working set well enough."** The unique arbiter alone is 1.68 GB against `shared_buffers = 128 MB` — 13×. The claim can still hold for the *read* path (all reads are dashboard-scoped) but it does not hold for the arbiter probe the publication performs 677,349 times.
3. **The corpus is not representative of an APPEND.** Every flush inserted (`Conflicting Tuples: 0`), the additive stored-row probe was skipped on all eight graphs, and `merge_additive_metrics` never executed. The measured split therefore **does not describe a re-publication at all** — the merge path, its key rendering, and its conflict behaviour are unmeasured, and C1's saving exists *because* the branch is skipped. Any Phase D conclusion about append cost needs its own run.
4. **"`3.665 s per flush` (derived)."** The measured distribution is p50 1,399 ms, mean 1,581 ms, p99 3,185 ms, max 3,783 ms, min 145 ms. A mean over a right-skewed distribution is not a per-flush expectation, and Phase D must use the spread (Phase A's 98.8 % on `store_ms`), never the derived figure.
5. **357's "ingestion CPU scales with rows."** True for preparation, and it is the wrong model for publication: at 0.5 CPU the phase is dominated by **per-row Python object construction** (≈141 µs/row host, ≈57 % of it the same coverage object built twice) and by strict serialisation of two phases that could overlap. The offline probe's µs/row understates the container by the measured **≈1.7×** factor.
6. **"The 1.68 GB unique index is the cost of more rows."** 390 B/row against ≈204 B/row expected from a 132 B canonical `dims` is a 1.9× gap that has not been separated from ordinary bloat. One `pgstattuple` + `avg(octet_length(dims::text))` decides whether the "more rows" debt is real or whether a `REINDEX CONCURRENTLY` would shrink it.
7. **"JSONB requires cast to text for uniqueness."** Not in PG 19: `jsonb` has default btree and hash operator classes and a `UNIQUE` on the column is expressible [C]. The current shape is defensible for other reasons (single-string comparison, one collation rule, deterministic rendering), but the recorded *reason* is wrong and a successor decision must not inherit it.

---

## 10. Constraints check (Phase B criterion B3)

- Worker `0.5 CPU / 512 MiB`, PostgreSQL 19 with `work_mem` 4 MB, one publication transaction under the per-dashboard lock, `dims` inside the conflict key: **respected by every candidate.** C3's prefetch uses the existing CPU quota and ~3 MB of the existing 107 MiB RSS headroom; it raises no limit.
- `PERF-R3`: **no candidate** raises CPU, memory, replicas, timeouts, caps or budgets. C5 and C6 are index *drops*; every index *build* proposed here is pushed to a successor task, as the frozen policy page requires.
- Completeness, exactness, atomicity, idempotency, `APPEND`: **no candidate trades any of them.** C1 removes an unreachable lookup; C2 moves, it does not delete, the structural validation and keeps the store-side check per row; C3 changes concurrency only; C4 preserves the stored bytes; C5/C6 change access paths, not answers. The two candidates that *would* trade exactness (C2's temptation to drop the store-side validation, and #4's digest key) are explicitly refused above.
- Every candidate carries a blast radius and a falsifier (§7).

## 11. Reproduction

Read-only, no database, no container, no file written:

1. **Split verification** — re-aggregate `.ai/tmp/386/run1.jsonl`: group the 89 `event == "flush"` records and sum `validate_ms`, `addval_ms`, `key_ms`, `doc_ms`, `execute_ms`, `probe_ms`, `graphs_exist_ms`, `flush_lease_ms`, `flush_ms`; take the last `staging_ms_cum` and `assembly_ms_cum`. Every value matches Phase A's run-1 column exactly (§1).
2. **Per-row unit costs** — `.venv\Scripts\python.exe -` with the two benchmark blocks in §1.1: build the representative Theiss row (5 dimensions, 4 measures, 2 pairs, `__mkobi_eligible_facts`) and time `aggregate_record`, `PreparedAggregateRecord`, `_enforce_dims_byte_budget`, `_canonicalize_dims`, `StorageManager._aggregate_key`, `validate_additive_metrics` and a hand-written equivalent; then build a 20 k-row Polars frame and time `iter_rows(named=True)` vs `to_dicts()` and both record-build loops, plus the 8,000-row document `json.dumps`.
3. **Operator-side gaps this lane could not close without the stack** (all read-only): `SELECT avg(octet_length(dims::text)) FROM aggregated_data`; `SELECT * FROM pgstattuple('uq_aggregated_data_dashboard_graph_dims')`; `EXPLAIN (ANALYZE, BUFFERS)` of `AggregatedDataRepository.dimension_presence_statement(...)` for a present and an absent field against a populated 677 k-row dashboard, with and without `idx_aggregated_data_dims_gin`; and the same for `dims @? '$.field'` under a `jsonb_path_ops` index on a clone, which is the only cheap test of the one alternative index class left standing.
