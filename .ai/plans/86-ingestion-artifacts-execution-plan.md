# 86 Ingestion artifacts execution plan

## Header

| Field | Value |
| --- | --- |
| Worktree | `ingestion-artifacts` (`postaudit/ingestion-artifacts`) |
| Revision | 1 (first decomposition of plans 05 and 06) |
| Authoritative sources | [05 data pipeline remediation](postaudit/ingestion-artifacts/05-data-pipeline-remediation-plan.md), [06 file artifacts remediation](postaudit/ingestion-artifacts/06-file-artifacts-remediation-plan.md) |
| Preflight evidence | `.ai/tmp/audit-plan05-preflight.md` (12 blockers), `.ai/tmp/audit-plan06-preflight.md` (7 blockers) |
| Template | `.ai/tasks/templates/task_template.yaml` |
| Integration order | [post-audit README](postaudit/README.md) |

**Scope.** DP-201 through DP-212 (excluding the historical DP-111 provenance row), ART-201, ART-203, ART-204, and the documentation
findings VAL-05-004, VAL-05-005, VAL-05-008, VAL-06-016, VAL-06-017 that are owned here.

**Out of scope.** Plan 10 `OPS-017` multipart spool, plan 11 `PERF-203`/`PERF-204`/`PERF-205`/`PERF-208`, plan 16 `CHT-015`,
plan 14 revisions, plan 08 `QLT-009`/`QLT-010`, plan 09 test-harness ownership. These are consumed as prerequisites or joint gates,
never implemented here. No database migration is authored by this plan: SPEC 3.45 forbids a persisted legacy job id and a new
`processing_logs` column, and ART-203 is satisfiable on existing `ingestion_batches` columns.

**Integration renumbering, 2026-12-14.** When the branch was rebased onto `feat/react` (`00d79b5c`),
the six PA-ING records whose ids collided with the PWF-01 archive receipts (383-404) were renumbered:
`393` -> `455`, `397` -> `456`, `398` -> `457`, `399` -> `458`, `400` -> `459`, `401` -> `460`, and
the research record `398-constrained-shared-staging-volume.md` -> `457-constrained-shared-staging-volume.md`.
Task `455`'s `renumbering_map` records both this remap and the earlier upstream `368-372` -> `397-401`
remap; live references use the `455-460` ids and the accepted archive receipts are unchanged.

## Roadmap

No existing project roadmap covers post-audit remediation, so this plan is the roadmap of record for this worktree. Milestone IDs
are used verbatim by every task's `roadmap_milestone` field.

| Milestone | Sub-block | Finding | Outcome | Blocks |
| --- | --- | --- | --- | --- |
| PA-ING-05 | Typed boundaries | DP-204, DP-208, DP-209 | One domain code per failure class from source through admission and durable detail | B01 |
| PA-ING-05 | YoY grain | DP-203 | Year-over-year entity keys derive from declared group-by keys | B02 |
| PA-ING-05 | Graph preflight | DP-202 | Declared dimensions/metrics must exist post-transform before either write table is cleared | B03 |
| PA-ING-05 | Publication consistency | DP-206, DP-207 | One bounded vocabulary rebuild, cleared unconditionally, in both write modes | B04 |
| PA-ING-05 | Append contract | DP-212 | APPEND refuses an incompatible stored measure-key set before mutation | B05 |
| PA-ING-05 | Dimension identity | DP-205 | Writer and reader share one numeric renderer; no legacy repair is required because no legacy data exists | B06 |
| PA-ING-05 | Legacy delivery | DP-201 (and ART-202, TOPO-203) | Deterministic legacy identity, inspected definite-vs-ambiguous refusal, conditional claim, cohort-gated settlement of missing and terminal jobs | B07 |
| PA-ING-05 | Operator docs | DP-210, DP-211, VAL-05-008 | Inert keys, `expr`, and the miscounted field list corrected; examples validated | B08 |
| PA-ING-06 | Capacity contract | ART-204 (contract half) | `UPLOAD_STORAGE_UNAVAILABLE` published across every tier | B09 |
| PA-ING-06 | Capacity guard | ART-204 (guard half) | One volume guard primitive and a positive reserve setting | B10 |
| PA-ING-06 | Legacy capacity | ART-204 | Legacy uploads refuse above the reserve without leaving a partial | B11 |
| PA-ING-06 | Lock locators | ART-203 (acquire half) | Fixed stripes serialize open/acquire only; per-batch mutex stays non-blocking | B12 |
| PA-ING-06 | Lock lifecycle | ART-203 (retire half) | Bounded retirement and a cursored historical pass, counted on the existing status surface | B13 |
| PA-ING-06 | Managed capacity | ART-204 | Managed members and worker intermediates respect the same reserve and leave no partial | B14 |
| PA-ING-06 | Residence | ART-201, TOPO-201 | Per-user staging under the single configured root, with a non-creating resolver for the sweep | B15, B15b |
| PA-ING-06 | Residence docs | ART-201 | Config consumers, catalog and the fourteen-document claim surface corrected | B16 |
| PA-ING-06 | Operability docs | ART-204, ART-203 | Counters published on the existing component; capacity and lock runbooks written | B17 |
| PA-ING-06 | Joint release | VAL-06-017 | Container and constrained-volume acceptance with plan 10 and plan 11 | B18 |

## Resolved decisions

### Product decisions (locked)

1. **Dimension-less charts.** Preserve today's skip-and-fail. DP-202 validates that every declared dimension and measure exists in
   the transformed frame; an empty declared dimension list is valid for validation. Keep the existing effective grouping, including
   resolved dashboard filter columns. If the effective grouping is empty, skip the chart. Keep the existing worker guard that fails
   the run with `PROCESSING_EMPTY_SELECTION` when **any** configured chart produces no rows, even when another chart produces rows,
   and keep it before aggregates or filter values are cleared.
2. **DP-212.** Refuse APPEND on any measure-key set change: metric add, metric removal, or an aggregation-function change that
   changes emitted keys. Compare each affected chart's distinct stored **per-row** key set, order-insensitive, including rows the append
   would leave untouched, because a union can hide mixed rows. Allow an initial append when the chart has no stored rows. On mismatch
   name the affected charts and fail before changing aggregate rows or filter options, directing the operator to an explicit full
   OVERWRITE from complete inputs. Key order alone is not a change. Exclude the managed `COVERAGE_KEY` from comparison.
3. **DP-201 enqueue classification.** "Refused connect = definite; timeout = ambiguous", decided by whether an enqueue write could
   have reached Redis. A verified pre-write refusal conditionally marks a still-`QUEUED` row `FAILED` and then removes the staged
   file. When a write may have reached Redis (timeout, disconnect, outer-thread timeout) keep both the row and the staged file for
   reconciliation. Settle a missing job only once the original submission can no longer publish. Keep the shipped no-orphan assertion
   but re-point its fixture at a verified pre-write refusal, and add a timeout-after-accept case where the file survives.

### Tech Lead rulings (constraints, not topics for debate)

**DP-201.** Deterministic legacy job id `f"legacy-upload-{task_id}"`; `LEGACY_WORKER_FUNCTION =
"mkobi.workers.data_worker.process_csv_background_sync"` beside `BATCH_WORKER_FUNCTION`. `enqueue_job` gains only an optional `job_id`;
keep its `str` return and its sanitized-`AppException` raise contract, and introduce no RQ timeout keyword literal (a shipped test asserts
its absence from that function's source; the existing one-second socket timeouts are the bound). Classification is inspection-based on a separate seam: `NoSuchJobError` is conclusive absent
(RQ saves the hash and pushes in one `MULTI/EXEC`), a matching identity is present, any broker error is unavailable; `enqueue_processing_job`
owns the derived id and maps absent → definite, present/unavailable → ambiguous, and cancellation/`BaseException` from an outer timeout is
ambiguous. The worker's conditional claim accepts `QUEUED` **and** `UPLOADED` (preserving the direct-call tests) → `PROCESSING`, reusing the
existing `_update_processing_log_status`/`get_session` seam and returning before all three unlink sites on a lost claim. Compensation wins
only on a conditional `UPDATE … WHERE id AND status=QUEUED` returning rowcount 1, after which `final_file_path` (post-move) or `file_path`
(move refusal) is unlinked best-effort. Map the existing `(status, started_at)` index for candidate scans; no persisted job id and no new
column (SPEC 3.45). Cohort boundary is `legacy_delivery_cohort_started_at` (`datetime | None`, default `None` meaning automatic settlement
disabled, alias `UPLOAD__LEGACY_DELIVERY_COHORT_STARTED_AT`); the cohort is evaluated before `get_rq_queue()` so a disabled cohort touches no
broker, and candidates require `started_at >= cohort` and `started_at < now - grace` under a named module grace constant (not
`MANAGED_DELIVERY_GRACE_SECONDS`). Settlement covers missing **and** terminal RQ states. The reconciler settles the row only — it cannot
derive a per-user path — and the file is reclaimed by the existing age sweep. Publish settled/terminal/busy/unsafe counters on the existing
`ReconcilerStatus` and `/health/detailed` component, never through `record_success`'s swept count. Use `SELECT … FOR UPDATE NOWAIT` or a
dedicated finite constant, never `database.lock_timeout_ms` (zero is unbounded). Correct the misleading acceptance comment.

**DP-202.** Empty declared dimension list is valid; resolve declared dimensions, metrics, and filter aliases (when present) against the
post-transform frame; an absent declared field raises `PROCESSING_EMPTY_SELECTION` naming graph and fields before either write table is
cleared; deduplicate after canonical resolution; keep the worker guard. The plan's "managed caller" clause is a no-op — the managed path
shares none of these functions — and that fact is recorded, not implemented.

**DP-203.** Thread the actual group-by columns into `_calculate_yoy`; infer the entity after removing configured time columns; preserve
explicit `group_cols` precedence; cover the group-less case with a second numeric column by excluding produced aggregate columns from
leftover discovery.

**DP-206/207.** Always clear the vocabulary (move the clear outside the `if filter_names` guard) and rebuild from one bounded,
deterministic DISTINCT path in both APPEND and OVERWRITE.

**DP-212.** Reuse `AggregationService._resolve_metric_agg` as the normalizer; add a bounded stored-measure-key read (no unbounded JSONB
scan); re-derive the six `_store_aggregates` tests that pin `mock_session.execute.side_effect` lists.

**DP-205.** One shared numeric renderer used by the writer (`_canonicalize_dim_scalar`) and the reader
(`AggregatedDataRepository._graph_filter_conditions`). Rule: bool → `"True"`/`"False"` independently; int → exact decimal string;
float → `None` when non-finite, `"0"` for signed zero, integer string when integral and within the exactly-representable integer range,
otherwise shortest repr; literal strings unchanged; null semantics unchanged. Re-derive `test_float_values_are_readable`; update the
D-05-E provenance. The legacy-data repair/inventory is a data task with an owner decision for unrecoverable sources, scheduled as an
external/operational task.

**Documentation.** Update the named docs; validate edited JSON examples against the DTO with new guard tests; remove the manually
maintained "nineteen" field count.

**ART-201.** `utils/file_utils.py` cannot import `mkobi.config` at module scope (reproduced import cycle). Use a lazy config import
inside the function(s) or a private root resolver; keep the public helper signature and the seven test fakes working. Validate the user
id as a UUID and enforce containment; provide a non-creating resolver for the cleanup sweep. The new base lives under the single
`UploadSettings.temp_dir` as an owned `users/<uuid>` segment. The validated note that the new root must not sit inside the legacy flat
directory is satisfied by guaranteeing the flat compatibility sweep is strictly non-recursive, skips the owned `users` segment, and
processes regular files only — recorded as a documented, reviewed deviation; no second root is added. Replace the session-wide
`platformdirs` mask in `tests/conftest.py` with an explicit compat-base redirect that never touches host cache; update the seven
fixtures and `test_file_cleanup`. Container acceptance is a joint release gate with plan 10 `OPS-017`.

**ART-203.** Fixed stripe count as a module constant and a stable UUID→stripe mapping in a dedicated owned subdirectory that is never
swept. The locator is held only for open+attempt and for retirement, never across the preparation body. The per-batch mutex is always
tried once non-blocking; on busy, close the descriptor **before** releasing the locator, and the caller's existing bounded wait loop
retries. Retirement runs after durable cleanup completes and the execution context is released: acquire locator, re-verify terminal +
cleanup `COMPLETED` + lease grace, acquire the per-batch mutex non-blocking, close then unlink while holding the locator; a contending
holder wins. Bounded historical pass: offload the scan to a thread, use the existing settings or add explicit internal ones, cursor or
bound it so later entries are not starved, validate UUID regular files only, verify the database before and re-verify under the locator
with a small bound; counters on the existing `ReconcilerStatus`. Update the installer allow-list, batch namespace/recovery tests, and
docs including the coordinated pause/rollback.

**ART-204.** Add `UPLOAD_STORAGE_UNAVAILABLE` (503 + `Retry-After`) through `ErrorCode`, status/title maps, committed OpenAPI,
generated frontend `api.ts`, shared and feature error maps, parity tests, and docs. New setting `min_free_bytes` (positive, env,
conservative default, ops may override) with config catalog/docs regeneration. New volume guard module: available bytes via
`shutil.disk_usage`/`os.statvfs`; a fresh-descriptor permanent lock file that is never swept or unlinked; an in-process guard to preserve
intra-process exclusion; POSIX `fcntl` plus Windows `msvcrt`; async offload for blocking calls; lock order strictly batch → volume.
Legacy route: preflight the declared size before creating a partial, fall back to the per-file ceiling when length is unknown, check each
chunk against available-minus-reserve under the lock, flush before release, map `ENOSPC`/`OSError` to the capacity error, leave no
partial, and declare the 503 response. Managed member: the route must carry `file.size` into the descriptor, preflight
`min(member limit, remaining batch total)`, flush, unlink the `.partial` on every failure, and map `ENOSPC`. Worker intermediates:
preflight with `max_intermediate_bytes`, map allocation failure to the same code/`BatchFailure`, and preserve the previous published
generation. Operability: observed free/required/reserve/refusal counters on the existing component.

**Ownership ruling.** Plan 06 owns ART-204 capacity refusal. Plan 05's clause that plan 11 adds capacity refusal is stale and is
overridden here; plan 05 is recorded as historical and is **not** silently rewritten. Plan 11 `PERF-204` remains the queue-pressure
owner and plan 10 owns spool sizing.

### Preflight blocker dispositions

| Blocker | Disposition | Block |
| --- | --- | --- |
| 05 B-1 ambiguous-enqueue vs shipped no-orphan test | Inspection-based discriminator (`inspect_legacy_delivery`); test re-pointed to a verified pre-write refusal plus a timeout-after-accept case | B07 |
| 05 B-2 RQ timeout keyword literal forbidden | Use the existing one-second socket timeouts; no such literal is introduced | B07 |
| 05 B-3 `QUEUED`-only claim breaks the worker suite | Claim accepts `QUEUED` and `UPLOADED` → `PROCESSING` | B07 |
| 05 B-4 cohort has no mechanism | `legacy_delivery_cohort_started_at`; `None` disables automatic settlement | B07 |
| 05 B-5 writer-only normalization desyncs the reader | One shared renderer in writer and reader; `test_float_values_are_readable` re-derived | B06 |
| 05 B-6 new write-path read breaks six `_store_aggregates` tests | Bounded stored-measure-key read plus test re-derivation | B05 |
| 05 B-7 refusal flips two aggregation-service tests; dimensionless shape undefined | Locked product decision; both tests re-derived | B03 |
| 05 B-8 typed-at-source needs unnamed files and flips pinned tables | `loader.py`, `validate_file`, `validate_mime_type`, filter and cast sites named; classifier tables re-derived | B01 |
| 05 B-9 08 normalizer ordering inverted | Not a dependency: `_resolve_metric_agg` ships today and is reused directly | B05 |
| 05 B-10 editing SPEC 3.45 rewrites history | New SPEC version row; 3.45 untouched; data-flow and schema-processing retracted | B07 |
| 05 B-11 retained artefacts have no ceiling | Stated as a release consideration; ceiling owned by 06 ART-204 | B07, B11 |
| 05 B-12 lock direction half-specified | `SELECT … FOR UPDATE NOWAIT` or a dedicated finite constant; not `database.lock_timeout_ms` (zero is unbounded) | B07 |
| 06 B1 `file_utils` import cycle | Lazy config import / private root resolver; signature preserved | B15 |
| 06 B2 acquisition semantics could split the mutex | Non-blocking per-batch attempt; close before releasing the locator; caller retries | B12 |
| 06 B3 retirement scan has no bounded mechanics | Cursored, thread-offloaded, settings-bound pass; `ReconcilerStatus` counters | B13 |
| 06 B4 no cross-process capacity primitive or scope | New guard module with fresh fd, permanent lock file, in-process guard, batch → volume order | B10 |
| 06 B5 managed member has no declared size; partials leak | Route carries `file.size`; `min(member, remaining batch)` preflight; unlink on every failure | B14 |
| 06 B6 new `ErrorCode` is a cross-tier change | Full contract wiring block before any guard consumes the code | B09 |
| 06 B7 cross-plan capacity ownership conflict | Ownership ruling recorded above; plan 05 left intact | B09 |

## External dependencies and release gates

| ID | Source | Needed by | Nature |
| --- | --- | --- | --- |
| X-1 | Plan 11 `PERF-205` (`asyncio.to_thread` around the legacy sweep) | B15b | Same-symbol collision in `file_cleanup.py`; land first |
| X-2 | Plan 10 `OPS-017` (bounded multipart spool) | B18 | Joint large-upload acceptance; base image has no spool today |
| X-3 | Plan 11 `PERF-208`/`PERF-209` capacity measurements | B18 | Supplies the reserve derivation and overlap evidence |
| X-4 | Plan 16 `CHT-015` filter projection | B03, B04 | Signature owner until 05 lands; do not edit `aggregate_for_dashboard` concurrently |
| X-5 | Plan 14 migration chain | B06 | Consultation only; DP-205 requires no DDL |
| X-6 | Plan 08 `QLT-009` normalizer | B05 | Consultation only; `_resolve_metric_agg` is adopted now |
| X-7 | Plan 09 test-harness ownership | B15b | `tests/conftest.py` compat-base redirect must be coordinated |
| X-8 | Operations reserve decision | B10, B18 | `min_free_bytes` value supplied from the deployment budget |

> **Amendment — `X-7` discharged (Tech Lead, 2026-12-09; batch plan [90 — residence sweep and configuration alignment](./90-residence-sweep-and-config-alignment.md)).** The owner named in the `X-7` row above, plan 09, is consumed: `.ai/plans/postaudit/README.md` records it as consumed, and its absorbing plan was archived at `7617449a` and then deleted at `28ad617c`, so it cannot act. Harness ownership transfers to the Tech Lead and task `283`, and the compat-base redirect shape is accepted under three conditions: (i) the session-wide `platformdirs` module-attribute mask in `tests/conftest.py` may be narrowed to an explicit, per-run compat-base redirect into `TEST_RUN_ROOT`, keeping `_sweep_is_confined` and the staging-root removal refusal intact and never reading or writing host cache; (ii) `tests/conftest.py` is edited exactly once, in 283's commit; (iii) 283 may re-derive the two mask-dependent assertions in `tests/test_container_legacy_upload_residence.py` (delivered by the closed task 318) in the same commit, preserving their intent — the sweep creates nothing and stays inside the configured roots — and only if the redirect cannot keep them true as written. The row above is kept unedited for the record.

> **Amendment — `X-3` and `X-8` are PA-ING-06 acceptance inputs, not task 282 blockers (maintainer approval, 2026-12-11).** The `X-3` and `X-8` rows above are kept unedited, and neither input is waived, discharged or withdrawn: both remain **mandatory inputs to PA-ING-06 milestone acceptance**, whose registry criterion `.ai/roadmap.yaml` PA-ING-06 `accepts_when` states as "Container and constrained-volume acceptance passes with plan 10 and plan 11". `X-3` (plan 11 `PERF-208`/`PERF-209` capacity measurements, supplying the reserve derivation) and `X-8` (the operations reserve decision) stay owned by plan 11's producer and the maintainer respectively. What changes is only where they bind: task 282 is a **behavioural gate that may pass without them** once every one of its own behavioural acceptance criteria is demonstrated — passing 282 accepts neither PA-ING-06 nor the production reserve value, and no criterion of 282 is relaxed by this reading. The trace is three-way and must stay legible from any one end: task 282's `blocked_by` and its 2026-12-11 amendment, the PA-ING-06 registry `accepts_when` criterion quoted above, and rows `X-3`/`X-8` in this table. The live instruments those criteria needed are no longer external and are task prerequisites, not external dependencies: the production acceptance lane (task 367), the spool-occupancy record (task 456), the constrained-volume procedure (task 458) and the live joint-scenario module (task 460).

Release gates:

- **RG-1 (PA-ING-05).** B01–B07 green with PostgreSQL and real Redis/RQ where the acceptance requires it; B08 docs statements agree
  with shipped behaviour.
- **RG-2 (PA-ING-06).** B09–B14 green; B15 lands the residence helper and B15b lands the sweep and harness; B16 regenerates config and
  docs; B17 publishes the counters on `/health/detailed`.
- **RG-3 (joint).** B18 passes only inside the base production path with `OPS-017` landed and plan 11 measurements available. RG-3 is
  not a local completion criterion for any block below B18.

## Dependency-ordered blocks

Risk legend: **L** low, **M** medium, **H** high, **VH** very high.

### B01 — Typed failure vocabulary at the source

| Field | Value |
| --- | --- |
| Goal | Replace text matching with typed domain codes at the known failure sites, and reduce both boundary classifiers to type-first handling with one generic contextual fallback |
| Milestone | PA-ING-05 |
| Tasks | 259, 260 |
| Depends on | — |
| Risk | M |

**Scope.** `data/loaders/loader.py::load_csv` and `_read_csv` (replace the generic `ValueError("Failed to load file …")` with typed
codes for encoding and CSV faults, keeping the existing typed `FILE_TOO_LARGE`/`INVALID_FILE_TYPE` arms);
`services/file_processing.py::validate_file` and `validate_mime_type` (type the not-found, empty, format and size arms and update the
`Raises:` docstring); `data/processing/filter_transforms.py::_apply_filters` (raise `AppException(VALIDATION_ERROR, detail=…)` naming the
column instead of warn-and-continue); the declared-cast loop in `workers/data_worker.py::_run_with_transaction` (refuse a failed declared
cast with column and declared type, and decide the absent-key and `date`-without-`format` branches explicitly);
`services/ingestion_batch_service.py` managed admission arm that currently catches `ValueError` from `validate_file`;
`api/routes/upload.py::_handle_value_error`; `workers/data_worker.py::_map_processing_error_to_code` (keep the lock-timeout arm);
`_FAILURE_MESSAGE_BY_CODE` completeness including `INVALID_FILE_TYPE`.

**Dependencies.** None. This is the smallest change that stops the DP-204/DP-208/DP-209 diagnostics family and the prerequisite the
README gives for plan 08 `QLT-009`.

**Required tests.** `test_configured_filter_on_absent_column_fails_the_run`; `test_declared_type_cast_failure_names_the_column`;
`test_one_failure_class_maps_to_the_same_code_on_both_paths`; re-derivation of `tests/test_data_transformations.py::
TestApplyFilters::test_filter_missing_column_skipped`, `tests/test_upload_error_classification.py` substring rows,
`tests/test_data_worker.py::TestProcessingErrorClassification` size row, and the managed-admission refusal class.

**Docs affected.** `docs/03-processing/processing-api.md` (skip/logged sections and the transformation semantics table);
`frontend/src/shared/api/errorMessages.ts` only if a code's meaning changes (no new code here).

**Acceptance evidence.** Typed size, encoding and validation failures keep one domain code through admission and background handling;
declared cast and filter failures name the field in persisted detail; an unknown exception still produces a generic safe failure; valid
requests keep the RFC 9457 problem shape and the processing status contract.

**Rollback / containment.** Pure classification change; revert restores substring behaviour. No persisted state, no schema change.

**Executing agent.** implementor; verification_owner Codex.

### B02 — YoY entity keys from declared group-by

| Field | Value |
| --- | --- |
| Goal | Infer the year-over-year entity from declared group-by keys instead of leftover frame columns |
| Milestone | PA-ING-05 |
| Tasks | 261 |
| Depends on | — |
| Risk | L |

**Scope.** `data/processing/aggregate_transforms.py::calculate_aggregations` passes the actual group-by columns into `_calculate_yoy`;
`_calculate_yoy` accepts them (splat-safe: it must not collide with a present `YoyConfig.group_cols`), subtracts its configured time and
alias columns, keeps explicit `group_cols` precedence, and excludes produced aggregate columns from leftover discovery so the group-less
shape with a second numeric column is not fragmented.

**Dependencies.** None; runs in parallel with B01.

**Required tests.** `test_group_less_yoy_is_not_fragmented_by_a_second_aggregate`; a two-aggregate per-entity fixture; explicit groups,
grouping with only time columns, and genuinely missing comparison periods retaining their contract.

**Docs affected.** `docs/03-processing/processing-api.md` (the per-entity YoY claim).

**Acceptance evidence.** Two-aggregate fixture returns expected per-entity changes with inferred keys; nulls for absent comparable
periods preserved; ordering unchanged.

**Rollback / containment.** Pure function, no I/O, no contract change.

**Executing agent.** implementor.

### B03 — Graph grain and measure preflight

| Field | Value |
| --- | --- |
| Goal | Make declared graph grain and measures a precondition of persistence in both write modes |
| Milestone | PA-ING-05 |
| Tasks | 262 |
| Depends on | B01 (shared field-naming detail) |
| Risk | H |

**Scope.** `services/aggregation_service.py::AggregationService.aggregate_for_dashboard` validates the declared set
`graph.dimensions ∪ graph.metrics` against the post-transform frame before intersecting; an absent declared field raises
`PROCESSING_EMPTY_SELECTION` naming the graph and the missing fields. Empty declared dimension and metric lists are valid for validation
and never raise. Dashboard filter names are resolved only for the effective grouping (`canonical_fields.get(f.name, f.name)`); a filter
name introduces no new failure class, and graph dimensions are not alias-mapped. Deduplicate per list (dimensions, metrics), first-seen,
never merging the two. Preserve the existing effective grouping including resolved dashboard filter columns and the existing skip when
effective grouping is empty. Keep the worker guard in `workers/data_worker.py::_store_aggregates` that fails the run when any configured
chart produces no rows, before the `clear_old` delete in `save_aggregates` and before `clear_dashboard_values`. Add a module-level
`_missing_declared_fields_detail` in the service (its only caller); the worker keeps `_empty_selection_detail` for the guard path. Do not
import a worker helper into the service. Collect every offending graph and sort graph and field names so the detail is deterministic.

**Dependencies.** B01. B03 is the precondition for B04, B05 and B06. Coordinate with plan 16 `CHT-015` (`X-4`): this block owns the
`aggregate_for_dashboard` signature until it lands.

**Required tests.** `test_graph_dimension_absent_from_frame_fails_the_run` (APPEND and OVERWRITE, proving previously published rows and
options are untouched); `test_graph_metric_absent_from_frame_fails_the_run`; a chart with no declared dimensions aggregating by valid
dashboard filter columns; a chart with no effective grouping skipped while the worker refuses publication both as the only chart and
alongside a chart that produces rows; keep a guard-path test (declared fields present, zero post-filter rows) so
`_empty_selection_detail` retains a caller; re-derive `test_aggregate_for_dashboard_skips_missing_columns` and `…_skips_no_metrics`
(renamed to the raise behaviour), the three `TestWorkerStoresAllThreeFields` cases (their fixtures declare metrics absent from some
runs), and `TestEmptySelectionGuard`. Keep
`tests/dashboard_packages/test_package_data_boundaries.py::test_namespaced_grouping_and_option_extraction`,
`test_filter_persistence.py`, and `test_filter_values_consistency.py` green.

**Docs affected.** `docs/03-processing/processing-api.md` (empty-selection and mode text).

**Acceptance evidence.** A frame missing one of several required graph fields or a declared metric fails before touching rows/options in
both modes; error detail names graph and field deterministically with no file contents; the existing guard detail still names graphs when
declared fields are present but post-filter rows are zero.

**Rollback / containment.** Turns previously silent skips into failures. Gate with a config census before rollout; revert restores the
intersection behaviour.

**Executing agent.** implementor.

### B04 — One bounded vocabulary rebuild, cleared unconditionally

| Field | Value |
| --- | --- |
| Goal | Remove stale filter options in every mode and produce identical option membership from one read path |
| Milestone | PA-ING-05 |
| Tasks | 263 |
| Depends on | B03 |
| Risk | M |

**Scope.** `workers/data_worker.py::_store_aggregates` moves `clear_dashboard_values` above the `if filter_names` guard and routes both
modes through `manager.get_distinct_dim_values(..., limit=max_filter_dim_values)` as the single bounded, deterministic read, using
in-session committed-to-be rows. `data/storage/manager.py::get_distinct_dim_values` remains the only vocabulary read.

**Dependencies.** B03.

**Required tests.** `test_filter_value_list_is_identical_for_both_write_modes` at, below and above the cap;
`test_upload_to_dashboard_without_filters_clears_stale_filter_values`; an injected failure during option rebuilding rolls back
aggregates and options together.

**Docs affected.** `docs/03-processing/processing-api.md` (append/overwrite contract and the "capped" wording).

**Acceptance evidence.** Identical stored data produces identical option membership in APPEND and OVERWRITE at every cap boundary;
removing all filters, uploading, and reusing a name exposes zero stale values; the run stays atomic across aggregates, options and
completion.

**Rollback / containment.** DB-observable option-list change only; re-run an upload to rebuild. No schema change.

**Executing agent.** implementor.

### B05 — APPEND stored measure-key contract

| Field | Value |
| --- | --- |
| Goal | Refuse an APPEND whose expected measure-key set differs from any stored row's key set, before mutating anything |
| Milestone | PA-ING-05 |
| Tasks | 264 |
| Depends on | B03, B04 |
| Risk | H |

**Scope.** Derive expected keys as `{f"{metric}_{agg_name}" for metric in graph.metrics}`, where `agg_name` is the already-resolved
`metric_agg` enum value; mirror the writer's `_`-prefix exclusion (computed metrics are declared `graph.metrics`). Replace the inline
`AggregationFunctionEnum(...)` normalization at the `_store_aggregates` call site with `AggregationService._resolve_metric_agg` (reuse
only; satisfying `X-6`). Add a bounded per-graph probe in `data/storage/manager.py`
(`find_measure_key_mismatches`) that, for each graph, coalesces `jsonb_object_keys(metrics)` excluding `COVERAGE_KEY` to an empty array and
compares it with the expected set via set containment (`@>` and `<@`, not array order), using an `EXISTS`/`LIMIT 1` probe and never
reading row payloads into Python. In `workers/data_worker.py::_store_aggregates`, after the empty-selection guard and before
`save_aggregates`/`clear_dashboard_values`, gated on `if not clear_old:` (APPEND only), compare every stored row for each affected graph
(including rows outside the incoming dimension keys); allow an initial append when the graph has no rows; distinguish "no stored rows"
from "stored rows with an empty key set". On mismatch raise `AppException(VALIDATION_ERROR)` with a deterministic, bounded detail naming
all affected charts and directing the operator to an explicit full OVERWRITE. Re-derive only the APPEND-mode `_store_aggregates` tests
that need the probe stubbed (the overwrite tests never reach it; the `*3` side-effect lists carry slack).

**Dependencies.** B03 (expected-key derivation), B04 (single vocabulary path). No cross-worktree prerequisite.

**Required tests.** `test_append_after_metric_agg_change_does_not_mix_measure_names`; metric addition, metric removal and aggregation
change; a mixed-rows case whose union would match but whose per-row keys do not; APPEND succeeding for an empty chart and for the same key
set in a different order; a stored row with only `COVERAGE_KEY` (or an empty metrics object) refused with overwrite guidance; multiple
affected graphs all named deterministically; explicit full OVERWRITE replacing old keys followed by same-contract appends preserving
untouched rows; OVERWRITE never running the probe; published keys verified through the chart API
(`AggregatedDataRepository.get_by_graph_id`), excluding the managed coverage key. Keep the APPEND-mode mock stubs explicit.

**Docs affected.** `docs/03-processing/processing-api.md` (append contract and error table: new refusal, explicit-overwrite repair
guidance).

**Acceptance evidence.** Refusal happens before any data or option mutation; the error identifies affected charts deterministically;
OVERWRITE is unaffected; successful paths keep the managed publication contract and the processing status DTO intact.

**Rollback / containment.** New user-visible refusal on a hot path; the stored-key read is bounded per affected graph. Revert restores
permissive append.

**Executing agent.** implementor.

### B06 — Canonical numeric dimension identity (writer and reader)

| Field | Value |
| --- | --- |
| Goal | One renderer so equal finite numeric identities upsert once and filters still match |
| Milestone | PA-ING-05 |
| Tasks | 265; 266 cancelled as not applicable |
| Depends on | B03 |
| Risk | H |

**Scope.** Add the neutral renderer module `src/mkobi/utils/dimension_identity.py` (`db/repositories` must not import
`data/storage/manager`): `render_dimension_scalar` renders bool → `"True"`/`"False"` (bool before int), int → exact decimal, float →
`None` when non-finite, `"0"` for signed zero, integer string when `value.is_integer()` and `abs(value) <= 2**53` (inclusive), otherwise
`repr`, `None` → `None`; non-numeric scalars unchanged. Above the limit equal int/float values deliberately diverge and that is documented.
`data/storage/manager.py::_canonicalize_dim_scalar` delegates the numeric/None arms to it (keeping isoformat and the `str()` fallback) and
`db/repositories/aggregated_data_repo.py::_graph_filter_conditions` renders filter values with the same function **before** the null arm,
for scalar and list branches (all three read entry points funnel through it). Keep `services/aggregation_service.py::_coerce_dim_value`
native with a docstring pointing at the rule; update the module, `_canonicalize_dims` and D-05-E provenance text, the filter DTO docstring
in `models/data.py`, and the processing-api dimension-identity/migration text. **2026-12-09 maintainer ruling — task 266 cancelled as
not applicable.** The product has no legacy or production dashboards, so the legacy-repair gate is void: the shipped renderer is the
whole requirement and applies to every newly created dashboard. APPEND behaviour for future dashboard updates is out of scope.

**Dependencies.** B03 (identity is observed through aggregation). Task 266's inventory gate is cancelled as not applicable (2026-12-09). Consultation
only with plan 11 `PERF-203` and plan 14 (`X-5`). No DDL.

**Required tests.** `test_int_and_float_dimension_values_share_one_identity`; precision boundaries (`2**53`, `2**53+1`, `2**53+2`,
integral float, signed zero, `1e-07`, `1e22`, non-integral, non-finite, literal numeric-looking text, boolean) each with a read-back
through `get_by_graph_id`; list membership `[None]`/`[""]`; extend `test_float_values_are_readable` with integral floats rather than
re-deriving it, and re-derive `test_full_matrix_round_trip_stored_value_and_read_back` (currently expects `str(value)`) plus the D-05-E
prose; a transactional mixed-spelling rebuild fixture compared to a clean full upload.

**Docs affected.** `docs/03-processing/processing-api.md` (dimension identity block and migration note, string-vs-number literal rule);
`src/mkobi/models/data.py` filter DTO docstring. No SPEC version row: DP-205 is a dimension-identity rule, not a change to SPEC 3.45.

**Acceptance evidence.** Equivalent numeric inputs upsert once across integer and float representations; at/below/above fixture rebuilds
match a clean full upload; filters on the new identities return the same rows the writer produced; scalar `None` uses only the null arm;
literal numeric strings stay literal.

**Rollback / containment.** The stored JSON text loses the original type, so a revert does not restore prior identities. No inventory or
APPEND hold applies: no legacy rows exist in a supported deployment, and a pre-consolidation volume is reset rather than migrated
(`docs/09-database/schema-processing.md`).

**Executing agent.** implementor (265). Task 266 is cancelled as not applicable.

### B07 — Legacy upload delivery lifecycle

| Field | Value |
| --- | --- |
| Goal | No stranded or duplicated legacy work: deterministic identity, inspected definite-vs-ambiguous refusal, conditional claim, cohort-gated settlement of missing and terminal jobs |
| Milestone | PA-ING-05 |
| Tasks | 267, 268, 269, 270, 271, 284 |
| Depends on | B01 |
| Risk | VH |

**Scope.**

- `core/task_queue.py`: `LEGACY_WORKER_FUNCTION = "mkobi.workers.data_worker.process_csv_background_sync"` beside
  `BATCH_WORKER_FUNCTION`; pure `legacy_job_id(task_id) -> f"legacy-upload-{task_id}"`. `enqueue_job` gains **only** an optional
  deterministic `job_id`, keeps its `str` return type and its existing raise contract (sanitized `AppException` with `__cause__` set
  to the broker error), and carries no RQ timeout keyword literal, including in comments. A separate `inspect_legacy_delivery(job_id)` seam
  reports present/absent/unavailable via `Job.fetch`: `NoSuchJobError` is conclusive absent because RQ saves the job hash and pushes
  the queue entry in one `MULTI/EXEC`; a matching identity is present; any broker error is unavailable. Legacy identity compares
  `func_name`, `origin == DEFAULT_QUEUE_NAME`, and the `kwargs["task_id"]`/`kwargs["dashboard_id_str"]` correlation, and does **not**
  require empty kwargs (legacy jobs carry five).
- `services/file_processing.py::enqueue_processing_job` owns the derived id and the classification: submit with the deterministic id,
  and on failure classify via `inspect_legacy_delivery` (absent → definite; present or unavailable → ambiguous), preserving the
  original sanitized `AppException`. No unlink here. Cancellation or `BaseException` from an outer timeout is ambiguous because the
  `asyncio.to_thread` call may still publish after cancellation; a builtin `ConnectionError` is an `OSError`, so no classification may
  depend on exception text.
- `services/file_processing.py::process_upload_with_session`: commit → move → enqueue order preserved. Compensation is won **only**
  when a conditional `UPDATE processing_logs SET status=FAILED WHERE id=:id AND status=QUEUED` returns rowcount 1, and only then is a
  file removed — `final_file_path` after a successful move, `file_path` on a move refusal — as a best-effort unlink whose `OSError`
  never replaces the sanitized `AppException`. An ambiguous outcome keeps row and file untouched.
- Row lock: `SELECT … FOR UPDATE NOWAIT`, or a dedicated finite constant owned by this path — **not** `database.lock_timeout_ms`,
  whose zero means unbounded. Taken after the commit and before the move through `get_session`; under it a delayed producer re-checks
  still-`QUEUED`. On contention nothing is moved or enqueued, the staged file is left to the route's existing `finally`, and
  reconciliation settles the row later. The misleading acceptance comment is corrected.
- `workers/data_worker.py`: the claim reuses the existing `_update_processing_log_status`/`get_session` seam (returning won/lost, no
  new session-opening helper, no change to the fixed three-session shape the tests patch), accepts `QUEUED` and `UPLOADED` →
  `PROCESSING`, sits after `require_finite_rebuild_lock_wait` and before any mutation, and returns before all three unlink sites on a
  lost claim. A missing row is reported as missing, never as a won claim and never resurrected. Later progress updates stay
  unconditional.
- `config.py::UploadSettings.legacy_delivery_cohort_started_at` (`datetime | None = None`, alias
  `UPLOAD__LEGACY_DELIVERY_COHORT_STARTED_AT`, `setting_field_metadata`, commented `.env.example` line, regenerated catalog and
  generated doc blocks). `None` disables automatic settlement.
- `workers/data_worker.py`: bounded settlement sweep beside `mark_orphaned_uploaded_logs_failed`, registered in
  `start_stale_processing_cleanup_task` inside the existing lease guard. It scans `status == QUEUED AND started_at >= cohort AND
  started_at < now - grace` through the existing `(status, started_at)` index, evaluates the cohort **before** `get_rq_queue()` so a
  disabled cohort never opens a broker client, and settles rows whose job is missing **or** in a terminal RQ state (failed, stopped,
  canceled). Surviving queued/deferred/rate-limited/started jobs and an unavailable broker leave the candidate unchanged. A named
  grace constant owned by this module is used — not `MANAGED_DELIVERY_GRACE_SECONDS`. Settlement is the conditional `QUEUED`→`FAILED`
  update; the sweep cannot derive the per-user path, so the file stays with the age sweep.
- Counters: settled, terminal, busy and unsafe as fields of `core/reconciler_lease.py::ReconcilerStatus`, published on the existing
  `/health/detailed` component in `app.py::detailed_health_check`, never through `record_success`'s swept count or `sweep_count`.

**Dependencies.** B01. B15 depends on this block (residence changes rebase on `process_upload_with_session`). Task 284 documents the
shipped contract and depends on task 271. Cooperative with plan 11 `PERF-204` on queue pressure ordering and with plan 10 on the
retained-artefact ceiling (`05 B-11`).

**Required tests.** `test_enqueue_failure_leaves_no_permanently_queued_row`; deterministic `legacy_job_id` purity; `enqueue_job`
accepting the id while keeping `test_enqueue_failure_detail_is_fixed_and_hides_endpoint` green; `inspect_legacy_delivery`
present/absent/unavailable; `test_legacy_worker_jobs_keep_no_explicit_timeout` green; `test_upload_submits_job_with_correlated_task_id`
asserting the deterministic id; re-derived `tests/test_upload_api.py::test_upload_submission_failure_is_rfc7807` pinned to a verified
pre-write refusal and asserting the row is `FAILED`; timeout-after-accept and cancelled-submission retention; delayed-producer re-check;
lock contention; PostgreSQL + real Redis/RQ for definite move refusal, ambiguous submission, missing and terminal new-cohort settlement
once per candidate with counters and a no-op second tick, an unset cohort producing zero settlement and zero broker access, and
worker-claim versus reconcile settling once. Patch the new sweep in the `sweep_recorder` and `reconciler_recorder` fixtures and cover
`test_tick_publishes_files_failed_in_its_own_field`; keep `test_zero_row_tick_still_updates_last_success` and
`test_processing_logs.py::test_marker_shares_the_horizon_and_sweeps_only_its_own_status` green and unchanged.

**Docs affected.** New `docs/SPEC.md` version row (3.45 untouched; task 284 inserts it directly after the current last row without the
table's stray blank line or the stale footer date); `docs/03-processing/file-cleanup.md`; `docs/03-processing/processing-api.md` status
lifecycle; `docs/00-overview/data-flow.md`; `docs/09-database/schema-processing.md`; plus the config catalog, the two generated
configuration blocks and `.env.example`.

**Acceptance evidence.** Definite refusal leaves a terminal attributable row and no usable orphan; ambiguity, cancellation and an
unavailable broker preserve input and leave the row available to the worker or reconciler; a surviving job stays safe across ticks; a
missing or terminal new-cohort job after grace becomes terminal exactly once with a distinct counter; an unset cohort performs no
settlement and no broker access; compensation wins only on rowcount 1 and never consults `valid_transitions`.

**Rollback / containment.** Highest-risk block: it can strand or duplicate work. Before enabling the detector, quiesce old producers,
drain or inventory legacy jobs with pre-change random ids, and reconcile verified residuals from payload and status evidence. With
`legacy_delivery_cohort_started_at = None` the settlement detector is inert and broker-free. Roll back by reverting the settle sweep
first, then the claim, then the enqueue classification.

**Executing agent.** implementor; task 271 is a dedicated verification task and task 284 lands the contract documentation.

### B08 — Operator documentation corrections (DP-210, DP-211, VAL-05-008)

| Field | Value |
| --- | --- |
| Goal | Stop selling inert keys, correct the computed-field key, and remove the manual field count |
| Milestone | PA-ING-05 |
| Tasks | 272 |
| Depends on | — (has no runtime dependency; behaviour sentences are owned by B01–B06) |
| Risk | L |

**Scope.** `docs/11-guides/create-dashboard.md` (the `loader`/`date_column`/`timezone` rows and repeated claims, the computed-field
example using `"expression"`); `models/types.py::ProcessingSettingsModel` docstring (remove the "nineteen" count); the
`TransformationConfig` example in `models/transformation_configs.py` (`"formula"` → `"expr"`); `docs/03-processing/processing-api.md`
accepted-compatibility-keys section pointing at the effective YoY configuration.

**Dependencies.** None. New guard tests are the only executable part.

**Required tests.** `test_documented_processing_keys_are_the_ones_the_worker_reads`;
`test_documented_processing_examples_validate_against_the_settings_model` (every edited JSON example validates against the DTO,
including the `extra="forbid"` boundary).

**Docs affected.** The two named documents and the two model docstrings/examples.

**Acceptance evidence.** Documentation describes status lifecycle, effective settings, explicit-overwrite repair and typed failures
consistently; no edited example fails the DTO check.

**Rollback / containment.** Documentation only.

**Executing agent.** implementor with docs-specialist support.

### B09 — Capacity error contract across tiers

| Field | Value |
| --- | --- |
| Goal | Publish `UPLOAD_STORAGE_UNAVAILABLE` as a stable retryable RFC 9457 problem before any guard consumes it |
| Milestone | PA-ING-06 |
| Tasks | 273 |
| Depends on | — |
| Risk | M |

**Scope.** `models/enums.py::ErrorCode`; `utils/exceptions.py` `_ERROR_CODE_STATUS_MAP` (503) and `_ERROR_CODE_TITLE_MAP`;
`install_problem_json_openapi` response declarations on `api/routes/upload.py` and `api/routes/ingestion_batches.py`; committed
`.ai/context/openapi.json`; generated `frontend/src/shared/api/generated/api.ts`; `frontend/src/shared/types/enums.ts`;
`frontend/src/shared/api/errorMessages.ts`; `frontend/src/features/upload/model/errorMessages.ts`; the cross-tier parity tests and the
import-time vocabulary guard; `docs/99-reference/error-handling-guide.md` quick reference and the
`docs/03-processing/processing-api.md` error table.

**Dependencies.** None. Merge coordination with plan 11 `PERF-204` (`UPLOAD_QUEUE_UNAVAILABLE`) on the same two maps.

**Required tests.** `tests/test_error_code_vocabulary_guards.py`; bi-directional `frontend/src/shared/types/__tests__/enums.test.ts`;
the `sharedErrorMessages` totality test; `.ai/tools/config_check.py --contracts` and `npm run check` freshness.

**Docs affected.** As enumerated above plus the error table.

**Acceptance evidence.** Import-time vocabulary guard passes; committed OpenAPI and generated client agree; both routes declare the 503
response and the frontend shows retry guidance.

**Rollback / containment.** Contract-only. Reverting requires reverting the generated artifacts together.

**Executing agent.** implementor.

### B10 — Volume guard primitive and reserve setting

| Field | Value |
| --- | --- |
| Goal | One cross-process, cross-platform capacity guard with a positive reserve setting |
| Milestone | PA-ING-06 |
| Tasks | 274 |
| Depends on | — (B09 for the code at the call sites in B11) |
| Risk | M |

**Scope.** New guard module (application `utils`/`core` area, mirroring the native-lock pattern): available bytes via
`shutil.disk_usage`/`os.statvfs`; a fresh descriptor per acquisition on a permanent lock file that is never swept or unlinked; an
in-process guard to preserve intra-process exclusion; POSIX `fcntl` plus Windows `msvcrt`; async offload for blocking calls; documented
lock order batch → volume. `config.py::UploadSettings` gains `min_free_bytes` (positive, env, conservative default) with
`setting_field_metadata` and truthful consumers; regenerate the catalog and the two generated doc blocks.

**Dependencies.** X-8 for the production value; a conservative default ships locally. B12 must exist before B14 needs the batch → volume
order.

**Required tests.** Reserve accounting under a constrained volume; signed-zero-free arithmetic at the boundary; permanent lock file never
removed by either cleanup glob; intra-process exclusion with a fresh descriptor; Windows host lane subset passing.

**Docs affected.** `docs/06-backend/configuration.md`, `docs/99-reference/configuration-reference.md`, `.ai/context/config-catalog.json`.

**Acceptance evidence.** Two independent processes cannot both pass the check for the same remaining bytes; the lock file survives every
cleanup path; `tests/test_config.py` catalog `--check` passes.

**Rollback / containment.** Setting absent or zero disables enforcement; the guard module is inert until B11 wires it.

**Executing agent.** implementor.

### B11 — Legacy upload capacity enforcement

| Field | Value |
| --- | --- |
| Goal | Refuse a legacy upload that cannot fit, without leaving a partial or an accepted row |
| Milestone | PA-ING-06 |
| Tasks | 275 |
| Depends on | B09, B10 |
| Risk | M–H |

**Scope.** `api/routes/upload.py::upload_file_endpoint`: preflight declared size before `aiofiles.open`, fall back to the per-file
ceiling when length is unavailable, check each chunk against available-minus-reserve under the volume lock, flush before release, map
`ENOSPC`/`OSError` to `UPLOAD_STORAGE_UNAVAILABLE` before the blanket handler, and declare the 503 response.
`services/file_processing.py::process_upload_with_session`: map `ENOSPC` on the final `replace` and preserve cleanup semantics.

**Dependencies.** B09, B10.

**Required tests.** `test_upload_is_refused_when_free_space_cannot_hold_the_declared_size`; streamed unknown-length case; `ENOSPC`
mid-write mapping; recovery after space is freed; no partial retained; existing byte and rate quotas still succeed; `Retry-After`
present.

**Docs affected.** `docs/03-processing/file-cleanup.md` ceiling section, `docs/00-overview/data-flow.md`, and the error-table row landed
in B09 if the wording changes.

**Acceptance evidence.** Constrained-volume refusals return the retryable problem with no accepted row and no retained partial; the next
attempt succeeds once space is freed without manual repair.

**Rollback / containment.** Route-level refusal; revert restores per-file-only enforcement.

**Executing agent.** implementor.

### B12 — Batch lock locator stripes and non-blocking acquire

| Field | Value |
| --- | --- |
| Goal | Bound lock-file count while preserving cross-process mutual exclusion and identity stability |
| Milestone | PA-ING-06 |
| Tasks | 276 |
| Depends on | — (parallel to B01–B11) |
| Risk | H |

**Scope.** `utils/batch_staging.py::BatchStaging.__init__` gains locator/stripe roots; `namespace_lock` maps the batch UUID to one of a
fixed module-constant stripe count in a dedicated owned subdirectory that is never swept, opens a fresh descriptor per attempt, takes the
locator, opens and tries the per-batch mutex once non-blocking, and on busy closes the descriptor **before** releasing the locator; the
caller's existing bounded wait loops retry. Retain resolved-path and symlink/`O_NOFOLLOW` checks and both native branches.

**Dependencies.** None; touches shared tests. Needed before B13 and B14.

**Required tests.** Independent processes cannot enter one namespace; separate batches on the same stripe execute concurrently after
acquisition; cleanup racing with an opener never splits identity including close-before-unlink on Windows; the
`test_completed_cleanup_busy_failure_partial_retry_never_rewrites_result` re-entry path does not self-deadlock; Windows host subset.

**Docs affected.** `docs/03-processing/file-cleanup.md` (lock lifecycle introduction).

**Acceptance evidence.** Sustained churn keeps stripe files fixed while per-batch mutexes appear only for active batches; contention
returns `acquired=False` promptly instead of blocking.

**Rollback / containment.** Coordinated pause of all application, worker and reconciler instances during rollout and rollback so no
process opens per-batch locks outside the guard.

**Executing agent.** implementor.

### B13 — Batch lock retirement and bounded historical pass

| Field | Value |
| --- | --- |
| Goal | Return per-batch lock count to active batches plus a bounded backlog, and reclaim crash leftovers |
| Milestone | PA-ING-06 |
| Tasks | 277 |
| Depends on | B12 |
| Risk | H |

**Scope.** `services/ingestion_batch_reconciliation.py::cleanup` runs retirement only after `_finish` reports durable `COMPLETED` and the
execution context is released: acquire locator, re-verify terminal + cleanup `COMPLETED` + lease grace, acquire the per-batch mutex
non-blocking, close then unlink while holding the locator; a contending holder wins. `tick` gains a bounded historical pass that is
thread-offloaded, cursored or bounded so later entries are not starved, matches only validated UUID regular files in the owned lock root,
verifies the database before and re-verifies under the locator with a small bound, and uses the existing settings or explicit internal
ones. Counters (busy, unsafe, reclaimed) become fields on `core/reconciler_lease.py::ReconcilerStatus`; no new health component.

**Dependencies.** B12.

**Required tests.** `test_lock_file_is_reclaimed_after_batch_cleanup_completes`; crash-after-cleanup leftover reclaimed by the next
eligible pass; busy holder preserved; unexpected file preserved; no starvation across ticks; counters visible on the existing status
surface; updated `tests/dashboard_packages/test_batch_namespace_cleanup.py`, `test_batch_recovery.py`, and the installer allow-list
assertion in `theiss_installed_release_check.py`.

**Docs affected.** `docs/03-processing/file-cleanup.md` (retirement eligibility, coordinated pause/rollback, historical pass).

**Acceptance evidence.** Lock count returns to active plus bounded backlog under churn; a crash after namespace removal leaves one entry
that the next eligible pass reclaims; active holders and foreign files are untouched.

**Rollback / containment.** Under the same coordinated pause as B12; the retirement pass is bounded so a rollback cannot leave a long
tick.

**Executing agent.** implementor.

### B14 — Managed member and worker intermediate capacity

| Field | Value |
| --- | --- |
| Goal | Apply the same reserve to managed members and worker intermediates, leaving no partial and preserving the published generation |
| Milestone | PA-ING-06 |
| Tasks | 278 |
| Depends on | B11, B12 |
| Risk | H |

**Scope.** `api/routes/ingestion_batches.py` must carry `file.size` into `BatchMemberDeclaration`;
`services/ingestion_batch_service.py::upload_member` preflights `min(member compressed limit, remaining batch total)`, checks chunks
under the volume lock with the batch mutex already held (order batch → volume), flushes before release, maps `ENOSPC` to the capacity
code, and unlinks the `originals/<id>.<ext>.partial` on **every** failure.
`workers/ingestion_batch_worker.py::prepare_owned`/`run_ingestion_batch` preflights intermediates with `max_intermediate_bytes`, maps
allocation failure to the same code and `BatchFailure`, and preserves the previous published generation.

**Dependencies.** B11 (guard + legacy wiring), B12 (batch → volume lock order established).

**Required tests.** Managed-member refusal above the reserve; partial removed on every failure path; worker intermediate refusal mapped to
the same code; previous published generation intact after an unexpected exhaustion between phases; concurrent legacy and managed writers
respecting the budget; route 503 declaration.

**Docs affected.** `docs/03-processing/processing-api.md` error table; `docs/03-processing/file-cleanup.md`.

**Acceptance evidence.** No accepted member and no retained partial on refusal; recovery without manual state repair; the managed
publication contract and revision/completion behaviour unchanged.

**Rollback / containment.** Revert wiring only; the guard module and code remain.

**Executing agent.** implementor.

### B15 — Legacy upload residence helper

| Field | Value |
| --- | --- |
| Goal | One staging root with an owned per-user segment and no import cycle |
| Milestone | PA-ING-06 |
| Tasks | 279 |
| Depends on | B07 (rebase on `process_upload_with_session`) |
| Risk | H |

**Scope.** `utils/file_utils.py::get_user_temp_dir` uses a lazy config import or a private root resolver (never a module-level
`mkobi.config` import), validates the user id as a UUID, enforces containment under `<UploadSettings.temp_dir>/users`, keeps its public
signature so the seven test fakes keep working, keeps a creating resolver, and adds a non-creating resolver for the sweep.
`services/file_processing.py::process_upload_with_session` inherits the new root via the helper; verify the final move target and
same-filesystem atomicity. `tests/test_file_utils.py` is created by this task for the direct residence assertions.

**Dependencies.** B07 lands first (same function and same document). This block deliberately excludes `file_cleanup.py` and
`tests/conftest.py` so it can land before plan 11 `PERF-205` (X-1) and plan 09 harness ownership (X-7) clear. Those are B15b.

**Required tests.** Residence is under the configured root with UUID containment and traversal refusal; the non-creating resolver never
creates a directory; the seven existing helper fakes still work.

**Docs affected.** None in this block; B16 owns the document surface.

**Acceptance evidence.** No import cycle at `mkobi.config` import; a UUID-validated path under the configured staging root; existing
absolute input paths of admitted jobs remain valid.

**Rollback / containment.** Documented, reviewed deviation: the owned `users` segment sits inside the legacy flat root and is excluded by
the strictly non-recursive sweep introduced in B15b. Keep old absolute paths valid during rollout; do not change mounts.

**Executing agent.** implementor.

### B15b — Cleanup sweep base and test-harness redirect

| Field | Value |
| --- | --- |
| Goal | The sweep and the test harness both follow the configured residence without a destructive descend or a host-cache read |
| Milestone | PA-ING-06 |
| Tasks | 283 |
| Depends on | B15; X-1, X-7 |
| Risk | H |

> **Amendment — prerequisites cleared (Tech Lead, 2026-12-09; batch plan [90](./90-residence-sweep-and-config-alignment.md)).** Both named dependencies are satisfied. `X-7` is discharged at the [`X-7` row](#external-dependencies-and-release-gates): plan 09 is consumed and deleted at `28ad617c`, harness ownership transfers to the Tech Lead and task `283`, and the compat-base redirect shape is accepted under the three conditions stated there. `X-1` is shipped — `workers/data_worker.py` already runs `cleanup_stale_temp_files` through `asyncio.to_thread` — so it is not outstanding and must not be re-implemented. The dependency sentence below describes the state before this discharge and is kept for the record.

**Scope.** `services/file_cleanup.py::cleanup_stale_temp_files`/`_sweep_directory` use the non-creating per-user resolver plus the flat
compatibility sweep, which becomes strictly non-recursive, skips the owned `users` segment, and processes regular files only.
`tests/conftest.py`: replace the session-wide `platformdirs` mask with an explicit compat-base redirect that never touches host cache;
update `_configure_upload_staging_isolation`, `_resolve_sweep_bases`, `_sweep_is_confined` and `pytest_sessionfinish`. Update
`test_file_cleanup` and the seven helper-faking fixtures.

**Dependencies.** B15. X-1 (plan 11 `PERF-205` offload) before editing `file_cleanup.py`. X-7 (plan 09 harness ownership) for the
conftest change. Blocked until both clear.

**Required tests.** Sweep covers the configured per-user base and the guarded compat old base; the sweep never creates directories and
never descends into `users`; host-lane compatibility without the `platformdirs` mask; the seven fixtures use explicit configured roots.

**Docs affected.** `docs/03-processing/file-cleanup.md` sweep-base sentences.

**Acceptance evidence.** The sweep is provably confined to configured roots and touches no host cache; no directory is created by a
sweep.

**Rollback / containment.** Same reviewed deviation as B15. Reverting restores the platformdirs mask and the recursive flat glob.

**Executing agent.** implementor.

### B16 — Residence configuration and documentation surface

| Field | Value |
| --- | --- |
| Goal | Every consumer, catalog entry, and document agrees with the single-root residence |
| Milestone | PA-ING-06 |
| Tasks | 280 |
| Depends on | B15, B15b |
| Risk | L |

**Scope.** `config.py::UploadSettings.temp_dir` metadata consumers (file utils, upload route, processing service, ingestion services) and
catalog regeneration; the documented claim surface: `docs/00-overview/overview.md`, `docs/00-overview/data-flow.md`, `docs/SPEC.md`,
`docs/03-processing/processing-api.md`, `docs/03-processing/file-cleanup.md`, `docs/06-backend/architecture.md`,
`docs/06-backend/testing.md`, `docs/08-security/security-overview.md`, `docs/09-database/schema-processing.md`,
`docs/11-guides/docker.md`, `docs/99-reference/agent-verification-playbook.md`, `docs/99-reference/configuration-reference.md`,
`docs/06-backend/configuration.md`, plus the ownership correction of the capacity clause in `file-cleanup.md` and `data-flow.md`.

**Dependencies.** B15 and B15b, so the documented sweep and residence behaviour are the shipped behaviour.

**Required tests.** `tests/test_config.py` catalog `--check`; doc-link/lint checks used by the repo.

**Docs affected.** As enumerated.

**Acceptance evidence.** No remaining document asserts `platformdirs` or an uncapped artefact area; capacity ownership points at 06 and
sizing at 10.

**Rollback / containment.** Documentation and metadata only.

**Executing agent.** docs-specialist with implementor for the catalog regeneration.

### B17 — Capacity and lock operability plus runbooks

| Field | Value |
| --- | --- |
| Goal | Observed free/required/reserve/refusal and lock counters are visible and documented on the existing surface |
| Milestone | PA-ING-06 |
| Tasks | 281 |
| Depends on | B13, B14 |
| Risk | L |

**Scope.** Publish free/required/reserve/refusal counters as fields of the existing reconciliation/operability component (no new
`/health/detailed` component, which is exact-equality pinned); update `docs/05-health/health-api.md`,
`docs/10-deployment/deployment.md` sizing, `docs/11-guides/docker-capacity.md` (remove the "nothing enforces" claim),
`docs/03-processing/file-cleanup.md` ceiling text, `docs/03-processing/processing-api.md` error table,
`docs/99-reference/error-handling-guide.md`.

**Dependencies.** B13, B14.

**Required tests.** `tests/test_health.py` component set unchanged; counter fields serialize; docs examples validate.

**Docs affected.** As enumerated.

**Acceptance evidence.** Counters appear under the existing component; operators can derive pressure from the published numbers.

**Rollback / containment.** Observability only.

**Executing agent.** docs-specialist with implementor for the counter plumbing.

### B18 — Joint release validation

| Field | Value |
| --- | --- |
| Goal | Prove the shared residence, spool budget, capacity refusal and legacy delivery together in the base production path |
| Milestone | PA-ING-06 |
| Tasks | 282 |
| Depends on | B07, B11, B14, B15, B15b, B16, B17; X-2, X-3, X-8 |
| Risk | H (external) |

**Scope.** Base production image and Compose path run as the real non-root account with a read-only root filesystem and no `platformdirs`
patch; legacy and managed uploads below and above the multipart rollover threshold reach the intended API and process; the API final
path is readable by RQ; the spool stays within its configured bound; constrained-volume refusals leave no rows, members or partials;
recovery needs no manual repair; the legacy delivery lifecycle holds under reconciliation.

**Dependencies.** All listed blocks plus plan 10 `OPS-017`, plan 11 measurements, and the operations reserve value.

**Required tests.** Container residence test without `platformdirs` patching; `>1 MiB` acceptance; constrained-volume acceptance;
queue-lifecycle evidence from task 271 reused, not repeated.

**Docs affected.** None new; corrections already landed.

**Acceptance evidence.** Each gate records the revision, fixture identity and receipts; a failure returns the owning block to rework.

**Rollback / containment.** External gate: not a local completion criterion for any earlier block. Run live scenarios one at a time on a
disposable stack.

**Executing agent.** verifier/implementor pair on the joint environment.

## Cross-block integration order

```
B01 ──┬─> B03 ──┬─> B04 ──> B05
      │         ├─> B06 ──> (266 cancelled: not applicable)
      │         └─> B02 (independent, may land any time)
      └─> B07 (267→268→269→270→271→284) ──> B15 ──> B15b ──> B16
B08 (independent)
B09 ──> B11 ──> B14 ──> B17
B10 ──> B11
B12 ──> B13 ──> B17
B18 after B07, B11, B14, B15, B15b, B16, B17 and X-2, X-3, X-8
```

Parallel lanes that do not share a symbol: Lane A (B01→B03→{B04→B05, B06}), Lane B (B01→B07), Lane C (B09→B11→B14), Lane D
(B12→B13), Lane E (B15→B15b→B16 after B07). B02, B08 and B10 start immediately. B17 is the only block needing both lanes C and D.
B15 starts as soon as B07 lands; B15b waits for X-1 and X-7.

Merge discipline: land generated-contract changes (B09) alone; land `tests/conftest.py` changes once, under X-7; do not edit
`aggregate_for_dashboard` outside B03/B05 while plan 16 `CHT-015` is in flight (`X-4`); run live upload scenarios one at a time.

## Blocked / external items

| Item | Blocks | Owner | Unblock condition |
| --- | --- | --- | --- |
| Legacy numeric-dimension repair (cancelled 2026-12-09) | — | — | Not applicable: no legacy or production dashboards exist, and DP-205 was never observed on stored data |
| `OPS-017` multipart spool | B18 | Plan 10 | Spool provisioned and bounded; readiness proven |
| Capacity measurements and reserve derivation | B18, B10 value | Plan 11 | `PERF-208`/`PERF-209` evidence published |
| `PERF-205` sweep offload | B15b | Plan 11 | Offload landed so `file_cleanup.py` can be edited once |
| `tests/conftest.py` harness ownership | B15b | Plan 09 | Harness owner accepts the compat-base redirect shape |
| Plan 05 stale capacity clause ("11 adds capacity refusal") | — | This plan | Recorded as overridden by the ownership ruling; plan 05 not rewritten |

## Verification strategy

1. **Proportional unit coverage per block.** Each task ships its own focused tests targeting the changed symbols. No block carries a
   full-suite gate.
2. **PostgreSQL and real Redis/RQ only where acceptance requires it.** B03, B04, B05, B06, B07 (task 271), B14. Everything else runs on
   the host lane with fakes.
3. **Windows host-lane compatibility is a standing acceptance criterion.** Every native-lock or descriptor change (B10, B12, B13) must
   keep the `msvcrt` branch and its host test subset green.
4. **Production behaviour is authoritative.** Where a shipped test pins the old behaviour (the pinned classifier tables, the aggregation
   skip tests, the six `_store_aggregates` sequence tests, `test_float_values_are_readable`, the no-orphan assertion, the installer
   allow-list), the test is re-derived in the same task as the behaviour change, never by weakening production code.
5. **Atomicity is verified by injection.** B04 and B05 prove rollback of aggregates, options and completion together.
6. **Generated artifacts are verified by their own checkers.** B09 uses `.ai/tools/config_check.py --contracts` and `npm run check`;
   B10/B16 use `tests/test_config.py` catalog `--check`.
7. **Sign-off.** `verification_owner: Codex` reviews each task's acceptance criteria before the block is marked complete; B07, B14, B15
   and B15b additionally require a second reading of the lock/rollback/sweep discipline.

## Acceptance record

| Block | Status | Commits / evidence |
| --- | --- | --- |
| B01 | Accepted | `ea95c0b2` + `ad32592b`; typed source failures, type-first boundaries, required-columns gap closed; focused container tests green. |
| B02 | Accepted | `8a1b3f69`; declared-grain YoY, produced-aggregate exclusion, 6 new tests. |
| B03 | Accepted | `b69f8f62` + `6262490d`; declared grain/measure preflight, deterministic detail in the service, layering fixed. |
| B04 | Accepted | `8b178e90` + `27db1014`; unconditional vocabulary clear, one bounded DISTINCT read, docs. |
| B05 | Accepted | `595bd0b6` + `05f0dbe0`; per-row stored measure-key contract, OVERWRITE unaffected, docs. |
| B06 | Accepted | `0ebc8cab` + `dce28dc4`; neutral numeric renderer, writer/reader symmetry, boundary tests, docs. |
| B07 | Accepted with fixes | `68a8005b` + `4f8d9c85` + `5dfa62b0` + `19ccbc39`; independent validator ACCEPT-WITH-FIXES resolved (Compose cohort passthrough, empty→None, tz-aware validation, two-tick survival test). 33 lifecycle tests + focused suites green on PostgreSQL + real Redis/RQ; lifecycle docs landed. |
| B08 | Accepted | `871554e3`; inert keys, `expr`, field count, DTO example guards. |
| B09 | Accepted | `37bc3cc6`; `UPLOAD_STORAGE_UNAVAILABLE` 503 + `Retry-After` across ErrorCode/maps/OpenAPI/generated client/frontend/docs; 1964 frontend tests + contracts clean. |
| B10 | Accepted | `1f505515`; `utils/staging_capacity` fresh-fd permanent lock + in-process mutex + fcntl/msvcrt + async; `min_free_bytes` (0 disables); 18 lock tests per lane; import-cycle proof. |
| B11 | Accepted | `e339fb1e`; declared-size preflight, 1 MiB admitted blocks under the volume lock, ENOSPC→503, definite-move compensation; 432 focused tests. |
| B12 | Accepted | `a79260ef`; 64 locator stripes, stable UUID mapping, non-blocking per-batch acquire, close-before-release, bounded stripe retry; cross-process tests both lanes. |
| B13 | Accepted | `734a600a`; locator-held retirement after durable COMPLETED, bounded cursored historical pass, distinct lock counters; mypy clean across 152 files. |
| B14 | Accepted | `47a93788`; managed member declared size + batch→volume nesting + partial cleanup, worker intermediate reserve; 9 new + 172 batch tests. |
| B15 | Accepted (helper half) | `1554af11`; lazy-config UUID/containment residence `<temp_dir>/users/<uuid>`, creating + non-creating resolvers; import-cycle proof. **B15b remains blocked**, so stranded per-user staging files are not yet age-reclaimed — do not deploy this tree before B15b/B16/B18. |
| B15b | Accepted | `9711de34` + `e448766a` (moved at `02164ca4`); the sweep resolves from the configured residence plus the guarded flat compat base, never descends into the owned `users` segment there, enumerates each per-user residence `users/<uuid>` one level through the non-creating resolver, is regular-file only, creates nothing, makes the single `tests/conftest.py` edit and migrates the ten helper fakes. |
| B16 | Accepted | `dd0d87f1` (moved at `489668f5`); the ten residence documents corrected, one Compose residence value injected with `queue-metrics` kept distinct, the alias docstring and consumer metadata corrected, catalog regenerated. |
| B17 | Accepted | `9844dab1`; capacity observation (free/required/reserve/refusals) nested on the existing `/health/detailed` component; component set unchanged; capacity/lock runbooks and ownership claims corrected. |
| B18 | **Blocked** | Task 282; `OPS-017` has shipped (`src/mkobi/config.py` spool settings and their validators, the `docker/docker-compose.yml` tmpfs spool, `api/multipart_spool_slots.py`), so the remaining prerequisites are the plan 11 `PERF-208`/`PERF-209` measurement and reserve derivation, the `X-8` operations value (no register row; maintainer input), and a startable production-shape stack — `docker/.env.production` and `docker/secrets/redis_password` are absent and the only production-shape lane (`ci-deployable-images`) is hosted. |
| 266 | **Cancelled (not applicable)** | Maintainer ruling 2026-12-09: the product has no legacy or production dashboards. DP-205 was never observed on stored data (`.ai/audit/05-data-pipeline/findings.md`; `.ai/audit/99-validation/05-data-pipeline-validated-findings.md`), and within the documented `2**53` boundary a newly created dashboard cannot produce the split. |

> **Amendment — `B15b` prerequisites cleared (Tech Lead, 2026-12-09; batch plan [90](./90-residence-sweep-and-config-alignment.md)).** The prerequisite list in the `B15b` row above is stale and is kept unedited for the record: `X-1` has shipped (`workers/data_worker.py` offloads `cleanup_stale_temp_files` through `asyncio.to_thread`) and `X-7` is discharged at the [`X-7` row](#external-dependencies-and-release-gates), with `tests/conftest.py` harness ownership transferred to the Tech Lead and task `283` and the compat-base redirect shape accepted under the three conditions recorded there. No block status is changed by this note; the work and its evidence live in task 283.

> **Amendment — `B15b` and `B16` landed; the `B15` deploy warning is superseded (Tech Lead, 2026-12-09; plan [91 — ingestion queue reconciliation](./91-ingestion-queue-reconciliation.md), D3).** `B15b` shipped at `9711de34` + `e448766a` (task 283, moved at `02164ca4`) and `B16` at `dd0d87f1` (task 280, moved at `489668f5`), so the `B15` row's "B15b remains blocked … do not deploy this tree before B15b/B16/B18" clause no longer states current state: the sweep follows the configured residence plus the guarded flat compat base, never descends into the owned `users` segment there, enumerates each per-user residence `users/<uuid>` one level through the non-creating resolver, is regular-file only and creates nothing, and the ten residence documents, the single injected Compose residence value and the regenerated catalog are shipped. The note immediately above keeps its history, but its "No block status is changed by this note" position is likewise superseded: `B15b` and `B16` now read `Accepted` in the record above. `OPS-017` shipped in `src/mkobi/config.py` (the `spool_dir`, `spool_parser_slots` and `spool_capacity_bytes` settings and their validators), in `docker/docker-compose.yml` (the tmpfs spool and the `TMPDIR`/`UPLOAD__SPOOL_*` environment on the base `app` service) and in `api/multipart_spool_slots.py`, so the `OPS-017` line of [Blocked / external items](#blocked--external-items) is historical in the same way. Three further entries are historical for that same reason and must not be acted on: the `X-2` row of [External dependencies and release gates](#external-dependencies-and-release-gates) still says the base image has no spool today, which the shipped spool contradicts; the `RG-3` sentence there says `B18` passes only with `OPS-017` landed, a clause that shipment satisfies; and the `PERF-205` sweep-offload and `tests/conftest.py` harness-ownership rows of [Blocked / external items](#blocked--external-items) were satisfied before the batch — the sweep offload by plan 11 `PERF-205` (`X-1`) and the harness ownership by the [`X-7` discharge](#external-dependencies-and-release-gates) — so task 283 consumed both rather than satisfying them. The three inputs still outstanding for `B18` are the plan 11 `PERF-208`/`PERF-209` measurement and reserve derivation, the `X-8` operations value (no register row; maintainer input), and a startable production-shape stack, whose `docker/.env.production` and `docker/secrets/redis_password` are absent while the only production-shape lane (`ci-deployable-images`) is hosted. Two `B15b` requirement sentences are stale in the same way: its "seven helper-faking fixtures", in the scope and required-tests paragraphs, is superseded by the batch, which migrated ten helper fakes at `9711de34`; and the required-tests paragraph's "never descends into `users`" is a global claim the shipped sweep does not make, since only the flat compat base skips the owned `users` segment while each `users/<uuid>` residence is enumerated one level through the non-creating resolver. Milestone state is still the registry's: this note accepts no milestone and changes no row of `.ai/roadmap.yaml`.

**Final integration validation:** independent validator ACCEPT-WITH-FIXES; **1100 passed, 1 skipped** on PostgreSQL 19 + real Redis/RQ, `config_check --offline` and `--contracts` clean, no code defect; only the acceptance-record/planning-commit bookkeeping remained (fixed here).

## Task index

| Task | Block | Milestone | Folder |
| --- | --- | --- | --- |
| 259 | B01 | PA-ING-05 | done/259-type-processing-failures-at-source_DONE.yaml |
| 260 | B01 | PA-ING-05 | done/260-map-typed-failures-at-boundaries_DONE.yaml |
| 261 | B02 | PA-ING-05 | done/261-infer-yoy-entity-from-declared-groupby_DONE.yaml |
| 262 | B03 | PA-ING-05 | done/262-validate-graph-grain-before-persistence_DONE.yaml |
| 263 | B04 | PA-ING-05 | done/263-rebuild-filter-vocabulary-unconditionally_DONE.yaml |
| 264 | B05 | PA-ING-05 | done/264-guard-append-measure-key-contract_DONE.yaml |
| 265 | B06 | PA-ING-05 | done/265-unify-numeric-dimension-identity_DONE.yaml |
| 266 | B06 | PA-ING-05 | done/266-repair-legacy-numeric-dimension-data_DONE.yaml (cancelled — amendment) |
| 267 | B07 | PA-ING-05 | done/267-derive-deterministic-legacy-job-identity_DONE.yaml |
| 268 | B07 | PA-ING-05 | done/268-compensate-definite-legacy-acceptance-refusal_DONE.yaml |
| 269 | B07 | PA-ING-05 | done/269-claim-queued-row-conditionally-in-worker_DONE.yaml |
| 270 | B07 | PA-ING-05 | done/270-settle-legacy-delivery-by-cohort_DONE.yaml |
| 271 | B07 | PA-ING-05 | done/271-verify-legacy-delivery-lifecycle_DONE.yaml |
| 272 | B08 | PA-ING-05 | done/272-correct-operator-processing-docs_DONE.yaml |
| 273 | B09 | PA-ING-06 | done/273-publish-upload-storage-unavailable-contract_DONE.yaml |
| 274 | B10 | PA-ING-06 | done/274-add-staging-volume-guard-and-reserve_DONE.yaml |
| 275 | B11 | PA-ING-06 | done/275-enforce-legacy-upload-capacity_DONE.yaml |
| 276 | B12 | PA-ING-06 | done/276-serialize-batch-locks-with-locator-stripes_DONE.yaml |
| 277 | B13 | PA-ING-06 | done/277-retire-batch-locks-with-bounded-pass_DONE.yaml |
| 278 | B14 | PA-ING-06 | done/278-enforce-managed-and-worker-capacity_DONE.yaml |
| 279 | B15 | PA-ING-06 | done/279-resolve-upload-residence-under-configured-root_DONE.yaml |
| 280 | B16 | PA-ING-06 | done/280-align-staging-residence-config-and-docs_DONE.yaml |
| 281 | B17 | PA-ING-06 | done/281-publish-capacity-and-lock-operability_DONE.yaml |
| 282 | B18 | PA-ING-06 | todo/282-validate-joint-ingestion-release.yaml (blocked: external stack + plan 11 evidence) |
| 283 | B15b | PA-ING-06 | done/283-move-cleanup-sweep-to-configured-residence_DONE.yaml |
| 284 | B07 | PA-ING-05 | done/284-document-legacy-delivery-lifecycle_DONE.yaml |

> **Amendment — task 283's prerequisites cleared (Tech Lead, 2026-12-09; batch plan [90](./90-residence-sweep-and-config-alignment.md)).** The "blocked on X-1, X-7" qualifier in the `283` row above is stale and is kept unedited for the record: `X-1` has shipped and `X-7` is discharged at the [`X-7` row](#external-dependencies-and-release-gates), with harness ownership transferred to the Tech Lead and task `283`. No milestone state is changed by this note.
