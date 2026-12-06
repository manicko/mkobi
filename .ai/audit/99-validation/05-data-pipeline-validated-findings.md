---
phase: "05"
phase_name: "data-pipeline"
id_prefix: "DP"
mode: "problems-only"
report_status: "validated"
executor: "validator"
severity_taxonomy: ".kilo/commands/audit/phases/05-audit-data-pipeline.md#severity-taxonomy"
code_ref: "d7ff8516"
---

# Audit Findings — Validation Report

## Summary

Twelve audited findings; all twelve were re-derived from the executing paths of this tree and
confirmed as defects. None was rejected, re-typed, merged away or re-graded. Two carry a recorded
adjustment: `DP-201`'s supporting `QUEUED → FAILED` argument is inert and its framing omits that the
residue is a documented, product-ruled residual, and `DP-204`'s remediation promises a failure class
the proposed change cannot produce. All five `Checked: ran` claims (`DP-202`, `DP-203`, `DP-205`,
`DP-208`, `DP-209`) were re-executed here and reproduce the audited output; a sixth probe re-derived
`DP-211` at the model boundary.

The most consequential validation-level defect is not in any finding: the residue `DP-201` reports is
the same residue already filed as `TOPO-203` (phase 01, MEDIUM, confirmed by that phase's validated
report) and as `ART-202` (phase 06, HIGH), the latter filed outside phase 06's own written boundary.
One defect therefore reaches the roadmap up to three times, under two bands, and phase 05's own
cross-phase note names neither. The highest audited band remains HIGH, held by four findings
(`DP-201`, `DP-202`, `DP-203`, `DP-204`).

## Scope

**Examined:** `DP-201`–`DP-212`; all 24 anchor references (12 primary, 12 secondary) and each primary
anchor's disambiguator; each `Checked:` value, `Repro:` and evidence fence; each band against
`.kilo/commands/audit/phases/05-audit-data-pipeline.md`; each `Fix:` and `Verify:` target; the report's
front matter, section shape and per-finding fields against `.codex/templates/audit-findings.md`; the
`DP-` namespace and the in-tree `DP-00x`/`DP-1xx` markers; the seams against every sibling report under
`.ai/audit/`.

**Files read on the executing paths:** `src/mkobi/services/file_processing.py`,
`api/routes/upload.py`, `services/data_service.py`, `workers/data_worker.py`,
`services/aggregation_service.py`, `data/processing/{aggregate_transforms,filter_transforms,transformations}.py`,
`data/processing/formula_parser.py`, `data/storage/manager.py`, `data/loaders/validator.py`,
`models/{types,enums,transformation_configs,processing_configs}.py`, `db/starter.py`,
`db/repositories/dashboard_filter_values_repo.py`, `config.py`,
`frontend/src/features/dashboards/ui/charts/chartStates.ts`,
`tests/test_data_transformations.py`, `tests/test_processing_logs.py`,
`docs/03-processing/processing-api.md`, `docs/11-guides/create-dashboard.md`, `docs/SPEC.md`.

**Tools:** static reading with `read`/`rg`; `uv run python` probes against the shipped pure functions
(`AggregationService.aggregate_for_dashboard`, `calculate_aggregations`,
`_canonicalize_dims`, `_map_processing_error_to_code`, `_durable_failure_message`,
`ProcessingSettingsModel`); `git rev-parse` for the tree; `rg` for provenance and collision scans.

**Not verified:** no Docker service was started and no database was queried, so no committed
`processing_logs`, `aggregated_data` or `dashboard_filter_values` row was inspected; every claim about
stored state remains a static proof from the writer's code. `mkobi.api.routes.upload` cannot be imported
on this host (`ImportError: failed to find libmagic`), reproduced here, so the accepting-path
classification table in `DP-209` was read rather than executed. The SQL behaviour of the `dims::text`
conflict target was not run against PostgreSQL. The audit's open question on managed re-publication
(its Appendix B) was not settled here either.

## Distribution

| Severity | Audited | Confirmed | Rejected | Adjusted |
|---|---|---|---|---|
| CRITICAL | 0 | 0 | 0 | 0 |
| HIGH | 4 | 4 | 0 | 1 |
| MEDIUM | 5 | 5 | 0 | 1 |
| LOW | 3 | 3 | 0 | 0 |
| **Total** | **12** | **12** | **0** | **2** |

`Adjusted` is a subset of `Confirmed`: the defect and its band stand, and one sub-claim is corrected in
place. No band was re-graded. Validation-level findings are counted separately in the `VAL-05-` table
and never in this table.

## Findings

| ID | Audited band | Disposition | Anchor resolved | Re-derived by |
|---|---|---|---|---|
| DP-201 | HIGH | confirmed (two supporting claims corrected) | yes | static + identifier/state scan |
| DP-202 | HIGH | confirmed | yes | static + re-executed aggregator |
| DP-203 | HIGH | confirmed | yes | static + re-executed transform |
| DP-204 | HIGH | confirmed (remediation consequence corrected) | yes | static + classifier probe |
| DP-205 | MEDIUM | confirmed | yes | static + re-executed canonicaliser |
| DP-206 | MEDIUM | confirmed | yes | static |
| DP-207 | LOW | confirmed | yes | static |
| DP-208 | MEDIUM | confirmed | yes | static + re-executed cast/classifier |
| DP-209 | MEDIUM | confirmed | yes | static + re-executed classifier |
| DP-210 | LOW | confirmed | yes | static + reader scan |
| DP-211 | LOW | confirmed | yes | static + model probe |
| DP-212 | MEDIUM | confirmed | yes | static |

### DP-201 — [HIGH] — CONFIRMED (two supporting claims corrected)

**Anchor:** `src/mkobi/workers/data_worker.py::mark_orphaned_uploaded_logs_failed` — resolves
(definition at 550). Secondaries resolve: `::cleanup_stale_processing_logs` (481),
`services/file_processing.py::process_upload_with_session` (145),
`models/enums.py::ProcessingStatus.valid_transitions` (72),
`db/starter.py::DatabaseStarter.cleanup_old_logs` (771). Disambiguator
`"Worker restart: orphaned UPLOADED entry detected"` occurs inside the primary body (596 and 614).
**Checked:** static.
**Problem re-derived:** the accepting path writes `QUEUED` (211–216), commits (227), then moves
(233–241) and enqueues (253–264); an enqueue failure unlinks the moved file and re-raises (261–263).
The two periodic sweeps select `PROCESSING` only (504, 521) and `UPLOADED` only (591, 609); the
primary's own docstring states that `QUEUED` is deliberately never swept (557–562). `cleanup_old_logs`
deletes `COMPLETED`/`FAILED` only (788–791). `get_processing_status` answers `progress=0` for every
non-`PROCESSING`, non-`COMPLETED` status (`services/data_service.py` 549–551). The residue therefore
has no reclaimer and no reading that distinguishes it from a backlog. **Corrected:** (i) the
declared-transition argument is inert — no live writer consults `valid_transitions()` (the report's own
Appendix B says so), so the missing `QUEUED → FAILED` edge proves nothing; the operative proof is the
two `WHERE` clauses; (ii) the report does not record that `docs/SPEC.md` row 3.45 already documents this
window as residual `R-04-4` under a Product Owner ruling (Branch A: distinct `QUEUED`, **no persisted
job id and no new column**), which constrains the remediation rather than the finding. The report also
omits the shipped test that pins the no-age-sweep contract
(`tests/test_processing_logs.py::test_marker_shares_the_horizon_and_sweeps_only_its_own_status`, which
plants a `QUEUED` row and asserts it survives) — that test is a remediation blocker and must be named
with the Fix.
**Why this band:** HIGH retained. The rubric's HIGH clause "a silent correctness failure with no
self-healing path" holds: the client is told a pending state that is false and never terminates.
Recorded tension: the CRITICAL clause "a committed record naming an effect that no longer exists" is
the closer description of the residue itself; the auditor's reading — that the clause presumes rows
already in that state and no such row was observed here — is accepted, and no re-grade is applied.
**Recommendation:** executable, inside the existing ruling. The compensation limb (update the committed
row to `FAILED` on a fresh session when the move or enqueue leg fails) needs no schema change and is
the smaller change. The sweep limb is executable only as an **evidence-based** selection (deterministic
job identity derived from `task_id` plus a registry/file lookup), never age alone; a new persisted
column would contradict the recorded ruling. Correcting the false comment at
`file_processing.py` 222–226 and the `docs/03-processing/file-cleanup.md` row is mandatory in either
case. Cross-phase: this residue is also filed as `TOPO-203` and `ART-202` (`VAL-05-003`).
**Verify target:** new test needed: `test_enqueue_failure_leaves_no_permanently_queued_row`, plus the
blocking test above kept green.
**Related:** DP-206, DP-207, TOPO-203, ART-202.

### DP-202 — [HIGH] — CONFIRMED

**Anchor:** `src/mkobi/services/aggregation_service.py::AggregationService.aggregate_for_dashboard` —
resolves (98). Secondary `workers/data_worker.py::_store_aggregates` (1259) resolves. Disambiguator
`"d for d in (graph.dimensions + dashboard_filter_dim_names)"` occurs inside the primary (135).
**Checked:** ran — re-executed here (Appendix C).
**Problem re-derived:** the group key is built by intersecting the graph's dimensions with the frame's
columns (132–138) and the metric list the same way (141); the only refusal is "no valid groupby or
metric columns at all" (144–148). On a frame with the dimension dropped the aggregator still returns
records at the coarser grain, so the worker's skipped-graph guard — which fires only for a graph that
produced **no** record (1416–1431) — does not fire. Under `OVERWRITE` `save_aggregates` deletes every
dashboard row before inserting (`data/storage/manager.py` 269–281), so the finer rows are gone. The
re-execution reproduces both outputs exactly; only Polars' group order differs from the pasted fence.
**Why this band:** HIGH retained: "an operation reports success while leaving the state it claims to
have replaced" — `docs/03-processing/processing-api.md` 138–140 calls `OVERWRITE` a full recalculation.
Not CRITICAL: the surviving metrics are arithmetically correct for the grouping used.
**Recommendation:** executable. Raising `ErrorCode.PROCESSING_EMPTY_SELECTION` from
`aggregate_for_dashboard`, naming the absent columns, reaches an existing mapping
(`_FAILURE_MESSAGE_BY_CODE`) and the durable `detail` field. Rollout: the change turns a currently
successful upload into a failed run for any dashboard whose graph declares a column the file lacks, so
`tests/test_aggregation_service.py` and `tests/test_data_worker.py` must be re-derived for that shape.
**Verify target:** new test needed: `test_graph_dimension_absent_from_frame_fails_the_run`.
**Related:** DP-204, DP-203, DP-212.

### DP-203 — [HIGH] — CONFIRMED

**Anchor:** `src/mkobi/data/processing/aggregate_transforms.py::_calculate_yoy` — resolves (153).
Disambiguator `"shift_group_cols"` occurs inside it (197, 199, 206, 209, 218).
**Checked:** ran — re-executed here (Appendix C).
**Problem re-derived:** `calculate_aggregations` applies `_apply_groupby_aggregations` first (55–57)
and then unpacks the configured `yoy_config` into `_calculate_yoy` (62), so the frame it receives
carries the group columns **and one alias column per configured aggregation**. With `group_cols`
absent (`YoyConfig.group_cols` defaults to `None`, `models/transformation_configs.py` 55) the entity
set is "every column that is not year, value or month" (199–203) — i.e. the other aggregates — so each
`(entity, other-aggregate)` combination is its own one-row group and `shift(1).over(...)` is null.
The re-execution reproduces the audited output character for character: null for all four rows with
two aggregations, `50.0`/`30.0` for the year rows with one.
**Why this band:** HIGH retained: "a configuration field or an aggregate function skipped in a way the
run's outcome does not reflect". Not CRITICAL: no existing row is destroyed and the stored measure is
empty rather than wrong.
**Recommendation:** executable. Threading the aggregation aliases (or the declared `groupby`) from
`calculate_aggregations` into `_calculate_yoy` and using them as `shift_group_cols` removes the defect;
the fallback clause for a frame with no discoverable entity is sound. Side effect worth knowing:
`docs/03-processing/processing-api.md` 182 asserts the per-entity discovery unconditionally, so the
document is currently true only for the one-aggregation case and becomes true for both once this lands.
**Verify target:** new test needed: `test_group_less_yoy_is_not_fragmented_by_a_second_aggregate`.
**Related:** DP-202, DP-212.

### DP-204 — [HIGH] — CONFIRMED (remediation consequence corrected)

**Anchor:** `src/mkobi/data/processing/filter_transforms.py::_apply_filters` — resolves (16).
Secondary `workers/data_worker.py::_process_csv_file_async._run_with_transaction` resolves (732, nested
inside `_process_csv_file_async` at 663). Disambiguator `"skipping filter"` occurs inside the primary
(46).
**Checked:** static + classifier probe (Appendix C).
**Problem re-derived:** a configured filter whose column is absent from the frame is a warning and a
`continue` (45–47). The filter list reaches this function through
`transformations.py::apply_transformations` (110–113), which the worker calls with
`filters=config.filters` (`data_worker.py` 888–893); nothing catches or re-raises a skip. The run then
stores aggregates (958) and writes the completion sentence
`"Processing completed successfully: {stored_rows} rows processed"` (971 via
`_compose_completion_message`, 974). The durable `detail` is only ever populated from an
`AppException.detail` (1068, 1195), and the validation-warning summary is composed from
`DataValidator`, which has no view of processing filters. The shipped test at
`tests/test_data_transformations.py` 375–379 pins the skip. **Corrected:** the Fix's clause "raise a
ValueError naming the column, so the run fails with VALIDATION_ERROR" does not hold as written — the
probe shows `ValueError("Filter column 'env' not found in DataFrame")` classifies as
`PROCESSING_FAILED` with the durable sentence `"Processing failed"`, because neither
`_run_with_transaction` nor `_map_processing_error_to_code` maps a bare filter `ValueError` to
`VALIDATION_ERROR`. Left uncorrected, the recommendation would remove the data defect and reproduce
`DP-208`'s diagnostics defect. The defect, its band and its remediation direction are unaffected.
**Why this band:** HIGH retained: "a configuration field ... skipped in a way the run's outcome does
not reflect: the operator is told the run succeeded and the result is missing something the
configuration asked for". Not MEDIUM: the stored rows are the ones the configuration excluded.
**Recommendation:** executable after the correction — raise
`AppException(ErrorCode.VALIDATION_ERROR, detail=...)` naming the column (or add an explicit arm to the
classifier). The blocking test above must change in the same commit and does not by itself prove the
behaviour is intended.
**Verify target:** new test needed: `test_configured_filter_on_absent_column_fails_the_run`.
**Related:** DP-202, DP-208, DP-209.

### DP-205 — [MEDIUM] — CONFIRMED

**Anchor:** `src/mkobi/data/storage/manager.py::_canonicalize_dim_scalar` — resolves (67).
Secondary `services/aggregation_service.py::_coerce_dim_value` resolves (52). Disambiguator
`"isinstance(value, (int, float, bool))"` occurs inside the primary (109).
**Checked:** ran — re-executed here (Appendix C).
**Problem re-derived:** the canonical rule for a finite scalar is `str(value)` (109–110), so `1` stores
`"1"` and `1.0` stores `"1.0"`; `_coerce_dim_value` deliberately preserves the native type one layer
above (80–81), so no layer normalises the pair. The re-execution reproduces the audited result
(`{'region': '1'}` versus `{'region': '1.0'}`, value-equal, identity-unequal). The identity is
the `(dashboard_id, graph_id, dims::text)` conflict target (`_canonicalize_dims` docstring, 67–104), so
an `APPEND` after a dtype change inserts a second row for one category.
**Why this band:** MEDIUM retained, by effect: one category split into two served rows, with no marker
that it happened. Not CRITICAL: accumulation requires the input's own numeric spelling to change
between uploads, so the same bytes twice do not diverge. Not LOW: the stored result carries two rows for
one category.
**Recommendation:** executable. Normalising a finite number to one dtype-independent representation in
`_canonicalize_dim_scalar` **and** stating it in the docstring is a contained change; the same rule must
be applied (or explicitly ruled out) in `_coerce_dim_value`, whose docstring currently justifies keeping
the native type. Rollout: this changes stored identities, so a migration/backfill question for existing
rows belongs to phase 14 and any fixture storing both spellings as separate categories must be
re-derived.
**Verify target:** new test needed: `test_int_and_float_dimension_values_share_one_identity`.
**Related:** DP-202, DP-206.

### DP-206 — [MEDIUM] — CONFIRMED

**Anchor:** `src/mkobi/workers/data_worker.py::_store_aggregates` — resolves (1259). Disambiguator
`"get_distinct_dim_values"` occurs inside it (1464).
**Checked:** static.
**Problem re-derived:** the `APPEND` branch rebuilds the option list from
`get_distinct_dim_values(..., limit=get_config().data.max_filter_dim_values)` (1463–1473;
`data/storage/manager.py` 390–448 applies the cap per key, `ORDER BY ... LIMIT`, and
`config.py` 1378–1380 defaults the cap to 10 000); the overwrite branch rebuilds it from `records`
(1474–1475), which is every distinct value of the recalculation and is never capped. After
`save_aggregates(clear_old=True)` the stored set **is** `records`, so the two branches read the same
rows through different bounds — one contract, two implementations. The divergence is therefore bounded
by cardinality, exactly as the report states.
**Why this band:** MEDIUM retained: "a bounded resource or operability gap ... consulted in one process
only", here by one write mode only. Not HIGH: the aggregate rows are correct in both modes.
**Recommendation:** executable. Routing both modes through the bounded DISTINCT read is legitimate
because the overwrite rows are already written when the list is rebuilt (1435–1479), so the same
`SELECT DISTINCT` serves both; the alternative (fail the overwrite when the bound is exceeded) is a
different product decision, not a wider blast radius.
**Verify target:** new test needed: `test_filter_value_list_is_identical_for_both_write_modes`.
**Related:** DP-207, DP-205.

### DP-207 — [LOW] — CONFIRMED

**Anchor:** `src/mkobi/workers/data_worker.py::_store_aggregates` — resolves (1259). Disambiguator
`"if filter_names:"` occurs inside it (1451).
**Checked:** static.
**Problem re-derived:** `clear_dashboard_values` is inside the guard (1451–1454), so a dashboard with no
filters skips both the clear and the rebuild. The read serves values by name only
(`db/repositories/dashboard_filter_values_repo.py::get_filter_values`, 30–70 filters on
`dashboard_id` + `filter_name`) with no cross-check against the dashboard's current filters, so a later
filter re-created under the same name serves the previous field's values. The documentation claim the
report cites resolves: `docs/03-processing/processing-api.md` 138–140 says both tables are rebuilt from
scratch under `OVERWRITE`.
**Why this band:** LOW retained, per the rubric's documentation/observability-drift clause: nothing
misbehaves while the dashboard has no filters, and the ordinary remove-one/keep-one sequence still
clears the whole dashboard. Recorded tension: the surfacing path (delete filter → upload → recreate the
same name) is a plausible operator sequence that then offers values absent from the served data; the
auditor's LOW is accepted because the stale rows are invisible until that reuse.
**Recommendation:** executable and one line: move `clear_dashboard_values` above the guard so the clear
is unconditional and only the rebuild stays conditional. No contract change; the shipped overwrite test
that asserts filter values are rebuilt must stay green.
**Verify target:** new test needed: `test_upload_to_dashboard_without_filters_clears_stale_filter_values`.
**Related:** DP-206.

### DP-208 — [MEDIUM] — CONFIRMED

**Anchor:** `src/mkobi/workers/data_worker.py::_process_csv_file_async._run_with_transaction` —
resolves (732, nested in 663). Secondary `::_map_processing_error_to_code` resolves (72). Disambiguator
`"Failed to cast column"` occurs inside the primary (815).
**Checked:** ran — re-executed here (Appendix C).
**Problem re-derived:** the cast loop catches per column and warns (789–815), so the frame keeps its
original dtype; `DataValidator._validate_column_types` appends **warnings** for every mismatch and never
an error (`data/loaders/validator.py` 138–186), so `is_valid` stays true. Aggregation then raises a
Polars error with no `ErrorCode`; the re-execution confirms the class
(`InvalidOperationError`), the classification (`PROCESSING_FAILED`), the durable sentence
(`"Processing failed"`) and the absence of a `detail` attribute. The failure path writes exactly that
(1061–1069, 1188–1196).
**Why this band:** MEDIUM retained: a bounded operability gap — the run fails cleanly, previous rows
survive, the operator log has the cause, and only the client-visible message is empty.
**Recommendation:** executable: raise `AppException(ErrorCode.VALIDATION_ERROR, detail=...)` naming the
column and declared type from the cast loop; the durable `detail` path already persists an
`AppException.detail` (1068). The second degradation site (`DataValidator`'s warning-only type check)
should be left as a warning only if the cast loop becomes the refusal — otherwise the same warning-class
check reappears for a column the cast loop does not own.
**Verify target:** new test needed: `test_declared_type_cast_failure_names_the_column`.
**Related:** DP-204, DP-209.

### DP-209 — [MEDIUM] — CONFIRMED

**Anchor:** `src/mkobi/workers/data_worker.py::_map_processing_error_to_code` — resolves (72).
Secondary `api/routes/upload.py::_handle_value_error` resolves (57). Disambiguator
`"error_msg = str(error).lower()"` occurs inside the primary (121).
**Checked:** ran (worker side) + static (accepting side; the module cannot be imported on this host —
`ImportError: failed to find libmagic`, reproduced).
**Problem re-derived:** both sites classify by code first and then fall back to their own substring
table. The worker table maps `"size"` to `FILE_TOO_LARGE` and `"encoding"` to
`FILE_PROCESSING_ERROR` (128–141); the accepting-path table maps `"size"/"exceeds"/"max"` to
`FILE_TOO_LARGE` and `"limit"` to `RATE_LIMIT_EXCEEDED`, defaulting to `VALIDATION_ERROR` (93–122). The
re-execution reproduces the audited worker outputs exactly; the accepting-path table is read, not run.
Candidate texts therefore get different classes per process: `"Operation limit exceeded on the reader"`
is `PROCESSING_FAILED` in the worker and `RATE_LIMIT_EXCEEDED` in the accepting path, and the two
defaults differ (`PROCESSING_FAILED` versus `VALIDATION_ERROR`).
**Why this band:** MEDIUM retained. Recorded tension: the rubric's HIGH clause names the mechanism
("a failure class that re-routes when an underlying library's message changes"), while the same
rubric's instruction is to grade by effect and rate what is true now; no stored aggregate depends on
the class and no re-route was observed to have changed a result. The auditor's reading is accepted; no
re-grade.
**Recommendation:** executable: raise typed `AppException`s (or one error-class factory) at the points
that produce the exception and have both sites consume the type only, keeping one shared mapping. The
blast radius is the client-facing copy in `shared/api/errorMessages.ts` and any operator triage by
`error_code`; no schema or contract change.
**Verify target:** new test needed: `test_one_failure_class_maps_to_the_same_code_on_both_paths`.
**Related:** DP-208, DP-201.

### DP-210 — [LOW] — CONFIRMED

**Anchor:** `docs/11-guides/create-dashboard.md::"Name of the column containing dates for YoY
calculations"` — resolves (277). Secondary token `"Timezone for date operations"` resolves (278).
Disambiguator occurs inside the primary.
**Checked:** static + reader scan.
**Problem re-derived:** the guide presents both keys as effective (274–278), repeats the claim in a
closing sentence (543) and in two example payloads (534–536, 551–553). A scan of `src/` finds no reader
of either settings key: the only occurrences are the model's field declarations
(`models/types.py` 399–400), the model's own docstring saying they are read by nothing (363–367), and
JSON-schema example payloads (`models/processing_configs.py` 21–22, 49–50; `db/seeders/test_media_dash.py`
41). The `timezone` hits in `utils/time_utils.py` are an unrelated constructor parameter. YoY reads
`yoy_config.year_column`, not `date_column`.
**Why this band:** LOW retained: documentation drift with no runtime consequence — the keys are accepted
and stored and nothing misbehaves; the operator's stated intent simply does not happen.
**Recommendation:** executable and documentation-side (`DOC-UPDATE`): mark `loader`, `date_column` and
`timezone` as accepted-but-inert in the guide and point YoY at `yoy_config.year_column`. The alternative
in the Fix (read them in `_run_with_transaction`) is a product decision, not required to close the
finding. Seam: this primary anchor lies outside the input's declared Scope, which names only
`docs/03-processing/` (`VAL-05-004`).
**Verify target:** new test needed:
`test_documented_processing_keys_are_the_ones_the_worker_reads`.
**Related:** DP-211, DP-203.

### DP-211 — [LOW] — CONFIRMED

**Anchor:** `docs/11-guides/create-dashboard.md::"expression"` — resolves (568; the token is not unique
in the file, but the referenced line is the computed-field example). Secondary
`src/mkobi/models/transformation_configs.py::CustomMetricConfig` resolves (106).
**Checked:** static + model probe (Appendix C).
**Problem re-derived:** `CustomMetricConfig` requires `name` and `expr` (106–110) and does not forbid
extras, so the documented `{"name": ..., "expression": ...}` drops `expression` silently and fails on
the missing `expr`. The probe on `ProcessingSettingsModel` reproduces the error location
`('computed_fields', 0, 'expr')` with type `missing`, which is what FastAPI renders as a `422` body
through `ProcessingConfigUpdate.settings` (`models/processing_configs.py` 36–40). The same mismatch
exists in `TransformationConfig`'s own JSON example, which writes `"formula"`
(`transformation_configs.py` 137) while the model declares `expr`.
**Why this band:** LOW retained: the mistake fails closed at the request boundary and cannot reach a
stored configuration.
**Recommendation:** executable and documentation-side (`DOC-UPDATE`): change the example to `expr`, fix
the `TransformationConfig` example, and add a documentation check that every settings example validates
against `ProcessingSettingsModel`. Seam: same out-of-scope primary as `DP-210` (`VAL-05-004`).
**Verify target:** new test needed:
`test_documented_processing_examples_validate_against_the_settings_model`.
**Related:** DP-210, DP-204.

### DP-212 — [MEDIUM] — CONFIRMED

**Anchor:** `src/mkobi/services/aggregation_service.py::AggregationService.aggregate_for_dashboard` —
resolves (98). Secondary `workers/data_worker.py::_store_aggregates` resolves (1259). Disambiguator
`alias(f"{m}_{agg_name}")` occurs inside the primary (155).
**Checked:** static.
**Problem re-derived:** the stored measure key is `f"{m}_{agg_name}"` where `agg_name` comes from the
dashboard-level `metric_agg` (122, 155). `APPEND` writes through `_bulk_upsert`
(`data/storage/manager.py` 292–296, 519–537) whose conflict action sets **only** `metrics` on the rows
whose dimension keys the new upload covers (335–343); every other row of the same graph is untouched.
`metric_agg` is read from the dashboard's stored settings at run time (`data_worker.py` 1385–1387), so a
configuration change between two appends leaves `revenue_sum` rows beside `revenue_mean` rows under one
`graph_id`. The client resolves a single measure name —
`frontend/.../chartStates.ts::resolveMeasureColumn` returns `metrics[0]` (87–89) — so the rows keyed by
the other name are served as gaps.
**Why this band:** MEDIUM retained. Not CRITICAL: the mixture requires a configuration change between
two `APPEND` uploads and the rows are not "two inputs" of one completed run. Not LOW: the served chart
then drops the rows bearing the other name.
**Recommendation:** executable in two directions, neither trivial: include the aggregation function in
the row identity (a schema/index change, phase 14's artefact class) or treat a `metric_agg` change as an
overwrite-class change in `_store_aggregates` and clear the dashboard's rows first. The report names
both without choosing; that is acceptable here because the report also states what a warning alone
cannot achieve. Ordering agrees with the input: DP-202 first, so the invalidation rule does not fire on
a coarser frame.
**Verify target:** new test needed: `test_append_after_metric_agg_change_does_not_mix_measure_names`.
**Related:** DP-206, DP-203, DP-202.

## Validation-Level Findings

Defects in the audit output, graded on the phase-99 scale (effect and blast radius of the report) and
kept in a separate table from the audited `DP` bands, because the two would otherwise share one
`Severity` column carrying two scales. The prefix continues the existing phase-05 validation range:
`VAL-05-001` and `VAL-05-002` are cited in `docs/SPEC.md` row 3.31, so this pass starts at
`VAL-05-003` rather than re-minting a number.

| ID | Severity | Anchor | Title |
|---|---|---|---|
| VAL-05-003 | MEDIUM | `.ai/audit/05-data-pipeline/findings.md::"Cross-phase conflicts"` | One residue is filed by three phases under two bands, and the report's cross-phase note names neither rival |
| VAL-05-004 | LOW | `.ai/audit/05-data-pipeline/findings.md::"the processing docs under"` | Two findings' primary anchors lie outside the report's own declared Scope |
| VAL-05-005 | LOW | `.ai/audit/05-data-pipeline/findings.md::"so the run fails with"` | DP-204's remediation promises a failure class the proposed change cannot produce |
| VAL-05-006 | LOW | `.ai/audit/05-data-pipeline/findings.md::"Finding-ID namespace disclosure"` | Identifier provenance is 29 of 30 reproducible; `DP-111` is cited nowhere |
| VAL-05-007 | LOW | `.ai/audit/05-data-pipeline/findings.md::"## Fix Order"` | Three sections the phase's Report Output requires are absent |
| VAL-05-008 | LOW | `src/mkobi/models/types.py::ProcessingSettingsModel` | The settings model's docstring states a key count the class does not have |

### VAL-05-003 — [MEDIUM] One residue is filed by three phases under two bands

**Anchor:** `.ai/audit/05-data-pipeline/findings.md::"Cross-phase conflicts"` — resolves.
**Problem:** `DP-201`, phase 01's `TOPO-203` (MEDIUM, "A committed `QUEUED` upload has no reclaimer when
its broker job is lost") and phase 06's `ART-202` (HIGH, "A committed `QUEUED` row whose input never
materialises is neither reclaimed nor detected") are one root cause: the same anchors
(`services/file_processing.py::process_upload_with_session`, the two sweeps), the same false code
comment and the same fix; the shipped test that pins the no-age-sweep contract is named by `ART-202`
and missing from `DP-201`. Phase 06's own Scope Boundaries assign the class away:
"Side effects spanning a record and the file it names, written by different processes, are 05's", so
`ART-202` is filed outside 06's own written boundary. Phase 01's boundary excludes "the ingestion and
aggregation pipeline the submitted work enters (05)", so `TOPO-203` overlaps a surface 01 disclaims too,
although its angle (a broker job lost) is process-architectural — and phase 01's own validated report
already assigns the ownership: "TOPO-203's pipeline effects are phase 05's", while concluding "No
contested claim across the set". Bands disagree across the set: phase 01
reviewed HIGH and chose MEDIUM; phases 05 and 06 chose HIGH. Phase 05's cross-phase paragraph compares
only against phase 03 and concludes "DP-201 is a reclamation-coverage claim ... and not a transaction or
lock claim (03)"; neither of the two existing filings appears in that paragraph, and its "Conflicting
evidence: none" is therefore true only inside this phase.
**Impact:** the roadmap carries one defect up to three times, two of them at different bands, and no
reader can tell which band governs. Phase 01's report is already validated, so its band is not this
run's to change.
**Disposition of the audited finding:** `DP-201` remains confirmed at HIGH — phase 05 is the phase whose
declared blocks (2, 3, 10) own the reclamation set. No identifier is renumbered and no sibling report is
edited.
**Fix:** one cross-phase consolidation pass should (a) keep `DP-201` as the owning filing, (b) re-file
`ART-202` as a reference to it (its phase disclaims the class), and (c) record a band ruling for
`TOPO-203` when phase 01 is next revised. Until then, `DP-201`'s cross-phase note must name both
filings, and its Fix must name the shipped blocking test
(`tests/test_processing_logs.py::test_marker_shares_the_horizon_and_sweeps_only_its_own_status`) as
`ART-202` already does.
**Verify:** not applicable (audit-output defect).

### VAL-05-004 — [LOW] Two findings' primary anchors lie outside the report's own declared Scope

**Anchor:** `.ai/audit/05-data-pipeline/findings.md::"the processing docs under"` — resolves.
**Problem:** the Scope declares "the processing docs under `docs/03-processing/`"; `DP-210` and `DP-211`
anchor on `docs/11-guides/create-dashboard.md` (277–278, 568), which the Scope never names. The report's
own cross-phase paragraph half-admits this ("the corrected text lives in `docs/11-guides`, so the doc
owner may prefer to file the edit there"). Under the phase-99 seam rule a finding filed outside the
input's declared scope is a defect in the input report.
**Impact:** the phase's declared surface and its examined surface disagree; a later phase cannot tell
from the Scope why a guide is in scope, and the two findings look unowned.
**Fix:** add `docs/11-guides/create-dashboard.md` to the Scope's `Examined:` list, or state the rule that
a guide asserting stored-processing-settings behaviour is in scope. Do not move the findings; they are
correctly filed in the phase whose block 6 (configuration reach) produced them.
**Verify:** not applicable (audit-output defect).

### VAL-05-005 — [LOW] DP-204's remediation promises a failure class it cannot produce

**Anchor:** `.ai/audit/05-data-pipeline/findings.md::"so the run fails with"` — resolves.
**Problem:** the Fix says "raise (a `ValueError` naming the column, so the run fails with
`VALIDATION_ERROR`)". Re-derived: a bare `ValueError` from `_apply_filters` is not wrapped by
`_run_with_transaction`, and neither classifier has an arm for it, so the probe returns
`PROCESSING_FAILED` with the durable sentence `"Processing failed"` (Appendix C). The change as written
would remove the data defect and reproduce the diagnostics defect `DP-208` and `DP-209` report.
**Impact:** an implementer following the Fix gets an unclassified failure and a second remediation pass;
the finding itself and its band are unaffected.
**Fix:** state the typed form — `AppException(ErrorCode.VALIDATION_ERROR, detail=...)` naming the
column — or add the message arm to `_map_processing_error_to_code` and say so.
**Verify:** not applicable (audit-output defect).

### VAL-05-006 — [LOW] Identifier provenance is 29 of 30 reproducible

**Anchor:** `.ai/audit/05-data-pipeline/findings.md::"Finding-ID namespace disclosure"` — resolves.
**Problem:** the note states that `DP-001 … DP-019` and `DP-101 … DP-111` are occupied and "their
identifiers are cited from `docs/SPEC.md`, `docs/03-processing/processing-api.md`,
`src/mkobi/workers/data_worker.py` and the test suite". Re-derived against the working tree: every
identifier in `DP-001 … DP-019` and `DP-101 … DP-110` has at least one citation outside `.ai/`, but
`DP-111` has none — a tree-wide search outside `.ai/` returns no hit. The load-bearing half of the note
is fully reproducible: no `DP-2xx` identifier exists anywhere outside `.ai/audit/`, so the mint starting
at `DP-201` collides with nothing.
**Impact:** none on the namespace or the rulings; the over-broad sentence is the defect.
**Fix:** restate the provenance to what reproduces (a range citation for `DP-001 … DP-019` and
`DP-101 … DP-110`), and either locate `DP-111` or drop it.
**Verify:** not applicable (audit-output defect).

### VAL-05-007 — [LOW] Three required sections are absent

**Anchor:** `.ai/audit/05-data-pipeline/findings.md::"## Fix Order"` — resolves.
**Problem:** the phase's Report Output requires "front matter, summary, findings, distribution,
cross-finding analysis, roadmap, rollout safety, appendices". The report carries Summary, Scope,
Findings, Distribution, Fix Order and Appendices. Cross-finding analysis, roadmap and rollout safety
exist only as bullets inside `Fix Order` ("Dependencies", "Merge candidates", "Conflicting evidence",
"Cross-phase conflicts", "Rollout risk"). The substance is present; the mandated headings are not, so a
reader scanning for them finds nothing. Sibling reports 01 and 03 carry the sections; 06 and 08 omit
them the same way, so this is a family-wide shape drift, recorded here and not repaired.
**Impact:** none on any finding; discoverability only.
**Fix:** add the three sections (or rename `Fix Order`'s bullets into them) at the owning tooling pass;
do not restructure from inside this validation.
**Verify:** not applicable (audit-output defect).

### VAL-05-008 — [LOW] The settings model's docstring states a key count the class does not have

**Anchor:** `src/mkobi/models/types.py::ProcessingSettingsModel` — resolves (347); the docstring's
"declares all **nineteen** keys" is at 350.
**Problem:** discovered while re-deriving `DP-210`/`DP-211`. The class declares **22** fields (probe in
Appendix C) and `docs/SPEC.md` row 3.31 says "declares twenty-two keys". The docstring says nineteen.
This is the class of defect phase 05 exists to find — a comment contradicting the executing path — and
it was surfaced by validation, not filed by the audit.
**Impact:** low: no behaviour changes; the next reader deciding whether a key is declared is misled by
the count, and `DP-210`'s "read by nothing" list is the very sentence this docstring qualifies.
**Fix:** correct the count (or drop it and keep the two lists, which are accurate), in whichever task
already touches `ProcessingSettingsModel`.
**Verify:** not applicable (documentation defect).

## Cross-Finding Analysis

Two structures hold on re-derivation and the report's clusters are accurate. **The configured contract
is treated as a hint** — `DP-202` (a declared dimension absent from the frame is intersected away),
`DP-203` (the YoY entity is whatever columns are left over), `DP-204` (a declared filter column absent
from the frame is skipped) and `DP-208` (a declared type that will not cast is warned) are four
consequences of one asymmetry: computed fields validate their identifiers at parse time
(`formula_parser._validate_columns_known`, `DP-107`), and nothing else does. Four of the twelve findings
close when that one rule is applied at the four remaining boundaries. **What a write mode may leave in
place has no single owner** — `DP-202` (overwrite deletes the finer rows), `DP-206` (append and overwrite
build the option list from different bounds), `DP-207` (the clear is guarded) and `DP-212` (append leaves
rows under the old measure name) are the delete/upsert/rebuild triple viewed from four sides. The
report's ordering (`DP-202` before `DP-212`; `DP-206` with `DP-207`) is right: the invalidation rule
must exist before the append rule can depend on it.

Two compounding pairs are real. `DP-202` + `DP-212` mean one chart can be made inconsistent by either a
changed dimension **or** a changed aggregation, and neither is visible in the run's outcome — a fix that
closes only one leaves the other reachable by the next configuration edit. `DP-208` + `DP-209` mean the
one failure a bad declaration produces (`DP-208`) is exactly the failure the classifier cannot name
(`DP-209`), so fixing the cast without the mapping yields a typed refusal the client still renders as
"Processing failed".

`DP-203` partially invalidates a documented remediation: `docs/SPEC.md` row 3.31 states that the
group-less YoY now "compares each entity against its own previous period", which is true only with one
configured aggregation. The claim is not false where it was written, but it is now conditional, and
`docs/03-processing/processing-api.md` 182 states it unconditionally. `DP-205` and `DP-203` are both
consequences of earlier remediations — the canonical-form rule (`DP-003`/`DP-103`) and the group-less
discovery (`DP-009`) — which is why their fixes must correct the remediation rather than add beside it:
`DP-205` has to touch both canonicalisers, and `DP-203` has to stop inferring an entity from what is
left over.

No two audited findings contradict each other. The report's "Conflicting evidence: none" is correct
inside the phase; its "Cross-phase conflicts" paragraph is not (see `VAL-05-003`).

## Roadmap

1. **Now — the four HIGH findings, in this order.** `DP-204` with the corrected typed refusal: smallest
   change, one shipped test to flip, and it stops excluded rows being stored. `DP-201` next (the
   compensation limb, the false accepting-path comment and the `file-cleanup.md` row), because its
   duplicate cluster (`VAL-05-003`) delays the most the longer it waits. Then `DP-202`, the widest
   rollout. Then `DP-203`.
2. **Then — the write-mode cluster.** `DP-202` must precede `DP-212`. `DP-206` and `DP-207` land
   together (same block, one shape of change: move the clear out, route both rebuilds through the bounded
   read).
3. **Then — identity.** `DP-205`, gated on phase 14 for any backfill of stored identities.
4. **Then — classification.** `DP-209` before `DP-208`, so the cast refusal has a class to raise.
5. **Any time — documentation.** `DP-210`, `DP-211`, and `VAL-05-008`'s docstring.

## Rollout Safety

- **DP-201:** the change alters what a failed enqueue leaves behind; the admission tests that assert
  `QUEUED` on success must stay green, and the sweep's shipped contract test must stay green unless the
  new selection is evidence-based. No schema change is permitted by the recorded ruling.
- **DP-202:** turns a currently-successful upload into a failed run for any dashboard whose graph
  declares a dimension the file lacks — intended, and it must be announced, because the first upload
  after deploy can now fail where it used to "succeed". The existing aggregation and worker tests must
  be re-derived for the full-column case and kept green.
- **DP-203:** no contract change; the derived column becomes non-null where it was null. A stored
  aggregate is not corrected retroactively — the chart stays empty until the next upload.
- **DP-204:** flips `tests/test_data_transformations.py::TestApplyFilters::test_filter_missing_column_skipped`
  in the same commit; it is a remediation blocker, not evidence the behaviour is intended.
- **DP-205:** changes stored identities. Any fixture that stores both `1` and `1.0` as separate
  categories must be re-derived, and existing rows need a backfill decision (phase 14).
- **DP-206 / DP-207:** an operator can see option lists shrink after deploy on a dashboard whose
  cardinality exceeds the cap — that is the cap doing its job. The overwrite path starts failing (or
  truncating) where it previously wrote everything.
- **DP-208 / DP-209:** a declared-but-uncastable column becomes a refused run with a named column; the
  client copy for the class changes. No stored data is touched.
- **DP-210 / DP-211:** documentation only; no runtime effect.

## Warnings

- **Architectural:** four findings share one root — a stored configuration is not treated as a contract
  by the reader (`DP-202`, `DP-203`, `DP-204`, `DP-208`). Fixing them one by one leaves the next
  boundary (rename targets, `required_columns`, `sort_by`) to be found the same way; one shared
  "validate the settings against the frame's namespace" step would close the family.
- **Architectural:** "what an `APPEND` may leave in place" is decided in three places (`save_aggregates`,
  the filter-value rebuild, the measure naming) with no single owner; `DP-202`, `DP-206`, `DP-207` and
  `DP-212` are the four ways that shows.
- **Reliability:** the same residue is filed three times across the set (`VAL-05-003`); consolidation
  costs more the later it happens, because phase 01's report is already validated at a different band.
- **Maintainability:** the canonicalisation rule is split across two modules by design and the split is
  what let `DP-205` exist — `_coerce_dim_value` preserves the native type while
  `_canonicalize_dim_scalar` stringifies it, and neither owns dtype stability.
- **Documentation:** the guide promises two settings that do nothing (`DP-210`), its computed-field
  example uses a key the boundary rejects (`DP-211`), `processing-api.md` 182 states a YoY property that
  holds for one configuration (`DP-203`), and the settings model's docstring miscounts its own keys
  (`VAL-05-008`). Each is an independent future misreading.
- **Cross-phase:** `DP-212`'s stored mixture is read by phase 16 (`CHT-011` resolves one measure per
  chart); the finding is the stored mixture, not the presentation contract, and both must land without
  contradicting each other. `DP-205`'s backfill belongs to phase 14, and `DP-212`'s identity option would
  too; `DP-201`'s owning filing competes with phase 06's `ART-202` and phase 01's `TOPO-203`, which is
  the only duplicate cluster in the set (`VAL-05-003`). Everything else that touches a sibling is a
  cross-reference, not a duplicate: `DP-208`/`DP-209` are named by phase 08 as consequences inside the
  unit it files (`QLT-008`), and `DP-210`'s unread processing keys are a different surface from phase
  02's unread `CHARTS__*` settings (`CFG-205`).

## Required Fixes

1. Correct the cross-phase paragraph in `DP-201` and consolidate the three filings (`VAL-05-003`); do not
   renumber, do not edit the already-validated phase 01 report.
2. Restate `DP-204`'s remediation to the typed refusal (`VAL-05-005`).
3. Add `docs/11-guides/create-dashboard.md` to the input's Scope (`VAL-05-004`) and restate the
   identifier provenance to what reproduces (`VAL-05-006`).
4. Restore the three mandated sections in the next revision of the input report (`VAL-05-007`).
5. Correct the `ProcessingSettingsModel` docstring count (`VAL-05-008`); this is a system edit owned by
   whichever task already touches that model, never made by this report.

## Advisory Recommendations

- Add one namespace-validation step at the settings boundary — "every declared dimension, metric, filter
  column and rename target exists in the frame" — so `DP-202`, `DP-204` and `DP-208` cannot regress
  independently and `DP-203`'s discovery stops depending on what is left over.
- Give the append/overwrite contract one owner (a single function that decides the delete set, the upsert
  set, the measure identity and the option-list rebuild), which is the shape `DP-206`, `DP-207` and
  `DP-212` each argue for separately.
- Add the two documentation checks the findings propose (every settings example validates against
  `ProcessingSettingsModel`; every documented key is read by `src/`) to the documentation gate rather
  than to the audit, so `DP-210` and `DP-211` are caught at the edit.
- Carry the `DP-201` residue under its recorded residual identifier (`R-04-4`) in the roadmap so the
  roadmap and `docs/SPEC.md` 3.45 speak about one thing.

## Appendices

### Appendix A — Finding-ID namespace ruling

The phase declares `DP-` in its Report Output (`.kilo/commands/audit/phases/05-audit-data-pipeline.md`
143). This run minted `DP-201 … DP-212`. Re-derived provenance for the earlier ranges: each of
`DP-001 … DP-019` and `DP-101 … DP-110` has at least one citation outside `.ai/` — `DP-001`…`DP-019`
chiefly through `docs/SPEC.md` row 3.31 (a range citation), and `DP-101`…`DP-110` through
`docs/03-processing/processing-api.md`, `docs/09-database/schema-processing.md`,
`docs/00-overview/data-flow.md`, `docs/02-dashboards/dashboards-api.md`,
`src/mkobi/workers/data_worker.py`, `src/mkobi/data/storage/manager.py`,
`src/mkobi/services/aggregation_service.py`, `src/mkobi/db/repositories/*` and 13 test modules.
**`DP-111` is cited nowhere outside `.ai/`**
(`VAL-05-006`). A tree-wide search finds **no `DP-2xx` identifier** outside `.ai/audit/`, so the mint does
not collide; phase 08 cites `DP-205`, `DP-208` and `DP-209` as in-set cross-references, which is not a
second namespace.

The compound form is the declared prefix plus the minted integer (`DP-201`), paired with the front
matter's `phase: "05"`; the template enumerates no prefix, so the namespace rests on that pairing. The
sixteen sibling prefixes are `TOPO`, `CFG`, `TXN`, `AUTH`, `DP`, `ART`, `EXT`, `QLT`, `TST`, `OPS`,
`PERF`, `AUTZ`, `FE`, `MIG`, `SEC` and `CHT`; `DP` is used by phase 05 alone, so no namespace is shared.

**Ruling:** the declared namespace is reused and continued at 201; no second namespace is minted. The
in-source `DP-00x`/`DP-1xx` markers in `docs/SPEC.md`, the processing documentation, `src/` and the test
suite are load-bearing remediation provenance and are retained, not retired as drift. `DP-111`'s
unreproducibility is an audit-output defect and is not a reason to renumber or to reserve a different
range. The validation-level namespace continues at `VAL-05-003`, because `VAL-05-001` and `VAL-05-002`
are already cited in `docs/SPEC.md` row 3.31.

### Appendix B — Template contract

The resolving template is `.codex/templates/audit-findings.md`; the phase's declared
`.ai/audit/templates/audit-findings.md` does not exist (`Test-Path` false), the same template-pointer
defect recorded as `VAL-04-005` for phase 04 and not repaired from inside a per-phase run.

**Front matter:** all seven mandated fields are present (`phase`, `phase_name`, `id_prefix`, `mode`,
`report_status`, `severity_taxonomy`, `code_ref`); `code_ref` is `d7ff8516`, which is HEAD; the phase
number, name and prefix agree with the phase file; `severity_taxonomy` points at
`.kilo/commands/audit/phases/05-audit-data-pipeline.md#severity-taxonomy`, which resolves — unlike the
template's own example value.

**Per finding:** all eleven mandated fields (`Anchor`, `Disambiguator`, `Checked`, `Why this band`,
`Problem`, `Repro`, `Impact`, `Root cause`, `Fix`, `Verify`, `Related`) are present for 12/12. Every
`Checked: ran` claim (5) has its output pasted; `DP-201`'s `Checked: static` carries no runtime fence,
consistently. No `:<digits>` locator appears in any locator field; line numbers occur only inside
evidence fences, and every fence spot-checked (13 of them, across `data_worker.py`, `file_processing.py`,
`starter.py`, `enums.py`, `aggregation_service.py`, `aggregate_transforms.py`, `filter_transforms.py`,
`manager.py`, `api/routes/upload.py`, `models/types.py` and the two documents) matches the tree. Anchors:
12/12 primary and 12/12 secondary resolve; 12/12 disambiguators occur inside their primary anchor, with
`DP-211`'s token being non-unique in its documentation primary while the referenced line resolves.
`DP-208`'s nested anchor uses the mandated `enclosing_symbol.nested_name` shape.

**Zone rule:** the resolving template defines no `zone` field, so the phase-99 rule that the zone be the
block title quoted verbatim cannot be adjudicated against it — the same conclusion the phase-04
validation reached.

**Empty state:** not applicable (twelve findings); the reserved string is absent and no padding
paragraph stands in its place.

**Sections:** four of the seven section types the phase's Report Output names are present as headings
(summary, findings, distribution, appendices); three are absent as headings (cross-finding analysis,
roadmap, rollout safety) and survive only as bullets inside `Fix Order` (`VAL-05-007`). `Scope` and
`Fix Order` are additions the template's Fix Order section already anticipates.

**Seam:** one finding group's primary anchors fall outside the input's declared Scope (`VAL-05-004`);
every other anchor and every other cited code path falls inside the declared surfaces. The one frontend
path that appears in the report (`shared/api/errorMessages.ts`, inside `DP-209`'s Impact prose) is
context for a consequence, not a locator, so it is not a seam violation.

### Appendix C — Evidence re-derived

```text
$ uv run python -c "... AggregationService.aggregate_for_dashboard, graph dimensions=['date','region'], then the same frame with 'region' dropped ..."
DP-202 full   : [({'date': '2024-01-01', 'region': 'EU'}, {'revenue_sum': 10.0}), ({'date': '2024-01-02', 'region': 'EU'}, {'revenue_sum': 20.0})]
DP-202 missing: [({'date': '2024-01-02'}, {'revenue_sum': 20.0}), ({'date': '2024-01-01'}, {'revenue_sum': 10.0})]
```
*(supports `DP-202`: records are still produced at the coarser grain, so the worker's skipped-graph guard
cannot fire; the group order differs from the audit's fence, which is Polars' own ordering, not a
behavioural difference)*

```text
$ uv run python -c "... calculate_aggregations(df, groupby=['region','year'], yoy_config={'year_column':'year','value_column':'revenue_sum'}) with two aggregations then one ..."
DP-203 two: [{'region': 'EU', 'year': 2023, 'yoy': None}, {'region': 'EU', 'year': 2024, 'yoy': None}, {'region': 'US', 'year': 2023, 'yoy': None}, {'region': 'US', 'year': 2024, 'yoy': None}]
DP-203 one: [{'region': 'EU', 'year': 2023, 'yoy': None}, {'region': 'EU', 'year': 2024, 'yoy': 50.0}, {'region': 'US', 'year': 2023, 'yoy': None}, {'region': 'US', 'year': 2024, 'yoy': 30.0}]
```
*(supports `DP-203`: the audited output is reproduced character for character, both branches)*

```text
$ uv run python -c "... _canonicalize_dims({'region': 1}) vs {'region': 1.0} ..."
DP-205 int: {'region': '1'} float: {'region': '1.0'} value-equal: True same-text: False
```
*(supports `DP-205`: two spellings of one value are two stored identities)*

```text
$ uv run python -c "... cast a textual column to Float64, then _map_processing_error_to_code / _durable_failure_message ..."
DP-208 class: InvalidOperationError
DP-208 code: PROCESSING_FAILED is PROCESSING_FAILED: True
DP-208 durable: Processing failed | has detail: False
```
*(supports `DP-208`: a library class with no `ErrorCode` becomes the generic class with no detail)*

```text
$ uv run python -c "... _map_processing_error_to_code on three synthetic library-style messages ..."
DP-209 worker: 'Operation limit exceeded on the reader' -> PROCESSING_FAILED
DP-209 worker: 'Column size mismatch during projection' -> FILE_TOO_LARGE
DP-209 worker: "Column 'revenue' encoding is invalid" -> FILE_PROCESSING_ERROR
```
*(supports `DP-209`: the class is a function of the message text; the accepting-path table read at
`api/routes/upload.py` 93–122 maps the same first message to `RATE_LIMIT_EXCEEDED`)*

```text
$ uv run python -c "... classify the ValueError DP-204's Fix proposes to raise ..."
DP-204 proposed-fix code: PROCESSING_FAILED
DP-204 proposed-fix durable: Processing failed
```
*(supports `VAL-05-005`: the proposed refusal does not reach `VALIDATION_ERROR`)*

```text
$ uv run python -c "... ProcessingSettingsModel(**{'computed_fields': [{'name': ..., 'expression': ...}]}) ..."
DP-211 error loc: ('computed_fields', 0, 'expr') | type: missing | msg: Field required
DP-211 class fields: 22
DP-211 field names: ['aggregations', 'column_types', 'computed_fields', 'custom_metrics', 'date_column', 'date_format', 'decimal_separator', 'descending', 'encoding', 'filters', 'groupby', 'limit', 'loader', 'metric_agg', 'metrics', 'renames', 'required_columns', 'separator', 'share_config', 'sort_by', 'timezone', 'yoy_config']
```
*(supports `DP-211`: the documented key is dropped and the error names `expr`; supports `VAL-05-008`:
the class declares 22 fields while its docstring says nineteen)*

```text
$ uv run python -c "import mkobi.api.routes.upload"
import upload FAILED: ImportError failed to find libmagic.  Check your installation
```
*(supports the report's own limitation for `DP-209`'s accepting side; the claim was reproduced here
rather than taken on trust)*

```text
$ rg -n "ProcessingStatus.UPLOADED|ProcessingStatus.PROCESSING," src/mkobi/workers/data_worker.py
504:                ProcessingLog.status == ProcessingStatus.PROCESSING,
521:                        ProcessingLog.status == ProcessingStatus.PROCESSING,
591:                ProcessingLog.status == ProcessingStatus.UPLOADED,
609:                        ProcessingLog.status == ProcessingStatus.UPLOADED,
$ rg -n "status IN" src/mkobi/db/starter.py
789:                    "WHERE status IN (:completed_status, :failed_status) "
```
*(supports `DP-201`: no sweep selects `QUEUED`, and retention deletes terminal rows only — the two
predicates the finding rests on, reproduced in this tree)*

### Appendix D — Coverage ledger and residual footer

| Validation block | Reached | Items re-derived |
|---|---|---|
| 1. Claim re-derived from the executing path | yes | 12/12 findings; 12/12 primary and 12/12 secondary anchors resolved; 12/12 asserted causes tested separately (2 corrected: DP-201, DP-204); 5 `Checked: ran` claims and 1 model probe re-executed, 6/6 reproduce |
| 2. Vacuous-control angle and bindings | yes | 5 controls examined — orphan sweep (exists, runs on the reconciler tick, examines 0 `QUEUED` rows: that is DP-201), stale-`PROCESSING` sweep (exists, 1 status), empty-selection guard (exists, decides, blind to a coarsened graph: DP-202), `DataValidator` type check (exists, produces warnings that never reach `is_valid`: DP-208), shipped filter-skip test (exists, pins the defect: DP-204). Phase 05 binds neither angle by name; the cross-resource angle it binds in its own words is adjudicated at block 11 |
| 3. Grade against the phase rubric | yes | 12 bands; 0 re-graded; 5 tensions recorded (DP-201, DP-205, DP-207, DP-209, DP-212) |
| 4. Which side moves | yes | 10 code-load-bearing; 2 documentation-load-bearing (DP-210, DP-211) |
| 5. Recommendation executable | yes | 12 executable; 1 with a corrected consequence (DP-204, VAL-05-005); 1 constrained by a recorded product ruling (DP-201); 0 unusable |
| 6. Cross-phase conflict, ownership, merge, seam | yes | 15 sibling reports compared (4 validated: 01–04; 11 raw: 06–16); 1 duplicate cluster (DP-201 ↔ TOPO-203 ↔ ART-202, VAL-05-003); 1 seam defect (VAL-05-004); 0 contradictions between audited findings; 5 cross-references recorded (CHT-011, QLT-008, CFG-205, R-04-4/SPEC 3.45, ART-202/TOPO-203) |
| 7. Finding-ID namespace | yes | 12 identifiers minted; 30 earlier identifiers re-derived (19 + 11), 1 unreproducible (DP-111, VAL-05-006); 0 collisions; ruling in Appendix A |
| 8. Shared template contract | yes | 7 front-matter fields; 11 per-finding fields for 12/12; 0 non-resolving locator fields; 1 section-shape defect (VAL-05-007); the resolving template defines no zone field |
| 9. Input rests on its own blocks | yes | 12/12 map to declared blocks (4 → DP-205/203/212; 5 → DP-202/206/207; 6 → DP-204/208/210/211; 2/3/10 → DP-201; 8 → DP-209); 0 findings from an angle the declared blocks do not name; every runtime claim carries its paste and was independently re-executed here |
| 10. Report as artefact | yes | tally 12 = 12 confirmed; identifiers preserved; the `VAL-05-` table is separate from the `DP` table; 6 VAL rows; 0 findings without a verdict |
| 11. Shared angles defined once | yes | the cross-resource side-effect angle is bound by phase 05 in its own words (Purpose, block 3) and carved out to 05 by phase 06; the vacuous-control angle is not bound by phase 05; 0 phases cite an angle no phase defines |

**Not settled in this environment.** No database and no Docker service was reached, so no committed
`processing_logs`, `aggregated_data` or `dashboard_filter_values` row was inspected: `DP-201`, `DP-206`,
`DP-207` and `DP-212` are static proofs from the writers' predicates, and `DP-202`'s overwrite limb (the
delete-then-insert order) is a static proof from `save_aggregates`. The accepting-path classifier in
`DP-209` was read, not run — `mkobi.api.routes.upload` cannot be imported here without libmagic, which is
reproduced rather than assumed. `DP-211`'s exact `422` envelope was reproduced at the model level
(`errors[].loc`), not over HTTP. The SQL behaviour of the `dims::text` conflict target was not exercised
against PostgreSQL, so `DP-205`'s second-row outcome is a proof from the identity rule, not an observed
insert. The shipped tests the findings cite as remediation blockers were read, not executed; the test
tier is Docker-hosted and was not started. The audit's own open question on managed re-publication
remains open. No claim above is recorded as confirmed behaviour beyond the proof stated for it.

