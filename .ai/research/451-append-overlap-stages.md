# 451 - APPEND overlap stages and confirmation fences audit

- **Task:** `451` ("Audit APPEND overlap stages and confirmation fences"), `type: audit`, `status: pending` before this report, milestone `TRR-01`, objectives `OBJ-006`, `depends_on: []`, `executor: DeepSeek`, source findings `[TRR-R15, TRR-R13]`, `tests_to_run: []`.
- **Observed revision:** `8af2ec6e6dad703ba1877ef75771af7f8e0f07fc` (branch `worktree/mkobi-tidy-squid-5ef10521`); source code is unchanged from the audit baseline `c6e8a64b87b318da44f37f9047d150625e93123a` (intervening commits are task reports/closures and generated roadmap/task bookkeeping only).
- **Date:** 2026-12-18.
- **Scope and method:** read-only code and SQL-shape inspection plus bounded local host witnesses with spies/stubs. No production code, tests, docs, schema, budgets or locks were changed. No Docker, PostgreSQL, Redis, application server, browser, load or timing campaign was started. `tests_to_run: []`.
- **Authority followed:** PO decision `.ai/research/po-append-and-managed-read-audits.md` section "451 APPEND overlap stages" (confirmed 2026-12-17), task amendment `planner` 2026-12-17 (`scope_and_acceptance`), decision register rows `TRR-R13` and `TRR-R15`, and plan 110 section 3 `451`. Everything in the task file before its 2026-12-17 amendment is historical only; implementation, code changes and a long replay are outside this audit, and findings requiring implementation return to the Product Owner.
- **Deliverable:** `.ai/research/451-append-overlap-stages.md` (this report).

## 0. Verdict summary

| Question | Verdict | Summary |
| --- | --- | --- |
| Record-level audit verdict (`research_verdict`) | **`go`** | The read-only audit is complete; all material findings are disposed in [§7](#7-material-findings-and-residual-dispositions). No requirement amendment to `451` is needed; no task is created and no other task record is edited. Implementation/reuse decisions are returned to the Product Owner as pending decisions. |
| Recommendation on overlap options | **Keep current repeat-pass fences now; defer `reuse` until after task 490's date-only route and a PO decision; `rework` is subsumed by 490 plus the reuse/intersection design** | Current code reruns both phases on the confirmed attempt even when revision/digest are unchanged; historical overlap cost was about **192 s per pass, ~385 s combined and ~956 s wall**, with the segment probe dominating the shipped pre-date-only path. The stored report, digest, advisory lock and lease constrain a safe reuse, but the current stored report lacks an explicit prepared-input/binding/policy identity fence, and task 490 (approved, open, no dependency edge) is replacing the Theiss path. Keep is no-risk now; reuse is the recommended later optimization once the identity fence and date-only route exist; rework of the second-stage intersection scope belongs with that decision/490. |

**Historical vs current:** all 192/385/956 figures are historical profile observations of task 390 at revision `081309ed` on an instrumented image; this audit measured no current latency and claims none. Unmeasured stages are named in [§5](#5-historical-accounting-and-unmeasured-stages).

## 1. Phase 1 - committed/incoming bounds and disjoint fast exit

### 1.1 Code and query trace

- Entry: `detect_append_overlap` in `src/mkobi/workers/ingestion_batch_worker.py:265-385`.
  - `definition = binding.snapshot`; `graph_ids = binding.runtime_ids.graphs` (`300-302`).
  - Selects the **base graph** as the first chart whose dimensions equal `definition.processing.base_grain` (`303-307`). For Theiss at HEAD that is `G01`/`annual-brand-volume` with dimensions `['date', 'audience', 'category', 'advertiser', 'brand']` (`src/mkobi/dashboard_packages/theiss/charts.json`).
  - Calls the repository probe at lines `308-313`:
    `await AggregatedDataRepository().represented_dates_for_graph(target.id, graph_ids[base.stored_graph_key], db, prepared.incoming_dates)`.
  - `prepared.incoming_dates` is collected once per member from the canonical frame's `date` column (`src/mkobi/data/processing/package_batch.py:771-774`) into `incoming_dates: set[date]`, returned sorted in `PreparedBatch.incoming_dates` (`package_batch.py:971-986`; field `src/mkobi/models/ingestion_batch.py:525-543`). It is the union of all members' incoming represented dates, not the source file dates before canonicalization/exclusion.
- Repository query: `AggregatedDataRepository.represented_dates_for_graph` at `src/mkobi/db/repositories/aggregated_data_repo.py:270-303`:
  - empty `incoming_dates` returns `set()` with **no SQL** (`287-288`);
  - otherwise builds `value = literal_column("dims ->> 'date'")`, `ordered = sorted(incoming_dates)` and `select(value).where(model.dashboard_id == dashboard_id, model.graph_id == graph_id, value >= ordered[0].isoformat(), value <= ordered[-1].isoformat()).distinct()` (`289-301`);
  - intersects returned stored-date rows with `set(incoming_dates)` and returns `set[date]` (`302-303`). The result is exact represented shared dates, never row-limited; internal gaps inside the min/max span are removed by the set intersection. The literal `dims ->> 'date'` expression matches the shipped expression index `idx_aggregated_data_dashboard_graph_date`; date values stay bound parameters.
- Compiled statement witnessed (real repository method against a fake scalar session, literal rendering for report):
  ```sql
  SELECT DISTINCT dims ->> 'date'
  FROM aggregated_data
  WHERE aggregated_data.dashboard_id = '44444444-4444-4444-4444-444444444444'
    AND aggregated_data.graph_id = 'ab57baa7-2e9e-5085-83f8-a37707c61c58'
    AND dims ->> 'date' >= '2026-01-01'
    AND dims ->> 'date' <= '2026-01-10'
  ```
  In the witness: empty incoming -> `0` statements/`set()`; stored row `2026-01-05` inside the range but not in incoming `{2026-01-01, 2026-01-10}` -> returned `set()`; stored rows `2026-01-01, 2026-01-05, 2026-01-10` -> returned exactly `{2026-01-01, 2026-01-10}`.
- Disjoint fast exit: `detect_append_overlap` guards the whole second phase at line `323` with `if overlapping and segment_graph_ids and prepared.counts.eligible_rows:`. When the phase-1 intersection is empty, the prepared record stream is never created (`iter_prepared_graph_chunks` call not reached), the repository segment probe is never called, and `on_chunk` lease renewals do not run. The per-graph/summary report still records incoming row counts from `prepared.graphs` (`318-321`, `344-366`), with `matching=0`, `identical=0`, `level="none"`, `confirmation_required=False`, and empty `overlapping_dates` (`368-385`).

### 1.2 Shipped behaviour versus the rule (TRR-R15 / PO step 1)

The PO rule says: "Compare the stored and incoming minimum and maximum period values. Disjoint ranges finish at this stage." The shipped first phase is **not** a literal two-scalar comparison of stored MIN(date)/MAX(date) against incoming MIN/MAX. It is a bounded `SELECT DISTINCT dims ->> 'date'` query over the base graph's stored rows whose stored date text lies between the incoming minimum and maximum, followed by a Python set intersection with the incoming dates. This is stricter/complete for exact represented dates: it answers "no stored date in the incoming span equals any represented incoming date" rather than only "stored range and incoming range are disjoint", and it handles an internal gap (`stored {Jan5}` vs incoming `{Jan1,Jan10}` -> no hit). It asks only the base graph, not every graph; the docstring says G11/the base graph serve the date step while segment graphs serve the key step (`worker.py:275-283`). The disjoint fast exit is proven by the witness: disjoint incoming `2026-03-01..02` with no represented stored date called only `represented_dates_for_graph`; the prepared chunk iterator was created `0` times, `segment_key_overlap` was not called, `on_chunk` count was `0`, and the result was `level=none, confirmation_required=False, overlapping_dates=[]`.

## 2. Phase 2 - identity/segment intersection and result classifications

### 2.1 Code and query trace

- In `detect_append_overlap` (`worker.py:314-342`):
  - `segment_charts = [chart for chart in definition.charts if chart.segment_field is not None]` (`314-316`). For Theiss 2.0 that is **six** segment charts: `G05 duration-mix` (`duration_seconds`), `G06 ad-type-mix` (`ad_type`), `G07 distribution-mix` (`distribution`), `G08 prime-mix` (`prime_status`), `G09 position-mix` (`position`), `G10 channel-mix` (`channel`); the base grain charts `G01`-`G04` and `G11` (`weekly-weight-scatter`) have `segment_field=None` and are reported only in `excluded_chart_ids` (`381-383`).
  - `segment_graph_ids` is the set of stored graph ids for those six charts (`317`); `rows_by_graph` sums prepared part rows per stored graph for report fallback (`318-321`).
  - When the line-323 guard is true, `stream = iter_prepared_graph_chunks(prepared, staging, chunk_rows)` is created (`324`), and the repository method is awaited with a generator expression yielding `(chunk.graph_id, _canonicalize_dims(record.dims), record.metrics)` for `chunk.graph_id in segment_graph_ids` (`325-339`). The stream is closed in `finally` (`340-341`). Canonicalization uses `mkobi.data.storage.manager._canonicalize_dims` (`data/storage/manager.py:156-205`) so the probe's `dims` match the storage writer's canonical JSON text and unique index key.
  - `on_chunk` is passed to the repository (`338`); `publish_prepared` supplies `renew_overlap_chunk`, which awaits `renew_publication(claim, db, config)` once per bounded probe document (`worker.py:478-500`).
- Repository probe: `AggregatedDataRepository.segment_key_overlap` (`aggregated_data_repo.py:305-426`):
  - validates `shape` in `OVERLAP_SHAPES = ("temporary_table", "chunked")`; default `"chunked"` is the shipped measured shape (docstring `329-338`);
  - `_overlap_chunks` (`147-158`) bounds each document to `OVERLAP_ROWS_PER_STATEMENT = 4000` records (`117`), converting `(graph_id, dims, metrics)` to typed `{"graph_id", "dims", "metrics"}` document entries;
  - `_overlap_recordset` (`171-186`) is `jsonb_to_recordset(bindparam("document", type_=JSONB))` with typed `(graph_id UUID, dims JSONB, metrics JSONB)` columns; one JSONB bind parameter carries the document (the compiled witness displays `NULL` only because no bind value is supplied in static compilation; runtime passes `{"document": chunk}`);
  - `_overlap_counts_statement` (`189-221`) builds `SELECT incoming.graph_id, count(*) AS incoming_rows, count(match.id) AS matching_rows, count(*) FILTER (WHERE match.identical) AS identical_rows FROM jsonb_to_recordset(...) incoming LEFT OUTER JOIN LATERAL (SELECT aggregated_data.id, aggregated_data.metrics = incoming.metrics AS identical FROM aggregated_data WHERE aggregated_data.dashboard_id = ... AND aggregated_data.graph_id = incoming.graph_id AND CAST(aggregated_data.dims AS TEXT) = CAST(incoming.dims AS TEXT) LIMIT 1) match ON true GROUP BY incoming.graph_id`. The lateral `LIMIT 1` is the uniqueness probe against `uq_aggregated_data_dashboard_graph_dims` on `(dashboard_id, graph_id, (dims)::text)`. `matching_rows` counts exact stored aggregate keys; `identical_rows` counts those whose whole `metrics` JSONB document (including `__mkobi_coverage`) is exactly equal;
  - `_segment_overlap_chunked` (`395-426`) awaits `on_chunk` before each chunk statement, executes one statement per chunk, and sums per-graph counts across chunks. `_segment_overlap_temp_table` (`350-393`, DDL/truncate/inserts + one count query) is a selectable alternative not the default; no production code selects it.
- Witness: `_overlap_chunks` on 4,002 records produced chunks `[4000, 2]`; the chunked probe executed `2` statements with `2` `on_chunk` calls; two per-chunk rows for one graph (`(incoming=4000,matching=2,identical=1)` and `(incoming=2,matching=1,identical=0)`) accumulated to `GraphKeyOverlap(incoming=4002, matching=3, identical=1)`.
- With `detect_append_overlap` and Theiss: shared represented date `2026-01-01` plus segment record chunks produced call sequence `['represented_dates_for_graph', 'segment_key_overlap']`, yielded `3` prepared chunks (`1` base-graph chunk filtered out by the worker, `2` segment records), closed the stream once, passed `3` canonicalized records to the probe, invoked `on_chunk` twice (simulated 2-record chunks in the spy; real chunk size 4000), and returned `overlapping_dates=[2026-01-01]`, `level=key_overlap`, `confirmation_required=True`, totals `{incoming: 43, matching: 1, new: 42, identical: 0}`. Canonical dims observed for the first record: `{'brand': 'A', 'date': '2026-01-01', 'duration_seconds': '10'}`.

### 2.2 Theiss, future full-key templates and the intersection rule

- **Theiss (date mode per TRR-R13):** Theiss segment graph dimensions include `date` plus `audience, category, advertiser, brand` and the declared segment field (`duration_seconds`, `ad_type`, `distribution`, `prime_status`, `position`, `channel`). The phase-2 SQL compares the complete stored `dims` JSONB text at those segment graphs, so a match requires the same represented `date` (and all other dimensions) as well as the segment value. `matching>0` therefore proves a **key hit whose date is one of the exact shared stored dates**; `date_overlap` with `matching=0` warns only of date overlap. Current HEAD is still the pre-task-490 path observed by this audit: it does not implement the Theiss date-only-only policy as a dedicated date check; task 490 (`490-theiss-date-only-append-warnings.yaml`, open, approved by TRR-R13/plan 110) owns routing Theiss APPEND through the bounds/date policy and changing the warning copy. This audit does not edit or implement 490.
- **Future full-key template:** TRR-R13 says a full-key template compares the complete declared identity from all declared non-measure input fields in canonical order. Current phase 2 is package-generic over the package-declared segment graphs' stored `dims`; it compares the whole stored dimensions document, not an explicitly declared non-measure identity projection, and it only probes charts with `segment_field is not None`. For Theiss that happens to be the complete stored key; a future template with a different declared identity or without segment charts would need its own declaration/selection; no claim of future full-key support beyond the existing dims key is made here.
- **Intersecting bounds with no represented date in common:** phase 1 returns no `overlapping` dates (witnessed: incoming `Jan1, Jan10`; stored row `Jan5` inside the range -> `set()` intersection; `detect_append_overlap` skipped phase 2 and returned `level=none`, empty `overlapping_dates`). Bounds alone never trigger a hit; phase 2 is not run when there is no shared represented date.
- **Intersection scope of phase-2 work:** once `overlapping` is non-empty, `detect_append_overlap` consumes and probes **all** incoming segment-graph records, not just records whose `date` is in `overlapping_dates`. The witness passed a G05 record with `date=2026-01-10` while `overlapping_dates` was only `['2026-01-01']`; the probe consumed records with dates `['2026-01-01', '2026-01-10']` (`segment_records=3`). A record outside the represented-date intersection cannot match because `date` is part of the compared `dims` JSONB text, so the **decision** is still restricted to the intersection, but the **work** scans the complete incoming segment stream/keys. This is the material implementation cost for the TRR-R15 second-stage rule and is recorded for the PO/490/reuse decisions.
- **Computational phases versus result classifications:**
  - Phase 1 computation = base-graph `represented_dates_for_graph` range lookup + incoming set intersection -> `overlapping` date set. It does not decide `key_overlap`; an empty set skips phase 2.
  - Phase 2 computation = fully bounded `segment_key_overlap` probe over segment graph records -> per-graph `incoming/matching/new/identical` counts and aggregate totals.
  - Report `level` (`worker.py:368-373`): `none` when `not overlapping`; `key_overlap` when `totals["matching"]` is non-zero; otherwise `date_overlap` (shared represented date but no matching aggregate key). `identical` and per-graph values are diagnostics only; `identical` is exact `metrics` equality, including coverage, and is never a level input.
  - Raw report `confirmation_required = bool(overlapping)` (`377`); `publish_prepared` narrows it to `overlap.report["level"] == "key_overlap"` (`503-508`), so only Level 3 pauses. `date_overlap` publishes with informational notice and no decision; `key_overlap` pauses for explicit **Append anyway** (`confirm_load`/`load`) or **Cancel upload** (`cancel`). The witness showed date-overlap raw `confirmation_required=True` narrowed to `Level 3` gate false and `key_overlap` raw true; `date_overlap` refusal path does not call `await_confirmation`.

## 3. Confirmed attempt repeats and confirmation/revision/digest/lock/lease fences

### 3.1 Why both phases repeat

- `IngestionBatchService.load` (`src/mkobi/services/ingestion_batch_service.py:1093-1135`) obtains `managed_target(lock=True)`, loads the batch, re-validates frozen context through a second `managed_target`, then calls `repo.confirm_load(batch_id, generation, warning_revision, report_digest, db)` under `admit_intake`. On success it commits and calls `_deliver` for the confirmed `generation + 1`. `repo.confirm_load` (`ingestion_batch_repo.py:602-681`) refuses missing digest (`617-618`), refuses if batch missing, status is not `AWAITING_CONFIRMATION`, generation differs, warning revision differs, report is absent, or `overlap_report_digest(report) != report_digest` (`631-639`); on match it CAS-transitions to `QUEUED`, sets `confirmed_revision=warning_revision`, `confirmed_report_digest=report_digest`, `generation=generation+1`, new `job_id=batch_job_id(batch_id, generation+1)`, clears preparation/finalization instants, tokens/deadline (`640-665`), emits `confirmed`/`queued` stage events (`671-679`), and `_invalidate_outputs` resets member `PREPARING/PREPARED/FAILED` outputs to `UPLOADED`, retiring prepared references (`576-600`). The confirmed attempt is therefore a fresh queued unit that re-prepares members (historical preparation attempt 1/2 are distinct); nothing carries prepared aggregate chunks forward.
- `publish_prepared` (`worker.py:438-621`) calls `detect_append_overlap` **unconditionally** at lines `490-500` on every publication attempt, before it computes/narrows `report`, `current_revision`, `revision_moved`, `digest_moved` and the `await_confirmation` gate (`503-537`). There is no branch that reads `batch.overlap_report`/`confirmed_report_digest` to skip either phase; the stored report is compared only after recomputing: `digest_moved = batch.confirmed_report_digest is not None and batch.confirmed_report_digest != overlap_report_digest(report)` (`522-525`), and `revision_moved = batch.confirmed_revision is None or batch.confirmed_revision != current_revision` (`518-521`). Thus on the confirmed attempt where `confirmed_revision == state.published_revision` and the recomputed decision digest equals the confirmed digest, both phase-1 and phase-2 run again, then `confirmation_required and (revision_moved or digest_moved)` is false, so `store_overlap_report`/`enter_publication`/`store_prepared` proceed and publication happens (`538-597`). The overlap timer `overlap_started`/`overlap_ms` includes `detect_append_overlap` including `on_chunk` renewals (`469-501`).
- Witness `publish_prepared` sequences (patched in-process collaborators, real worker control flow):
  - warning attempt (`confirmed_revision=None`, `confirmed_report_digest=None`, `key_overlap`): `managed_target -> stop_heartbeat -> renew_publication -> repo.get -> detect_append_overlap -> renew_publication (chunk lease renewal) -> renew_publication (post-overlap) -> repo.await_confirmation -> db.commit`; no `store_overlap_report`/`enter_publication`/`store_prepared`; `detect` is clearly before `await_confirmation`, and no publication happens.
  - confirmed attempt unchanged (`confirmed_revision=1`, digest matches, `state.published_revision=1`): same prefix through `detect_append_overlap`, then `repo.store_overlap_report -> repo.enter_publication -> graphs_empty_at_start -> store_prepared -> rebuild_options -> renew_publication -> repo.complete_publication` with no second `await_confirmation`; `detect` still executed first and publication revision became `2`.
  - stale digest (`confirmed_revision=1`, wrong digest) and moved revision (`confirmed_revision=0`): sequence still `detect_append_overlap` followed by `repo.await_confirmation`, no publication. Thus the revision and digest fences remain active and re-request confirmation when either moved.
  - `date_overlap` raw report: no `await_confirmation`; `store_overlap_report` receives `level=date_overlap, confirmation_required=False`; no pause, no refusal.

### 3.2 What the stored report proves and what reuse would need

- Stored fields (migration `000000000010_add_ingestion_batch_overlap_report.py`): `IngestionBatch.overlap_report` JSONB; `await_confirmation` (`ingestion_batch_repo.py:518-554`) stores `overlap_report` (including `level`, incoming/overlapping dates, aggregate rows, excluded charts, raw/narrowed `confirmation_required`) alongside `incoming_dates`, `warning_revision`, `confirmation_started_at`, and clears execution token/lease while setting status `AWAITING_CONFIRMATION`. `store_overlap_report` (`556-574`) persists the report without changing status on the proceed path. `000000000011_add_ingestion_batch_confirmed_report_digest.py` adds `confirmed_report_digest`.
- `overlap_report_digest` (`src/mkobi/models/ingestion_batch.py:974-999`) hashes only decision-relevant fields: `level`, `incoming_dates`, `overlapping_dates`, `excluded_chart_ids`, `confirmation_required`, aggregate `incoming` and `matching`. It deliberately excludes `identical`, per-graph diagnostics and other drifting content. `build_overlap_report` (`1002-1012`) validates the stored report shape and attaches the computed digest. Witness: changing `identical` and per-graph diagnostics left digest equal; changing `matching`, `level` or `overlapping_dates` changed it; `OverlapReport` validation accepted the built report. Therefore the stored report proves the decision content the user was shown, and the digest is a compact fence for that decision, not a proof of all diagnostics.
- Confirmation fences verified by query-shape witness (`witness_confirmation_path.py`):
  - `confirm_load`: missing digest -> no SQL/False; stale digest or wrong generation/warning_revision/non-awaiting status/absent report -> select-only/False (no mutation); accepted case issues select + fenced `UPDATE ingestion_batches ... RETURNING` setting `confirmed_revision`, `confirmed_report_digest`, `generation+1`, `job_id`, `status=queued`, clearing prep/finalization instants and tokens/lease under `id/generation/status/warning_revision/expires/dashboard/uploader` predicates, then invalidates member outputs.
  - `await_confirmation` sets `status=awaiting_confirmation`, `incoming_dates`, `warning_revision`, `overlap_report`, `confirmation_started_at`, clears `execution_token`/`lease_deadline` under the execution claim/live-lease/prepared-member guard; `store_overlap_report` SET contains `overlap_report` only (no status change); `enter_publication` sets `status=publishing` under the same claim; `complete_publication` stamps `result`, `finished_at`, clears token/lease and marks members completed; revision increments only after successful options/store (`568-577`).
  - `cancel upload`: service `cancel` (`ingestion_batch_service.py:1137-1147`) loads batch, `repo.cancel(observation(batch), db)` -> `_terminal(..., CANCELLED)` update sets `status=cancelled`, `finished_at`, `error=NULL` guarded by observed id/generation/status/token/lease, `status != publishing` and live `expires_at`; it commits and returns status, never calls `store_prepared` or publishes. Repo query witness confirmed the CANCELLED update shape; service witness confirmed `load` stale digest raises `AppException(INVALID_TRANSITION)` with `details.current_report` containing refreshed digest/level and rolls back without delivering; accepted `load` calls `confirm_load`, commits and delivers.
- Advisory lock and lease: `publish_prepared` takes the per-dashboard advisory lock via `service.managed_target(..., lock=True)` (`455-457`) before overlap and holds it to commit; `on_chunk` renews the execution lease once per bounded probe document (`478-500`), plus bracket renewals before/after overlap and inside `store_prepared`; final deadline check before commit (`579-597`). No lock, lease or budget was widened in this audit. A reuse path would have to keep the same lock held while checking that `confirmed_revision == current published_revision`, the stored/confirmed report digest matches, and the **binding/definition, prepared input identity and overlap policy identity are unchanged** since the warning attempt. The current stored report/digest does not include an explicit binding/definition/prepared-input or policy-version identity (it includes chart ids/dims and decision counts only), and `confirm_load` reopens a new member preparation generation; therefore safe reuse requires an additional fence or proof not present in this audit. Reuse cannot skip the revision/digest checks; a moved revision must recompute/re-request as today.

## 4. Phase/result vocabulary mapping (summary table)

| Stage/term | Code anchor | What it does | Not to be confused with |
| --- | --- | --- | --- |
| Phase 1 computation | `worker.py:303-313`; `aggregated_data_repo.py:270-303` | Base-graph bounded `SELECT DISTINCT dims ->> 'date'` from incoming min/max range, intersected with incoming dates | Not stored MIN/MAX scalar comparison; not a hit by itself; not every graph |
| Disjoint fast exit | `worker.py:323` guard | Empty `overlapping` (or no segment graphs/eligible rows) skips stream + segment probe + on-chunk renewals | Does not send a refusal; report is `level=none`; incoming report fallback counts remain |
| Phase 2 computation | `worker.py:314-342`; `aggregated_data_repo.py:305-426` | Canonicalizes segment-graph incoming records; bounded 4000-row JSONB recordset + lateral uniqueness probe against stored `(dashboard_id, graph_id, (dims)::text)`; per-graph counts and totals | Not phase 1; not `identical`; probes all segment records when guard true |
| `identical` diagnostic | `aggregated_data_repo.py:199-220`; `models/ingestion_batch.py:921-927` | Exact whole `metrics` JSONB equality incl coverage for matching rows | Never decides level; excluded from digest |
| Report result `level=none` | `worker.py:368-385` | No shared represented date (or no matches and no overlap) | Silent publication; `confirmation_required=False` |
| Report result `level=date_overlap` | `worker.py:368-375` | Shared represented date(s), zero matching segment keys | Informational notice, no decision; raw `confirmation_required=True` narrowed to false by `publish_prepared` |
| Report result `level=key_overlap` | `worker.py:370-377`; `worker.py:507` | At least one matching incoming aggregate key at the declared segment grain | Only level that pauses `AWAITING_CONFIRMATION`; **Cancel upload** (`cancel`) or **Append anyway** (`confirm_load`/`load`) |
| Fences | `publish_prepared:490-597`; `confirm_load:602-681`; `await_confirmation:518-554` | advisory lock, lease renewals, revision/digest compare, confirmation CAS, report persistence, additive store, options, revision bump, completion | Reuse cannot bypass; current confirmed attempt recomputes before comparing |

## 5. Historical accounting and unmeasured stages

All figures below come from `.ai/research/390-publication-reference-profile.md` (recorded at source revision `081309ed`, instrumented image `sha256:52584a005bd8…`, host AMD Ryzen 7 250, worker cgroup 0.5 CPU/512 MiB, db 1 CPU/1 GiB, PostgreSQL 19, 11 `.csv.gz` corpus 34,220,706 compressed bytes, 677,349 stored aggregate rows / 8 graphs; host duty-cycle bursts 26.80% / 32.96% lost; the profile was delivered at `7607bdcf`/`933cc0e5` ancestry as recorded in task 449's done record). They are historical [M]/[D] observations only; this audit ran no timing campaign and makes no current latency claim.

| Quantity | Historical value | Label / provenance | Which pass/window |
| --- | --- | --- | --- |
| Confirmed attempt (`attempt 2`) `overlap_ms` | **192,437.1 ms** (~192.4 s) | [M] profile §4 line 126, includes the `389` lease renewal inside it | Confirmed attempt's overlap pass, inside arm B publication window attempt 2 (`684,515.1 ms`, [M] §4 line 123) |
| Warning attempt (`attempt 1`) overlap pass | **~192-194 s**, not directly instrumented as `overlap_ms` | [D] profile §7.3 lines 235-241: arm B unaccounted `197.52 s` is the warning attempt's overlap pass (same ~192-194 s as `389` acceptance) plus confirmation pause/queue/settle | Warning attempt's pass; it is part of the 197.52 s remainder, not inside the attempt-2 publication window |
| Combined two passes | **~385 s** (`192.437 + ~192-194`) | Sum of the measured confirmed pass and the derived warning pass; ~40% of 956.107 s wall | Both attempts, one pass each |
| Finalize-to-terminal wall | **956.107 s** | [M] profile §4 line 128 / §7.3 | Whole two-attempt append: preparation attempt 1 `35,516.6 ms` + attempt 2 `38,549.2 ms` (74.066 s), publication window attempt 2 `684,515.1 ms`, unaccounted `197.52 s` (warning attempt pass + confirmation pause + queue wait/settle) = 956.10 s check |
| Staging split inside each overlap pass | attempt 1 decode `2,096.1 ms`, construction `92,196.2 ms`; attempt 2 decode `2,408.3 ms`, construction `105,225.6 ms` | [M] profile §5.2 lines 152-157 (instrumented `iter_prepared_graph_chunks` labels `overlap`) | Preparation-stream decode/construction consumed by the overlap generator; construction 95.4-97.8% of staging span, decode 2.2-4.6% |
| Append store path probe/merge | stored-row probe `89,549.8 ms` (36.2% of store excess), merge `168,269.0 ms` (68.0%), in-place update premium `+2,351.3 ms` (0.95%) | [M] profile §6.2 lines 175-188 | Applies to `store_prepared` (additive merge), **not** the overlap pass; do not add or substitute these for overlap cost |

**Unmeasured gaps/names:** the 390 profile did not separately time phase 1 range lookup versus phase 2 SQL probe versus Python record canonicalization/filter/iterator consumption versus lease-renewal overhead inside `overlap_ms`; the warning attempt's 192-194 s pass is a remainder [D], not a direct `overlap_ms` measurement; the confirmation pause duration is not separated from that 197.52 s remainder; current-HEAD (and post-490 date-only-route) latency is unmeasured; host bursts mean historical absolutes carry duty-cycle uncertainty (see 390 §2). The 390 profile's 192 s costs are attributed to the **shipped pre-date-only segment pass**, consistent with task 451's queue note; the existing `389`/`390` artifacts are the existing plans/profile and no new attributable timing probe is taken here because (a) timing campaigns are forbidden and (b) the material uncertainty—cost after the approved date-only route and excluding the part removed by the shipped probe—cannot be resolved without that route/Docker/DB. No new index, dependency or budget change is proposed.

## 6. Keep, reuse and rework options

| Option | Evidence | Expected effect / cost | Risks and preservation requirements | Assessment |
| --- | --- | --- | --- | --- |
| **Keep** (status quo repeat) | `publish_prepared` unconditionally runs `detect_append_overlap` before fences (`490-537`); witness warning/confirmed sequences; historical ~192 s/pass, ~385 s combined, 956 s wall | Zero code/contract cost; preserves all fences, budgets, Cancel/Append paths. Cost is historical repeat pass; after task 490 date-only route the segment-probe cost may change and must be reassessed. | No semantic risk introduced; current shipped Theiss still uses segment-key probe not date-only-only path until 490; no fence widened. | **Immediate no-risk baseline**; recommended until 490 and PO reuse decision. |
| **Reuse** stored report on confirmed attempt | Stored `overlap_report`, `confirmed_report_digest`, `confirmed_revision`, `warning_revision`, `overlap_report_digest` excludes diagnostics (`models:974-1012`); confirmed attempt currently reruns detect before checking them; advisory lock held; witness `confirm_load`/`await_confirmation`/`store_overlap_report`/`enter_publication`/`cancel` shapes | Could skip the confirmed pass's ~192.4 s historical overlap cost (roughly half the combined pass cost; ~20% of 956 s wall), if safe. Requires worker/service/repo change plus tests; store/report/digest need an explicit binding/definition/prepared-input/policy identity fence (or equivalent proof); reuse must only occur when `confirmed_revision == current_revision`, digest matches, and inputs/binding unchanged under the advisory lock; revision moved must recompute/re-request; Cancel/Append and existing revision/digest fences preserved; no budget/lock widening. | Risk of stale report if uploads/binding/definition/policy changed between attempts; current stored report lacks input-hash/policy identity; diagnostics `identical` would not refresh on skipped pass (decision-only excluded, must be documented); task 490 changes Theiss policy so reuse must land after/with it. | **Recommended later optimization after 490 and a separate PO decision**; not implemented here. |
| **Rework** rule alignment/intersection scope | Current phase 1 is bounded represented-date query not literal stored/incoming min/max scalar compare; phase 2 probes all segment records once any represented date overlaps (witness probed date `2026-01-10` outside `overlapping_dates=[2026-01-01]`); TRR-R13/15 rules; task 490 already approved for Theiss date-only warnings | Aligning Theiss to date-only belongs to 490; filtering phase-2 incoming records to the represented-date intersection (and/or explicit MIN/MAX precheck) could remove work outside intersection and reduce probe cost; requires code/tests and semantic proof for future full-key templates (complete declared identity, not chart projection). No implementation authorized; cost not measurable without attributable post-change route; no new dependency/index. | Could change warning classification or miss full-key identity cases if applied generically; must preserve `none`/`date_overlap`/`key_overlap`, `identical` diagnostic, confirmation fences and budgets; 490 owns date-only route. | **Defer/route to 490 + PO reuse proposal**; not a standalone implementation in this audit. |

**Recommendation/verdict:** **record-level `go`** (audit complete; no requirement amendment or cancellation needed). The evidence-based option recommendation is **Keep now; Reuse after task 490's date-only route and a PO-approved safe fence; Rework only through that decision/490**. Current code proves the two phases and fences work and disjoint ranges skip phase 2; it also shows the status quo repeats both phases on confirmation and scans all segment records once a date overlaps. No structural proof substitutes for the historical timing; the PO must decide whether to fund/authorize a reuse proposal after 490 (recorded in residual items).

## 7. Material findings and residual dispositions

Every residual item uses the closure closed-set vocabulary; only `id`, `disposition`, `owner`, `detail` are emitted because the task schema forbids extra residual keys. The task's `source_findings` `TRR-R15` and `TRR-R13` are both present. No task is created, no existing task is edited, and no milestone/objective state is authored.

| Residual id | Disposition | Owner | Detail / evidence |
| --- | --- | --- | --- |
| `TRR-R15` | `pending_decision` | Product Owner | Decision request: dispose of the comparison between the shipped two-phase path and the TRR-R15 rule: phase 1 uses base-graph bounded `SELECT DISTINCT dims ->> 'date'` (incoming min/max + intersection) rather than literal stored/incoming MIN/MAX scalar compare; disjoint ranges do skip phase 2/stream (witness calls only represented_dates_for_graph, level none); phase 2 probes all segment-graph records once any represented date overlaps (witness probed Jan10 outside overlapping Jan1), relying on `date` being in the segment dims for match exactness. What it unblocks: a follow-up implementation/rework proposal (including 490 date-only alignment and intersection-restricted probe) or acceptance of current bounds/shape; no code is implemented in this read-only audit. Evidence report §§1-2, 6, witness logs. |
| `TRR-R13` | `pending_decision` | Product Owner | Decision request: decide whether/when to reuse the confirmed-attempt overlap report after task 490's approved date-only Theiss route, and whether to authorize a follow-up rework/reuse change; current shipped Theiss probes segment aggregate keys rather than a dedicated date-only check, task 490 owns the date-only warning route and no dependency/amendment is authored here. What it unblocks: optional implementation proposal with reuse fence (binding/definition/prepared-input/policy identity) or keep; evidence report §§2-6. |
| `A-451-CONFIRMED-REPEAT` | `pending_decision` | Product Owner | Confirmed attempt repeats both overlap phases because `publish_prepared` calls `detect_append_overlap` before comparing `confirmed_revision`/`confirmed_report_digest` and `confirm_load` opens generation+1 and invalidates prepared outputs; witness sequences show detect before await_confirmation/store on warning, confirmed-unchanged, stale-digest and moved-revision cases. Historical cost ~192.4 s confirmed pass, ~192-194 s warning pass, ~385 s combined, 956.107 s wall. Decision request: authorize reuse (with explicit input/binding/policy fence) or keep; what it unblocks: future implementation proposal; no change here. |
| `A-451-REUSE-FENCE` | `pending_decision` | Product Owner | Stored `overlap_report`, `confirmed_report_digest`, `confirmed_revision`/`warning_revision` and `overlap_report_digest` (level, dates, excluded charts, confirmation flag, incoming/matching; excludes identical/per-graph) exist, and advisory lock/lease hold across publication, but current report/digest has no explicit prepared-input/binding/definition/policy identity fence and confirmed attempt opens a new preparation generation. Decision request: require and specify such a fence (or equivalent proof) before reuse is implemented; what it unblocks: safe reuse proposal after 490; no lock/lease/budget change. |
| `A-451-PHASE1-RANGE` | `verified_no_change` | implementor | Shipped phase 1 is `represented_dates_for_graph` (`aggregated_data_repo.py:270-303`): empty incoming no SQL; otherwise `SELECT DISTINCT dims ->> 'date'` on the base graph bounded by incoming min/max and exact set intersection, including gap elimination; disjoint ranges call only phase 1 and skip phase 2/stream/on_chunk. This is stricter than literal MIN/MAX scalar compare and is verified by witness at 8af2ec6e/c6e8a64b; no code change in audit. |
| `A-451-PHASE2-PROBE` | `verified_no_change` | implementor | Phase 2 (`worker.py:314-342`; `aggregated_data_repo.py:305-426`) selects segment charts `segment_field is not None` (Theiss G05-G10 six), filters prepared chunks to their graph ids, canonicalizes dims, chunks 4000 records, uses one `jsonb_to_recordset` statement per chunk with lateral `LIMIT 1` uniqueness probe on `(dashboard_id, graph_id, (dims)::text)`, awaits `on_chunk` per chunk, and accumulates incoming/matching/identical per graph. Witness 4002 records -> chunks [4000,2], 2 statements, 2 on_chunk calls, sum result (4002,3,1). No shape/capture defect in audit; TRR-R15 rule consequence is separately pending. |
| `A-451-CLASSIFICATIONS` | `verified_no_change` | implementor | Computation phases are distinct from report result classifications: `level=none` when `not overlapping`, `key_overlap` when aggregate `matching>0`, else `date_overlap`; raw `confirmation_required=bool(overlapping)` is narrowed in `publish_prepared` to `level==key_overlap`; `identical` is exact whole-metrics diagnostic, never a level input and excluded from digest. Witness confirmed disjoint none, overlapping bounds with no represented date none/empty dates, shared date no match date_overlap raw true/gate false, matching key key_overlap. No change needed. |
| `A-451-FENCES` | `verified_no_change` | implementor | Confirmation/revision/digest/lock/lease and Cancel/Append paths verified: `confirm_load` accepts only matching digest/generation/warning_revision/AWAITING status/report under lock and CASes generation+1; missing/stale/wrong status/generation/report refuse without mutation; `await_confirmation` stores incoming_dates/warning_revision/overlap_report/confirmation_started_at and clears execution token/lease; `store_overlap_report` persists report without status change; `enter_publication` sets publishing; `complete_publication` stamps result/finished/token clear; `cancel` sets cancelled/finished_at guarded by status != publishing and expires_at, no publication; service load stale digest returns INVALID_TRANSITION with refreshed current_report and rolls back; service cancel commits status only. Advisory lock held across publication and lease renewed per probe chunk; budgets unchanged. Evidence witness `CONFIRMATION_PATH_OK`. |
| `A-451-HISTORICAL-ACCOUNT` | `verified_no_change` | implementor | Historical profile 390 at 081309ed on instrumented image reports confirmed `overlap_ms=192,437.1 ms` [M], warning pass ~192-194 s [D remainder], combined ~385 s, finalize-to-terminal wall 956.107 s (prep 74.066 s + publication window 684.515 s + unaccounted 197.52 s); staging construction/decode inside passes 92,196.2/2,096.1 ms and 105,225.6/2,408.3 ms [M]; store probe/merge 89,549.8/168,269.0 ms belongs to store path not overlap. Current audit measured no timing; unmeasured stages/phase split/pause are named in report §5; no claim adopted from history as current. No code change needed. |
| `A-451-WITNESS-GUARD` | `verified_no_change` | implementor | Two standalone host-only witness scripts under `.ai/tmp/451/` (transient magic stub for Windows libmagic gap; no DB/Docker/app) reproduced query shapes, fast exits, segment chunk/probe counts, digest behavior, confirmation/publish/cancel sequences and SQL prefixes; exact scripts/outputs embedded in appendices. Existing DB-backed tests were read only, not executed. No production/test change introduced by this audit. |

## 8. Environment, commands and evidence

- Host: `.venv\Scripts\python.exe` Python 3.13.14; `.ai/tmp/451/` scratch; source code at `8af2ec6e6dad703ba1877ef75771af7f8e0f07fc` is code-identical to `c6e8a64b87b318da44f37f9047d150625e93123a`.
- Commands actually run (both exit 0, no Docker/PostgreSQL/app/network/timing):
  ```powershell
  .venv\Scripts\python.exe .ai\tmp\451\witness_overlap_phases.py
  .venv\Scripts\python.exe .ai\tmp\451\witness_confirmation_path.py
  ```
- Output hashes: `witness_overlap_phases.py` SHA-256 `8ece39610b2c5a5c87b1b5f8fbf847ef63eba96b231876d43265a40f555e417c`; log `overlap-phases.log` SHA-256 `b74ea243235c86f7bfc13a4278dd666df2887ec2ca248ff25abe13c4157be8af`; `witness_confirmation_path.py` SHA-256 `898548e7e5eb26c0ae864cdb8b2d6105c2b59d897b507c3a7d6ca917730cbc8b`; log `confirmation-path.log` SHA-256 `ff38d02d51c8a1b8239f92692790f69f9c3278a44a1aa620e013a9509e0d9fac`.
- Transient `magic` module stub was injected in memory before importing `mkobi.workers.ingestion_batch_worker`/`mkobi.services.ingestion_batch_service` on this Windows host; no file was edited for libmagic.

## Appendix A - witness scripts and exact outputs

### A.1 Overlap phases witness (`witness_overlap_phases.py`)

SHA-256 `8ece39610b2c5a5c87b1b5f8fbf847ef63eba96b231876d43265a40f555e417c`. Exact log `overlap-phases.log` SHA-256 `b74ea243235c86f7bfc13a4278dd666df2887ec2ca248ff25abe13c4157be8af`.

```python
"""Read-only bounded witness for APPEND overlap phases (task 451).

Imports the worker with a transient magic stub for the Windows libmagic gap,
compiles the real repository query builders, and drives detect_append_overlap
against a spy repository and tracking prepared-chunk iterator. No Docker,
PostgreSQL, application or timing campaign runs.
"""

from __future__ import annotations

import asyncio
import sys
import types
from datetime import date
from types import SimpleNamespace
from unittest.mock import patch
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

# Host-only Windows workaround: file_processing imports magic; no file is edited.
sys.modules.setdefault("magic", types.ModuleType("magic"))

from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import CompileError

from mkobi.dashboard_packages.registry import load_dashboard_package
from mkobi.db.repositories import aggregated_data_repo as repo_module
from mkobi.db.repositories.aggregated_data_repo import (
    OVERLAP_ROWS_PER_STATEMENT,
    AggregatedDataRepository,
    GraphKeyOverlap,
    _overlap_chunks,
    _overlap_counts_statement,
    _overlap_recordset,
)
from mkobi.data.storage.manager import _canonicalize_dims
from mkobi.models.ingestion_batch import (
    AggregateOverlapRows,
    GraphOverlap,
    OverlapReport,
    build_overlap_report,
    overlap_report_digest,
)
import mkobi.workers.ingestion_batch_worker as worker

DASH = UUID("44444444-4444-4444-4444-444444444444")


def compile_sql(statement) -> str:
    try:
        compiled = statement.compile(
            dialect=postgresql.dialect(),
            compile_kwargs={"literal_binds": True},
        )
        return " ".join(str(compiled).split())
    except CompileError:
        compiled = statement.compile(dialect=postgresql.dialect())
        return " ".join(str(compiled).split())


class FakeResult:
    def __init__(self, rows=()):
        self._rows = list(rows)

    def all(self):
        return list(self._rows)

    def one(self):
        return self._rows[0]

    def __iter__(self):
        return iter(self._rows)


class FakeDB:
    def __init__(self, *, execute_results=(), scalars_results=()):
        self.statements: list[tuple[str, str]] = []
        self._execute_results = list(execute_results)
        self._scalars_results = list(scalars_results)

    async def execute(self, statement, *args, **kwargs):
        self.statements.append(("execute", compile_sql(statement)))
        return self._execute_results.pop(0) if self._execute_results else FakeResult()

    async def scalars(self, statement, *args, **kwargs):
        self.statements.append(("scalars", compile_sql(statement)))
        return self._scalars_results.pop(0) if self._scalars_results else []


class SpyRepository:
    def __init__(self, *, represented=None, overlap_rows=()):
        self.represented = set(represented or ())
        self.overlap_rows = list(overlap_rows)
        self.calls: list[tuple[object, ...]] = []
        self.segment_records: list[object] = []
        self.segment_shape: str | None = None
        self.on_chunk_calls = 0

    async def represented_dates_for_graph(
        self, dashboard_id, graph_id, db, incoming_dates
    ):
        self.calls.append((
            "represented_dates_for_graph",
            str(graph_id),
            tuple(item.isoformat() for item in incoming_dates),
        ))
        return set(self.represented)

    async def segment_key_overlap(
        self, dashboard_id, records, db, *, shape="chunked", on_chunk=None
    ):
        self.calls.append(("segment_key_overlap", shape))
        self.segment_shape = shape
        count = 0
        for record in records:
            self.segment_records.append(record)
            count += 1
            if count % 2 == 0:
                self.on_chunk_calls += 1
                if on_chunk is not None:
                    await on_chunk()
        if count % 2:
            self.on_chunk_calls += 1
            if on_chunk is not None:
                await on_chunk()
        return list(self.overlap_rows)


class TrackingIterator:
    def __init__(self, chunks, state):
        self._chunks = list(chunks)
        self._index = 0
        self._state = state
        self.closed = False

    def __iter__(self):
        return self

    def __next__(self):
        self._state["next"] += 1
        if self._index >= len(self._chunks):
            raise StopIteration
        item = self._chunks[self._index]
        self._index += 1
        self._state["yielded"] += 1
        return item

    def close(self):
        self.closed = True
        self._state["closed"] += 1


def prepared_batch(definition, graph_ids, incoming_dates, rows_per_graph=10):
    graphs = tuple(
        SimpleNamespace(
            graph_id=graph_ids[key],
            parts=(SimpleNamespace(rows=rows_per_graph),),
        )
        for key in dict.fromkeys(chart.stored_graph_key for chart in definition.charts)
    )
    eligible = rows_per_graph * len(graphs)
    return SimpleNamespace(
        batch_id=uuid4(),
        generation=1,
        token=uuid4(),
        incoming_dates=tuple(incoming_dates),
        graphs=graphs,
        counts=SimpleNamespace(eligible_rows=eligible),
    )


def chunk(graph_id, records):
    return SimpleNamespace(graph_id=graph_id, records=tuple(records))


def record(dims, metrics=None):
    return SimpleNamespace(dims=dims, metrics=metrics or {"RtgPerSum": 1.0, "x": {"k": 2}})


async def detect_case(definition, graph_ids, *, incoming, represented, chunks, matches, chunk_rows=4000):
    spy = SpyRepository(represented=represented, overlap_rows=matches)
    iter_state = {"called": 0, "next": 0, "yielded": 0, "closed": 0}
    instances: list[TrackingIterator] = []

    def fake_iter(prepared, staging, size):
        iter_state["called"] += 1
        iterator = TrackingIterator(chunks, iter_state)
        instances.append(iterator)
        return iterator

    on_chunk_calls = 0

    async def on_chunk():
        nonlocal on_chunk_calls
        on_chunk_calls += 1

    binding = SimpleNamespace(
        snapshot=definition,
        runtime_ids=SimpleNamespace(graphs=graph_ids),
    )
    prepared = prepared_batch(definition, graph_ids, incoming)
    target = SimpleNamespace(id=DASH)
    with (
        patch.object(worker, "AggregatedDataRepository", lambda: spy),
        patch.object(worker, "iter_prepared_graph_chunks", fake_iter),
    ):
        overlap = await worker.detect_append_overlap(
            target,
            binding,
            prepared,
            SimpleNamespace(),
            db=object(),
            chunk_rows=chunk_rows,
            on_chunk=on_chunk,
        )
    return overlap, spy, iter_state, instances, on_chunk_calls


async def main() -> None:
    definition = load_dashboard_package("theiss")
    graph_ids = {
        key: uuid5(NAMESPACE_URL, f"451:{key}")
        for key in dict.fromkeys(chart.stored_graph_key for chart in definition.charts)
    }
    base_chart = next(
        chart
        for chart in definition.charts
        if chart.dimensions == definition.processing.base_grain
    )
    base_graph_id = graph_ids[base_chart.stored_graph_key]
    segment_charts = [chart for chart in definition.charts if chart.segment_field is not None]
    segment_graph_ids = {graph_ids[chart.stored_graph_key] for chart in segment_charts}
    excluded = sorted(chart.id for chart in definition.charts if chart.segment_field is None)
    print(
        "Theiss mapping:",
        "base=",
        base_chart.code,
        base_chart.stored_graph_key,
        "segment_charts=",
        [chart.code for chart in segment_charts],
        "segment_graph_count=",
        len(segment_graph_ids),
        "excluded=",
        excluded,
    )

    # --- 1. First phase actual repository query shape and exact intersection.
    repo = AggregatedDataRepository()
    db = FakeDB(scalars_results=[])
    empty = await repo.represented_dates_for_graph(
        DASH,
        base_graph_id,
        db,
        (),
    )
    assert empty == set() and db.statements == []
    print("PHASE1 empty incoming: calls=0 scalar_statements=0 result=set()")

    incoming = (date(2026, 1, 1), date(2026, 1, 10))
    db = FakeDB(
        scalars_results=[
            ["2026-01-05"],
            ["2026-01-01", "2026-01-05", "2026-01-10"],
        ]
    )
    gap_result = await repo.represented_dates_for_graph(DASH, base_graph_id, db, incoming)
    assert gap_result == set(), gap_result
    sql = db.statements[0][1]
    for fragment in (
        "SELECT DISTINCT",
        "dims ->> 'date'",
        "aggregated_data.dashboard_id",
        "aggregated_data.graph_id",
        "dims ->> 'date' >= '2026-01-01'",
        "dims ->> 'date' <= '2026-01-10'",
    ):
        assert fragment in sql, (fragment, sql)
    print(
        "PHASE1 range query (one scalar statement):",
        "SELECT DISTINCT dims ->> 'date' bounded by incoming min/max",
        "SQL=",
        sql,
    )
    exact_result = await repo.represented_dates_for_graph(DASH, base_graph_id, db, incoming)
    assert exact_result == {date(2026, 1, 1), date(2026, 1, 10)}, exact_result
    print(
        "PHASE1 internal-gap intersection: stored rows within [min,max]=[Jan5] -> set();",
        "rows [Jan1,Jan5,Jan10] intersect wanted ->",
        sorted(item.isoformat() for item in exact_result),
    )

    # --- 2. Second phase repository probe shape, bounded chunks and on_chunk.
    many = [
        (UUID(int=index + 1), {"date": "2026-01-01", "brand": "A"}, {"RtgPerSum": 1.0})
        for index in range(OVERLAP_ROWS_PER_STATEMENT + 2)
    ]
    chunked = list(_overlap_chunks(many))
    assert [len(item) for item in chunked] == [4000, 2], [len(item) for item in chunked]
    print(
        "PHASE2 _overlap_chunks(4002 records): chunk_sizes=",
        [len(item) for item in chunked],
        "OVERLAP_ROWS_PER_STATEMENT=",
        OVERLAP_ROWS_PER_STATEMENT,
    )
    counts_sql = compile_sql(_overlap_counts_statement(_overlap_recordset(), DASH))
    for fragment in (
        "jsonb_to_recordset",
        "CAST(aggregated_data.dims AS TEXT)",
        "LATERAL",
        "LIMIT",
        "count(*)",
        "count(*) FILTER",
        "aggregated_data.metrics",
        "incoming_rows",
        "matching_rows",
        "identical_rows",
    ):
        assert fragment in counts_sql, (fragment, counts_sql)
    print("PHASE2 counts statement shape: jsonb_to_recordset + lateral LIMIT 1 uniqueness + FILTER counts")
    print("PHASE2 counts SQL:", counts_sql)

    graph_one = UUID(int=99)
    overlap_db = FakeDB(
        execute_results=[
            FakeResult([SimpleNamespace(graph_id=graph_one, incoming_rows=4000, matching_rows=2, identical_rows=1)]),
            FakeResult([SimpleNamespace(graph_id=graph_one, incoming_rows=2, matching_rows=1, identical_rows=0)]),
        ]
    )
    overlap_chunk_calls = 0

    async def overlap_on_chunk():
        nonlocal overlap_chunk_calls
        overlap_chunk_calls += 1

    overlap_result = await repo.segment_key_overlap(
        DASH,
        many,
        overlap_db,
        on_chunk=overlap_on_chunk,
    )
    assert overlap_result == [GraphKeyOverlap(graph_one, 4002, 3, 1)], overlap_result
    assert overlap_chunk_calls == 2
    assert len(overlap_db.statements) == 2
    print(
        "PHASE2 segment_key_overlap chunked: statements=2 on_chunk_calls=2",
        "result=(incoming=4002, matching=3, identical=1)",
    )
    print(
        "PHASE2 chunked SQL shape: one statement per chunk; each statement =",
        counts_sql[:120],
        "...",
    )

    # --- 3. detect_append_overlap phase call sequence and fast exits.
    disjoint_incoming = (date(2026, 3, 1), date(2026, 3, 2))
    overlap, spy, state, instances, callbacks = await detect_case(
        definition,
        graph_ids,
        incoming=disjoint_incoming,
        represented=set(),
        chunks=[],
        matches=[],
    )
    assert spy.calls == [(
        "represented_dates_for_graph",
        str(base_graph_id),
        ("2026-03-01", "2026-03-02"),
    )], spy.calls
    assert state["called"] == 0 and instances == []
    assert callbacks == 0 and spy.segment_records == []
    assert overlap.overlapping_dates == ()
    assert overlap.report["level"] == "none"
    assert overlap.report["confirmation_required"] is False
    assert overlap.report["overlapping_dates"] == []
    assert overlap.report["aggregate_rows"]["incoming"] == 60
    assert overlap.report["aggregate_rows"]["matching"] == 0
    assert overlap.report["aggregate_rows"]["identical"] == 0
    assert overlap.report["excluded_chart_ids"] == excluded
    print(
        "DETECT disjoint ranges: calls=",
        [call[0] for call in spy.calls],
        "prepared_iterator_called=",
        state["called"],
        "level=none raw_confirmation_required=False",
        "totals_incoming=60 matching=0 identical=0",
    )

    gap_incoming = (date(2026, 1, 1), date(2026, 1, 10))
    overlap, spy, state, instances, callbacks = await detect_case(
        definition,
        graph_ids,
        incoming=gap_incoming,
        represented=set(),
        chunks=[],
        matches=[],
    )
    assert [call[0] for call in spy.calls] == ["represented_dates_for_graph"]
    assert state["called"] == 0 and callbacks == 0
    assert overlap.report["level"] == "none"
    assert overlap.report["overlapping_dates"] == []
    print(
        "DETECT intersecting bounds with no represented date in common:",
        "range query called once; segment phase skipped; level=none; overlapping_dates=[]",
    )

    g05_graph_id = graph_ids[next(chart for chart in definition.charts if chart.code == "G05").stored_graph_key]
    g06_graph_id = graph_ids[next(chart for chart in definition.charts if chart.code == "G06").stored_graph_key]
    matching_chunks = [
        chunk(base_graph_id, [
            record({"date": "2026-01-01", "brand": "A"}),
        ]),
        chunk(g05_graph_id, [
            record(
                {"date": "2026-01-01", "brand": "A", "duration_seconds": 10.0},
                {"RtgPerSum": 1.0, "coverage": {"k": 1}},
            ),
            record(
                {"date": "2026-01-10", "brand": "B", "duration_seconds": 20.5},
                {"RtgPerSum": 2.0, "coverage": {"k": 2}},
            ),
        ]),
        chunk(g06_graph_id, [
            record(
                {"date": "2026-01-01", "brand": "A", "ad_type": "spot"},
                {"RtgPerSum": 3.0, "coverage": {"k": 3}},
            ),
        ]),
    ]
    matches = [
        GraphKeyOverlap(g05_graph_id, incoming_rows=2, matching_rows=1, identical_rows=0),
        GraphKeyOverlap(g06_graph_id, incoming_rows=1, matching_rows=0, identical_rows=0),
    ]
    overlap, spy, state, instances, callbacks = await detect_case(
        definition,
        graph_ids,
        incoming=gap_incoming,
        represented={date(2026, 1, 1)},
        chunks=matching_chunks,
        matches=matches,
    )
    assert [call[0] for call in spy.calls] == [
        "represented_dates_for_graph",
        "segment_key_overlap",
    ], spy.calls
    assert callbacks == 2 and spy.on_chunk_calls == 2
    assert state["called"] == 1 and state["yielded"] == 3 and state["closed"] == 1
    assert instances[0].closed is True
    assert len(spy.segment_records) == 3, spy.segment_records
    assert {item[0] for item in spy.segment_records} == {g05_graph_id, g06_graph_id}
    probed_dates = sorted({item[1]["date"] for item in spy.segment_records})
    assert probed_dates == ["2026-01-01", "2026-01-10"], probed_dates
    assert "2026-01-10" not in {
        item.isoformat() for item in overlap.overlapping_dates
    }
    assert spy.segment_records[0][1] == _canonicalize_dims(
        {"date": "2026-01-01", "brand": "A", "duration_seconds": 10.0}
    )
    assert spy.segment_records[1][1] == _canonicalize_dims(
        {"date": "2026-01-10", "brand": "B", "duration_seconds": 20.5}
    )
    assert overlap.overlapping_dates == (date(2026, 1, 1),)
    assert overlap.report["level"] == "key_overlap"
    assert overlap.report["confirmation_required"] is True
    assert overlap.report["aggregate_rows"]["incoming"] == 43
    assert overlap.report["aggregate_rows"]["matching"] == 1
    assert overlap.report["aggregate_rows"]["new"] == 42
    print(
        "DETECT shared represented date + matching segment key: calls=",
        [call[0] for call in spy.calls],
        "prepared_chunks_yielded=",
        state["yielded"],
        "closed=",
        state["closed"],
        "segment_records=",
        len(spy.segment_records),
        "canonical_dims_first=",
        spy.segment_records[0][1],
        "probed_record_dates=",
        probed_dates,
        "overlapping_dates=",
        [item.isoformat() for item in overlap.overlapping_dates],
        "on_chunk_calls=",
        callbacks,
        "level=key_overlap raw_confirmation_required=True",
        "totals=",
        {key: overlap.report["aggregate_rows"][key] for key in ("incoming", "matching", "new", "identical")},
    )

    date_overlap_matches = [
        GraphKeyOverlap(g05_graph_id, incoming_rows=2, matching_rows=0, identical_rows=0),
        GraphKeyOverlap(g06_graph_id, incoming_rows=1, matching_rows=0, identical_rows=0),
    ]
    date_overlap, spy, state, instances, callbacks = await detect_case(
        definition,
        graph_ids,
        incoming=gap_incoming,
        represented={date(2026, 1, 1)},
        chunks=matching_chunks,
        matches=date_overlap_matches,
    )
    assert date_overlap.report["level"] == "date_overlap"
    assert date_overlap.report["confirmation_required"] is True
    assert date_overlap.report["aggregate_rows"]["matching"] == 0
    print(
        "DETECT shared date with no segment key match: level=date_overlap",
        "raw_confirmation_required=True matching=0 (publish_prepared narrows gate to key_overlap)",
    )

    # --- 4. Report digest contract: decision content only; identical/per-graph excluded.
    key_report = {
        "level": "key_overlap",
        "confirmation_required": True,
        "incoming_dates": [item.isoformat() for item in gap_incoming],
        "overlapping_dates": ["2026-01-01"],
        "aggregate_rows": {
            "incoming": 43,
            "matching": 1,
            "new": 42,
            "identical": 7,
            "per_graph": [
                {
                    "graph_id": str(g05_graph_id),
                    "chart_id": "channel-mix",
                    "dimensions": ["date", "audience", "category", "advertiser", "brand", "channel"],
                    "incoming": 2,
                    "matching": 1,
                    "new": 1,
                    "identical": 7,
                }
            ],
        },
        "excluded_chart_ids": excluded,
    }
    digest_one = overlap_report_digest(key_report)
    identical_changed = {
        **key_report,
        "aggregate_rows": {
            **key_report["aggregate_rows"],
            "identical": 999,
            "per_graph": [
                {**key_report["aggregate_rows"]["per_graph"][0], "identical": 999}
            ],
        },
    }
    assert overlap_report_digest(identical_changed) == digest_one
    matching_changed = {
        **key_report,
        "aggregate_rows": {**key_report["aggregate_rows"], "matching": 2},
    }
    level_changed = {**key_report, "level": "date_overlap"}
    dates_changed = {**key_report, "overlapping_dates": ["2026-01-10"]}
    assert overlap_report_digest(matching_changed) != digest_one
    assert overlap_report_digest(level_changed) != digest_one
    assert overlap_report_digest(dates_changed) != digest_one
    built = build_overlap_report(key_report)
    assert isinstance(built, OverlapReport)
    assert built.digest == digest_one
    assert built.level.value == "key_overlap"
    assert built.confirmation_required is True
    assert built.aggregate_rows.identical == 7
    print(
        "DIGEST: identical/per_graph change keeps digest; matching/level/dates change digest;",
        "build_overlap_report attaches",
        digest_one[:16] + "...",
        "level=key_overlap",
    )
    print("OVERLAP_PHASES_OK")


if __name__ == "__main__":
    asyncio.run(main())
```

```text
Theiss mapping: base= G01 annual-brand-volume segment_charts= ['G05', 'G06', 'G07', 'G08', 'G09', 'G10'] segment_graph_count= 6 excluded= ['annual-brand-share', 'annual-brand-volume', 'brand-year-comparison', 'weekly-brand-comparison', 'weekly-weight-scatter']
PHASE1 empty incoming: calls=0 scalar_statements=0 result=set()
PHASE1 range query (one scalar statement): SELECT DISTINCT dims ->> 'date' bounded by incoming min/max SQL= SELECT DISTINCT dims ->> 'date' FROM aggregated_data WHERE aggregated_data.dashboard_id = '44444444-4444-4444-4444-444444444444' AND aggregated_data.graph_id = 'ab57baa7-2e9e-5085-83f8-a37707c61c58' AND dims ->> 'date' >= '2026-01-01' AND dims ->> 'date' <= '2026-01-10'
PHASE1 internal-gap intersection: stored rows within [min,max]=[Jan5] -> set(); rows [Jan1,Jan5,Jan10] intersect wanted -> ['2026-01-01', '2026-01-10']
PHASE2 _overlap_chunks(4002 records): chunk_sizes= [4000, 2] OVERLAP_ROWS_PER_STATEMENT= 4000
PHASE2 counts statement shape: jsonb_to_recordset + lateral LIMIT 1 uniqueness + FILTER counts
PHASE2 counts SQL: SELECT anon_1.graph_id, count(*) AS incoming_rows, count(match.id) AS matching_rows, count(*) FILTER (WHERE match.identical) AS identical_rows FROM jsonb_to_recordset(NULL) AS anon_1(graph_id UUID, dims JSONB, metrics JSONB) LEFT OUTER JOIN LATERAL (SELECT aggregated_data.id AS id, aggregated_data.metrics = anon_1.metrics AS identical FROM aggregated_data WHERE aggregated_data.dashboard_id = '44444444-4444-4444-4444-444444444444' AND aggregated_data.graph_id = anon_1.graph_id AND CAST(aggregated_data.dims AS TEXT) = CAST(anon_1.dims AS TEXT) LIMIT 1) AS match ON true GROUP BY anon_1.graph_id
PHASE2 segment_key_overlap chunked: statements=2 on_chunk_calls=2 result=(incoming=4002, matching=3, identical=1)
PHASE2 chunked SQL shape: one statement per chunk; each statement = SELECT anon_1.graph_id, count(*) AS incoming_rows, count(match.id) AS matching_rows, count(*) FILTER (WHERE match.identi ...
DETECT disjoint ranges: calls= ['represented_dates_for_graph'] prepared_iterator_called= 0 level=none raw_confirmation_required=False totals_incoming=60 matching=0 identical=0
DETECT intersecting bounds with no represented date in common: range query called once; segment phase skipped; level=none; overlapping_dates=[]
DETECT shared represented date + matching segment key: calls= ['represented_dates_for_graph', 'segment_key_overlap'] prepared_chunks_yielded= 3 closed= 1 segment_records= 3 canonical_dims_first= {'brand': 'A', 'date': '2026-01-01', 'duration_seconds': '10'} probed_record_dates= ['2026-01-01', '2026-01-10'] overlapping_dates= ['2026-01-01'] on_chunk_calls= 2 level=key_overlap raw_confirmation_required=True totals= {'incoming': 43, 'matching': 1, 'new': 42, 'identical': 0}
DETECT shared date with no segment key match: level=date_overlap raw_confirmation_required=True matching=0 (publish_prepared narrows gate to key_overlap)
DIGEST: identical/per_graph change keeps digest; matching/level/dates change digest; build_overlap_report attaches a8c436aad824949c... level=key_overlap
OVERLAP_PHASES_OK
```

### A.2 Confirmation path witness (`witness_confirmation_path.py`)

SHA-256 `898548e7e5eb26c0ae864cdb8b2d6105c2b59d897b507c3a7d6ca917730cbc8b`. Exact log `confirmation-path.log` SHA-256 `ff38d02d51c8a1b8239f92692790f69f9c3278a44a1aa620e013a9509e0d9fac`.

```python
"""Read-only bounded witness for APPEND confirmation, revision/digest fences and publication order (task 451).

Drives the real publish_prepared with patched process-local collaborators, the
real IngestionBatchRepository confirmation/terminal builders with a fake SQL
session, and the real IngestionBatchService load/cancel orchestration with a
fake service shell. No Docker, PostgreSQL, application or timing campaign runs.
"""

from __future__ import annotations

import asyncio
import sys
import types
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID, uuid4

sys.modules.setdefault("magic", types.ModuleType("magic"))

from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import CompileError

import mkobi.db.repositories.ingestion_batch_repo as repo_mod
from mkobi.db.repositories.ingestion_batch_repo import IngestionBatchRepository
from mkobi.models.enums import ErrorCode, IngestionBatchStatus as State
from mkobi.models.ingestion_batch import (
    BatchCounts,
    BatchLoadRequest,
    build_overlap_report,
    overlap_report_digest,
)
import mkobi.services.ingestion_batch_service as svc_mod
import mkobi.workers.ingestion_batch_worker as worker
from mkobi.utils.exceptions import AppException

DASH = UUID("55555555-5555-5555-5555-555555555555")
UPLOADER = UUID("66666666-6666-6666-6666-666666666666")
BATCH = UUID("77777777-7777-7777-7777-777777777777")
TOKEN = UUID("88888888-8888-8888-8888-888888888888")


def compile_sql(statement) -> str:
    try:
        compiled = statement.compile(
            dialect=postgresql.dialect(),
            compile_kwargs={"literal_binds": True},
        )
        return " ".join(str(compiled).split())
    except CompileError:
        compiled = statement.compile(dialect=postgresql.dialect())
        return " ".join(str(compiled).split())


class FakeResult:
    def __init__(self, rows=()):
        self._rows = list(rows)

    def all(self):
        return list(self._rows)

    def one_or_none(self):
        return self._rows[0] if self._rows else None

    def one(self):
        return self._rows[0]

    def __iter__(self):
        return iter(self._rows)


class RepoDB:
    def __init__(self, *, execute_results=(), scalar_results=()):
        self.statements: list[tuple[str, str]] = []
        self._execute_results = list(execute_results)
        self._scalar_results = list(scalar_results)

    async def execute(self, statement, *args, **kwargs):
        self.statements.append(("execute", compile_sql(statement)))
        return self._execute_results.pop(0) if self._execute_results else FakeResult()

    async def scalar(self, statement, *args, **kwargs):
        self.statements.append(("scalar", compile_sql(statement)))
        return self._scalar_results.pop(0) if self._scalar_results else None


def raw_report(level="key_overlap"):
    matching = 1 if level == "key_overlap" else 0
    return {
        "level": level,
        "confirmation_required": True,
        "incoming_dates": ["2026-01-01", "2026-01-10"],
        "overlapping_dates": ["2026-01-01"],
        "aggregate_rows": {
            "incoming": 3,
            "matching": matching,
            "new": 3 - matching,
            "identical": 0,
            "per_graph": [],
        },
        "excluded_chart_ids": ["annual-brand-volume"],
    }


def set_clause(sql: str) -> str:
    return sql.lower().split(" where ", 1)[0]


async def repo_query_witness() -> None:
    repo = IngestionBatchRepository()
    report = raw_report("key_overlap")
    digest = overlap_report_digest(report)
    current = (report, State.AWAITING_CONFIRMATION, 2, 1)
    batch_row = SimpleNamespace(id=BATCH, generation=3, attempts=1, status=State.QUEUED)
    claim = SimpleNamespace(batch_id=BATCH, generation=2, token=TOKEN)

    # confirm_load accept: select + fenced batch update + member output invalidation.
    db = RepoDB(
        execute_results=[FakeResult([current]), FakeResult([])],
        scalar_results=[batch_row],
    )
    assert await repo.confirm_load(BATCH, 2, 1, digest, db) is True
    assert len(db.statements) == 3, db.statements
    select_sql = db.statements[0][1]
    update_sql = db.statements[1][1]
    member_sql = db.statements[2][1]
    for fragment in ("overlap_report", "status", "generation", "warning_revision"):
        assert fragment in select_sql, (fragment, select_sql)
    for fragment in (
        "confirmed_revision",
        "confirmed_report_digest",
        "generation",
        "job_id",
        "queued_at",
        "preparation_started_at",
        "preparation_completed_at",
        "finalizing_started_at",
        "execution_token",
        "lease_deadline",
    ):
        assert fragment in set_clause(update_sql), (fragment, update_sql)
    for fragment in (
        "ingestion_batches.id",
        "ingestion_batches.status",
        "ingestion_batches.generation",
        "ingestion_batches.warning_revision",
        "ingestion_batches.expires_at > clock_timestamp()",
        "ingestion_batches.dashboard_id is not null",
        "ingestion_batches.uploader_id is not null",
    ):
        assert fragment in update_sql.lower(), (fragment, update_sql)
    for fragment in (
        "retired_references",
        "prepared_references",
        "preparation_generation",
        "ingestion_batch_members",
    ):
        assert fragment in member_sql.lower(), (fragment, member_sql)
    print(
        "CONFIRM accept: statements=3 (select report, fenced batch UPDATE returning, member "
        "invalidation UPDATE); confirmed_revision/confirmed_report_digest/generation+1/job_id "
        "set under claim+ready+live predicates"
    )

    # Missing and stale digest refusals (no mutation).
    db = RepoDB()
    assert await repo.confirm_load(BATCH, 2, 1, None, db) is False
    assert db.statements == []
    db = RepoDB(execute_results=[FakeResult([current])])
    assert await repo.confirm_load(BATCH, 2, 1, "0" * 64, db) is False
    assert len(db.statements) == 1, db.statements
    print(
        "CONFIRM refusals: missing digest -> 0 statements/False; stale digest with valid "
        "state tuple -> select only/False (no mutation)"
    )
    for label, current_row, req_gen, req_rev, req_digest in (
        ("generation", current, 1, 1, digest),
        ("warning_revision", current, 2, 0, digest),
        ("status", (report, State.PREPARING, 2, 1), 2, 1, digest),
        ("report_missing", (None, State.AWAITING_CONFIRMATION, 2, 1), 2, 1, digest),
    ):
        db = RepoDB(execute_results=[FakeResult([current_row])])
        assert (
            await repo.confirm_load(BATCH, req_gen, req_rev, req_digest, db)
            is False
        ), label
        assert len(db.statements) == 1, (label, db.statements)
    print(
        "CONFIRM refusals: generation mismatch, warning_revision mismatch, non-awaiting "
        "status and absent report each return False with select only"
    )

    # await_confirmation: status AWAITING_CONFIRMATION, incoming dates, revision, report and
    # lease/token clearing; store_overlap_report only persists report; enter_publication CAS.
    db = RepoDB(scalar_results=[batch_row])
    assert await repo.await_confirmation(
        claim,
        (date(2026, 1, 1),),
        7,
        db,
        overlap_report=report,
    ) is True
    sql = db.statements[0][1]
    await_set = set_clause(sql)
    for fragment in (
        "status",
        "incoming_dates",
        "warning_revision",
        "overlap_report",
        "confirmation_started_at",
        "execution_token",
        "lease_deadline",
    ):
        assert fragment in await_set, (fragment, await_set)
    for fragment in (
        "ingestion_batches.id",
        "ingestion_batches.generation",
        "ingestion_batches.execution_token",
        "ingestion_batches.lease_deadline > clock_timestamp()",
        "ingestion_batches.status in",
    ):
        assert fragment in sql.lower(), (fragment, sql)
    print(
        "AWAIT_CONFIRMATION update: status=awaiting_confirmation, incoming_dates, "
        "warning_revision, overlap_report, confirmation_started_at; clears execution_token/"
        "lease_deadline under execution claim + live lease + prepared-member guard"
    )

    db = RepoDB(scalar_results=[batch_row])
    assert await repo.store_overlap_report(claim, report, db) is True
    sql = db.statements[0][1]
    assert "overlap_report" in set_clause(sql)
    assert "status" not in set_clause(sql), set_clause(sql)
    print(
        "STORE_OVERLAP_REPORT update: overlap_report only in SET; no status change; "
        "same claim/ready predicate"
    )

    db = RepoDB(scalar_results=[batch_row])
    assert await repo.enter_publication(claim, db) is True
    sql = db.statements[0][1]
    assert "status" in set_clause(sql)
    for fragment in (
        "ingestion_batches.status =",
        "ingestion_batches.execution_token",
        "ingestion_batches.generation",
    ):
        assert fragment in sql.lower(), (fragment, sql)
    print(
        "ENTER_PUBLICATION update: SET status=publishing under the same execution claim; "
        "no publication write or revision bump happens here"
    )

    # Cancel upload path: fenced AWAITING_CONFIRMATION -> CANCELLED; no publication write.
    observation = SimpleNamespace(
        batch_id=BATCH,
        generation=2,
        status=State.AWAITING_CONFIRMATION,
        token=None,
        lease_deadline=None,
    )
    cancel_batch = SimpleNamespace(
        id=BATCH,
        generation=2,
        attempts=1,
        status=State.CANCELLED,
        preparation_started_at=None,
        queued_at=None,
        created_at=datetime.now(),
        finished_at=datetime.now(),
    )
    db = RepoDB(scalar_results=[cancel_batch])
    assert await repo.cancel(observation, db) is True
    sql = db.statements[0][1]
    cancel_set = set_clause(sql)
    for fragment in ("status", "finished_at"):
        assert fragment in cancel_set, (fragment, cancel_set)
    for fragment in (
        "ingestion_batches.id",
        "ingestion_batches.generation",
        "ingestion_batches.status !=",
        "ingestion_batches.expires_at > clock_timestamp()",
    ):
        assert fragment in sql.lower(), (fragment, sql)
    print(
        "CANCEL repo update: status=cancelled and finished_at only, guarded by observed "
        "generation/status/token/lease and status != publishing; no aggregate publication"
    )


async def publish_sequence_witness() -> None:
    graph_id = uuid4()
    events: list[object] = []

    def make_state(prevision: int):
        return SimpleNamespace(published_revision=prevision, reset_epoch=0)

    async def run_case(*, confirmed_revision, confirmed_digest, level="key_overlap", prevision=1):
        events.clear()
        report = raw_report(level)
        digest = overlap_report_digest({**report, "confirmation_required": level == "key_overlap"})
        batch = SimpleNamespace(
            id=BATCH,
            generation=2,
            attempts=1,
            confirmed_revision=confirmed_revision,
            confirmed_report_digest=confirmed_digest,
            context={},
        )
        db_calls = []

        class PublishDB:
            def __init__(self):
                self._scalars = [datetime.now() + timedelta(hours=1), datetime.now()]

            async def scalar(self, statement):
                db_calls.append(("db.scalar", compile_sql(statement)[:60]))
                return self._scalars.pop(0) if self._scalars else None

            async def commit(self):
                db_calls.append(("db.commit",))

            async def rollback(self):
                db_calls.append(("db.rollback",))

        db = PublishDB()

        class SessionCM:
            async def __aenter__(self):
                return db

            async def __aexit__(self, *exc):
                return False

        class FakeRepo:
            async def get(self, batch_id, session):
                events.append("repo.get")
                return batch

            async def await_confirmation(self, claim, overlapping_dates, current_revision, session, *, overlap_report):
                events.append((
                    "repo.await_confirmation",
                    current_revision,
                    overlap_report["level"],
                    overlap_report["confirmation_required"],
                    tuple(item.isoformat() for item in overlapping_dates),
                ))
                return True

            async def store_overlap_report(self, claim, report_arg, session):
                events.append((
                    "repo.store_overlap_report",
                    report_arg["level"],
                    report_arg["confirmation_required"],
                ))
                return True

            async def enter_publication(self, claim, session):
                events.append("repo.enter_publication")
                return True

            async def complete_publication(self, claim, result, session):
                events.append((
                    "repo.complete_publication",
                    result.published_revision,
                    tuple(item.isoformat() for item in result.incoming_dates),
                ))
                return True

        fake_repo = FakeRepo()
        target = SimpleNamespace(id=DASH, config={})
        state = make_state(prevision)

        class FakeService:
            def __init__(self, *args, **kwargs):
                pass

            async def managed_target(self, dashboard_id, session, *, lock=False, frozen=None):
                events.append(("managed_target", lock, frozen is not None))
                return target

        async def fake_stop(heartbeat, stopped, config):
            events.append("stop_heartbeat")

        async def fake_renew(claim, session, config):
            events.append("renew_publication")

        async def fake_detect(target, binding, prepared, staging, session, *, chunk_rows, on_chunk=None):
            events.append(("detect_append_overlap", chunk_rows, on_chunk is not None))
            if on_chunk is not None:
                await on_chunk()
            return worker.AppendOverlap(
                overlapping_dates=(date(2026, 1, 1),),
                report=report,
            )

        async def fake_graphs_empty(session, dashboard_id, graph_ids):
            events.append("graphs_empty_at_start")
            return frozenset()

        async def fake_store(prepared, staging, dashboard_id, claim, session, config, chunk_rows, *, graphs_empty_at_start=frozenset()):
            events.append(("store_prepared", chunk_rows, tuple(sorted(map(str, graphs_empty_at_start)))))

        async def fake_rebuild(admission, claim, session, config):
            events.append("rebuild_options")

        binding = SimpleNamespace(data_contract_fingerprint="fingerprint")
        admission = SimpleNamespace(
            context=SimpleNamespace(
                dashboard_id=DASH,
                uploader_id=UPLOADER,
                binding=binding,
            ),
            policy=SimpleNamespace(max_aggregate_rows=1_400_000),
        )
        claim = SimpleNamespace(batch_id=BATCH, generation=2, token=TOKEN)
        prepared = SimpleNamespace(
            counts=BatchCounts(
                source_rows=12,
                eligible_rows=10,
                excluded_rows=2,
                aggregate_rows=8,
            ),
            graphs=(SimpleNamespace(graph_id=graph_id),),
            incoming_dates=(date(2026, 1, 1), date(2026, 1, 10)),
        )
        config = SimpleNamespace(
            managed_batch=SimpleNamespace(chunk_rows=4000, db_statement_timeout_seconds=30)
        )
        with (
            patch.object(worker, "IngestionBatchRepository", lambda: fake_repo),
            patch.object(worker, "IngestionBatchService", FakeService),
            patch.object(worker, "ManagedDashboardGuard", lambda uid: uid),
            patch.object(worker, "package_data_state", lambda config: state),
            patch.object(worker, "stop_heartbeat", fake_stop),
            patch.object(worker, "renew_publication", fake_renew),
            patch.object(worker, "detect_append_overlap", fake_detect),
            patch.object(worker, "graphs_empty_at_start", fake_graphs_empty),
            patch.object(worker, "store_prepared", fake_store),
            patch.object(worker, "rebuild_options", fake_rebuild),
        ):
            await worker.publish_prepared(
                admission,
                claim,
                prepared,
                SimpleNamespace(),
                lambda: SessionCM(),
                config,
                object(),
                object(),
            )
        return events, db_calls, digest

    # 1. Warning attempt: detection runs, then await_confirmation pauses before any store.
    events, db_calls, _ = await run_case(confirmed_revision=None, confirmed_digest=None)
    names = [event[0] if isinstance(event, tuple) else event for event in events]
    assert names == [
        "managed_target",
        "stop_heartbeat",
        "renew_publication",
        "repo.get",
        "detect_append_overlap",
        "renew_publication",
        "renew_publication",
        "repo.await_confirmation",
    ], events
    assert events[0] == ("managed_target", True, True)
    assert events[4] == ("detect_append_overlap", 4000, True)
    assert db_calls == [("db.commit",)], db_calls
    print(
        "PUBLISH warning attempt: sequence=",
        names,
        "db=",
        db_calls,
        "-> detect_append_overlap before await_confirmation; no store/enter",
    )

    # 2. Confirmed attempt unchanged: detection reruns first, then fences pass without another pause.
    events, db_calls, digest = await run_case(
        confirmed_revision=1,
        confirmed_digest=overlap_report_digest(
            {**raw_report("key_overlap"), "confirmation_required": True}
        ),
    )
    names = [event[0] if isinstance(event, tuple) else event for event in events]
    assert names == [
        "managed_target",
        "stop_heartbeat",
        "renew_publication",
        "repo.get",
        "detect_append_overlap",
        "renew_publication",
        "renew_publication",
        "repo.store_overlap_report",
        "repo.enter_publication",
        "graphs_empty_at_start",
        "store_prepared",
        "rebuild_options",
        "renew_publication",
        "repo.complete_publication",
    ], events
    assert names[4] == "detect_append_overlap"
    assert "repo.await_confirmation" not in names
    assert events[7] == ("repo.store_overlap_report", "key_overlap", True)
    assert events[12:] == [
        "renew_publication",
        ("repo.complete_publication", 2, ("2026-01-01", "2026-01-10")),
    ], events
    print(
        "PUBLISH confirmed unchanged: sequence=",
        names,
        "-> both overlap phases rerun via detect_append_overlap before digest/revision check; "
        "store/enter/store_prepared/complete run after fences pass; revision=2",
    )

    # 3. Stale digest and moved revision re-request confirmation after rerunning phases.
    events, db_calls, _ = await run_case(confirmed_revision=1, confirmed_digest="stale")
    names = [event[0] if isinstance(event, tuple) else event for event in events]
    assert names.index("detect_append_overlap") < names.index("repo.await_confirmation")
    assert "repo.store_overlap_report" not in names
    assert db_calls == [("db.commit",)]
    print(
        "PUBLISH stale digest: sequence=",
        names,
        "-> detect rerun then await_confirmation re-request; no publication",
    )
    events, db_calls, _ = await run_case(
        confirmed_revision=0,
        confirmed_digest=overlap_report_digest(
            {**raw_report("key_overlap"), "confirmation_required": True}
        ),
    )
    names = [event[0] if isinstance(event, tuple) else event for event in events]
    assert names.index("detect_append_overlap") < names.index("repo.await_confirmation")
    assert "repo.store_overlap_report" not in names
    print(
        "PUBLISH moved revision: sequence=",
        names,
        "-> detect rerun then await_confirmation re-request; no publication",
    )

    # 4. date_overlap never pauses (gate narrowed to level == key_overlap).
    events, db_calls, _ = await run_case(
        confirmed_revision=None,
        confirmed_digest=None,
        level="date_overlap",
    )
    names = [event[0] if isinstance(event, tuple) else event for event in events]
    assert "repo.await_confirmation" not in names
    assert ("repo.store_overlap_report", "date_overlap", False) in events
    print(
        "PUBLISH date_overlap: no await_confirmation; store_overlap_report receives "
        "level=date_overlap confirmation_required=False"
    )


async def service_load_cancel_witness() -> None:
    report = raw_report("key_overlap")
    digest = overlap_report_digest(report)
    batch = SimpleNamespace(context={"b": 1}, overlap_report=report)

    class FakeLoadSelf:
        def __init__(self, confirmed):
            self.confirmed = confirmed
            self.events = []
            self.repo = self

        async def managed_target(self, dashboard_id, db, *, lock=False, frozen=None):
            self.events.append(("managed_target", lock, frozen is not None))
            return "target"

        async def _batch(self, dashboard_id, batch_id, db):
            self.events.append(("_batch", dashboard_id, batch_id))
            return batch

        async def _deliver(self, dashboard_id, batch_id, db):
            self.events.append(("_deliver", dashboard_id, batch_id))
            return "delivered"

        async def confirm_load(self, batch_id, generation, warning_revision, report_digest, db):
            self.events.append((
                "repo.confirm_load",
                batch_id,
                generation,
                warning_revision,
                report_digest,
            ))
            return self.confirmed

    class DummyFrozen:
        @classmethod
        def model_validate(cls, value):
            return value

    class LoadDB:
        def __init__(self):
            self.events = []

        async def commit(self):
            self.events.append("commit")

        async def rollback(self):
            self.events.append("rollback")

    @asynccontextmanager
    async def fake_admit_intake():
        yield None

    with (
        patch.object(svc_mod, "FrozenBatchContext", DummyFrozen),
        patch.object(svc_mod, "admit_intake", fake_admit_intake),
    ):
        # Append anyway (confirm_load accepted): commit + deliver after confirm_load.
        ok_self = FakeLoadSelf(True)
        ok_db = LoadDB()
        request = BatchLoadRequest(generation=2, warning_revision=1, report_digest=digest)
        result = await svc_mod.IngestionBatchService.load(
            ok_self, DASH, BATCH, request, ok_db
        )
        assert result == "delivered"
        assert ok_self.events == [
            ("managed_target", True, False),
            ("_batch", DASH, BATCH),
            ("managed_target", False, True),
            ("repo.confirm_load", BATCH, 2, 1, digest),
            ("_deliver", DASH, BATCH),
        ], ok_self.events
        assert ok_db.events == ["commit"]
        print(
            "SERVICE load accept: calls=",
            ok_self.events,
            "db=",
            ok_db.events,
            "-> Append anyway confirms generation/warning_revision/digest and delivers",
        )

        # Stale/missing digest: refreshed-report AppException, no commit and no deliver.
        refused_self = FakeLoadSelf(False)
        refused_db = LoadDB()
        request_bad = BatchLoadRequest(generation=2, warning_revision=1, report_digest="0" * 64)
        try:
            await svc_mod.IngestionBatchService.load(
                refused_self, DASH, BATCH, request_bad, refused_db
            )
            raise AssertionError("expected AppException")
        except AppException as exc:
            assert exc.code == ErrorCode.INVALID_TRANSITION
            assert exc.details["current_report"]["digest"] == digest
            assert exc.details["current_report"]["level"] == "key_overlap"
        assert refused_self.events == [
            ("managed_target", True, False),
            ("_batch", DASH, BATCH),
            ("managed_target", False, True),
            ("repo.confirm_load", BATCH, 2, 1, "0" * 64),
        ]
        assert refused_db.events == ["rollback"]
        print(
            "SERVICE load stale digest: AppException INVALID_TRANSITION with refreshed "
            "current_report digest=",
            digest[:16] + "...",
            "level=key_overlap; db=",
            refused_db.events,
            ", no deliver",
        )

    # Cancel upload path: repository cancel + commit + status; never publish/deliver.
    class FakeCancelSelf:
        def __init__(self):
            self.events = []
            self.repo = self

        async def _batch(self, dashboard_id, batch_id, db):
            self.events.append(("_batch", dashboard_id, batch_id))
            return batch

        async def cancel(self, observation, db):
            self.events.append(("repo.cancel", observation))
            return True

        async def status(self, dashboard_id, batch_id, db):
            self.events.append(("status", dashboard_id, batch_id))
            return "cancelled_status"

    cancel_self = FakeCancelSelf()
    cancel_db = LoadDB()

    with patch.object(svc_mod, "observation", lambda batch_arg: ("observed", batch_arg)):
        result = await svc_mod.IngestionBatchService.cancel(
            cancel_self, DASH, BATCH, cancel_db
        )
    assert result == "cancelled_status"
    assert cancel_self.events == [
        ("_batch", DASH, BATCH),
        ("repo.cancel", ("observed", batch)),
        ("status", DASH, BATCH),
    ], cancel_self.events
    assert cancel_db.events == ["commit"]
    print(
        "SERVICE cancel upload: calls=",
        [event[0] for event in cancel_self.events],
        "db=",
        cancel_db.events,
        "-> fenced cancel + commit + status; no deliver/publication",
    )


async def main() -> None:
    await repo_query_witness()
    await publish_sequence_witness()
    await service_load_cancel_witness()
    print("CONFIRMATION_PATH_OK")


if __name__ == "__main__":
    asyncio.run(main())
```

```text
CONFIRM accept: statements=3 (select report, fenced batch UPDATE returning, member invalidation UPDATE); confirmed_revision/confirmed_report_digest/generation+1/job_id set under claim+ready+live predicates
CONFIRM refusals: missing digest -> 0 statements/False; stale digest with valid state tuple -> select only/False (no mutation)
CONFIRM refusals: generation mismatch, warning_revision mismatch, non-awaiting status and absent report each return False with select only
AWAIT_CONFIRMATION update: status=awaiting_confirmation, incoming_dates, warning_revision, overlap_report, confirmation_started_at; clears execution_token/lease_deadline under execution claim + live lease + prepared-member guard
STORE_OVERLAP_REPORT update: overlap_report only in SET; no status change; same claim/ready predicate
ENTER_PUBLICATION update: SET status=publishing under the same execution claim; no publication write or revision bump happens here
CANCEL repo update: status=cancelled and finished_at only, guarded by observed generation/status/token/lease and status != publishing; no aggregate publication
PUBLISH warning attempt: sequence= ['managed_target', 'stop_heartbeat', 'renew_publication', 'repo.get', 'detect_append_overlap', 'renew_publication', 'renew_publication', 'repo.await_confirmation'] db= [('db.commit',)] -> detect_append_overlap before await_confirmation; no store/enter
PUBLISH confirmed unchanged: sequence= ['managed_target', 'stop_heartbeat', 'renew_publication', 'repo.get', 'detect_append_overlap', 'renew_publication', 'renew_publication', 'repo.store_overlap_report', 'repo.enter_publication', 'graphs_empty_at_start', 'store_prepared', 'rebuild_options', 'renew_publication', 'repo.complete_publication'] -> both overlap phases rerun via detect_append_overlap before digest/revision check; store/enter/store_prepared/complete run after fences pass; revision=2
PUBLISH stale digest: sequence= ['managed_target', 'stop_heartbeat', 'renew_publication', 'repo.get', 'detect_append_overlap', 'renew_publication', 'renew_publication', 'repo.await_confirmation'] -> detect rerun then await_confirmation re-request; no publication
PUBLISH moved revision: sequence= ['managed_target', 'stop_heartbeat', 'renew_publication', 'repo.get', 'detect_append_overlap', 'renew_publication', 'renew_publication', 'repo.await_confirmation'] -> detect rerun then await_confirmation re-request; no publication
PUBLISH date_overlap: no await_confirmation; store_overlap_report receives level=date_overlap confirmation_required=False
SERVICE load accept: calls= [('managed_target', True, False), ('_batch', UUID('55555555-5555-5555-5555-555555555555'), UUID('77777777-7777-7777-7777-777777777777')), ('managed_target', False, True), ('repo.confirm_load', UUID('77777777-7777-7777-7777-777777777777'), 2, 1, '7c08f06c87a0372ce3da33cffa7b3f6b1fb6a6c763346232965ff3d6029525c4'), ('_deliver', UUID('55555555-5555-5555-5555-555555555555'), UUID('77777777-7777-7777-7777-777777777777'))] db= ['commit'] -> Append anyway confirms generation/warning_revision/digest and delivers
SERVICE load stale digest: AppException INVALID_TRANSITION with refreshed current_report digest= 7c08f06c87a0372c... level=key_overlap; db= ['rollback'] , no deliver
SERVICE cancel upload: calls= ['_batch', 'repo.cancel', 'status'] db= ['commit'] -> fenced cancel + commit + status; no deliver/publication
CONFIRMATION_PATH_OK
```
