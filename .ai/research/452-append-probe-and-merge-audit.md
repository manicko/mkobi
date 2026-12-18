# 452 - APPEND probe and merge batching audit

- **Task:** `452` ("Audit APPEND probe and merge batching"), `type: audit`, milestone `TRR-01`, objective `OBJ-006`, `depends_on: []`, `executor: DeepSeek`, `tests_to_run: []`, source findings `[TRR-R15, P5]`.
- **Observed revision:** `261bc96ea7cdf00af284fda6baecf4363645b5b0` (branch `worktree/mkobi-tidy-squid-5ef10521`); source code is unchanged from audit baseline `c6e8a64b87b318da44f37f9047d150625e93123a` (`git diff --quiet c6e8a64b 261bc96e -- src tests` differs only by the roadmap pin in `tests/test_roadmap_render.py`).
- **Date:** 2026-12-18.
- **Scope and method:** read-only code/SQL trace plus two standalone host-only witness scripts with fake async storage and in-process spies, real Polars preparation/streaming on a tiny synthetic Theiss-compatible CSV set, and the real worker `store_prepared` loop with an in-memory save spy. No source, tests, docs, schema, budgets or locks were changed. No Docker, PostgreSQL, Redis, application server, browser, network, load or timing campaign was started. `tests_to_run: []`; existing DB-backed tests were read only, not executed.
- **Authority followed:** PO decision `.ai/research/po-append-and-managed-read-audits.md` section "452 APPEND probe and merge" (confirmed 2026-12-17), the task's 2026-12-17 planner amendment (`scope_and_acceptance`), decision register `TRR-R15`, plan 110 section "452 - APPEND probe and merge audit" (lines 178-190), and the signed audit `.ai/tmp/audit-452.md`. Original reduce-or-accept criteria are historical only; implementation, live services and timing campaigns are outside this audit.
- **Deliverable:** `.ai/research/452-append-probe-and-merge-audit.md` (this report).

## 0. Verdict summary

| Question | Verdict | Summary |
| --- | --- | --- |
| Record-level audit verdict (`research_verdict`) | **`go`** | The read-only audit is complete; every material finding is disposed in [section 5](#5-material-findings-and-residual-dispositions). No requirement amendment to `452` is needed; no task is created and no other record is edited. Findings requiring implementation or allocation return to the Product Owner as pending decisions. |
| Implementation recommendation | **Keep the existing path now; do not rewrite probe/merge into SQL or Polars; the simplest viable later optimization is a scoped Python deduplication of repeated coverage parsing/validation and dimension canonicalization after a separate allocation + measurement decision** | The stored-row probe and upsert are already chunked set-based SQL (one probe statement per graph per chunk; worker flushes one graph at a time) and the Fresh control skips the probe via the locked publication's `graphs_empty_at_start` proof. The witness proves redundant per-row work on the APPEND path (repeated coverage validation and dimension canonicalization plus outer-dict copies), but no current timing/query plan exists to price a change. All validation, merge semantics, confirmation fences and budgets must stay. |

**Historical versus current:** every latency figure cited here (the approximately 247 s Fresh–APPEND `store_ms` difference and the 36.2% / 68.0% / 0.95% decomposition) is a historical profile observation of task 449 / profile `390` at source revision `081309ed`, not a measurement of this audit or this host. This audit ran no timing campaign and makes no current latency or query-plan claim. Target probe/merge/preparation code in `manager.py`, `package_batch.py`, `ingestion_batch_worker.py` and `ingestion_batch_repo.py` is diff-identical between `081309ed` and `c6e8a64b` (verified below), but environment, instrumentation, corpus state and measurement time still separate the historical numbers from any current claim.

## 1. Stage trace: worker, processor and repository

### 1.1 Preparation (`package_batch.py`)

- `prepare_batch` (`src/mkobi/data/processing/package_batch.py:843-986`):
  - Validates frozen batch identity and processor resolution (`861-890`); builds `templates = _graph_templates(...)` once for the distinct stored graph keys (`891`; definition `811-840`). For the packaged Theiss binding that is **8 stored graphs**, not 11 charts: G01-G04 share one stored graph and the segment charts G05-G10 and G11 make the other seven.
  - Loops members (`900-946`): compressed/expanded budget checks (`903-928`), then `_prepare_member(...)` (`929-940`); accumulates member counts.
  - Loops templates once (`949-970`): collects every member's parts for the template (`951-957`), calls `merge_parts(inputs, ...)` then `_write_parts(..., published=True)` (`958-966`), and sums merged part rows. Returns `PreparedBatch` with members, merged graphs, counts and `incoming_dates` (`971-986`).
- `_prepare_member` (`690-808`):
  - `loader.checked_scan` (`716-729`) gives a lazy CSV source and expanded byte count; `raw = _materialize(source, budget)` (`730`) executes one full raw decode; `_blank_evidence(raw, ...)` (`734`) scans raw rows for blank diagnostics; `_count(source, ...)` (`741`) runs a separate metadata-only length plan and compares row counts (`742-746`); `_blank_diagnostics` (`747`) projects diagnostics.
  - `canonical_plan = processor(raw.lazy())` (`749`) then `canonical = _materialize(canonical_plan, budget)` (`760`) executes the canonical transformation exactly once per member and materialises it; `incoming_dates.update(canonical["date"].unique().to_list())` collects dates once per member (`774`).
  - `del raw, evidence` (`778`) releases member raw frames; a loop over all 8 templates calls `_group(canonical.lazy(), graph.dimensions, graph.measure_ids)` and `_write_parts(...)` per template (`780-789`). This re-plans the canonical frame per stored graph but does not re-read the source CSV per graph.
  - Returns `PreparedMember` carrying only references/counts (`790-808`).
- `_write_parts` (`565-646`): wraps the Polars lazy reduction in `CSVLoader.checked_batches(source, budget.chunk_rows)` (`585`); per output batch and per slice (`587-588`): charges rows (`591-594`), runs a Polars non-finite check with `.select(...).all().item()` per slice (`595-604`), allocates a per-part staging reference (`605-607`), writes each frame with `frame.write_parquet(_BoundedWriter(...), compression="zstd")` (`612-616`), records bytes and publishes the part (`605-643`), closes the iterator in `finally` (`644-645`).
- `merge_parts` (`649-678`): `_union_schema(paths)` opens every part's Parquet schema one by one (`681-687`), then scans all parts lazily with the union schema and diagonal missing-column insertion (`674-678`) and applies the same `_group` reduction (`673-675`). This is per-part schema metadata work, not per-row Python merging.
- `_group` and `_as_contributions` (`423-562`) build one Polars lazy plan: per-row contribution expressions (`423-514`), sums by dimensions (`531-548`), and measure value = observation sum or null when count is zero (`554-562`). The reduction and merge are Polars streaming/set operations; no Python row loop runs in them.

Witness cardinalities (Appendix B, 2 members, 4 source rows, `chunk_rows=2`, 8 stored graphs):

| Preparation quantity | Observed witness value | Code reason |
| --- | ---: | --- |
| Members / stored graph templates | 2 / 8 | one template per distinct stored graph, not per chart |
| Member `_write_parts` calls | 16 (2 members x 8 graphs) | member loop over templates |
| Merged `_write_parts(published=True)` calls | 8 (1 per graph) | final merge loop over templates |
| Total `_write_parts` calls | 24 | 16 member + 8 merged |
| Member parts / rows | 16 / 32 | one part per member/chunk slice |
| Merged parts / rows | 16 / 24 | final graph outputs |
| `counts` | source=4, eligible=4, excluded=0, aggregate_rows=24 | merged output rows |
| `intermediate_rows` | 56 (32 member + 24 merged) | budget intermediate work |
| `incoming_dates` | 3 dates | collected once per member canonical frame |

Historical 390 recorded 89 flushes over 677,349 rows; the code's ceilings (`PUBLICATION_ROWS_PER_WRITE = 8000`, `StorageManager.ROWS_PER_STATEMENT = 16383`) are consistent with that figure, but this audit did not observe those flushes in a live run.

### 1.2 Prepared record construction and streaming

- `aggregate_record` (`package_batch.py:1031-1050`) is called once per merged record: it builds `dims` with `date.isoformat()` rendering per dimension (`1042-1045`), builds the measure dictionary (`1046-1048`), and calls `_stored_coverage(row, measures)` (`1049`), then constructs `PreparedAggregateRecord` (`models/ingestion_batch.py:546-558`, a frozen Pydantic model with `allow_inf_nan=False`).
- `_stored_coverage` (`package_batch.py:999-1028`) iterates declared pairs and builds the coverage dict; it constructs an `AggregateCoverage` Pydantic model and calls `.model_dump(mode="json")` (`1020-1027`) per row. `AggregateCoverage` validates population/joint invariants (`models/ingestion_batch.py:673-702`).
- `iter_prepared_graph_chunks` (`package_batch.py:1053-1100`) validates chunk/staging context once per generator (`1064-1068`); loops graph then each part (`1069-1070`); performs artifact ownership checks per part (`1071-1082`); scans each part (`1083`) and calls `CSVLoader.checked_batches(source, chunk_rows)` (`1084`); loops batches and slices (`1086-1087`), then calls `row.iter_rows(named=True)` and `aggregate_record` per row (`1089-1093`); yields a `PreparedGraphChunk` for each non-empty frame (`1095-1098`); closes the batch iterator in `finally` (`1099-1100`).
- `store_prepared` consumes that generator through `asyncio.to_thread(next_chunk, iterator)` with a lease renewal around each read (`ingestion_batch_worker.py:1215-1242`).

Witness cardinalities (Appendix B, same prepared batch, `chunk_rows=2`):

| Streaming quantity | Observed | Interpretation |
| --- | ---: | --- |
| Chunks yielded | 16 | 2 chunks per chart across 8 stored graphs |
| Records yielded / `aggregate_record` calls | 24 / 24 | exactly one per merged row |
| `_stored_coverage` calls | 24 | one coverage construction + Pydantic dump per merged row |
| Chunks by chart | 2 each for all 8 charts | one per merged part in this fixture |
| Records by chart | 3 each for all 8 charts | 24 total = `counts.aggregate_rows` |

This per-row record construction is shared by the Fresh control and APPEND; it is not the historical Fresh–APPEND `store_ms` delta. Historical profile 390 separately measured staging construction on the order of 90-105 s for 677,349 rows (its §5), but that is historical and not repeated here.

### 1.3 Worker publication and `store_prepared`

- `publish_prepared` (`ingestion_batch_worker.py:438-621`):
  - Takes the transaction/advisory-lock target `service.managed_target(..., lock=True, ...)` (`455-457`), stops heartbeat (`458`), renews lease (`459`), reads batch (`460`), and derives package state (`462-465`).
  - Runs the task-451 overlap detection (`490-500`), confirmation gate/report/revision check (`503-539`), then when `prepared.counts.eligible_rows` is nonzero (`543`), calls `graphs_empty_at_start` once for all prepared graphs (`549-551`), calls `store_prepared` (`552-563`), rebuilds options (`566`), increments revision (`568-577`), renews/revalidates the deadline, calls `complete_publication` (`578-596`), and commits once (`597`). Publication stage metrics are `overlap_ms`, `store_ms`, `options_ms` (`602-618`).
- `graphs_empty_at_start` (`388-435`): returns `frozenset()` when no graphs (`421-422`); otherwise executes one distinct query over the whole graph set (`423-433`):
  ```sql
  SELECT DISTINCT aggregated_data.graph_id
  FROM aggregated_data
  WHERE aggregated_data.dashboard_id = :dashboard_id
    AND aggregated_data.graph_id IN (:graph_ids)
  ```
  and returns the complement (`435`). Witness Appendix B ran this against a fake `scalars` session: **1 statement** for 8 graph IDs, 7 returned empty-at-start when 1 graph was populated. The result is computed once per publication inside the advisory lock; `store_prepared` threads it unchanged to every flush.
- `store_prepared` (`1141-1254`):
  - `PUBLICATION_ROWS_PER_WRITE = 8000` (`87`) is checked below `StorageManager.ROWS_PER_STATEMENT = 16383` (`89-92`); the storage bound is `MAX_BIND_PARAMS 65535 // COLUMNS_PER_ROW 4 = 16383` (`manager.py:335-352`).
  - Creates `iter_prepared_graph_chunks(prepared, staging, chunk_rows)` (`1181`); maintains one graph's buffer (`1182-1185`), flushes when the ceiling is reached (`1202-1213`), on a graph change (`1226-1228`), and at end of input (`1241`).
  - Each flush renews the lease and calls `StorageManager(db).save_aggregates(dashboard_id, buffered, clear_old=False, merge=AggregateMergePolicy.ADDITIVE, graphs_empty_at_start=graphs_empty_at_start)` (`1187-1200`).
  - Each loop iteration renews before reading a chunk (`1217`), reads via `asyncio.to_thread(next_chunk, iterator)` under a DB statement timeout (`1218-1222`), checks graph change (`1226-1228`), builds **one outer dict per record** `{"graph_id": chunk.graph_id, "dims": record.dims, "metrics": record.metrics}` (`1229-1239`), then renews after the chunk (`1240`). On failure it rolls back and drains the thread (`1243-1252`); closes the iterator in `finally` (`1254`).
  - Since the generator is graph-contiguous and the buffer flushes at graph changes, a flush never mixes graphs. A chunk can be larger than the ceiling only from operator-configurable chunking; `admit` fills remaining capacity and flushes exactly at the ceiling (`1202-1213`).

Witness cardinalities (Appendix B):

| `store_prepared` run | Ceiling | Save calls | Total rows | Save rows | Single graph per call | Renew calls |
| --- | ---: | ---: | ---: | --- | --- | ---: |
| Witness scaled ceiling | 2 | 16 | 24 | `[2, 1]` per graph | yes | 49 |
| Actual shipped ceiling | 8000 | 8 (1 per graph) | 24 | `[3]` per graph | yes | 41 |

All saves received `merge="additive"`, `clear_old=False`, input keys `["dims", "graph_id", "metrics"]`, and the exact `graphs_empty_at_start` object propagated from the publication gate. The witness's `2` ceiling is an in-memory substitution solely to make flush boundaries observable on a tiny fixture; the actual `8000` ceiling and the `< 16383` assertion were read in the same run. No production constant was edited.

### 1.4 Storage manager: validation, stored-row probe, merge and write

Entry `StorageManager.save_aggregates` (`src/mkobi/data/storage/manager.py:366-498`):

1. Rejects `clear_old=True` with non-`REPLACE` (`421-422`); empty list still clears when requested (`432-447`). For the managed path `clear_old=False`, so this is a no-op check.
2. `_validate_aggregates` (`449`; definition `1113-1133`): per row checks `graph_id/dims/metrics` keys plus `_validate_single_aggregate` (`1130-1133`): `dims`/`metrics` dict types and `_enforce_dims_byte_budget` (`1155`), which builds canonical dims text via `_canonical_dims_text` -> `_canonicalize_dims` (`manager.py:156-205`, `253-291`). Witness Fresh 3 rows shows 3 of its 6 canonicalize calls from this validation pass; Append 4 rows shows 4 of 18.
3. `graph_ids` set and `_validate_graphs_exist` (`451-456`; definition `1087-1111`): one `SELECT graphs.id WHERE id IN (...) AND dashboard_id = ...` per `save_aggregates` call. This is a per-flush query, not per-row; worker flushes are single-graph.
4. `_bulk_upsert` -> `_write_set_based` (`484-490`, `825-957`):
   - chunks `aggregates` by `ROWS_PER_STATEMENT = 16383` (`879-880`); worker calls are at most 8000 rows so one chunk per flush;
   - when `merge is ADDITIVE`, calls `_merge_additive_chunk` (`881-884`); Fresh also enters this call, but with its skip proof;
   - builds one document list of dictionaries per chunk: `str(agg["graph_id"])` per row, `_canonicalize_dims(agg["dims"])` per row, `"metrics": agg["metrics"]` (`894-901`);
   - binds two parameters per statement: `dashboard_id` UUID and `document` JSONB (`906-907`, `950-953`); builds typed `jsonb_to_recordset(:document)` columns `(graph_id UUID, dims JSONB, metrics JSONB)` (`909-921`);
   - inserts from select into `aggregated_data`; when `on_conflict`, `ON CONFLICT (dashboard_id, graph_id, ((dims)::text)) DO UPDATE SET metrics = excluded.metrics` (`923-948`); executes one statement per chunk (`950-953`).
- `_merge_additive_chunk` (`959-1028`):
  - **Per-row incoming validation loop runs first, on every row, including the Fresh `graphs_empty_at_start` skip path** (`1007-1008`). This is the sole write-time enforcement of value/count consistency for incoming documents and is not skipped alongside the probe.
  - Builds `probe` as a list of row references filtered only by `aggregate["graph_id"] not in graphs_empty_at_start` (`1009-1013`).
  - Calls `_existing_metrics_by_key(dashboard_id, probe)` only if `probe` is nonempty (`1014-1016`). For a proven-empty graph (Fresh), `probe=[]`, no SQL and no list allocation from probe call; for an unproved graph whose keys are all new, the SQL runs and returns `{}`.
  - If `existing` is empty, returns the caller's `chunk` list **uncopied** (`1017-1018`); consumer `_write_set_based` only reads it.
  - Otherwise loops every incoming row (`1019-1028`): computes `_aggregate_key(aggregate)` for lookup (`1021`; definition `1030-1036` canonicalizes dims and `json.dumps(..., sort_keys=True)`), calls `merge_additive_metrics(stored, aggregate["metrics"])` for a matched key (`1025`), and appends `{**aggregate, "metrics": metrics}` — a new outer dictionary for **every** row, including new keys (`1027`).
- `_existing_metrics_by_key` (`1038-1085`):
  - Groups incoming `aggregates` by `graph_id` (`1053-1055`) and loops each graph (`1056`): builds `dims_document = [_canonicalize_dims(item["dims"]) for item in group]` (`1057`), binds it as one JSONB array parameter, executes one statement per graph (`1059-1077`):
    ```sql
    SELECT existing_row.dims, existing_row.metrics
    FROM jsonb_array_elements_text(:existing_dims) AS anon_1(dims_text)
    JOIN LATERAL (
      SELECT aggregated_data.dims AS dims, aggregated_data.metrics AS metrics
      FROM aggregated_data
      WHERE aggregated_data.dashboard_id = :dashboard_id
        AND aggregated_data.graph_id = :graph_id
        AND CAST(aggregated_data.dims AS TEXT) = anon_1.dims_text
    ) AS existing_row ON true
    ```
    then re-canonicalizes each returned stored `dims` and serializes it into the map key (`1078-1084`). This is a **per-graph, per-chunk** statement, not one query per row. The shipped query shape has no explicit `LIMIT`, but it joins a `jsonb_array_elements_text` input to the `(dashboard_id, graph_id, (dims)::text)` unique-index predicate. No `EXPLAIN` or plan was run here.
- Match/merge/outcome functions in `src/mkobi/models/ingestion_batch.py`:
  - `validate_additive_metrics` (`760-766`) parses `coverage_of(dict(metrics))` (`762`; `coverage_of` `705-717` constructs/validates `AggregateCoverage` when the stored coverage is a dict) and checks each measure value against its observation count via `_validate_measure_value` (`740-757`).
  - `merge_additive_metrics` (`769-822`): requires equal measure-key sets (`788-794`); calls `validate_additive_metrics(existing)` and `validate_additive_metrics(incoming)` (`795-796`); calls `coverage_of(dict(existing))` and `coverage_of(dict(incoming))` **again** (`797-798`); sums measure values under observed-count rules (`801-816`); if both have coverage, builds `_merge_coverage` (`817-822`; `825-844`) which constructs an `AggregateCoverage` (validating population/joint invariants) and dumps it, merging pairs in `_merge_pair` (`847-877`). When one side lacks coverage, returns just the summed values without the reserved coverage key, preserving legacy behavior.
  - `AggregateCoverage` (`673-702`) and helpers `enforce_population_invariants` (`632-670`) / `enforce_pair_sum_parity` (`572-620`) enforce count invariants; `BatchContract` (`53-56`) is frozen with `extra="forbid"`.

### 1.5 Observed statement shapes and cardinalities (witness)

Compiled PostgreSQL statement shapes from Appendix A (`witness_probe_merge.py`; placeholders are SQLAlchemy bind names, values bound at execution):

- Graph existence (once per save call):
  ```sql
  SELECT graphs.id FROM graphs
  WHERE graphs.id IN (__[POSTCOMPILE_id_1])
    AND graphs.dashboard_id = %(dashboard_id_1)s::UUID
  ```
- Stored-row probe (once per graph present in a probe chunk):
  ```sql
  SELECT existing_row.dims, existing_row.metrics
  FROM jsonb_array_elements_text(%(existing_dims)s::JSONB) AS anon_1(dims_text)
  JOIN LATERAL (
    SELECT aggregated_data.dims AS dims, aggregated_data.metrics AS metrics
    FROM aggregated_data
    WHERE aggregated_data.dashboard_id = %(dashboard_id_1)s::UUID
      AND aggregated_data.graph_id = %(graph_id_1)s::UUID
      AND CAST(aggregated_data.dims AS TEXT) = anon_1.dims_text
  ) AS existing_row ON true
  ```
- Upsert (once per chunk; two parameters `dashboard_id`, `document`):
  ```sql
  INSERT INTO aggregated_data (dashboard_id, graph_id, dims, metrics)
  SELECT %(dashboard_id)s::UUID AS dashboard_id, anon_1.graph_id, anon_1.dims, anon_1.metrics
  FROM jsonb_to_recordset(%(document)s::JSONB)
    AS anon_1(graph_id UUID, dims JSONB, metrics JSONB)
  ON CONFLICT (dashboard_id, graph_id, ((dims)::text))
  DO UPDATE SET metrics = excluded.metrics
  ```

| Witness case (rows) | Graph select | Probe statements | Upsert statements | Probe call rows | `aggregate_key` calls | `merge_additive_metrics` calls | Canonicalize dims | `validate_additive_metrics` pre-loop / inner merge | `coverage_of` calls | Merge chunk result |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Fresh skip, graph in `graphs_empty_at_start` (3) | 1 | 0 | 1 (3 doc rows) | 0 | 0 | 0 | 6 | 3 / 0 | 3 | same list, no copy |
| Append populated, 2 existing + 2 new (4) | 1 | 1 (requested 4, returned 2) | 1 (4 doc rows; 2 updated, 2 inserted) | 4 | 4 | 2 | 18 | 4 / 4 | 12 | new list; 4 new outer dicts |
| Probed empty, all new keys (1) | 1 | 1 (requested 1, returned 0) | 1 (1 doc row) | 1 | 0 | 0 | 3 | 1 / 0 | 1 | same list, no copy |
| Mixed-graph direct call (2, one per graph) | 1 | 2 (one per graph) | 1 (2 doc rows, 2 graph ids) | 2 | 0 | 0 | 6 | 2 / 0 | 2 | same list, no copy |
| Malformed Fresh row, graph skip proof | 1 | 0 | 0 | 0 | 0 | 0 | 1 | 1 / 0 (refused) | 1 | refused before probe/write |

Outcome assertions in Appendix A all passed:

- **Fresh skip:** stored rows A/B/C equal the incoming metrics exactly; B keeps `RtgPerSum=0.0` with observed 1 and `StandRtgPerSum=null` with observed 0; no probe or merge executed.
- **Append mixed:** existing A merged to `RtgPerSum=12.0`, `StandRtgPerSum=5.0`, observed 3/3, `eligible_facts=3`, pair `joint_observed=3`, sums 12.0/5.0; this equals a direct `merge_additive_metrics(fresh_a, incoming_a)`; existing B merged to `RtgPerSum=0.0` (observed 1), `StandRtgPerSum=null` (observed 0), eligible 2, pair joint 0/sums null; new D/E keep their incoming metrics verbatim; row count grows from 3 to 5 (2 updated in place, 2 inserted).
- **Probed empty:** probe ran and returned 0 rows, merge returned the original list uncopied, stored row equals incoming D verbatim.
- **Mixed graph:** two probe statements (one per graph), one upsert statement carrying both graph rows.
- **Malformed Fresh refusal:** `ValueError: Stored measure 'RtgPerSum' carries a value with zero observations`; only the graph-existence query executed; no probe, document or upsert; zero stored rows.
- **Legacy direct merge:** stored legacy `{"RtgPerSum": 5.0, "StandRtgPerSum": 2.0}` plus managed incoming returns `{"RtgPerSum": 12.0, "StandRtgPerSum": 5.0}` with no coverage key; mismatched measure keys raise `ValueError` ("Additive merge requires identical measure key sets").

### 1.6 Per-part, per-graph and per-row operation map; proven repetition and necessary checks

| Layer / operation | Unit and cardinality | Fresh skip path | APPEND populated path | Classification |
| --- | --- | --- | --- | --- |
| `prepare_batch` member scan/canonical transform | per member (one canonical materialization) | same | same | necessary preparation; per-member work, not store delta |
| `_prepare_member` graph reductions / `_write_parts` | per member x distinct stored graph (8); per chunk slice / part | same | same | needed per graph; Polars lazy reduction, no per-row Python loop |
| `merge_parts` | per graph over all member parts; part schema read per part | same | same | per-part metadata + Polars lazy merge |
| `aggregate_record` / `_stored_coverage` / `PreparedAggregateRecord` | per output row (witness 24/24) | same | same | per-row transformation/validation shared by both arms; not 247 s delta |
| `store_prepared` chunk iteration + `renew_publication` | per chunk (part slice) and per flush | same, but flush count by graph | same | per-chunk lease/loop; no per-row SQL |
| `store_prepared` outer dict build | per row (`1230-1238`) | same | same | one dict copy per row; both arms |
| `graphs_empty_at_start` | once per publication over whole graph set (1 SQL) | returns graphs with no stored rows | returns empty for populated graphs | necessary locked emptiness proof; witness 1 SQL |
| `save_aggregates` `_validate_aggregates` | per row (required keys, dims/metrics types, byte budget) | runs | runs | necessary write-boundary validation; canonicalizes dims once per row |
| `_validate_graphs_exist` | once per `save_aggregates` flush (1 SQL) | runs (witness 1) | runs (witness 1) | per-flush query, not per-row; public manager boundary check |
| `_merge_additive_chunk` pre-loop `validate_additive_metrics` | per row | **runs** (witness 3/3; malformed refused before probe/write) | runs (witness 4/4) | necessary invariant check; must also run when probe is skipped |
| `_existing_metrics_by_key` probe | per graph per chunk (worker: one graph per flush -> 1 SQL) | skipped when graph in empty proof | runs; one SQL per chunk; returns stored rows | set-based SQL, not per-row N+1; witness Append 1 SQL requested 4 returned 2; mixed 2 graphs -> 2 SQL |
| probe input key document | per incoming row (`_canonicalize_dims` at `1057`) | not run | runs for each probe row | per-row conversion (part of repeated dims work) |
| probe returned map building | per returned stored row (`_canonicalize_dims` + `json.dumps`) | not run | runs for each matched stored row | per-stored-row conversion |
| `_aggregate_key` identity render | per incoming row when `existing` nonempty (`1021`) | not run | runs for **every** row, including unmatched new keys (witness 4/4) | repeated dims serialization; candidate optimization |
| `merge_additive_metrics` | per matched key (witness 2) | not run | runs; validates existing+incoming and parses coverage twice per side, builds merged coverage | value arithmetic required; duplicate parsing is proven repeated work |
| `{**aggregate, "metrics": metrics}` merged row | per incoming row when `existing` nonempty (`1027`) | not run | witness 4 new outer dicts, including new keys | copy; candidate optimization for new keys |
| `_write_set_based` document build | per row (`894-901`) | runs (3) | runs (4) | needed for one JSONB document; re-canonicalizes dims |
| upsert execute | per chunk (worker flush <= 8000 -> 1 statement) | runs (3 doc rows) | runs (4 doc rows; 2 update, 2 insert) | set-based SQL; witness 1 per flush |

**Proven repeated work (falsifiable by witness call counts, not a latency claim):**

1. **Repeated coverage/value validation.** In the populated APPEND case (4 rows, 2 matched), incoming rows are validated once in the pre-loop (`manager_validate_calls=4`), then each of the 2 matches calls `merge_additive_metrics`, which validates existing and incoming again (`merge_inner_validate_calls=4`). `coverage_of` is called **12** times: 4 pre-loop + 4 inside `merge_additive_metrics`'s two `validate_additive_metrics` calls + 4 by `coverage_of(dict(existing/incoming))` at lines 797-798. Every `coverage_of` call on a dict re-validates `AggregateCoverage` through Pydantic (`coverage_of` line 716); `_merge_coverage` then constructs another `AggregateCoverage` at lines 835-843 for each match. On the Fresh path the same 4-row chunk (hypothetically) would validate once per row only; witness Fresh 3 rows shows 3 pre-loop validations and 3 coverage calls.
2. **Repeated dimension canonicalization/serialization.** Witness Append 4 rows: 18 `_canonicalize_dims` calls = 4 validation budget + 4 probe input document + 2 returned stored rows + 4 `_aggregate_key` + 4 document build. Fresh 3 rows: 6 calls = 3 validation + 3 document build. Probed-empty 1 row: 3 calls = validation + probe input + document. Thus APPEND existing rows pay 4.5 canonicalizations per row versus 2 per Fresh row in this bounded fixture; this count is proven, latency is not.
3. **Outer-row copies.** With a non-empty `existing` map, `_merge_additive_chunk` creates a new list and one new outer dict per incoming row (`1027`) even for new keys; `_write_set_based` then builds another new document dict per row (`894-901`). Witness Append 4 rows reported 4 returned new outer rows plus 4 document rows. The Fresh/empty-map path returns the caller list uncopied (witness Fresh and probed-empty `returned_same_list=True`).

**Necessary invariant checks (must not be skipped to move a share):**

- Write-boundary shape/dimension budget (`_validate_aggregates`, `_validate_single_aggregate`, `_enforce_dims_byte_budget`) and the existing query validation.
- Per-row `validate_additive_metrics` in `_merge_additive_chunk` **before** the empty-map guard/probe skip; witness malformed Fresh row is refused with no probe/document/upsert.
- Value/count consistency (`_validate_measure_value`), population and pair-count invariants (`AggregateCoverage.counts_within_their_population`, `enforce_population_invariants`, `enforce_pair_sum_parity`), and identical measure-key sets in `merge_additive_metrics`.
- Legacy coverage omission and stated-versus-unstated counts (null is not zero; explicit observed zero survives).
- Canonical dims at the write surface and conflict target `(dashboard_id, graph_id, ((dims)::text))`, so a category never duplicates.
- `graphs_empty_at_start` is the publication's locked per-graph proof, never a live "looks empty now" check; the probe skip depends on the advisory lock held from `managed_target(lock=True)` through commit, and the write budget/lease renewal fences remain.
- All task-451 confirmation/revision/digest fences (`publish_prepared:490-539`; task 451 report) remain untouched.

## 2. Local witness evidence (no Docker, PostgreSQL, app or timing)

### 2.1 Commands and artifacts

Both scripts are standalone under gitignored `.ai/tmp/452/` and were run with `.venv\Scripts\python.exe` (Python 3.13.14) on the current Windows host. A transient in-memory `magic` module stub was installed before importing the worker (host libmagic gap only; no file edited). No database connection, Docker command, Redis, app server, browser, network or timing campaign was started. Outputs were captured with `Tee-Object` to `.ai/tmp/452/*.log`.

| Script | Lines | SHA-256 | Log | Log SHA-256 | Result |
| --- | ---: | --- | --- | --- | --- |
| `.ai/tmp/452/witness_probe_merge.py` | 618 | `62d2a157a9b87c1ffe6f01b23daf1f6d104fc025b528f8d4b16c0d0e7c979a11` | `.ai/tmp/452/probe-merge.log` | `bff8c68a061b44f00317887ab99c1233dc0f7f6ae966ecf98ff62fe3c4bb6853` | `PROBE_MERGE_WITNESS_OK`, exit 0 |
| `.ai/tmp/452/witness_preparation_store.py` | 475 | `de0aa332e91cfc4e66811ca18f2729df2c550ef585ca216db9788590c3ca5dc6` | `.ai/tmp/452/preparation-store.log` | `424fa68ba94968ff5505605e00cbbc4a81f58c414927ba922e37e955efa3c0c2` | `PREPARATION_STORE_WITNESS_OK`, exit 0 |

Commands:

```powershell
.venv\Scripts\python.exe .ai\tmp\452\witness_probe_merge.py 2>&1 | Tee-Object -FilePath .ai\tmp\452\probe-merge.log
.venv\Scripts\python.exe .ai\tmp\452\witness_preparation_store.py 2>&1 | Tee-Object -FilePath .ai\tmp\452\preparation-store.log
```

Exact scripts and full outputs are embedded in Appendices A and B so the evidence survives deletion of `.ai/tmp`.

### 2.2 What the witness proves and its limits

- **Proves:** statement shapes and statement counts (graph select, probe, upsert); per-part/per-graph/per-row operation counts; Fresh skip versus popped-graph probe versus probed-empty versus mixed-graph direct call; outcome stability for existing keys (additive values, observation counts, eligible facts, pair joint count/sums, observed-zero vs null), new keys (metrics unchanged), legacy coverage omission, malformed value/count refusal on the skip path, key-set mismatch refusal, and the worker's graph-contiguous 8000-ceiling buffer + `graphs_empty_at_start` propagation.
- **Does not prove:** current query plans, server execution time, network/client encode split, actual production flush counts on the 677,349-row corpus, or any current latency. The in-memory fake session simulates row matching and upsert; it does not measure PostgreSQL planning or index maintenance. The scaled `store_prepared` ceiling `2` is an observation aid; the shipped constant is `8000`.
- Existing DB-backed tests (`tests/test_storage_manager.py` DB sections, `tests/dashboard_packages/test_batch_publication.py`, etc.) were read, not run, because they require PostgreSQL/Docker fixtures. Pure helper tests were not invoked separately; the two scripts exercise the same production functions without DB fixtures.

## 3. Historical 449 / 390 accounting and unmeasured stages

All figures in this section are historical observations from `.ai/research/390-publication-reference-profile.md` and the task `449` done record (`.ai/tasks/done/449-profile-fresh-publication-and-append-end-to-end_DONE.yaml`), at source revision `081309ed` on the profile's instrumented image. They are **not** current-HEAD measurements and are not re-derived here. The current target files `manager.py`, `package_batch.py`, `ingestion_batch_worker.py` and `ingestion_batch_repo.py` have no diff between `081309ed` and `c6e8a64b` (`git diff --quiet` exit 0 for those paths); `aggregated_data_repo.py` has later changes only in the presence-probe area (not the overlap/merge methods), and `models/ingestion_batch.py` differs only in unrelated batch-status fields. That makes the historical code path recognizable in current source; it does not make the historical numbers a current benchmark.

- **449/390 Fresh–APPEND difference:** Fresh `store_ms = 243,569.8 ms`; APPEND `store_ms = 490,983.5 ms`; excess **+247,413.7 ms** (the "approximately 247 s" motivating this audit). On the delivery corpus of 677,349 stored rows / 8 graphs, arm B's values doubled arm A's per-key values exactly (profile §4, 449 P2).
- **Reported overlapping decomposition** (profile §6.2 lines 175-186; task 449 P5):

| Timer / quantity | Arm A Fresh | Arm B APPEND | Delta (B-A) | Share of Delta | Label |
| --- | ---: | ---: | ---: | ---: | --- |
| Stored-row probe (`_existing_metrics_by_key`) | 0.2 ms | 89,549.8 ms (132.2 us/row) | +89,549.6 ms | 36.2% | measured [M] |
| Merge (`merge_additive_metrics`, its two additive checks, `_aggregate_key` per row) | 0.0 ms | 168,269.0 ms (248.4 us/row) | +168,269.0 ms | 68.0% | measured [M] |
| In-place update premium (`execute` span update arm vs insert arm) | 76,557.9 ms (113.0 us/row) | 78,909.2 ms (116.5 us/row) | +2,351.3 ms | 0.95% | measured [M], upper bound |
| Document build | 14,253.8 ms | 9,766.3 ms | -4,487.5 ms | -1.81% | measured [M] |
| Additive check (per-row `validate_additive_metrics`) | 25,148.1 ms | 22,567.8 ms | -2,580.3 ms | -1.04% | measured [M] |
| Staging read, store label | 93,845.2 ms | 86,536.7 ms | -7,308.5 ms | -2.95% | measured [M] |
| **`store_ms` total** | **243,569.8 ms** | **490,983.5 ms** | **+247,413.7 ms** | **100%** | measured [M] |
| Sum of parts | | | +245,793.8 ms | 99.3% | derived [D] |
| Sum-to-total unattributed remainder | | | +1,619.9 ms | 0.65% | profile records unattributed |

**How the overlapping shares must be read:**

- The shares are ratios to the same `store_ms` delta, not additive causal budget slices. The positive shares 36.2% + 68.0% = **104.2%** already exceed 100%; adding the update premium +0.95% gives 105.15%, balanced by negative deltas -1.81% -1.04% -2.95% (about -5.8%) and the 0.65% unattributed remainder (rounded sum 99.35% + 0.65% = 100%). A slower/cheaper span on one arm can be negative; do not add or normalize those percentages as independent causes.
- The "merge" timer is itself composite: it includes `merge_additive_metrics` value/pair arithmetic, its internal `validate_additive_metrics` calls, and per-row `_aggregate_key`; the separate "additive check" timer is the pre-loop per-row validation loop. The profile did not split merge's internal validation/key parts from value arithmetic, nor split the pre-loop validation work into independent causes. Hence call-count witnesses (e.g., 12 coverage parses in a tiny APPEND chunk) establish **which operations repeat**, not their historical time share, and cannot substitute for timing.
- The **in-place update premium** (0.95%) cannot be separated inside `execute`: the statement binds a multi-megabyte JSON document, the client serializes it, and PostgreSQL runs `ON CONFLICT DO UPDATE` against index relations. Profile §6.3 records the premium as an upper bound and names `EXPLAIN (ANALYZE, BUFFERS)` of one flush plus `pg_stat_user_indexes.idx_tup_write` deltas and an explicit client-encode timer as the separating measurements; none was taken. The historical probe timer also did not separate server execution, fetch, Python re-canonicalization and map building; the merge timer did not separate validation from `_aggregate_key` or value arithmetic. The store decomposition's untimed residual (~33.8 s Fresh as profile §3 records; ~35.4 s APPEND derived from the same table, not separately reported) includes chunk assembly, renewals, gate and buffering and is explicitly not separated further.
- Historical staging split (profile §5) is distinct from the store delta: decode 3.5-4.6% and record construction 95.4-97.8% of the staging span; APPEND store construction 82,591.5 ms / decode 3,945.2 ms (121.9 us/row) vs overlap attempts 92,196.2 / 105,225.6 ms construction and 2,096.1 / 2,408.3 ms decode. This audit's record-level witness confirms `aggregate_record` and `_stored_coverage` run once per merged row on both arms, but it measured no timings.
- Overlap pass cost reported in task 451/profile `390` (~192 s confirmed attempt, ~192-194 s derived warning pass, ~385 s combined, 956.107 s finalize-to-terminal wall) is a separate publication stage (`overlap_ms`) and is not part of this 247.4 s `store_ms` delta; this audit did not re-measure it either.
- **Host uncertainty:** profile `390` recorded a non-quiet host (duty-cycle bracket lost fractions 26.80% and 32.96%; brackets disagree 9.25% on mean). Absolute historical figures carry that uncertainty; this audit starts no timing campaign and establishes no current plan/latency from call counts.

**Unmeasured stages / gaps named:** current-HEAD (and post-490) end-to-end or per-phase latency; PostgreSQL plans/`EXPLAIN` for the probe and upsert; server-vs-client split of the probe and `execute`; Python split within probe (canonicalization vs map insertion vs loop) and within merge (value/pair arithmetic vs existing/incoming validation vs `AggregateCoverage` parsing vs `_aggregate_key` vs outer-dict copy); the two validation passes' individual costs inside merge; index maintenance vs client encode inside the in-place update; the worker's untimed store remainder (chunk assembly, renewals, gate, buffering); peak RSS attribution (+120.8 MiB historical); overlap and confirmation pause re-measurement.

## 4. Options, trade-offs, tests and integrity guarantees

### 4.1 Keep existing path (recommended now)

- **Evidence:** existing code already batches at the right set-based seams: `_group`/`merge_parts` are Polars lazy reductions; `store_prepared` coalesces chunks of one graph up to `8000` rows; `_write_set_based` sends one JSONB document per chunk (up to `16383` direct-call rows) with one statement and two bind parameters; `_existing_metrics_by_key` sends one statement per graph per chunk with all keys as one JSONB array and a lateral `CAST(dims AS TEXT)` equality join into `(dashboard_id, graph_id, (dims)::text)`; `graphs_empty_at_start` is one statement per publication; Fresh skips the probe. Witness output confirms no per-row SQL: Append 4 rows = 1 graph select + 1 probe + 1 upsert; Fresh 3 rows = 1 graph select + 1 upsert; mixed-graph direct call = 1 graph select + 2 graph probes + 1 upsert.
- **Semantics/invariants preserved:** every required validation and fence stays exactly as shipped; no new dependency, schema, migration, index, budget or lock change. Fresh and APPEND share the same prepared record stream and additive validation.
- **Cost/risk:** zero code risk; leaves the historical probe/merge excess (~36.2% / 68.0% ratios at 081309ed) unaddressed; no current measurement exists to state today's cost. Task 490's date-only overlap route and future contract changes can alter the surrounding behavior; re-measure after them if optimization is pursued.

### 4.2 Simplest viable batching change: local Python deduplication (pending allocation; not implemented)

No SQL/Polars rewrite is needed to remove proven redundant per-row work. The smallest code changes that preserve public behavior are:

1. **Parse each side's coverage once in `merge_additive_metrics`.** `validate_additive_metrics` already calls `coverage_of`, and lines 797-798 call `coverage_of` again on the same dicts. Refactor so each side's coverage model is parsed once, value/count validation uses that model, and the merge reuses it; keep `merge_additive_metrics` standalone behaviour (equal key sets first, validate existing then incoming, legacy coverage omission, missing/extra coverage withheld, population/pair refusals) and the same `ValueError`/`ValidationError` ordering. This removes 2 of the 4 `coverage_of` parses per matched row (witness 12 -> smaller count if measured) without changing outputs.
2. **Avoid re-validating an incoming row already validated in `_merge_additive_chunk`.** Keep the public `merge_additive_metrics` validating both arguments for all callers/tests, but route the chunk path through a private helper that takes already-parsed/validated incoming coverage (or validates existing only inside merge). Witness shows 4 inner merge validations re-checking rows validated in the pre-loop (8 total validate calls for 4 rows/2 matches). Must preserve the skip-path pre-loop validation and all refusal messages.
3. **Render canonical dims once per row and reuse; avoid copying new-key outer rows.** Compute canonical dims/JSON key once per incoming row for validation/probe/aggregate-key/document build, and for a new key (stored is None) append the original row reference instead of `{**aggregate, ...}` when safe under the documented read-only consumer contract. Preserve `_canonicalize_dims` at the write surface, byte-budget refusal before writes, `json.dumps(..., sort_keys=True)` lookup keys, and the non-mutation contract; witness shows 18 vs 6 canonicalizations and 4 copied outer rows. This is more invasive than items 1-2 because it threads a value through loop boundaries; it must not change the JSONB document bytes or add keys to stored rows.

**Why not SQL/Polars pushdown?** Pushing additive merge into SQL/Polars would need to reproduce `validate_additive_metrics`, the six coverage refusal arms, legacy unset coverage omission, observed-zero vs null, pair parity/population invariants and exact error classification in JSONB/Polars, duplicating the model contract; it would also bypass the single Python write boundary tests. The probe is already set-based (one statement per graph/chunk), so there is no per-row N+1 to eliminate with a SQL rewrite. Raising the flush ceiling or changing `store_prepared` graph-contiguous buffering would alter memory/budget bounds and the `8000 < 16383` assertion with no evidence of reduced work; keep it.

**Tests/invariants any follow-up must preserve (read only here; not executed):**

- Pure model/merge tests: `tests/test_storage_manager.py:84-263` (value/observation sums, observed zero vs null, pair joint/sums, eligible facts, legacy coverage omission, malformed value/count refusal, measure-key mismatch); `tests/test_additive_coverage_contract.py:169-433` (six refusal arms, accepted boundaries, model rules).
- DB-backed storage/probe tests (must be run in a DB-enabled validation later, not here): `tests/test_storage_manager.py:673-780` (`graphs_empty_at_start` skips probe only for empty-at-start graph; equivalence and populated negative control), `:784-880` (empty-map guard skips key render; new keys stored unchanged), `:882-953` (populated graph renders key and merges), `:1054-1109` (malformed rows refused before empty-map guard, including population/joint validation).
- Preparation/streaming/partition tests: `tests/dashboard_packages/test_batch_preparation.py:146-328,447-615,909-1026` (Polars merge/parquet round trip, 8 graph templates, budget/size checks, canonical transform once); `tests/dashboard_packages/test_batch_null_aggregates.py:95-170,270-378` (null vs observed zero, pairs, member-partition invariance, legacy parts).
- Worker/publication tests: `tests/dashboard_packages/test_batch_publication.py:285-566` (append adds on confirmation/Append anyway, gate once, populated probe+merge, cancel/load shape), `:2294-2378,2533-2660` (coalescing parts up to ceiling, exact-ceiling and uneven tails, graph-change flush, oversized part split), and task-451 confirmation/revision/digest fence tests (`:631-710,798-989,1202-1402`).
- Integrity guarantees: unchanged additive contract and validation; unchanged canonical dims/conflict target; unchanged single transaction/advisory lock/lease renewal and `graphs_empty_at_start` proof; unchanged `PUBLICATION_ROWS_PER_WRITE`/`ROWS_PER_STATEMENT` budgets and empty-row skip; no test/contract weakening to move a timing share.

### 4.3 Rework / SQL-or-Polars batching (not recommended)

A full rework that pushes probe or merge into a new SQL statement or Polars join is not justified by this audit: the probe is already one set-based statement per graph/chunk, no per-row SQL exists, and the merge's value/count/coverage semantics live in the Python contract and tests. It would increase complexity/risk and require new tests, schema/index/plan analysis and a DB-backed measurement campaign; no proven issue requires it. Revisit only after a PO decision, after task 490/TRR-R15 changes the overlap warning path (if any interaction appears), and with a measured before/after on both arms.

## 5. Material findings and residual dispositions

Every entry below uses the closure closed-set vocabulary; only `id`, `disposition`, `owner`, `detail` are emitted because the task schema allows those residual keys. `TRR-R15` and `P5` (the two `source_findings`) appear exactly. No task is created, no other task record is edited, and no objective/milestone state is authored.

| Residual id | Disposition | Owner | Detail |
| --- | --- | --- | --- |
| `TRR-R15` | `pending_decision` | Product Owner | Decision request: confirm disposition of the two-stage APPEND comparison rule after task 451 (date-only Theiss route owned by task 490; probe work inside an intersection) and decide whether the storage probe/merge path needs any change. Evidence: this audit confirms the stored-row probe and merge are separate from the overlap stage and already set-based; historical probe/merge shares are background, not a rule. What it unblocks: optional follow-up implementation proposal or acceptance of the current rule/implementation; no code is changed in this read-only audit. |
| `P5` | `pending_decision` | Product Owner | Decision request: decide whether to keep the existing probe/merge path without optimization or allocate a follow-up change (simplest viable: Python-level dedup of repeated coverage parsing/validation and dimension canonicalization/serialization) and later DB-backed measurement. Evidence: historical 449/390 store_ms excess +247,413.7 ms with probe 36.2%, merge 68.0%, update premium 0.95% and negative shares, overlapping/not additive; witness Appendix A proves the repeated per-row operations but measures no current latency. What it unblocks: follow-up implementation/timing proposal or keep; no implementation or timing campaign here. |
| `A-452-PROBE-BATCHED` | `verified_no_change` | implementor | Existing probe is set-based: `_existing_metrics_by_key` groups by graph and executes one SQL statement per graph per chunk over a JSONB array with a lateral `CAST(dims AS TEXT)` equality join; `store_prepared` flushes one graph per call. Witness Append 4 rows: 1 graph select + 1 probe (requested 4, returned 2) + 1 upsert; Fresh 3 rows: 1 graph select + 0 probe + 1 upsert; mixed direct: 2 graph probes + 1 upsert. No per-row SQL N+1 proven at revision 261bc96ea7cdf00af284fda6baecf4363645b5b0 (source-identical c6e8a64b). |
| `A-452-REPEATED-VALIDATION` | `pending_decision` | Product Owner | Witness proves repeated work on a 4-row populated APPEND chunk with 2 matches: 18 `_canonicalize_dims` calls vs 6 Fresh (3 rows); 4 pre-loop validations + 4 inner merge validations; 12 `coverage_of` calls (4 pre-loop, 4 inside merge's validate calls, 4 direct merge parses); 4 new outer row dicts plus 4 document dicts. Decision request: authorize a scoped follow-up implementing single coverage parsing in `merge_additive_metrics`, avoiding duplicate incoming validation via a private merge path, and reusing canonical dims/new-key row references while preserving public validation/refusals; what it unblocks: implementation proposal and later measurement; no code change here. |
| `A-452-INVARIANT-CHECKS` | `verified_no_change` | implementor | Necessary checks verified: `_validate_aggregates` shape/dims byte budget; per-row `validate_additive_metrics` before the probe skip and empty-map guard; malformed Fresh row refused with `ValueError` ("zero observations") with only the graph SELECT executed and zero stores; `AggregateCoverage` population/pair invariants; equal measure-key sets; canonical dims at write surface; legacy coverage omission and observed-zero vs null outcomes. Must remain; evidence Appendix A at revision 261bc96e. |
| `A-452-BATCH-SEAMS` | `verified_no_change` | implementor | Existing SQL/Polars batching seams are sufficient and correct: Polars `_group`/`merge_parts` per graph over member parts; `store_prepared` coalesces to 8000 per graph-contiguous flush (witness actual ceiling 8 flushes/24 rows; scaled 2 gives 16 saves [2,1]); `_write_set_based` chunks at 16383 and sends one typed JSONB document/upsert per chunk; `ROWS_PER_STATEMENT` and `PUBLICATION_ROWS_PER_WRITE` ceilings unchanged. Pushdown rework not justified at revision 261bc96e. |
| `A-452-SEMANTICS-STABILITY` | `verified_no_change` | implementor | Witness outcome stability asserted: existing A sums to 12.0/5.0, observed 3/3, eligible 3, pair joint 3/sums 12.0/5.0, equal to direct `merge_additive_metrics`; B preserves explicit observed 0.0 with observed 1 and null with observed 0; new D/E stored verbatim; row count 3->5 (2 updated, 2 inserted); legacy merge omits coverage and sums 12.0/5.0; key-set mismatch refused. Tests to preserve listed in report section 4 at revision 261bc96e. |
| `A-452-FENCES` | `verified_no_change` | implementor | Task-451 confirmation, revision, report digest, advisory lock, lease renewal and budget fences remain intact: `publish_prepared` takes `managed_target(lock=True)` (455-457), computes `graphs_empty_at_start` once under lock (549-551), `store_prepared` renews per chunk/flush (1187-1240), single commit (597); 452 does not alter ordering or add/remove a fence. Evidence task 451 + code sections 1.3-1.5 at revision 261bc96e. |
| `A-452-HISTORICAL-ACCOUNT` | `verified_no_change` | implementor | Historical 449/390 numbers accounted separately: store_ms 243,569.8 -> 490,983.5 (+247,413.7 ms); probe 36.2%, merge 68.0%, update premium 0.95%, negative build/additive/staging shares, 1,619.9 ms unattributed; shares overlap and sum >100% because they are ratios to one delta, not independent additive causes; update execute upper bound; historical source 081309ed vs current target files diff-identical; no current plans/latency inferred from call counts; unmeasured stages named in report section 3; no timing campaign. Verified at revision 261bc96e. |
| `A-452-WITNESS-GUARD` | `verified_no_change` | implementor | Two standalone host witness scripts under `.ai/tmp/452/` exercised the real preparation, streaming, `graphs_empty_at_start`, `store_prepared`, `save_aggregates`, `_merge_additive_chunk`, `_existing_metrics_by_key`, `merge_additive_metrics` and validation paths with fake session/in-memory spies; exact scripts/outputs embedded in Appendices A-B; no Docker/PostgreSQL/Redis/app/browser/network/timing started; transient in-memory magic stub only; DB-backed tests read not executed; no production/test files edited at revision 261bc96e. |

## 6. Environment, revision and checks

- **Revision:** `261bc96ea7cdf00af284fda6baecf4363645b5b0`; source code identical to audit baseline `c6e8a64b87b318da44f37f9047d150625e93123a` (only roadmap pin test changed by prior task closure). `tests_to_run: []`.
- **Host:** Windows host worktree `C:\py_dev\mkobi\.worktrees\tidy-squid`; `.venv\Scripts\python.exe` Python 3.13.14; no Docker/PostgreSQL/app started.
- **Transient Windows libmagic workaround:** scratch scripts set `sys.modules.setdefault("magic", types.ModuleType("magic"))` before importing `mkobi.workers.ingestion_batch_worker`; no repository file was edited for this.
- **Commands run for evidence:** the two witness commands in section 2.1; both exited 0 (`PROBE_MERGE_WITNESS_OK`; `PREPARATION_STORE_WITNESS_OK`). Existing DB-backed tests and `Makefile.ps1` DB targets were not run. `roadmap.py check` / roadmap tests are run only for task closure and are separate from this audit evidence.

## Appendix A - probe/merge witness script and exact output

Script `.ai/tmp/452/witness_probe_merge.py` SHA-256 `62d2a157a9b87c1ffe6f01b23daf1f6d104fc025b528f8d4b16c0d0e7c979a11`. Log `.ai/tmp/452/probe-merge.log` SHA-256 `bff8c68a061b44f00317887ab99c1233dc0f7f6ae966ecf98ff62fe3c4bb6853`.

```python
"""Bounded local witness for task 452: StorageManager additive probe/merge path.

No Docker, PostgreSQL, app, network or timing campaign. A fake async session
captures compiled PostgreSQL statement shapes and simulates the two reads and
the upsert against an in-memory row map. In-process spies count per-row and
per-graph Python operations. Outcomes are asserted for the Fresh skip path,
a populated APPEND with existing and new keys, an unproved-empty graph and a
mixed-graph direct call.
"""

from __future__ import annotations

import asyncio
import json
import sys
import types
from collections import Counter
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

# Host-only libmagic gap: not needed by StorageManager, but keep worker imports safe.
if "magic" not in sys.modules:
    sys.modules["magic"] = types.ModuleType("magic")

import sqlalchemy
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import UUID as PG_UUID

import mkobi.data.storage.manager as manager_mod
import mkobi.models.ingestion_batch as model_mod
from mkobi.data.storage.manager import StorageManager
from mkobi.models.enums import AggregateMergePolicy
from mkobi.models.ingestion_batch import (
    COVERAGE_KEY,
    AggregateCoverage,
    MeasureObservation,
    PairObservation,
    merge_additive_metrics,
)

PG = postgresql.dialect()
ORIG_CANONICALIZE = manager_mod._canonicalize_dims

MEASURES = ("RtgPerSum", "StandRtgPerSum")
PAIR_KEY = "RtgPerSum__StandRtgPerSum"


def managed_metrics(
    values: dict[str, float | None],
    *,
    observed: dict[str, int | None],
    eligible: int | None = 1,
    joint: int | None = 1,
    raw_sum: float | None = None,
    standard_sum: float | None = None,
) -> dict[str, Any]:
    coverage = AggregateCoverage(
        eligible_facts=eligible,
        measures={
            measure: MeasureObservation(observed=observed[measure])
            for measure in MEASURES
        },
        pairs={
            PAIR_KEY: PairObservation(
                joint_observed=joint,
                raw_sum=raw_sum,
                standard_sum=standard_sum,
            )
        },
    )
    return {**values, COVERAGE_KEY: coverage.model_dump(mode="json")}


class FakeResult:
    def __init__(self, rows: list[Any], scalar: bool = False) -> None:
        self._rows = list(rows)
        self._scalar = scalar

    def __iter__(self):
        return iter(self._rows)

    def scalars(self):
        return FakeScalarResult(self._rows)

    def all(self):
        return list(self._rows)

    def first(self):
        return self._rows[0] if self._rows else None


class FakeScalarResult:
    def __init__(self, rows: list[Any]) -> None:
        self._rows = rows

    def all(self):
        return list(self._rows)


def _one_line(sql: str) -> str:
    return " ".join(sql.split())


def _compiled(statement: Any, parameters: dict[str, Any] | None) -> tuple[str, dict[str, Any]]:
    compiled = statement.compile(dialect=PG)
    merged = dict(compiled.params)
    if parameters:
        merged.update(parameters)
    return _one_line(str(compiled)), merged


class FakeAsyncSession:
    """Captures statement shapes and applies the three storage statements."""

    def __init__(self, graph_ids: set[UUID]) -> None:
        self.graph_ids = set(graph_ids)
        # (dashboard_id, graph_id, canonical python json key) -> (dims, metrics)
        self.stored: dict[tuple[UUID, UUID, str], tuple[dict[str, Any], dict[str, Any]]] = {}
        self.statements: list[dict[str, Any]] = []

    def _key(self, dims: dict[str, Any]) -> str:
        return json.dumps(ORIG_CANONICALIZE(dims), sort_keys=True)

    async def execute(self, statement: Any, parameters: dict[str, Any] | None = None) -> FakeResult:
        sql, params = _compiled(statement, parameters)
        entry: dict[str, Any] = {
            "sql": sql,
            "param_keys": sorted(params.keys()),
            "parameters": params,
        }
        self.statements.append(entry)

        if "FROM graphs" in sql:
            entry["kind"] = "validate_graphs_exist"
            return FakeResult(list(self.graph_ids), scalar=True)

        if "jsonb_array_elements_text" in sql and "existing_row" in sql:
            entry["kind"] = "probe_existing_metrics"
            # Pick UUID parameters by known dashboard/graph ids. The SQL's
            # dashboard_id and graph_id are embedded bound values here.
            uuids = [value for value in params.values() if isinstance(value, UUID)]
            graph_id = next((value for value in uuids if value in self.graph_ids), None)
            dashboard_id = next((value for value in uuids if value not in self.graph_ids), None)
            assert graph_id is not None and dashboard_id is not None, (uuids, sql, params)
            dims_document = params["existing_dims"]
            rows: list[tuple[dict[str, Any], dict[str, Any]]] = []
            for dims in dims_document:
                key = self._key(dims)
                stored = self.stored.get((dashboard_id, graph_id, key))
                if stored is not None:
                    rows.append(stored)
            entry["graph_id"] = graph_id
            entry["requested_keys"] = len(dims_document)
            entry["returned_rows"] = len(rows)
            return FakeResult(rows)

        if "INSERT INTO aggregated_data" in sql:
            entry["kind"] = "upsert_document"
            dashboard_id = params["dashboard_id"]
            document = params["document"]
            entry["graph_ids"] = sorted({str(item["graph_id"]) for item in document})
            entry["document_rows"] = len(document)
            entry["document_bytes"] = len(json.dumps(document))
            inserted = updated = 0
            for item in document:
                graph_id = UUID(item["graph_id"])
                key = self._key(item["dims"])
                slot = (dashboard_id, graph_id, key)
                if slot in self.stored:
                    updated += 1
                else:
                    inserted += 1
                self.stored[slot] = (item["dims"], item["metrics"])
            entry["inserted"] = inserted
            entry["updated"] = updated
            return FakeResult([])

        raise AssertionError(f"Unexpected statement: {sql}")

    def metrics_for(
        self, dashboard_id: UUID, graph_id: UUID, dims: dict[str, Any]
    ) -> dict[str, Any] | None:
        stored = self.stored.get((dashboard_id, graph_id, self._key(dims)))
        return None if stored is None else stored[1]

    def rows_for(self, dashboard_id: UUID, graph_id: UUID) -> list[tuple[dict[str, Any], dict[str, Any]]]:
        return [
            value
            for (stored_dashboard, stored_graph, _key), value in self.stored.items()
            if stored_dashboard == dashboard_id and stored_graph == graph_id
        ]


class Spies:
    """Installs in-memory wrappers; all state is process-local and restored."""

    def __init__(self) -> None:
        self.counts = Counter()
        self.merge_records: list[dict[str, Any]] = []
        self.probe_calls: list[int] = []
        self._originals: list[tuple[Any, str, Any]] = []

    def _patch(self, owner: Any, name: str, value: Any) -> None:
        self._originals.append((owner, name, getattr(owner, name)))
        setattr(owner, name, value)

    def install(self) -> None:
        original_canonicalize = manager_mod._canonicalize_dims

        def canonicalize_spy(data: Any) -> dict[str, Any]:
            self.counts["canonicalize_dims"] += 1
            return original_canonicalize(data)

        manager_mod._canonicalize_dims = canonicalize_spy

        original_manager_validate = manager_mod.validate_additive_metrics

        def manager_validate_spy(metrics: Any) -> None:
            self.counts["manager_validate_calls"] += 1
            return original_manager_validate(metrics)

        manager_mod.validate_additive_metrics = manager_validate_spy

        original_model_validate = model_mod.validate_additive_metrics

        def model_validate_spy(metrics: Any) -> None:
            self.counts["merge_inner_validate_calls"] += 1
            return original_model_validate(metrics)

        model_mod.validate_additive_metrics = model_validate_spy

        original_coverage_of = model_mod.coverage_of

        def coverage_spy(metrics: dict[str, Any]) -> Any:
            self.counts["coverage_of_calls"] += 1
            return original_coverage_of(metrics)

        model_mod.coverage_of = coverage_spy

        original_merge = manager_mod.merge_additive_metrics

        def merge_spy(existing: Any, incoming: Any) -> dict[str, Any]:
            self.counts["merge_additive_metrics"] += 1
            return original_merge(existing, incoming)

        manager_mod.merge_additive_metrics = merge_spy

        original_aggregate_key = StorageManager._aggregate_key

        def aggregate_key_spy(aggregate: dict[str, Any]) -> tuple[UUID, str]:
            self.counts["aggregate_key_calls"] += 1
            return original_aggregate_key(aggregate)

        StorageManager._aggregate_key = staticmethod(aggregate_key_spy)

        original_probe = StorageManager._existing_metrics_by_key
        state = self

        async def probe_spy(self, dashboard_id: UUID, aggregates: list[dict[str, Any]]):
            state.probe_calls.append(len(aggregates))
            state.counts["existing_metrics_by_key_calls"] += 1
            return await original_probe(self, dashboard_id, aggregates)

        StorageManager._existing_metrics_by_key = probe_spy

        original_merge_chunk = StorageManager._merge_additive_chunk

        async def merge_chunk_spy(
            self,
            dashboard_id: UUID,
            chunk: list[dict[str, Any]],
            *,
            graphs_empty_at_start: frozenset[UUID] = frozenset(),
        ) -> list[dict[str, Any]]:
            state.counts["merge_additive_chunk_calls"] += 1
            eligible = sum(
                1 for aggregate in chunk if aggregate["graph_id"] not in graphs_empty_at_start
            )
            result = await original_merge_chunk(
                self,
                dashboard_id,
                chunk,
                graphs_empty_at_start=graphs_empty_at_start,
            )
            state.merge_records.append(
                {
                    "chunk_rows": len(chunk),
                    "probe_rows": eligible,
                    "returned_same_list": result is chunk,
                    "returned_new_outer_rows": sum(
                        1
                        for returned in result
                        if all(returned is not source for source in chunk)
                    ),
                }
            )
            return result

        StorageManager._merge_additive_chunk = merge_chunk_spy

    def restore(self) -> None:
        for owner, name, value in reversed(self._originals):
            setattr(owner, name, value)
        self._originals.clear()

    def reset(self) -> None:
        self.counts.clear()
        self.merge_records.clear()
        self.probe_calls.clear()


def _shape_entry(statement: dict[str, Any]) -> dict[str, Any]:
    entry = {
        "kind": statement["kind"],
        "sql": statement["sql"],
        "param_keys": statement["param_keys"],
    }
    for key in (
        "requested_keys",
        "returned_rows",
        "graph_ids",
        "document_rows",
        "document_bytes",
        "inserted",
        "updated",
    ):
        if key in statement:
            entry[key] = statement[key]
    return entry


async def run_case(
    name: str,
    *,
    dashboard_id: UUID,
    aggregates: list[dict[str, Any]],
    graphs_empty_at_start: set[UUID],
    fake: FakeAsyncSession,
    spies: Spies,
):
    fake.statements.clear()
    spies.reset()
    manager = StorageManager(fake)
    result = await manager.save_aggregates(
        dashboard_id,
        aggregates,
        clear_old=False,
        merge=AggregateMergePolicy.ADDITIVE,
        graphs_empty_at_start=graphs_empty_at_start,
    )
    print(f"CASE {name}: returned={result} stored_rows={len(fake.stored)}")
    print(f"CASE {name}: counts={dict(sorted(spies.counts.items()))}")
    print(f"CASE {name}: merge_chunk={spies.merge_records}")
    print(f"CASE {name}: probe_call_sizes={spies.probe_calls}")
    for index, statement in enumerate(fake.statements):
        print(f"CASE {name}: statement[{index}]={_shape_entry(statement)}")
    return result


def _value_summary(metrics: dict[str, Any]) -> dict[str, Any]:
    coverage = metrics.get(COVERAGE_KEY, {})
    measures = coverage.get("measures", {})
    return {
        "values": {
            measure: metrics.get(measure) for measure in MEASURES
        },
        "observed": {
            measure: measures.get(measure, {}).get("observed")
            for measure in MEASURES
        },
        "eligible_facts": coverage.get("eligible_facts"),
        "pair": coverage.get("pairs", {}).get(PAIR_KEY),
    }


def _stored_summary(
    fake: FakeAsyncSession,
    dashboard_id: UUID,
    graph_id: UUID,
) -> dict[str, Any]:
    rows = fake.rows_for(dashboard_id, graph_id)
    return {
        "row_count": len(rows),
        "rows": sorted(
            (
                {
                    "region": dims.get("region"),
                    "date": dims.get("date"),
                    **_value_summary(metrics),
                }
                for dims, metrics in rows
            ),
            key=lambda item: item["region"],
        ),
    }


async def main() -> None:
    dashboard_id = uuid4()
    g1, g2, g3, g4, g5, populated = [uuid4() for _ in range(6)]
    fake = FakeAsyncSession({g1, g2, g3, g4, g5, populated})
    spies = Spies()
    spies.install()
    try:
        dims_a = {"date": "2024-01-03", "region": "A"}
        dims_b = {"date": "2024-01-03", "region": "B"}
        dims_c = {"date": "2024-01-04", "region": "C"}
        dims_d = {"date": "2024-01-05", "region": "D"}
        dims_e = {"date": "2024-01-05", "region": "E"}

        fresh_a = managed_metrics(
            {"RtgPerSum": 5.0, "StandRtgPerSum": 2.0},
            observed={"RtgPerSum": 1, "StandRtgPerSum": 1},
            eligible=1,
            joint=1,
            raw_sum=5.0,
            standard_sum=2.0,
        )
        fresh_b = managed_metrics(
            {"RtgPerSum": 0.0, "StandRtgPerSum": None},
            observed={"RtgPerSum": 1, "StandRtgPerSum": 0},
            eligible=1,
            joint=0,
        )
        fresh_c = managed_metrics(
            {"RtgPerSum": 3.0, "StandRtgPerSum": 4.0},
            observed={"RtgPerSum": 1, "StandRtgPerSum": 1},
            eligible=1,
            joint=1,
            raw_sum=3.0,
            standard_sum=4.0,
        )
        fresh = [
            {"graph_id": g1, "dims": dims_a, "metrics": fresh_a},
            {"graph_id": g1, "dims": dims_b, "metrics": fresh_b},
            {"graph_id": g1, "dims": dims_c, "metrics": fresh_c},
        ]
        await run_case(
            "FRESH_SKIP",
            dashboard_id=dashboard_id,
            aggregates=fresh,
            graphs_empty_at_start={g1},
            fake=fake,
            spies=spies,
        )
        assert fake.metrics_for(dashboard_id, g1, dims_a) == fresh_a
        assert len(fake.rows_for(dashboard_id, g1)) == 3
        print(
            "CASE FRESH_SKIP: outcome="
            + json.dumps(_stored_summary(fake, dashboard_id, g1), sort_keys=True)
        )

        # APPEND: graph g1 is populated; A and B match, D and E are new keys.
        incoming_a = managed_metrics(
            {"RtgPerSum": 7.0, "StandRtgPerSum": 3.0},
            observed={"RtgPerSum": 2, "StandRtgPerSum": 2},
            eligible=2,
            joint=2,
            raw_sum=7.0,
            standard_sum=3.0,
        )
        incoming_b = managed_metrics(
            {"RtgPerSum": None, "StandRtgPerSum": None},
            observed={"RtgPerSum": 0, "StandRtgPerSum": 0},
            eligible=1,
            joint=0,
        )
        incoming_d = managed_metrics(
            {"RtgPerSum": 9.0, "StandRtgPerSum": 1.0},
            observed={"RtgPerSum": 1, "StandRtgPerSum": 1},
            eligible=1,
            joint=1,
            raw_sum=9.0,
            standard_sum=1.0,
        )
        incoming_e = managed_metrics(
            {"RtgPerSum": None, "StandRtgPerSum": None},
            observed={"RtgPerSum": 0, "StandRtgPerSum": 0},
            eligible=1,
            joint=0,
        )
        append_rows = [
            {"graph_id": g1, "dims": dims_a, "metrics": incoming_a},
            {"graph_id": g1, "dims": dims_b, "metrics": incoming_b},
            {"graph_id": g1, "dims": dims_d, "metrics": incoming_d},
            {"graph_id": g1, "dims": dims_e, "metrics": incoming_e},
        ]
        await run_case(
            "APPEND_MIXED_EXISTING_AND_NEW",
            dashboard_id=dashboard_id,
            aggregates=append_rows,
            graphs_empty_at_start=frozenset(),
            fake=fake,
            spies=spies,
        )
        expected_a = merge_additive_metrics(fresh_a, incoming_a)
        expected_b = merge_additive_metrics(fresh_b, incoming_b)
        assert fake.metrics_for(dashboard_id, g1, dims_a) == expected_a
        assert fake.metrics_for(dashboard_id, g1, dims_b) == expected_b
        assert fake.metrics_for(dashboard_id, g1, dims_d) == incoming_d
        assert fake.metrics_for(dashboard_id, g1, dims_e) == incoming_e
        assert len(fake.rows_for(dashboard_id, g1)) == 5
        assert expected_a["RtgPerSum"] == 12.0
        assert expected_a["StandRtgPerSum"] == 5.0
        assert expected_a[COVERAGE_KEY]["measures"]["RtgPerSum"]["observed"] == 3
        assert expected_a[COVERAGE_KEY]["eligible_facts"] == 3
        assert expected_b["RtgPerSum"] == 0.0
        assert expected_b["StandRtgPerSum"] is None
        assert expected_b[COVERAGE_KEY]["measures"]["StandRtgPerSum"]["observed"] == 0
        print(
            "CASE APPEND_MIXED_EXISTING_AND_NEW: outcome="
            + json.dumps(_stored_summary(fake, dashboard_id, g1), sort_keys=True)
        )

        # Unproved-empty graph: probe runs and returns no rows; new-key fast path.
        g2_row = {
            "graph_id": g2,
            "dims": dims_a,
            "metrics": incoming_d,
        }
        await run_case(
            "PROBED_EMPTY_ALL_NEW_KEYS",
            dashboard_id=dashboard_id,
            aggregates=[g2_row],
            graphs_empty_at_start=frozenset(),
            fake=fake,
            spies=spies,
        )
        assert fake.metrics_for(dashboard_id, g2, dims_a) == incoming_d
        assert len(fake.rows_for(dashboard_id, g2)) == 1
        print(
            "CASE PROBED_EMPTY_ALL_NEW_KEYS: outcome="
            + json.dumps(_stored_summary(fake, dashboard_id, g2), sort_keys=True)
        )

        # Mixed-graph direct caller: two probe statements, one upsert statement.
        mixed = [
            {"graph_id": g3, "dims": dims_a, "metrics": incoming_a},
            {"graph_id": g4, "dims": dims_a, "metrics": incoming_d},
        ]
        await run_case(
            "MIXED_GRAPH_DIRECT",
            dashboard_id=dashboard_id,
            aggregates=mixed,
            graphs_empty_at_start=frozenset(),
            fake=fake,
            spies=spies,
        )
        assert fake.metrics_for(dashboard_id, g3, dims_a) == incoming_a
        assert fake.metrics_for(dashboard_id, g4, dims_a) == incoming_d
        assert fake.statements[1]["kind"] == "probe_existing_metrics"
        assert fake.statements[2]["kind"] == "probe_existing_metrics"
        assert fake.statements[3]["kind"] == "upsert_document"
        assert fake.statements[3]["document_rows"] == 2

        # Malformed value/count pair on a proven-empty graph still refuses
        # before probe/document/upsert: the per-row validation runs on skip path.
        malformed = managed_metrics(
            {"RtgPerSum": 5.0, "StandRtgPerSum": None},
            observed={"RtgPerSum": 0, "StandRtgPerSum": 0},
            eligible=1,
            joint=0,
        )
        fake.statements.clear()
        spies.reset()
        manager = StorageManager(fake)
        try:
            await manager.save_aggregates(
                dashboard_id,
                [{"graph_id": g5, "dims": dims_a, "metrics": malformed}],
                clear_old=False,
                merge=AggregateMergePolicy.ADDITIVE,
                graphs_empty_at_start={g5},
            )
            raise AssertionError("malformed metrics were accepted")
        except ValueError as exc:
            print(f"CASE MALFORMED_FRESH_REFUSAL: error={type(exc).__name__}: {exc}")
        print(f"CASE MALFORMED_FRESH_REFUSAL: counts={dict(sorted(spies.counts.items()))}")
        print(
            "CASE MALFORMED_FRESH_REFUSAL: statements="
            + str([item.get("kind") for item in fake.statements])
        )
        assert len(fake.statements) == 1
        assert fake.statements[0]["kind"] == "validate_graphs_exist"
        assert len(fake.rows_for(dashboard_id, g5)) == 0

        # Direct outcome checks for legacy unstated coverage and key mismatch.
        legacy = {"RtgPerSum": 5.0, "StandRtgPerSum": 2.0}
        managed = managed_metrics(
            {"RtgPerSum": 7.0, "StandRtgPerSum": 3.0},
            observed={"RtgPerSum": 1, "StandRtgPerSum": 1},
            eligible=1,
            joint=1,
            raw_sum=7.0,
            standard_sum=3.0,
        )
        legacy_merged = merge_additive_metrics(legacy, managed)
        assert COVERAGE_KEY not in legacy_merged
        assert legacy_merged == {"RtgPerSum": 12.0, "StandRtgPerSum": 5.0}
        print(f"CASE LEGACY_MERGE: legacy_merged={legacy_merged}")
        try:
            merge_additive_metrics(legacy, {"RtgPerSum": 1.0})
            raise AssertionError("measure key mismatch accepted")
        except ValueError as exc:
            print(f"CASE KEY_MISMATCH_REFUSAL: error={type(exc).__name__}: {exc}")

        print("PROBE_MERGE_WITNESS_OK")
    finally:
        spies.restore()


if __name__ == "__main__":
    asyncio.run(main())
```

```text
CASE FRESH_SKIP: returned=3 stored_rows=3
CASE FRESH_SKIP: counts={'canonicalize_dims': 6, 'coverage_of_calls': 3, 'manager_validate_calls': 3, 'merge_additive_chunk_calls': 1}
CASE FRESH_SKIP: merge_chunk=[{'chunk_rows': 3, 'probe_rows': 0, 'returned_same_list': True, 'returned_new_outer_rows': 0}]
CASE FRESH_SKIP: probe_call_sizes=[]
CASE FRESH_SKIP: statement[0]={'kind': 'validate_graphs_exist', 'sql': 'SELECT graphs.id FROM graphs WHERE graphs.id IN (__[POSTCOMPILE_id_1]) AND graphs.dashboard_id = %(dashboard_id_1)s::UUID', 'param_keys': ['dashboard_id_1', 'id_1']}
CASE FRESH_SKIP: statement[1]={'kind': 'upsert_document', 'sql': 'INSERT INTO aggregated_data (dashboard_id, graph_id, dims, metrics) SELECT %(dashboard_id)s::UUID AS dashboard_id, anon_1.graph_id, anon_1.dims, anon_1.metrics FROM jsonb_to_recordset(%(document)s::JSONB) AS anon_1(graph_id UUID, dims JSONB, metrics JSONB) ON CONFLICT (dashboard_id, graph_id, ((dims)::text)) DO UPDATE SET metrics = excluded.metrics', 'param_keys': ['dashboard_id', 'document'], 'graph_ids': ['0d7f6980-b782-4fb6-911b-33bb6c4863a1'], 'document_rows': 3, 'document_bytes': 1134, 'inserted': 3, 'updated': 0}
CASE FRESH_SKIP: outcome={"row_count": 3, "rows": [{"date": "2024-01-03", "eligible_facts": 1, "observed": {"RtgPerSum": 1, "StandRtgPerSum": 1}, "pair": {"joint_observed": 1, "raw_sum": 5.0, "standard_sum": 2.0}, "region": "A", "values": {"RtgPerSum": 5.0, "StandRtgPerSum": 2.0}}, {"date": "2024-01-03", "eligible_facts": 1, "observed": {"RtgPerSum": 1, "StandRtgPerSum": 0}, "pair": {"joint_observed": 0, "raw_sum": null, "standard_sum": null}, "region": "B", "values": {"RtgPerSum": 0.0, "StandRtgPerSum": null}}, {"date": "2024-01-04", "eligible_facts": 1, "observed": {"RtgPerSum": 1, "StandRtgPerSum": 1}, "pair": {"joint_observed": 1, "raw_sum": 3.0, "standard_sum": 4.0}, "region": "C", "values": {"RtgPerSum": 3.0, "StandRtgPerSum": 4.0}}]}
CASE APPEND_MIXED_EXISTING_AND_NEW: returned=4 stored_rows=5
CASE APPEND_MIXED_EXISTING_AND_NEW: counts={'aggregate_key_calls': 4, 'canonicalize_dims': 18, 'coverage_of_calls': 12, 'existing_metrics_by_key_calls': 1, 'manager_validate_calls': 4, 'merge_additive_chunk_calls': 1, 'merge_additive_metrics': 2, 'merge_inner_validate_calls': 4}
CASE APPEND_MIXED_EXISTING_AND_NEW: merge_chunk=[{'chunk_rows': 4, 'probe_rows': 4, 'returned_same_list': False, 'returned_new_outer_rows': 4}]
CASE APPEND_MIXED_EXISTING_AND_NEW: probe_call_sizes=[4]
CASE APPEND_MIXED_EXISTING_AND_NEW: statement[0]={'kind': 'validate_graphs_exist', 'sql': 'SELECT graphs.id FROM graphs WHERE graphs.id IN (__[POSTCOMPILE_id_1]) AND graphs.dashboard_id = %(dashboard_id_1)s::UUID', 'param_keys': ['dashboard_id_1', 'id_1']}
CASE APPEND_MIXED_EXISTING_AND_NEW: statement[1]={'kind': 'probe_existing_metrics', 'sql': 'SELECT existing_row.dims, existing_row.metrics FROM jsonb_array_elements_text(%(existing_dims)s::JSONB) AS anon_1(dims_text) JOIN LATERAL (SELECT aggregated_data.dims AS dims, aggregated_data.metrics AS metrics FROM aggregated_data WHERE aggregated_data.dashboard_id = %(dashboard_id_1)s::UUID AND aggregated_data.graph_id = %(graph_id_1)s::UUID AND CAST(aggregated_data.dims AS TEXT) = anon_1.dims_text) AS existing_row ON true', 'param_keys': ['dashboard_id_1', 'existing_dims', 'graph_id_1'], 'requested_keys': 4, 'returned_rows': 2}
CASE APPEND_MIXED_EXISTING_AND_NEW: statement[2]={'kind': 'upsert_document', 'sql': 'INSERT INTO aggregated_data (dashboard_id, graph_id, dims, metrics) SELECT %(dashboard_id)s::UUID AS dashboard_id, anon_1.graph_id, anon_1.dims, anon_1.metrics FROM jsonb_to_recordset(%(document)s::JSONB) AS anon_1(graph_id UUID, dims JSONB, metrics JSONB) ON CONFLICT (dashboard_id, graph_id, ((dims)::text)) DO UPDATE SET metrics = excluded.metrics', 'param_keys': ['dashboard_id', 'document'], 'graph_ids': ['0d7f6980-b782-4fb6-911b-33bb6c4863a1'], 'document_rows': 4, 'document_bytes': 1517, 'inserted': 2, 'updated': 2}
CASE APPEND_MIXED_EXISTING_AND_NEW: outcome={"row_count": 5, "rows": [{"date": "2024-01-03", "eligible_facts": 3, "observed": {"RtgPerSum": 3, "StandRtgPerSum": 3}, "pair": {"joint_observed": 3, "raw_sum": 12.0, "standard_sum": 5.0}, "region": "A", "values": {"RtgPerSum": 12.0, "StandRtgPerSum": 5.0}}, {"date": "2024-01-03", "eligible_facts": 2, "observed": {"RtgPerSum": 1, "StandRtgPerSum": 0}, "pair": {"joint_observed": 0, "raw_sum": null, "standard_sum": null}, "region": "B", "values": {"RtgPerSum": 0.0, "StandRtgPerSum": null}}, {"date": "2024-01-04", "eligible_facts": 1, "observed": {"RtgPerSum": 1, "StandRtgPerSum": 1}, "pair": {"joint_observed": 1, "raw_sum": 3.0, "standard_sum": 4.0}, "region": "C", "values": {"RtgPerSum": 3.0, "StandRtgPerSum": 4.0}}, {"date": "2024-01-05", "eligible_facts": 1, "observed": {"RtgPerSum": 1, "StandRtgPerSum": 1}, "pair": {"joint_observed": 1, "raw_sum": 9.0, "standard_sum": 1.0}, "region": "D", "values": {"RtgPerSum": 9.0, "StandRtgPerSum": 1.0}}, {"date": "2024-01-05", "eligible_facts": 1, "observed": {"RtgPerSum": 0, "StandRtgPerSum": 0}, "pair": {"joint_observed": 0, "raw_sum": null, "standard_sum": null}, "region": "E", "values": {"RtgPerSum": null, "StandRtgPerSum": null}}]}
CASE PROBED_EMPTY_ALL_NEW_KEYS: returned=1 stored_rows=6
CASE PROBED_EMPTY_ALL_NEW_KEYS: counts={'canonicalize_dims': 3, 'coverage_of_calls': 1, 'existing_metrics_by_key_calls': 1, 'manager_validate_calls': 1, 'merge_additive_chunk_calls': 1}
CASE PROBED_EMPTY_ALL_NEW_KEYS: merge_chunk=[{'chunk_rows': 1, 'probe_rows': 1, 'returned_same_list': True, 'returned_new_outer_rows': 0}]
CASE PROBED_EMPTY_ALL_NEW_KEYS: probe_call_sizes=[1]
CASE PROBED_EMPTY_ALL_NEW_KEYS: statement[0]={'kind': 'validate_graphs_exist', 'sql': 'SELECT graphs.id FROM graphs WHERE graphs.id IN (__[POSTCOMPILE_id_1]) AND graphs.dashboard_id = %(dashboard_id_1)s::UUID', 'param_keys': ['dashboard_id_1', 'id_1']}
CASE PROBED_EMPTY_ALL_NEW_KEYS: statement[1]={'kind': 'probe_existing_metrics', 'sql': 'SELECT existing_row.dims, existing_row.metrics FROM jsonb_array_elements_text(%(existing_dims)s::JSONB) AS anon_1(dims_text) JOIN LATERAL (SELECT aggregated_data.dims AS dims, aggregated_data.metrics AS metrics FROM aggregated_data WHERE aggregated_data.dashboard_id = %(dashboard_id_1)s::UUID AND aggregated_data.graph_id = %(graph_id_1)s::UUID AND CAST(aggregated_data.dims AS TEXT) = anon_1.dims_text) AS existing_row ON true', 'param_keys': ['dashboard_id_1', 'existing_dims', 'graph_id_1'], 'requested_keys': 1, 'returned_rows': 0}
CASE PROBED_EMPTY_ALL_NEW_KEYS: statement[2]={'kind': 'upsert_document', 'sql': 'INSERT INTO aggregated_data (dashboard_id, graph_id, dims, metrics) SELECT %(dashboard_id)s::UUID AS dashboard_id, anon_1.graph_id, anon_1.dims, anon_1.metrics FROM jsonb_to_recordset(%(document)s::JSONB) AS anon_1(graph_id UUID, dims JSONB, metrics JSONB) ON CONFLICT (dashboard_id, graph_id, ((dims)::text)) DO UPDATE SET metrics = excluded.metrics', 'param_keys': ['dashboard_id', 'document'], 'graph_ids': ['08b3866a-e184-4c5d-b53f-22af81edf116'], 'document_rows': 1, 'document_bytes': 377, 'inserted': 1, 'updated': 0}
CASE PROBED_EMPTY_ALL_NEW_KEYS: outcome={"row_count": 1, "rows": [{"date": "2024-01-03", "eligible_facts": 1, "observed": {"RtgPerSum": 1, "StandRtgPerSum": 1}, "pair": {"joint_observed": 1, "raw_sum": 9.0, "standard_sum": 1.0}, "region": "A", "values": {"RtgPerSum": 9.0, "StandRtgPerSum": 1.0}}]}
CASE MIXED_GRAPH_DIRECT: returned=2 stored_rows=8
CASE MIXED_GRAPH_DIRECT: counts={'canonicalize_dims': 6, 'coverage_of_calls': 2, 'existing_metrics_by_key_calls': 1, 'manager_validate_calls': 2, 'merge_additive_chunk_calls': 1}
CASE MIXED_GRAPH_DIRECT: merge_chunk=[{'chunk_rows': 2, 'probe_rows': 2, 'returned_same_list': True, 'returned_new_outer_rows': 0}]
CASE MIXED_GRAPH_DIRECT: probe_call_sizes=[2]
CASE MIXED_GRAPH_DIRECT: statement[0]={'kind': 'validate_graphs_exist', 'sql': 'SELECT graphs.id FROM graphs WHERE graphs.id IN (__[POSTCOMPILE_id_1]) AND graphs.dashboard_id = %(dashboard_id_1)s::UUID', 'param_keys': ['dashboard_id_1', 'id_1']}
CASE MIXED_GRAPH_DIRECT: statement[1]={'kind': 'probe_existing_metrics', 'sql': 'SELECT existing_row.dims, existing_row.metrics FROM jsonb_array_elements_text(%(existing_dims)s::JSONB) AS anon_1(dims_text) JOIN LATERAL (SELECT aggregated_data.dims AS dims, aggregated_data.metrics AS metrics FROM aggregated_data WHERE aggregated_data.dashboard_id = %(dashboard_id_1)s::UUID AND aggregated_data.graph_id = %(graph_id_1)s::UUID AND CAST(aggregated_data.dims AS TEXT) = anon_1.dims_text) AS existing_row ON true', 'param_keys': ['dashboard_id_1', 'existing_dims', 'graph_id_1'], 'requested_keys': 1, 'returned_rows': 0}
CASE MIXED_GRAPH_DIRECT: statement[2]={'kind': 'probe_existing_metrics', 'sql': 'SELECT existing_row.dims, existing_row.metrics FROM jsonb_array_elements_text(%(existing_dims)s::JSONB) AS anon_1(dims_text) JOIN LATERAL (SELECT aggregated_data.dims AS dims, aggregated_data.metrics AS metrics FROM aggregated_data WHERE aggregated_data.dashboard_id = %(dashboard_id_1)s::UUID AND aggregated_data.graph_id = %(graph_id_1)s::UUID AND CAST(aggregated_data.dims AS TEXT) = anon_1.dims_text) AS existing_row ON true', 'param_keys': ['dashboard_id_1', 'existing_dims', 'graph_id_1'], 'requested_keys': 1, 'returned_rows': 0}
CASE MIXED_GRAPH_DIRECT: statement[3]={'kind': 'upsert_document', 'sql': 'INSERT INTO aggregated_data (dashboard_id, graph_id, dims, metrics) SELECT %(dashboard_id)s::UUID AS dashboard_id, anon_1.graph_id, anon_1.dims, anon_1.metrics FROM jsonb_to_recordset(%(document)s::JSONB) AS anon_1(graph_id UUID, dims JSONB, metrics JSONB) ON CONFLICT (dashboard_id, graph_id, ((dims)::text)) DO UPDATE SET metrics = excluded.metrics', 'param_keys': ['dashboard_id', 'document'], 'graph_ids': ['239a6e6f-30a8-4fab-ac47-1a59c3e59252', '9db983f2-ecee-4d45-8258-02858d7c8ef7'], 'document_rows': 2, 'document_bytes': 754, 'inserted': 2, 'updated': 0}
CASE MALFORMED_FRESH_REFUSAL: error=ValueError: Stored measure 'RtgPerSum' carries a value with zero observations
CASE MALFORMED_FRESH_REFUSAL: counts={'canonicalize_dims': 1, 'coverage_of_calls': 1, 'manager_validate_calls': 1, 'merge_additive_chunk_calls': 1}
CASE MALFORMED_FRESH_REFUSAL: statements=['validate_graphs_exist']
CASE LEGACY_MERGE: legacy_merged={'RtgPerSum': 12.0, 'StandRtgPerSum': 5.0}
CASE KEY_MISMATCH_REFUSAL: error=ValueError: Additive merge requires identical measure key sets: ['RtgPerSum', 'StandRtgPerSum'] != ['RtgPerSum']
PROBE_MERGE_WITNESS_OK
```

## Appendix B - preparation/store witness script and exact output

Script `.ai/tmp/452/witness_preparation_store.py` SHA-256 `de0aa332e91cfc4e66811ca18f2729df2c550ef585ca216db9788590c3ca5dc6`. Log `.ai/tmp/452/preparation-store.log` SHA-256 `424fa68ba94968ff5505605e00cbbc4a81f58c414927ba922e37e955efa3c0c2`.

```python
"""Bounded local witness for task 452: preparation, streaming and store_prepared batching.

Uses real Polars/package preparation on a tiny synthetic Theiss-compatible CSV
set in a temporary directory, then exercises the real prepared-chunk generator
and the real worker store_prepared loop with an in-memory save spy. No Docker,
PostgreSQL, Redis, app, network or timing campaign is started.
"""

from __future__ import annotations

import asyncio
import csv
import gzip
import io
import json
import sys
import tempfile
import types
from collections import Counter
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

if "magic" not in sys.modules:
    sys.modules["magic"] = types.ModuleType("magic")

import polars as pl
from sqlalchemy.dialects import postgresql

import mkobi.data.processing.package_batch as package_batch
import mkobi.data.storage.manager as manager_mod
import mkobi.workers.ingestion_batch_worker as worker
from mkobi.config import ManagedBatchSettings
from mkobi.dashboard_packages.registry import load_dashboard_package
from mkobi.data.processing.package_batch import (
    aggregate_record,
    iter_prepared_graph_chunks,
    prepare_batch,
)
from mkobi.models.dashboard_package import (
    DashboardPackageBinding,
    DashboardPackageRuntimeIds,
    definition_fingerprints,
)
from mkobi.models.enums import AggregateMergePolicy, FileExtensionEnum
from mkobi.models.ingestion_batch import (
    BatchAdmission,
    BatchMemberDeclaration,
    ExecutionClaim,
    FrozenBatchContext,
    execution_policy_snapshot,
)
from mkobi.utils.batch_staging import BatchStaging

BASE = Path(__file__).resolve().parent
SCRATCH = BASE / "scratch"


def source_row(**changes: str | None) -> dict[str, str | None]:
    row = {
        "Competitor": " YES ",
        "researchDate": "2024-01-03",
        "targetAudience": "Adults",
        "articleLevel4Name_clean": "Clean category",
        "advertiserName_clean": "Clean advertiser",
        "brandName_clean": "Clean brand",
        "RtgPerSum": "100,5",
        "StandRtgPerSum": "50,25",
        "SalesRtgPerSum": "300,75",
        "StandSalesRtgPerSum": "125,125",
        "QuantitySum": "3,0",
        "adStandardDuration": "10,0",
        "adTypeName": "Spot",
        "adDistributionTypeName": "Network",
        "adPrimeTimeStatusName": "N/A",
        "adPositionTypeName": "First",
        "tvCompanyName": "Channel (Network)",
        "brandName": "Wrong raw brand",
        "BrandReport": "Wrong report brand",
        "articleLevel4Name": "Wrong raw category",
        "advertiserName": "Wrong raw advertiser",
        "irrelevantCreativeText": "Discard this text",
    }
    return row | changes


def input_bytes(rows: list[dict[str, str | None]]) -> bytes:
    fieldnames = list(rows[0]) if rows else list(source_row())
    text = io.StringIO(newline="")
    writer = csv.DictWriter(
        text, fieldnames=fieldnames, delimiter=";", lineterminator="\n"
    )
    writer.writeheader()
    writer.writerows(rows)
    return text.getvalue().encode("utf-8")


def batch_inputs(root: Path, member_rows: list[list[dict[str, str | None]]]):
    packaged = load_dashboard_package("theiss")
    full, data = definition_fingerprints(packaged)
    graphs = {chart.stored_graph_key: uuid4() for chart in packaged.charts}
    manifest = packaged.manifest
    binding = DashboardPackageBinding(
        package_key=manifest.key,
        schema_version=manifest.schema_version,
        version=manifest.version,
        processor_key=manifest.processor,
        processor_version=manifest.processor_version,
        snapshot=packaged,
        fingerprint=full,
        data_contract_fingerprint=data,
        definition_revision=1,
        runtime_ids=DashboardPackageRuntimeIds(graphs=graphs),
    )
    settings = ManagedBatchSettings(chunk_rows=2)
    admission = BatchAdmission(
        id=uuid4(),
        context=FrozenBatchContext(
            dashboard_id=uuid4(),
            uploader_id=uuid4(),
            binding=binding,
            reset_epoch=0,
        ),
        members=tuple(
            BatchMemberDeclaration(
                id=uuid4(),
                ordinal=index,
                filename=f"display{index}.csv",
                extension=FileExtensionEnum.CSV,
            )
            for index in range(len(member_rows))
        ),
        policy=execution_policy_snapshot(settings),
    )
    claim = ExecutionClaim(batch_id=admission.id, generation=1, token=uuid4())
    staging = BatchStaging(root, admission.id)
    for member, rows in zip(admission.members, member_rows, strict=True):
        staging.create_parent(member.original_reference).write_bytes(input_bytes(rows))
    return admission, claim, staging, settings, graphs


class WritePartsSpy:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.original = package_batch._write_parts

    def install(self) -> None:
        state = self

        def wrapper(
            source,
            graph,
            claim,
            staging,
            budget,
            *,
            published: bool = False,
        ):
            result = state.original(
                source,
                graph,
                claim,
                staging,
                budget,
                published=published,
            )
            state.calls.append(
                {
                    "chart_id": graph.chart_id,
                    "graph_id": str(graph.graph_id),
                    "published": published,
                    "parts": len(result.parts),
                    "rows": sum(part.rows for part in result.parts),
                }
            )
            return result

        package_batch._write_parts = wrapper

    def restore(self) -> None:
        package_batch._write_parts = self.original


class FakeScalarResult:
    def __init__(self, rows: list[UUID]) -> None:
        self._rows = rows

    def all(self) -> list[UUID]:
        return list(self._rows)


class GateDB:
    def __init__(self, populated: set[UUID]) -> None:
        self.populated = populated
        self.statements: list[dict[str, Any]] = []

    async def scalars(self, statement: Any) -> FakeScalarResult:
        compiled = statement.compile(dialect=postgresql.dialect())
        params = dict(compiled.params)
        self.statements.append(
            {
                "sql": " ".join(str(compiled).split()),
                "params": {key: repr(value) for key, value in params.items()},
            }
        )
        return FakeScalarResult(list(self.populated))


async def run() -> None:
    SCRATCH.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="case-", dir=SCRATCH) as temp_dir:
        root = Path(temp_dir)
        member_rows = [
            [
                source_row(),
                source_row(
                    researchDate="2024-01-04",
                    brandName_clean="Other brand",
                    RtgPerSum="50,0",
                    adStandardDuration="20,0",
                    adTypeName="Sponsor",
                ),
            ],
            [
                source_row(RtgPerSum="25,0"),
                source_row(
                    researchDate="2024-01-05",
                    brandName_clean="Third brand",
                    RtgPerSum="10,0",
                ),
            ],
        ]
        admission, claim, staging, settings, graphs = batch_inputs(root, member_rows)

        write_spy = WritePartsSpy()
        write_spy.install()
        try:
            prepared = prepare_batch(admission, claim, staging, settings)
        finally:
            write_spy.restore()

        print(f"PREPARE: members={len(prepared.members)} graphs={len(prepared.graphs)}")
        print(
            "PREPARE: counts="
            + json.dumps(prepared.counts.model_dump(), sort_keys=True)
        )
        print(
            "PREPARE: incoming_dates="
            + str([item.isoformat() for item in prepared.incoming_dates])
        )
        print(
            "PREPARE: intermediate_rows="
            f"{prepared.intermediate_rows} intermediate_bytes={prepared.intermediate_bytes}"
            f" write_parts_calls={len(write_spy.calls)}"
        )
        member_calls = [call for call in write_spy.calls if not call["published"]]
        merged_calls = [call for call in write_spy.calls if call["published"]]
        print(
            "PREPARE: member_write_parts_calls="
            f"{len(member_calls)} member_parts={sum(call['parts'] for call in member_calls)}"
            f" member_part_rows={sum(call['rows'] for call in member_calls)}"
        )
        print(
            "PREPARE: merged_write_parts_calls="
            f"{len(merged_calls)} merged_parts={sum(call['parts'] for call in merged_calls)}"
            f" merged_part_rows={sum(call['rows'] for call in merged_calls)}"
        )
        per_member_graphs = [len(member.graphs) for member in prepared.members]
        member_parts = sum(
            len(graph.parts)
            for member in prepared.members
            for graph in member.graphs
        )
        merged_parts = sum(len(graph.parts) for graph in prepared.graphs)
        print(
            "PREPARE: per_member_graph_counts="
            f"{per_member_graphs} total_member_parts={member_parts}"
            f" total_merged_parts={merged_parts}"
        )
        print(
            "PREPARE: per_graph_merged="
            + str(
                [
                    {
                        "chart_id": graph.chart_id,
                        "parts": len(graph.parts),
                        "rows": sum(part.rows for part in graph.parts),
                    }
                    for graph in prepared.graphs
                ]
            )
        )

        # Real prepared-stream generator: count per-row aggregate_record calls,
        # coverage model construction and chunks read from the merged parts.
        stream_counts = Counter()
        original_aggregate_record = package_batch.aggregate_record
        original_stored_coverage = package_batch._stored_coverage

        def aggregate_spy(row, dimensions, measures):
            stream_counts["aggregate_record_calls"] += 1
            return original_aggregate_record(row, dimensions, measures)

        def coverage_spy(row, measures):
            stream_counts["stored_coverage_calls"] += 1
            return original_stored_coverage(row, measures)

        package_batch.aggregate_record = aggregate_spy
        package_batch._stored_coverage = coverage_spy
        try:
            chunks = list(iter_prepared_graph_chunks(prepared, staging, 2))
        finally:
            package_batch.aggregate_record = original_aggregate_record
            package_batch._stored_coverage = original_stored_coverage

        chart_by_graph = {graph.graph_id: graph.chart_id for graph in prepared.graphs}
        chunks_by_chart = Counter()
        records_by_chart = Counter()
        for chunk in chunks:
            chart = chart_by_graph[chunk.graph_id]
            chunks_by_chart[chart] += 1
            records_by_chart[chart] += len(chunk.records)
        print(
            "STREAM: chunks="
            f"{len(chunks)} records={sum(records_by_chart.values())}"
            f" aggregate_record_calls={stream_counts['aggregate_record_calls']}"
            f" stored_coverage_calls={stream_counts['stored_coverage_calls']}"
        )
        print(
            "STREAM: chunks_by_chart="
            + json.dumps(dict(sorted(chunks_by_chart.items())), sort_keys=True)
        )
        print(
            "STREAM: records_by_chart="
            + json.dumps(dict(sorted(records_by_chart.items())), sort_keys=True)
        )
        assert sum(records_by_chart.values()) == prepared.counts.aggregate_rows
        assert stream_counts["aggregate_record_calls"] == prepared.counts.aggregate_rows
        assert stream_counts["stored_coverage_calls"] == prepared.counts.aggregate_rows

        # Real worker gate query: one statement over the whole graph set.
        populated = {prepared.graphs[0].graph_id}
        gate_db = GateDB(populated)
        all_graph_ids = {graph.graph_id for graph in prepared.graphs}
        empty_at_start = await worker.graphs_empty_at_start(
            gate_db, admission.context.dashboard_id, all_graph_ids
        )
        print(
            "GATE: statements="
            f"{len(gate_db.statements)} populated={sorted(str(g) for g in populated)}"
            f" empty_at_start_count={len(empty_at_start)}"
        )
        print(f"GATE: sql={gate_db.statements[0]['sql']}")
        print(f"GATE: params={gate_db.statements[0]['params']}")
        assert len(gate_db.statements) == 1
        assert empty_at_start == all_graph_ids - populated

        # Real store_prepared loop with in-memory writes and lease renewal spy.
        async def drive_store(ceiling: int, empty_proof: set[UUID]):
            saves: list[dict[str, Any]] = []
            renewals: Counter = Counter()
            original_save = worker.StorageManager.save_aggregates
            original_renew = worker.renew_publication
            original_ceiling = worker.PUBLICATION_ROWS_PER_WRITE

            async def save_spy(
                self,
                dashboard_id,
                aggregates,
                clear_old=False,
                *,
                merge=AggregateMergePolicy.REPLACE,
                graphs_empty_at_start=frozenset(),
            ):
                saves.append(
                    {
                        "rows": len(aggregates),
                        "graphs": sorted({str(item["graph_id"]) for item in aggregates}),
                        "input_keys": sorted(aggregates[0].keys()) if aggregates else [],
                        "clear_old": clear_old,
                        "merge": merge.value,
                        "empty_proof_matches": set(graphs_empty_at_start)
                        == set(empty_proof),
                    }
                )
                return len(aggregates)

            async def renew_spy(claim_arg, db_arg, config_arg):
                renewals["calls"] += 1

            config = types.SimpleNamespace(
                managed_batch=types.SimpleNamespace(
                    db_statement_timeout_seconds=30
                )
            )
            worker.StorageManager.save_aggregates = save_spy
            worker.renew_publication = renew_spy
            worker.PUBLICATION_ROWS_PER_WRITE = ceiling
            try:
                await worker.store_prepared(
                    prepared,
                    staging,
                    admission.context.dashboard_id,
                    claim,
                    object(),
                    config,
                    2,
                    graphs_empty_at_start=frozenset(empty_proof),
                )
            finally:
                worker.StorageManager.save_aggregates = original_save
                worker.renew_publication = original_renew
                worker.PUBLICATION_ROWS_PER_WRITE = original_ceiling
            return saves, renewals

        actual_ceiling = worker.PUBLICATION_ROWS_PER_WRITE
        scaled_saves, scaled_renewals = await drive_store(2, set(all_graph_ids))
        actual_saves, actual_renewals = await drive_store(
            actual_ceiling, set(all_graph_ids)
        )
        print(
            "STORE: actual_ceiling="
            f"{actual_ceiling} rows_per_statement={worker.StorageManager.ROWS_PER_STATEMENT}"
        )
        print(
            "STORE: scaled_ceiling=2 "
            f"save_calls={len(scaled_saves)} total_rows={sum(s['rows'] for s in scaled_saves)}"
            f" renew_calls={scaled_renewals['calls']}"
        )
        print(
            "STORE: scaled_save_shapes="
            + json.dumps(
                [
                    {
                        "rows": save["rows"],
                        "single_graph": len(save["graphs"]) == 1,
                        "input_keys": save["input_keys"],
                        "clear_old": save["clear_old"],
                        "merge": save["merge"],
                        "empty_proof_matches": save["empty_proof_matches"],
                    }
                    for save in scaled_saves
                ],
                sort_keys=True,
            )
        )
        print(
            "STORE: scaled_save_rows="
            + str([save["rows"] for save in scaled_saves])
        )
        print(
            "STORE: actual_ceiling_save_calls="
            f"{len(actual_saves)} total_rows={sum(s['rows'] for s in actual_saves)}"
            f" save_rows={[save['rows'] for save in actual_saves]}"
            f" renew_calls={actual_renewals['calls']}"
        )
        assert sum(save["rows"] for save in scaled_saves) == prepared.counts.aggregate_rows
        assert all(save["rows"] <= 2 for save in scaled_saves)
        assert all(len(save["graphs"]) == 1 for save in scaled_saves)
        assert all(save["merge"] == "additive" for save in scaled_saves)
        assert all(not save["clear_old"] for save in scaled_saves)
        assert all(save["empty_proof_matches"] for save in scaled_saves)
        assert sum(save["rows"] for save in actual_saves) == prepared.counts.aggregate_rows
        assert all(save["rows"] <= actual_ceiling for save in actual_saves)
        assert all(len(save["graphs"]) == 1 for save in actual_saves)
        assert len(actual_saves) == len(prepared.graphs)
        print("PREPARATION_STORE_WITNESS_OK")


if __name__ == "__main__":
    asyncio.run(run())
```

```text
PREPARE: members=2 graphs=8
PREPARE: counts={"aggregate_rows": 24, "eligible_rows": 4, "excluded_rows": 0, "source_rows": 4}
PREPARE: incoming_dates=['2024-01-03', '2024-01-04', '2024-01-05']
PREPARE: intermediate_rows=56 intermediate_bytes=333784 write_parts_calls=24
PREPARE: member_write_parts_calls=16 member_parts=16 member_part_rows=32
PREPARE: merged_write_parts_calls=8 merged_parts=16 merged_part_rows=24
PREPARE: per_member_graph_counts=[8, 8] total_member_parts=16 total_merged_parts=16
PREPARE: per_graph_merged=[{'chart_id': 'annual-brand-volume', 'parts': 2, 'rows': 3}, {'chart_id': 'duration-mix', 'parts': 2, 'rows': 3}, {'chart_id': 'ad-type-mix', 'parts': 2, 'rows': 3}, {'chart_id': 'distribution-mix', 'parts': 2, 'rows': 3}, {'chart_id': 'prime-mix', 'parts': 2, 'rows': 3}, {'chart_id': 'position-mix', 'parts': 2, 'rows': 3}, {'chart_id': 'channel-mix', 'parts': 2, 'rows': 3}, {'chart_id': 'weekly-weight-scatter', 'parts': 2, 'rows': 3}]
STREAM: chunks=16 records=24 aggregate_record_calls=24 stored_coverage_calls=24
STREAM: chunks_by_chart={"ad-type-mix": 2, "annual-brand-volume": 2, "channel-mix": 2, "distribution-mix": 2, "duration-mix": 2, "position-mix": 2, "prime-mix": 2, "weekly-weight-scatter": 2}
STREAM: records_by_chart={"ad-type-mix": 3, "annual-brand-volume": 3, "channel-mix": 3, "distribution-mix": 3, "duration-mix": 3, "position-mix": 3, "prime-mix": 3, "weekly-weight-scatter": 3}
GATE: statements=1 populated=['b50aabf0-9bd1-417d-af99-10f580a17351'] empty_at_start_count=7
GATE: sql=SELECT DISTINCT aggregated_data.graph_id FROM aggregated_data WHERE aggregated_data.dashboard_id = %(dashboard_id_1)s::UUID AND aggregated_data.graph_id IN (__[POSTCOMPILE_graph_id_1])
GATE: params={'dashboard_id_1': "UUID('25559f9e-a73f-4704-8b6a-f3a513d7b98f')", 'graph_id_1': "[UUID('ba223462-7d42-4717-bbaf-1e19b3f04935'), UUID('9cd2c7cb-95a5-4937-b61f-79407a49f5c2'), UUID('b50aabf0-9bd1-417d-af99-10f580a17351'), UUID('d29201bf-bd54-4bdb-a45f-b288d999f85c'), UUID('9c5bd251-7aa5-4190-969e-8662a77d93c4'), UUID('c6897509-53aa-4ed7-9cec-59e5e9b7d5a8'), UUID('9b697a26-d547-4554-b865-6a5d017c77ad'), UUID('8e729d11-8e73-46a3-9d0a-88382791d85f')]"}
STORE: actual_ceiling=8000 rows_per_statement=16383
STORE: scaled_ceiling=2 save_calls=16 total_rows=24 renew_calls=49
STORE: scaled_save_shapes=[{"clear_old": false, "empty_proof_matches": true, "input_keys": ["dims", "graph_id", "metrics"], "merge": "additive", "rows": 2, "single_graph": true}, {"clear_old": false, "empty_proof_matches": true, "input_keys": ["dims", "graph_id", "metrics"], "merge": "additive", "rows": 1, "single_graph": true}, {"clear_old": false, "empty_proof_matches": true, "input_keys": ["dims", "graph_id", "metrics"], "merge": "additive", "rows": 2, "single_graph": true}, {"clear_old": false, "empty_proof_matches": true, "input_keys": ["dims", "graph_id", "metrics"], "merge": "additive", "rows": 1, "single_graph": true}, {"clear_old": false, "empty_proof_matches": true, "input_keys": ["dims", "graph_id", "metrics"], "merge": "additive", "rows": 2, "single_graph": true}, {"clear_old": false, "empty_proof_matches": true, "input_keys": ["dims", "graph_id", "metrics"], "merge": "additive", "rows": 1, "single_graph": true}, {"clear_old": false, "empty_proof_matches": true, "input_keys": ["dims", "graph_id", "metrics"], "merge": "additive", "rows": 2, "single_graph": true}, {"clear_old": false, "empty_proof_matches": true, "input_keys": ["dims", "graph_id", "metrics"], "merge": "additive", "rows": 1, "single_graph": true}, {"clear_old": false, "empty_proof_matches": true, "input_keys": ["dims", "graph_id", "metrics"], "merge": "additive", "rows": 2, "single_graph": true}, {"clear_old": false, "empty_proof_matches": true, "input_keys": ["dims", "graph_id", "metrics"], "merge": "additive", "rows": 1, "single_graph": true}, {"clear_old": false, "empty_proof_matches": true, "input_keys": ["dims", "graph_id", "metrics"], "merge": "additive", "rows": 2, "single_graph": true}, {"clear_old": false, "empty_proof_matches": true, "input_keys": ["dims", "graph_id", "metrics"], "merge": "additive", "rows": 1, "single_graph": true}, {"clear_old": false, "empty_proof_matches": true, "input_keys": ["dims", "graph_id", "metrics"], "merge": "additive", "rows": 2, "single_graph": true}, {"clear_old": false, "empty_proof_matches": true, "input_keys": ["dims", "graph_id", "metrics"], "merge": "additive", "rows": 1, "single_graph": true}, {"clear_old": false, "empty_proof_matches": true, "input_keys": ["dims", "graph_id", "metrics"], "merge": "additive", "rows": 2, "single_graph": true}, {"clear_old": false, "empty_proof_matches": true, "input_keys": ["dims", "graph_id", "metrics"], "merge": "additive", "rows": 1, "single_graph": true}]
STORE: scaled_save_rows=[2, 1, 2, 1, 2, 1, 2, 1, 2, 1, 2, 1, 2, 1, 2, 1]
STORE: actual_ceiling_save_calls=8 total_rows=24 save_rows=[3, 3, 3, 3, 3, 3, 3, 3] renew_calls=41
PREPARATION_STORE_WITNESS_OK
```
