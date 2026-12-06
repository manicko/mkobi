---
phase: "05"
phase_name: "data-pipeline"
id_prefix: "DP"
mode: "problems-only"
report_status: "draft"
severity_taxonomy: ".kilo/commands/audit/phases/05-audit-data-pipeline.md#severity-taxonomy"
code_ref: "d7ff8516"
---

# Audit Findings — Data Pipeline (Ingestion and Aggregation)

## Summary

Twelve problems are recorded along the path an accepted file takes to a stored result. Four are
high severity: an upload whose hand-off to the background queue fails is recorded as still waiting
and nothing ever corrects or retires that record; a chart's grouping can silently collapse when a
column it groups by is missing from a later file, and an overwrite replaces the finer rows with the
coarser ones; a year-over-year measure can be stored empty for every group while the run is reported
as successful; and a configured row filter can be skipped, so rows the configuration excluded are
stored anyway. The remaining findings are bounded operability and documentation gaps: two
value-equal category labels can become two stored rows, the filter-option list is rebuilt from a
different source in each write mode, a few configuration keys and documented settings do nothing,
and a failure's class is decided by the wording of a library message.

No stored result in the database was observed to be wrong: the defects are in what the next accepted
upload can produce, plus documentation claims that do not match the code. Runtime verification was
limited to executing the production pure functions against crafted input on the host interpreter;
no Docker service and no database was reached, so no committed row was inspected.

**Finding-ID namespace disclosure.** `DP-001 … DP-019` (an earlier full pass) and `DP-101 … DP-111`
(the most recent pass) are occupied: their identifiers are cited from `docs/SPEC.md`,
`docs/03-processing/processing-api.md`, `src/mkobi/workers/data_worker.py` and the test suite. A
search of every tracked path found no `DP-2xx` identifier, so this pass starts at `DP-201`. No
collision.

## Scope

**Examined:** the legacy upload admission route and its service (`api/routes/upload.py`,
`services/file_processing.py`, `services/data_service.py`), the consumer and its sweeps
(`workers/data_worker.py`), the loader and validator (`data/loaders/loader.py`,
`data/loaders/validator.py`), the transform and expression layer (`data/processing/*`), the
per-chart aggregator (`services/aggregation_service.py`), the write boundary
(`data/storage/manager.py`), the filter-value store (`db/repositories/dashboard_filter_values_repo.py`,
`services/filter_values_service.py`), the stored-configuration boundary
(`models/types.py::ProcessingSettingsModel`, `services/processing_config_service.py`), the managed
batch ingestion path (`services/ingestion_batch_service.py`, `workers/ingestion_batch_worker.py`,
`services/ingestion_batch_reconciliation.py`, `data/processing/package_batch.py`,
`utils/batch_staging.py`), the reclamation sweeps (`services/file_cleanup.py`), the retention sweep
(`db/starter.py::cleanup_old_logs`) and the processing docs under `docs/03-processing/`.

**Tools:** `rg`, `git show` (history read-only), `git ls-files`, `python` on the repository
virtualenv (production functions only).

**Not verified:** no Docker service was started and no database was queried, so no committed
`processing_logs` or `aggregated_data` row was inspected; every claim about stored state is a
static proof from the writer's code, not an observation. The upload route module could not be
imported on the host (`python-magic` has no libmagic outside the container), so the accepting-path
classifier was read rather than executed. SQL behaviour of the `dims::text` conflict target was not
run against PostgreSQL. Managed-batch publication semantics on a confirmed re-publish of the same
dates were not settled to a defect and are recorded in Appendix B as an open question, not a finding.

## Findings

| ID | Severity | Anchor | Title |
|---|---|---|---|
| DP-201 | HIGH | `src/mkobi/workers/data_worker.py::mark_orphaned_uploaded_logs_failed` | A committed `queued` row whose file and job are gone is never reclaimed: no sweep selects it and retention never ages it |
| DP-202 | HIGH | `src/mkobi/services/aggregation_service.py::AggregationService.aggregate_for_dashboard` | A chart dimension missing from the upload is dropped from the group-by, and an overwrite replaces finer rows with coarser ones |
| DP-203 | HIGH | `src/mkobi/data/processing/aggregate_transforms.py::_calculate_yoy` | With two or more configured aggregations the group-less YoY compares each row against itself and stores null everywhere |
| DP-204 | HIGH | `src/mkobi/data/processing/filter_transforms.py::_apply_filters` | A filter on an absent column is skipped with a log line only; the completed run stores the rows the configuration excluded |
| DP-205 | MEDIUM | `src/mkobi/data/storage/manager.py::_canonicalize_dim_scalar` | `1` and `1.0` are two dimension identities, so an append stores a second row for one category |
| DP-206 | MEDIUM | `src/mkobi/workers/data_worker.py::_store_aggregates` | The filter-value list is rebuilt from an unbounded source on overwrite and a capped source on append |
| DP-208 | MEDIUM | `src/mkobi/workers/data_worker.py::_process_csv_file_async._run_with_transaction` | A declared type that cannot be cast is only warned, and the run then dies in aggregation as an unclassified failure |
| DP-209 | MEDIUM | `src/mkobi/workers/data_worker.py::_map_processing_error_to_code` | Failure class is decided by substring matching, and the two classifiers disagree about the same text |
| DP-212 | MEDIUM | `src/mkobi/services/aggregation_service.py::AggregationService.aggregate_for_dashboard` | Changing `metric_agg` between two appends leaves rows carrying the old measure name under the same chart |
| DP-207 | LOW | `src/mkobi/workers/data_worker.py::_store_aggregates` | A dashboard with no filters never clears its stored filter values |
| DP-210 | LOW | `docs/11-guides/create-dashboard.md::"Name of the column containing dates for YoY calculations"` | The guide sells `date_column` and `timezone` as processing inputs; nothing in `src/` reads either |
| DP-211 | LOW | `docs/11-guides/create-dashboard.md::"expression"` | The documented computed-field example uses a key the settings boundary refuses |

<!-- FORBIDDEN
     - line numbers as locators; Effort / Owner / Target Date / Likelihood / CVSS / R# numbering
     - a field restating what the #### heading or index row carries: ID, Title, Severity, Status
     - a passing check dressed as a finding; "Fixed" or "Verified" as a report_status
     - renaming a shipped test so a finding goes away
     - a Fix that names no target symbol — "be more careful" is not a fix
-->

#### DP-201 — [HIGH] A committed `queued` row whose file and job are gone is never reclaimed

**Anchor:** `src/mkobi/workers/data_worker.py::mark_orphaned_uploaded_logs_failed`
**Anchor:** `src/mkobi/workers/data_worker.py::cleanup_stale_processing_logs`
**Anchor:** `src/mkobi/services/file_processing.py::process_upload_with_session`
**Anchor:** `src/mkobi/models/enums.py::ProcessingStatus.valid_transitions`
**Anchor:** `src/mkobi/db/starter.py::DatabaseStarter.cleanup_old_logs`
**Disambiguator:** `"Worker restart: orphaned UPLOADED entry detected"`
**Checked:** static
**Why this band:** HIGH, per "a reclaimed input whose status row still names it as complete" and
"a silent correctness failure with no self-healing path". Not graded CRITICAL: the band's "committed
record naming an effect that no longer exists" presumes rows already in that state, and this state is
produced only when the move or enqueue leg fails, so no stored aggregate is wrong today.
**Problem:** The accepting path commits the status row as `QUEUED` before it moves the file and
before it enqueues the job. When the move fails, or when the enqueue itself fails (the handler then
unlinks the already-moved file and re-raises), the committed row survives in `QUEUED` with no file
and no job — and nothing ever selects it again: the stale sweep selects `PROCESSING` only
(`cleanup_stale_processing_logs`), the orphan sweep selects `UPLOADED` only
(`mark_orphaned_uploaded_logs_failed`, whose own docstring states that `QUEUED` is deliberately never
swept), the declared transition table has no `QUEUED → FAILED` edge, and the retention sweep deletes
terminal statuses only. The outcome is a permanent row that reports an upload as still waiting.
**Repro:** (1) `process_upload_with_session` writes `STARTED`, updates to `QUEUED`, and commits
before the move. (2) `enqueue_processing_job` raises (Redis unreachable is the ordinary cause). (3)
the handler unlinks the moved file and re-raises; the route answers the client with the enqueue
failure. (4) The sweeps' predicates, read below, cannot match a `QUEUED` row; the retention SQL
deletes `COMPLETED`/`FAILED` only. Result, from the predicates below: the row stays `queued`, while
`get_processing_status` keeps answering `queued` with progress 0.
**Impact:** the uploader's status poll never terminates and the processing history shows an import
that is permanently "in progress"; an operator has no signal that the run does not exist, and the
rows accumulate without bound because they are not terminal.
**Root cause:** the pre-queue state moved from `UPLOADED` to `QUEUED`, but the reclamation set was
not moved with it, and the accepting path's own comment still asserts that "both are reclaimed by
the orphan sweep".
**Fix:** give the stranded class an owner: either make `process_upload_with_session` compensate the
committed row (update to `FAILED` on a fresh session when the move or enqueue leg fails), or widen
`mark_orphaned_uploaded_logs_failed` to a provable `QUEUED` selection rather than an age-only one
(the age-only form is the defect TOPO-103 fixed). Correct the accepting-path comment and
`docs/03-processing/file-cleanup.md` in the same change.
**Verify:** new test needed: test_enqueue_failure_leaves_no_permanently_queued_row
**Related:** DP-206, DP-207

**Evidence — `rg -n "ProcessingStatus.UPLOADED|ProcessingStatus.PROCESSING," src/mkobi/workers/data_worker.py`** *(supports: "the sweeps select PROCESSING and UPLOADED only")*:
```text
504:                ProcessingLog.status == ProcessingStatus.PROCESSING,
521:                        ProcessingLog.status == ProcessingStatus.PROCESSING,
591:                ProcessingLog.status == ProcessingStatus.UPLOADED,
609:                        ProcessingLog.status == ProcessingStatus.UPLOADED,
```

**Evidence — `rg -n "ProcessingStatus.QUEUED|await db.commit|enqueue_processing_job|final_file_path.unlink" src/mkobi/services/file_processing.py`** *(supports: "commit → move → enqueue, with the row already committed")*:
```text
213:        status=ProcessingStatus.QUEUED,
227:    await db.commit()
254:        queue_job_id = await enqueue_processing_job(
263:        final_file_path.unlink(missing_ok=True)
```

**Evidence — `rg -n "status IN" src/mkobi/db/starter.py` and `rg -n "cls.QUEUED|cls.UPLOADED" src/mkobi/models/enums.py`** *(supports: "retention is terminal-only; no QUEUED→FAILED edge")*:
```text
789:                    "WHERE status IN (:completed_status, :failed_status) "
82:            cls.STARTED: {cls.QUEUED, cls.UPLOADED, cls.FAILED},
83:            cls.QUEUED: {cls.PROCESSING},
84:            cls.UPLOADED: {cls.PROCESSING, cls.FAILED},
```

#### DP-202 — [HIGH] A chart dimension missing from the upload is dropped from the group-by, and an overwrite replaces finer rows with coarser ones

**Anchor:** `src/mkobi/services/aggregation_service.py::AggregationService.aggregate_for_dashboard`
**Anchor:** `src/mkobi/workers/data_worker.py::_store_aggregates`
**Disambiguator:** `"d for d in (graph.dimensions + dashboard_filter_dim_names)"`
**Checked:** ran
**Why this band:** HIGH, per "a silent correctness failure with no self-healing path": the run
reports COMPLETED and, under overwrite, the previous rows are already deleted when the coarse result
is written. Not graded CRITICAL because the stored metrics of the surviving rows are arithmetically
correct for the grouping that was used; what is lost is the grouping dimension itself.
**Problem:** The group key is built by intersecting the graph's declared dimensions with the loaded
frame's columns (`if d in df.columns`), and metric columns are intersected the same way. A
dimension that is absent from a later upload is silently removed from the group-by; the chart then
aggregates at a coarser grain and still produces records, so the worker's empty-selection guard —
which only fires when a graph produces *no* records — does not fire. Under `OVERWRITE` the
dashboard's rows are deleted and replaced by the coarser rows, so the finer-grained history is gone
and the chart silently changes what it measures. Nothing in the response, the completion message or
the durable detail names the missing column.
**Repro:** the production aggregator was executed on the host venv with a graph declaring
`dimensions=["date", "region"]` and a frame that carries both columns, then the same frame with
`region` dropped:

**Evidence — executed `AggregationService.aggregate_for_dashboard` (production code, host venv)** *(supports: "records are produced at the coarser grain; no failure")*:
```text
records: [{'dims': {'date': '2024-01-01', 'region': 'EU'}, 'metrics': {'revenue_sum': 10.0}},
          {'dims': {'date': '2024-01-02', 'region': 'EU'}, 'metrics': {'revenue_sum': 20.0}}]
--- frame where the dimension column is absent ---
records: [{'dims': {'date': '2024-01-01'}, 'metrics': {'revenue_sum': 10.0}},
          {'dims': {'date': '2024-01-02'}, 'metrics': {'revenue_sum': 20.0}}]
```

**Evidence — `rg -n "groupby_cols = list|d in df.columns|metric_cols = \[m for m in graph.metrics" src/mkobi/services/aggregation_service.py`** *(supports: "the silent intersection")*:
```text
132:            groupby_cols = list(
136:                    if d in df.columns
141:            metric_cols = [m for m in graph.metrics if m in df.columns]
```

**Impact:** an editor who re-uploads a file from which a dimension column was renamed or dropped
gets a successful run and a chart whose per-category breakdown is gone; under overwrite the correct
per-category rows are unrecoverable without another upload.
**Root cause:** the graph's declared dimensions and metrics are treated as optional hints to be
intersected with the frame rather than as a contract the frame must satisfy; the only refusal in
the path is "no valid groupby or metric columns at all".
**Fix:** in `AggregationService.aggregate_for_dashboard`, refuse a graph whose declared dimensions or
metrics are absent from `df.columns` (raise the same `PROCESSING_EMPTY_SELECTION` class the worker
already maps, naming the columns) rather than intersecting them away; the expression layer already
does exactly this with `_validate_columns_known`.
**Verify:** new test needed: test_graph_dimension_absent_from_frame_fails_the_run
**Related:** DP-204, DP-203

#### DP-203 — [HIGH] With two or more configured aggregations the group-less YoY compares each row against itself and stores null everywhere

**Anchor:** `src/mkobi/data/processing/aggregate_transforms.py::_calculate_yoy`
**Disambiguator:** `"shift_group_cols"`
**Checked:** ran
**Why this band:** HIGH, per "a configuration field ... skipped in a way the run's outcome does not
reflect": the run completes, the derived measure is stored, and it is null for every group. Not
graded CRITICAL because no existing row is destroyed and the stored measure is empty rather than a
wrong number.
**Problem:** When `yoy_config.group_cols` is not supplied, the entity is discovered as every column
that is neither the year column, the value column nor the month column. In the worker the frame at
that point is the output of `_apply_groupby_aggregations`, so it carries the group columns *and one
column per configured aggregation*. Every other aggregate column therefore becomes part of the shift
key. Because those values differ from year to year, each `(year, <other aggregate>)` combination is
its own one-row group, `shift(1).over(...)` returns null, and the YoY column is null for every row.
The single-aggregation case — where the remaining columns are only the entity dimensions — is
correct, which is why the defect is invisible in the existing per-entity tests.
**Repro:** the production `calculate_aggregations` was executed twice on the same four-row frame,
differing only in whether a second aggregation is configured:

**Evidence — executed `calculate_aggregations` with `yoy_config` and no `group_cols` (host venv)** *(supports: "null for every row with two aggregations; correct with one")*:
```text
two aggregations: [{'region': 'EU', 'year': 2023, 'yoy': None}, {'region': 'EU', 'year': 2024, 'yoy': None}, {'region': 'US', 'year': 2023, 'yoy': None}, {'region': 'US', 'year': 2024, 'yoy': None}]
one aggregation : [{'region': 'EU', 'year': 2023, 'yoy': None}, {'region': 'EU', 'year': 2024, 'yoy': 50.0}, {'region': 'US', 'year': 2023, 'yoy': None}, {'region': 'US', 'year': 2024, 'yoy': 30.0}]
```

**Evidence — `rg -n "shift_group_cols|for column in df.columns" src/mkobi/data/processing/aggregate_transforms.py`** *(supports: "every remaining column, including other aggregates, becomes a shift key")*:
```text
197:        shift_group_cols = list(group_cols)
199:        shift_group_cols = [
201:            for column in df.columns
206:        shift_group_cols = [month_column, *shift_group_cols]
209:            pl.col(value_column).shift(1).over(shift_group_cols).alias("__prev_value"),
218:            prev_value_expr = pl.col(value_column).shift(shift_lag).over(shift_group_cols)
```

**Impact:** an operator who configures YoY together with an ordinary two-metric aggregation
(revenue and cost, the shape the pipeline's own stage table describes) receives a successfully
stored chart whose growth series is empty, with no error, warning or durable trace saying why.
**Root cause:** the entity set is inferred from "everything left over" without excluding the
measures the same configuration just produced; the inference cannot distinguish a dimension from a
derived measure.
**Fix:** in `_calculate_yoy`, exclude the produced aggregate columns from the discovered entity set —
thread the aggregation aliases (or the declared `groupby`) from `calculate_aggregations` into
`_calculate_yoy` and use them as `shift_group_cols`; a frame with no discoverable entity must fall
back to the frame-wide shift rather than to a per-row group.
**Verify:** new test needed: test_group_less_yoy_is_not_fragmented_by_a_second_aggregate
**Related:** DP-202, DP-212

#### DP-204 — [HIGH] A filter on an absent column is skipped with a log line only; the completed run stores the rows the configuration excluded

**Anchor:** `src/mkobi/data/processing/filter_transforms.py::_apply_filters`
**Anchor:** `src/mkobi/workers/data_worker.py::_process_csv_file_async._run_with_transaction`
**Disambiguator:** `"skipping filter"`
**Checked:** static
**Why this band:** HIGH, per "a configuration field ... skipped in a way the run's outcome does not
reflect: the operator is told the run succeeded and the result is missing something the
configuration asked for". Not graded MEDIUM because the stored rows are the ones the configuration
excluded, so the stored aggregate is wrong, not merely incomplete.
**Problem:** `_apply_filters` treats a configured filter whose column is not on the loaded frame as a
no-op: it logs a warning and continues. The worker then completes, writes the aggregate rows and
writes the completion sentence. Nothing reaches the client: the durable `detail` is reserved for the
empty-selection class, and the validation-warning summary that is appended to the message is
produced by `DataValidator`, which knows nothing about skipped processing filters. The completion
therefore reads "Processing completed successfully: N rows processed" over rows the configuration
asked to exclude.
**Repro:** (1) a stored processing config carries `filters: [{column: "env", operator: "!=",
value: "test"}]`. (2) An upload whose frame carries no `env` column (a renamed upstream header, or a
trimmed export) is accepted. (3) `_apply_filters` matches `column not in df.columns`, logs the
warning and returns the frame unchanged. (4) The run stores every row, including the excluded ones,
and reports COMPLETED.
**Impact:** test or internal rows that the operator deliberately filters out are stored and served;
the dashboard silently reports figures that include data the configuration excluded, and the only
evidence is a WARNING in the worker log.
**Root cause:** a filter is evaluated as an optional predicate rather than as a claim that the
frame's namespace must satisfy; unlike computed fields, which now validate their identifiers at
parse time, filters have no equivalent refusal.
**Fix:** in `_apply_filters`, raise (a `ValueError` naming the column, so the run fails with
`VALIDATION_ERROR`) instead of skipping when a configured `column` is absent; a filter that can no
longer be evaluated is a configuration/namespace mismatch, not an inert condition.
**Verify:** new test needed: test_configured_filter_on_absent_column_fails_the_run
**Related:** DP-202, DP-208

**Evidence — `rg -n "not in df.columns|skipping filter" src/mkobi/data/processing/filter_transforms.py`** *(supports: "the skip is a warning and a continue")*:
```text
45:        if column not in df.columns:
46:            logger.warning("Column %s not found in DataFrame, skipping filter", column)
```

**Evidence — `rg -n "test_filter_missing_column_skipped" -A 3 tests/test_data_transformations.py`** *(supports: "a shipped test asserts the current behaviour; it is a remediation blocker")*:
```text
375:    def test_filter_missing_column_skipped(self):
376:        """Test filter with missing column is skipped."""
377:        df = pl.DataFrame({"value": [10, 20, 30]})
378:        result = _apply_filters(df, [{"column": "missing", "operator": "==", "value": "A"}])
379:        assert result.shape[0] == 3  # No filtering
```

#### DP-205 — [MEDIUM] `1` and `1.0` are two dimension identities, so an append stores a second row for one category

**Anchor:** `src/mkobi/data/storage/manager.py::_canonicalize_dim_scalar`
**Anchor:** `src/mkobi/services/aggregation_service.py::_coerce_dim_value`
**Disambiguator:** `"isinstance(value, (int, float, bool))"`
**Checked:** ran
**Why this band:** MEDIUM, per the bounded-correctness class: a data-shape change splits one
category into two stored rows. Not graded CRITICAL because accumulation requires the input's own
numeric spelling to change between uploads (`1` versus `1.0`), so this is not the same bytes
uploaded twice; not graded LOW because the stored result carries two rows for one category and
nothing marks it.
**Problem:** The stored identity of a dimension value is `str(value)` for finite numbers, so an
`Int64` category `1` becomes `"1"` and a `Float64` category `1.0` becomes `"1.0"`. These are equal
values but different index keys, and `_coerce_dim_value` preserves the native type one layer above
without normalising it either. When a re-export changes a numeric dimension column's inferred dtype
(any single value gaining a decimal point does it), an `APPEND` upload no longer matches the existing
`(dashboard_id, graph_id, dims::text)` row: it inserts a second row for the same category, and both
are served.
**Repro:** the production canonicaliser was executed on the two Python values the two dtypes produce:

**Evidence — executed `_canonicalize_dims` / `_canonicalize_dim_scalar` (host venv)** *(supports: "value-equal, identity-unequal")*:
```text
int   -> {"region": "1"}
float -> {"region": "1.0"}
python value-equal: True
same canonical text: False
scalar int: '1' scalar float: '1.0'
```

**Evidence — `rg -n "isinstance\(value, \(int, float, bool\)\)|return str\(value\)" src/mkobi/data/storage/manager.py`** *(supports: "the canonical rule is a plain str()")*:
```text
109:    if isinstance(value, (int, float, bool)):
110:        return str(value)
113:    return str(value)
```

**Impact:** a chart's category is split in two (`1` and `1.0`), filter options offer both, and a
filter selecting one label serves only part of that category's data; the split is invisible in the
run's outcome.
**Root cause:** the canonical form is injective but not dtype-stable: two spellings of one number
produce two strings, and nothing reconciles the dtype the reader inferred across uploads.
**Fix:** in `_canonicalize_dim_scalar` (and the matching `_coerce_dim_value`), normalise a finite
number to one representation that is independent of its Python dtype — e.g. integral floats rendered
without a decimal part, or a decimal-string form — and state the rule in the docstring so both write
surfaces stay aligned.
**Verify:** new test needed: test_int_and_float_dimension_values_share_one_identity
**Related:** DP-202, DP-206

#### DP-206 — [MEDIUM] The filter-value list is rebuilt from an unbounded source on overwrite and a capped source on append

**Anchor:** `src/mkobi/workers/data_worker.py::_store_aggregates`
**Disambiguator:** `"get_distinct_dim_values"`
**Checked:** static
**Why this band:** MEDIUM, per "a bounded resource or operability gap ... consulted in one process
only" — here the configured bound is consulted by one write mode only. Not graded HIGH because the
aggregate rows themselves are correct in both modes and the divergence needs a cardinality above the
configured cap.
**Problem:** The secondary list (a filter's selectable values) is rebuilt differently per mode. On
`OVERWRITE` it is derived from `records` — every distinct value of the upload, with no bound. On
`APPEND` it is derived from `get_distinct_dim_values(..., limit=get_config().data.max_filter_dim_values)`,
a per-key bounded `SELECT DISTINCT` over all stored rows. The cap that exists to keep one
pathological dimension from running away is therefore applied on one branch only: the overwrite
branch writes an unbounded number of `dashboard_filter_values` rows inside the publication
transaction, and the same stored row set yields different option lists depending on which mode
produced it — the append branch serves at most the cap, in ascending order, and silently omits the
rest while their aggregate rows are still served.
**Repro:** (1) store a dashboard whose filter dimension has more distinct values than
`DATA__MAX_FILTER_DIM_VALUES`. (2) Upload the same file with `mode=overwrite`: every distinct value is
written. (3) Upload the same file with `mode=append`: at most the cap is written, in ascending order,
so the highest labels disappear from the filter UI although their rows are still served.
**Impact:** an operator switching upload mode sees filter options appear or vanish for the same data,
and a value the UI no longer offers cannot be selected, so its rows become unreachable through the
dashboard's own filter panel; a free-text dimension on overwrite inflates the option table without
bound.
**Root cause:** the bound was added to the append branch that reads the whole history, and the
overwrite branch — which reads only the current batch — was left unbounded, so one contract has two
implementations.
**Fix:** apply one bound at one place — build both modes' option lists through
`get_distinct_dim_values` with the configured limit (the overwrite rows have already been written by
the time the list is rebuilt, so the same DISTINCT read serves both), or make the overwrite branch
fail when the bound is exceeded rather than storing more than the append branch can serve.
**Verify:** new test needed: test_filter_value_list_is_identical_for_both_write_modes
**Related:** DP-207, DP-205

**Evidence — `rg -n "if filter_names:|get_distinct_dim_values|combined_records|clear_dashboard_values" src/mkobi/workers/data_worker.py`** *(supports: "two sources, one bounded, one not")*:
```text
1451:    if filter_names:
1454:        await filter_values_repo.clear_dashboard_values(dashboard_id, db_session)
1464:            distinct_values = await manager.get_distinct_dim_values(
1469:            combined_records = [
1475:            combined_records = records
1477:        filter_values = await agg_service.extract_filter_values(combined_records, filter_names, canonical_fields=fields)
```

#### DP-207 — [LOW] A dashboard with no filters never clears its stored filter values

**Anchor:** `src/mkobi/workers/data_worker.py::_store_aggregates`
**Disambiguator:** `"if filter_names:"`
**Checked:** static
**Why this band:** LOW, per "documentation and observability drift with no runtime consequence
today": the stale rows are invisible while the dashboard has no filters, and only a re-created filter
that reuses the old name can surface them. Not graded MEDIUM because the ordinary remove-and-replace
sequence (one filter removed, another kept) still clears the whole dashboard's values. The processing
doc's claim that both tables are rebuilt from scratch is false for this shape, which is why it is
filed rather than left as a code remark.
**Problem:** The rebuild is guarded by `if filter_names:`, so when the dashboard currently has no
filters the whole block — including `clear_dashboard_values` — is skipped. Stored
`dashboard_filter_values` rows from a previously attached filter survive in place. The read endpoint
serves values by `filter_name` with no cross-check against the dashboard's current filters, so if a
filter is later re-created with the same name but bound to a different field, it serves the old
field's values until the next upload.
**Repro:** (1) upload to a dashboard with a filter `region`, storing its values. (2) delete that
filter so the dashboard has none. (3) upload again: the guard is false, nothing is cleared. (4)
re-create a filter named `region` bound to a different dimension; `GET
/dashboards/{id}/filter-values?filter_name=region` returns the old values.
**Impact:** the filter panel offers values that no longer exist in the served data, and selecting one
returns an empty chart; stale rows persist with no owner.
**Root cause:** the clear and the rebuild share one conditional, so "no filters to rebuild" also
suppresses "no filters, so no values may remain".
**Fix:** move `clear_dashboard_values` above the `if filter_names:` guard in `_store_aggregates`, so a
run always clears the dashboard's stored values and only the rebuild is conditional.
**Verify:** new test needed: test_upload_to_dashboard_without_filters_clears_stale_filter_values
**Related:** DP-206

**Evidence — `rg -n "if filter_names:|clear_dashboard_values" src/mkobi/workers/data_worker.py`** *(supports: "the clear sits inside the guard")*:
```text
1451:    if filter_names:
1454:        await filter_values_repo.clear_dashboard_values(dashboard_id, db_session)
```

**Evidence — `rg -n 'dashboard_filter_values.*rebuilt from scratch' docs/03-processing/processing-api.md`** *(supports: "the doc claims both tables are rebuilt from scratch, unconditionally")*:
```text
139:  `dashboard_filter_values` are rebuilt from scratch. The uploaded file is the single
```

#### DP-208 — [MEDIUM] A declared type that cannot be cast is only warned, and the run then dies in aggregation as an unclassified failure

**Anchor:** `src/mkobi/workers/data_worker.py::_process_csv_file_async._run_with_transaction`
**Anchor:** `src/mkobi/workers/data_worker.py::_map_processing_error_to_code`
**Disambiguator:** `"Failed to cast column"`
**Checked:** ran
**Why this band:** MEDIUM, per "a bounded ... operability gap": the run fails cleanly and the previous
rows survive, but the failure carries no class and no detail. Not graded HIGH because no wrong result
is stored and the operator log does record the cause; not graded LOW because the client-visible
message names nothing.
**Problem:** A `column_types` cast that raises is caught per column and downgraded to a WARNING; the
frame keeps the original dtype. `DataValidator` then reports the type mismatch as a warning too (its
type check never produces an error), so nothing refuses the run. The per-chart aggregation
immediately afterwards performs e.g. `sum` on the still-textual column, which raises a
`polars.exceptions.InvalidOperationError`. That class carries no `ErrorCode`, and the substring
fallback matches none of its phrases, so the run is recorded as `processing_failed` with the fixed
sentence "Processing failed" and a null `detail`.
**Repro:** the production classifier was executed on the exception the production cast raises:

**Evidence — executed the cast and `_map_processing_error_to_code` / `_durable_failure_message` (host venv)** *(supports: "a library class with no code, classified generically")*:
```text
class: polars.exceptions.InvalidOperationError
error_code: PROCESSING_FAILED
durable message: Processing failed
```

**Evidence — `rg -n "Failed to cast column|column_types key" src/mkobi/workers/data_worker.py`** *(supports: "the cast failure is a warning only, twice")*:
```text
780:                    # A column_types key naming a column absent from the frame is
785:                        "column_types key '%s' does not match any loaded column; skipping cast",
815:                    logger.warning("Failed to cast column '%s' to %s: %s", col_name, col_type, e)
```

**Impact:** an editor who uploads a file whose declared numeric column contains one text cell gets
"Processing failed" with no field, no column name and no hint; the only diagnosis is in the worker
container log, which the uploader cannot see.
**Root cause:** the type contract is enforced in two places that both degrade to warnings (the cast
loop and `DataValidator._validate_column_types`), and the eventual failure surfaces in a layer that
has no knowledge of the declaration.
**Fix:** make the cast loop in `_run_with_transaction` raise an `AppException` with
`ErrorCode.VALIDATION_ERROR` naming the column and the declared type instead of warning, so the run
fails with the detail the operator needs; the existing `_update_processing_log_status` path already
persists an `AppException.detail`.
**Verify:** new test needed: test_declared_type_cast_failure_names_the_column
**Related:** DP-204, DP-209

#### DP-209 — [MEDIUM] Failure class is decided by substring matching, and the two classifiers disagree about the same text

**Anchor:** `src/mkobi/workers/data_worker.py::_map_processing_error_to_code`
**Anchor:** `src/mkobi/api/routes/upload.py::_handle_value_error`
**Disambiguator:** `"error_msg = str(error).lower()"`
**Checked:** ran
**Why this band:** MEDIUM, per "a bounded ... operability gap": the reported class and the client's
suggested remedy can be wrong, but the stored aggregates are unaffected. Not graded HIGH because no
correctness outcome depends on the class; the phase's HIGH trigger ("a failure class that re-routes
when a library's message changes") is cited here as the reason the pattern is reported, not as a
promise that a re-route has already changed a result.
**Problem:** Both classifiers fall back to inspecting the exception's text when the exception carries
no `ErrorCode`. The accepting-path table and the worker table are different: the worker maps a message
containing "size" to `FILE_TOO_LARGE` and a message containing "encoding" to `FILE_PROCESSING_ERROR`,
while the accepting path maps "limit" to `RATE_LIMIT_EXCEEDED` and any "max" to `FILE_TOO_LARGE`. The
same text therefore produces a different class in each process, and an ordinary internal fault whose
message happens to mention size is reported to the client as a file-size refusal.
**Repro:** the worker classifier was executed on three synthetic library-style messages; the
accepting-path table was read from source (the route module cannot be imported on the host because
`python-magic` needs libmagic, which exists only in the container):

**Evidence — executed `_map_processing_error_to_code` (host venv)** *(supports: "class is a function of the message text")*:
```text
'Operation limit exceeded on the reader' -> PROCESSING_FAILED
'Column size mismatch during projection' -> FILE_TOO_LARGE
"Column 'revenue' encoding is invalid" -> FILE_PROCESSING_ERROR
```

**Evidence — `rg -n "error_msg = str\(error\)|limit\" in error_msg" src/mkobi/workers/data_worker.py src/mkobi/api/routes/upload.py`** *(supports: "two independent tables over the same signal")*:
```text
src/mkobi/workers/data_worker.py:121:    error_msg = str(error).lower()
src/mkobi/api/routes/upload.py:93:    error_msg = str(error).lower()
src/mkobi/api/routes/upload.py:113:    elif "limit" in error_msg or "rate limit" in error_msg:
```

**Impact:** the client's error copy (`shared/api/errorMessages.ts`) renders "File too large" for a
schema or reader fault whose message mentions size, and "Operation limit exceeded" is a 429 on one
path and a terminal processing failure on the other; an operator triaging by `error_code` is misled.
**Root cause:** classification is duplicated per process over a signal the producing library owns;
the "code-first" branch is correct but every code-less library exception still depends on wording.
**Fix:** classify at the single point where the exception is produced — raise typed
`AppException`s (or a small error-class factory) from the loader/validator instead of relying on
message tables — and have both `_handle_value_error` and `_map_processing_error_to_code` consume the
type only, keeping one shared mapping of class to code.
**Verify:** new test needed: test_one_failure_class_maps_to_the_same_code_on_both_paths
**Related:** DP-208, DP-201

#### DP-212 — [MEDIUM] Changing `metric_agg` between two appends leaves rows carrying the old measure name under the same chart

**Anchor:** `src/mkobi/services/aggregation_service.py::AggregationService.aggregate_for_dashboard`
**Anchor:** `src/mkobi/workers/data_worker.py::_store_aggregates`
**Disambiguator:** `alias(f"{m}_{agg_name}")`
**Checked:** static
**Why this band:** MEDIUM, per the bounded-correctness class: one chart's stored rows carry two
different measure names and therefore two different aggregation semantics. Not graded CRITICAL
because the mixture requires a configuration change between two `APPEND` uploads; not graded LOW
because the served chart then drops or gaps the rows bearing the other name.
**Problem:** The stored measure key is `f"{m}_{agg_name}"`, where `agg_name` comes from the
dashboard-level `metric_agg` setting — chosen outside the aggregate itself. On `APPEND`, the upsert
replaces the `metrics` document of the dimension keys the new upload covers and leaves every other
row untouched. If the operator changes `metric_agg` (sum → mean) and appends an upload that covers
only part of the dimensions, the stored row set for one chart contains `revenue_sum` rows beside
`revenue_mean` rows. Nothing invalidates, migrates or warns: the run completes, and the client
resolves one measure name for the chart, so the rows carrying the other name are served as gaps.
**Repro:** (1) configure `metric_agg=sum` and append an upload with dimensions `A` and `B`; the rows
carry `revenue_sum`. (2) change `metric_agg` to `mean`. (3) append an upload covering only `A`; `A`
is replaced with `revenue_mean`, `B` keeps `revenue_sum`. (4) the chart serves both keys and the
client resolves one, leaving the others unreadable.
**Impact:** a dashboard configured with an aggregate change silently shows gaps for every category
the newer upload did not touch, and the same chart mixes sum semantics with mean semantics in its
stored rows.
**Root cause:** a configuration value that names the stored measure is not part of the row identity
and is not considered when deciding what an append may leave in place.
**Fix:** either include the aggregation function in the stored row identity (so a changed function
writes a distinct row rather than overwriting one), or have `_store_aggregates` treat a change of
`metric_agg` as an overwrite-class change and clear the dashboard's rows before writing; a warning
alone would still leave the mixture.
**Verify:** new test needed: test_append_after_metric_agg_change_does_not_mix_measure_names
**Related:** DP-206, DP-203

**Evidence — `rg -n 'agg_name = agg_enum.value' src/mkobi/services/aggregation_service.py` and `rg -n 'clear_old = \(mode == UploadMode.OVERWRITE\)' src/mkobi/workers/data_worker.py`** *(supports: "the measure name depends on the dashboard setting; append writes without clearing")*:
```text
122:        agg_name = agg_enum.value
155:                AGG_FUNC_MAP[agg_enum](m).alias(f"{m}_{agg_name}") for m in metric_cols
1434:    clear_old = (mode == UploadMode.OVERWRITE)
```

#### DP-210 — [LOW] The guide sells `date_column` and `timezone` as processing inputs; nothing in `src/` reads either

**Anchor:** `docs/11-guides/create-dashboard.md::"Name of the column containing dates for YoY calculations"`
**Anchor:** `docs/11-guides/create-dashboard.md::"Timezone for date operations"`
**Disambiguator:** `"Name of the column containing dates for YoY calculations"`
**Checked:** static
**Why this band:** LOW, per "documentation ... drift with no runtime consequence today": the fields
are accepted and stored, and nothing misbehaves — the operator's stated intent simply does not
happen. Not graded MEDIUM because no run fails and no stored result is corrupt.
**Problem:** The processing-settings guide presents `date_column` as "Name of the column containing
dates for YoY calculations" and `timezone` as "Timezone for date operations", and its example
payloads and a closing sentence repeat the claim ("Includes date column specification for YoY
calculations and timezone for date operations"). Neither key is read anywhere in `src/`; the
year-over-year column is chosen by `yoy_config.year_column`, and no date operation consults a
timezone. `ProcessingSettingsModel`'s own docstring states that both keys are read by nothing, so the
model and the guide contradict each other.
**Repro:** set `date_column` to a column other than `yoy_config.year_column`, upload, and observe that
YoY is computed from `yoy_config.year_column` (or not at all when `yoy_config` is absent); set
`timezone: "Europe/Moscow"` and observe no date output changes.
**Impact:** an operator following the guide configures a YoY column that is ignored, concludes YoY is
broken or, worse, ships a dashboard whose growth figures are computed from a different column than
the one documented.
**Root cause:** the settings model keeps two legacy keys for the seeder's stored shape, and the
operator guide was never narrowed to the keys the worker reads.
**Fix:** update `docs/11-guides/create-dashboard.md` to mark `loader`, `date_column` and `timezone` as
accepted-but-inert and point YoY at `yoy_config.year_column`; if the intent is to support them, read
them in `_run_with_transaction` instead — but the doc must not promise a wiring that does not exist.
**Verify:** new test needed: test_documented_processing_keys_are_the_ones_the_worker_reads
**Related:** DP-211, DP-203

**Evidence — `rg -n 'read by nothing' src/mkobi/models/types.py` and the guide's two rows** *(supports: "the model says inert, the guide says effective")*:
```text
src/mkobi/models/types.py:363:    ``loader``, ``date_column`` and ``timezone`` are read by nothing in ``src/``;
docs/11-guides/create-dashboard.md:277:| `date_column` | `string` | — | Name of the column containing dates for YoY calculations |
docs/11-guides/create-dashboard.md:278:| `timezone` | `string` | `"UTC"` | Timezone for date operations |
```

#### DP-211 — [LOW] The documented computed-field example uses a key the settings boundary refuses

**Anchor:** `docs/11-guides/create-dashboard.md::"expression"`
**Anchor:** `src/mkobi/models/transformation_configs.py::CustomMetricConfig`
**Disambiguator:** `"expression"`
**Checked:** static
**Why this band:** LOW, per "documentation ... drift with no runtime consequence today": the mistake
is refused loudly at the request boundary (a 422 naming the missing field), so it cannot reach a
stored configuration. Not graded MEDIUM because it fails closed.
**Problem:** The "Complex processing config example" writes a computed field as
`{"name": "profit_margin", "expression": "..."}`. `ProcessingSettingsModel.computed_fields` is typed
as `list[CustomMetricConfig]`, which requires `name` and `expr` and ignores unknown keys, so the
documented shape is rejected (`expr` field required) and the extra `expression` key is dropped
silently by the model rather than reported. The same mismatch appears in the `TransformationConfig`
JSON example (`"formula"`).
**Repro:** PUT the guide's complex example to `/api/v1/processing-configs/{dashboard_id}`; the
response is a 422 whose `errors[].loc` names the missing `expr` field, not the misspelled
`expression`.
**Impact:** an operator copying the documented example cannot save a computed field and is not told
which key is wrong; the error points at a missing field the example never mentions.
**Root cause:** the example was written against an earlier key name and never re-derived from
`CustomMetricConfig`.
**Fix:** update the example (and the `TransformationConfig` schema example) to `"expr"`, and add a
documentation check that every settings example validates against `ProcessingSettingsModel`.
**Verify:** new test needed: test_documented_processing_examples_validate_against_the_settings_model
**Related:** DP-210, DP-204

**Evidence — `rg -n '"expression"' docs/11-guides/create-dashboard.md` and `rg -n 'expr: str' src/mkobi/models/transformation_configs.py`** *(supports: "documented key versus required key")*:
```text
docs/11-guides/create-dashboard.md:568:        "expression": "(revenue - cost) / revenue * 100"
src/mkobi/models/transformation_configs.py:110:    expr: str
```

## Distribution

| Severity | Count | IDs |
|---|---|---|
| CRITICAL | 0 | — |
| HIGH | 4 | DP-201, DP-202, DP-203, DP-204 |
| MEDIUM | 5 | DP-205, DP-206, DP-208, DP-209, DP-212 |
| LOW | 3 | DP-207, DP-210, DP-211 |

## Fix Order

- **Dependencies:** DP-202 must land before DP-212 (both decide what an append leaves in place for a
  chart; validating dimensions first keeps the invalidation rule from firing on a coarser frame).
  DP-208 should land after DP-209 (the typed-error mapping is the mechanism that gives the cast
  refusal its class). DP-207 is independent of DP-206 but touches the same block, so land them
  together.
- **Merge candidates:** DP-206 and DP-207 share one root cause (the secondary filter list has no
  single owner of clear-then-rebuild). DP-208 and DP-209 share one root cause (a failure's class is
  inferred late, from text). DP-210 and DP-211 share one root cause (documented configuration is not
  derived from the settings model).
- **Conflicting evidence:** none. Every finding rests on a distinct predicate in a distinct symbol.
- **Cross-phase conflicts:** DP-201 is a reclamation-coverage claim (this phase's block 10) and not a
  transaction or lock claim (03). DP-210/DP-211 are configuration-reach evidence (block 6) but the
  corrected text lives in `docs/11-guides`, so the doc owner may prefer to file the edit there. DP-212
  touches the served measure names, which phase 16 also reads; the finding is the stored mixture, not
  the presentation contract.
- **Rollout risk:** DP-204 flips a shipped test that asserts the current skip
  (`tests/test_data_transformations.py::TestApplyFilters::test_filter_missing_column_skipped`), so that
  test must change in the same commit — it is a remediation blocker, not evidence the behaviour is
  intended. DP-202 turns a currently-successful upload into a failed one for dashboards whose graph
  declares a dimension the file never had; the reprocessing expectations in
  `tests/test_aggregation_service.py` and `tests/test_data_worker.py` must stay green for uploads that
  do carry every declared column. DP-201 changes what a failed enqueue leaves behind; the existing
  admission tests that assert `QUEUED` on success must stay green. DP-205 changes stored identities,
  so any test fixture that stores both `1` and `1.0` as separate categories must be re-derived.

## Appendices

### Appendix A — Coverage record per audit block

| Block | Examined | Outcome |
|---|---|---|
| 1. Ingestion admission | route size ceiling (declared + cumulative streaming), content-derived MIME, caller-name extension, decompressed gzip probe, managed-batch compressed and expanded budgets, rate limits | No finding. Inventory in Appendix B. All size limits derive from one setting; the gzip ceiling is measured on the decompressed stream in the process that reads it; the managed path freezes its own policy snapshot. |
| 2. Accepted-upload state | `ProcessingStatus` vocabulary, every writer and sweep, the declared transition table | DP-201 (a state no writer can leave and no sweep selects) |
| 3. Unit of atomicity | commit → move → enqueue; success/failure/cancel unlink sites; managed publication transaction | DP-201 (the residue the accepting path claims is reclaimed) |
| 4. Aggregate determinism | `dims::text` identity and its canonicalisation; measure naming; order-dependent aggregates; YoY shift keys | DP-205, DP-203, DP-212 |
| 5. Replacement semantics | per-mode delete/upsert selection; empty-selection guard; secondary filter-value list and its source | DP-202, DP-206, DP-207 |
| 6. Configuration reach | every key of `ProcessingSettingsModel` classified as read / inert / late-failing; where an invalid document is first rejected | DP-204, DP-208, DP-210, DP-211 |
| 7. Caller-supplied expressions | arithmetic grammar, datetime-part grammar, parse-time column existence, injected names | No finding. Both grammars are closed (regex identifier shape, method allowlist, no `eval`); column existence is checked at parse time when the frame is known (`_validate_columns_known`); `strftime` is the only free-form argument and cannot reach code. |
| 8. Failure classification | both classification sites, the signal each inspects, the categories each can produce | DP-209, DP-208 |
| 9. Frame validation | refuse/annotate verdict per check; warnings kept with the rows they describe | DP-208 (a warning-class check becomes a late failure) |
| 10. Cleanup and recovery | per-task deletion sites, age sweep, two row sweeps, retention sweep, managed staging cleanup | DP-201 |

### Appendix B — Inventories and limits

**Admission inventory (block 1).** Declared size ceiling: `UploadSettings.max_file_size_mb`
(default 100 MiB) → `Settings.max_file_size`; enforced in the accepting process three times (part
header, cumulative stream, `validate_file`) and once on the decompressed gzip stream in
`CSVLoader._validate_file_size` inside the consumer. Content type: libmagic verdict, mapped to the
stored extension by `MimeTypeEnum.extension`. Caller-name extension: membership predicate only
against `Settings.allowed_file_types`; the caller's basename never becomes a path component. Managed
batches: compressed per-member and per-total, expanded per-member and per-total, intermediate bytes
and aggregate rows, all frozen in the admitted policy snapshot and re-read from it in the worker.
No declared limit was found that no reachable path consults *for admission*; two loader-level
declarations (`LoaderConfig.allowed_file_types`, `LoaderConfig.strict_schema`) are consumed only by
methods no production path calls, which is dead configuration rather than an unenforced limit.

**What one admitted input holds.** The route streams to disk in 8 KiB chunks (bounded memory). The
consumer then materialises the whole (decompressed) file as one Polars frame:
`CSVLoader.load_csv` returns `pl.DataFrame`, and the managed path's `_materialize` concatenates every
batch into one frame per member. Peak worker memory is therefore a multiple of the decompressed input
per concurrent job; no admission limit bounds that multiple. Recorded as an observation for phase 11
(measured cost per input), not as a finding here.

**State inventory (block 2).** Committed states a live path writes: `QUEUED` (accepting path, single
commit), `PROCESSING` (consumer, own short transaction), `COMPLETED`/`FAILED` (consumer, main
transaction or compensation session), `FAILED` again via the two row sweeps. `STARTED` is written and
then overwritten inside one uncommitted unit of work, so no committed row holds it; no consumer
branches on it (the status response forwards the enum, and the client branches on
`completed`/`failed` only). `UPLOADED` is written only by `ProcessingLogService.update_to_uploaded`,
which no production path calls. Transitions no writer enforces at run time: the declared table is
consulted only by that unused service; the live writers write through the repository without a
transition check (phase 08 owns enforcement).

**Effect inventory (block 3).** Accepting path: status row (committed first), stored file (moved
after the commit), queued job (after the move). Residues: (a) failure before the commit → no row, temp
file removed by the route's `finally` (or by the age sweep after a hard kill); (b) failure between
commit and move → committed `QUEUED` row, no file (the route's `finally` removes the un-moved temp
file); (c) failure between move and enqueue → committed `QUEUED` row, file removed by the handler. (b)
and (c) are the residue DP-201 reports. Consumer: aggregates and the terminal `COMPLETED` share one
transaction; the input file is unlinked only after the commit; a commit failure is reclaimed by the
failure-path unlink.

**Sweep inventory (block 10).** `cleanup_stale_temp_files` — age (`STALE_FILE_THRESHOLD_HOURS`, 24 h)
over `*.csv*` in the legacy temp dir and each per-user dir, wall clock versus `st_mtime`, in the
worker process. `cleanup_stale_processing_logs` — age (`STALE_PROCESSING_TIMEOUT_MINUTES`, 30 min)
over `PROCESSING`, Python wall clock. `mark_orphaned_uploaded_logs_failed` — same horizon over
`UPLOADED`. `DatabaseStarter.cleanup_old_logs` — retention days over terminal rows only. Managed
staging cleanup — per-batch claimed pass over the fixed namespace shape, database-clock leased.
Reaches: no sweep selects `QUEUED`; none removes a managed batch's staging tree without a cleanup
claim. Three clock bases are in use (file `st_mtime`, Python wall clock for the row sweeps, the
database clock for the managed reconciler); no divergence between them was measured in this
environment, so none is filed.

**Managed re-publication (open question, not a finding).** `publish_prepared` writes with
`clear_old=False`; on a confirmed re-publication of dates already represented, rows whose dimension
keys the new member no longer produces are not deleted. Whether that is "merge by design" for the
date-indexed package was not settled from the shipped documentation, so no finding is filed.

